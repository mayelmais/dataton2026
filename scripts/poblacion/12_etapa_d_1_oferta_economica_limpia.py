"""ETAPA D.1: reconstrucción limpia de oferta económica a nivel clase SCIAN.

Lee exclusivamente los raws oficiales de Censos Económicos 2019 y 2024.
No usa los intermedios históricos invalidados ni calcula demanda.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "Data" / "raw" / "censos_economicos"
OUTPUT = ROOT / "Data" / "modelo_poblacion" / "etapa_d_1"
YEARS = {2019: 2018, 2024: 2023}
ALCALDIAS = tuple(f"{value:03d}" for value in range(2, 18))
NOMBRES = {
    "002": "Azcapotzalco", "003": "Coyoacán", "004": "Cuajimalpa de Morelos",
    "005": "Gustavo A. Madero", "006": "Iztacalco", "007": "Iztapalapa",
    "008": "La Magdalena Contreras", "009": "Milpa Alta", "010": "Álvaro Obregón",
    "011": "Tláhuac", "012": "Tlalpan", "013": "Xochimilco", "014": "Benito Juárez",
    "015": "Cuauhtémoc", "016": "Miguel Hidalgo", "017": "Venustiano Carranza",
}
CLASES = {
    "623111": {
        "descripcion": "Residencias privadas con cuidados de enfermería para convalecientes, rehabilitación, incurables y terminales",
        "clasificacion_conceptual": "residencial_clinico_no_exclusivo",
    },
    "623311": {
        "descripcion": "Asilos y otras residencias privadas para el cuidado de ancianos",
        "clasificacion_conceptual": "residencial_especifico_mayores",
    },
    "624121": {
        "descripcion": "Centros privados de atención y cuidado diurno de ancianos y personas con discapacidad",
        "clasificacion_conceptual": "dia_mixto_mayores_discapacidad",
    },
}
METRICS = {
    "UE": "ue",
    "H001A": "personal_ocupado",
    "A111A": "produccion_bruta_total_nominal",
    "A700A": "gastos_totales_nominal",
    "A800A": "ingresos_totales_nominal",
    "J000A": "remuneraciones_nominal",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def as_number(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series.replace("", pd.NA), errors="coerce")


def metric_status(source_row: pd.Series, raw_column: str) -> str:
    if not bool(source_row["registro_en_raw"]):
        return "sin_registro_en_extracto"
    if source_row[f"simbolo_{raw_column}"] == "":
        return "valor_no_publicado_posible_confidencialidad"
    if pd.isna(source_row[METRICS[raw_column]]):
        return "valor_no_numerico_no_publicado"
    if source_row[METRICS[raw_column]] == 0:
        return "cero_publicado"
    return "publicado"


def compare_status(base_status: str, current_status: str, base_value: float, current_value: float) -> str:
    if base_status == "publicado" and current_status == "publicado":
        return "comparable_publicado"
    if base_status == "cero_publicado" and current_status in {"publicado", "cero_publicado"}:
        return "base_cero_publicado__porcentaje_no_definido"
    if base_status == "sin_registro_en_extracto" and current_status in {"publicado", "cero_publicado"}:
        return "registro_2023_sin_registro_2018__no_inferir_entrada"
    if current_status == "sin_registro_en_extracto" and base_status in {"publicado", "cero_publicado"}:
        return "registro_2018_sin_registro_2023__no_inferir_salida"
    return "no_comparable_por_valor_no_publicado_o_sin_registro"


def main() -> None:
    validations: list[dict[str, str]] = []
    source_hashes: dict[str, str] = {}
    source_info: dict[str, dict[str, object]] = {}
    observed_parts: list[pd.DataFrame] = []

    for census_year, activity_year in YEARS.items():
        raw_path = RAW_DIR / str(census_year) / f"tr_ce_cdmx_{census_year}.csv"
        dictionary_path = RAW_DIR / str(census_year) / f"diccionario_de_datos_ce{census_year}.csv"
        for path in (raw_path, dictionary_path):
            relative = path.relative_to(ROOT).as_posix()
            add_validation(validations, f"existe_{census_year}_{path.stem}", path.exists(), relative)
            source_hashes[relative] = sha256(path)
        raw = pd.read_csv(raw_path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        dictionary = pd.read_csv(dictionary_path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        required = {"E04", "CODIGO", "RAMA", "CLASE", "ID_ESTRATO", *METRICS}
        add_validation(validations, f"esquema_raw_{census_year}", required.issubset(raw.columns), "raw contiene geografía, SCIAN, estrato y métricas solicitadas")

        all_classes = raw[raw["CODIGO"].isin(CLASES)].copy()
        selected = all_classes[all_classes["ID_ESTRATO"].eq("") & all_classes["E04"].isin(ALCALDIAS)].copy()
        add_validation(validations, f"solo_clases_autorizadas_{census_year}", set(selected["CODIGO"]).issubset(CLASES), f"códigos observados={sorted(selected['CODIGO'].unique())}")
        add_validation(validations, f"solo_nivel_clase_{census_year}", selected["CODIGO"].str.len().eq(6).all() and selected["CLASE"].eq(selected["CODIGO"]).all(), "cada fila seleccionada es clase SCIAN de seis dígitos")
        add_validation(validations, f"id_estrato_agregado_{census_year}", selected["ID_ESTRATO"].eq("").all(), "se usa únicamente el registro con ID_ESTRATO vacío; no se suman estratos 1–4 ni 99")
        add_validation(validations, f"sin_duplicado_e04_clase_{census_year}", not selected.duplicated(["E04", "CODIGO"]).any(), f"filas municipales seleccionadas={len(selected)}")

        for raw_metric, clean_metric in METRICS.items():
            selected[f"simbolo_{raw_metric}"] = selected[raw_metric]
            selected[clean_metric] = as_number(selected[raw_metric])
        selected["registro_en_raw"] = True
        selected["anio_censo"] = census_year
        selected["anio_actividad_economica"] = activity_year
        selected["cvegeo_mun"] = "09" + selected["E04"]
        selected["nom_mun"] = selected["E04"].map(NOMBRES)
        selected["clase_scian"] = selected["CODIGO"]
        selected["descripcion_clase"] = selected["CODIGO"].map(lambda code: CLASES[code]["descripcion"])
        selected["clasificacion_conceptual"] = selected["CODIGO"].map(lambda code: CLASES[code]["clasificacion_conceptual"])
        selected["id_estrato_seleccion"] = "vacío"
        selected["nota_id_estrato"] = "El diccionario lo define como clave del estrato; para evitar doble conteo se conserva únicamente el registro agregado con clave vacía."
        observed_parts.append(selected)

        source_info[str(census_year)] = {
            "ruta_raw": raw_path.relative_to(ROOT).as_posix(),
            "hash_raw_sha256": source_hashes[raw_path.relative_to(ROOT).as_posix()],
            "dimensiones_raw": list(raw.shape),
            "ruta_diccionario": dictionary_path.relative_to(ROOT).as_posix(),
            "hash_diccionario_sha256": source_hashes[dictionary_path.relative_to(ROOT).as_posix()],
            "dimensiones_diccionario": list(dictionary.shape),
            "scian": "SCIAN México 2018" if census_year == 2019 else "SCIAN México 2023",
            "anio_actividad_economica": activity_year,
            "filas_clases_todos_estratos": int(len(all_classes)),
            "filas_clases_agregado_municipal": int(len(selected)),
            "id_estrato_observados_en_clases": sorted(all_classes["ID_ESTRATO"].unique().tolist()),
        }

    observed = pd.concat(observed_parts, ignore_index=True)
    grid = pd.MultiIndex.from_product([list(YEARS), ALCALDIAS, list(CLASES)], names=["anio_censo", "E04", "clase_scian"]).to_frame(index=False)
    class_table = grid.merge(
        observed[["anio_censo", "E04", "clase_scian", "registro_en_raw", "id_estrato_seleccion", "nota_id_estrato", *METRICS.values(), *[f"simbolo_{metric}" for metric in METRICS]]],
        on=["anio_censo", "E04", "clase_scian"], how="left",
    )
    class_table["registro_en_raw"] = class_table["registro_en_raw"].fillna(False).astype(bool)
    class_table["anio_actividad_economica"] = class_table["anio_censo"].map(YEARS)
    class_table["cvegeo_mun"] = "09" + class_table["E04"]
    class_table["nom_mun"] = class_table["E04"].map(NOMBRES)
    class_table["descripcion_clase"] = class_table["clase_scian"].map(lambda code: CLASES[code]["descripcion"])
    class_table["clasificacion_conceptual"] = class_table["clase_scian"].map(lambda code: CLASES[code]["clasificacion_conceptual"])
    class_table["id_estrato_seleccion"] = class_table["id_estrato_seleccion"].fillna("vacío")
    class_table["nota_id_estrato"] = class_table["nota_id_estrato"].fillna("El diccionario lo define como clave del estrato; para evitar doble conteo se conserva únicamente el registro agregado con clave vacía.")
    for raw_metric in METRICS:
        class_table[f"simbolo_{raw_metric}"] = class_table[f"simbolo_{raw_metric}"].fillna("")
        class_table[f"estado_{METRICS[raw_metric]}"] = class_table.apply(metric_status, axis=1, raw_column=raw_metric)
    class_table["nota_confidencialidad"] = "El raw y diccionario locales no proveen un símbolo o leyenda explícita de confidencialidad. Los campos vacíos se conservan como NA y no se convierten a cero."
    class_table = class_table[[
        "cvegeo_mun", "E04", "nom_mun", "anio_censo", "anio_actividad_economica", "clase_scian", "descripcion_clase", "clasificacion_conceptual",
        "id_estrato_seleccion", "nota_id_estrato", "registro_en_raw", "ue", "estado_ue", "personal_ocupado", "estado_personal_ocupado",
        "produccion_bruta_total_nominal", "estado_produccion_bruta_total_nominal", "gastos_totales_nominal", "estado_gastos_totales_nominal",
        "ingresos_totales_nominal", "estado_ingresos_totales_nominal", "remuneraciones_nominal", "estado_remuneraciones_nominal",
        "simbolo_UE", "simbolo_H001A", "simbolo_A111A", "simbolo_A700A", "simbolo_A800A", "simbolo_J000A", "nota_confidencialidad",
    ]].sort_values(["anio_censo", "E04", "clase_scian"], ignore_index=True)

    summary_rows: list[dict[str, object]] = []
    for (census_year, e04), part in class_table.groupby(["anio_censo", "E04"], sort=True):
        ue_known = part.loc[part["estado_ue"].isin(["publicado", "cero_publicado"]), "ue"]
        personal_known = part.loc[part["estado_personal_ocupado"].isin(["publicado", "cero_publicado"]), "personal_ocupado"]
        ue_complete = len(ue_known) == len(CLASES)
        personal_complete = len(personal_known) == len(CLASES)
        summary_rows.append({
            "cvegeo_mun": "09" + e04, "E04": e04, "nom_mun": NOMBRES[e04], "anio_censo": census_year,
            "anio_actividad_economica": YEARS[census_year],
            "ue_total_3_clases": ue_known.sum(min_count=1),
            "estado_ue_total_3_clases": "completo_publicado" if ue_complete else "parcial_publicado__no_equivale_total_completo",
            "clases_ue_publicadas": int(len(ue_known)), "clases_ue_sin_registro_o_no_publicadas": int(len(CLASES) - len(ue_known)),
            "personal_total_3_clases": personal_known.sum() if personal_complete else np.nan,
            "personal_total_3_clases_publicado_parcial": personal_known.sum(min_count=1),
            "estado_personal_total_3_clases": "completo_publicado" if personal_complete else "incompleto__no_sumar_como_total",
            "clases_personal_publicadas": int(len(personal_known)), "clases_personal_sin_registro_o_no_publicadas": int(len(CLASES) - len(personal_known)),
            "definicion_total": "Oferta observada en las tres actividades seleccionadas; no equivale a oferta exclusivamente para personas mayores.",
        })
    summary = pd.DataFrame(summary_rows).sort_values(["anio_censo", "E04"], ignore_index=True)
    for code in CLASES:
        class_slice = class_table[class_table["clase_scian"].eq(code)].set_index(["anio_censo", "E04"])
        summary_index = summary.set_index(["anio_censo", "E04"])
        summary[f"ue_{code}"] = class_slice["ue"].reindex(summary_index.index).to_numpy()
        summary[f"estado_ue_{code}"] = class_slice["estado_ue"].reindex(summary_index.index).to_numpy()
        summary[f"personal_{code}"] = class_slice["personal_ocupado"].reindex(summary_index.index).to_numpy()
        summary[f"estado_personal_{code}"] = class_slice["estado_personal_ocupado"].reindex(summary_index.index).to_numpy()

    base = class_table[class_table["anio_censo"].eq(2019)].copy().set_index(["E04", "clase_scian"])
    current = class_table[class_table["anio_censo"].eq(2024)].copy().set_index(["E04", "clase_scian"])
    comparison = pd.MultiIndex.from_product([ALCALDIAS, list(CLASES)], names=["E04", "clase_scian"]).to_frame(index=False).set_index(["E04", "clase_scian"])
    comparison["cvegeo_mun"] = ["09" + e04 for e04, _ in comparison.index]
    comparison["nom_mun"] = [NOMBRES[e04] for e04, _ in comparison.index]
    comparison["clasificacion_conceptual"] = [CLASES[code]["clasificacion_conceptual"] for _, code in comparison.index]
    for metric in ("ue", "personal_ocupado"):
        for label, table in (("2018", base), ("2023", current)):
            comparison[f"{metric}_{label}"] = table[metric]
            comparison[f"estado_{metric}_{label}"] = table[f"estado_{metric}"]
        both_published = comparison[f"estado_{metric}_2018"].isin(["publicado", "cero_publicado"]) & comparison[f"estado_{metric}_2023"].isin(["publicado", "cero_publicado"])
        comparison[f"{metric}_cambio_abs_2018_2023"] = np.where(both_published, comparison[f"{metric}_2023"] - comparison[f"{metric}_2018"], np.nan)
        valid_pct = both_published & comparison[f"{metric}_2018"].ne(0)
        comparison[f"{metric}_cambio_pct_2018_2023"] = np.where(valid_pct, comparison[f"{metric}_cambio_abs_2018_2023"] / comparison[f"{metric}_2018"], np.nan)
        comparison[f"estatus_comparacion_{metric}"] = [compare_status(b, c, x, y) for b, c, x, y in zip(comparison[f"estado_{metric}_2018"], comparison[f"estado_{metric}_2023"], comparison[f"{metric}_2018"], comparison[f"{metric}_2023"])]
    comparison = comparison.reset_index().sort_values(["E04", "clase_scian"], ignore_index=True)

    d0_ue = {2019: 133, 2024: 122}
    for census_year, expected in d0_ue.items():
        found = class_table.loc[class_table["anio_censo"].eq(census_year), "ue"].sum(min_count=1)
        add_validation(validations, f"ue_{YEARS[census_year]}_reproduce_d0", bool(np.isclose(found, expected)), f"UE publicadas en clases autorizadas={found:.0f}; referencia D.0={expected}")
    for census_year in YEARS:
        part = class_table[class_table["anio_censo"].eq(census_year)]
        add_validation(validations, f"grilla_16_alcaldias_x_3_clases_{census_year}", len(part) == 48 and part["E04"].nunique() == 16, f"filas={len(part)}; alcaldías={part['E04'].nunique()}")
        add_validation(validations, f"sin_nivel_jerarquico_no_autorizado_{census_year}", set(part["clase_scian"]) == set(CLASES), "la salida sólo contiene 623111, 623311 y 624121")
    raw_blank_metrics = int(observed[[metric for metric in METRICS]].eq("").sum().sum())
    output_na_from_blank = int(class_table[[metric for metric in METRICS.values()]].isna().sum().sum())
    add_validation(validations, "no_conversion_silenciosa_de_vacios_a_cero", output_na_from_blank >= raw_blank_metrics, f"campos vacíos raw={raw_blank_metrics}; NA en salida de clase={output_na_from_blank}")
    add_validation(validations, "comparacion_porcentaje_base_cero_es_na", comparison.loc[comparison["ue_2018"].eq(0), "ue_cambio_pct_2018_2023"].isna().all(), "si hubiese UE base cero, el porcentaje se conserva NA")

    hash_after = {path: sha256(ROOT / path) for path in source_hashes}
    add_validation(validations, "integridad_de_raws_y_diccionarios", source_hashes == hash_after, "hashes sin cambios antes de escribir salidas D.1")
    validation_table = pd.DataFrame(validations)
    if not validation_table["estado"].eq("PASS").all():
        failed = validation_table.loc[~validation_table["estado"].eq("PASS"), "validacion"].tolist()
        raise RuntimeError(f"Validaciones D.1 fallidas: {failed}")

    OUTPUT.mkdir(parents=True, exist_ok=True)
    class_table.to_csv(OUTPUT / "oferta_economica_clase_alcaldia_2018_2023.csv", index=False, encoding="utf-8-sig")
    summary.to_csv(OUTPUT / "oferta_economica_resumen_alcaldia_2018_2023.csv", index=False, encoding="utf-8-sig")
    comparison.to_csv(OUTPUT / "comparacion_oferta_2018_2023.csv", index=False, encoding="utf-8-sig")
    coverage_columns = [column for column in class_table.columns if column.startswith("estado_") or column in {"cvegeo_mun", "E04", "nom_mun", "anio_censo", "anio_actividad_economica", "clase_scian", "registro_en_raw", "nota_confidencialidad"}]
    class_table[coverage_columns].to_csv(OUTPUT / "cobertura_y_confidencialidad.csv", index=False, encoding="utf-8-sig")
    validation_table.to_csv(OUTPUT / "validaciones_etapa_d_1.csv", index=False, encoding="utf-8-sig")

    city_lines = []
    for census_year in YEARS:
        part = class_table[class_table["anio_censo"].eq(census_year)]
        for code in CLASES:
            activity = part[part["clase_scian"].eq(code)]
            city_lines.append({"anio_actividad": YEARS[census_year], "clase": code, "ue_publicadas": activity["ue"].sum(min_count=1), "filas_ue_publicadas": int(activity["estado_ue"].isin(["publicado", "cero_publicado"]).sum()), "personal_publicado_parcial": activity["personal_ocupado"].sum(min_count=1), "filas_personal_publicadas": int(activity["estado_personal_ocupado"].isin(["publicado", "cero_publicado"]).sum())})
    city = pd.DataFrame(city_lines)
    city_change_lines = []
    for code in CLASES:
        baseline = city[(city["clase"].eq(code)) & (city["anio_actividad"].eq(2018))].iloc[0]
        current_year = city[(city["clase"].eq(code)) & (city["anio_actividad"].eq(2023))].iloc[0]
        personal_difference = current_year["personal_publicado_parcial"] - baseline["personal_publicado_parcial"] if pd.notna(baseline["personal_publicado_parcial"]) and pd.notna(current_year["personal_publicado_parcial"]) else np.nan
        city_change_lines.append({"clase": code, "ue_2018": baseline["ue_publicadas"], "ue_2023": current_year["ue_publicadas"], "diferencia_ue": current_year["ue_publicadas"] - baseline["ue_publicadas"], "personal_2018": baseline["personal_publicado_parcial"], "personal_2023": current_year["personal_publicado_parcial"], "diferencia_personal": personal_difference})
    presence_lines = []
    for activity_year in (2018, 2023):
        complete = summary[(summary["anio_actividad_economica"].eq(activity_year)) & (summary["estado_ue_total_3_clases"].eq("completo_publicado"))]
        maximum = complete["ue_total_3_clases"].max()
        minimum = complete["ue_total_3_clases"].min()
        highest = ", ".join(complete.loc[complete["ue_total_3_clases"].eq(maximum), "nom_mun"])
        lowest = ", ".join(complete.loc[complete["ue_total_3_clases"].eq(minimum), "nom_mun"])
        presence_lines.append(f"- {activity_year}: entre alcaldías con las tres clases UE publicadas, mayor presencia en {highest} ({maximum:.0f} UE) y menor en {lowest} ({minimum:.0f} UE).")
    comparison_report_lines = [
        "| Clase | UE 2018 publicadas | UE 2023 publicadas | Diferencia de sumas publicadas | Personal 2018 publicado parcial | Personal 2023 publicado parcial | Diferencia de sumas publicadas |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in city_change_lines:
        personal_2018 = "NA" if pd.isna(row["personal_2018"]) else f"{row['personal_2018']:,.0f}"
        personal_2023 = "NA" if pd.isna(row["personal_2023"]) else f"{row['personal_2023']:,.0f}"
        personal_diff = "NA" if pd.isna(row["diferencia_personal"]) else f"{row['diferencia_personal']:,.0f}"
        comparison_report_lines.append(f"| {row['clase']} | {row['ue_2018']:,.0f} | {row['ue_2023']:,.0f} | {row['diferencia_ue']:,.0f} | {personal_2018} | {personal_2023} | {personal_diff} |")
    comparison_report_lines += ["", "Estas diferencias de sumas publicadas son descriptivas. Los cambios comparables por alcaldía están restringidos en el CSV a pares de valores publicados; no se interpretan como aperturas, cierres o crecimiento causal.", ""]
    report_lines = [
        "# ETAPA D.1 — reconstrucción limpia de oferta económica", "",
        "## Alcance y método", "",
        "Esta capa se reconstruyó directamente de los raws oficiales. Sólo conserva las clases SCIAN 623111, 623311 y 624121, con `ID_ESTRATO` vacío y `E04` de las 16 alcaldías. No se usaron los intermedios ni la tabla económica histórica invalidados. No se calculó demanda, capacidad de pago, densidades ni integración con otras etapas.", "",
        "El diccionario local define `ID_ESTRATO` como clave del estrato y admite vacío, 1–4 y 99, pero no ofrece una leyenda de los valores. El vacío se trata como el registro agregado publicado; sumar también estratos produciría duplicación. Las filas por estrato no se trataron como duplicados ni se agregaron.", "",
        "## Cobertura y confidencialidad", "",
        "La grilla tiene 16 alcaldías × 3 clases para cada año. Cuando una combinación no aparece en el raw se etiqueta `sin_registro_en_extracto`, no cero. Cuando una fila existe pero la métrica está vacía se conserva NA y se etiqueta `valor_no_publicado_posible_confidencialidad`. Los raws y diccionarios locales no incluyen un símbolo o leyenda explícita que permita afirmar confidencialidad; por ello no se imputa ni se convierte a cero.", "",
        "## Magnitudes publicadas por clase", "",
        "| Año de actividad | Clase | UE publicadas | Filas UE publicadas | Personal publicado parcial | Filas personal publicadas |", "|---:|---|---:|---:|---:|---:|",
    ]
    for row in city.itertuples(index=False):
        personal = "NA" if pd.isna(row.personal_publicado_parcial) else f"{row.personal_publicado_parcial:,.0f}"
        report_lines.append(f"| {row.anio_actividad} | {row.clase} | {row.ue_publicadas:,.0f} | {row.filas_ue_publicadas} | {personal} | {row.filas_personal_publicadas} |")
    report_lines += [
        "", "Las UE publicadas suman 133 para actividad 2018 y 122 para actividad 2023, reproduciendo D.0. Son suma de registros publicados de las tres clases, no una medida completa o exclusiva de oferta para personas mayores.", "",
        "## Presencia territorial", "", *presence_lines, "", "Las alcaldías con cobertura incompleta no se clasifican como de menor presencia: el extracto no permite distinguir una ausencia real de una combinación no publicada.", "",
        "## Interpretación de clases", "",
        "- `623111`: residencial_clinico_no_exclusivo. Tiene componente clínico o de enfermería y no es exclusiva de personas mayores.",
        "- `623311`: residencial_especifico_mayores. Es la actividad más específica para el proyecto.",
        "- `624121`: dia_mixto_mayores_discapacidad. Mezcla personas mayores y personas con discapacidad.", "",
        "## Comparación 2018–2023", "",
        "La comparación se entrega por alcaldía y clase. Los cambios absoluto y porcentual sólo se calculan si ambos valores están publicados; si la base fuese cero, el porcentaje queda NA. Un registro presente en un año y ausente en otro se reporta como diferencia de cobertura del extracto, no como entrada o salida confirmada de actividad.", "",
        *comparison_report_lines,
        "Las variables monetarias se preservan únicamente a nivel clase con sufijo `_nominal`. No se usan para crecimiento real, productividad real, precios ni capacidad de pago.", "",
        "## Diferencia frente a la tabla antigua", "",
        "La reconstrucción excluye ramas y subramas, por lo que elimina el doble/triple conteo jerárquico auditado en D.0. La tabla anterior permanece invalidada y no fue sobrescrita.", "",
        "## Integridad", "",
        f"Se aprobaron {len(validation_table)} validaciones. Los hashes de los raws y diccionarios se conservaron sin cambios."
    ]
    (OUTPUT / "reporte_etapa_d_1.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    manifest = {
        "etapa": "D.1", "metodo": "raw oficiales; únicamente clases SCIAN autorizadas; ID_ESTRATO vacío; sin conversión de vacíos a cero",
        "fuentes": source_info, "clases": CLASES, "dimensiones_salida": {"clase_alcaldia": list(class_table.shape), "resumen_alcaldia": list(summary.shape), "comparacion": list(comparison.shape), "cobertura": [int(len(class_table)), int(len(coverage_columns))]},
        "validaciones": {"total": int(len(validation_table)), "pass": int(validation_table["estado"].eq("PASS").sum())},
    }
    (OUTPUT / "manifest_etapa_d_1.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

