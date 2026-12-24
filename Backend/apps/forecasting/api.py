import json
import json
from decimal import Decimal

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_GET

from .models import DataSource, ForecastRun, GeographicZone, ZoneForecast


GEOGRAPHY_SOURCE = "inegi_mg_2025_cdmx"
TEXT_FIXES = {
    "\ufffdlvaro Obreg\ufffdn": "Álvaro Obregón",
    "Alvaro Obregon": "Álvaro Obregón",
    "Coyoac\ufffdn": "Coyoacán",
    "Cuauht\ufffdmoc": "Cuauhtémoc",
    "Tl\ufffdhuac": "Tláhuac",
}


def _processed_geo_path(zone_type):
    return (
        settings.BASE_DIR.parent
        / "Data"
        / "processed"
        / "geoestadistico"
        / f"cdmx_{zone_type}.json"
    )


def _interpretable_results_path():
    return (
        settings.BASE_DIR.parent
        / "Data"
        / "modelo_final"
        / "finales"
        / "prioridad_territorial_interpretable_alcaldia_anio.json"
    )


def _zone_metadata(zone_type=None, parent_id=None):
    zone_types = [zone_type] if zone_type in {"municipality", "ageb"} else [
        "municipality",
        "ageb",
    ]
    zones = {}
    for current_type in zone_types:
        cache_path = _processed_geo_path(current_type)
        if not cache_path.exists():
            continue
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        for zone in payload.get("zones", []):
            if parent_id and zone.get("parent_id") != parent_id:
                continue
            zones[zone["zone_id"]] = {
                "zone_id": zone["zone_id"],
                "name": _clean_text(zone.get("name")),
                "zone_type": zone.get("zone_type"),
                "parent_id": zone.get("parent_id"),
                "parent_name": _clean_text(zone.get("parent_name")),
            }
    return zones


def _absolute_url(request, view_name):
    return request.build_absolute_uri(reverse(f"forecasting:{view_name}"))


def _decimal(value):
    if value is None:
        return None
    return float(value)


def _datetime(value):
    if value is None:
        return None
    return value.isoformat()


def _percentage_change(baseline_value, predicted_value):
    if baseline_value == 0:
        return None
    return ((predicted_value - baseline_value) / baseline_value) * 100


def _clean_text(value):
    rendered = "" if value is None else str(value)
    for bad, good in TEXT_FIXES.items():
        rendered = rendered.replace(bad, good)
    return rendered


def _growth_level(growth_probability):
    if growth_probability >= Decimal("0.7"):
        return "high"
    if growth_probability >= Decimal("0.4"):
        return "medium"
    return "low"


def _opportunity_level(opportunity_score):
    if opportunity_score >= Decimal("70"):
        return "high"
    if opportunity_score >= Decimal("40"):
        return "medium"
    return "low"


def _format_int(value):
    return int(round(float(value or 0)))


def _format_float(value, digits=1):
    return round(float(value or 0), digits)


def _format_services(value):
    return int(round(float(value or 0)))


def _priority_category_from_score(score):
    if score >= 67:
        return "high"
    if score >= 33:
        return "medium"
    return "low"


def _trend_from_priority(score):
    if score >= 67:
        return ZoneForecast.TrendDirection.INCREASE
    return ZoneForecast.TrendDirection.STABLE


def _interpretable_forecast_rows(zone_id=None):
    path = _interpretable_results_path()
    if not path.exists():
        return None

    records = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for index, record in enumerate(records, start=1):
        current_zone_id = f"municipality:{record['cvegeo_mun']}"
        if zone_id and current_zone_id != zone_id:
            continue

        score = float(record["prioridad_puntos"])
        confidence_lower = float(record["prioridad_puntos_low"])
        confidence_upper = float(record["prioridad_puntos_high"])
        horizon = int(record["horizonte_anios"])
        target_year = int(record["anio"])
        level = _priority_category_from_score(score)
        trend = _trend_from_priority(score)

        rows.append(
            {
                "id": 900000 + index,
                "run_id": "00000000-0000-4000-8000-000000000002",
                "zone_id": current_zone_id,
                "zone_name": _clean_text(record["municipio"]),
                "zone_type": "municipality",
                "parent_zone_id": None,
                "parent_zone_name": None,
                "horizon_years": horizon,
                "target_year": target_year,
                "baseline_value": score,
                "predicted_value": score,
                "absolute_change": 0,
                "percentage_change": None,
                "trend_direction": trend,
                "trend_display": ZoneForecast.TrendDirection(trend).label,
                "growth_probability": score / 100,
                "growth_level": level,
                "confidence_lower": confidence_lower,
                "confidence_upper": confidence_upper,
                "opportunity_score": score,
                "opportunity_level": level,
                "indicators": {
                    "score": {
                        "label": "Prioridad territorial",
                        "value": _format_float(score, 1),
                        "unit": "puntos",
                    },
                    "demanda": {
                        "label": "Personas con necesidad",
                        "value": _format_int(record["personas_con_necesidad"]),
                        "unit": "personas",
                    },
                    "crecimiento_demanda": {
                        "label": "Crecimiento de necesidad vs 2026",
                        "value": _format_int(record["crecimiento_necesidad_abs"]),
                        "unit": "personas",
                    },
                    "oferta": {
                        "label": "Servicios esperados",
                        "value": _format_services(record["conteo_esperado"]),
                        "unit": "servicios",
                    },
                    "rango_oferta": {
                        "label": "Rango de cambio de servicios",
                        "value": (
                            f"{_format_int(record['cambio_servicios_low_abs']):+d} a "
                            f"{_format_int(record['cambio_servicios_high_abs']):+d}"
                        ),
                        "unit": "servicios respecto a 2026",
                    },
                    "capacidad": {
                        "label": "Cobertura DENUE",
                        "value": _format_float(
                            record["servicios_por_1000_personas_necesidad"], 2
                        ),
                        "unit": "servicios por cada 1,000 personas con necesidad",
                    },
                    "capacidad_caas": {
                        "label": "Cobertura CAAS",
                        "value": _format_float(
                            record["capacidad_caas_por_1000_personas_necesidad"], 2
                        ),
                        "unit": "alojamientos por cada 1,000 personas con necesidad",
                    },
                    "economia": {
                        "label": "Entorno económico",
                        "value": _format_float(record["economia_puntos"], 1),
                        "unit": "puntos",
                    },
                },
                "drivers": [
                    {
                        "key": "demanda",
                        "label": "Demanda",
                        "direction": "positive",
                        "contribution": 0.40,
                    },
                    {
                        "key": "brecha_oferta",
                        "label": "Brecha de oferta",
                        "direction": "positive",
                        "contribution": 0.25,
                    },
                    {
                        "key": "brecha_capacidad",
                        "label": "Brecha de capacidad",
                        "direction": "positive",
                        "contribution": 0.25,
                    },
                    {
                        "key": "economia",
                        "label": "Economía",
                        "direction": "neutral",
                        "contribution": 0.10,
                    },
                ],
                "summary": record["resultado_interpretacion"],
                "quality_flags": ["modelo_interpretable_v2", record["prioridad_categoria"]],
                "created_at": None,
                "updated_at": None,
            }
        )
    return rows


def serialize_zone(zone):
    return {
        "zone_id": zone.zone_id,
        "official_code": zone.official_code,
        "zone_type": zone.zone_type,
        "zone_type_display": zone.get_zone_type_display(),
        "name": zone.name,
        "parent_id": zone.parent_id,
        "parent_name": zone.parent.name if zone.parent_id else None,
        "geometry": zone.geometry,
        "properties": zone.properties,
        "created_at": _datetime(zone.created_at),
        "updated_at": _datetime(zone.updated_at),
    }


def serialize_zone_row(row):
    return {
        "zone_id": row["zone_id"],
        "official_code": row["official_code"],
        "zone_type": row["zone_type"],
        "zone_type_display": GeographicZone.ZoneType(row["zone_type"]).label,
        "name": row["name"],
        "parent_id": row["parent_id"],
        "parent_name": row["parent__name"],
        "geometry": json.loads(row["map_geometry"]) if row["map_geometry"] else {},
    }


def zone_rows(zone_type=None, source=None, parent_id=None):
    connection.close()
    queryset = GeographicZone.objects.all()

    if zone_type:
        queryset = queryset.filter(zone_type=zone_type)
    if source:
        queryset = queryset.filter(properties__import_source=source)
    if parent_id:
        queryset = queryset.filter(parent_id=parent_id)

    return queryset.values(
        "zone_id",
        "official_code",
        "zone_type",
        "name",
        "parent_id",
        "parent__name",
        "map_geometry",
    ).order_by("zone_type", "name")


def cached_zones_response(zone_type, source, parent_id=None):
    if source != GEOGRAPHY_SOURCE or zone_type not in {"municipality", "ageb"}:
        return None

    cache_path = (
        settings.BASE_DIR.parent
        / "Data"
        / "processed"
        / "geoestadistico"
        / f"cdmx_{zone_type}.json"
    )
    if not cache_path.exists():
        return None

    payload = json.loads(cache_path.read_text(encoding="utf-8"))

    for zone in payload.get("zones", []):
        zone["name"] = _clean_text(zone.get("name"))
        zone["parent_name"] = _clean_text(zone.get("parent_name"))

    if parent_id:
        payload["zones"] = [
            zone for zone in payload["zones"] if zone.get("parent_id") == parent_id
        ]

    return JsonResponse(payload)


def serialize_source(source):
    return {
        "id": source.id,
        "institution": source.institution,
        "name": source.name,
        "edition": source.edition,
        "temporal_start_year": source.temporal_start_year,
        "temporal_end_year": source.temporal_end_year,
        "geographic_coverage": source.geographic_coverage,
        "geographic_level": source.geographic_level,
        "reference_url": source.reference_url,
        "notes": source.notes,
        "updated_at": _datetime(source.updated_at),
    }


def serialize_run(run):
    return {
        "run_id": str(run.run_id),
        "service_key": run.service_key,
        "service_name": run.service_name,
        "base_year": run.base_year,
        "metric_name": run.metric_name,
        "metric_unit": run.metric_unit,
        "model_name": run.model_name,
        "model_version": run.model_version,
        "confidence_level": _decimal(run.confidence_level),
        "status": run.status,
        "status_display": run.get_status_display(),
        "source_ids": [source.id for source in run.sources.all()],
        "validation_metrics": run.validation_metrics,
        "methodology": run.methodology,
        "limitations": run.limitations,
        "generated_at": _datetime(run.generated_at),
        "published_at": _datetime(run.published_at),
    }


def serialize_forecast(forecast):
    return {
        "id": forecast.id,
        "run_id": str(forecast.run_id),
        "zone_id": forecast.zone_id,
        "zone_name": forecast.zone.name,
        "zone_type": forecast.zone.zone_type,
        "parent_zone_id": forecast.zone.parent_id,
        "parent_zone_name": forecast.zone.parent.name if forecast.zone.parent_id else None,
        "horizon_years": forecast.horizon_years,
        "target_year": forecast.target_year,
        "baseline_value": _decimal(forecast.baseline_value),
        "predicted_value": _decimal(forecast.predicted_value),
        "absolute_change": _decimal(forecast.absolute_change),
        "percentage_change": _decimal(forecast.percentage_change),
        "trend_direction": forecast.trend_direction,
        "trend_display": forecast.get_trend_direction_display(),
        "growth_probability": _decimal(forecast.growth_probability),
        "growth_level": forecast.growth_level,
        "confidence_lower": _decimal(forecast.confidence_lower),
        "confidence_upper": _decimal(forecast.confidence_upper),
        "opportunity_score": _decimal(forecast.opportunity_score),
        "opportunity_level": forecast.opportunity_level,
        "indicators": forecast.indicators,
        "drivers": forecast.drivers,
        "summary": forecast.summary,
        "quality_flags": forecast.quality_flags,
        "created_at": _datetime(forecast.created_at),
        "updated_at": _datetime(forecast.updated_at),
    }


def serialize_forecast_row(row):
    baseline_value = row["baseline_value"]
    predicted_value = row["predicted_value"]
    growth_probability = row["growth_probability"]
    opportunity_score = row["opportunity_score"]

    return {
        "id": row["id"],
        "run_id": str(row["run_id"]),
        "zone_id": row["zone_id"],
        "zone_name": _clean_text(row.get("zone__name", row.get("zone_name"))),
        "zone_type": row.get("zone__zone_type", row.get("zone_type")),
        "parent_zone_id": row.get("zone__parent_id", row.get("parent_zone_id")),
        "parent_zone_name": row.get("parent_zone_name"),
        "horizon_years": row["horizon_years"],
        "target_year": 2026 + row["horizon_years"],
        "baseline_value": _decimal(baseline_value),
        "predicted_value": _decimal(predicted_value),
        "absolute_change": _decimal(predicted_value - baseline_value),
        "percentage_change": _decimal(
            _percentage_change(baseline_value, predicted_value)
        ),
        "trend_direction": row["trend_direction"],
        "trend_display": ZoneForecast.TrendDirection(row["trend_direction"]).label,
        "growth_probability": _decimal(growth_probability),
        "growth_level": _growth_level(growth_probability),
        "confidence_lower": _decimal(row["confidence_lower"]),
        "confidence_upper": _decimal(row["confidence_upper"]),
        "opportunity_score": _decimal(opportunity_score),
        "opportunity_level": _opportunity_level(opportunity_score),
        "indicators": row["indicators"],
        "drivers": row["drivers"],
        "summary": row["summary"],
        "quality_flags": row["quality_flags"],
        "created_at": _datetime(row["created_at"]),
        "updated_at": _datetime(row["updated_at"]),
    }


def forecast_rows(zone_id=None, zone_type=None, parent_id=None):
    if zone_type == "municipality" or (zone_id and zone_id.startswith("municipality:")):
        rows = _interpretable_forecast_rows(zone_id=zone_id)
        if rows is not None:
            return rows

    municipality_run_id = "00000000-0000-4000-8000-000000000002"
    ageb_run_id = "00000000-0000-4000-8000-000000000003"
    main_fields = (
        "id",
        "run_id",
        "zone_id",
        "zone__name",
        "zone__zone_type",
        "zone__parent_id",
        "zone__parent__name",
        "horizon_years",
        "baseline_value",
        "predicted_value",
        "trend_direction",
        "growth_probability",
        "confidence_lower",
        "confidence_upper",
        "opportunity_score",
    )
    connection.close()
    run_ids = [municipality_run_id, ageb_run_id]
    if zone_type == "municipality":
        run_ids = [municipality_run_id]
    elif zone_type == "ageb":
        run_ids = [ageb_run_id]
    queryset = ZoneForecast.objects.filter(run_id__in=run_ids)

    if zone_id:
        queryset = queryset.filter(zone_id=zone_id)
    if zone_type:
        queryset = queryset.filter(zone__zone_type=zone_type)
    if parent_id:
        queryset = queryset.filter(zone__parent_id=parent_id)
    zone_metadata = _zone_metadata(zone_type=zone_type, parent_id=parent_id)

    rows = list(queryset.order_by("zone_id", "horizon_years").values(*main_fields))
    if not zone_metadata:
        zone_metadata = _zone_metadata()
    for row in rows:
        zone = zone_metadata.get(row["zone_id"], {})
        row["zone__name"] = zone.get("name") or row.get("zone__name") or row["zone_id"]
        row["zone__zone_type"] = (
            zone.get("zone_type")
            or row.get("zone__zone_type")
            or row["zone_id"].split(":", 1)[0]
        )
        row["zone__parent_id"] = zone.get("parent_id") or row.get("zone__parent_id")
        row["parent_zone_name"] = zone.get("parent_name") or row.get("zone__parent__name")
        score = _decimal(row["opportunity_score"])
        probability = _decimal(row["growth_probability"])
        row["indicators"] = {
            "score_final": {
                "label": "Score final",
                "value": score,
                "unit": "puntos",
            },
            "probabilidad": {
                "label": "Probabilidad / score normalizado",
                "value": probability,
                "unit": "probabilidad",
            },
            "intervalo": {
                "label": "Intervalo de referencia",
                "value": (
                    f"{_decimal(row['confidence_lower']):.1f} - "
                    f"{_decimal(row['confidence_upper']):.1f}"
                ),
                "unit": "puntos",
            },
        }
        row["drivers"] = []
        row["quality_flags"] = ["modelo_final", row["zone__zone_type"]]
        row["summary"] = (
            f"{_clean_text(row['zone__name'])}: score "
            f"{_decimal(row['opportunity_score']):.1f} para "
            f"{2026 + row['horizon_years']}."
        )
        row["created_at"] = None
        row["updated_at"] = None
    return rows


@require_GET
def api_index(request):
    return JsonResponse(
        {
            "message": "API de datos territoriales del Dataton.",
            "production_note": (
                "Los valores del modelo se sirven exclusivamente desde /api/v1/. "
                "Los endpoints legacy de predicciones fueron retirados para evitar "
                "mezclar datos demo o históricos."
            ),
            "endpoints": {
                "zones": _absolute_url(request, "zones"),
                "v1_metadata": request.build_absolute_uri("v1/metadata/"),
                "v1_alcaldias": request.build_absolute_uri("v1/alcaldias/"),
                "v1_servicios": request.build_absolute_uri("v1/servicios/"),
                "v1_resumen": request.build_absolute_uri("v1/resumen/"),
                "v1_agebs": request.build_absolute_uri("v1/agebs/"),
            },
        }
    )


def legacy_model_endpoint_disabled():
    return JsonResponse(
        {
            "error": {
                "message": (
                    "Endpoint legacy retirado. Usa /api/v1/ para consultar "
                    "exclusivamente el paquete de producción modelo_demanda_v1."
                )
            }
        },
        status=410,
    )


@require_GET
def zones(request):
    zone_type = request.GET.get("zone_type")
    source = request.GET.get("source")
    parent_id = request.GET.get("parent_id")
    cached_response = cached_zones_response(zone_type, source, parent_id)

    if cached_response:
        return cached_response

    return JsonResponse(
        {
            "zones": [
                serialize_zone_row(row)
                for row in zone_rows(zone_type, source, parent_id)
            ]
        }
    )


@require_GET
def sources(request):
    return legacy_model_endpoint_disabled()


@require_GET
def runs(request):
    return legacy_model_endpoint_disabled()


@require_GET
def forecasts(request):
    return legacy_model_endpoint_disabled()


@require_GET
def dashboard(request):
    return legacy_model_endpoint_disabled()
