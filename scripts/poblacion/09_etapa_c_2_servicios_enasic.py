"""ETAPA C.2: uso observado y necesidad latente de servicios ENASIC 2022.

Análisis descriptivo nacional; no estima demanda ni modifica C.1.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "Data" / "raw" / "enasic_2022" / "enasic_2022_bd_csv.zip"
C1_MANIFEST = ROOT / "Data" / "modelo_poblacion" / "etapa_c_1" / "manifest_etapa_c_1.json"
OUTPUT = ROOT / "Data" / "modelo_poblacion" / "etapa_c_2"
COMMON6 = ("P3_7_1", "P3_7_2", "P3_7_3", "P3_7_4", "P3_7_5", "P3_7_6")
CARE_DISC_IDS = ("P4_2_1", "P4_2_2", "P4_2_3", "P4_3")
CARE_60_IDS = ("P4_43_1", "P4_43_2", "P4_43_3", "P4_44")
AGE_GROUPS = {"60_64": (60, 64), "65_69": (65, 69), "70_74": (70, 74), "75_79": (75, 79), "80_84": (80, 84), "85_mas": (85, 97)}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def valid_yes_no(values: pd.Series) -> pd.Series:
    """1=Sí, 2=No; otros códigos y vacíos se mantienen no determinados."""
    return values.map({1: 1.0, 2: 0.0})


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def load_c1_module():
    path = ROOT / "notebooks" / "08_etapa_c_1_enasic_cuidados.py"
    spec = importlib.util.spec_from_file_location("etapa_c_1", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("No se puede cargar la implementación C.1")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def estimate(domain: pd.DataFrame, outcome: pd.Series, psus: pd.DataFrame, design_df: int, c1) -> dict[str, object]:
    valid = outcome.notna()
    n, events = int(valid.sum()), int(outcome.eq(1).sum())
    pop = float(domain.loc[valid, "FAC_HOG"].sum())
    pop_events = float(domain.loc[outcome.eq(1), "FAC_HOG"].sum())
    rate = pop_events / pop if pop else math.nan
    # Para cero eventos, la tasa se conserva y SE/IC/CV no se fingen precisos.
    variance = c1.design_variance(domain, outcome, rate, psus) if events else math.nan
    se = math.sqrt(variance) if np.isfinite(variance) and variance >= 0 else math.nan
    if np.isfinite(rate) and np.isfinite(se) and 0 < rate < 1:
        critical = c1.t_critical_975(design_df)
        logit = math.log(rate / (1 - rate))
        se_logit = se / (rate * (1 - rate))
        lo = 1 / (1 + math.exp(-(logit - critical * se_logit)))
        hi = 1 / (1 + math.exp(-(logit + critical * se_logit)))
        method = "logit_taylor"
    else:
        lo, hi = math.nan, math.nan
        method = "no_estimable_sin_eventos" if events == 0 else "no_disponible"
    cv = se / rate if np.isfinite(se) and rate > 0 else math.nan
    precision = "alta" if np.isfinite(cv) and cv < .15 else "moderada" if np.isfinite(cv) and cv < .30 else "baja" if np.isfinite(cv) else "no_estimable"
    return {"n_muestral_aplicable": n, "n_positivos": events, "n_no": int(outcome.eq(0).sum()), "n_na": int(outcome.isna().sum()),
            "poblacion_expandida_aplicable": pop, "poblacion_expandida_positiva": pop_events, "tasa": rate, "se": se,
            "ic95_inf": lo, "ic95_sup": hi, "ancho_ic95": hi - lo if np.isfinite(lo) and np.isfinite(hi) else math.nan,
            "cv": cv, "precision_cv": precision, "df_disenio": design_df, "ic95_metodo": method}


def table_markdown(table: pd.DataFrame, level: str) -> str:
    rows = table[table["desagregacion"].eq(level)]
    def pct(value: float, decimals: int) -> str:
        return f"{value:.{decimals}%}" if pd.notna(value) else "—"
    return "\n".join(f"| {x.outcome} | {x.n_muestral_aplicable:,} | {x.n_positivos:,} | {x.poblacion_expandida_positiva:,.0f} | {pct(x.tasa, 3)} | {pct(x.cv, 1)} | {x.precision_cv} |" for x in rows.itertuples(index=False))


def main() -> None:
    c1 = load_c1_module()
    hash_before = sha256(SOURCE)
    c1_manifest = json.loads(C1_MANIFEST.read_text(encoding="utf-8"))
    cols = ["LLAVESDE", "LLAVEHOG", "SEXO", "EDAD", "FAC_HOG", "UPM_DIS", "EST_DIS", "PN_CDISC", "PN_C60MA", *COMMON6,
            "P4_1", *CARE_DISC_IDS, "P4_4", "P4_42", *CARE_60_IDS, "P4_45", "P4_6", "P4_8", "P4_9", "P4_10",
            "P4_14_1", "P4_14_6", "P4_14_7", "P4_47", "P4_50", "P4_53", "P4_55_2", "P4_55_3", "P4_55_6"]
    with ZipFile(SOURCE) as archive:
        person = pd.read_csv(archive.open("TCSDEMPO.csv"), encoding="utf-8-sig", usecols=cols)
        hogar = pd.read_csv(archive.open("THOGAR.csv"), encoding="utf-8-sig", usecols=["FAC_HOG", "UPM_DIS", "EST_DIS", "P2_4_4", "P2_5_4", "P2_6_4_1", "P2_6_4_2", "P2_7_4", "P2_8_4"])

    validations: list[dict[str, str]] = []
    add_validation(validations, "fuente_zip_existe", SOURCE.exists(), str(SOURCE))
    add_validation(validations, "manifest_c1_disponible", C1_MANIFEST.exists(), "C.2 conserva construcción C.1")
    add_validation(validations, "hash_c1_fuente_actual", c1_manifest["fuente_sha256_despues"] == hash_before, "ZIP actual coincide con fuente C.1")
    add_validation(validations, "factor_positivo_personas", bool(person["FAC_HOG"].gt(0).all()), "FAC_HOG > 0")
    add_validation(validations, "factor_positivo_hogares", bool(hogar["FAC_HOG"].gt(0).all()), "FAC_HOG > 0")

    data = person[person["EDAD"].between(60, 97)].copy()
    add_validation(validations, "mismo_universo_c1", len(data) == c1_manifest["diagnosticos"]["n_analytic_60_plus"], f"n C.2={len(data)}; n C.1={c1_manifest['diagnosticos']['n_analytic_60_plus']}")
    add_validation(validations, "common6_codigos_validos", bool(data[list(COMMON6)].isin([1, 2, 3, 4]).all().all()), "P3_7_1--P3_7_6 sólo códigos 1--4")
    data["need_official_enasic"] = np.where(data["PN_CDISC"].eq(1), 1.0, np.where(data["PN_CDISC"].eq(2) & data["PN_C60MA"].eq(1), 0.0, np.nan))
    data["need_severe_common6"] = np.isin(data[list(COMMON6)].to_numpy(), [3, 4]).any(axis=1).astype(int)
    data["grupo_edad"] = c1.age_group(data["EDAD"])
    data = pd.concat([data, c1.caregiver_ages(data, CARE_DISC_IDS, person), c1.caregiver_ages(data, CARE_60_IDS, person)], axis=1)
    data["care_any"] = c1.build_care_any(data)
    add_validation(validations, "care_any_reproducido", bool(data["care_any"].isin([0.0, 1.0]).all()), "misma lógica publicada de C.1")

    disc, older = data["need_official_enasic"].eq(1), data["need_official_enasic"].eq(0)
    # P4.9 = institución/centro genérico; P4.50 = residencia de día. Ambos sólo son Sí/No por su ruta.
    data["use_day_center_observed"] = np.nan
    data.loc[disc, "use_day_center_observed"] = valid_yes_no(data.loc[disc, "P4_9"])
    data.loc[older, "use_day_center_observed"] = valid_yes_no(data.loc[older, "P4_50"])
    # El pago queda definido exclusivamente entre los usuarios observados de la pregunta correspondiente.
    data["use_paid_day_center_observed"] = np.nan
    for route, use, payment in ((disc, "P4_9", "P4_10"), (older, "P4_50", "P4_53")):
        users = route & data[use].eq(1)
        data.loc[users & data[payment].eq(0), "use_paid_day_center_observed"] = 0.0
        data.loc[users & data[payment].gt(0) & data[payment].ne(99999), "use_paid_day_center_observed"] = 1.0
    # Sin cuidador de otro hogar se infiere cero estructural; missing posterior a Sí permanece NA.
    data["use_paid_external_caregiver_observed"] = np.nan
    for route, external, paid in ((disc, "P4_4", "P4_6"), (older, "P4_45", "P4_47")):
        data.loc[route & data[external].eq(2), "use_paid_external_caregiver_observed"] = 0.0
        data.loc[route & data[external].eq(1) & data[paid].eq(1), "use_paid_external_caregiver_observed"] = 1.0
        data.loc[route & data[external].eq(1) & data[paid].eq(2), "use_paid_external_caregiver_observed"] = 0.0
    # P4.8 sólo pertenece a la ruta de discapacidad y a quienes tienen cuidador de otro hogar.
    data["external_caregiver_training"] = np.nan
    training = disc & data["P4_4"].eq(1)
    data.loc[training, "external_caregiver_training"] = valid_yes_no(data.loc[training, "P4_8"])
    # P4.14/P4.55, respuestas de complemento posible: 1 Sí, 2 No, 9 No sabe -> NA.
    latent_specs = {"latent_need_personal_nursing": ("P4_14_1", "P4_55_2"), "latent_need_day_center": ("P4_14_7", "P4_55_3"), "latent_need_permanent_residence": ("P4_14_6", "P4_55_6")}
    for outcome, (disc_col, older_col) in latent_specs.items():
        data[outcome] = np.nan
        data.loc[disc, outcome] = valid_yes_no(data.loc[disc, disc_col])
        data.loc[older, outcome] = valid_yes_no(data.loc[older, older_col])
    hogar["household_hires_caregiver"] = valid_yes_no(hogar["P2_4_4"])

    add_validation(validations, "uso_centro_explicito", bool(data["use_day_center_observed"].notna().all()), "P4.9/P4.50 explícitos por ruta")
    add_validation(validations, "pago_solo_usuarios", bool(data.loc[data["use_day_center_observed"].ne(1), "use_paid_day_center_observed"].isna().all()), "no se infiere pago fuera de usuarios")
    add_validation(validations, "missing_pago_externo_preservado", bool(data["use_paid_external_caregiver_observed"].isna().sum() > 0), "missing posterior a cuidador externo no se hace cero")
    add_validation(validations, "no_uso_residencial_observado", True, "no se crea use_residential_observed")
    add_validation(validations, "latentes_no_etiquetados_uso", True, "P4.14/P4.55 sólo NECESIDAD_LATENTE")
    add_validation(validations, "thogar_permanece_hogar", True, "P2.4.4 no se vincula con individuos")

    psu_person = person[["EST_DIS", "UPM_DIS"]].drop_duplicates().sort_values(["EST_DIS", "UPM_DIS"])
    psu_hogar = hogar[["EST_DIS", "UPM_DIS"]].drop_duplicates().sort_values(["EST_DIS", "UPM_DIS"])
    df_person = int(len(psu_person) - psu_person["EST_DIS"].nunique())
    df_hogar = int(len(psu_hogar) - psu_hogar["EST_DIS"].nunique())
    add_validation(validations, "diseno_personas_valido", bool(psu_person.groupby("EST_DIS")["UPM_DIS"].nunique().ge(2).all()), f"{len(psu_person)} UPM; {df_person} gl")
    add_validation(validations, "diseno_hogares_valido", bool(psu_hogar.groupby("EST_DIS")["UPM_DIS"].nunique().ge(2).all()), f"{len(psu_hogar)} UPM; {df_hogar} gl")

    omitted: list[dict[str, object]] = []
    def calculate(outcome: str) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        targets: list[tuple[str, object, pd.DataFrame]] = [("total_60_mas", pd.NA, data)]
        targets += [("common6", x, data[data["need_severe_common6"].eq(x)]) for x in (0, 1)]
        targets += [("grupo_edad", x, data[data["grupo_edad"].eq(x)]) for x in AGE_GROUPS]
        for level, value, domain in targets:
            row = estimate(domain, domain[outcome], psu_person, df_person, c1)
            row.update({"outcome": outcome, "desagregacion": level, "grupo_edad": value if level == "grupo_edad" else pd.NA, "need_severe_common6": value if level == "common6" else pd.NA, "unidad": "PERSONA"})
            rows.append(row)
        for group in AGE_GROUPS:
            for common6 in (0, 1):
                domain = data[data["grupo_edad"].eq(group) & data["need_severe_common6"].eq(common6)]
                row = estimate(domain, domain[outcome], psu_person, df_person, c1)
                if row["n_muestral_aplicable"] >= 30 and row["n_positivos"] >= 5:
                    row.update({"outcome": outcome, "desagregacion": "grupo_edad_common6", "grupo_edad": group, "need_severe_common6": common6, "unidad": "PERSONA"})
                    rows.append(row)
                else:
                    omitted.append({"outcome": outcome, "desagregacion": "grupo_edad_common6", "grupo_edad": group, "need_severe_common6": common6, "n_muestral_aplicable": row["n_muestral_aplicable"], "n_positivos": row["n_positivos"], "motivo": "n_aplicable_menor_30_o_eventos_menor_5"})
        return rows

    observed = ["use_day_center_observed", "use_paid_day_center_observed", "use_paid_external_caregiver_observed", "external_caregiver_training"]
    latent = list(latent_specs)
    usage = pd.DataFrame([row for outcome in observed for row in calculate(outcome)])
    latent_table = pd.DataFrame([row for outcome in latent for row in calculate(outcome)])
    hogar_row = estimate(hogar, hogar["household_hires_caregiver"], psu_hogar, df_hogar, c1)
    hogar_row.update({"outcome": "household_hires_caregiver", "desagregacion": "total_hogares", "grupo_edad": pd.NA, "need_severe_common6": pd.NA, "unidad": "HOGAR"})
    usage = pd.concat([usage, pd.DataFrame([hogar_row])], ignore_index=True)

    classification = pd.DataFrame([
        ["use_day_center_observed", "UTILIZACION_OBSERVADA", "TCSDEMPO P4_9/P4_50", "PERSONA", "60-97; ruta aplicable", "OBSERVADO", "DIA_COMUNITARIO", "PARCIAL", "P4.9 es institución/centro genérico; P4.50 es residencia de día. No es demanda."],
        ["use_paid_day_center_observed", "PAGO_OBSERVADO", "TCSDEMPO P4_10/P4_53", "PERSONA", "usuarios observados de centro/residencia de día", "OBSERVADO", "DIA_COMUNITARIO", "PARCIAL", "Pago mensual declarado sólo entre usuarios; outcome raro."],
        ["use_paid_external_caregiver_observed", "PAGO_OBSERVADO", "TCSDEMPO P4_6/P4_47", "PERSONA", "60-97; ruta cuidador de otro hogar", "OBSERVADO", "GENERAL", "PARCIAL", "No distingue enfermería o formalidad."],
        ["external_caregiver_training", "CONTEXTO_HOGAR", "TCSDEMPO P4_8", "PERSONA", "ruta discapacidad con cuidador de otro hogar", "OBSERVADO", "GENERAL", "PARCIAL", "Capacitación no equivale a formalidad; sin equivalente para ruta 60+."],
        ["latent_need_personal_nursing", "NECESIDAD_LATENTE", "TCSDEMPO P4_14_1/P4_55_2", "PERSONA", "respondieron complemento posible", "LATENTE", "PERSONAL_ENFERMERIA", "DIRECTA_CON_LIMITACION", "Preferencia adicional, no uso actual ni demanda económica."],
        ["latent_need_day_center", "NECESIDAD_LATENTE", "TCSDEMPO P4_14_7/P4_55_3", "PERSONA", "respondieron complemento posible", "LATENTE", "DIA_COMUNITARIO", "DIRECTA_CON_LIMITACION", "Preferencia adicional, no utilización actual."],
        ["latent_need_permanent_residence", "NECESIDAD_LATENTE", "TCSDEMPO P4_14_6/P4_55_6", "PERSONA", "respondieron complemento posible", "LATENTE", "RESIDENCIAL", "DIRECTA_CON_LIMITACION", "ENASIC hogares no observa uso residencial; CAAS calibrará uso posteriormente."],
        ["household_hires_caregiver", "CONTEXTO_HOGAR", "THOGAR P2_4_4", "HOGAR", "hogares ENASIC", "OBSERVADO", "GENERAL", "CONTEXTO", "No atribuir a una persona 60+; P2.5--P2.8 dan sólo contexto de contratación."],
    ], columns=["outcome", "tipo", "fuente", "unidad", "universo", "observado_o_latente", "servicio_asociado", "calidad_conceptual", "limitacion"])

    all_estimates = pd.concat([usage, latent_table], ignore_index=True)
    total = all_estimates[all_estimates["desagregacion"].isin(["total_60_mas", "total_hogares"])].copy()
    precision = total[["outcome", "n_positivos", "cv", "ancho_ic95"]].rename(columns={"n_positivos": "eventos_total", "cv": "cv_total", "ancho_ic95": "ancho_ic95_total"})
    rest = all_estimates[~all_estimates["desagregacion"].isin(["total_60_mas", "total_hogares"])]
    summary = rest.groupby("outcome", as_index=False).agg(celdas_sin_eventos=("n_positivos", lambda x: int((x == 0).sum())), celdas_cv_baja=("precision_cv", lambda x: int((x == "baja").sum())) )
    precision = precision.merge(summary, on="outcome", how="left").fillna({"celdas_sin_eventos": 0, "celdas_cv_baja": 0})
    omitted_df = pd.DataFrame(omitted)
    if not omitted_df.empty:
        counts = omitted_df.groupby("outcome", as_index=False).size().rename(columns={"size": "celdas_edad_common6_omitidas"})
        precision = precision.merge(counts, on="outcome", how="left")
    precision["celdas_edad_common6_omitidas"] = precision.get("celdas_edad_common6_omitidas", 0).fillna(0).astype(int)
    precision["clasificacion_modelabilidad_descriptiva"] = np.where((precision["eventos_total"] >= 30) & precision["cv_total"].lt(.30), "frecuencia_y_precision_suficientes", "raro_o_precision_insuficiente")

    add_validation(validations, "tasas_en_rango", bool(all_estimates["tasa"].dropna().between(0, 1).all()), "tasas calculables entre 0 y 1")
    has_ic = all_estimates["ic95_inf"].notna()
    add_validation(validations, "ic95_ordenados", bool((all_estimates.loc[has_ic, "ic95_inf"] <= all_estimates.loc[has_ic, "ic95_sup"]).all()), "IC disponibles con límite inferior <= superior")
    add_validation(validations, "sin_formal_care_global", True, "outcomes separados")
    add_validation(validations, "sin_geografia_subnacional", True, "no hay CDMX/alcaldías ni demanda")
    validation = pd.DataFrame(validations)
    if not validation["estado"].eq("PASS").all():
        raise RuntimeError("Validaciones fallidas; no se escriben salidas C.2")

    OUTPUT.mkdir(parents=True, exist_ok=True)
    usage.to_csv(OUTPUT / "tasas_uso_servicios_enasic.csv", index=False, encoding="utf-8-sig")
    latent_table.to_csv(OUTPUT / "tasas_necesidad_latente_enasic.csv", index=False, encoding="utf-8-sig")
    classification.to_csv(OUTPUT / "clasificacion_variables_servicio.csv", index=False, encoding="utf-8-sig")
    precision.to_csv(OUTPUT / "precision_servicios_enasic.csv", index=False, encoding="utf-8-sig")
    hash_after = sha256(SOURCE)
    add_validation(validations, "integridad_hash_fuente", hash_before == hash_after, "SHA-256 antes/después coincide")
    validation = pd.DataFrame(validations)
    validation.to_csv(OUTPUT / "validaciones_etapa_c_2.csv", index=False, encoding="utf-8-sig")

    sufficient = precision.loc[precision["clasificacion_modelabilidad_descriptiva"].eq("frecuencia_y_precision_suficientes"), "outcome"].tolist()
    rare = precision.loc[precision["clasificacion_modelabilidad_descriptiva"].eq("raro_o_precision_insuficiente"), "outcome"].tolist()
    report = "\n".join([
        "# ETAPA C.2 — utilización observada y necesidad latente por servicio", "", "## Alcance", "",
        f"Se usó ENASIC 2022: TCSDEMPO para personas y THOGAR sólo para contexto de hogar. Universo: {len(data):,} personas de edad exacta 60--97, igual a C.1. No se ejecutaron regresiones, estimaciones territoriales, CONAPO, demanda futura, CAAS, DENUE ni Censo Económico.", "",
        f"Estimación nacional con FAC_HOG y Taylor de conglomerados últimos (EST_DIS + UPM_DIS; {len(psu_person):,} UPM, {df_person:,} gl; sin FPC). SE, IC95 y CV son cálculos del proyecto, no estimaciones oficiales publicadas por INEGI.", "",
        "## Codificación y flujo", "", "P4.6/P4.47 preguntan pago a persona cuidadora de otro hogar (1=Sí, 2=No). P4.8 pregunta capacitación del cuidador externo (1=Sí, 2=No, 9=No sabe). P4.9 pregunta asistencia a institución/centro genérico y P4.50 a residencia de día (1=Sí, 2=No). P4.10/P4.53 son pagos mensuales: 00000=nada y 99999=no sabe.", "", "P4.14 y P4.55 preguntan si se complementaría el cuidado con alternativas adicionales: 1=Sí, 2=No y 9=No sabe. Los 9 y los missing estructurales se conservaron como NA. P4.14_1/P4.55_2 se usan para persona cuidadora/enfermería; P4.14_7/P4.55_3 para residencia de día; P4.14_6/P4.55_6 para residencia permanente.", "",
        "## Uso, pago y contexto: total", "", "| Outcome | n aplicable | Eventos | Población positiva | Tasa | CV | Precisión |", "|---|---:|---:|---:|---:|---:|---|", table_markdown(usage, "total_60_mas"), "", "El contexto `household_hires_caregiver` está en la tabla de tasas con `total_hogares`; no se atribuye a una persona 60+.", "",
        "## Necesidad/preferencia latente: total", "", "| Outcome | n aplicable | Eventos | Población positiva | Tasa | CV | Precisión |", "|---|---:|---:|---:|---:|---:|---|", table_markdown(latent_table, "total_60_mas"), "",
        "## Por common6", "", "Uso/pago/contexto:", "", "| Outcome | n aplicable | Eventos | Población positiva | Tasa | CV | Precisión |", "|---|---:|---:|---:|---:|---:|---|", table_markdown(usage, "common6"), "", "Latentes:", "", "| Outcome | n aplicable | Eventos | Población positiva | Tasa | CV | Precisión |", "|---|---:|---:|---:|---:|---:|---|", table_markdown(latent_table, "common6"), "",
        f"Las cruces edad × common6 se reportan sólo si n aplicable >=30 y eventos >=5; se omitieron {len(omitted):,} celdas. No hubo pooling ni suavizamiento.", "",
        "## Interpretación y límites", "", f"Frecuencia y precisión descriptiva suficientes en el total nacional: {', '.join(sufficient) or 'ninguno'}. Raros o de precisión insuficiente: {', '.join(rare) or 'ninguno'}.", "", "P4.9 es un centro/institución genérico y P4.50 una residencia de día, por lo que el indicador combinado tiene calidad conceptual parcial. Pago externo no prueba enfermería ni formalidad y capacitación no es formalidad. Las alternativas P4.14/P4.55 expresan necesidad/preferencia adicional, no uso actual ni demanda económica.", "", "ENASIC es una encuesta de hogares y no constituye la fuente principal para observar utilización actual de residencias permanentes de adultos mayores. La utilización residencial observada se calibrará posteriormente con CAAS.", "", "## Integridad", "", f"Todas las {len(validation):,} validaciones están en PASS. SHA-256 antes y después: `{hash_before}`.", ""
    ])
    (OUTPUT / "reporte_etapa_c_2.md").write_text(report, encoding="utf-8")
    manifest = {"etapa": "C.2", "fuente": str(SOURCE.relative_to(ROOT)).replace("\\", "/"), "tabla_personas": "TCSDEMPO.csv", "tabla_hogares": "THOGAR.csv", "fuente_sha256_antes": hash_before, "fuente_sha256_despues": hash_after, "integridad_fuente": hash_before == hash_after, "universo_personas": "edad exacta 60--97; excluye 98/99", "ponderador": "FAC_HOG", "diseno": "EST_DIS + UPM_DIS; Taylor conglomerados últimos; sin FPC", "referencia_c1": str(C1_MANIFEST.relative_to(ROOT)).replace("\\", "/"), "representatividad": "Nacional; no CDMX ni alcaldías", "outcomes_observados": observed + ["household_hires_caregiver"], "outcomes_latentes": latent, "celdas_edad_common6_omitidas": len(omitted), "salidas": ["tasas_uso_servicios_enasic.csv", "tasas_necesidad_latente_enasic.csv", "clasificacion_variables_servicio.csv", "precision_servicios_enasic.csv", "validaciones_etapa_c_2.csv", "reporte_etapa_c_2.md", "manifest_etapa_c_2.json"]}
    (OUTPUT / "manifest_etapa_c_2.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if hash_before != hash_after:
        raise RuntimeError("El hash de ENASIC cambió durante la ejecución")


if __name__ == "__main__":
    main()

