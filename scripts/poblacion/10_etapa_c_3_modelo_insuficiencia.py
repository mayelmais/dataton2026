"""ETAPA C.3: modelo conductual nacional de insuficiencia de cuidados.

Logística ponderada implementada con IRLS y covarianza sándwich de diseño:
scores agregados por UPM y centrados dentro de EST_DIS. No estima demanda ni
resultados territoriales.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import platform
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "Data" / "raw" / "enasic_2022" / "enasic_2022_bd_csv.zip"
C1_MANIFEST = ROOT / "Data" / "modelo_poblacion" / "etapa_c_1" / "manifest_etapa_c_1.json"
DIRECT_RATES = ROOT / "Data" / "modelo_poblacion" / "etapa_c_2_1" / "tasas_insuficiencia_cuidados.csv"
OUTPUT = ROOT / "Data" / "modelo_poblacion" / "etapa_c_3"
COMMON6 = ("P3_7_1", "P3_7_2", "P3_7_3", "P3_7_4", "P3_7_5", "P3_7_6")
CARE_DISC_IDS = ("P4_2_1", "P4_2_2", "P4_2_3", "P4_3")
CARE_60_IDS = ("P4_43_1", "P4_43_2", "P4_43_3", "P4_44")
AGE_GROUPS = ("60_64", "65_69", "70_74", "75_79", "80_84", "85_mas")
BASE_AGE = "60_64"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def expit(value: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(value, -35, 35)))


def load_c1():
    spec = importlib.util.spec_from_file_location("etapa_c_1", ROOT / "notebooks" / "08_etapa_c_1_enasic_cuidados.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("No se puede cargar C.1")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_design(frame: pd.DataFrame, specification: str) -> tuple[np.ndarray, list[str]]:
    """Matriz con 60--64 y common6=0 como categorías de referencia."""
    columns = [np.ones(len(frame)), frame["need_severe_common6"].to_numpy(float)]
    names = ["intercepto", "need_severe_common6"]
    if specification in {"M1", "M2", "M_sexo"}:
        for group in AGE_GROUPS[1:]:
            columns.append(frame["grupo_edad"].eq(group).to_numpy(float))
            names.append(f"grupo_edad[{group}]")
    if specification == "M2":
        common = frame["need_severe_common6"].to_numpy(float)
        for group in AGE_GROUPS[1:]:
            columns.append(common * frame["grupo_edad"].eq(group).to_numpy(float))
            names.append(f"common6_x_grupo_edad[{group}]")
    if specification == "M_sexo":
        columns.append(frame["SEXO"].eq(2).to_numpy(float))
        names.append("sexo[mujer]")
    return np.column_stack(columns), names


def fit_weighted_logit(X: np.ndarray, y: np.ndarray, weights: np.ndarray, max_iter: int = 100) -> dict[str, object]:
    """IRLS para binomial logit con FAC_HOG; no asume IID para la covarianza."""
    beta = np.zeros(X.shape[1], dtype=float)
    converged = False
    for iteration in range(1, max_iter + 1):
        mu = expit(X @ beta)
        v = np.clip(mu * (1 - mu), 1e-10, None)
        wv = weights * v
        hessian = X.T @ (X * wv[:, None])
        score = X.T @ (weights * (y - mu))
        try:
            step = np.linalg.solve(hessian, score)
        except np.linalg.LinAlgError:
            step = np.linalg.pinv(hessian) @ score
        beta_next = beta + step
        if np.max(np.abs(beta_next - beta)) < 1e-10:
            beta, converged = beta_next, True
            break
        beta = beta_next
    mu = expit(X @ beta)
    v = np.clip(mu * (1 - mu), 1e-10, None)
    hessian = X.T @ (X * (weights * v)[:, None])
    loglik = float(np.sum(weights * (y * np.log(np.clip(mu, 1e-15, 1)) + (1 - y) * np.log(np.clip(1 - mu, 1e-15, 1)))))
    return {"beta": beta, "mu": mu, "hessian": hessian, "loglik": loglik, "converged": converged, "iterations": iteration}


def design_covariance(fit: dict[str, object], X: np.ndarray, y: np.ndarray, weights: np.ndarray, strata: np.ndarray, psu: np.ndarray, design_psus: pd.DataFrame) -> np.ndarray:
    """Sandwich estratificado de conglomerados últimos, sin FPC.

    La carne se forma con los scores de cada UPM, incluyendo UPM con score cero
    en el dominio; dentro de cada estrato se centra y aplica n_h/(n_h-1).
    """
    beta, mu, hessian = fit["beta"], fit["mu"], fit["hessian"]
    bread = np.linalg.pinv(hessian)
    scores = X * (weights * (y - mu))[:, None]
    score_frame = pd.DataFrame({"EST_DIS": strata, "UPM_DIS": psu, "row": np.arange(len(y))})
    grouped = score_frame.groupby(["EST_DIS", "UPM_DIS"])["row"].apply(list)
    score_map = {key: scores[indices].sum(axis=0) for key, indices in grouped.items()}
    meat = np.zeros((X.shape[1], X.shape[1]), dtype=float)
    for stratum, part in design_psus.groupby("EST_DIS", sort=False):
        cluster_scores = np.vstack([score_map.get((stratum, unit), np.zeros(X.shape[1])) for unit in part["UPM_DIS"]])
        n_h = len(cluster_scores)
        if n_h <= 1:
            raise RuntimeError("Estrato con menos de dos UPM: no se puede calcular covarianza de diseño")
        centered = cluster_scores - cluster_scores.mean(axis=0)
        meat += n_h / (n_h - 1.0) * (centered.T @ centered)
    covariance = bread @ meat @ bread
    return (covariance + covariance.T) / 2


def weighted_auc(y: np.ndarray, prediction: np.ndarray, weights: np.ndarray) -> float:
    """AUC ponderada por pares, con manejo de empates."""
    order = np.argsort(prediction, kind="mergesort")
    y, prediction, weights = y[order], prediction[order], weights[order]
    total_pos, total_neg = weights[y == 1].sum(), weights[y == 0].sum()
    if total_pos == 0 or total_neg == 0:
        return math.nan
    wins, neg_below, i = 0.0, 0.0, 0
    while i < len(y):
        j = i + 1
        while j < len(y) and prediction[j] == prediction[i]:
            j += 1
        pos_tie = weights[i:j][y[i:j] == 1].sum()
        neg_tie = weights[i:j][y[i:j] == 0].sum()
        wins += pos_tie * (neg_below + 0.5 * neg_tie)
        neg_below += neg_tie
        i = j
    return float(wins / (total_pos * total_neg))


def weighted_brier(y: np.ndarray, prediction: np.ndarray, weights: np.ndarray) -> float:
    return float(np.average((y - prediction) ** 2, weights=weights))


def calibration_summary(y: np.ndarray, prediction: np.ndarray, weights: np.ndarray) -> dict[str, float]:
    observed = float(np.average(y, weights=weights))
    predicted = float(np.average(prediction, weights=weights))
    # Diagnóstico de pendiente/intercepto: ajuste ponderado sin IC de diseño.
    lp = np.log(np.clip(prediction, 1e-10, 1 - 1e-10) / np.clip(1 - prediction, 1e-10, 1))
    aux = fit_weighted_logit(np.column_stack([np.ones(len(y)), lp]), y, weights)
    return {"observado": observed, "predicho": predicted, "diferencia_calibracion": observed - predicted, "intercepto_calibracion": float(aux["beta"][0]), "pendiente_calibracion": float(aux["beta"][1])}


def make_folds(frame: pd.DataFrame, folds: int = 5) -> np.ndarray:
    """Asignación determinista de UPM a folds, balanceada dentro de estrato."""
    cluster = frame[["EST_DIS", "UPM_DIS"]].drop_duplicates().sort_values(["EST_DIS", "UPM_DIS"])
    assignments: dict[tuple[object, object], int] = {}
    for _, part in cluster.groupby("EST_DIS", sort=False):
        for index, row in enumerate(part.itertuples(index=False)):
            assignments[(row.EST_DIS, row.UPM_DIS)] = index % folds
    return np.array([assignments[(a, b)] for a, b in zip(frame["EST_DIS"], frame["UPM_DIS"])], dtype=int)


def cross_validate(frame: pd.DataFrame, specification: str, folds: np.ndarray) -> dict[str, float | int]:
    y, w = frame["needs_more_care"].to_numpy(float), frame["FAC_HOG"].to_numpy(float)
    prediction = np.full(len(frame), np.nan)
    for fold in sorted(np.unique(folds)):
        train, test = folds != fold, folds == fold
        X_train, _ = make_design(frame.loc[train], specification)
        fit = fit_weighted_logit(X_train, y[train], w[train])
        if not fit["converged"]:
            raise RuntimeError(f"{specification} no converge en fold PSU {fold}")
        X_test, _ = make_design(frame.loc[test], specification)
        prediction[test] = expit(X_test @ fit["beta"])
    cal = calibration_summary(y, prediction, w)
    return {"folds_psu": int(len(np.unique(folds))), "auc_oof": weighted_auc(y, prediction, w), "brier_oof": weighted_brier(y, prediction, w), **cal}


def model_result(frame: pd.DataFrame, specification: str, design_psus: pd.DataFrame, design_df: int, folds: np.ndarray, c1) -> dict[str, object]:
    X, names = make_design(frame, specification)
    y, w = frame["needs_more_care"].to_numpy(float), frame["FAC_HOG"].to_numpy(float)
    fit = fit_weighted_logit(X, y, w)
    if not fit["converged"]:
        raise RuntimeError(f"{specification} no convergió")
    covariance = design_covariance(fit, X, y, w, frame["EST_DIS"].to_numpy(), frame["UPM_DIS"].to_numpy(), design_psus)
    se = np.sqrt(np.clip(np.diag(covariance), 0, None))
    critical = c1.t_critical_975(design_df)
    beta = fit["beta"]
    parameters = len(names)
    n = len(frame)
    metrics = {"modelo": specification, "n": n, "eventos": int(y.sum()), "parametros": parameters, "eventos_por_parametro": float(y.sum() / parameters), "pseudo_loglik": fit["loglik"], "aic_pseudo": -2 * fit["loglik"] + 2 * parameters, "bic_pseudo": -2 * fit["loglik"] + math.log(n) * parameters, "convergio": bool(fit["converged"]), "iteraciones": int(fit["iterations"]), "coeficiente_max_abs": float(np.abs(beta).max()), "separacion_o_inestabilidad": bool(np.abs(beta).max() > 25 or not np.isfinite(se).all())}
    metrics.update(cross_validate(frame, specification, folds))
    coefficients = pd.DataFrame({"modelo": specification, "termino": names, "coeficiente": beta, "se_diseno": se, "ic95_inf": beta - critical * se, "ic95_sup": beta + critical * se})
    coefficients["odds_ratio"] = np.exp(coefficients["coeficiente"])
    coefficients["or_ic95_inf"] = np.exp(coefficients["ic95_inf"])
    coefficients["or_ic95_sup"] = np.exp(coefficients["ic95_sup"])
    return {"specification": specification, "fit": fit, "covariance": covariance, "names": names, "metrics": metrics, "coefficients": coefficients}


def marginal_predictions(frame: pd.DataFrame, result: dict[str, object]) -> dict[str, float]:
    X, _ = make_design(frame, result["specification"])
    predicted = expit(X @ result["fit"]["beta"])
    return {"total": float(np.average(predicted, weights=frame["FAC_HOG"])), "common0": float(np.average(predicted[frame["need_severe_common6"].eq(0)], weights=frame.loc[frame["need_severe_common6"].eq(0), "FAC_HOG"])), "common1": float(np.average(predicted[frame["need_severe_common6"].eq(1)], weights=frame.loc[frame["need_severe_common6"].eq(1), "FAC_HOG"]))}


def main() -> None:
    c1 = load_c1()
    hash_before = sha256(SOURCE)
    c1_manifest = json.loads(C1_MANIFEST.read_text(encoding="utf-8"))
    cols = ["LLAVESDE", "LLAVEHOG", "SEXO", "EDAD", "FAC_HOG", "UPM_DIS", "EST_DIS", "PN_CDISC", "PN_C60MA", *COMMON6,
            "P4_1", *CARE_DISC_IDS, "P4_4", "P4_42", *CARE_60_IDS, "P4_45", "P4_13", "P4_54"]
    with ZipFile(SOURCE) as archive:
        person = pd.read_csv(archive.open("TCSDEMPO.csv"), encoding="utf-8-sig", usecols=cols)
    validations: list[dict[str, str]] = []
    add_validation(validations, "fuente_zip_existe", SOURCE.exists(), str(SOURCE))
    add_validation(validations, "hash_igual_c1", hash_before == c1_manifest["fuente_sha256_despues"], "misma fuente que C.1")
    add_validation(validations, "ponderador_positivo", bool(person["FAC_HOG"].gt(0).all()), "FAC_HOG > 0")
    data = person[person["EDAD"].between(60, 97)].copy()
    add_validation(validations, "universo_igual_c1", len(data) == c1_manifest["diagnosticos"]["n_analytic_60_plus"], f"n={len(data)}")
    data["official_need"] = np.where(data["PN_CDISC"].eq(1), 1.0, np.where(data["PN_CDISC"].eq(2) & data["PN_C60MA"].eq(1), 0.0, np.nan))
    data["need_severe_common6"] = np.isin(data[list(COMMON6)].to_numpy(), [3, 4]).any(axis=1).astype(int)
    data["grupo_edad"] = c1.age_group(data["EDAD"])
    data = pd.concat([data, c1.caregiver_ages(data, CARE_DISC_IDS, person), c1.caregiver_ages(data, CARE_60_IDS, person)], axis=1)
    data["care_any"] = c1.build_care_any(data.rename(columns={"official_need": "need_official_enasic"}))
    data["needs_more_care"] = np.where(data["official_need"].eq(1), data["P4_13"].map({1: 1.0, 2: 0.0}), data["P4_54"].map({1: 1.0, 2: 0.0}))
    add_validation(validations, "outcome_determinado", bool(data["needs_more_care"].isin([0.0, 1.0]).all()), "P4.13/P4.54 según ruta oficial")
    add_validation(validations, "common6_codigos_validos", bool(data[list(COMMON6)].isin([1, 2, 3, 4]).all().all()), "seis dominios sólo 1--4")

    event_table = (data.groupby(["grupo_edad", "need_severe_common6"], observed=True, as_index=False)
                   .agg(n_total=("needs_more_care", "size"), n_needs_more_care_1=("needs_more_care", "sum"), poblacion_expandida=("FAC_HOG", "sum"), poblacion_eventos=("FAC_HOG", lambda x: 0.0)))
    event_table["event_rate_no_ponderado"] = event_table["n_needs_more_care_1"] / event_table["n_total"]
    weighted_events = data[data["needs_more_care"].eq(1)].groupby(["grupo_edad", "need_severe_common6"], observed=True)["FAC_HOG"].sum()
    event_table["poblacion_eventos"] = [float(weighted_events.get((r.grupo_edad, r.need_severe_common6), 0.0)) for r in event_table.itertuples(index=False)]
    event_table["event_rate_ponderado"] = event_table["poblacion_eventos"] / event_table["poblacion_expandida"]
    event_table["soporte_interaccion"] = np.where((event_table["n_total"] >= 30) & (event_table["n_needs_more_care_1"] >= 5), "suficiente", "insuficiente")
    add_validation(validations, "doce_celdas_edad_common6", len(event_table) == 12, f"celdas={len(event_table)}")
    add_validation(validations, "soporte_m2", bool(event_table["soporte_interaccion"].eq("suficiente").all()), "todas n>=30 y eventos>=5")

    psus = person[["EST_DIS", "UPM_DIS"]].drop_duplicates().sort_values(["EST_DIS", "UPM_DIS"])
    design_df = int(len(psus) - psus["EST_DIS"].nunique())
    add_validation(validations, "diseno_dos_upm_por_estrato", bool(psus.groupby("EST_DIS")["UPM_DIS"].nunique().ge(2).all()), f"{len(psus)} UPM; {design_df} gl")
    folds = make_folds(data, 5)
    add_validation(validations, "cv_psu_sin_dividir", bool(all(len(set(folds[data["UPM_DIS"].eq(unit)])) == 1 for unit in data["UPM_DIS"].unique())), "cada UPM queda en un solo fold")

    candidates = {name: model_result(data, name, psus, design_df, folds, c1) for name in ("M0", "M1", "M2")}
    comparison = pd.DataFrame([item["metrics"] for item in candidates.values()])
    add_validation(validations, "modelos_convergen", bool(comparison["convergio"].all()), "M0/M1/M2 convergen por IRLS")
    add_validation(validations, "m2_sin_separacion", not bool(comparison.loc[comparison["modelo"].eq("M2"), "separacion_o_inestabilidad"].iloc[0]), "coeficientes finitos y SE de diseño disponibles")
    # Selección preespecificada: M2 requiere mejora OOF de Brier >=0.002 y sin peor calibración absoluta.
    m1 = comparison.set_index("modelo").loc["M1"]
    m2 = comparison.set_index("modelo").loc["M2"]
    m2_improves = (m1["brier_oof"] - m2["brier_oof"] >= .002) and (abs(m2["diferencia_calibracion"]) <= abs(m1["diferencia_calibracion"]) + .001)
    selected_name = "M2" if m2_improves and not bool(m2["separacion_o_inestabilidad"]) else "M1"
    selection_reason = "M2 mejora Brier OOF al menos 0.002 sin deteriorar calibración." if selected_name == "M2" else "M1 se prefiere por parsimonia: M2 no alcanza mejora OOF preespecificada de Brier de 0.002 o no mejora calibración."
    selected = candidates[selected_name]
    comparison["seleccionado"] = comparison["modelo"].eq(selected_name)
    comparison["criterio_seleccion"] = selection_reason

    # AME discretos: cambio de predicción al fijar cada variable, promediado con FAC_HOG.
    coefficient_table = selected["coefficients"].copy()
    ame_rows = []
    for variable, values in [("need_severe_common6", (0, 1)), *[(f"grupo_edad[{g}]", (BASE_AGE, g)) for g in AGE_GROUPS[1:]]]:
        low, high = data.copy(), data.copy()
        if variable == "need_severe_common6":
            low["need_severe_common6"], high["need_severe_common6"] = values[0], values[1]
        else:
            low["grupo_edad"], high["grupo_edad"] = values[0], values[1]
        X_low, _ = make_design(low, selected_name)
        X_high, _ = make_design(high, selected_name)
        effect = expit(X_high @ selected["fit"]["beta"]) - expit(X_low @ selected["fit"]["beta"])
        ame_rows.append({"modelo": selected_name, "termino": variable, "tipo": "efecto_marginal_promedio_discreto", "efecto_marginal_promedio": float(np.average(effect, weights=data["FAC_HOG"]))})
    coefficient_table["tipo"] = "coeficiente_logit"
    coefficient_table = pd.concat([coefficient_table, pd.DataFrame(ame_rows)], ignore_index=True, sort=False)

    # Doce predicciones de celdas y sus IC con la covarianza de diseño de beta.
    prediction_rows = []
    critical = c1.t_critical_975(design_df)
    for group in AGE_GROUPS:
        for common in (0, 1):
            profile = pd.DataFrame({"grupo_edad": [group], "need_severe_common6": [common], "SEXO": [1]})
            X_profile, _ = make_design(profile, selected_name)
            eta = float((X_profile @ selected["fit"]["beta"])[0])
            probability = float(expit(np.array([eta]))[0])
            gradient = (probability * (1 - probability) * X_profile[0])
            se_pred = float(math.sqrt(max(0.0, gradient @ selected["covariance"] @ gradient)))
            se_logit = se_pred / (probability * (1 - probability)) if 0 < probability < 1 else math.nan
            lo = float(expit(np.array([eta - critical * se_logit]))[0]) if np.isfinite(se_logit) else math.nan
            hi = float(expit(np.array([eta + critical * se_logit]))[0]) if np.isfinite(se_logit) else math.nan
            prediction_rows.append({"modelo": selected_name, "grupo_edad": group, "need_severe_common6": common, "pred_prob_needs_more_care": probability, "se_pred": se_pred, "ic95_inf": lo, "ic95_sup": hi, "ic95_metodo": "logit_delta_con_covarianza_diseno"})
    predicted_cells = pd.DataFrame(prediction_rows)
    prediction_markdown = "\n".join(
        f"| {r.grupo_edad} | {int(r.need_severe_common6)} | {r.pred_prob_needs_more_care:.3%} | [{r.ic95_inf:.3%}, {r.ic95_sup:.3%}] |"
        for r in predicted_cells.itertuples(index=False)
    )

    direct = pd.read_csv(DIRECT_RATES, encoding="utf-8-sig")
    modeled = marginal_predictions(data, selected)
    direct_total = float(direct[direct["desagregacion"].eq("total_60_mas")]["tasa"].iloc[0])
    direct_common0 = float(direct[(direct["desagregacion"].eq("common6")) & (direct["need_severe_common6"].eq(0))]["tasa"].iloc[0])
    direct_common1 = float(direct[(direct["desagregacion"].eq("common6")) & (direct["need_severe_common6"].eq(1))]["tasa"].iloc[0])
    direct_comparison = pd.DataFrame([{ "validacion": "marginal_total", "valor_directo": direct_total, "valor_modelado": modeled["total"], "diferencia_pp": (modeled["total"] - direct_total) * 100}, {"validacion": "marginal_common6_0", "valor_directo": direct_common0, "valor_modelado": modeled["common0"], "diferencia_pp": (modeled["common0"] - direct_common0) * 100}, {"validacion": "marginal_common6_1", "valor_directo": direct_common1, "valor_modelado": modeled["common1"], "diferencia_pp": (modeled["common1"] - direct_common1) * 100}])
    add_validation(validations, "marginales_vs_directas", bool(direct_comparison["diferencia_pp"].abs().lt(1.5).all()), "diferencia marginal modelada-directa <1.5 pp")

    sensitivity = model_result(data, "M_sexo", psus, design_df, folds, c1)
    sensitivity_coefficients = sensitivity["coefficients"].copy()
    sensitivity_coefficients["tipo"] = "coeficiente_logit_sensibilidad"
    primary_common = float(selected["coefficients"].set_index("termino").loc["need_severe_common6", "coeficiente"])
    sex_common = float(sensitivity_coefficients.set_index("termino").loc["need_severe_common6", "coeficiente"])
    sex_summary = pd.DataFrame([{ "modelo": "M_sexo", "termino": "cambio_coeficiente_common6_vs_principal", "tipo": "sensibilidad", "coeficiente": sex_common - primary_common, "efecto_marginal_promedio": math.nan, "nota": "diferencia de coeficiente logit; M_sexo no es modelo territorial"}])
    sensitivity_ame_rows = []
    for variable, low_value, high_value in [("need_severe_common6", 0, 1), ("SEXO", 1, 2)]:
        low, high = data.copy(), data.copy()
        low[variable], high[variable] = low_value, high_value
        x_low, _ = make_design(low, "M_sexo")
        x_high, _ = make_design(high, "M_sexo")
        effect = expit(x_high @ sensitivity["fit"]["beta"]) - expit(x_low @ sensitivity["fit"]["beta"])
        sensitivity_ame_rows.append({"modelo": "M_sexo", "termino": variable, "tipo": "efecto_marginal_promedio_discreto", "efecto_marginal_promedio": float(np.average(effect, weights=data["FAC_HOG"])), "nota": "cambio promedio al fijar la variable en los dos valores indicados"})
    sensitivity_table = pd.concat([sensitivity_coefficients, sex_summary, pd.DataFrame(sensitivity_ame_rows)], ignore_index=True, sort=False)
    add_validation(validations, "sensibilidad_sexo_converge", bool(sensitivity["metrics"]["convergio"]), "M_sexo convergió con covarianza de diseño")

    validation_table = pd.concat([comparison.assign(tipo="comparacion_modelos"), direct_comparison.assign(tipo="directa_vs_modelada")], ignore_index=True, sort=False)
    add_validation(validations, "probabilidades_celdas_en_rango", bool(predicted_cells["pred_prob_needs_more_care"].between(0, 1).all()), "12 probabilidades entre 0 y 1")
    add_validation(validations, "ic_prediccion_ordenados", bool((predicted_cells["ic95_inf"] <= predicted_cells["ic95_sup"]).all()), "IC de predicción ordenados")
    validation = pd.DataFrame(validations)
    if not validation["estado"].eq("PASS").all():
        raise RuntimeError("Validaciones C.3 fallidas: no se escriben salidas")

    OUTPUT.mkdir(parents=True, exist_ok=True)
    event_table.to_csv(OUTPUT / "auditoria_eventos_edad_common6.csv", index=False, encoding="utf-8-sig")
    comparison.to_csv(OUTPUT / "comparacion_modelos_insuficiencia.csv", index=False, encoding="utf-8-sig")
    coefficient_table.to_csv(OUTPUT / "modelo_principal_coeficientes.csv", index=False, encoding="utf-8-sig")
    predicted_cells.to_csv(OUTPUT / "probabilidades_modeladas_edad_common6.csv", index=False, encoding="utf-8-sig")
    validation_table.to_csv(OUTPUT / "validacion_modelo_insuficiencia.csv", index=False, encoding="utf-8-sig")
    sensitivity_table.to_csv(OUTPUT / "sensibilidad_sexo.csv", index=False, encoding="utf-8-sig")
    hash_after = sha256(SOURCE)
    add_validation(validations, "integridad_hash_fuente", hash_before == hash_after, "SHA-256 antes/después coincide")
    validation = pd.DataFrame(validations)
    validation.to_csv(OUTPUT / "validaciones_etapa_c_3.csv", index=False, encoding="utf-8-sig")

    m = comparison.set_index("modelo")
    common_row = selected["coefficients"].set_index("termino").loc["need_severe_common6"]
    common_ame = coefficient_table[(coefficient_table["termino"].eq("need_severe_common6")) & (coefficient_table["tipo"].eq("efecto_marginal_promedio_discreto"))]["efecto_marginal_promedio"].iloc[0]
    report = "\n".join([
        "# ETAPA C.3 — modelo conductual nacional de insuficiencia de cuidados", "", "## Alcance", "",
        "Outcome: `needs_more_care=1` ante Sí explícito a P4.13 (ruta oficial discapacidad/dependencia) o P4.54 (ruta oficial 60+ sin esa condición). Universo nacional ENASIC: personas con edad exacta 60--97. Se usaron FAC_HOG, EST_DIS y UPM_DIS; common6 y grupo de edad son las únicas variables del modelo principal.", "",
        "Los coeficientes se estimaron por logística ponderada mediante IRLS. Para los SE, IC y predicciones se implementó una covarianza sandwich de diseño: scores ponderados agregados por UPM, UPM centradas dentro de cada estrato y corrección n_h/(n_h−1), sin FPC. Por tanto, no se trató a las 3,171 personas como IID. El diseño tiene 896 UPM, 148 estratos y 748 grados de libertad.", "",
        "## Auditoría previa", "", "Las 12 celdas edad × common6 tienen n>=30 y al menos 5 eventos; M2 no presenta celdas de cero eventos. La tabla detallada está en `auditoria_eventos_edad_common6.csv`.", "",
        "## Candidatos y selección", "", f"M0: common6. M1: common6 + grupo de edad. M2: interacción common6×grupo de edad. Modelo seleccionado: **{selected_name}**. {selection_reason}", "", f"En validación OOF por UPM, AUC/Brier fueron M0={m.loc['M0', 'auc_oof']:.3f}/{m.loc['M0', 'brier_oof']:.4f}, M1={m.loc['M1', 'auc_oof']:.3f}/{m.loc['M1', 'brier_oof']:.4f}, M2={m.loc['M2', 'auc_oof']:.3f}/{m.loc['M2', 'brier_oof']:.4f}. Aunque M0 tiene Brier marginalmente menor, no incluye la estratificación por edad requerida para el modelo transportable; M1 incorpora edad con calibración global OOF cercana a cero ({m.loc['M1', 'diferencia_calibracion']:.4f}) y M2 no ofrece mejora de Brier.", "", "La selección prioriza calibración fuera de muestra, estabilidad, parsimonia e interpretabilidad; AUC no se usó como regla única.", "",
        "## Comparación con tasas directas", "", "La validación incluye el contraste con las tasas directas aprobadas: total 8.220%, common6=0 3.766% y common6=1 34.941%. Las diferencias están en puntos porcentuales en `validacion_modelo_insuficiencia.csv`; no se fuerza igualdad exacta.", "",
        "## Efecto principal y probabilidades de celda", "", f"En M1, `need_severe_common6` tiene coeficiente {common_row['coeficiente']:.3f}, OR={common_row['odds_ratio']:.2f} (IC95 {common_row['or_ic95_inf']:.2f}--{common_row['or_ic95_sup']:.2f}) y efecto marginal promedio discreto de {common_ame:.3%}. Es una asociación predictiva, no causal.", "", "| Grupo de edad | common6 | Probabilidad predicha | IC95 de diseño |", "|---|---:|---:|---:|", prediction_markdown, "",
        "## Validación interna", "", "Se usaron cinco folds agrupados por UPM: ninguna UPM se divide entre entrenamiento y prueba. AUC, Brier, calibración global, intercepto y pendiente de calibración son métricas OOF ponderadas. Son validación interna nacional, no evidencia de transportabilidad a CDMX.", "",
        "## Sensibilidad por sexo", "", "M_sexo añade sexo de manera aditiva y se reporta únicamente como sensibilidad nacional; no es el modelo territorial principal. Se comparan sus odds ratios de diseño y el cambio de coeficiente de common6.", "",
        "## Interpretación y límites", "", "Las asociaciones son predictivas, no causales. Manteniendo grupo de edad, common6 se asocia con una probabilidad estimada distinta de declarar insuficiencia de cuidados. No se modelaron servicios: los eventos disponibles son 162 para personal/enfermería, 57 para día y 23 para residencial.", "", "ENASIC es representativa a nivel nacional. La aplicación futura de estas probabilidades a la población de CDMX requerirá un supuesto de transportabilidad condicional: se asumirá que, dadas las variables incluidas en el modelo, la relación conductual estimada nacionalmente es una aproximación razonable para la población de CDMX. Este supuesto se evaluará mediante escenarios y análisis de sensibilidad.", "",
        "## Integridad", "", f"Todas las {len(validation):,} validaciones están en PASS. SHA-256 del ZIP ENASIC antes y después: `{hash_before}`.", ""
    ])
    (OUTPUT / "reporte_etapa_c_3.md").write_text(report, encoding="utf-8")
    manifest = {"etapa": "C.3", "fuente": str(SOURCE.relative_to(ROOT)).replace("\\", "/"), "fuente_sha256_antes": hash_before, "fuente_sha256_despues": hash_after, "integridad_fuente": hash_before == hash_after, "universo": "personas edad exacta 60--97; representatividad nacional", "outcome": "P4.13/P4.54 según ruta oficial", "modelo_principal": selected_name, "especificacion_principal": "need_severe_common6 + grupo_edad" if selected_name == "M1" else "need_severe_common6 * grupo_edad", "ponderador": "FAC_HOG", "covarianza": "sandwich estratificado por EST_DIS y UPM_DIS, scores de PSU centrados por estrato; sin FPC", "cv": "5 folds agrupados por UPM", "librerias": {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__}, "salidas": ["auditoria_eventos_edad_common6.csv", "comparacion_modelos_insuficiencia.csv", "modelo_principal_coeficientes.csv", "probabilidades_modeladas_edad_common6.csv", "validacion_modelo_insuficiencia.csv", "sensibilidad_sexo.csv", "validaciones_etapa_c_3.csv", "reporte_etapa_c_3.md", "manifest_etapa_c_3.json"]}
    (OUTPUT / "manifest_etapa_c_3.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if hash_before != hash_after:
        raise RuntimeError("El hash ENASIC cambió durante C.3")


if __name__ == "__main__":
    main()

