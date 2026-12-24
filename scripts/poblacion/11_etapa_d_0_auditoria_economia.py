"""ETAPA D.0: auditoría de Censos Económicos y jerarquía SCIAN.

Diagnóstico en modo de sólo lectura respecto a las fuentes y salidas existentes.
No corrige filtros, no reescribe tablas económicas ni genera demanda.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "Data" / "raw" / "censos_economicos"
PROC_DIR = ROOT / "Data" / "processed" / "censos_economicos"
OUTPUT = ROOT / "Data" / "modelo_poblacion" / "etapa_d_0"
YEARS = (2019, 2024)
RAMAS = ("6231", "6233", "6241")
CLASES_ACTUALES = ("623111", "623311", "624121")
METRICS = ("UE", "A111A", "A700A", "A800A", "H001A", "J000A", "UTILIDAD")
RAW_METRICS = METRICS[:-1]
ALCALDIAS = tuple(f"{value:03d}" for value in range(2, 18))
NOMBRES = {"002": "Azcapotzalco", "003": "Coyoacán", "004": "Cuajimalpa de Morelos", "005": "Gustavo A. Madero", "006": "Iztacalco", "007": "Iztapalapa", "008": "La Magdalena Contreras", "009": "Milpa Alta", "010": "Álvaro Obregón", "011": "Tláhuac", "012": "Tlalpan", "013": "Xochimilco", "014": "Benito Juárez", "015": "Cuauhtémoc", "016": "Miguel Hidalgo", "017": "Venustiano Carranza"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def level(code: str) -> str:
    return {4: "RAMA", 5: "SUBRAMA", 6: "CLASE"}.get(len(str(code)), "OTRO") if str(code).isdigit() else "ETIQUETA"


def numeric(frame: pd.DataFrame, columns: tuple[str, ...]) -> pd.DataFrame:
    result = frame.copy()
    for column in columns:
        result[column] = pd.to_numeric(result[column], errors="coerce").fillna(0.0)
    return result


def aggregate(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.groupby("E04", as_index=False)[list(METRICS)].sum()
    return out.set_index("E04").reindex(ALCALDIAS, fill_value=0.0).reset_index()


def main() -> None:
    validation_rows: list[dict[str, str]] = []
    all_audit: list[pd.DataFrame] = []
    source_hashes: dict[str, str] = {}
    dimensions: dict[str, list[int]] = {}
    source_details: dict[int, dict[str, object]] = {}

    for year in YEARS:
        raw_path = RAW_DIR / str(year) / f"tr_ce_cdmx_{year}.csv"
        dict_path = RAW_DIR / str(year) / f"diccionario_de_datos_ce{year}.csv"
        processed_path = PROC_DIR / f"tr_ce_cdmx_adultos_mayores_{year}.csv"
        for path in (raw_path, dict_path, processed_path):
            add_validation(validation_rows, f"existe_{year}_{path.stem}", path.exists(), str(path.relative_to(ROOT)))
            source_hashes[str(path.relative_to(ROOT)).replace("\\", "/")] = sha256(path)
        raw = pd.read_csv(raw_path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        dictionary = pd.read_csv(dict_path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        processed = pd.read_csv(processed_path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        dimensions[str(year)] = [int(raw.shape[0]), int(raw.shape[1]), int(dictionary.shape[0]), int(dictionary.shape[1]), int(processed.shape[0]), int(processed.shape[1])]
        add_validation(validation_rows, f"esquema_raw_{year}", set(["E04", "SECTOR", "SUBSECTOR", "RAMA", "SUBRAMA", "CLASE", "ID_ESTRATO", "CODIGO", *RAW_METRICS]).issubset(raw.columns), "raw contiene geografía, jerarquía SCIAN, estrato y métricas")

        selected = raw[raw["RAMA"].isin(RAMAS) & raw["ID_ESTRATO"].eq("")].copy()
        selected["nivel_scian"] = selected["CODIGO"].map(level)
        selected = numeric(selected, RAW_METRICS)
        selected["UTILIDAD"] = selected["A800A"] - selected["A700A"]
        selected_alcaldia = selected[selected["E04"].isin(ALCALDIAS)].copy()
        class_only = selected_alcaldia[selected_alcaldia["CODIGO"].isin(CLASES_ACTUALES)].copy()
        all_levels = aggregate(selected_alcaldia)
        consistent = aggregate(class_only)
        level_counts = (selected_alcaldia.groupby(["E04", "nivel_scian"]).size().unstack(fill_value=0)
                        .reindex(ALCALDIAS, fill_value=0).rename(columns={"RAMA": "filas_rama", "SUBRAMA": "filas_subrama", "CLASE": "filas_clase"}).reset_index())
        class_counts = class_only.groupby("E04").size().reindex(ALCALDIAS, fill_value=0).rename("filas_clase_objetivo").reset_index()
        rows_per_level = selected_alcaldia.groupby("nivel_scian").size().to_dict()
        add_validation(validation_rows, f"filas_actuales_{year}", len(selected) == len(processed), f"raw filtrado={len(selected)}; intermedio actual={len(processed)}")
        add_validation(validation_rows, f"tres_niveles_scian_{year}", set(["RAMA", "SUBRAMA", "CLASE"]).issubset(set(selected["nivel_scian"])), f"niveles: {rows_per_level}")
        add_validation(validation_rows, f"sin_duplicado_real_misma_clave_{year}", not selected_alcaldia.duplicated(["E04", "CODIGO", "ID_ESTRATO"]).any(), "no hay repetición de la misma alcaldía+código+estrato; las repeticiones observadas son jerárquicas")

        # Reproduce la lógica de 04: el intermedio procesado se suma sin usar CODIGO.
        processed_num = numeric(processed[processed["E04"].isin(ALCALDIAS)], RAW_METRICS)
        processed_num["UTILIDAD"] = pd.to_numeric(processed_num["UTILIDAD"], errors="coerce").fillna(0.0)
        pipeline = aggregate(processed_num)
        metric_match = all(np.isclose(pipeline[metric].sum(), all_levels[metric].sum(), atol=1e-8) for metric in METRICS)
        add_validation(validation_rows, f"intermedio_reproduce_raw_{year}", metric_match, "sumas del intermedio igualan raw con RAMA 6231/6233/6241 e ID_ESTRATO vacío")

        merged = (all_levels.merge(consistent, on="E04", suffixes=("_pipeline_actual", "_solo_clase"))
                  .merge(level_counts, on="E04").merge(class_counts, on="E04"))
        merged["anio"] = year
        merged["municipio"] = merged["E04"].map(NOMBRES)
        merged["cvegeo_mun"] = "09" + merged["E04"]
        for metric in METRICS:
            current, clean = f"{metric}_pipeline_actual", f"{metric}_solo_clase"
            merged[f"{metric}_diferencia_potencial"] = merged[current] - merged[clean]
            merged[f"{metric}_multiplicador_potencial"] = np.where(merged[clean].ne(0), merged[current] / merged[clean], np.nan)
        all_audit.append(merged)
        source_details[year] = {"raw_rows": len(raw), "raw_columns": len(raw.columns), "dictionary_rows": len(dictionary), "processed_rows": len(processed), "selected_rows": len(selected), "selected_rows_alcaldias": len(selected_alcaldia), "class_rows_alcaldias": len(class_only), "levels": rows_per_level, "codes": selected.groupby(["RAMA", "CODIGO", "nivel_scian"]).size().reset_index(name="filas").to_dict(orient="records")}

    hierarchy = pd.concat(all_audit, ignore_index=True)
    # Reproduce tabla final actual contra las sumas del pipeline, sin sobrescribirla.
    final_path = PROC_DIR / "economia_adultos_mayores_alcaldia_2019_2024.csv"
    add_validation(validation_rows, "existe_tabla_final_actual", final_path.exists(), str(final_path.relative_to(ROOT)))
    final = pd.read_csv(final_path, encoding="utf-8-sig")
    add_validation(validation_rows, "tabla_final_16_alcaldias", len(final) == 16 and final["cvegeo_mun"].nunique() == 16, f"filas={len(final)}; claves únicas={final['cvegeo_mun'].nunique()}")
    final["E04"] = final["cve_mun"].astype(str).str.zfill(3)
    mapping = {"UE": "ue", "A111A": "produccion_bruta_total", "A700A": "gastos_totales", "A800A": "ingresos_totales", "H001A": "personal_ocupado_total", "J000A": "remuneraciones", "UTILIDAD": "utilidad"}
    final_base_columns = [f"{name}_{year}" for name in mapping.values() for year in YEARS]
    final_pct_columns = [column for column in final.columns if column.endswith("_cambio_pct_2019_2024")]
    final_base_na = int(final[final_base_columns].apply(pd.to_numeric, errors="coerce").isna().sum().sum())
    final_base_zero = int(final[final_base_columns].apply(pd.to_numeric, errors="coerce").eq(0).sum().sum())
    final_pct_na = int(final[final_pct_columns].apply(pd.to_numeric, errors="coerce").isna().sum().sum())
    add_validation(validation_rows, "tabla_final_na_y_ceros_cuantificados", True, f"NA en métricas base={final_base_na}; ceros en métricas base={final_base_zero}; NA en cambios porcentuales={final_pct_na}")
    reproducible = True
    for year in YEARS:
        part = hierarchy[hierarchy["anio"].eq(year)].set_index("E04")
        expected = final.set_index("E04")
        for raw_metric, clean_metric in mapping.items():
            reproducible &= bool(np.allclose(part[f"{raw_metric}_pipeline_actual"].reindex(expected.index).to_numpy(), pd.to_numeric(expected[f"{clean_metric}_{year}"], errors="coerce").to_numpy(), equal_nan=True, atol=1e-8))
    add_validation(validation_rows, "tabla_final_reproducible_desde_intermedio", reproducible, "04_tabla_final_economia suma todas las filas del intermedio por alcaldía")
    add_validation(validation_rows, "doble_conteo_detectado", bool((hierarchy["UE_pipeline_actual"] > hierarchy["UE_solo_clase"]).any()), "pipeline suma rama + subrama + clase; 6241 agrega además actividades fuera del alcance")

    variable_rows = [
        ["UE", "Unidades económicas", "conteo", "OFERTA_CAPACIDAD", "Sí, con misma clase SCIAN y sin mezclar niveles", "No monetaria; no es plazas, camas ni ocupación", "Conservar sólo tras reconstruir a nivel clase"],
        ["H001A", "Personal ocupado total", "personas", "OFERTA_CAPACIDAD", "Sí, conceptualmente, condicionado a misma clase/cobertura", "No mide cuidadores, horas, camas ni atención a adultos mayores", "Conservar sólo tras reconstruir a nivel clase"],
        ["J000A", "Remuneraciones totales", "millones de pesos", "COSTO_LABORAL", "NOMINAL_NO_DEFLACTADA", "Remuneración de personal del establecimiento, no ingreso del hogar", "No usar en cambios reales hasta deflactar"],
        ["A111A", "Producción bruta total", "millones de pesos", "ACTIVIDAD_SECTORIAL", "NOMINAL_NO_DEFLACTADA", "Actividad/producción del establecimiento, no demanda ni gasto de hogares", "No usar en cambios reales hasta deflactar"],
        ["A700A", "Total de gastos", "millones de pesos", "CONTEXTO", "NOMINAL_NO_DEFLACTADA", "Erogaciones del establecimiento; no precio o gasto de consumidores", "NO_UTILIZAR_AUN para capacidad de pago"],
        ["A800A", "Total de ingresos", "millones de pesos", "INGRESO_PROVEEDOR", "NOMINAL_NO_DEFLACTADA", "Ingreso del establecimiento/proveedor, no ingreso del hogar", "No usar como capacidad de pago"],
        ["UTILIDAD", "A800A − A700A, derivada por el proyecto", "millones de pesos", "NO_UTILIZAR_AUN", "NOMINAL_NO_DEFLACTADA; no variable oficial independiente", "Margen contable simplificado; no equivale necesariamente a utilidad económica", "Reconstruir y documentar antes de usar"],
        ["remuneracion_por_persona", "J000A / H001A, derivada por el proyecto", "millones de pesos por persona", "COSTO_LABORAL", "NOMINAL_NO_DEFLACTADA", "Promedio del establecimiento; no salario individual ni ingreso del hogar", "No comparar en términos reales sin deflactor"],
    ]
    inventory = pd.DataFrame(variable_rows, columns=["variable", "descripcion", "unidad", "naturaleza_economica", "comparabilidad_2019_2024", "limitacion", "recomendacion_d0"])
    comparability = inventory[["variable", "unidad", "comparabilidad_2019_2024", "limitacion"]].copy()
    comparability["referencia_ce2019"] = "Resultados CE 2019: actividad económica de 2018; SCIAN México 2018"
    comparability["referencia_ce2024"] = "Resultados CE 2024: actividad económica de 2023; SCIAN México 2023"
    comparability["scian_correspondencia"] = "623111, 623311 y 624121 mantienen código y título en SCIAN 2018/2023; concordancia oficial no está en workspace"

    validation = pd.DataFrame(validation_rows)
    if not validation["estado"].eq("PASS").all():
        raise RuntimeError("La auditoría D.0 tiene validaciones fallidas; no se escriben resultados")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    inventory.to_csv(OUTPUT / "inventario_variables_economicas.csv", index=False, encoding="utf-8-sig")
    hierarchy.to_csv(OUTPUT / "auditoria_jerarquia_scian.csv", index=False, encoding="utf-8-sig")
    comparability.to_csv(OUTPUT / "comparabilidad_2019_2024.csv", index=False, encoding="utf-8-sig")
    hash_after = {path: sha256(ROOT / path) for path in source_hashes}
    add_validation(validation_rows, "integridad_fuentes", source_hashes == hash_after, "hashes de raw, diccionarios e intermedios sin cambios")
    validation = pd.DataFrame(validation_rows)
    validation.to_csv(OUTPUT / "validaciones_etapa_d_0.csv", index=False, encoding="utf-8-sig")

    totals = hierarchy.groupby("anio", as_index=False)[[f"{metric}_pipeline_actual" for metric in METRICS] + [f"{metric}_solo_clase" for metric in METRICS]].sum()
    total_lines = []
    for row in totals.itertuples(index=False):
        total_lines.append(f"| {row.anio} | {getattr(row, 'UE_pipeline_actual'):,.0f} | {getattr(row, 'UE_solo_clase'):,.0f} | {getattr(row, 'UE_pipeline_actual') / getattr(row, 'UE_solo_clase'):.2f}× | {getattr(row, 'A800A_pipeline_actual'):,.3f} | {getattr(row, 'A800A_solo_clase'):,.3f} | {getattr(row, 'A800A_pipeline_actual') / getattr(row, 'A800A_solo_clase'):.2f}× |")
    final_value_note = f"En la tabla final actual, las métricas base contienen {final_base_na} NA y {final_base_zero} ceros. El script 04 convierte valores no numéricos o faltantes de entrada a cero antes de agrupar; por ello, un cero final puede representar cero publicado o un faltante convertido. Los cambios porcentuales contienen {final_pct_na} NA; si ese campo tuviera NA, requeriría distinguirse de la lógica de denominador cero del cálculo original."
    report = "\n".join([
        "# ETAPA D.0 — auditoría de Censos Económicos y capa económica", "", "## Resultado central", "", "**Sí existe doble/triple conteo y además expansión de alcance.** Los scripts 02 y 02_2 filtran por `RAMA in {6231, 6233, 6241}` e `ID_ESTRATO` vacío, pero no filtran filas a `CODIGO in {623111, 623311, 624121}`. Para los códigos no coincidentes sólo vacían `CODIGO` y aun así escriben la fila. Después, 04 suma todas las filas del intermedio por alcaldía sin usar el código SCIAN.", "", "Por ello, 6231 y 6233 se suman en rama, subrama y clase (tres representaciones jerárquicas de la misma actividad). Para 6241 se suma la rama completa, sus subramas y sus clases: incorpora tanto jerarquía solapada como actividades ajenas, incluidas niñez/juventud, autoayuda en adicciones y otros servicios de orientación social. No se detectaron duplicados reales con la misma combinación alcaldía+CODIGO+ID_ESTRATO; la repetición es jerárquica. Las clases distintas bajo una misma subrama son desagregación legítima, pero no se deben sumar junto con su total superior.", "", "## Magnitud nacional dentro de las 16 alcaldías", "", "| Año | UE pipeline actual | UE sólo clases | Multiplicador UE | Ingresos pipeline (mdp) | Ingresos sólo clases (mdp) | Multiplicador ingresos |", "|---|---:|---:|---:|---:|---:|---:|", *total_lines, "", "`auditoria_jerarquia_scian.csv` conserva la comparación por alcaldía, métrica y conteo de filas de rama/subrama/clase. La columna `solo_clase` es un contrafactual de auditoría con las tres clases exactas actuales; no reemplaza ni corrige ninguna tabla oficial del proyecto.", "",
        "## Fuentes, estructura y pipeline", "", f"Raw 2019: {source_details[2019]['raw_rows']:,} filas × 107 columnas; raw 2024: {source_details[2024]['raw_rows']:,} × 107. Ambos diccionarios tienen 107 campos y documentan E03/E04, SECTOR, SUBSECTOR, RAMA, SUBRAMA, CLASE, ID_ESTRATO, CODIGO y métricas. `CODIGO` identifica el nivel que se publica y puede ser sector, subsector, rama, subrama o clase; en los registros auditados hay 4, 5 y 6 dígitos, respectivamente.", "", "Los scripts 02/02_2 escriben junto al raw (`Data/raw/.../tr_ce_cdmx_adultos_mayores_*.csv`), pero esos archivos no existen. 04 espera los homólogos en `Data/processed/censos_economicos/`, que sí existen. La tabla final actual es reproducible desde esos intermedios procesados, pero la transferencia raw→processed no está implementada por los scripts y debe corregirse posteriormente.", "",
        final_value_note, "", "## Actividades", "", "- **623111**: residencias privadas con cuidados de enfermería para convalecientes, rehabilitación, incurables y terminales. Es pertinente para cuidados clínicos, pero no exclusiva de adultos mayores.", "- **623311**: asilos y otras residencias privadas para el cuidado de ancianos. Es la clase más específica para residencia de personas mayores.", "- **624121**: centros privados de atención y cuidado diurno de ancianos y personas con discapacidad. Es pertinente para día comunitario, pero mezcla ambas poblaciones.", "- **6231**, **6233** y **6241** son ramas de cuatro dígitos; **62311**, **62331**, **62411/62412/62419** son subramas de cinco; las clases son de seis. Sector/subsector observados: 62/623 para 6231 y 6233; 62/624 para 6241.", "", "Las clases públicas equivalentes (623112, 623312, 624122) no aparecen en los extractos entregados. Esto no prueba que el sector público sea cero: sólo que no está representado por esas clases en estos archivos.", "",
        "## Comparabilidad 2019–2024", "", "CE 2019 usa SCIAN México 2018 y se refiere a desempeño 2018; CE 2024 usa SCIAN México 2023 y se refiere a desempeño 2023. Las tres clases seleccionadas mantienen código y título entre ambas versiones, por lo que son comparables sectorialmente si se usa un único nivel clase. UE y personal ocupado pueden conservarse bajo esa condición. Todas las variables monetarias quedan marcadas `NOMINAL_NO_DEFLACTADA`; no deben interpretarse como crecimiento real sin estrategia de precios constantes.", "",
        "## Recomendación para una corrección posterior", "", "Usar exclusivamente clases de seis dígitos explícitamente escogidas y conservar el código/nivel original. Para la capa de adultos mayores, 623311 es directa; 623111 es complementaria no exclusiva por edad; 624121 debe etiquetarse como servicio mixto adultos mayores–discapacidad. No usar 6241 completo como oferta de adultos mayores. La decisión sobre incorporar las clases públicas requiere una fuente que las cubra antes de reconstruir la capa.", "",
        "Los ingresos, producción y utilidad de establecimientos no son ingreso de hogares ni capacidad de pago. Para demanda efectiva aún faltan precios/tarifas de servicio, ingreso y gasto de hogares, cobertura de financiamiento, plazas/camas/sillas disponibles, ocupación, capacidad de personal y localización/oferta efectiva.", "",
        "## Integridad", "", f"Todas las {len(validation):,} validaciones están en PASS. Ninguna fuente ni tabla existente fue modificada.", ""
    ])
    (OUTPUT / "auditoria_censo_economico.md").write_text(report, encoding="utf-8")
    if source_hashes != hash_after:
        raise RuntimeError("Alguna fuente cambió durante la auditoría")


if __name__ == "__main__":
    main()

