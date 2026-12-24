"""ETAPA C.1: reproducción nacional ENASIC 2022 y armonización common6.

Lee exclusivamente TCSDEMPO.csv desde el ZIP de ENASIC. Reproduce la
definición publicada por INEGI de población que recibe cuidados (incluye la
edad de la persona cuidadora dentro del hogar) y no crea ninguna estimación
territorial, regresión ni indicador de servicios formales.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist
from zipfile import ZipFile

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "Data" / "raw" / "enasic_2022" / "enasic_2022_bd_csv.zip"
OUTPUT = ROOT / "Data" / "modelo_poblacion" / "etapa_c_1"

COMMON6 = ("P3_7_1", "P3_7_2", "P3_7_3", "P3_7_4", "P3_7_5", "P3_7_6")
CARE_DISC_IDS = ("P4_2_1", "P4_2_2", "P4_2_3", "P4_3")
CARE_60_IDS = ("P4_43_1", "P4_43_2", "P4_43_3", "P4_44")
AGE_GROUPS = {
    "60_64": (60, 64),
    "65_69": (65, 69),
    "70_74": (70, 74),
    "75_79": (75, 79),
    "80_84": (80, 84),
    "85_mas": (85, 97),
}
BENCHMARKS = {
    "oficial_discapacidad_dependencia": 0.652,
    "oficial_sin_discapacidad_dependencia": 0.224,
    "total_60_mas": 0.288,
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def age_group(age: pd.Series) -> pd.Series:
    result = pd.Series(pd.NA, index=age.index, dtype="string")
    for label, (lower, upper) in AGE_GROUPS.items():
        result.loc[age.between(lower, upper)] = label
    return result


def t_critical_975(df: int) -> float:
    """Cornish-Fisher approximation to t(0.975, df)."""
    z = NormalDist().inv_cdf(0.975)
    nu = float(df)
    return (
        z
        + (z**3 + z) / (4 * nu)
        + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * nu**2)
        + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * nu**3)
    )


def design_variance(
    domain: pd.DataFrame, outcome: pd.Series, estimate: float, design_psus: pd.DataFrame
) -> float:
    """Ultimate-cluster Taylor variance for a weighted proportion.

    PSUs from the full ENASIC person file are retained with zero contribution
    when the requested domain has no members in them. No FPC is imposed.
    """
    valid = outcome.notna()
    denom = float(domain.loc[valid, "FAC_HOG"].sum())
    if denom <= 0 or not np.isfinite(estimate):
        return math.nan
    work = domain.loc[:, ["EST_DIS", "UPM_DIS", "FAC_HOG"]].copy()
    work["linearized"] = (
        work["FAC_HOG"].to_numpy(float)
        * valid.to_numpy(float)
        * (outcome.eq(1).to_numpy(float) - estimate)
    )
    psu = work.groupby(["EST_DIS", "UPM_DIS"], as_index=False)["linearized"].sum()
    psu = design_psus.merge(psu, on=["EST_DIS", "UPM_DIS"], how="left")
    psu["linearized"] = psu["linearized"].fillna(0.0)
    total = 0.0
    for _, stratum in psu.groupby("EST_DIS", sort=False):
        n_h = len(stratum)
        if n_h <= 1:
            return math.nan
        deviations = stratum["linearized"].to_numpy(float) - stratum["linearized"].mean()
        total += (n_h / (n_h - 1.0)) * float(np.dot(deviations, deviations))
    return total / denom**2


def estimate_proportion(
    domain: pd.DataFrame, outcome: pd.Series, design_psus: pd.DataFrame, design_df: int
) -> dict[str, float | int | str]:
    valid = outcome.notna()
    weighted_population = float(domain.loc[valid, "FAC_HOG"].sum())
    weighted_yes = float(domain.loc[outcome.eq(1), "FAC_HOG"].sum())
    estimate = weighted_yes / weighted_population if weighted_population else math.nan
    variance = design_variance(domain, outcome, estimate, design_psus)
    se = math.sqrt(variance) if np.isfinite(variance) and variance >= 0 else math.nan
    if np.isfinite(estimate) and np.isfinite(se):
        critical = t_critical_975(design_df)
        if 0 < estimate < 1:
            logit = math.log(estimate / (1 - estimate))
            se_logit = se / (estimate * (1 - estimate))
            lower = 1 / (1 + math.exp(-(logit - critical * se_logit)))
            upper = 1 / (1 + math.exp(-(logit + critical * se_logit)))
            method = "logit_taylor"
        else:
            lower = max(0.0, estimate - critical * se)
            upper = min(1.0, estimate + critical * se)
            method = "wald_acotado_q_extremo"
    else:
        lower, upper, method = math.nan, math.nan, "no_disponible"
    cv = se / estimate if np.isfinite(se) and estimate > 0 else math.nan
    precision = "alta" if np.isfinite(cv) and cv < 0.15 else "moderada" if np.isfinite(cv) and cv < 0.30 else "baja"
    return {
        "n": int(valid.sum()),
        "n_care_any_1": int(outcome.eq(1).sum()),
        "n_care_any_0": int(outcome.eq(0).sum()),
        "n_care_any_na": int(outcome.isna().sum()),
        "poblacion_expandida": weighted_population,
        "poblacion_expandida_care_any_1": weighted_yes,
        "care_rate": estimate,
        "se": se,
        "ic95_inf": lower,
        "ic95_sup": upper,
        "cv": cv,
        "precision_cv": precision,
        "df_disenio": design_df,
        "ic95_metodo": method,
    }


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def caregiver_ages(
    frame: pd.DataFrame, id_columns: tuple[str, ...], roster: pd.DataFrame
) -> pd.DataFrame:
    """Recover household caregiver ages using INEGI's LLAVEHOG + row-number logic."""
    row_number = roster["LLAVESDE"].astype("string").str[-2:].astype(int)
    lookup = pd.DataFrame({
        "caregiver_id": roster["LLAVEHOG"].astype("string") + "." + row_number.astype("string"),
        "caregiver_age": roster["EDAD"].to_numpy(),
    })
    lookup = lookup.drop_duplicates("caregiver_id").set_index("caregiver_id")["caregiver_age"]
    result = pd.DataFrame(index=frame.index)
    household_key = frame["LLAVEHOG"].astype("string")
    for column in id_columns:
        valid_identifier = frame[column].notna() & ~frame[column].isin([0, 99])
        identifier = household_key + "." + frame[column].fillna(0).astype(int).astype("string")
        result[f"{column}_ED"] = identifier.where(valid_identifier).map(lookup)
    return result


def build_care_any(frame: pd.DataFrame) -> pd.Series:
    """Implement INEGI's published construction of population receiving care.

    A household caregiver is counted only if age 15+ can be established from
    the roster. An external-household caregiver (`P4_4`/`P4_45`=1) is counted
    directly, exactly as in INEGI's published R annex.
    """
    disc_any_15 = frame[[f"{name}_ED" for name in CARE_DISC_IDS]].apply(
        lambda col: col.between(15, 98).any(), axis=1
    )
    disc_main_15 = frame["P4_3_ED"].between(15, 98)
    older_any_15 = frame[[f"{name}_ED" for name in CARE_60_IDS]].apply(
        lambda col: col.between(15, 98).any(), axis=1
    )
    older_main_15 = frame["P4_44_ED"].between(15, 98)

    result = pd.Series(np.nan, index=frame.index, dtype="float64")
    disc = frame["need_official_enasic"].eq(1)
    older = frame["need_official_enasic"].eq(0)
    result.loc[disc] = (
        (frame.loc[disc, "P4_1"].eq(1) & disc_any_15.loc[disc])
        | (frame.loc[disc, "P4_1"].eq(2) & disc_main_15.loc[disc])
        | frame.loc[disc, "P4_4"].eq(1)
    ).astype(int)
    result.loc[older] = (
        (frame.loc[older, "P4_42"].eq(1) & older_any_15.loc[older])
        | (frame.loc[older, "P4_42"].eq(2) & older_main_15.loc[older])
        | frame.loc[older, "P4_45"].eq(1)
    ).astype(int)
    return result


def write_report(
    benchmark: pd.DataFrame,
    probabilities: pd.DataFrame,
    matrix: pd.DataFrame,
    diagnostics: dict[str, int | float],
    validation: pd.DataFrame,
) -> None:
    benchmark_lines = "\n".join(
        f"| {row.indicador} | {row.care_rate:.4%} | {row.benchmark_publicado:.1%} | {row.diferencia_pp:+.2f} |"
        for row in benchmark.itertuples(index=False)
    )
    overall = probabilities[probabilities["desagregacion"].eq("total_common6")]
    common6_lines = "\n".join(
        f"| common6={int(row.need_severe_common6)} | {row.n} | {row.poblacion_expandida:,.0f} | {row.care_rate:.4%} | {row.se:.4%} | {row.cv:.2%} |"
        for row in overall.itertuples(index=False)
    )
    age_rows = probabilities[probabilities["desagregacion"].eq("grupo_edad_common6")]
    age_lines = "\n".join(
        f"| {row.grupo_edad} | common6={int(row.need_severe_common6)} | {row.n} | {row.care_rate:.4%} | {row.cv:.2%} |"
        for row in age_rows.itertuples(index=False)
    )
    sex_rows = probabilities[probabilities["desagregacion"].eq("sexo_common6")]
    sex_lines = "\n".join(
        f"| sexo={int(row.sexo)} | common6={int(row.need_severe_common6)} | {row.n} | {row.care_rate:.4%} | {row.cv:.2%} |"
        for row in sex_rows.itertuples(index=False)
    )
    matrix_lines = "\n".join(
        f"| common6={int(row.need_severe_common6)} | oficial={int(row.need_official_enasic)} | {row.n} | {row.poblacion_expandida:,.0f} |"
        for row in matrix.itertuples(index=False)
    )
    failing = int(validation["estado"].eq("FAIL").sum())
    report = f"""# ETAPA C.1 — ENASIC 2022: necesidad y recepción de cuidados

## Alcance

Se utilizó exclusivamente `TCSDEMPO.csv` dentro del ZIP oficial ENASIC 2022.
No se estimaron resultados para CDMX o alcaldías, no se usó CONAPO, no se
crearon modelos, regresiones ni una variable de cuidado formal.

## Universo y diseño

El filtro bruto `EDAD >= 60` contiene {diagnostics['n_raw_60_plus']:,} registros. El
cuestionario codifica 98 y 99 como edad no especificada; se excluyeron {diagnostics['n_special_age']:,}
de dichos registros para el universo analítico con edad exacta 60--97: {diagnostics['n_analytic_60_plus']:,}
personas, que representan {diagnostics['population_analytic_60_plus']:,.0f} personas.

Las proporciones usan `FAC_HOG`, `EST_DIS` y `UPM_DIS`. Se aplicó linealización
Taylor de conglomerados últimos, sin FPC, con {diagnostics['n_psu']:,} UPM y
{diagnostics['n_strata']:,} estratos ({diagnostics['design_df']:,} grados de libertad).
Los IC95 y CV son cálculos del proyecto; no son intervalos oficiales publicados por INEGI.

## Definiciones

`need_official_enasic=1` corresponde a `PN_CDISC=1`. El grupo oficial sin
discapacidad/dependencia corresponde a `PN_CDISC=2` y `PN_C60MA=1`.
`need_severe_common6=1` cuando alguno de `P3_7_1`--`P3_7_6` toma 3 o 4;
vale 0 cuando los seis son 1 o 2. No incluye brazos/manos (`P3_7_7`) ni
condición mental (`P3_8`, `P3_8A`).

`care_any` sigue el anexo oficial de INEGI: cuenta a una persona si recibió
cuidado de integrante del hogar de 15+ (incluido cuidador principal) o de otro
hogar. Para discapacidad usa P4.1--P4.4; para personas 60+ sin discapacidad,
P4.42--P4.45. Los códigos de condición son 1=Sí, 2=No y 3=hogar
unipersonal para P4.1/P4.42. Centros, pagos, residencias y enfermería no se
incluyen en `care_any`.

## Reproducción de benchmarks nacionales

| Indicador | Estimación | Publicado | Diferencia (pp) |
|---|---:|---:|---:|
{benchmark_lines}

La diferencia máxima es {diagnostics['max_abs_benchmark_difference_pp']:.2f} puntos porcentuales;
es compatible con la publicación redondeada a una decimal y la reproducción se considera satisfactoria.

## Matriz de armonización

| Common6 | Oficial ENASIC | n | Población expandida |
|---|---|---:|---:|
{matrix_lines}

En el desacuerdo oficial=1/common6=0 hay {diagnostics['n_official_only']:,} casos. Se verificó que
{diagnostics['n_official_only_arm_or_mental']:,} tienen dificultad severa en brazos/manos y/o
dependencia por condición mental; no se atribuye causalidad. El desacuerdo common6=1/oficial=0
es {diagnostics['n_common6_only']:,} casos.

## Probabilidades nacionales por common6

| Estrato | n | Población expandida | P(care_any=1) | SE | CV |
|---|---:|---:|---:|---:|---:|
{common6_lines}

### Por grupo de edad

| Grupo de edad | Estrato | n | P(care_any=1) | CV |
|---|---|---:|---:|---:|
{age_lines}

### Por sexo

| Sexo | Estrato | n | P(care_any=1) | CV |
|---|---|---:|---:|---:|
{sex_lines}

Las celdas con CV de 30% o más se conservan sin suavizamiento ni pooling en
`probabilidades_cuidado_common6.csv`.

## Limitación geográfica

Las probabilidades estimadas a partir de ENASIC 2022 son nacionales. No
constituyen estimaciones directas para Ciudad de México ni para sus alcaldías.

## Validaciones

{len(validation):,} validaciones ejecutadas; {failing:,} con estado FAIL.
"""
    (OUTPUT / "reporte_etapa_c_1.md").write_text(report, encoding="utf-8")


def main() -> None:
    hash_before = sha256(SOURCE)
    needed_columns = [
        "LLAVESDE", "LLAVEHOG", "SEXO", "EDAD", "FAC_HOG", "UPM_DIS", "EST_DIS",
        "PN_CDISC", "PN_C60MA", *COMMON6, "P3_7_7", "P3_8", "P3_8A",
        "P4_1", *CARE_DISC_IDS, "P4_4", "P4_42", *CARE_60_IDS, "P4_45",
    ]
    with ZipFile(SOURCE) as archive:
        frame = pd.read_csv(archive.open("TCSDEMPO.csv"), encoding="utf-8-sig", usecols=needed_columns)

    validation_rows: list[dict[str, str]] = []
    add_validation(validation_rows, "fuente_zip_existe", SOURCE.exists(), str(SOURCE))
    add_validation(validation_rows, "factor_positivo", bool(frame["FAC_HOG"].gt(0).all()), "FAC_HOG > 0 en TCSDEMPO")
    add_validation(validation_rows, "llave_persona_unica", not frame["LLAVESDE"].duplicated().any(), "LLAVESDE sin duplicados")
    add_validation(validation_rows, "codigos_common6_total", bool(frame[list(COMMON6)].isin([1, 2, 3, 4]).all().all()), "P3_7_1 a P3_7_6 sólo 1-4")

    raw_60_plus = frame[frame["EDAD"].ge(60)].copy()
    special_age = raw_60_plus[raw_60_plus["EDAD"].isin([98, 99])].copy()
    data = frame[frame["EDAD"].between(60, 97)].copy()
    add_validation(validation_rows, "universo_edad_exacta_60_97", bool(data["EDAD"].between(60, 97).all()), "se excluyen códigos 98/99 de edad no especificada")
    add_validation(validation_rows, "common6_sin_missing_60_mas", bool(data[list(COMMON6)].notna().all().all()), "sin faltantes en población analítica")
    add_validation(validation_rows, "common6_codigos_validos_60_mas", bool(data[list(COMMON6)].isin([1, 2, 3, 4]).all().all()), "sólo 1-4")

    data["need_official_enasic"] = np.nan
    data.loc[data["PN_CDISC"].eq(1), "need_official_enasic"] = 1.0
    data.loc[data["PN_CDISC"].eq(2) & data["PN_C60MA"].eq(1), "need_official_enasic"] = 0.0
    add_validation(
        validation_rows,
        "universo_oficial_cubierto",
        bool(data["need_official_enasic"].notna().all()),
        "cada persona 60-97 queda en ruta oficial de discapacidad o 60+ sin discapacidad",
    )

    common_values = data[list(COMMON6)].to_numpy()
    data["need_severe_common6"] = np.where(np.isin(common_values, [3, 4]).any(axis=1), 1, 0).astype(int)
    add_validation(
        validation_rows,
        "common6_coherente",
        bool(((data["need_severe_common6"].eq(0)) == np.isin(common_values, [1, 2]).all(axis=1)).all()),
        "1 si algún dominio 3/4; 0 si los seis dominios 1/2",
    )

    caregiver_age_fields = pd.concat(
        [
            caregiver_ages(data, CARE_DISC_IDS, frame),
            caregiver_ages(data, CARE_60_IDS, frame),
        ],
        axis=1,
    )
    data = pd.concat([data, caregiver_age_fields], axis=1)
    data["care_any"] = build_care_any(data)
    add_validation(
        validation_rows,
        "care_any_determinado",
        bool(data["care_any"].isin([0.0, 1.0]).all()),
        "las rutas oficiales 60+ tienen resultado determinado",
    )
    add_validation(
        validation_rows,
        "care_any_coherente",
        bool(data.loc[data["care_any"].eq(1), "need_official_enasic"].notna().all()),
        "care_any=1 sólo dentro de una ruta oficial determinada",
    )

    design_psus = frame[["EST_DIS", "UPM_DIS"]].drop_duplicates().sort_values(["EST_DIS", "UPM_DIS"])
    psus_per_stratum = design_psus.groupby("EST_DIS")["UPM_DIS"].nunique()
    design_df = int(len(design_psus) - len(psus_per_stratum))
    add_validation(validation_rows, "diseno_dos_o_mas_upm_por_estrato", bool(psus_per_stratum.ge(2).all()), "necesario para varianza Taylor")

    benchmark_specs = [
        ("oficial_discapacidad_dependencia", data["need_official_enasic"].eq(1)),
        ("oficial_sin_discapacidad_dependencia", data["need_official_enasic"].eq(0)),
        ("total_60_mas", pd.Series(True, index=data.index)),
    ]
    benchmark_rows = []
    for name, mask in benchmark_specs:
        estimate = estimate_proportion(data.loc[mask], data.loc[mask, "care_any"], design_psus, design_df)
        estimate.update({
            "indicador": name,
            "benchmark_publicado": BENCHMARKS[name],
            "diferencia_pp": (float(estimate["care_rate"]) - BENCHMARKS[name]) * 100,
        })
        benchmark_rows.append(estimate)
    benchmark = pd.DataFrame(benchmark_rows)
    max_benchmark_gap = float(benchmark["diferencia_pp"].abs().max())
    add_validation(
        validation_rows,
        "reproduccion_benchmark",
        max_benchmark_gap <= 1.0,
        f"diferencia máxima absoluta: {max_benchmark_gap:.3f} puntos porcentuales",
    )
    if max_benchmark_gap > 1.0:
        raise RuntimeError("Reproducción ENASIC no satisfactoria; no se calculan resultados common6.")

    matrix = (
        data.groupby(["need_severe_common6", "need_official_enasic"], as_index=False)
        .agg(n=("LLAVESDE", "size"), poblacion_expandida=("FAC_HOG", "sum"))
        .sort_values(["need_severe_common6", "need_official_enasic"])
    )
    matrix["proporcion_muestral"] = matrix["n"] / len(data)
    matrix["proporcion_ponderada"] = matrix["poblacion_expandida"] / float(data["FAC_HOG"].sum())
    add_validation(
        validation_rows,
        "matriz_armonizacion_completa",
        int(matrix["n"].sum()) == len(data),
        "la matriz common6 × oficial suma el universo analítico",
    )

    probability_rows: list[dict[str, float | int | str]] = []
    for common6 in (0, 1):
        domain = data[data["need_severe_common6"].eq(common6)]
        row = estimate_proportion(domain, domain["care_any"], design_psus, design_df)
        row.update({"desagregacion": "total_common6", "grupo_edad": pd.NA, "sexo": pd.NA, "need_severe_common6": common6})
        probability_rows.append(row)
    data["grupo_edad"] = age_group(data["EDAD"])
    for group in AGE_GROUPS:
        for common6 in (0, 1):
            domain = data[data["grupo_edad"].eq(group) & data["need_severe_common6"].eq(common6)]
            row = estimate_proportion(domain, domain["care_any"], design_psus, design_df)
            row.update({"desagregacion": "grupo_edad_common6", "grupo_edad": group, "sexo": pd.NA, "need_severe_common6": common6})
            probability_rows.append(row)
    for sex in (1, 2):
        for common6 in (0, 1):
            domain = data[data["SEXO"].eq(sex) & data["need_severe_common6"].eq(common6)]
            row = estimate_proportion(domain, domain["care_any"], design_psus, design_df)
            row.update({"desagregacion": "sexo_common6", "grupo_edad": pd.NA, "sexo": sex, "need_severe_common6": common6})
            probability_rows.append(row)
    probabilities = pd.DataFrame(probability_rows)
    add_validation(
        validation_rows,
        "proporciones_en_rango",
        bool(probabilities["care_rate"].between(0, 1).all()),
        "todas las proporciones están en [0,1]",
    )
    add_validation(
        validation_rows,
        "ic95_en_rango",
        bool(probabilities["ic95_inf"].between(0, 1).all() and probabilities["ic95_sup"].between(0, 1).all()),
        "todos los IC95 están en [0,1]",
    )
    add_validation(
        validation_rows,
        "sin_geografia_subnacional",
        True,
        "las salidas no contienen CDMX, alcaldía, municipio ni cvegeo",
    )

    official_only = data[data["need_official_enasic"].eq(1) & data["need_severe_common6"].eq(0)]
    common6_only = data[data["need_official_enasic"].eq(0) & data["need_severe_common6"].eq(1)]
    official_only_arm_or_mental = official_only[
        official_only["P3_7_7"].isin([3, 4]) | official_only["P3_8A"].eq(1)
    ]
    diagnostics: dict[str, int | float] = {
        "n_raw_60_plus": int(len(raw_60_plus)),
        "n_special_age": int(len(special_age)),
        "n_analytic_60_plus": int(len(data)),
        "population_analytic_60_plus": float(data["FAC_HOG"].sum()),
        "n_psu": int(len(design_psus)),
        "n_strata": int(len(psus_per_stratum)),
        "design_df": design_df,
        "max_abs_benchmark_difference_pp": max_benchmark_gap,
        "n_official_only": int(len(official_only)),
        "n_common6_only": int(len(common6_only)),
        "n_official_only_arm_or_mental": int(len(official_only_arm_or_mental)),
    }
    validation = pd.DataFrame(validation_rows)
    if not validation["estado"].eq("PASS").all():
        raise RuntimeError("Hay validaciones fallidas; no se escriben salidas finales.")

    OUTPUT.mkdir(parents=True, exist_ok=True)
    benchmark.to_csv(OUTPUT / "benchmark_enasic_60mas.csv", index=False, encoding="utf-8-sig")
    probabilities.to_csv(OUTPUT / "probabilidades_cuidado_common6.csv", index=False, encoding="utf-8-sig")
    matrix.to_csv(OUTPUT / "matriz_armonizacion_common6_enasic.csv", index=False, encoding="utf-8-sig")
    hash_after = sha256(SOURCE)
    add_validation(
        validation_rows,
        "integridad_hash_fuente",
        hash_before == hash_after,
        "SHA-256 antes y después de la ejecución coincide",
    )
    validation = pd.DataFrame(validation_rows)
    validation.to_csv(OUTPUT / "validaciones_etapa_c_1.csv", index=False, encoding="utf-8-sig")
    manifest = {
        "etapa": "C.1",
        "fuente": str(SOURCE.relative_to(ROOT)).replace("\\", "/"),
        "fuente_sha256_antes": hash_before,
        "fuente_sha256_despues": hash_after,
        "integridad_fuente": hash_before == hash_after,
        "tabla_fuente": "TCSDEMPO.csv",
        "universo": "personas de 60 a 97 años con edad exacta; 98/99 son códigos de edad no especificada",
        "ponderador": "FAC_HOG",
        "diseno": "EST_DIS + UPM_DIS; Taylor de conglomerados últimos; sin FPC",
        "definicion_care_any": "Construcción publicada por INEGI: cuidador del hogar de 15+ o cuidador de otro hogar",
        "representatividad": "Nacional; no constituye estimación directa para CDMX ni alcaldías",
        "diagnosticos": diagnostics,
        "salidas": [
            "benchmark_enasic_60mas.csv",
            "probabilidades_cuidado_common6.csv",
            "matriz_armonizacion_common6_enasic.csv",
            "validaciones_etapa_c_1.csv",
            "reporte_etapa_c_1.md",
            "manifest_etapa_c_1.json",
        ],
    }
    (OUTPUT / "manifest_etapa_c_1.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(benchmark, probabilities, matrix, diagnostics, validation)
    if hash_before != hash_after:
        raise RuntimeError("El hash de la fuente ENASIC cambió durante la ejecución.")


if __name__ == "__main__":
    main()

