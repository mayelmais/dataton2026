"""ETAPA A.1: estructura futura por grupos quinquenales de edad.

Entradas de solo lectura:
  - Data/raw/proyecciones/pobproy_quinq1.csv
  - Data/modelo_poblacion/etapa_a/proyeccion_demografica_alcaldia.csv

Salidas:
  - Data/modelo_poblacion/etapa_a_1/proyeccion_demografica_edad_alcaldia.csv
  - Data/modelo_poblacion/etapa_a_1/comparacion_con_etapa_a.csv
  - Data/modelo_poblacion/etapa_a_1/validaciones_etapa_a_1.csv
  - Data/modelo_poblacion/etapa_a_1/reporte_etapa_a_1.md
  - Data/modelo_poblacion/etapa_a_1/manifest_etapa_a_1.json

Se ejecuta desde la raiz del proyecto o desde notebooks/:
    python notebooks/06_1_etapa_a_1_edades_quinquenales.py

Dependencias: Python 3.12, pandas y numpy. No estima demanda ni modifica las
fuentes, la Etapa A, datos demo, Backend o Frontend.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


ANIO_BASE = 2026
ANIOS_OBJETIVO = [2026, 2027, 2029, 2031]
HORIZONTES = {2026: 0, 2027: 1, 2029: 3, 2031: 5}
SEXOS = ["HOMBRES", "MUJERES"]
GRUPOS = {
    "POB_60_64": {"grupo_edad": "60_64", "edad_min": 60, "edad_max": 64},
    "POB_65_69": {"grupo_edad": "65_69", "edad_min": 65, "edad_max": 69},
    "POB_70_74": {"grupo_edad": "70_74", "edad_min": 70, "edad_max": 74},
    "POB_75_79": {"grupo_edad": "75_79", "edad_min": 75, "edad_max": 79},
    "POB_80_84": {"grupo_edad": "80_84", "edad_min": 80, "edad_max": 84},
    "POB_85_mm": {"grupo_edad": "85_mas", "edad_min": 85, "edad_max": pd.NA},
}
TODOS_LOS_GRUPOS_EDAD = [
    "POB_00_04",
    "POB_05_09",
    "POB_010_014",
    "POB_015_019",
    "POB_20_24",
    "POB_25_29",
    "POB_30_34",
    "POB_35_39",
    "POB_40_44",
    "POB_45_49",
    "POB_50_54",
    "POB_55_59",
    *GRUPOS.keys(),
]
TOLERANCIA_REDONDEO_PERSONAS = 1


class ValidationError(RuntimeError):
    """Raised when a source or output validation fails."""


@dataclass
class Check:
    validacion: str
    resultado: str
    detalle: str


def repo_root() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    if (actual.parent / "Data").exists():
        return actual.parent
    raise FileNotFoundError("No encontre la carpeta Data desde la ubicacion actual.")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def add_check(checks: list[Check], name: str, passed: bool, detail: str) -> None:
    checks.append(Check(name, "PASS" if passed else "FAIL", detail))
    if not passed:
        raise ValidationError(f"{name}: {detail}")


def as_numeric(series: pd.Series, name: str) -> pd.Series:
    converted = pd.to_numeric(series, errors="coerce")
    if converted.isna().any():
        raise ValidationError(f"La columna {name} tiene valores faltantes o no numericos.")
    return converted


def load_sources(
    quinquenal_path: Path, etapa_a_path: Path, checks: list[Check]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    required = ["CLAVE", "CLAVE_ENT", "NOM_ENT", "NOM_MUN", "SEXO", "ANO", "POB_TOTAL", *GRUPOS]
    source = pd.read_csv(
        quinquenal_path,
        dtype=str,
        encoding="utf-8-sig",
        usecols=required,
        keep_default_na=False,
    )
    add_check(
        checks,
        "fuente_sexo_original",
        set(source["SEXO"].unique()) == set(SEXOS),
        f"Valores originales de SEXO={sorted(source['SEXO'].unique())}.",
    )
    filtered = source.loc[
        source["CLAVE_ENT"].eq("9")
        & source["NOM_ENT"].eq("Ciudad de México")
        & source["ANO"].isin([str(anio) for anio in ANIOS_OBJETIVO])
    ].copy()
    filtered["cvegeo_mun"] = (
        as_numeric(filtered["CLAVE"], "CLAVE").astype(int).astype("string").str.zfill(5)
    )
    filtered["anio_objetivo"] = as_numeric(filtered["ANO"], "ANO").astype(int)

    add_check(
        checks,
        "filtro_cdmx_entidad_y_nombre",
        filtered["CLAVE_ENT"].eq("9").all() and filtered["NOM_ENT"].eq("Ciudad de México").all(),
        "Todas las filas filtradas tienen CLAVE_ENT=9 y NOM_ENT=Ciudad de México.",
    )
    add_check(
        checks,
        "filtro_128_filas_sexo_anio_alcaldia",
        len(filtered) == 16 * len(ANIOS_OBJETIVO) * len(SEXOS),
        f"Filas={len(filtered)}; esperado=128.",
    )
    add_check(
        checks,
        "filtro_16_alcaldias",
        filtered["cvegeo_mun"].nunique() == 16,
        f"Alcaldias={filtered['cvegeo_mun'].nunique()}.",
    )
    add_check(
        checks,
        "claves_geograficas_string_cinco_digitos",
        filtered["cvegeo_mun"].str.fullmatch(r"09\d{3}").all(),
        "cvegeo_mun se conserva como texto de cinco digitos.",
    )
    add_check(
        checks,
        "clave_anio_sexo_unica_fuente",
        not filtered.duplicated(["cvegeo_mun", "anio_objetivo", "SEXO"]).any(),
        "No hay duplicados de alcaldia, anio y sexo en la fuente original.",
    )
    for source_column in ["POB_TOTAL", *GRUPOS]:
        filtered[source_column] = as_numeric(filtered[source_column], source_column).astype("int64")
    # The source is wide and covers all age intervals; this verifies its own
    # sex-specific total without creating a synthetic total-sex row.
    source_all_ages = pd.read_csv(
        quinquenal_path,
        dtype=str,
        encoding="utf-8-sig",
        usecols=["CLAVE", "CLAVE_ENT", "NOM_ENT", "SEXO", "ANO", "POB_TOTAL", *TODOS_LOS_GRUPOS_EDAD],
        keep_default_na=False,
    )
    source_all_ages = source_all_ages.loc[
        source_all_ages["CLAVE_ENT"].eq("9")
        & source_all_ages["NOM_ENT"].eq("Ciudad de México")
        & source_all_ages["ANO"].isin([str(anio) for anio in ANIOS_OBJETIVO])
    ]
    detail_age_sum = source_all_ages[TODOS_LOS_GRUPOS_EDAD].apply(pd.to_numeric, errors="coerce").sum(axis=1)
    detail_total = pd.to_numeric(source_all_ages["POB_TOTAL"], errors="coerce")
    add_check(
        checks,
        "pob_total_sexo_fuente_coincide_con_todos_los_grupos",
        detail_total.equals(detail_age_sum),
        "POB_TOTAL por sexo coincide con la suma de todos los intervalos de edad de la fuente.",
    )

    etapa_a = pd.read_csv(
        etapa_a_path,
        dtype={"cvegeo_mun": "string"},
        encoding="utf-8-sig",
        keep_default_na=False,
    )
    required_etapa_a = {"cvegeo_mun", "nom_mun", "anio_base", "anio_objetivo", "pob_60_mas", "pob_65_mas"}
    missing_etapa_a = sorted(required_etapa_a.difference(etapa_a.columns))
    add_check(
        checks,
        "columnas_etapa_a_requeridas",
        not missing_etapa_a,
        "La Etapa A contiene las columnas requeridas."
        if not missing_etapa_a
        else f"Faltan: {', '.join(missing_etapa_a)}",
    )
    etapa_a["cvegeo_mun"] = etapa_a["cvegeo_mun"].astype("string")
    etapa_a["anio_objetivo"] = as_numeric(etapa_a["anio_objetivo"], "anio_objetivo Etapa A").astype(int)
    etapa_a["pob_60_mas"] = as_numeric(etapa_a["pob_60_mas"], "pob_60_mas Etapa A")
    etapa_a["pob_65_mas"] = as_numeric(etapa_a["pob_65_mas"], "pob_65_mas Etapa A")
    add_check(
        checks,
        "etapa_a_claves_anio_coinciden",
        set(filtered["cvegeo_mun"]) == set(etapa_a["cvegeo_mun"])
        and set(filtered["anio_objetivo"]) == set(etapa_a["anio_objetivo"]),
        "Las 16 claves y los cuatro anos coinciden con Etapa A.",
    )
    add_check(
        checks,
        "etapa_a_clave_anio_unica",
        not etapa_a.duplicated(["cvegeo_mun", "anio_objetivo"]).any(),
        "No hay duplicados de alcaldia y anio en Etapa A.",
    )
    return filtered, etapa_a


def build_age_table(source: pd.DataFrame) -> pd.DataFrame:
    id_columns = ["cvegeo_mun", "NOM_MUN", "anio_objetivo", "SEXO"]
    long = source.melt(
        id_vars=id_columns,
        value_vars=list(GRUPOS),
        var_name="columna_fuente",
        value_name="poblacion_sexo",
    )
    group_metadata = pd.DataFrame.from_dict(GRUPOS, orient="index").rename_axis("columna_fuente").reset_index()
    long = long.merge(group_metadata, on="columna_fuente", how="left", validate="many_to_one")
    pivot = long.pivot(
        index=["cvegeo_mun", "NOM_MUN", "anio_objetivo", "grupo_edad", "edad_min", "edad_max"],
        columns="SEXO",
        values="poblacion_sexo",
    ).reset_index()
    pivot.columns.name = None
    table = pivot.rename(columns={"NOM_MUN": "nom_mun", "MUJERES": "pob_mujeres", "HOMBRES": "pob_hombres"})
    table["pob_mujeres"] = table["pob_mujeres"].astype("int64")
    table["pob_hombres"] = table["pob_hombres"].astype("int64")
    table["pob_total"] = table["pob_mujeres"] + table["pob_hombres"]
    table["anio_base"] = ANIO_BASE
    table["horizonte_anios"] = table["anio_objetivo"].map(HORIZONTES).astype("int64")
    table["edad_max"] = table["edad_max"].astype("Int64")

    sum_60 = table.groupby(["cvegeo_mun", "anio_objetivo"])["pob_total"].transform("sum")
    table["share_dentro_60_mas"] = table["pob_total"] / sum_60
    base = table.loc[table["anio_objetivo"].eq(ANIO_BASE), ["cvegeo_mun", "grupo_edad", "pob_total"]].rename(columns={"pob_total": "pob_total_2026"})
    table = table.merge(base, on=["cvegeo_mun", "grupo_edad"], how="left", validate="many_to_one")
    table["delta_abs_grupo"] = table["pob_total"] - table["pob_total_2026"]
    table["growth_grupo"] = np.where(
        table["pob_total_2026"].ne(0),
        table["pob_total"] / table["pob_total_2026"] - 1,
        np.nan,
    )
    base_rows = table["anio_objetivo"].eq(ANIO_BASE)
    table.loc[base_rows, ["delta_abs_grupo", "growth_grupo"]] = 0.0
    return table[
        [
            "cvegeo_mun",
            "nom_mun",
            "anio_base",
            "anio_objetivo",
            "horizonte_anios",
            "grupo_edad",
            "edad_min",
            "edad_max",
            "pob_total",
            "pob_mujeres",
            "pob_hombres",
            "share_dentro_60_mas",
            "delta_abs_grupo",
            "growth_grupo",
        ]
    ].sort_values(["cvegeo_mun", "anio_objetivo", "edad_min"]).reset_index(drop=True)


def classify_difference(value_60: float, value_65: float) -> str:
    maximum = max(abs(value_60), abs(value_65))
    if maximum == 0:
        return "EXACTA"
    if maximum <= TOLERANCIA_REDONDEO_PERSONAS:
        return "DIFERENCIA_REDONDEO"
    return "DIFERENCIA_RELEVANTE"


def compare_with_etapa_a(table: pd.DataFrame, etapa_a: pd.DataFrame) -> pd.DataFrame:
    totals = table.groupby(["cvegeo_mun", "nom_mun", "anio_base", "anio_objetivo", "horizonte_anios"], as_index=False).agg(
        pob_60_mas_quinq=("pob_total", "sum"),
    )
    totals_65 = (
        table.loc[table["grupo_edad"].ne("60_64")]
        .groupby(["cvegeo_mun", "anio_objetivo"], as_index=False)["pob_total"]
        .sum()
        .rename(columns={"pob_total": "pob_65_mas_quinq"})
    )
    comparison = totals.merge(totals_65, on=["cvegeo_mun", "anio_objetivo"], how="left", validate="one_to_one")
    comparison = comparison.merge(
        etapa_a[["cvegeo_mun", "anio_objetivo", "pob_60_mas", "pob_65_mas"]],
        on=["cvegeo_mun", "anio_objetivo"],
        how="outer",
        validate="one_to_one",
        indicator=True,
    )
    if not comparison["_merge"].eq("both").all():
        raise ValidationError("La comparacion con Etapa A no conserva todas las claves y anos.")
    comparison = comparison.drop(columns="_merge")
    comparison["diferencia_abs_60"] = comparison["pob_60_mas_quinq"] - comparison["pob_60_mas"]
    comparison["diferencia_abs_65"] = comparison["pob_65_mas_quinq"] - comparison["pob_65_mas"]
    comparison["diferencia_rel_60"] = np.where(
        comparison["pob_60_mas"].ne(0), comparison["diferencia_abs_60"] / comparison["pob_60_mas"], np.nan
    )
    comparison["diferencia_rel_65"] = np.where(
        comparison["pob_65_mas"].ne(0), comparison["diferencia_abs_65"] / comparison["pob_65_mas"], np.nan
    )
    comparison["clasificacion"] = [
        classify_difference(value_60, value_65)
        for value_60, value_65 in zip(comparison["diferencia_abs_60"], comparison["diferencia_abs_65"])
    ]
    return comparison.sort_values(["cvegeo_mun", "anio_objetivo"]).reset_index(drop=True)


def validate_output(table: pd.DataFrame, comparison: pd.DataFrame, checks: list[Check]) -> None:
    add_check(checks, "salida_384_filas", len(table) == 384, f"Filas={len(table)}; esperado=384.")
    add_check(checks, "salida_16_alcaldias", table["cvegeo_mun"].nunique() == 16, f"Alcaldias={table['cvegeo_mun'].nunique()}.")
    add_check(checks, "salida_cuatro_anios", set(table["anio_objetivo"]) == set(ANIOS_OBJETIVO), f"Anios={sorted(table['anio_objetivo'].unique())}.")
    add_check(checks, "salida_seis_grupos", set(table["grupo_edad"]) == {metadata["grupo_edad"] for metadata in GRUPOS.values()}, f"Grupos={sorted(table['grupo_edad'].unique())}.")
    by_municipality = table.groupby("cvegeo_mun").size()
    add_check(checks, "salida_24_filas_por_alcaldia", by_municipality.eq(24).all(), f"Minimo={int(by_municipality.min())}; maximo={int(by_municipality.max())}.")
    by_year = table.groupby("anio_objetivo").size()
    add_check(checks, "salida_96_filas_por_anio", by_year.eq(96).all(), f"Filas_por_anio={by_year.to_dict()}.")
    add_check(checks, "salida_clave_anio_grupo_unica", not table.duplicated(["cvegeo_mun", "anio_objetivo", "grupo_edad"]).any(), "No hay duplicados de alcaldia, anio y grupo.")
    add_check(checks, "salida_sin_na_poblaciones", not table[["pob_total", "pob_mujeres", "pob_hombres"]].isna().any().any(), "No hay NA en poblaciones.")
    add_check(checks, "salida_poblaciones_no_negativas", (table[["pob_total", "pob_mujeres", "pob_hombres"]] >= 0).all().all(), "Las poblaciones son no negativas.")
    add_check(checks, "salida_total_igual_mujeres_mas_hombres", (table["pob_total"] == table["pob_mujeres"] + table["pob_hombres"]).all(), "pob_total es la suma exacta de los dos sexos oficiales.")
    finite_columns = ["pob_total", "pob_mujeres", "pob_hombres", "share_dentro_60_mas", "delta_abs_grupo"]
    growth_nonmissing = table["growth_grupo"].dropna()
    add_check(checks, "salida_sin_infinitos", np.isfinite(table[finite_columns].to_numpy(dtype=float)).all() and np.isfinite(growth_nonmissing.to_numpy(dtype=float)).all(), "No hay infinitos ni NaN fuera de los growth permitidos por denominador cero.")
    add_check(checks, "salida_horizontes_consistentes", table.apply(lambda row: row["horizonte_anios"] == HORIZONTES[row["anio_objetivo"]], axis=1).all(), "Horizontes 0, 1, 3 y 5 coinciden con sus anos.")
    expected_ages = pd.DataFrame.from_dict(GRUPOS, orient="index").rename_axis("columna_fuente").reset_index(drop=True)
    actual_ages = table[["grupo_edad", "edad_min", "edad_max"]].drop_duplicates().sort_values("edad_min").reset_index(drop=True)
    expected_ages = expected_ages[["grupo_edad", "edad_min", "edad_max"]].sort_values("edad_min").reset_index(drop=True).astype({"edad_max": "Int64"})
    add_check(checks, "salida_edades_min_max_consistentes", actual_ages.equals(expected_ages), "Los limites de edad coinciden con la especificacion, con edad_max=NA para 85_mas.")
    shares = table.groupby(["cvegeo_mun", "anio_objetivo"])["share_dentro_60_mas"].sum()
    add_check(checks, "salida_shares_suman_uno", np.isclose(shares.to_numpy(dtype=float), 1.0, rtol=0, atol=1e-12).all(), "Las participaciones de los seis grupos suman 1 por alcaldia y anio.")
    base = table.loc[table["anio_objetivo"].eq(ANIO_BASE), ["cvegeo_mun", "grupo_edad", "pob_total"]].rename(columns={"pob_total": "base_2026"})
    growth_check = table.merge(base, on=["cvegeo_mun", "grupo_edad"], how="left", validate="many_to_one")
    expected_delta = growth_check["pob_total"] - growth_check["base_2026"]
    expected_growth = np.where(growth_check["base_2026"].ne(0), growth_check["pob_total"] / growth_check["base_2026"] - 1, np.nan)
    delta_ok = np.isclose(growth_check["delta_abs_grupo"], expected_delta, rtol=0, atol=0).all()
    growth_ok = np.isclose(growth_check["growth_grupo"].fillna(-999), pd.Series(expected_growth).fillna(-999), rtol=0, atol=1e-12).all()
    add_check(checks, "salida_crecimiento_grupo_correcto", delta_ok and growth_ok, "Deltas y growth por grupo coinciden con la base 2026; no se dividio por cero.")
    add_check(checks, "comparacion_64_filas", len(comparison) == 64, f"Filas={len(comparison)}.")
    add_check(checks, "comparacion_sin_diferencias_relevantes", not comparison["clasificacion"].eq("DIFERENCIA_RELEVANTE").any(), f"Clasificaciones={comparison['clasificacion'].value_counts().to_dict()}.")
    add_check(checks, "comparacion_60_y_65_exacta", comparison[["diferencia_abs_60", "diferencia_abs_65"]].eq(0).all().all(), "Las 64 reconstrucciones de 60+ y 65+ coinciden exactamente con Etapa A.")
    add_check(checks, "salida_solo_estructura_demografica", not any(term in column.lower() for column in table.columns for term in ("demanda", "discapacidad", "oferta", "brecha", "score", "probabilidad")), "No se agregaron variables fuera de Etapa A.1.")


def aggregated_composition(table: pd.DataFrame) -> pd.DataFrame:
    aggregate = table.groupby(["anio_objetivo", "grupo_edad"], as_index=False).agg(pob_total=("pob_total", "sum"))
    aggregate["share_60_mas_cdmx"] = aggregate["pob_total"] / aggregate.groupby("anio_objetivo")["pob_total"].transform("sum")
    base = aggregate.loc[aggregate["anio_objetivo"].eq(ANIO_BASE), ["grupo_edad", "pob_total"]].rename(columns={"pob_total": "pob_total_2026"})
    aggregate = aggregate.merge(base, on="grupo_edad", how="left", validate="many_to_one")
    aggregate["delta_abs"] = aggregate["pob_total"] - aggregate["pob_total_2026"]
    aggregate["growth"] = aggregate["pob_total"] / aggregate["pob_total_2026"] - 1
    return aggregate


def build_report(table: pd.DataFrame, comparison: pd.DataFrame, checks: list[Check]) -> str:
    composition = aggregated_composition(table)
    composition_lines = ["| Año | Grupo | Población | Participación dentro de 60+ | Cambio absoluto vs. 2026 | Crecimiento vs. 2026 |", "|---:|---|---:|---:|---:|---:|"]
    for _, row in composition.sort_values(["anio_objetivo", "grupo_edad"]).iterrows():
        composition_lines.append(f"| {int(row['anio_objetivo'])} | {row['grupo_edad']} | {int(row['pob_total']):,} | {row['share_60_mas_cdmx']:.2%} | {int(row['delta_abs']):,} | {row['growth']:.2%} |")
    horizon_lines: list[str] = []
    for anio in [2027, 2029, 2031]:
        rows = composition.loc[composition["anio_objetivo"].eq(anio)]
        absolute = rows.sort_values("delta_abs", ascending=False).iloc[0]
        relative = rows.sort_values("growth", ascending=False).iloc[0]
        shares = rows.set_index("grupo_edad")["share_60_mas_cdmx"]
        base_shares = composition.loc[composition["anio_objetivo"].eq(ANIO_BASE)].set_index("grupo_edad")["share_60_mas_cdmx"]
        horizon_lines.extend([
            f"### 2026 → {anio} ({HORIZONTES[anio]} año(s))",
            f"- Mayor crecimiento absoluto agregado: {absolute['grupo_edad']} ({int(absolute['delta_abs']):,} personas).",
            f"- Mayor crecimiento relativo agregado: {relative['grupo_edad']} ({relative['growth']:.2%}).",
            f"- Participación 80_84 dentro de 60+: {base_shares['80_84']:.2%} → {shares['80_84']:.2%}.",
            f"- Participación 85_mas dentro de 60+: {base_shares['85_mas']:.2%} → {shares['85_mas']:.2%}.",
            "",
        ])
    ageb = table.loc[table["anio_objetivo"].eq(2031)].sort_values("delta_abs_grupo", ascending=False).head(5)
    municipal_lines = [f"- {row['nom_mun']} — {row['grupo_edad']}: +{int(row['delta_abs_grupo']):,} personas." for _, row in ageb.iterrows()]
    classes = comparison["clasificacion"].value_counts().to_dict()
    return "\n".join([
        "# Reporte — Etapa A.1: estructura futura por grupos quinquenales",
        "",
        "## Alcance",
        "Esta etapa describe la composición proyectada de la población de 60 años y más por alcaldía y grupo quinquenal. No estima discapacidad, dependencia, utilización, demanda, oferta, brechas, probabilidades ni intervalos de confianza.",
        "",
        "## Fuente CONAPO y estructura original",
        "- Fuente local: `Data/raw/proyecciones/pobproy_quinq1.csv`.",
        "- Recurso oficial: Población a mitad de año por municipio y grupos quinquenales de edad, CONAPO, 1990–2040, CSV.",
        "- La fuente original es ancha: una fila por municipio, año y sexo; los grupos de edad son columnas.",
        "- Valores de sexo originales: `HOMBRES` y `MUJERES`. No existe una fila `TOTAL`.",
        "- Ciudad de México se filtró mediante la condición conjunta `CLAVE_ENT = 9` y `NOM_ENT = Ciudad de México`.",
        "",
        "## Transformación y grupos",
        "Las columnas `POB_60_64`, `POB_65_69`, `POB_70_74`, `POB_75_79`, `POB_80_84` y `POB_85_mm` se transformaron respectivamente en `60_64`, `65_69`, `70_74`, `75_79`, `80_84` y `85_mas`. Para 85_mas, `edad_min = 85` y `edad_max = NA` sin inventar un límite superior.",
        "",
        "`pob_total` es una derivación exacta por suma de las dos series oficiales: `pob_mujeres + pob_hombres`. No corresponde a una fila total presente en la fuente.",
        "",
        "## Comparación con Etapa A",
        f"La reconstrucción suma los seis grupos para 60+ y los cinco grupos desde 65_69 para 65+. Las 64 comparaciones tienen clasificación: {classes}. La tolerancia documentada es: `EXACTA` si la diferencia absoluta es 0; `DIFERENCIA_REDONDEO` si la máxima diferencia absoluta entre 60+ y 65+ es de hasta {TOLERANCIA_REDONDEO_PERSONAS} persona; `DIFERENCIA_RELEVANTE` si es mayor. No se redondeó ni ajustó ningún valor para forzar coincidencia.",
        "",
        "## Composición agregada de 60+ en CDMX",
        *composition_lines,
        "",
        "## Cambios por horizonte",
        *horizon_lines,
        "## Mayores aumentos por alcaldía y grupo en 2031",
        *municipal_lines,
        "",
        "## Nota sobre EDAD_MED",
        "La Etapa A no se modifica. `EDAD_MED` mantiene pendiente una confirmación específica mediante diccionario oficial antes de denominarlo formalmente edad media o edad mediana.",
        "",
        "## Supuesto demográfico para etapas posteriores",
        "La composición futura por edad proviene directamente de las proyecciones municipales de CONAPO. No se reconstruye el envejecimiento mediante el desplazamiento manual de cohortes. Las proyecciones oficiales ya incorporan los supuestos demográficos de mortalidad, migración y fecundidad de CONAPO.",
        "",
        "Esta estructura permitirá posteriormente aplicar prevalencias específicas por edad sin asumir que toda la población de 60 años y más presenta la misma probabilidad de discapacidad.",
        "",
        "## Limitaciones",
        "- Los resultados son proyecciones oficiales de composición demográfica, no medidas de demanda.",
        "- La composición se entrega a nivel alcaldía y no se desagrega a AGEB.",
        "- No se introduce una categoría Total original de sexo, porque no existe en la fuente.",
    ]) + "\n"


def main() -> None:
    root = repo_root()
    quinquenal_path = root / "Data" / "raw" / "proyecciones" / "pobproy_quinq1.csv"
    etapa_a_path = root / "Data" / "modelo_poblacion" / "etapa_a" / "proyeccion_demografica_alcaldia.csv"
    output_dir = root / "Data" / "modelo_poblacion" / "etapa_a_1"
    output_path = output_dir / "proyeccion_demografica_edad_alcaldia.csv"
    comparison_path = output_dir / "comparacion_con_etapa_a.csv"
    validation_path = output_dir / "validaciones_etapa_a_1.csv"
    report_path = output_dir / "reporte_etapa_a_1.md"
    manifest_path = output_dir / "manifest_etapa_a_1.json"
    if not quinquenal_path.exists() or not etapa_a_path.exists():
        raise FileNotFoundError("No se encontraron las dos fuentes autorizadas de Etapa A.1.")

    hashes_before = {str(path.relative_to(root)): sha256(path) for path in [quinquenal_path, etapa_a_path]}
    checks: list[Check] = []
    source, etapa_a = load_sources(quinquenal_path, etapa_a_path, checks)
    table = build_age_table(source)
    comparison = compare_with_etapa_a(table, etapa_a)
    if comparison["clasificacion"].eq("DIFERENCIA_RELEVANTE").any():
        raise ValidationError("Hay diferencias relevantes con Etapa A; se detiene antes de generar salidas.")
    validate_output(table, comparison, checks)

    output_dir.mkdir(parents=True, exist_ok=True)
    table.to_csv(output_path, index=False, encoding="utf-8-sig")
    comparison.to_csv(comparison_path, index=False, encoding="utf-8-sig")
    pd.DataFrame([check.__dict__ for check in checks]).to_csv(validation_path, index=False, encoding="utf-8-sig")
    report_path.write_text(build_report(table, comparison, checks), encoding="utf-8")

    hashes_after = {str(path.relative_to(root)): sha256(path) for path in [quinquenal_path, etapa_a_path]}
    if hashes_before != hashes_after:
        raise ValidationError("Una fuente autorizada cambio durante la ejecucion.")
    manifest = {
        "etapa": "A.1",
        "titulo": "Estructura futura por grupos quinquenales de edad",
        "anio_base": ANIO_BASE,
        "anios_objetivo": ANIOS_OBJETIVO,
        "horizontes_anios": HORIZONTES,
        "unidad_geografica": "Alcaldia de Ciudad de Mexico",
        "filas_salida": int(len(table)),
        "alcaldias": int(table["cvegeo_mun"].nunique()),
        "grupos_edad": [metadata["grupo_edad"] for metadata in GRUPOS.values()],
        "sexo_fuente": SEXOS,
        "pob_total": "Derivada como pob_mujeres + pob_hombres; no hay fila TOTAL original.",
        "tolerancia_comparacion_personas": TOLERANCIA_REDONDEO_PERSONAS,
        "comparacion_etapa_a": comparison["clasificacion"].value_counts().to_dict(),
        "fuentes": [
            {
                "ruta": str(quinquenal_path.relative_to(root)).replace("\\", "/"),
                "rol": "proyecciones_quinquenales_conapo",
                "sha256_antes": hashes_before[str(quinquenal_path.relative_to(root))],
                "sha256_despues": hashes_after[str(quinquenal_path.relative_to(root))],
            },
            {
                "ruta": str(etapa_a_path.relative_to(root)).replace("\\", "/"),
                "rol": "validacion_reconstrucciones_60_y_65_mas",
                "sha256_antes": hashes_before[str(etapa_a_path.relative_to(root))],
                "sha256_despues": hashes_after[str(etapa_a_path.relative_to(root))],
            },
        ],
        "fuentes_intactas_durante_ejecucion": hashes_before == hashes_after,
        "validaciones": {"total": len(checks), "fallidas": 0},
        "dependencias_python": {"python": sys.version.split()[0], "pandas": pd.__version__, "numpy": np.__version__},
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Tabla principal: {output_path}")
    print(f"Filas: {len(table)}")
    print(f"Alcaldias: {table['cvegeo_mun'].nunique()}")
    print(f"Validaciones aprobadas: {len(checks)}")
    print(f"Comparaciones Etapa A: {comparison['clasificacion'].value_counts().to_dict()}")
    print("Fuentes originales intactas: si")


if __name__ == "__main__":
    main()

