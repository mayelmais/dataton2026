"""ETAPA B: necesidad funcional severa en personas adultas mayores.

Lee los microdatos del Cuestionario Ampliado de CPV 2020 directamente del
archivo ZIP y la proyección demográfica de la Etapa A.1. No modifica fuentes.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist
from zipfile import ZipFile

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
MICRODATA_PATH = ROOT / "Data" / "raw" / "censo_poblacion_2020" / "Censo2020_CA_cdmx_csv.zip"
PROJECTION_PATH = (
    ROOT
    / "Data"
    / "processed"
    / "modelo_demanda"
    / "etapa_a_1"
    / "proyeccion_demografica_edad_alcaldia.csv"
)
OUTPUT_DIR = ROOT / "Data" / "modelo_poblacion" / "etapa_b"

AGE_GROUPS = ("60_64", "65_69", "70_74", "75_79", "80_84", "85_mas")
AGE_GROUP_META = {
    "60_64": (60, 64),
    "65_69": (65, 69),
    "70_74": (70, 74),
    "75_79": (75, 79),
    "80_84": (80, 84),
    "85_mas": (85, 106),
}
COMMON6 = (
    "DIS_VER",
    "DIS_OIR",
    "DIS_CAMINAR",
    "DIS_RECORDAR",
    "DIS_BANARSE",
    "DIS_HABLAR",
)
REQUIRED_COLUMNS = (
    "ENT",
    "MUN",
    "EDAD",
    "FACTOR",
    "ESTRATO",
    "UPM",
    *COMMON6,
    "DIS_MENTAL",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for block in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def classify_common6(frame: pd.DataFrame, positive_codes: set[int]) -> pd.Series:
    """Classify six functional domains, retaining unknown responses as NA."""
    values = frame.loc[:, COMMON6].to_numpy()
    positive = np.isin(values, list(positive_codes)).any(axis=1)
    known_negative = np.isin(values, [1, 2]).all(axis=1) if positive_codes == {3, 4} else (values == 1).all(axis=1)
    result = np.full(len(frame), np.nan)
    result[positive] = 1.0
    result[(~positive) & known_negative] = 0.0
    return pd.Series(result, index=frame.index, dtype="float64")


def classify_mental(series: pd.Series) -> pd.Series:
    return series.map({5: 1.0, 6: 0.0}).astype("float64")


def classify_selfcare(series: pd.Series) -> pd.Series:
    return series.map({3: 1.0, 4: 1.0, 1: 0.0, 2: 0.0}).astype("float64")


def assign_age_group(age: pd.Series) -> pd.Series:
    result = pd.Series(pd.NA, index=age.index, dtype="string")
    result.loc[age.between(60, 64)] = "60_64"
    result.loc[age.between(65, 69)] = "65_69"
    result.loc[age.between(70, 74)] = "70_74"
    result.loc[age.between(75, 79)] = "75_79"
    result.loc[age.between(80, 84)] = "80_84"
    result.loc[age.between(85, 106)] = "85_mas"
    return result


def status_metrics(domain: pd.DataFrame, status: pd.Series, weight: pd.Series) -> dict[str, float | int]:
    determined = status.notna()
    positive = status.eq(1.0)
    indeterminate = status.isna()
    weight_total = float(weight.sum())
    weight_determined = float(weight.loc[determined].sum())
    weight_positive = float(weight.loc[positive].sum())
    weight_indeterminate = float(weight.loc[indeterminate].sum())
    q = weight_positive / weight_determined if weight_determined > 0 else math.nan
    return {
        "n_muestral_total": int(len(domain)),
        "n_muestral_determinado": int(determined.sum()),
        "n_muestral_positivo": int(positive.sum()),
        "n_muestral_indeterminado": int(indeterminate.sum()),
        "poblacion_expandida_total": weight_total,
        "poblacion_expandida_determinada": weight_determined,
        "poblacion_expandida_positiva": weight_positive,
        "poblacion_expandida_indeterminada": weight_indeterminate,
        "share_indeterminado_muestral": float(indeterminate.mean()) if len(domain) else math.nan,
        "share_indeterminado_ponderado": weight_indeterminate / weight_total if weight_total > 0 else math.nan,
        "q": q,
    }


def taylor_ratio_variance(
    domain: pd.DataFrame,
    status: pd.Series,
    q: float,
    denominator_weight: float,
    design_psus: pd.DataFrame,
) -> float:
    """Ultimate-cluster Taylor variance for a ratio domain estimate.

    The linearized contribution is w * I(determined) * (I(positive) - q).
    Every observed PSU in every observed stratum is retained; PSUs without a
    record in the requested municipality-age domain therefore contribute zero.
    No finite-population correction is applied.
    """
    if not np.isfinite(q) or denominator_weight <= 0:
        return math.nan
    determined = status.notna()
    positive = status.eq(1.0)
    work = domain.loc[:, ["ESTRATO", "UPM", "FACTOR"]].copy()
    work["linearized"] = (
        work["FACTOR"].to_numpy(dtype=float)
        * determined.to_numpy(dtype=float)
        * (positive.to_numpy(dtype=float) - q)
    )
    psu_contrib = (
        work.groupby(["ESTRATO", "UPM"], as_index=False)["linearized"]
        .sum()
        .merge(design_psus, on=["ESTRATO", "UPM"], how="right")
    )
    psu_contrib["linearized"] = psu_contrib["linearized"].fillna(0.0)
    variance_total = 0.0
    for _, stratum in psu_contrib.groupby("ESTRATO", sort=False):
        n_psu = len(stratum)
        if n_psu <= 1:
            return math.nan
        centered = stratum["linearized"].to_numpy(dtype=float) - stratum["linearized"].mean()
        variance_total += (n_psu / (n_psu - 1.0)) * float(np.dot(centered, centered))
    return variance_total / (denominator_weight**2)


def confidence_interval(q: float, se: float, design_df: int) -> tuple[float, float, str]:
    if not np.isfinite(q) or not np.isfinite(se):
        return math.nan, math.nan, "no_disponible"
    critical = student_t_critical_975(design_df)
    if 0.0 < q < 1.0:
        logit_q = math.log(q / (1.0 - q))
        se_logit = se / (q * (1.0 - q))
        return (
            logistic(logit_q - critical * se_logit),
            logistic(logit_q + critical * se_logit),
            "logit_taylor",
        )
    return (
        float(max(0.0, q - critical * se)),
        float(min(1.0, q + critical * se)),
        "wald_acotado_q_extremo",
    )


def logistic(value: float) -> float:
    """Numerically stable inverse-logit without external dependencies."""
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exponent = math.exp(value)
    return exponent / (1.0 + exponent)


def student_t_critical_975(degrees_of_freedom: int) -> float:
    """Approximate t(0.975, df) using the Cornish-Fisher expansion.

    The observed design has a large df, so the expansion is accurate to more
    precision than the reported estimates require and avoids a non-bundled
    statistical dependency.
    """
    if degrees_of_freedom <= 0:
        return math.nan
    z = NormalDist().inv_cdf(0.975)
    nu = float(degrees_of_freedom)
    return (
        z
        + (z**3 + z) / (4.0 * nu)
        + (5.0 * z**5 + 16.0 * z**3 + 3.0 * z) / (96.0 * nu**2)
        + (3.0 * z**7 + 19.0 * z**5 + 17.0 * z**3 - 15.0 * z) / (384.0 * nu**3)
    )


def estimate_domain(
    domain: pd.DataFrame,
    statuses: dict[str, pd.Series],
    design_psus: pd.DataFrame,
    design_df: int,
) -> dict[str, float | int | str]:
    weight = domain["FACTOR"].astype(float)
    severe = status_metrics(domain, statuses["severe"], weight)
    variance = taylor_ratio_variance(
        domain,
        statuses["severe"],
        float(severe["q"]),
        float(severe["poblacion_expandida_determinada"]),
        design_psus,
    )
    se = math.sqrt(variance) if np.isfinite(variance) and variance >= 0 else math.nan
    ic_low, ic_high, ic_method = confidence_interval(float(severe["q"]), se, design_df)
    total_weight = float(severe["poblacion_expandida_total"])
    lower = float(severe["poblacion_expandida_positiva"]) / total_weight if total_weight else math.nan
    upper = (
        (float(severe["poblacion_expandida_positiva"]) + float(severe["poblacion_expandida_indeterminada"]))
        / total_weight
        if total_weight
        else math.nan
    )
    result: dict[str, float | int | str] = {
        **{key: value for key, value in severe.items() if key != "q"},
        "q_severe": severe["q"],
        "se_q_severe": se,
        "df_disenio": design_df,
        "cv_q_severe": se / float(severe["q"]) if np.isfinite(se) and float(severe["q"]) > 0 else math.nan,
        "ic95_inf": ic_low,
        "ic95_sup": ic_high,
        "ancho_ic95": ic_high - ic_low if np.isfinite(ic_low) and np.isfinite(ic_high) else math.nan,
        "ic95_metodo": ic_method,
        "q_missing_lower": lower,
        "q_missing_upper": upper,
        "etiqueta_sensibilidad_missing": "rango de sensibilidad por clasificación de información indeterminada",
    }
    for label, output_name in (("any", "any"), ("mental", "mental"), ("selfcare", "severe_selfcare")):
        secondary = status_metrics(domain, statuses[label], weight)
        result[f"q_{output_name}"] = secondary.pop("q")
        for key, value in secondary.items():
            result[f"{key}_{output_name}"] = value
    return result


def add_validation(rows: list[dict[str, str]], check: str, condition: bool, detail: str) -> None:
    rows.append({"validacion": check, "estado": "PASS" if condition else "FAIL", "detalle": detail})


def markdown_table(frame: pd.DataFrame, decimals: int = 6) -> str:
    """Render a compact Markdown table without the optional tabulate package."""
    columns = list(frame.columns)
    labels = [str(column) for column in columns]

    def render(value: object) -> str:
        if isinstance(value, (float, np.floating)):
            return "" if not np.isfinite(value) else f"{float(value):.{decimals}f}"
        return str(value)

    lines = [
        "| " + " | ".join(labels) + " |",
        "| " + " | ".join("---" for _ in labels) + " |",
    ]
    for _, row in frame.iterrows():
        lines.append("| " + " | ".join(render(row[column]) for column in columns) + " |")
    return "\n".join(lines)


def main() -> None:
    if not MICRODATA_PATH.exists() or not PROJECTION_PATH.exists():
        raise FileNotFoundError("No se localizaron las fuentes autorizadas de Etapa B.")
    hash_before = {str(MICRODATA_PATH): sha256(MICRODATA_PATH), str(PROJECTION_PATH): sha256(PROJECTION_PATH)}

    with ZipFile(MICRODATA_PATH) as archive:
        if "Personas09.CSV" not in archive.namelist():
            raise ValueError("El ZIP no contiene Personas09.CSV.")
        with archive.open("Personas09.CSV") as file_handle:
            people = pd.read_csv(file_handle, encoding="utf-8-sig", usecols=list(REQUIRED_COLUMNS), low_memory=False)

    missing_columns = set(REQUIRED_COLUMNS) - set(people.columns)
    if missing_columns:
        raise ValueError(f"Faltan columnas requeridas: {sorted(missing_columns)}")
    if not people["FACTOR"].ge(0).all():
        raise ValueError("Se detectaron pesos negativos.")

    design_psus = people.loc[:, ["ESTRATO", "UPM"]].drop_duplicates().sort_values(["ESTRATO", "UPM"])
    n_strata = int(design_psus["ESTRATO"].nunique())
    n_psu_design = int(len(design_psus))
    design_df = n_psu_design - n_strata
    if design_df <= 0:
        raise ValueError("Los grados de libertad del diseño no son positivos.")
    if (design_psus.groupby("ESTRATO")["UPM"].nunique() <= 1).any():
        raise ValueError("Existe un estrato de una sola PSU; la varianza no está identificada.")

    people["cvegeo_mun"] = "09" + people["MUN"].astype(int).astype(str).str.zfill(3)
    people["grupo_edad"] = assign_age_group(people["EDAD"])
    source_total = len(people)
    source_age_999 = int(people["EDAD"].eq(999).sum())
    analysis = people.loc[(people["ENT"] == 9) & people["grupo_edad"].notna()].copy()
    analysis["need_severe_common6"] = classify_common6(analysis, {3, 4})
    analysis["need_any_common6"] = classify_common6(analysis, {2, 3, 4})
    analysis["mental_condition"] = classify_mental(analysis["DIS_MENTAL"])
    analysis["severe_selfcare"] = classify_selfcare(analysis["DIS_BANARSE"])

    projection = pd.read_csv(PROJECTION_PATH)
    projection["cvegeo_mun"] = projection["cvegeo_mun"].astype(int).astype(str).str.zfill(5)
    projection["grupo_edad"] = projection["grupo_edad"].astype(str)
    projection_keys = projection.loc[:, ["cvegeo_mun", "nom_mun"]].drop_duplicates()
    expected_keys = set(projection_keys["cvegeo_mun"])
    observed_keys = set(analysis["cvegeo_mun"])
    if expected_keys != observed_keys:
        raise ValueError("Las claves municipales de Personas09 y Etapa A.1 no coinciden.")
    if set(projection["grupo_edad"]) != set(AGE_GROUPS):
        raise ValueError("Los grupos de edad de Etapa A.1 no coinciden con Etapa B.")

    prevalence_rows: list[dict[str, float | int | str]] = []
    for key in sorted(expected_keys):
        for age_group in AGE_GROUPS:
            domain = analysis.loc[(analysis["cvegeo_mun"] == key) & (analysis["grupo_edad"] == age_group)].copy()
            statuses = {
                "severe": domain["need_severe_common6"],
                "any": domain["need_any_common6"],
                "mental": domain["mental_condition"],
                "selfcare": domain["severe_selfcare"],
            }
            estimates = estimate_domain(domain, statuses, design_psus, design_df)
            age_min, age_max = AGE_GROUP_META[age_group]
            nom_mun = projection_keys.loc[projection_keys["cvegeo_mun"] == key, "nom_mun"].iloc[0]
            prevalence_rows.append(
                {
                    "cvegeo_mun": key,
                    "nom_mun": nom_mun,
                    "grupo_edad": age_group,
                    "edad_min": age_min,
                    "edad_max": age_max,
                    **estimates,
                }
            )
    prevalence = pd.DataFrame(prevalence_rows)

    projection_output = projection.merge(
        prevalence.loc[:, ["cvegeo_mun", "grupo_edad", "q_severe", "se_q_severe", "df_disenio", "ic95_inf", "ic95_sup"]],
        on=["cvegeo_mun", "grupo_edad"],
        how="left",
        validate="many_to_one",
    )
    projection_output["pob_need_severe"] = projection_output["pob_total"] * projection_output["q_severe"]
    projection_output["pob_no_need_severe"] = projection_output["pob_total"] - projection_output["pob_need_severe"]
    projection_output = projection_output.loc[
        :,
        [
            "cvegeo_mun", "nom_mun", "anio_objetivo", "horizonte_anios", "grupo_edad", "edad_min", "edad_max",
            "pob_total", "q_severe", "se_q_severe", "df_disenio", "ic95_inf", "ic95_sup",
            "pob_need_severe", "pob_no_need_severe",
        ],
    ].sort_values(["cvegeo_mun", "anio_objetivo", "edad_min"])

    municipal_summary = (
        projection_output.groupby(["cvegeo_mun", "nom_mun", "anio_objetivo", "horizonte_anios"], as_index=False)
        .agg(
            pob_60_mas=("pob_total", "sum"),
            pob_need_severe=("pob_need_severe", "sum"),
            pob_no_need_severe=("pob_no_need_severe", "sum"),
        )
        .sort_values(["cvegeo_mun", "anio_objetivo"])
    )
    municipal_summary["share_need_severe_proyectado"] = (
        municipal_summary["pob_need_severe"] / municipal_summary["pob_60_mas"]
    )

    validations: list[dict[str, str]] = []
    add_validation(validations, "prevalencia_96_filas", len(prevalence) == 96, f"filas={len(prevalence)}")
    add_validation(validations, "prevalencia_16_alcaldias", prevalence["cvegeo_mun"].nunique() == 16, f"alcaldias={prevalence['cvegeo_mun'].nunique()}")
    add_validation(validations, "prevalencia_6_grupos", prevalence["grupo_edad"].nunique() == 6, f"grupos={prevalence['grupo_edad'].nunique()}")
    add_validation(validations, "clave_prevalencia_unica", not prevalence.duplicated(["cvegeo_mun", "grupo_edad"]).any(), "alcaldia_x_grupo unica")
    add_validation(validations, "q_severe_en_rango", prevalence["q_severe"].between(0, 1).all(), "0 <= q_severe <= 1")
    add_validation(validations, "ic_en_rango", prevalence["ic95_inf"].between(0, 1).all() and prevalence["ic95_sup"].between(0, 1).all(), "IC95 dentro de [0,1]")
    add_validation(validations, "q_dentro_ic", ((prevalence["ic95_inf"] <= prevalence["q_severe"]) & (prevalence["q_severe"] <= prevalence["ic95_sup"])).all(), "IC_inf <= q <= IC_sup")
    add_validation(validations, "q_dentro_sensibilidad_missing", ((prevalence["q_missing_lower"] <= prevalence["q_severe"]) & (prevalence["q_severe"] <= prevalence["q_missing_upper"])).all(), "lower <= q <= upper")
    add_validation(validations, "pesos_no_negativos", people["FACTOR"].ge(0).all(), "FACTOR >= 0")
    add_validation(validations, "conteos_clasificacion_cierran", (prevalence["n_muestral_determinado"] + prevalence["n_muestral_indeterminado"] == prevalence["n_muestral_total"]).all(), "determinado + indeterminado = total")
    add_validation(validations, "positivos_no_superan_determinados", (prevalence["n_muestral_positivo"] <= prevalence["n_muestral_determinado"]).all(), "positivos <= determinados")
    positive_with_unknown = (
        np.isin(analysis.loc[:, COMMON6].to_numpy(), [3, 4]).any(axis=1)
        & np.isin(analysis.loc[:, COMMON6].to_numpy(), [8, 9]).any(axis=1)
    )
    add_validation(validations, "severo_positivo_prevalece_sobre_8_9", analysis.loc[positive_with_unknown, "need_severe_common6"].eq(1).all(), f"casos={int(positive_with_unknown.sum())}")
    add_validation(validations, "edad_999_excluida", not analysis["EDAD"].eq(999).any(), f"casos_999_fuente={source_age_999}")
    add_validation(validations, "proyeccion_384_filas", len(projection_output) == 384, f"filas={len(projection_output)}")
    add_validation(validations, "proyeccion_clave_unica", not projection_output.duplicated(["cvegeo_mun", "anio_objetivo", "grupo_edad"]).any(), "alcaldia_x_anio_x_grupo unica")
    add_validation(validations, "resumen_64_filas", len(municipal_summary) == 64, f"filas={len(municipal_summary)}")
    add_validation(validations, "proyeccion_conserva_poblacion", np.allclose(projection_output["pob_need_severe"] + projection_output["pob_no_need_severe"], projection_output["pob_total"]), "need + no_need = pob_total")

    cdmx_rows = []
    for age_group in AGE_GROUPS:
        domain = analysis.loc[analysis["grupo_edad"] == age_group].copy()
        statuses = {
            "severe": domain["need_severe_common6"],
            "any": domain["need_any_common6"],
            "mental": domain["mental_condition"],
            "selfcare": domain["severe_selfcare"],
        }
        metrics = estimate_domain(domain, statuses, design_psus, design_df)
        cdmx_rows.append({"grupo_edad": age_group, "q_severe": metrics["q_severe"], "se_q_severe": metrics["se_q_severe"], "cv_q_severe": metrics["cv_q_severe"], "ic95_inf": metrics["ic95_inf"], "ic95_sup": metrics["ic95_sup"]})
    cdmx_summary = pd.DataFrame(cdmx_rows)
    heterogeneity = prevalence.groupby("grupo_edad")["q_severe"].agg(["min", "max"]).reset_index()
    highest_precision = prevalence.nlargest(10, "se_q_severe").loc[:, ["cvegeo_mun", "nom_mun", "grupo_edad", "q_severe", "se_q_severe", "cv_q_severe", "n_muestral_determinado"]]
    highest_cv = prevalence.nlargest(10, "cv_q_severe").loc[:, ["cvegeo_mun", "nom_mun", "grupo_edad", "q_severe", "se_q_severe", "cv_q_severe", "n_muestral_determinado"]]
    cdmx_projection = projection_output.groupby("anio_objetivo", as_index=False).agg(pob_60_mas=("pob_total", "sum"), pob_need_severe=("pob_need_severe", "sum"))
    cdmx_projection["pob_no_need_severe"] = cdmx_projection["pob_60_mas"] - cdmx_projection["pob_need_severe"]
    group_growth = projection_output.pivot_table(index="grupo_edad", columns="anio_objetivo", values="pob_need_severe", aggfunc="sum")
    group_growth["cambio_2026_2031"] = group_growth[2031] - group_growth[2026]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    prevalence_path = OUTPUT_DIR / "prevalencia_necesidad_funcional_2020.csv"
    projected_path = OUTPUT_DIR / "proyeccion_necesidad_funcional_2026_2031.csv"
    summary_path = OUTPUT_DIR / "resumen_necesidad_funcional_alcaldia.csv"
    validation_path = OUTPUT_DIR / "validaciones_etapa_b.csv"
    report_path = OUTPUT_DIR / "reporte_etapa_b.md"
    manifest_path = OUTPUT_DIR / "manifest_etapa_b.json"
    prevalence.to_csv(prevalence_path, index=False, encoding="utf-8-sig")
    projection_output.to_csv(projected_path, index=False, encoding="utf-8-sig")
    municipal_summary.to_csv(summary_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(validations).to_csv(validation_path, index=False, encoding="utf-8-sig")

    report = f"""# Etapa B — Necesidad funcional severa en personas adultas mayores

## Alcance y fuentes

Esta etapa utiliza exclusivamente `Personas09.CSV` dentro de `Censo2020_CA_cdmx_csv.zip` y la proyección de edades de la Etapa A.1. No estima utilización de cuidados, servicios, oferta ni demanda.

La población analítica son personas con `ENT=09`, edad observada de 60 a 106 años y una de seis bandas: 60_64, 65_69, 70_74, 75_79, 80_84 y 85_mas. Se excluyeron {source_age_999} registros con `EDAD=999`; no se imputó edad. La clave municipal se construye en memoria como `09` + `MUN` a tres dígitos y coincide con las 16 claves de Etapa A.1.

## Definiciones

`need_severe_common6=1` si por lo menos una de `DIS_VER`, `DIS_OIR`, `DIS_CAMINAR`, `DIS_RECORDAR`, `DIS_BANARSE` o `DIS_HABLAR` tiene código 3 o 4. Es 0 sólo si los seis dominios están en {{1,2}}. Es indeterminada si no hay 3/4 y existe al menos un 8/9. Un 3/4 prevalece sobre un 8/9 en otro dominio.

`need_any_common6=1` si algún dominio tiene 2, 3 o 4; es 0 sólo si los seis son 1; y es indeterminada si no hay 2/3/4 pero existe 8/9. `mental_condition` usa 5=1, 6=0 y 9=indeterminado. `severe_selfcare` usa `DIS_BANARSE` con 3/4=1, 1/2=0 y 8/9=indeterminado. La condición mental no se incorpora al resultado principal; autocuidado severo no es una medida completa de dependencia.

## Ponderación y precisión

La prevalencia principal es la razón `sum(FACTOR * I(need_severe_common6=1)) / sum(FACTOR)` sobre registros determinados. El rango de sensibilidad por clasificación de información indeterminada asigna los indeterminados primero a 0 y después a 1; no es un intervalo de confianza.

El error estándar aplica linearización de Taylor para una razón de dominio. Para cada dominio, la contribución linealizada es `FACTOR * I(determinado) * (I(positivo) - q)`. Se agrupa por la PSU `ESTRATO + UPM`, se conservan las {n_psu_design} PSU observadas de los {n_strata} estratos y las PSU fuera del dominio aportan cero. La varianza sin FPC es la suma por estrato de `n_h/(n_h-1) * sum((z_hj - mean(z_h))^2)`, dividida entre el cuadrado del denominador ponderado. `df_disenio={design_df}`. Los IC95 usan transformación logit y `t_0.975,df`; el crítico t se evalúa mediante la expansión de Cornish-Fisher hasta orden `df^-3`, apropiada para este df alto. Los extremos 0/1 usan Wald acotado y se etiquetan en `ic95_metodo`.

## Prevalencia CDMX agregada por edad

{markdown_table(cdmx_summary, decimals=6)}

## Heterogeneidad entre alcaldías

{markdown_table(heterogeneity, decimals=6)}

## Celdas con mayor error estándar

{markdown_table(highest_precision, decimals=6)}

## Celdas con mayor coeficiente de variación

{markdown_table(highest_cv, decimals=6)}

## Escenario base 2026–2031

En el escenario base se mantiene constante durante 2026–2031 la prevalencia de dificultad funcional severa específica por alcaldía y grupo de edad estimada para 2020. El cambio en el número esperado de personas con necesidad funcional se debe a la evolución de la estructura demográfica proyectada por CONAPO. No es un hecho observado futuro.

{markdown_table(cdmx_projection, decimals=3)}

## Contribución de grupos de edad al cambio 2026–2031

{markdown_table(group_growth.reset_index(), decimals=3)}

## Limitaciones

La medida principal describe dificultad funcional severa en seis dominios del Censo 2020; no debe llamarse dependencia ni interpretarse como utilización o demanda de cuidados. Los códigos 8/9 no se tratan como negativos. Los intervalos son de prevalencia 2020 y no se trasladan como intervalos conjuntos de población futura. No se aplica corrección por población finita porque no está disponible.
"""
    report_path.write_text(report, encoding="utf-8")

    hash_after = {str(MICRODATA_PATH): sha256(MICRODATA_PATH), str(PROJECTION_PATH): sha256(PROJECTION_PATH)}
    add_validation(validations, "hash_microdatos_intacto", hash_before[str(MICRODATA_PATH)] == hash_after[str(MICRODATA_PATH)], hash_after[str(MICRODATA_PATH)])
    add_validation(validations, "hash_proyeccion_etapa_a_1_intacto", hash_before[str(PROJECTION_PATH)] == hash_after[str(PROJECTION_PATH)], hash_after[str(PROJECTION_PATH)])
    pd.DataFrame(validations).to_csv(validation_path, index=False, encoding="utf-8-sig")
    manifest = {
        "etapa": "B",
        "fuentes": {
            "microdatos": str(MICRODATA_PATH),
            "tabla_interna": "Personas09.CSV",
            "proyeccion_etapa_a_1": str(PROJECTION_PATH),
        },
        "hashes_fuentes_antes": hash_before,
        "hashes_fuentes_despues": hash_after,
        "integridad_fuentes": hash_before == hash_after,
        "diseno_muestral": {"estratos": n_strata, "psu_estrato_upm": n_psu_design, "df_disenio": design_df, "fpc": "no disponible; no aplicada"},
        "filas": {"prevalencia_2020": int(len(prevalence)), "proyeccion": int(len(projection_output)), "resumen_municipal": int(len(municipal_summary))},
        "supuesto_escenario_base": "La prevalencia 2020 específica por alcaldía y grupo de edad se mantiene constante durante 2026–2031.",
        "salidas": [str(prevalence_path), str(projected_path), str(summary_path), str(validation_path), str(report_path)],
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if any(row["estado"] != "PASS" for row in validations):
        raise RuntimeError("Al menos una validación de Etapa B falló; revise validaciones_etapa_b.csv")
    print(json.dumps({"output_dir": str(OUTPUT_DIR), "validaciones": len(validations), "df_disenio": design_df}, ensure_ascii=False))


if __name__ == "__main__":
    main()

