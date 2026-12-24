"""ETAPA K.0 -- paquete de datos de producción para API y frontend.

Consolida salidas aprobadas sin recalcular modelos ni modificar etapas A--J.
Los JSON serializan no disponibles como null, nunca como cero.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Data/production/modelo_demanda_v1"
I1 = ROOT / "Data/processed/modelo_demanda/etapa_i_1/indicadores_finales_servicio_alcaldia.csv"
I1_TEXT = ROOT / "Data/processed/modelo_demanda/etapa_i_1/textos_interpretacion_ui.csv"
J1_WIDE = ROOT / "Data/processed/modelo_demanda/etapa_j_1/territorializacion_ageb_anio_wide.csv"
J11_UI = ROOT / "Data/processed/modelo_demanda/etapa_j_1_1/campos_ui_cobertura_ageb.csv"
J11_COVERAGE = ROOT / "Data/processed/modelo_demanda/etapa_j_1_1/cobertura_espacial_alcaldia.csv"
DENUE_FILTERED = ROOT / "Data/processed/denue/denue_cdmx_adultos_mayores_2026_limpio.csv"
DENUE_RAW = ROOT / "Data/raw/denue/denue_2026/conjunto_de_datos/denue_cdmx_adultos_mayores_2026.csv"
GEOMETRY_CANDIDATE = ROOT / "Data/processed/geoestadistico/cdmx_ageb.json"
VERSION = "1.0.0"
SERVICES = ("RESIDENCIAL", "PERSONAL_ENFERMERIA", "DIA_COMUNITARIO")
YEARS = (2026, 2027, 2029, 2031)
TOL = 1e-9


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def plain(value: Any) -> Any:
    """Recursively converts pandas/numpy/null-like values to strict JSON types."""
    if value is None or value is pd.NA:
        return None
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        number = float(value)
        return None if math.isnan(number) or math.isinf(number) else number
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    return value


def records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return [plain(row) for row in frame.to_dict(orient="records")]


def write_json(name: str, payload: dict[str, Any]) -> Path:
    path = OUT / name
    path.write_text(json.dumps(plain(payload), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return path


def write_csv(frame: pd.DataFrame, name: str) -> Path:
    path = OUT / name
    frame.to_csv(path, index=False, encoding="utf-8")
    return path


def check(rows: list[dict[str, Any]], name: str, value: Any, expected: Any,
          condition: bool, detail: str, status: str | None = None) -> None:
    rows.append({
        "validacion": name, "valor": plain(value), "esperado": plain(expected),
        "estado": status or ("PASS" if condition else "FAIL"), "detalle": detail,
    })


def catalog() -> pd.DataFrame:
    shared = [
        ("cve_alcaldia", "string", "alcaldía/AGEB", "todos", "Clave geoestadística de alcaldía.", "clave", "2020", "Usar como join municipal.", "No sustituye cvegeo."),
        ("alcaldia", "string", "alcaldía/AGEB", "todos", "Nombre de alcaldía.", "texto", "2020", "Etiqueta de visualización.", "No es clave de join."),
        ("anio", "integer", "alcaldía/AGEB", "todos", "Año objetivo de la proyección.", "año", "2026-2031", "Horizonte del modelo congelado.", "No es año de levantamiento censal."),
        ("servicio", "string", "alcaldía", "RESIDENCIAL/PERSONAL_ENFERMERIA/DIA_COMUNITARIO", "Modalidad de servicio.", "categoría", "2026-2031", "No se suman las modalidades.", "Servicios no mutuamente excluyentes."),
        ("necesidad_central", "number|null", "alcaldía", "todos", "Necesidad latente central aprobada.", "personas", "2026-2031", "Resultado del modelo alcaldía congelado.", "No es demanda efectiva ni uso observado."),
        ("necesidad_low", "number|null", "alcaldía", "todos", "Sensibilidad baja aprobada.", "personas", "2026-2031", "Escenario de sensibilidad.", "No es intervalo oficial."),
        ("necesidad_high", "number|null", "alcaldía", "todos", "Sensibilidad alta aprobada.", "personas", "2026-2031", "Escenario de sensibilidad.", "No es intervalo oficial."),
        ("share_60plus", "number|null", "alcaldía", "todos", "Participación de población 60+ en alcaldía.", "proporción", "proyección CONAPO", "Contexto demográfico municipal.", "No identifica personas con necesidad."),
        ("cambio_abs_vs_2026", "number|null", "alcaldía", "todos", "Cambio absoluto contra 2026.", "personas", "2026-2031", "Comparación con línea base 2026.", "No es tasa anual."),
        ("cambio_pct_vs_2026", "number|null", "alcaldía", "todos", "Cambio relativo contra 2026.", "proporción", "2026-2031", "Comparación con línea base 2026.", "Puede ser null si no aplica."),
        ("estado_tendencia", "string", "alcaldía", "todos", "Clasificación aprobada de cambio temporal.", "categoría", "2026-2031", "Etiqueta descriptiva.", "No es score nuevo."),
        ("intensidad_territorial", "string|null", "alcaldía", "todos", "Intensidad territorial aprobada en I.1.", "categoría", "2026-2031", "Contexto de prioridad territorial existente.", "No es predicción nueva."),
        ("percentil_intensidad", "number|null", "alcaldía", "todos", "Percentil de intensidad aprobado en I.1.", "percentil", "2026-2031", "Comparación entre alcaldías.", "No usar como valor absoluto."),
        ("calidad_evidencia", "string|null", "alcaldía", "todos", "Calidad de evidencia aprobada.", "categoría", "fuentes mixtas", "Comunica limitaciones de evidencia.", "No es precisión oficial INEGI."),
        ("presion_residencial", "number|null", "alcaldía", "RESIDENCIAL", "Presión potencial contra capacidad CAAS histórica.", "razón", "CAAS 2020", "Sólo nivel alcaldía.", "CAAS no es capacidad observada en 2026."),
        ("warning_capacidad_caas", "string|null", "alcaldía", "RESIDENCIAL", "Advertencia sobre capacidad CAAS.", "texto", "2020", "Leer junto a presión residencial.", "No extrapolar a AGEB."),
        ("cvegeo", "string", "AGEB", "todos", "Clave AGEB para join espacial.", "clave", "Censo 2020", "Unir con geometry_ageb.geojson cuando exista fuente completa.", "No usar como predicción independiente."),
        ("P_60YMAS", "integer|null", "AGEB", "todos", "Población 60+ censal observada.", "personas", "Censo 2020", "Base del ponderador de localización.", "null indica supresión; no equivale a cero."),
        ("POBTOT", "integer|null", "AGEB", "todos", "Población total censal.", "personas", "Censo 2020", "Contexto de tamaño AGEB.", "No usar para imputar P_60YMAS."),
        ("share_60plus_ageb", "number|null", "AGEB", "todos", "P60+ / POBTOT de AGEB.", "proporción", "Censo 2020", "Mide envejecimiento relativo local.", "No es share de necesidad."),
        ("residencial_central", "number|null", "AGEB", "RESIDENCIAL", "Localización territorial estimada de necesidad residencial.", "personas", "2026-2031", "Distribuye el total alcaldía por P60+.", "No es predicción AGEB independiente."),
        ("personal_central", "number|null", "AGEB", "PERSONAL_ENFERMERIA", "Localización territorial estimada de necesidad de personal.", "personas", "2026-2031", "Distribuye el total alcaldía por P60+.", "No es predicción AGEB independiente."),
        ("dia_central", "number|null", "AGEB", "DIA_COMUNITARIO", "Localización territorial estimada de día comunitario.", "personas", "2026-2031", "Distribuye el total alcaldía por P60+.", "No es predicción AGEB independiente."),
        ("peso_p60", "number|null", "AGEB", "todos", "Peso de P60+ normalizado dentro de alcaldía.", "proporción", "Censo 2020", "Los pesos observados suman 1 por alcaldía.", "null en supresión; no es cero."),
        ("peso_estado", "string", "AGEB", "todos", "Estado de disponibilidad P60+.", "categoría", "Censo 2020", "OBSERVADO o INDETERMINADO_SUPRESION.", "No imputar supresiones."),
        ("flag_cobertura_espacial_incompleta", "boolean", "AGEB", "todos", "Indica supresión P60+ en alguna AGEB de la alcaldía.", "booleano", "Censo 2020", "Advertencia municipal de cobertura.", "No modifica necesidades."),
        ("mostrar_ageb_como_indeterminada", "boolean", "AGEB", "todos", "Bandera UI para AGEB con P60+ suprimida.", "booleano", "Censo 2020", "Mostrar aviso, no cero.", "No estima población 60+."),
    ]
    return pd.DataFrame(shared, columns=["campo", "tipo", "nivel_geografico", "servicio", "descripcion", "unidad", "anio_referencia", "interpretacion", "limitacion"])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    required = (I1, I1_TEXT, J1_WIDE, J11_UI, J11_COVERAGE, DENUE_FILTERED, DENUE_RAW, GEOMETRY_CANDIDATE)
    for source in required:
        if not source.exists():
            raise FileNotFoundError(f"Falta insumo: {source}")
    input_hashes_before = {str(path.relative_to(ROOT)): sha256(path) for path in required}

    i1 = pd.read_csv(I1, dtype={"cve_alcaldia": "string"})
    i1_text = pd.read_csv(I1_TEXT, dtype={"cve_alcaldia": "string"})
    ageb = pd.read_csv(J1_WIDE, dtype={"cvegeo": "string", "cve_alcaldia": "string"})
    ui = pd.read_csv(J11_UI, dtype={"cvegeo": "string", "cve_alcaldia": "string"})
    coverage = pd.read_csv(J11_COVERAGE, dtype={"cve_alcaldia": "string"})
    denue = pd.read_csv(DENUE_FILTERED, dtype={"ID": "string", "Cve_Ent": "string", "Cve_Mun": "string"})
    denue_raw = pd.read_csv(DENUE_RAW, encoding="latin1", dtype={"id": "string", "cve_ent": "string", "cve_mun": "string"})

    if len(i1) != 192 or i1.duplicated(["cve_alcaldia", "servicio", "anio"]).any():
        raise ValueError("I.1 no tiene las 192 combinaciones alcaldía × servicio × año esperadas.")
    if set(i1.servicio) != set(SERVICES) or set(i1.anio) != set(YEARS):
        raise ValueError("I.1 no coincide con servicios/años congelados.")
    if len(ageb) != 9732 or ageb.duplicated(["cvegeo", "anio"]).any():
        raise ValueError("J.1 wide no tiene las 9,732 claves AGEB × año esperadas.")
    if len(ui) != 2433 or ui.cvegeo.duplicated().any():
        raise ValueError("J.1.1 UI no tiene las 2,433 AGEB únicas esperadas.")

    # Capa municipal de producción: subconjunto explícito, sin columnas de proceso.
    municipal_fields = [
        "cve_alcaldia", "alcaldia", "servicio", "anio", "necesidad_central", "necesidad_low", "necesidad_high",
        "share_60plus", "cambio_abs_vs_2026", "cambio_pct_vs_2026", "estado_tendencia", "intensidad_territorial",
        "percentil_intensidad", "calidad_evidencia", "presion_residencial", "intensidad_presion_residencial",
        "warning_capacidad_caas", "caas_sin_registro", "denominador_pequeno", "contexto_economico_parcial",
        "mediana_ingtrhog_laboral_semanal_ponderada", "media_ingtrhog_laboral_semanal_ponderada", "pct_ingreso_cero",
        "pct_ingreso_no_especificado", "pct_vive_solo_60plus", "indicador_pension", "indicador_apoyo", "indicador_remesas",
        "anio_referencia_proxy_hogar", "oferta_ce_contexto", "anio_referencia_ce",
    ]
    if missing := set(municipal_fields).difference(i1.columns):
        raise ValueError(f"Faltan campos aprobados I.1: {sorted(missing)}")
    municipal = i1[municipal_fields].sort_values(["cve_alcaldia", "servicio", "anio"]).reset_index(drop=True)
    write_json("alcaldia_servicio_anio.json", {
        "version": VERSION, "nivel_geografico": "alcaldía", "clave": ["cve_alcaldia", "servicio", "anio"], "records": records(municipal),
    })

    service_key = {"RESIDENCIAL": "residencial", "PERSONAL_ENFERMERIA": "personal_enfermeria", "DIA_COMUNITARIO": "dia_comunitario"}
    summary_records = []
    service_summary_fields = ["necesidad_central", "necesidad_low", "necesidad_high", "estado_tendencia", "intensidad_territorial", "percentil_intensidad", "calidad_evidencia"]
    for (cve, alcaldia, year), group in municipal.groupby(["cve_alcaldia", "alcaldia", "anio"], sort=True):
        row: dict[str, Any] = {"cve_alcaldia": cve, "alcaldia": alcaldia, "anio": int(year)}
        for service in SERVICES:
            item = group.loc[group.servicio.eq(service), service_summary_fields].iloc[0].to_dict()
            row[service_key[service]] = plain(item)
        summary_records.append(row)
    write_json("alcaldia_anio_resumen.json", {
        "version": VERSION, "nivel_geografico": "alcaldía", "clave": ["cve_alcaldia", "anio"], "records": summary_records,
        "nota": "No existe total de servicios: las tres modalidades no son mutuamente excluyentes.",
    })

    # Capa AGEB: une las banderas UI aprobadas; ningún null se transforma a cero.
    ui_fields = ["cvegeo", "ageb_dato_60plus_disponible", "mostrar_ageb_como_indeterminada", "tooltip_cobertura"]
    ageb = ageb.drop(columns=[c for c in ui_fields[1:] if c in ageb.columns]).merge(ui[ui_fields], on="cvegeo", how="left", validate="many_to_one")
    if ageb[ui_fields[1:]].isna().any().any():
        raise ValueError("Hay AGEB de J.1 sin campos UI de J.1.1.")
    ageb_fields = [
        "cvegeo", "cve_alcaldia", "alcaldia", "anio", "P_60YMAS", "POBTOT", "share_60plus_ageb",
        "residencial_central", "personal_central", "dia_central", "share_residencial_dentro_alcaldia",
        "share_personal_dentro_alcaldia", "share_dia_dentro_alcaldia", "peso_p60", "peso_estado",
        "flag_cobertura_espacial_incompleta", "ageb_dato_60plus_disponible", "mostrar_ageb_como_indeterminada", "tooltip_cobertura",
    ]
    if missing := set(ageb_fields).difference(ageb.columns):
        raise ValueError(f"Faltan campos en J.1 wide/UI: {sorted(missing)}")
    ageb = ageb[ageb_fields].sort_values(["cvegeo", "anio"]).reset_index(drop=True)
    write_json("ageb_anio.json", {
        "version": VERSION, "nivel_geografico": "AGEB urbana", "clave": ["cvegeo", "anio"], "records": records(ageb),
        "advertencia": "Los valores AGEB son localización territorial estimada de la necesidad, no predicciones independientes.",
    })

    # El archivo de geometría local no es completamente compatible con el
    # universo congelado J.1; por transparencia no se publica geometría parcial.
    geometry = json.loads(GEOMETRY_CANDIDATE.read_text(encoding="utf-8"))
    zones = geometry.get("zones", [])
    geometry_codes = {str(zone.get("official_code")) for zone in zones}
    ageb_codes = set(ageb.cvegeo.astype(str))
    geometry_intersection = len(geometry_codes & ageb_codes)
    geometry_missing = sorted(ageb_codes - geometry_codes)
    geometry_extra = len(geometry_codes - ageb_codes)

    # DENUE 2026 es el corte más reciente local, ya filtrado en el proyecto.
    raw_names = denue_raw[["id", "nom_estab", "nombre_act"]].rename(columns={"id": "ID", "nom_estab": "nombre", "nombre_act": "descripcion_scian"})
    denue = denue.merge(raw_names, on="ID", how="left", validate="one_to_one")
    if denue.nombre.isna().any():
        raise ValueError("No se encontraron nombres para todos los puntos DENUE filtrados 2026.")
    municipality_lookup = municipal[["cve_alcaldia", "alcaldia"]].drop_duplicates()
    denue["cve_alcaldia"] = denue.Cve_Ent.str.zfill(2) + denue.Cve_Mun.str.zfill(3)
    denue = denue.merge(municipality_lookup, on="cve_alcaldia", how="left", validate="many_to_one")
    denue_product = denue.rename(columns={"ID": "id", "Codigo_SCIAN": "codigo_scian", "Latitud": "lat", "Longitud": "lon", "Anio_Corte": "anio_referencia"})[
        ["id", "nombre", "codigo_scian", "descripcion_scian", "lat", "lon", "cve_alcaldia", "alcaldia", "anio_referencia"]
    ].sort_values("id").reset_index(drop=True)
    write_json("oferta_denue_puntos.json", {
        "version": VERSION, "nivel_geografico": "punto de establecimiento", "anio_referencia": 2026,
        "records": records(denue_product),
        "advertencia": "DENUE es una capa contextual de oferta; no modifica las predicciones ni representa plazas o capacidad instalada.",
    })

    i1_interpretations = i1_text.sort_values(["cve_alcaldia", "servicio", "anio"])
    tooltips = {
        "version": VERSION,
        "textos_estandar": {
            "necesidad_latente": "Estimación de personas con necesidad potencial del servicio. No representa demanda efectiva ni uso observado.",
            "tendencia": "Describe el cambio de la necesidad estimada frente a 2026 según las reglas aprobadas en I.1.",
            "intensidad": "Clasificación territorial aprobada para lectura comparativa. No es un score nuevo ni una prioridad automática.",
            "low_high": "Los valores LOW y HIGH son sensibilidad del proyecto. No son intervalos oficiales publicados por INEGI.",
            "presion_caas": "La presión residencial compara necesidad potencial con CAAS 2020 como benchmark histórico. No representa capacidad observada en 2026.",
            "denominador_pequeno": "El denominador CAAS es pequeño; la razón de presión debe interpretarse con cautela.",
            "caas_sin_registro": "No hay registro CAAS comparable para esta alcaldía. La presión residencial no está disponible.",
            "ageb_indeterminada": "Información de población 60+ suprimida en el Censo 2020. No se asignó una estimación territorial específica a esta AGEB.",
            "ingreso_laboral": "INGTRHOG laboral es un proxy de ingreso laboral reportado; no equivale al ingreso total del hogar ni a capacidad de pago observada.",
            "calidad_evidencia": "La calidad de evidencia resume las limitaciones de las fuentes y supuestos disponibles. No es una calificación oficial.",
        },
        "interpretaciones_alcaldia_i1_aprobadas": records(i1_interpretations),
    }
    write_json("tooltips_ui.json", tooltips)

    metadata = {
        "version_modelo": VERSION,
        "fecha_generacion_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "horizontes": list(YEARS),
        "servicios": list(SERVICES),
        "fuentes_principales": [
            {"fuente": "INEGI Censo 2020", "anio_referencia": 2020},
            {"fuente": "CONAPO", "anio_referencia": "Proyecciones 2026, 2027, 2029 y 2031"},
            {"fuente": "ENASIC", "anio_referencia": 2022},
            {"fuente": "CAAS/Alojamientos", "anio_referencia": "2015/2020"},
            {"fuente": "Censos Económicos", "anio_referencia": "2018/2023"},
            {"fuente": "DENUE", "anio_referencia": 2026},
        ],
        "advertencias": [
            "ENASIC nacional se transporta a CDMX como supuesto del modelo.",
            "CAAS 2020 es un benchmark histórico, no capacidad observada en 2026.",
            "INGTRHOG laboral no es ingreso total del hogar.",
            "AGEB es territorialización, no predicción independiente.",
            "Los servicios no son mutuamente excluyentes y no deben sumarse.",
            "null significa no disponible o indeterminado; no debe mostrarse como cero.",
        ],
        "geometria_ageb": {
            "estado": "NO_PUBLICADA_INCOMPATIBLE", "fuente_inspeccionada": str(GEOMETRY_CANDIDATE.relative_to(ROOT)),
            "ageb_j1": len(ageb_codes), "coincidentes": geometry_intersection, "faltantes": geometry_missing,
            "geometrias_adicionales": geometry_extra,
            "requerimiento": "Conseguir geometría oficial de AGEB urbanas CDMX compatible con las 2,433 claves J.1 antes de publicar mapa poligonal completo.",
        },
    }
    write_json("metadata_modelo.json", metadata)
    write_csv(catalog(), "catalogo_api_produccion.csv")

    validation_rows: list[dict[str, Any]] = []
    check(validation_rows, "version", VERSION, "1.0.0", VERSION == "1.0.0", "Primera versión congelada de producción.")
    check(validation_rows, "alcaldia_servicio_anio_registros", len(municipal), 192, len(municipal) == 192, "16 alcaldías × 3 servicios × 4 años.")
    check(validation_rows, "alcaldia_anio_resumen_registros", len(summary_records), 64, len(summary_records) == 64, "16 alcaldías × 4 años, sin total de servicios.")
    check(validation_rows, "ageb_anio_registros", len(ageb), 9732, len(ageb) == 9732, "2,433 AGEB × 4 años.")
    check(validation_rows, "ageb_ui_join", int(ageb.tooltip_cobertura.isna().sum()), 0, ageb.tooltip_cobertura.notna().all(), "Todas las AGEB reciben bandera/tooltip J.1.1.")
    check(validation_rows, "ageb_indeterminadas", int(ageb.mostrar_ageb_como_indeterminada.sum() / len(YEARS)), 17, int(ageb.mostrar_ageb_como_indeterminada.sum() / len(YEARS)) == 17, "17 AGEB preservadas como indeterminadas en cada año.")
    indeterminate = ageb.mostrar_ageb_como_indeterminada
    check(validation_rows, "ageb_indeterminadas_null", int(ageb.loc[indeterminate, ["P_60YMAS", "peso_p60", "residencial_central", "personal_central", "dia_central"]].notna().sum().sum()), 0, ageb.loc[indeterminate, ["P_60YMAS", "peso_p60", "residencial_central", "personal_central", "dia_central"]].isna().all().all(), "No se convierte null en cero.")
    check(validation_rows, "denue_2026_registros", len(denue_product), len(denue), len(denue_product) == len(denue), "Corte DENUE más reciente disponible y filtrado en el proyecto.")
    check(validation_rows, "denue_coordenadas", int(denue_product[["lat", "lon"]].isna().sum().sum()), 0, denue_product[["lat", "lon"]].notna().all().all(), "Puntos DENUE con latitud/longitud.")
    check(validation_rows, "geometry_ageb_completa", geometry_intersection, len(ageb_codes), geometry_intersection == len(ageb_codes), "No se genera GeoJSON de producción: la geometría local no cubre todas las claves J.1.", status="NO_DISPONIBLE" if geometry_intersection != len(ageb_codes) else "PASS")
    # Reconciliación de capa municipal publicada contra I.1 y AGEB contra alcaldía.
    source_totals = i1.groupby(["cve_alcaldia", "servicio", "anio"], as_index=False)["necesidad_central"].sum().rename(columns={"necesidad_central": "origen"})
    published_totals = municipal.groupby(["cve_alcaldia", "servicio", "anio"], as_index=False)["necesidad_central"].sum().rename(columns={"necesidad_central": "produccion"})
    municipal_delta = source_totals.merge(published_totals, on=["cve_alcaldia", "servicio", "anio"], validate="one_to_one")
    municipal_error = float((municipal_delta.origen - municipal_delta.produccion).abs().max())
    check(validation_rows, "totales_alcaldia_iguales_i1", municipal_error, f"<= {TOL}", municipal_error <= TOL, "Capa municipal de producción reproduce I.1.")
    ageb_long = ageb.melt(id_vars=["cve_alcaldia", "anio"], value_vars=["residencial_central", "personal_central", "dia_central"], var_name="modalidad", value_name="necesidad_ageb")
    ageb_long["servicio"] = ageb_long.modalidad.map({"residencial_central": "RESIDENCIAL", "personal_central": "PERSONAL_ENFERMERIA", "dia_central": "DIA_COMUNITARIO"})
    ageb_totals = ageb_long.groupby(["cve_alcaldia", "servicio", "anio"], as_index=False).necesidad_ageb.sum()
    compare = source_totals.merge(ageb_totals, on=["cve_alcaldia", "servicio", "anio"], validate="one_to_one")
    ageb_error = float((compare.origen - compare.necesidad_ageb).abs().max())
    check(validation_rows, "conservacion_ageb_a_alcaldia", ageb_error, f"<= {TOL}", ageb_error <= TOL, "AGEB publicado reproduce total central de cada alcaldía/servicio/año.")
    for source in required:
        relative = str(source.relative_to(ROOT))
        check(validation_rows, f"hash_intacto::{source.name}", sha256(source), input_hashes_before[relative], sha256(source) == input_hashes_before[relative], "Insumo congelado sin modificación.")
    validations = pd.DataFrame(validation_rows)
    write_csv(validations, "validaciones_produccion.csv")
    if validations.loc[validations.estado.eq("FAIL")].shape[0]:
        raise RuntimeError("Falló una validación crítica de producción.")

    output_paths = [path for path in OUT.iterdir() if path.is_file() and path.name not in {"manifest_produccion.json", "README.md"}]
    sizes = {path.name: path.stat().st_size for path in sorted(output_paths)}
    manifest = {
        "version": VERSION,
        "input_hashes": input_hashes_before,
        "output_hashes": {path.name: sha256(path) for path in sorted(output_paths)},
        "output_bytes": sizes,
        "geometry_ageb": metadata["geometria_ageb"],
    }
    write_json("manifest_produccion.json", manifest)

    readme = f"""# Modelo de demanda v{VERSION}: paquete de producción

## Propósito

Estos son los únicos archivos que API y frontend deben consumir. No dependan de carpetas intermedias A--J. El modelo estadístico, los resultados municipales y la territorialización AGEB están congelados en esta versión.

## Archivos y joins

- `alcaldia_servicio_anio.json`: una fila por `cve_alcaldia` × `servicio` × `anio`.
- `alcaldia_anio_resumen.json`: una fila por `cve_alcaldia` × `anio`, con objetos separados para las tres modalidades. No hay total de servicios.
- `ageb_anio.json`: una fila por `cvegeo` × `anio`; join de datos espacial por `cvegeo` cuando haya geometría oficial completa.
- `oferta_denue_puntos.json`: puntos DENUE 2026 ya filtrados en el proyecto; capa contextual que no modifica necesidad.
- `metadata_modelo.json`, `tooltips_ui.json` y `catalogo_api_produccion.csv`: contrato, advertencias y definiciones.

## Años y servicios

Horizontes: 2026, 2027, 2029 y 2031. Servicios: RESIDENCIAL, PERSONAL_ENFERMERIA y DIA_COMUNITARIO. No son mutuamente excluyentes: nunca sumar sus necesidades.

## Semántica de null

`null` significa no disponible o indeterminado. Nunca debe sustituirse por cero. En particular, `P_60YMAS`, pesos y necesidades de las 17 AGEB con supresión censal permanecen `null` y la UI debe usar el tooltip correspondiente.

## Advertencias de interpretación

Las necesidades AGEB son localización territorial estimada de las proyecciones de alcaldía mediante población 60+ del Censo 2020, no predicciones independientes. La estructura espacial se mantiene fija como supuesto 2026--2031. ENASIC nacional se transporta a CDMX como supuesto. CAAS 2020 es benchmark histórico. INGTRHOG laboral no es ingreso total del hogar.

## Geometría

No se incluyó `geometry_ageb.geojson`: la geometría local inspeccionada coincide con {geometry_intersection} de {len(ageb_codes)} AGEB J.1 y no permite un mapa poligonal completo. Antes de activar dicho mapa, incorporar una geometría oficial de AGEB urbanas CDMX compatible con las claves faltantes: {', '.join(geometry_missing)}.

## Ejemplos

Buscar la necesidad municipal residencial de 2029 con `cve_alcaldia`, `servicio = RESIDENCIAL` y `anio = 2029`. Para la capa AGEB, filtrar `ageb_anio.json` por `anio`, respetar `mostrar_ageb_como_indeterminada` y nunca mostrar un `null` como cero.
"""
    (OUT / "README.md").write_text(readme, encoding="utf-8")
    # Actualiza el manifiesto tras escribir README para que todos los outputs
    # publicables, salvo el manifiesto auto-referencial, tengan checksum.
    final_output_paths = [path for path in OUT.iterdir() if path.is_file() and path.name != "manifest_produccion.json"]
    manifest["output_hashes"] = {path.name: sha256(path) for path in sorted(final_output_paths)}
    manifest["output_bytes"] = {path.name: path.stat().st_size for path in sorted(final_output_paths)}
    write_json("manifest_produccion.json", manifest)
    print(f"ETAPA K.0 completada: {OUT}")


if __name__ == "__main__":
    main()
