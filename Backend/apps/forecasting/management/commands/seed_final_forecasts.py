import csv
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.forecasting.models import (
    DataSource,
    ForecastRun,
    GeographicZone,
    ZoneForecast,
)


MUNICIPAL_RUN_ID = UUID("00000000-0000-4000-8000-000000000002")
AGEB_RUN_ID = UUID("00000000-0000-4000-8000-000000000003")
DEMO_RUN_IDS = [
    UUID("00000000-0000-4000-8000-000000000001"),
    MUNICIPAL_RUN_ID,
    AGEB_RUN_ID,
]

TEXT_FIXES = {
    "\ufffdlvaro Obreg\ufffdn": "Álvaro Obregón",
    "Alvaro Obregon": "Álvaro Obregón",
    "Coyoac\ufffdn": "Coyoacán",
    "Cuauht\ufffdmoc": "Cuauhtémoc",
    "Tlalpan": "Tlalpan",
    "Tl\ufffdhuac": "Tláhuac",
}


def repo_root() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "Data").exists() and (parent / "Backend").exists():
            return parent
    raise CommandError("No se encontro la raiz del repositorio.")


def decimal_from_float(value, places="0.0001") -> Decimal:
    if value in (None, ""):
        return Decimal("0")
    return Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def pct_score(value) -> Decimal:
    return (decimal_from_float(value) * Decimal("100")).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP
    )


def probability(value) -> Decimal:
    val = decimal_from_float(value, "0.00001")
    if val < 0:
        return Decimal("0.00000")
    if val > 1:
        return Decimal("1.00000")
    return val


def text(row, key, default=""):
    value = row.get(key, default)
    if value is None:
        return default
    return str(value)


def clean_text(value):
    rendered = "" if value is None else str(value)
    for bad, good in TEXT_FIXES.items():
        rendered = rendered.replace(bad, good)
    return rendered


def trend_from_classification(classification):
    if classification == "alta_prioridad":
        return ZoneForecast.TrendDirection.INCREASE
    if classification == "prioridad_baja":
        return ZoneForecast.TrendDirection.STABLE
    return ZoneForecast.TrendDirection.STABLE


def confidence_bounds(score_0_100: Decimal, geographic_certainty: str):
    margin_by_certainty = {
        "ALTA": Decimal("8.0000"),
        "MEDIA": Decimal("12.0000"),
        "MEDIA_BAJA": Decimal("18.0000"),
    }
    margin = margin_by_certainty.get(geographic_certainty, Decimal("12.0000"))
    lower = max(Decimal("0.0000"), score_0_100 - margin)
    upper = min(Decimal("100.0000"), score_0_100 + margin)
    return lower.quantize(Decimal("0.0001")), upper.quantize(Decimal("0.0001"))


def load_csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


class Command(BaseCommand):
    help = (
        "Reemplaza datos demo por resultados finales de poblacion, servicios "
        "y economia para el dashboard."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--skip-ageb",
            action="store_true",
            help="Carga solo alcaldias; omite predicciones AGEB.",
        )
        parser.add_argument(
            "--skip-geography",
            action="store_true",
            help=(
                "No actualiza geometria ni zonas. Usar cuando la base ya tiene "
                "alcaldias y AGEB reales cargadas."
            ),
        )

    @transaction.atomic
    def handle(self, *args, **options):
        raise CommandError(
            "seed_final_forecasts fue retirado porque usa score_final_* anterior. "
            "El producto debe consumir exclusivamente el paquete congelado "
            "Data/production/modelo_demanda_v1 mediante /api/v1/."
        )

        root = repo_root()
        final_dir = root / "Data" / "modelo_final" / "finales"
        municipality_csv = final_dir / "score_final_alcaldia_anio.csv"
        ageb_csv = final_dir / "score_final_ageb_anio.csv"

        if not municipality_csv.exists():
            raise CommandError(f"No existe {municipality_csv}")
        if not options["skip_ageb"] and not ageb_csv.exists():
            raise CommandError(f"No existe {ageb_csv}")

        if not options["skip_geography"]:
            self.load_geography(root, include_ageb=not options["skip_ageb"])
        self.remove_demo_data()
        sources = self.upsert_sources()
        municipality_rows = load_csv(municipality_csv)
        municipal_count = self.seed_municipal_run(municipality_rows, sources)

        ageb_count = 0
        if not options["skip_ageb"]:
            ageb_rows = load_csv(ageb_csv)
            ageb_count = self.seed_ageb_run(ageb_rows, sources)

        self.stdout.write(
            self.style.SUCCESS(
                "Datos finales cargados: "
                f"{municipal_count} predicciones municipales y "
                f"{ageb_count} predicciones AGEB."
            )
        )

    def load_geography(self, root: Path, include_ageb: bool):
        geo_dir = root / "Data" / "processed" / "geoestadistico"
        municipality_path = geo_dir / "cdmx_municipality.json"
        ageb_path = geo_dir / "cdmx_ageb.json"

        if not municipality_path.exists():
            raise CommandError(f"No existe {municipality_path}")

        municipalities = json.loads(municipality_path.read_text(encoding="utf-8"))[
            "zones"
        ]
        municipality_objects = {}
        for zone in municipalities:
            obj, _ = GeographicZone.objects.update_or_create(
                zone_id=zone["zone_id"],
                defaults={
                    "official_code": zone["official_code"],
                    "zone_type": GeographicZone.ZoneType.MUNICIPALITY,
                    "name": clean_text(zone["name"]),
                    "parent": None,
                    "geometry": zone.get("geometry") or {},
                    "map_geometry": json.dumps(
                        zone.get("geometry") or {}, ensure_ascii=False
                    ),
                    "properties": {
                        "import_source": "inegi_mg_2025_cdmx",
                        "source_file": "Data/processed/geoestadistico/cdmx_municipality.json",
                    },
                },
            )
            municipality_objects[obj.zone_id] = obj

        if not include_ageb:
            return

        if not ageb_path.exists():
            raise CommandError(f"No existe {ageb_path}")

        agebs = json.loads(ageb_path.read_text(encoding="utf-8"))["zones"]
        for zone in agebs:
            parent = municipality_objects.get(zone["parent_id"])
            if parent is None:
                parent = GeographicZone.objects.filter(zone_id=zone["parent_id"]).first()
            if parent is None:
                continue

            GeographicZone.objects.update_or_create(
                zone_id=zone["zone_id"],
                defaults={
                    "official_code": zone["official_code"],
                    "zone_type": GeographicZone.ZoneType.AGEB,
                    "name": clean_text(zone["name"]),
                    "parent": parent,
                    "geometry": zone.get("geometry") or {},
                    "map_geometry": json.dumps(
                        zone.get("geometry") or {}, ensure_ascii=False
                    ),
                    "properties": {
                        "import_source": "inegi_mg_2025_cdmx",
                        "source_file": "Data/processed/geoestadistico/cdmx_ageb.json",
                    },
                },
            )

    def remove_demo_data(self):
        ForecastRun.objects.filter(run_id__in=DEMO_RUN_IDS).delete()
        GeographicZone.objects.filter(zone_id__startswith="ageb:demo-").delete()
        GeographicZone.objects.filter(zone_id__startswith="municipality:demo-").delete()
        GeographicZone.objects.filter(properties__is_demo=True).delete()

    def upsert_sources(self):
        source_specs = [
            {
                "institution": "INEGI",
                "name": "Marco Geoestadistico",
                "edition": "2025 Ciudad de Mexico",
                "temporal_start_year": 2025,
                "temporal_end_year": 2025,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "Alcaldia y AGEB",
                "reference_url": "https://www.inegi.org.mx/",
                "notes": "Geometria consumida desde Data/processed/geoestadistico.",
            },
            {
                "institution": "INEGI",
                "name": "Censo de Poblacion y Vivienda",
                "edition": "2020",
                "temporal_start_year": 2020,
                "temporal_end_year": 2020,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "Alcaldia y AGEB",
                "notes": "Base de poblacion, necesidad funcional y territorializacion AGEB.",
            },
            {
                "institution": "CONAPO / INEGI",
                "name": "Proyecciones de poblacion adulta mayor",
                "edition": "2026-2031",
                "temporal_start_year": 2026,
                "temporal_end_year": 2031,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "Alcaldia",
                "notes": "Usada para demanda poblacional proyectada.",
            },
            {
                "institution": "INEGI",
                "name": "DENUE servicios para adultos mayores",
                "edition": "2019, 2022, 2024 y 2026",
                "temporal_start_year": 2019,
                "temporal_end_year": 2026,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "Establecimiento y alcaldia",
                "notes": "Usado en el score de servicios con identidad longitudinal robusta.",
            },
            {
                "institution": "INEGI",
                "name": "CAAS alojamiento y asistencia social",
                "edition": "2015 y 2020",
                "temporal_start_year": 2015,
                "temporal_end_year": 2020,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "Alcaldia",
                "notes": "Usado como componente de capacidad formal en servicios.",
            },
            {
                "institution": "INEGI",
                "name": "Censos Economicos servicios para adultos mayores",
                "edition": "2019 y 2024",
                "temporal_start_year": 2019,
                "temporal_end_year": 2024,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "Alcaldia",
                "notes": "Usado como escalar economico fijo por alcaldia.",
            },
        ]
        sources = []
        for spec in source_specs:
            source, _ = DataSource.objects.update_or_create(
                institution=spec["institution"],
                name=spec["name"],
                edition=spec["edition"],
                defaults=spec,
            )
            sources.append(source)
        return sources

    def seed_municipal_run(self, rows, sources):
        run = ForecastRun.objects.create(
            run_id=MUNICIPAL_RUN_ID,
            service_key="older-adult-services",
            service_name="Servicios para personas adultas mayores",
            base_year=2026,
            metric_name="Score integrado de prioridad territorial",
            metric_unit="puntos 0-100",
            model_name="Modelo integrado poblacion-servicios-economia",
            model_version="final-integrado-alcaldia-v1",
            confidence_level=Decimal("0.950"),
            status=ForecastRun.Status.DRAFT,
            validation_metrics={
                "filas": len(rows),
                "horizontes": [2027, 2029, 2031],
                "formula": "0.50*poblacion_score + 0.30*servicios_score + 0.20*economia_score",
                "score_en_rango": True,
                "fuente_resultado": "Data/modelo_final/finales/score_final_alcaldia_anio.csv",
            },
            methodology=(
                "Integra percentiles de demanda poblacional, score de servicios "
                "DENUE+CAAS y probabilidad economica territorial. Los resultados "
                "se expresan como score relativo 0-100 por alcaldia y horizonte."
            ),
            limitations=(
                "El score es comparativo. Economia se usa como escalar fijo por "
                "alcaldia porque no hay serie anual suficiente."
            ),
        )
        run.sources.set(sources)

        zones = {
            zone.official_code: zone
            for zone in GeographicZone.objects.filter(
                zone_type=GeographicZone.ZoneType.MUNICIPALITY
            )
        }
        forecasts = []
        missing = set()

        for row in rows:
            code = text(row, "cvegeo_mun").zfill(5)
            zone = zones.get(code)
            if not zone:
                missing.add(code)
                continue

            score = pct_score(row["score_final"])
            lower, upper = confidence_bounds(score, text(row, "certeza_geografica"))
            horizon = int(row["anio"]) - 2026
            growth = probability(row["score_final"])

            forecasts.append(
                ZoneForecast(
                    run=run,
                    zone=zone,
                    horizon_years=horizon,
                    baseline_value=score,
                    predicted_value=score,
                    trend_direction=trend_from_classification(
                        text(row, "clasificacion_final")
                    ),
                    growth_probability=growth,
                    confidence_lower=lower,
                    confidence_upper=upper,
                    opportunity_score=score.quantize(Decimal("0.01")),
                    indicators={
                        "score_final": self.indicator("Score final", score, "puntos"),
                        "poblacion_score": self.indicator(
                            "Poblacion", pct_score(row["poblacion_score"]), "puntos"
                        ),
                        "servicios_score": self.indicator(
                            "Servicios", pct_score(row["servicios_score"]), "puntos"
                        ),
                        "economia_score": self.indicator(
                            "Economia", pct_score(row["economia_score"]), "puntos"
                        ),
                        "probabilidad_expansion_servicios": self.indicator(
                            "Probabilidad expansion servicios",
                            probability(row["probabilidad_expansion_servicios"]),
                            "probabilidad",
                        ),
                        "probabilidad_deficit_servicios": self.indicator(
                            "Probabilidad deficit servicios",
                            probability(row["probabilidad_deficit_servicios"]),
                            "probabilidad",
                        ),
                        "poblacion_necesidad_total_referencia": self.indicator(
                            "Necesidad poblacional de referencia",
                            decimal_from_float(
                                row["poblacion_necesidad_total_referencia"]
                            ),
                            "personas equivalentes",
                        ),
                        "clasificacion_final": {
                            "label": "Clasificacion final",
                            "value": text(row, "clasificacion_final"),
                            "unit": "",
                        },
                    },
                    drivers=self.drivers(row),
                    summary=(
                        f"{clean_text(text(row, 'municipio'))} tiene clasificacion "
                        f"{text(row, 'clasificacion_final')} en {row['anio']} "
                        "segun la integracion de poblacion, servicios y economia."
                    ),
                    quality_flags=[
                        "modelo_final",
                        "nivel_alcaldia",
                        text(row, "certeza_geografica", "ALTA"),
                    ],
                )
            )

        if missing:
            self.stdout.write(
                self.style.WARNING(
                    "Alcaldias sin zona en DB: " + ", ".join(sorted(missing))
                )
            )

        ZoneForecast.objects.bulk_create(forecasts, batch_size=500)
        run.status = ForecastRun.Status.PUBLISHED
        run.save()
        return len(forecasts)

    def seed_ageb_run(self, rows, sources):
        run = ForecastRun.objects.create(
            run_id=AGEB_RUN_ID,
            service_key="older-adult-services",
            service_name="Servicios para personas adultas mayores",
            base_year=2026,
            metric_name="Score integrado AGEB de prioridad territorial",
            metric_unit="puntos 0-100",
            model_name="Modelo integrado con territorializacion AGEB",
            model_version="final-integrado-ageb-v1",
            confidence_level=Decimal("0.850"),
            status=ForecastRun.Status.DRAFT,
            validation_metrics={
                "filas": len(rows),
                "horizontes": [2027, 2029, 2031],
                "score_en_rango": True,
                "fuente_resultado": "Data/modelo_final/finales/score_final_ageb_anio.csv",
                "nota": (
                    "Poblacion territorializada a AGEB; servicios y economia "
                    "heredados desde alcaldia."
                ),
            },
            methodology=(
                "Desagrega la senal poblacional a AGEB y combina servicios y "
                "economia heredados del nivel alcaldia. Sirve para visualizacion "
                "territorial fina con menor certeza."
            ),
            limitations=(
                "Servicios y economia no son predicciones directas a AGEB. "
                "La capa AGEB debe interpretarse como orientacion territorial."
            ),
        )
        run.sources.set(sources)

        zones = {
            zone.official_code: zone
            for zone in GeographicZone.objects.filter(zone_type=GeographicZone.ZoneType.AGEB)
        }
        forecasts = []
        missing = set()

        for row in rows:
            code = text(row, "cvegeo").zfill(13)
            zone = zones.get(code)
            if not zone:
                missing.add(code)
                continue

            score = pct_score(row["score_final"])
            certainty = text(row, "certeza_geografica", "MEDIA_BAJA")
            lower, upper = confidence_bounds(score, certainty)
            horizon = int(row["anio"]) - 2026

            flags = ["modelo_final", "nivel_ageb", certainty]
            if text(row, "flag_cobertura_espacial_incompleta").lower() == "true":
                flags.append("cobertura_espacial_incompleta")

            forecasts.append(
                ZoneForecast(
                    run=run,
                    zone=zone,
                    horizon_years=horizon,
                    baseline_value=score,
                    predicted_value=score,
                    trend_direction=trend_from_classification(
                        text(row, "clasificacion_final")
                    ),
                    growth_probability=probability(row["score_final"]),
                    confidence_lower=lower,
                    confidence_upper=upper,
                    opportunity_score=score.quantize(Decimal("0.01")),
                    indicators={
                        "score_final": self.indicator("Score final", score, "puntos"),
                        "poblacion_score": self.indicator(
                            "Poblacion AGEB",
                            pct_score(row["poblacion_score"]),
                            "puntos",
                        ),
                        "servicios_score": self.indicator(
                            "Servicios heredados de alcaldia",
                            pct_score(row["servicios_score"]),
                            "puntos",
                        ),
                        "economia_score": self.indicator(
                            "Economia heredada de alcaldia",
                            pct_score(row["economia_score"]),
                            "puntos",
                        ),
                        "necesidad_ageb_total_referencia": self.indicator(
                            "Necesidad AGEB de referencia",
                            decimal_from_float(
                                row["necesidad_ageb_total_referencia"]
                            ),
                            "personas equivalentes",
                        ),
                        "share_60plus_ageb": self.indicator(
                            "Proporcion 60+ AGEB",
                            probability(row["share_60plus_ageb"]),
                            "proporcion",
                        ),
                        "certeza_geografica": {
                            "label": "Certeza geografica",
                            "value": certainty,
                            "unit": "",
                        },
                    },
                    drivers=[
                        {
                            "key": "poblacion_score",
                            "label": "Demanda poblacional territorializada",
                            "direction": "positive",
                            "contribution": 0.50,
                        },
                        {
                            "key": "servicios_score",
                            "label": "Servicios heredados desde alcaldia",
                            "direction": "context",
                            "contribution": 0.30,
                        },
                        {
                            "key": "economia_score",
                            "label": "Economia heredada desde alcaldia",
                            "direction": "context",
                            "contribution": 0.20,
                        },
                    ],
                    summary=(
                        f"AGEB en {clean_text(text(row, 'alcaldia'))} con clasificacion "
                        f"{text(row, 'clasificacion_final')} en {row['anio']}. "
                        "Servicios y economia se heredan desde alcaldia."
                    ),
                    quality_flags=flags,
                )
            )

        if missing:
            preview = ", ".join(sorted(missing)[:10])
            self.stdout.write(
                self.style.WARNING(
                    f"AGEB sin zona en DB: {len(missing)}. Ejemplos: {preview}"
                )
            )

        ZoneForecast.objects.bulk_create(forecasts, batch_size=1000)
        run.status = ForecastRun.Status.PUBLISHED
        run.save()
        return len(forecasts)

    def indicator(self, label, value, unit):
        if isinstance(value, Decimal):
            rendered = float(value)
        else:
            rendered = value
        return {"label": label, "value": rendered, "unit": unit}

    def drivers(self, row):
        return [
            {
                "key": "poblacion_score",
                "label": "Demanda poblacional",
                "direction": "positive",
                "contribution": 0.50,
            },
            {
                "key": "servicios_score",
                "label": "Oferta y capacidad de servicios",
                "direction": "context",
                "contribution": 0.30,
            },
            {
                "key": "economia_score",
                "label": "Entorno economico",
                "direction": "context",
                "contribution": 0.20,
            },
        ]
