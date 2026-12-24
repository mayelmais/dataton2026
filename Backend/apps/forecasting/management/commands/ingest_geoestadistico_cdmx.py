import json
import math
import struct
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.forecasting.models import GeographicZone


SOURCE_KEY = "inegi_mg_2025_cdmx"
DEFAULT_MUNICIPALITY_SIMPLIFICATION_METERS = 35.0


def dbf_encoding(path):
    cpg_path = path.with_suffix(".cpg")
    if not cpg_path.exists():
        cpg_path = path.with_suffix(".CPG")

    if not cpg_path.exists():
        return "cp1252"

    value = cpg_path.read_text(encoding="ascii", errors="ignore").strip()
    aliases = {
        "ANSI 1252": "cp1252",
        "ISO 88591": "iso-8859-1",
        "ISO-8859-1": "iso-8859-1",
        "WINDOWS-1252": "cp1252",
        "UTF-8": "utf-8",
    }
    return aliases.get(value.upper(), value or "cp1252")


def read_dbf(path):
    data = path.read_bytes()
    encoding = dbf_encoding(path)
    record_count = struct.unpack("<I", data[4:8])[0]
    header_length = struct.unpack("<H", data[8:10])[0]
    record_length = struct.unpack("<H", data[10:12])[0]

    fields = []
    offset = 32
    while offset < header_length - 1:
        descriptor = data[offset : offset + 32]
        if descriptor[0] == 0x0D:
            break

        name = descriptor[:11].split(b"\x00", 1)[0].decode("ascii").strip()
        field_type = chr(descriptor[11])
        length = descriptor[16]
        fields.append((name, field_type, length))
        offset += 32

    records = []
    start = header_length
    for index in range(record_count):
        row = data[start + index * record_length : start + (index + 1) * record_length]
        if not row or row[0:1] == b"*":
            continue

        position = 1
        record = {}
        for name, field_type, length in fields:
            raw_value = row[position : position + length]
            position += length
            text = raw_value.decode(encoding, errors="replace").strip()

            record[name] = text

        records.append(record)

    return records


class LambertMexicoProjector:
    def __init__(self):
        self.a = 6378137.0
        inverse_flattening = 298.257222101
        flattening = 1 / inverse_flattening
        self.e = math.sqrt(2 * flattening - flattening * flattening)
        self.origin_longitude = math.radians(-102.0)
        self.false_easting = 2500000.0
        self.false_northing = 0.0

        phi_1 = math.radians(17.5)
        phi_2 = math.radians(29.5)
        phi_0 = math.radians(12.0)
        m_1 = self._m(phi_1)
        m_2 = self._m(phi_2)
        t_1 = self._t(phi_1)
        t_2 = self._t(phi_2)
        t_0 = self._t(phi_0)

        self.n = (math.log(m_1) - math.log(m_2)) / (math.log(t_1) - math.log(t_2))
        self.f = m_1 / (self.n * t_1**self.n)
        self.rho_0 = self.a * self.f * t_0**self.n

    def _m(self, latitude):
        sin_latitude = math.sin(latitude)
        return math.cos(latitude) / math.sqrt(1 - self.e**2 * sin_latitude**2)

    def _t(self, latitude):
        sin_latitude = math.sin(latitude)
        ratio = (1 - self.e * sin_latitude) / (1 + self.e * sin_latitude)
        return math.tan(math.pi / 4 - latitude / 2) / ratio ** (self.e / 2)

    def to_lonlat(self, x, y):
        dx = x - self.false_easting
        dy = self.rho_0 - (y - self.false_northing)
        rho = math.sqrt(dx * dx + dy * dy)
        theta = math.atan2(dx, dy)
        t_value = (rho / (self.a * self.f)) ** (1 / self.n)

        latitude = math.pi / 2 - 2 * math.atan(t_value)
        for _ in range(8):
            sin_latitude = math.sin(latitude)
            factor = ((1 - self.e * sin_latitude) / (1 + self.e * sin_latitude)) ** (
                self.e / 2
            )
            latitude = math.pi / 2 - 2 * math.atan(t_value * factor)

        longitude = self.origin_longitude + theta / self.n
        return [round(math.degrees(longitude), 6), round(math.degrees(latitude), 6)]


def read_shp_polygons(path):
    data = path.read_bytes()
    records = []
    offset = 100

    while offset < len(data):
        content_length = struct.unpack(">i", data[offset + 4 : offset + 8])[0] * 2
        content_start = offset + 8
        content = data[content_start : content_start + content_length]
        shape_type = struct.unpack("<i", content[:4])[0]

        if shape_type == 0:
            records.append([])
            offset = content_start + content_length
            continue

        if shape_type != 5:
            raise CommandError(f"{path.name} no es una capa Polygon compatible.")

        number_of_parts = struct.unpack("<i", content[36:40])[0]
        number_of_points = struct.unpack("<i", content[40:44])[0]
        parts_offset = 44
        points_offset = parts_offset + number_of_parts * 4
        parts = list(
            struct.unpack(
                f"<{number_of_parts}i",
                content[parts_offset:points_offset],
            )
        )
        points = [
            struct.unpack(
                "<2d",
                content[points_offset + index * 16 : points_offset + (index + 1) * 16],
            )
            for index in range(number_of_points)
        ]

        rings = []
        for part_index, start in enumerate(parts):
            end = parts[part_index + 1] if part_index + 1 < len(parts) else number_of_points
            rings.append(points[start:end])

        records.append(rings)
        offset = content_start + content_length

    return records


def _squared_distance(first, second):
    return (first[0] - second[0]) ** 2 + (first[1] - second[1]) ** 2


def _squared_segment_distance(point, start, end):
    segment_x = end[0] - start[0]
    segment_y = end[1] - start[1]
    segment_length_squared = segment_x * segment_x + segment_y * segment_y

    if segment_length_squared == 0:
        return _squared_distance(point, start)

    projection = (
        (point[0] - start[0]) * segment_x
        + (point[1] - start[1]) * segment_y
    ) / segment_length_squared
    projection = max(0.0, min(1.0, projection))
    closest = (
        start[0] + projection * segment_x,
        start[1] + projection * segment_y,
    )
    return _squared_distance(point, closest)


def _simplify_open_path(points, tolerance):
    if len(points) <= 2:
        return points

    tolerance_squared = tolerance * tolerance
    keep = {0, len(points) - 1}
    pending = [(0, len(points) - 1)]

    while pending:
        start_index, end_index = pending.pop()
        furthest_index = None
        furthest_distance = tolerance_squared

        for index in range(start_index + 1, end_index):
            distance = _squared_segment_distance(
                points[index], points[start_index], points[end_index]
            )
            if distance > furthest_distance:
                furthest_distance = distance
                furthest_index = index

        if furthest_index is not None:
            keep.add(furthest_index)
            pending.append((start_index, furthest_index))
            pending.append((furthest_index, end_index))

    return [point for index, point in enumerate(points) if index in keep]


def simplify_closed_ring(ring, tolerance):
    """Simplify a closed ring in the source CRS while preserving key corners."""
    points = []
    for point in ring:
        if not points or point != points[-1]:
            points.append(point)

    if len(points) > 1 and points[0] == points[-1]:
        points.pop()

    if tolerance <= 0 or len(points) <= 3:
        return points + points[:1]

    # A ring has no natural endpoints. Split it at a stable anchor and the most
    # distant vertex so simplification cannot flatten it across its interior.
    anchor_index = min(range(len(points)), key=lambda index: points[index])
    opposite_index = max(
        range(len(points)),
        key=lambda index: _squared_distance(points[index], points[anchor_index]),
    )

    if anchor_index > opposite_index:
        anchor_index, opposite_index = opposite_index, anchor_index

    first_half = points[anchor_index : opposite_index + 1]
    second_half = points[opposite_index:] + points[: anchor_index + 1]
    simplified = (
        _simplify_open_path(first_half, tolerance)[:-1]
        + _simplify_open_path(second_half, tolerance)[:-1]
    )

    if len(simplified) < 3:
        return points + points[:1]

    return simplified + simplified[:1]


def geometry_from_rings(rings, projector, simplify_tolerance=0):
    coordinates = []

    for ring in rings:
        map_ring = simplify_closed_ring(ring, simplify_tolerance)
        projected_ring = [projector.to_lonlat(x, y) for x, y in map_ring]
        if projected_ring and projected_ring[0] != projected_ring[-1]:
            projected_ring.append(projected_ring[0])
        if len(projected_ring) >= 4:
            coordinates.append(projected_ring)

    return {"type": "Polygon", "coordinates": coordinates}


def serialize_zone_for_map(zone):
    return {
        "zone_id": zone.zone_id,
        "official_code": zone.official_code,
        "zone_type": zone.zone_type,
        "zone_type_display": zone.get_zone_type_display(),
        "name": zone.name,
        "parent_id": zone.parent_id,
        "parent_name": zone.parent.name if zone.parent_id else None,
        "geometry": json.loads(zone.map_geometry),
    }


def write_cache(zone_type, zones):
    cache_dir = settings.BASE_DIR.parent / "Data" / "processed" / "geoestadistico"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"cdmx_{zone_type}.json"
    payload = {"zones": [serialize_zone_for_map(zone) for zone in zones]}
    cache_path.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return cache_path


def read_layer(directory, layer_name):
    shp_path = directory / f"{layer_name}.shp"
    dbf_path = directory / f"{layer_name}.dbf"

    if not shp_path.exists() or not dbf_path.exists():
        raise CommandError(f"No encontre los archivos completos para la capa {layer_name}.")

    records = read_dbf(dbf_path)
    polygons = read_shp_polygons(shp_path)

    if len(records) != len(polygons):
        raise CommandError(
            f"La capa {layer_name} tiene {len(records)} atributos y "
            f"{len(polygons)} geometrias."
        )

    return list(zip(records, polygons))


def save_zones(zones, batch_size):
    existing_ids = set(
        GeographicZone.objects.filter(
            zone_id__in=[zone.zone_id for zone in zones]
        ).values_list("zone_id", flat=True)
    )
    zones_to_create = [zone for zone in zones if zone.zone_id not in existing_ids]
    zones_to_update = [zone for zone in zones if zone.zone_id in existing_ids]

    update_fields = [
        "official_code",
        "zone_type",
        "name",
        "parent",
        "map_geometry",
        "properties",
    ]

    for start in range(0, len(zones_to_create), batch_size):
        batch = zones_to_create[start : start + batch_size]
        with transaction.atomic():
            GeographicZone.objects.bulk_create(
                batch,
                batch_size=len(batch),
            )

    for start in range(0, len(zones_to_update), batch_size):
        batch = zones_to_update[start : start + batch_size]
        with transaction.atomic():
            GeographicZone.objects.bulk_update(
                batch,
                fields=update_fields,
                batch_size=len(batch),
            )

    return len(zones_to_create), len(zones_to_update)


class Command(BaseCommand):
    help = "Ingesta alcaldias y AGEB de CDMX desde el Marco Geoestadistico 2025."

    def add_arguments(self, parser):
        default_directory = (
            settings.BASE_DIR.parent
            / "Data"
            / "raw"
            / "geoestadistico"
            / "09_ciudaddemexico"
            / "conjunto_de_datos"
        )
        parser.add_argument(
            "--data-dir",
            default=str(default_directory),
            help="Carpeta conjunto_de_datos del Marco Geoestadistico de CDMX.",
        )
        parser.add_argument(
            "--skip-rural-ageb",
            action="store_true",
            help="Importa solo AGEB urbanas.",
        )
        parser.add_argument(
            "--batch-size",
            default=50,
            type=int,
            help="Numero de zonas por lote de escritura.",
        )
        parser.add_argument(
            "--skip-db",
            action="store_true",
            help="Genera cache procesado sin escribir en la base de datos.",
        )
        parser.add_argument(
            "--municipality-simplify-meters",
            default=DEFAULT_MUNICIPALITY_SIMPLIFICATION_METERS,
            type=float,
            help=(
                "Tolerancia en metros para la copia de alcaldias usada por el mapa. "
                "La geometria oficial completa se conserva en la base de datos."
            ),
        )

    def handle(self, *args, **options):
        data_dir = Path(options["data_dir"])
        batch_size = options["batch_size"]
        municipality_simplify_meters = options["municipality_simplify_meters"]
        if not data_dir.exists():
            raise CommandError(f"No existe la carpeta: {data_dir}")
        if municipality_simplify_meters < 0:
            raise CommandError(
                "--municipality-simplify-meters no puede ser negativo."
            )

        projector = LambertMexicoProjector()
        municipality_zones = []

        for attributes, rings in read_layer(data_dir, "09mun"):
            official_code = str(attributes["CVEGEO"])
            zone_id = f"municipality:{official_code}"
            geometry = geometry_from_rings(rings, projector)
            map_geometry = geometry_from_rings(
                rings,
                projector,
                simplify_tolerance=municipality_simplify_meters,
            )
            municipality_zones.append(
                GeographicZone(
                    zone_id=zone_id,
                    official_code=official_code,
                    zone_type=GeographicZone.ZoneType.MUNICIPALITY,
                    name=attributes["NOMGEO"],
                    parent=None,
                    geometry=geometry,
                    map_geometry=json.dumps(map_geometry, separators=(",", ":")),
                    properties={
                        "import_source": SOURCE_KEY,
                        "layer": "09mun",
                        "cve_ent": attributes["CVE_ENT"],
                        "cve_mun": attributes["CVE_MUN"],
                        "map_simplification_meters": municipality_simplify_meters,
                    },
                )
            )

        if options["skip_db"]:
            created_municipalities = updated_municipalities = 0
            municipalities = {zone.official_code: zone for zone in municipality_zones}
        else:
            created_municipalities, updated_municipalities = save_zones(
                municipality_zones, batch_size
            )
            municipalities = {
                zone.official_code: zone
                for zone in GeographicZone.objects.filter(
                    zone_id__in=[zone.zone_id for zone in municipality_zones]
                )
            }

        ageb_layers = ["09a"]
        if not options["skip_rural_ageb"]:
            ageb_layers.append("09ar")

        ageb_zones = []
        for layer_name in ageb_layers:
            for attributes, rings in read_layer(data_dir, layer_name):
                municipality_code = f"{attributes['CVE_ENT']}{attributes['CVE_MUN']}"
                parent = municipalities.get(municipality_code)
                if parent is None:
                    raise CommandError(
                        f"No encontre alcaldia padre {municipality_code} para "
                        f"AGEB {attributes['CVEGEO']}."
                    )

                official_code = str(attributes["CVEGEO"])
                zone_id = f"ageb:{official_code}"
                ageb_kind = "rural" if layer_name == "09ar" else "urbana"
                name = f"AGEB {attributes['CVE_AGEB']} {ageb_kind} - {parent.name}"
                geometry = geometry_from_rings(rings, projector)
                ageb_zones.append(
                    GeographicZone(
                        zone_id=zone_id,
                        official_code=official_code,
                        zone_type=GeographicZone.ZoneType.AGEB,
                        name=name,
                        parent=parent,
                        geometry=geometry,
                        map_geometry=json.dumps(geometry, separators=(",", ":")),
                        properties={
                            "import_source": SOURCE_KEY,
                            "layer": layer_name,
                            "ageb_kind": ageb_kind,
                            "cve_ent": attributes["CVE_ENT"],
                            "cve_mun": attributes["CVE_MUN"],
                            "cve_loc": attributes.get("CVE_LOC"),
                            "cve_ageb": attributes["CVE_AGEB"],
                        },
                    )
                )

        if options["skip_db"]:
            created_agebs = updated_agebs = 0
        else:
            created_agebs, updated_agebs = save_zones(ageb_zones, batch_size)

        municipality_cache = write_cache("municipality", municipality_zones)
        ageb_cache = write_cache("ageb", ageb_zones)

        self.stdout.write(
            self.style.SUCCESS(
                "Ingesta geoestadistica lista: "
                f"{created_municipalities} alcaldias creadas, "
                f"{updated_municipalities} actualizadas, "
                f"{created_agebs} AGEB creadas y {updated_agebs} actualizadas."
            )
        )
        self.stdout.write(f"Cache alcaldias: {municipality_cache}")
        self.stdout.write(f"Cache AGEB: {ageb_cache}")
