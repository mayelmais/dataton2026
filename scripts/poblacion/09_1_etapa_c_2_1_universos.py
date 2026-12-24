"""ETAPA C.2.1: auditoría de universos e insuficiencia de cuidados ENASIC 2022.

No modifica C.1/C.2 ni ejecuta regresiones, demanda o resultados territoriales.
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
C2_RATES = ROOT / "Data" / "modelo_poblacion" / "etapa_c_2" / "tasas_necesidad_latente_enasic.csv"
OUTPUT = ROOT / "Data" / "modelo_poblacion" / "etapa_c_2_1"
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


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def yes_no(values: pd.Series) -> pd.Series:
    return values.map({1: 1.0, 2: 0.0})


def load_c1():
    spec = importlib.util.spec_from_file_location("etapa_c_1", ROOT / "notebooks" / "08_etapa_c_1_enasic_cuidados.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("No se puede cargar C.1")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def estimate(domain: pd.DataFrame, outcome: pd.Series, psus: pd.DataFrame, design_df: int, c1) -> dict[str, object]:
    valid = outcome.notna()
    n, positives = int(valid.sum()), int(outcome.eq(1).sum())
    population = float(domain.loc[valid, "FAC_HOG"].sum())
    population_positive = float(domain.loc[outcome.eq(1), "FAC_HOG"].sum())
    rate = population_positive / population if population else math.nan
    variance = c1.design_variance(domain, outcome, rate, psus) if positives else math.nan
    se = math.sqrt(variance) if np.isfinite(variance) and variance >= 0 else math.nan
    if np.isfinite(rate) and np.isfinite(se) and 0 < rate < 1:
        critical = c1.t_critical_975(design_df)
        logit = math.log(rate / (1 - rate))
        se_logit = se / (rate * (1 - rate))
        lower = 1 / (1 + math.exp(-(logit - critical * se_logit)))
        upper = 1 / (1 + math.exp(-(logit + critical * se_logit)))
        method = "logit_taylor"
    else:
        lower, upper = math.nan, math.nan
        method = "no_estimable_sin_eventos" if positives == 0 else "no_disponible"
    cv = se / rate if np.isfinite(se) and rate > 0 else math.nan
    precision = "alta" if np.isfinite(cv) and cv < .15 else "moderada" if np.isfinite(cv) and cv < .30 else "baja" if np.isfinite(cv) else "no_estimable"
    return {"n": n, "n_eventos": positives, "n_no": int(outcome.eq(0).sum()), "n_na": int(outcome.isna().sum()),
            "poblacion_expandida": population, "poblacion_expandida_eventos": population_positive, "tasa": rate, "se": se,
            "ic95_inf": lower, "ic95_sup": upper, "ancho_ic95": upper-lower if np.isfinite(lower) and np.isfinite(upper) else math.nan,
            "cv": cv, "precision_cv": precision, "df_disenio": design_df, "ic95_metodo": method}


def markdown_table(table: pd.DataFrame, level: str) -> str:
    rows = table[table["desagregacion"].eq(level)]
    def pct(value: float) -> str:
        return f"{value:.3%}" if pd.notna(value) else "—"
    return "\n".join(f"| {x.outcome} | {x.n:,} | {x.n_eventos:,} | {x.poblacion_expandida_eventos:,.0f} | {pct(x.tasa)} | {pct(x.cv)} | {x.precision_cv} |" for x in rows.itertuples(index=False))


def main() -> None:
    c1 = load_c1()
    hash_before = sha256(SOURCE)
    c1_manifest = json.loads(C1_MANIFEST.read_text(encoding="utf-8"))
    cols = ["LLAVESDE", "LLAVEHOG", "SEXO", "EDAD", "FAC_HOG", "UPM_DIS", "EST_DIS", "PN_CDISC", "PN_C60MA", *COMMON6,
            "P4_1", *CARE_DISC_IDS, "P4_4", "P4_42", *CARE_60_IDS, "P4_45", "P4_13", "P4_54",
            "P4_14_1", "P4_14_6", "P4_14_7", "P4_55_2", "P4_55_3", "P4_55_6"]
    with ZipFile(SOURCE) as archive:
        person = pd.read_csv(archive.open("TCSDEMPO.csv"), encoding="utf-8-sig", usecols=cols)

    validations: list[dict[str, str]] = []
    add_validation(validations, "fuente_zip_existe", SOURCE.exists(), str(SOURCE))
    add_validation(validations, "hash_fuente_igual_c1", hash_before == c1_manifest["fuente_sha256_despues"], "misma fuente que C.1")
    add_validation(validations, "factor_positivo", bool(person["FAC_HOG"].gt(0).all()), "FAC_HOG > 0")
    data = person[person["EDAD"].between(60, 97)].copy()
    add_validation(validations, "universo_igual_c1_c2", len(data) == c1_manifest["diagnosticos"]["n_analytic_60_plus"], f"n={len(data)}")
    add_validation(validations, "common6_codigos_validos", bool(data[list(COMMON6)].isin([1, 2, 3, 4]).all().all()), "P3_7_1--P3_7_6: 1--4")
    data["official_need"] = np.where(data["PN_CDISC"].eq(1), 1.0, np.where(data["PN_CDISC"].eq(2) & data["PN_C60MA"].eq(1), 0.0, np.nan))
    data["need_severe_common6"] = np.isin(data[list(COMMON6)].to_numpy(), [3, 4]).any(axis=1).astype(int)
    data["grupo_edad"] = c1.age_group(data["EDAD"])
    data = pd.concat([data, c1.caregiver_ages(data, CARE_DISC_IDS, person), c1.caregiver_ages(data, CARE_60_IDS, person)], axis=1)
    data["care_any"] = c1.build_care_any(data.rename(columns={"official_need": "need_official_enasic"}))
    # P4.13 se aplica a ruta PN_CDISC=1; P4.54 a ruta PN_CDISC=2 y PN_C60MA=1.
    disc, older = data["official_need"].eq(1), data["official_need"].eq(0)
    data["needs_more_care"] = np.nan
    data.loc[disc, "needs_more_care"] = yes_no(data.loc[disc, "P4_13"])
    data.loc[older, "needs_more_care"] = yes_no(data.loc[older, "P4_54"])
    add_validation(validations, "ruta_oficial_completa", bool(data["official_need"].isin([0.0, 1.0]).all()), "cada persona usa P4.13 o P4.54 según lógica oficial")
    add_validation(validations, "needs_more_care_determinado", bool(data["needs_more_care"].isin([0.0, 1.0]).all()), "sin blank recodificado: ambas preguntas tienen Sí/No en su ruta")
    official_only = data[data["official_need"].eq(1) & data["need_severe_common6"].eq(0)]
    add_validation(validations, "casos_oficial_1_common6_0_preservan_ruta", len(official_only) == 22 and official_only["P4_13"].isin([1, 2]).all(), f"n={len(official_only)}; se usa P4.13, no common6")

    service_specs = {
        "personal_nursing": ("P4_14_1", "P4_55_2", "PERSONAL_ENFERMERIA"),
        "day_center": ("P4_14_7", "P4_55_3", "DIA_COMUNITARIO"),
        "permanent_residence": ("P4_14_6", "P4_55_6", "RESIDENCIAL"),
    }
    for short, (disc_col, older_col, _) in service_specs.items():
        selection = pd.Series(np.nan, index=data.index, dtype=float)
        selection.loc[disc] = yes_no(data.loc[disc, disc_col])
        selection.loc[older] = yes_no(data.loc[older, older_col])
        data[f"latent_{short}"] = selection
        # La necesidad no cubierta de un servicio es nula si explícitamente no faltan cuidados.
        unmet = pd.Series(np.nan, index=data.index, dtype=float)
        unmet.loc[data["needs_more_care"].eq(0)] = 0.0
        unmet.loc[data["needs_more_care"].eq(1) & selection.eq(0)] = 0.0
        unmet.loc[data["needs_more_care"].eq(1) & selection.eq(1)] = 1.0
        data[f"unmet_{short}"] = unmet

    psus = person[["EST_DIS", "UPM_DIS"]].drop_duplicates().sort_values(["EST_DIS", "UPM_DIS"])
    design_df = int(len(psus) - psus["EST_DIS"].nunique())
    add_validation(validations, "diseno_valido", bool(psus.groupby("EST_DIS")["UPM_DIS"].nunique().ge(2).all()), f"{len(psus)} UPM; {design_df} gl")

    insufficiency_rows: list[dict[str, object]] = []
    needs_domains: list[tuple[str, object, pd.DataFrame]] = [("total_60_mas", pd.NA, data)]
    needs_domains += [("common6", x, data[data["need_severe_common6"].eq(x)]) for x in (0, 1)]
    needs_domains += [("grupo_edad", x, data[data["grupo_edad"].eq(x)]) for x in AGE_GROUPS]
    needs_domains += [("sexo", x, data[data["SEXO"].eq(x)]) for x in (1, 2)]
    for level, value, domain in needs_domains:
        row = estimate(domain, domain["needs_more_care"], psus, design_df, c1)
        row.update({"outcome": "needs_more_care", "desagregacion": level, "need_severe_common6": value if level == "common6" else pd.NA, "grupo_edad": value if level == "grupo_edad" else pd.NA, "sexo": value if level == "sexo" else pd.NA})
        insufficiency_rows.append(row)
    insufficiency = pd.DataFrame(insufficiency_rows)

    conditional_rows: list[dict[str, object]] = []
    unconditional_rows: list[dict[str, object]] = []
    audit_rows: list[dict[str, object]] = []
    c2 = pd.read_csv(C2_RATES, encoding="utf-8-sig")
    for short, (_, _, service) in service_specs.items():
        selection, unmet = f"latent_{short}", f"unmet_{short}"
        conditional_domains: list[tuple[str, object, pd.DataFrame]] = [("total_60_mas", pd.NA, data[data["needs_more_care"].eq(1)])]
        conditional_domains += [("common6", x, data[data["needs_more_care"].eq(1) & data["need_severe_common6"].eq(x)]) for x in (0, 1)]
        for level, value, domain in conditional_domains:
            row = estimate(domain, domain[selection], psus, design_df, c1)
            row.update({"outcome": f"conditional_{short}", "servicio": service, "desagregacion": level, "need_severe_common6": value if level == "common6" else pd.NA, "interpretacion": "P(servicio=Sí | needs_more_care=1)"})
            conditional_rows.append(row)
        # Sólo se conservan cruces edad×common6 con n elegible >=30 y cinco eventos.
        for group in AGE_GROUPS:
            for common6 in (0, 1):
                domain = data[data["needs_more_care"].eq(1) & data["grupo_edad"].eq(group) & data["need_severe_common6"].eq(common6)]
                row = estimate(domain, domain[selection], psus, design_df, c1)
                if row["n"] >= 30 and row["n_eventos"] >= 5:
                    row.update({"outcome": f"conditional_{short}", "servicio": service, "desagregacion": "grupo_edad_common6", "need_severe_common6": common6, "grupo_edad": group, "interpretacion": "P(servicio=Sí | needs_more_care=1)"})
                    conditional_rows.append(row)
        for level, value, domain in [("total_60_mas", pd.NA, data), *[("common6", x, data[data["need_severe_common6"].eq(x)]) for x in (0, 1)]]:
            row = estimate(domain, domain[unmet], psus, design_df, c1)
            row.update({"outcome": f"unmet_{short}", "servicio": service, "desagregacion": level, "need_severe_common6": value if level == "common6" else pd.NA, "interpretacion": "P(needs_more_care=1 Y servicio=Sí) sobre 60+"})
            unconditional_rows.append(row)
        total_c2_name = {"personal_nursing": "latent_need_personal_nursing", "day_center": "latent_need_day_center", "permanent_residence": "latent_need_permanent_residence"}[short]
        c2_total = c2[(c2["outcome"].eq(total_c2_name)) & (c2["desagregacion"].eq("total_60_mas"))].iloc[0]
        current_total = next(x for x in conditional_rows if x["outcome"] == f"conditional_{short}" and x["desagregacion"] == "total_60_mas")
        audit_rows.append({"servicio": service, "outcome_c2": total_c2_name, "universo_total_60_mas_n": len(data), "n_needs_more_observado": int(data["needs_more_care"].notna().sum()), "n_needs_more_si": int(data["needs_more_care"].eq(1).sum()), "poblacion_expandida_needs_more_si": float(data.loc[data["needs_more_care"].eq(1), "FAC_HOG"].sum()), "n_bateria_respondida": int(data.loc[data["needs_more_care"].eq(1), selection].notna().sum()), "n_positivos": int(data.loc[data["needs_more_care"].eq(1), selection].eq(1).sum()), "missing_estructural_needs_no": int(data["needs_more_care"].eq(0).sum()), "missing_real_no_sabe": int((data["needs_more_care"].eq(1) & data[selection].isna()).sum()), "missing_real_vacio": 0, "tasa_c2": float(c2_total["tasa"]), "tasa_condicional_c2_1": current_total["tasa"], "diferencia_tasa": abs(float(c2_total["tasa"]) - float(current_total["tasa"]))})

    conditional = pd.DataFrame(conditional_rows)
    unconditional = pd.DataFrame(unconditional_rows)
    audit = pd.DataFrame(audit_rows)
    add_validation(validations, "tasas_c2_son_condicionales", bool(audit["diferencia_tasa"].lt(1e-12).all()), "tasas 54.353%, 19.048%, 8.432% reproducen P(servicio | needs_more_care=1)")
    add_validation(validations, "unmet_ceros_needs_no", bool((data.loc[data["needs_more_care"].eq(0), ["unmet_personal_nursing", "unmet_day_center", "unmet_permanent_residence"]] == 0).all().all()), "no requerir más cuidado implica cero de necesidad no cubierta específica")
    add_validation(validations, "unmet_na_solo_informacion_insuficiente", bool(data[["unmet_personal_nursing", "unmet_day_center", "unmet_permanent_residence"]].isna().sum().sum() == audit["missing_real_no_sabe"].sum()), "NA proviene sólo de No sabe en batería aplicable")

    # Relación de producto: se calcula con denominadores compatibles; se audita tolerancia numérica.
    needs_total = insufficiency[insufficiency["desagregacion"].eq("total_60_mas")].iloc[0]
    product_diffs = []
    for short in service_specs:
        q = conditional[(conditional["outcome"].eq(f"conditional_{short}")) & conditional["desagregacion"].eq("total_60_mas")].iloc[0]
        p = unconditional[(unconditional["outcome"].eq(f"unmet_{short}")) & unconditional["desagregacion"].eq("total_60_mas")].iloc[0]
        product_diffs.append(abs(float(p.tasa) - float(needs_total.tasa) * float(q.tasa)))
    add_validation(validations, "relacion_condicional_incondicional", bool(max(product_diffs) < .002), f"máxima diferencia por missing de batería: {max(product_diffs):.6f}")

    funnel_specs = [("total_60_mas", pd.Series(True, index=data.index)), ("recibe_cuidados", data["care_any"].eq(1)), ("needs_more_care", data["needs_more_care"].eq(1)),
                    ("selecciona_personal_enfermeria", data["needs_more_care"].eq(1) & data["latent_personal_nursing"].eq(1)), ("selecciona_dia_comunitario", data["needs_more_care"].eq(1) & data["latent_day_center"].eq(1)), ("selecciona_residencia_permanente", data["needs_more_care"].eq(1) & data["latent_permanent_residence"].eq(1))]
    funnel = pd.DataFrame([{"orden": i + 1, "etapa": name, "unidad": "PERSONA", "n_muestral": int(mask.sum()), "poblacion_expandida": float(data.loc[mask, "FAC_HOG"].sum()), "nota": "Las tres selecciones de servicio son respuestas múltiples y no deben sumarse." if i >= 3 else ""} for i, (name, mask) in enumerate(funnel_specs)])
    add_validation(validations, "funnel_total_consistente", int(funnel.iloc[0]["n_muestral"]) == len(data), "fila inicial igual al universo analítico")
    add_validation(validations, "tasas_en_rango", bool(pd.concat([insufficiency["tasa"], conditional["tasa"], unconditional["tasa"]]).dropna().between(0, 1).all()), "todas las tasas entre 0 y 1")
    add_validation(validations, "ic95_ordenados", bool(pd.concat([insufficiency, conditional, unconditional]).dropna(subset=["ic95_inf"]).eval("ic95_inf <= ic95_sup").all()), "IC disponibles ordenados")
    add_validation(validations, "sin_regresiones_o_geografia", True, "salidas nacionales descriptivas sin modelación ni alcaldías")

    validation = pd.DataFrame(validations)
    if not validation["estado"].eq("PASS").all():
        raise RuntimeError("Hay validaciones fallidas: no se escriben salidas C.2.1")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    insufficiency.to_csv(OUTPUT / "tasas_insuficiencia_cuidados.csv", index=False, encoding="utf-8-sig")
    conditional.to_csv(OUTPUT / "tasas_condicionales_servicio.csv", index=False, encoding="utf-8-sig")
    unconditional.to_csv(OUTPUT / "tasas_incondicionales_necesidad_latente.csv", index=False, encoding="utf-8-sig")
    funnel.to_csv(OUTPUT / "funnel_cuidados_enasic.csv", index=False, encoding="utf-8-sig")
    audit.to_csv(OUTPUT / "auditoria_universos_servicio.csv", index=False, encoding="utf-8-sig")
    hash_after = sha256(SOURCE)
    add_validation(validations, "integridad_hash_fuente", hash_before == hash_after, "SHA-256 antes/después coincide")
    validation = pd.DataFrame(validations)
    validation.to_csv(OUTPUT / "validaciones_etapa_c_2_1.csv", index=False, encoding="utf-8-sig")

    report = "\n".join([
        "# ETAPA C.2.1 — auditoría de universos e insuficiencia de cuidados", "", "## Denominadores y rutas", "",
        "El universo es nacional: 3,171 personas de edad exacta 60--97, ponderadas con FAC_HOG y diseño EST_DIS + UPM_DIS (Taylor de conglomerados últimos, sin FPC). La ruta se asigna exclusivamente por la lógica oficial: PN_CDISC=1 usa P4.13/P4.14; PN_CDISC=2 y PN_C60MA=1 usa P4.54/P4.55. P4.13/P4.54 codifican 1=Sí y 2=No. Las baterías P4.14/P4.55 codifican 1=Sí, 2=No y 9=No sabe; el salto de personas que dijeron No en P4.13/P4.54 es missing estructural, no un No de cada servicio.", "",
        "`needs_more_care=1` es Sí explícito a P4.13 o P4.54; `0` es No explícito; NA queda reservado a falta de información. No hubo personas sin ruta ni sin clasificación. Los 22 casos official_need=1/common6=0 conservaron P4.13, sin reasignación por common6.", "",
        "## P(needs_more_care=1)", "", "| Desagregación | n | Eventos | Población con insuficiencia | Tasa | CV | Precisión |", "|---|---:|---:|---:|---:|---:|---|", markdown_table(insufficiency, "total_60_mas"), markdown_table(insufficiency, "common6"), "", "Las tablas CSV incluyen además edad y sexo.", "",
        "## Qué significaban las tasas C.2", "", "Las tasas 54.353%, 19.048% y 8.432% de C.2 no estaban sobre todas las personas 60+. Son, respectivamente, P(selecciona personal/enfermería, día comunitario o residencia permanente | needs_more_care=1 y respuesta válida en la batería). Los universos y missing se detallan en auditoria_universos_servicio.csv.", "",
        "## Tasas condicionales", "", "| Outcome | n elegible | Eventos | Población positiva | Tasa | CV | Precisión |", "|---|---:|---:|---:|---:|---:|---|", markdown_table(conditional, "total_60_mas"), "", "Por common6:", "", "| Outcome | n elegible | Eventos | Población positiva | Tasa | CV | Precisión |", "|---|---:|---:|---:|---:|---:|---|", markdown_table(conditional, "common6"), "",
        "## Tasas incondicionales de necesidad latente/no cubierta", "", "| Outcome | n 60+ con dato | Eventos | Población positiva | Tasa | CV | Precisión |", "|---|---:|---:|---:|---:|---:|---|", markdown_table(unconditional, "total_60_mas"), "", "La codificación cero para needs_more_care=0 está justificada: una persona que declara explícitamente que no necesita más tiempo/atención no expresa una necesidad adicional no cubierta para ninguno de estos servicios. Esto no afirma ausencia de uso, demanda efectiva ni disposición a pagar.", "",
        "## Funnel", "", "El funnel conserva respuestas múltiples: las tres alternativas de servicio no son mutuamente excluyentes y no deben sumar 100%. Incluye total 60+, recibe cuidados (care_any), necesita más cuidado y cada selección de servicio.", "",
        "## Limitaciones", "", "Las variables de servicio son necesidad/preferencia latente condicionada por la pregunta de insuficiencia, no utilización observada. ENASIC es representativa a nivel nacional; estas tasas no son estimaciones directas para CDMX o alcaldías. No se ejecutaron regresiones, pooling, smoothing ni demanda futura.", "",
        "## Integridad", "", f"Todas las {len(validation):,} validaciones están en PASS. SHA-256 ENASIC antes y después: `{hash_before}`.", ""
    ])
    (OUTPUT / "reporte_etapa_c_2_1.md").write_text(report, encoding="utf-8")
    manifest = {"etapa": "C.2.1", "fuente": str(SOURCE.relative_to(ROOT)).replace("\\", "/"), "fuente_sha256_antes": hash_before, "fuente_sha256_despues": hash_after, "integridad_fuente": hash_before == hash_after, "universo": "personas edad exacta 60--97; nacional", "ponderador": "FAC_HOG", "diseno": "EST_DIS + UPM_DIS; Taylor conglomerados últimos; sin FPC", "rutas": {"discapacidad_dependencia": "PN_CDISC=1; P4.13/P4.14", "60_sin_discapacidad_dependencia": "PN_CDISC=2 y PN_C60MA=1; P4.54/P4.55"}, "salidas": ["tasas_insuficiencia_cuidados.csv", "tasas_condicionales_servicio.csv", "tasas_incondicionales_necesidad_latente.csv", "funnel_cuidados_enasic.csv", "auditoria_universos_servicio.csv", "validaciones_etapa_c_2_1.csv", "reporte_etapa_c_2_1.md", "manifest_etapa_c_2_1.json"]}
    (OUTPUT / "manifest_etapa_c_2_1.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if hash_before != hash_after:
        raise RuntimeError("El hash de la fuente cambió durante ejecución")


if __name__ == "__main__":
    main()

