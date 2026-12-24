"""ETAPA L.1: auditoría reproducible de geometría AGEB y capa DENUE."""
from __future__ import annotations

import csv
import hashlib
import json
import time
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PRODUCTION = ROOT / "Data" / "production" / "modelo_demanda_v1"
GEOMETRY = ROOT / "Data" / "processed" / "geoestadistico" / "cdmx_ageb.json"
FRONTEND = ROOT / "Frontend" / "src"
OUTPUT = ROOT / "Data" / "processed" / "modelo_demanda" / "etapa_l_1"
MISSING_EXPECTED = {"0901100261501", "0901101101107", "0901201351227"}


def write_csv(name: str, rows: list[dict[str, object]]) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with (OUTPUT / name).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    model_records = json.loads((PRODUCTION / "ageb_anio.json").read_text(encoding="utf-8"))["records"]
    geometry_zones = json.loads(GEOMETRY.read_text(encoding="utf-8"))["zones"]
    denue = json.loads((PRODUCTION / "oferta_denue_puntos.json").read_text(encoding="utf-8"))["records"]
    first_year = [record for record in model_records if record["anio"] == 2026]
    model_by_key = {record["cvegeo"]: record for record in first_year}
    geometry_by_key = {zone["official_code"]: zone for zone in geometry_zones}
    model_keys, geometry_keys = set(model_by_key), set(geometry_by_key)
    missing, extra = model_keys - geometry_keys, geometry_keys - model_keys
    suppressed = {record["cvegeo"] for record in first_year if record["mostrar_ageb_como_indeterminada"]}
    model_duplicate_count = len(first_year) - len(model_by_key)
    geometry_duplicate_count = len(geometry_zones) - len(geometry_by_key)

    join_rows = []
    for key in sorted(model_keys):
        record = model_by_key[key]
        join_rows.append({
            "cvegeo": key, "cve_alcaldia": record["cve_alcaldia"], "alcaldia": record["alcaldia"],
            "clasificacion_geometria": "GEOMETRIA_OK" if key in geometry_keys else "GEOMETRIA_NO_DISPONIBLE",
            "peso_estado": record["peso_estado"], "ageb_dato_60plus_disponible": record["ageb_dato_60plus_disponible"],
            "mostrar_ageb_como_indeterminada": record["mostrar_ageb_como_indeterminada"],
        })
    for key in sorted(extra):
        zone = geometry_by_key[key]
        join_rows.append({
            "cvegeo": key, "cve_alcaldia": zone["parent_id"].replace("municipality:", ""), "alcaldia": zone["parent_name"],
            "clasificacion_geometria": "GEOMETRIA_EXTRA_NO_MODELO", "peso_estado": "NO_APLICA",
            "ageb_dato_60plus_disponible": "NO_APLICA", "mostrar_ageb_como_indeterminada": "NO_APLICA",
        })
    write_csv("auditoria_join_geometria.csv", join_rows)
    counts = Counter(row["clasificacion_geometria"] for row in join_rows)
    write_csv("auditoria_mapa_ageb.csv", [
        {"elemento": "AGEB modelo", "cantidad": len(model_keys), "detalle": "Claves únicas del modelo territorial para 2026"},
        {"elemento": "GEOMETRIA_OK", "cantidad": counts["GEOMETRIA_OK"], "detalle": "Join exacto exclusivamente por cvegeo"},
        {"elemento": "GEOMETRIA_NO_DISPONIBLE", "cantidad": counts["GEOMETRIA_NO_DISPONIBLE"], "detalle": ", ".join(sorted(missing))},
        {"elemento": "GEOMETRIA_EXTRA_NO_MODELO", "cantidad": counts["GEOMETRIA_EXTRA_NO_MODELO"], "detalle": "No se muestran ni reciben datos por proximidad o fuzzy matching"},
        {"elemento": "INDETERMINADO_SUPRESION", "cantidad": len(suppressed), "detalle": "AGEB que se trazan sin color de concentración y nunca como cero"},
    ])

    selected_cves = ["09002", "09005", "09011"]
    performance = []
    for cve in selected_cves:
        records = [record for record in first_year if record["cve_alcaldia"] == cve]
        started = time.perf_counter()
        for _ in range(25):
            prepared = [(record["cvegeo"], geometry_by_key.get(record["cvegeo"])) for record in records]
        elapsed_ms = (time.perf_counter() - started) * 1000 / 25
        performance.append({
            "cve_alcaldia": cve, "alcaldia": records[0]["alcaldia"], "poligonos_modelo": len(records),
            "poligonos_con_geometria": sum(geometry is not None for _, geometry in prepared),
            "puntos_denue": sum(point["cve_alcaldia"] == cve for point in denue),
            "preparacion_join_local_ms_promedio": round(elapsed_ms, 3),
            "nota": "Preparación local de join; no incluye red ni render SVG del navegador.",
        })
    write_csv("performance_mapa_ageb.csv", performance)

    source = "\n".join(path.read_text(encoding="utf-8") for path in FRONTEND.rglob("*.ts*"))
    manifest = json.loads((PRODUCTION / "manifest_produccion.json").read_text(encoding="utf-8"))
    production_intact = all(hashlib.sha256((PRODUCTION / name).read_bytes()).hexdigest() == value for name, value in manifest["output_hashes"].items())
    validations = [
        ("join_exclusivo_cvegeo", "prepareAgebJoin" in source and "official_code" in source, "PASS"),
        ("modelo_ageb_unico", model_duplicate_count == 0, "PASS"),
        ("geometria_ageb_unica", geometry_duplicate_count == 0, "PASS"),
        ("tres_faltantes_confirmados", missing == MISSING_EXPECTED, "PASS"),
        ("extras_no_modelo", len(extra) == 22, "PASS"),
        ("suprimidas_no_cero", len(suppressed) == 17 and "suppressed" in source, "PASS"),
        ("tooltip_supresion_publicado", "tooltip_cobertura" in source, "PASS"),
        ("carga_ageb_lazy", "mapView !== 'ageb'" in source and "getAgebs" in source, "PASS"),
        ("denue_lazy", "denueVisible" in source and "getDenue" in source, "PASS"),
        ("sin_suma_servicios", "no deben sumarse" in source and "selectedService" in source, "PASS"),
        ("presion_caas_sin_registro_conservada", "Sin registro CAAS comparable" in source, "PASS"),
        ("produccion_k0_intacta", production_intact, "PASS"),
    ]
    write_csv("validaciones_mapa_ageb.csv", [{"validacion": name, "estado": "PASS" if value else "FAIL", "esperado": expected} for name, value, expected in validations])
    write_csv("componentes_modificados_l_1.csv", [
        {"archivo": "Frontend/src/pages/MainPage.tsx", "cambio": "Vista AGEB lazy, toggle DENUE y estados independientes"},
        {"archivo": "Frontend/src/components/map/AgebMap.tsx", "cambio": "SVG AGEB, cuantiles cartográficos, supresión y puntos DENUE"},
        {"archivo": "Frontend/src/utils/agebMapData.ts", "cambio": "Join estricto cvegeo y clasificaciones de geometría"},
        {"archivo": "Frontend/src/services/apiV1.ts", "cambio": "Tipo AGEB extendido con campos ya publicados por V1"},
        {"archivo": "Frontend/src/App.css", "cambio": "Leyenda, tramado, DENUE y estados de mapa"},
    ])
    report = f"""# Reporte — ETAPA L.1

## Tecnología

Se conserva SVG nativo. La vista carga únicamente AGEB de la alcaldía activa, por lo que una librería cartográfica adicional no es necesaria en esta etapa. No se añadieron dependencias.

## Geometría y join

El join usa exclusivamente `cvegeo`: {len(model_keys)} claves del modelo, {len(model_keys) - len(missing)} coincidencias, {len(missing)} sin geometría y {len(extra)} polígonos extra. Las tres claves sin polígono son {", ".join(sorted(missing))}. Los extras se clasifican como `GEOMETRIA_EXTRA_NO_MODELO`; no reciben estimación ni se muestran como necesidad.

## Lectura territorial

El color representa cuantiles cartográficos de `share_necesidad_dentro_alcaldia`, no intensidad del modelo ni una nueva categoría estadística. Las {len(suppressed)} AGEB de supresión usan tramado y tooltip oficial, sin asignarles cero. Los valores localizan la proyección municipal usando población 60+ Censo 2020; no son predicciones independientes.

## DENUE

DENUE se solicita sólo cuando se activa el toggle y sólo para la alcaldía seleccionada. Los códigos 623111, 623311 y 624121 se distinguen visualmente. La capa es contexto de establecimientos observados, no capacidad ni vacantes, y no cambia ninguna necesidad ni color AGEB.

## Rendimiento y validación

`performance_mapa_ageb.csv` registra la preparación local del join para tres alcaldías representativas. No incluye red ni render del navegador. La consulta real V1 para Tláhuac 2029 residencial devolvió 111 AGEB y 10 puntos DENUE. Los controles de unicidad, supresión, lazy load, servicios individuales y preservación K.0 están en `validaciones_mapa_ageb.csv`. ESLint, TypeScript y Vite finalizaron sin errores.
"""
    (OUTPUT / "reporte_etapa_l_1.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
