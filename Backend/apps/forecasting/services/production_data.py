"""Consulta de los artefactos congelados de producción v1.

No calcula ni transforma métricas del modelo. La caché es local al proceso:
reiniciar el proceso es el mecanismo deliberado para recargar una nueva versión
de producción aprobada.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from django.conf import settings


PRODUCTION_DIR_CANDIDATES = (
    settings.BASE_DIR / "Data" / "production" / "modelo_demanda_v1",
    settings.BASE_DIR.parent / "Data" / "production" / "modelo_demanda_v1",
)
VALID_YEARS = frozenset({2026, 2027, 2029, 2031})
VALID_SERVICES = frozenset({"RESIDENCIAL", "PERSONAL_ENFERMERIA", "DIA_COMUNITARIO"})
SERVICE_FIELDS = {
    "RESIDENCIAL": ("residencial_central", "share_residencial_dentro_alcaldia"),
    "PERSONAL_ENFERMERIA": ("personal_central", "share_personal_dentro_alcaldia"),
    "DIA_COMUNITARIO": ("dia_central", "share_dia_dentro_alcaldia"),
}


class ProductionDataError(ValueError):
    """Error de contrato o disponibilidad del paquete de producción."""


@lru_cache(maxsize=None)
def load_json(filename: str):
    """Carga una fuente K.0 una vez por proceso, preservando JSON null."""
    path = next(
        (candidate / filename for candidate in PRODUCTION_DIR_CANDIDATES if (candidate / filename).exists()),
        PRODUCTION_DIR_CANDIDATES[0] / filename,
    )
    if not path.exists():
        raise ProductionDataError(f"No existe el archivo de producción: {filename}.")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProductionDataError(f"JSON inválido en producción: {filename}.") from exc


def clear_cache():
    """Utilidad de pruebas; no se expone mediante API."""
    load_json.cache_clear()
    interpretable_municipality_index.cache_clear()


def _records(filename: str):
    payload = load_json(filename)
    records = payload.get("records")
    if not isinstance(records, list):
        raise ProductionDataError(f"El archivo {filename} no contiene records.")
    return records


def metadata():
    return load_json("metadata_modelo.json")


def tooltips():
    return load_json("tooltips_ui.json")


def municipality_records():
    return _records("alcaldia_servicio_anio.json")


def interpretable_municipality_records():
    payload = load_json("prioridad_territorial_interpretable_alcaldia_anio.json")
    if isinstance(payload, list):
        return payload
    records = payload.get("records")
    if not isinstance(records, list):
        raise ProductionDataError(
            "El archivo prioridad_territorial_interpretable_alcaldia_anio.json no contiene records."
        )
    return records


@lru_cache(maxsize=None)
def interpretable_municipality_index():
    return {
        (record["cvegeo_mun"], record["anio"]): record
        for record in interpretable_municipality_records()
    }


def enrich_municipality_record(record):
    interpretable = interpretable_municipality_index().get(
        (record["cve_alcaldia"], record["anio"])
    )
    if not interpretable:
        return record
    return {**record, **interpretable}


def municipalities():
    unique = {
        (record["cve_alcaldia"], record["alcaldia"])
        for record in municipality_records()
    }
    return [
        {"cve_alcaldia": cve, "alcaldia": name}
        for cve, name in sorted(unique)
    ]


def has_municipality(cve: str) -> bool:
    return any(item["cve_alcaldia"] == cve for item in municipalities())


def validate_year(value: str | None, *, required: bool = False):
    if value in (None, ""):
        if required:
            raise ProductionDataError("El parámetro year es obligatorio.")
        return None
    try:
        year = int(value)
    except (TypeError, ValueError) as exc:
        raise ProductionDataError("year debe ser 2026, 2027, 2029 o 2031.") from exc
    if year not in VALID_YEARS:
        raise ProductionDataError("year debe ser 2026, 2027, 2029 o 2031.")
    return year


def validate_service(value: str | None, *, required: bool = False):
    if value in (None, ""):
        if required:
            raise ProductionDataError("El parámetro service es obligatorio.")
        return None
    if value not in VALID_SERVICES:
        raise ProductionDataError(
            "service debe ser RESIDENCIAL, PERSONAL_ENFERMERIA o DIA_COMUNITARIO."
        )
    return value


def municipality_detail(cve: str, year: int | None = None, service: str | None = None):
    if not has_municipality(cve):
        return None
    return [
        enrich_municipality_record(record)
        for record in municipality_records()
        if record["cve_alcaldia"] == cve
        and (year is None or record["anio"] == year)
        and (service is None or record["servicio"] == service)
    ]


def municipality_summary(cve: str, year: int):
    if not has_municipality(cve):
        return None
    records = _records("alcaldia_anio_resumen.json")
    return next(
        (
            record
            for record in records
            if record["cve_alcaldia"] == cve and record["anio"] == year
        ),
        None,
    )


def ageb_records(cve: str, year: int, service: str | None = None):
    if not has_municipality(cve):
        return None
    records = [
        record
        for record in _records("ageb_anio.json")
        if record["cve_alcaldia"] == cve and record["anio"] == year
    ]
    if service is None:
        return records
    need_field, share_field = SERVICE_FIELDS[service]
    common_fields = (
        "cvegeo", "cve_alcaldia", "alcaldia", "anio", "P_60YMAS", "POBTOT",
        "share_60plus_ageb", "peso_estado", "flag_cobertura_espacial_incompleta",
        "ageb_dato_60plus_disponible", "mostrar_ageb_como_indeterminada", "tooltip_cobertura",
    )
    return [
        {
            **{field: record[field] for field in common_fields},
            "servicio": service,
            "necesidad_central": record[need_field],
            "share_necesidad_dentro_alcaldia": record[share_field],
        }
        for record in records
    ]


def denue_records(cve: str | None = None, codigo_scian: str | None = None):
    records = _records("oferta_denue_puntos.json")
    if cve is not None and not has_municipality(cve):
        return None
    return [
        record
        for record in records
        if (cve is None or record["cve_alcaldia"] == cve)
        and (codigo_scian is None or str(record["codigo_scian"]) == codigo_scian)
    ]
