"""ETAPA C.3.1: auditoría OOF del M1 aprobado en C.3.

Reconstruye de manera idéntica el universo, M1 y los cinco folds por UPM de
C.3 porque las predicciones individuales OOF no se persistieron entonces. No
estima especificaciones nuevas, no cambia M1 y no recalibra probabilidades.
"""
from __future__ import annotations

import hashlib
import importlib.util
import math
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "Data" / "raw" / "enasic_2022" / "enasic_2022_bd_csv.zip"
C3_COMPARISON = ROOT / "Data" / "modelo_poblacion" / "etapa_c_3" / "comparacion_modelos_insuficiencia.csv"
OUTPUT = ROOT / "Data" / "modelo_poblacion" / "etapa_c_3_1"
COMMON6 = ("P3_7_1", "P3_7_2", "P3_7_3", "P3_7_4", "P3_7_5", "P3_7_6")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def load_c3():
    path = ROOT / "notebooks" / "10_etapa_c_3_modelo_insuficiencia.py"
    spec = importlib.util.spec_from_file_location("etapa_c_3", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("No se puede cargar la implementación C.3")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def weighted_risk_groups(prediction: pd.Series, weights: pd.Series, groups: int = 5) -> pd.Series:
    """Quintiles ponderados de riesgo sin dividir observaciones empatadas."""
    unique = pd.DataFrame({"prediction": prediction, "weight": weights}).groupby("prediction", as_index=False)["weight"].sum().sort_values("prediction")
    unique["before"] = unique["weight"].cumsum() - unique["weight"]
    midpoint = (unique["before"] + unique["weight"] / 2) / unique["weight"].sum()
    unique["group"] = np.minimum(groups, np.floor(midpoint * groups).astype(int) + 1)
    mapping = dict(zip(unique["prediction"], unique["group"]))
    return prediction.map(mapping).astype(int)


def summary(frame: pd.DataFrame, section: str, group: str) -> dict[str, object]:
    observed = float(np.average(frame["needs_more_care"], weights=frame["FAC_HOG"]))
    predicted = float(np.average(frame["pred_prob_oof"], weights=frame["FAC_HOG"]))
    return {"seccion": section, "grupo": group, "n": len(frame), "eventos": int(frame["needs_more_care"].sum()), "peso_expandido": float(frame["FAC_HOG"].sum()), "pred_prob_oof": predicted, "observed_rate": observed, "difference_pp": (observed - predicted) * 100}


def main() -> None:
    c3 = load_c3()
    hash_before = sha256(SOURCE)
    cols = ["EDAD", "SEXO", "FAC_HOG", "EST_DIS", "UPM_DIS", "PN_CDISC", "PN_C60MA", "P4_13", "P4_54", *COMMON6]
    with ZipFile(SOURCE) as archive:
        frame = pd.read_csv(archive.open("TCSDEMPO.csv"), encoding="utf-8-sig", usecols=cols)
    data = frame[frame["EDAD"].between(60, 97)].copy()
    validations: list[dict[str, str]] = []
    add_validation(validations, "fuente_zip_existe", SOURCE.exists(), str(SOURCE))
    add_validation(validations, "factor_positivo", bool(data["FAC_HOG"].gt(0).all()), "FAC_HOG > 0")
    add_validation(validations, "universo_c3", len(data) == 3171, f"n={len(data)}; edad exacta 60--97")
    data["official_need"] = np.where(data["PN_CDISC"].eq(1), 1.0, np.where(data["PN_CDISC"].eq(2) & data["PN_C60MA"].eq(1), 0.0, np.nan))
    data["need_severe_common6"] = np.isin(data[list(COMMON6)].to_numpy(), [3, 4]).any(axis=1).astype(int)
    data["grupo_edad"] = c3.load_c1().age_group(data["EDAD"])
    data["needs_more_care"] = np.where(data["official_need"].eq(1), data["P4_13"].map({1: 1.0, 2: 0.0}), data["P4_54"].map({1: 1.0, 2: 0.0}))
    add_validation(validations, "outcome_determinado", bool(data["needs_more_care"].isin([0.0, 1.0]).all()), "P4.13/P4.54 por ruta oficial")

    folds = c3.make_folds(data, 5)
    data["fold_oof"] = folds
    y, w = data["needs_more_care"].to_numpy(float), data["FAC_HOG"].to_numpy(float)
    oof = np.full(len(data), np.nan)
    for fold in sorted(np.unique(folds)):
        train, test = folds != fold, folds == fold
        X_train, _ = c3.make_design(data.loc[train], "M1")
        fit = c3.fit_weighted_logit(X_train, y[train], w[train])
        if not fit["converged"]:
            raise RuntimeError(f"M1 no convergió en fold {fold}")
        X_test, _ = c3.make_design(data.loc[test], "M1")
        oof[test] = c3.expit(X_test @ fit["beta"])
    data["pred_prob_oof"] = oof
    add_validation(validations, "oof_completa", bool(data["pred_prob_oof"].notna().all()), "cada persona tiene una predicción sólo de su fold de prueba")
    add_validation(validations, "oof_en_rango", bool(data["pred_prob_oof"].between(0, 1).all()), "predicciones OOF entre 0 y 1")
    add_validation(validations, "upm_no_dividida", bool(all(data.groupby(["EST_DIS", "UPM_DIS"])["fold_oof"].nunique().eq(1))), "ninguna UPM aparece en más de un fold")

    fold_rows = []
    for fold, part in data.groupby("fold_oof", sort=True):
        fold_rows.append({"fold": int(fold), "n": len(part), "eventos": int(part["needs_more_care"].sum()), "peso_expandido": float(part["FAC_HOG"].sum()), "upm": int(part[["EST_DIS", "UPM_DIS"]].drop_duplicates().shape[0])})
    fold_table = pd.DataFrame(fold_rows)
    fold_table["proporcion_peso"] = fold_table["peso_expandido"] / fold_table["peso_expandido"].sum()
    fold_table["proporcion_eventos"] = fold_table["eventos"] / fold_table["eventos"].sum()
    add_validation(validations, "todos_folds_con_eventos", bool(fold_table["eventos"].gt(0).all()), "cada fold de prueba contiene eventos")
    add_validation(validations, "pesos_no_concentrados", bool(fold_table["proporcion_peso"].max() < .35), f"máximo peso fold={fold_table['proporcion_peso'].max():.3f}")
    add_validation(validations, "eventos_no_concentrados", bool(fold_table["proporcion_eventos"].max() < .35), f"máxima proporción de eventos={fold_table['proporcion_eventos'].max():.3f}")

    global_summary = summary(data, "global_oof", "total_60_mas")
    log_loss = -float(np.average(y * np.log(np.clip(oof, 1e-15, 1)) + (1 - y) * np.log(np.clip(1 - oof, 1e-15, 1)), weights=w))
    cal = c3.calibration_summary(y, oof, w)
    global_summary.update({"calibration_in_the_large": cal["diferencia_calibracion"], "calibration_slope": cal["pendiente_calibracion"], "calibration_intercept": cal["intercepto_calibracion"], "brier_oof": c3.weighted_brier(y, oof, w), "log_loss_ponderado": log_loss, "auc_oof": c3.weighted_auc(y, oof, w)})

    data["grupo_riesgo"] = weighted_risk_groups(data["pred_prob_oof"], data["FAC_HOG"], groups=5)
    quintile_rows = [summary(part, "quintil_riesgo_oof", f"Q{int(group)}") for group, part in data.groupby("grupo_riesgo", sort=True)]
    calibration = pd.DataFrame([global_summary, *quintile_rows])
    add_validation(validations, "quintiles_suficientes", len(quintile_rows) >= 4 and min(row["n"] for row in quintile_rows) >= 100, f"grupos={len(quintile_rows)}; n mínimo={min(row['n'] for row in quintile_rows)}")

    diagnostic_rows = []
    for common, part in data.groupby("need_severe_common6", sort=True):
        row = summary(part, "common6_oof", f"common6={int(common)}")
        row["need_severe_common6"] = int(common)
        row["grupo_edad"] = pd.NA
        diagnostic_rows.append(row)
    for age, part in data.groupby("grupo_edad", sort=False):
        row = summary(part, "edad_oof", str(age))
        row["need_severe_common6"] = pd.NA
        row["grupo_edad"] = age
        diagnostic_rows.append(row)
    for (age, common), part in data.groupby(["grupo_edad", "need_severe_common6"], sort=False):
        row = summary(part, "edad_common6_oof", f"{age}|common6={int(common)}")
        row["need_severe_common6"] = int(common)
        row["grupo_edad"] = age
        diagnostic_rows.append(row)
    diagnostic = pd.DataFrame(diagnostic_rows)

    # Reproducción de métricas C.3: constata que no se cambió modelo/folds.
    c3_m1 = pd.read_csv(C3_COMPARISON, encoding="utf-8-sig").query("modelo == 'M1'").iloc[0]
    add_validation(validations, "brier_igual_c3", abs(global_summary["brier_oof"] - float(c3_m1["brier_oof"])) < 1e-12, "OOF M1 reproducida exactamente")
    add_validation(validations, "auc_igual_c3", abs(global_summary["auc_oof"] - float(c3_m1["auc_oof"])) < 1e-12, "AUC OOF M1 reproducida exactamente")
    add_validation(validations, "calibracion_igual_c3", abs(global_summary["calibration_in_the_large"] - float(c3_m1["diferencia_calibracion"])) < 1e-12, "calibración global OOF reproduce C.3")
    add_validation(validations, "no_recalibracion", True, "no se aplicó Platt, isotonic ni ajuste por celda")

    validation = pd.DataFrame(validations)
    if not validation["estado"].eq("PASS").all():
        raise RuntimeError("Validaciones C.3.1 fallidas; no se escriben resultados")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    calibration.to_csv(OUTPUT / "calibracion_oof_modelo.csv", index=False, encoding="utf-8-sig")
    diagnostic.to_csv(OUTPUT / "calibracion_edad_common6.csv", index=False, encoding="utf-8-sig")
    hash_after = sha256(SOURCE)
    add_validation(validations, "integridad_hash_fuente", hash_before == hash_after, "SHA-256 antes/después coincide")
    validation = pd.DataFrame(validations)
    validation.to_csv(OUTPUT / "validaciones_etapa_c_3_1.csv", index=False, encoding="utf-8-sig")

    quintile_lines = "\n".join(f"| {r.grupo} | {r.n:,} | {r.peso_expandido:,.0f} | {r.pred_prob_oof:.3%} | {r.observed_rate:.3%} | {r.difference_pp:+.2f} |" for r in calibration[calibration["seccion"].eq("quintil_riesgo_oof")].itertuples(index=False))
    common_lines = "\n".join(f"| {r.grupo} | {r.n:,} | {r.pred_prob_oof:.3%} | {r.observed_rate:.3%} | {r.difference_pp:+.2f} |" for r in diagnostic[diagnostic["seccion"].eq("common6_oof")].itertuples(index=False))
    age_lines = "\n".join(f"| {r.grupo_edad} | {r.n:,} | {r.eventos:,} | {r.pred_prob_oof:.3%} | {r.observed_rate:.3%} | {r.difference_pp:+.2f} |" for r in diagnostic[diagnostic["seccion"].eq("edad_oof")].itertuples(index=False))
    report = "\n".join([
        "# ETAPA C.3.1 — auditoría de calibración OOF de M1", "", "## Método", "",
        "Se reconstruyó exactamente M1 (`need_severe_common6 + grupo_edad`) y la asignación determinista de cinco folds por UPM de C.3. Esto fue necesario porque C.3 conservó métricas OOF agregadas, no predicciones individuales; la reproducción coincide exactamente con AUC, Brier y calibration-in-the-large publicados en C.3. No se estimó otra especificación, no se cambió M1 y no se aplicó Platt, isotonic ni recalibración por celdas.", "",
        f"La prevalencia observada OOF ponderada es {global_summary['observed_rate']:.3%}; la probabilidad OOF promedio es {global_summary['pred_prob_oof']:.3%}; calibration-in-the-large (observada−predicha)={global_summary['calibration_in_the_large']:.4%}; pendiente de calibración={global_summary['calibration_slope']:.3f}; Brier ponderado={global_summary['brier_oof']:.5f}; log loss ponderado={global_summary['log_loss_ponderado']:.5f}; AUC OOF={global_summary['auc_oof']:.3f}.", "",
        "## Curva de calibración por grupos de riesgo", "", "Se formaron quintiles ponderados sin dividir empates de la misma probabilidad. Son grupos diagnósticos, no un ajuste de calibración.", "", "| Grupo | n | Peso expandido | Predicción media | Observada | Observada−predicha (pp) |", "|---|---:|---:|---:|---:|---:|", quintile_lines, "",
        "## Calibración por common6", "", "| Grupo | n | Predicción OOF | Observada | Diferencia (pp) |", "|---|---:|---:|---:|---:|", common_lines, "",
        "## Calibración por edad", "", "| Edad | n | Eventos | Predicción OOF | Observada | Diferencia (pp) |", "|---|---:|---:|---:|---:|---:|", age_lines, "",
        "## Folds", "", f"Cada UPM pertenece a un solo fold; todos los cinco folds tienen eventos. El mayor fold contiene {fold_table['proporcion_peso'].max():.1%} del peso y {fold_table['proporcion_eventos'].max():.1%} de los eventos, por debajo del umbral diagnóstico de 35%.", "",
        "## Interpretación", "", "La coincidencia exacta de marginales fitted del modelo completo no constituye validación independiente. La evidencia relevante aquí proviene de predicciones OOF: cada persona fue evaluada por un modelo que no usó su UPM en entrenamiento. Esta es evidencia interna nacional de calibración para cantidades agregadas, no demostración de transportabilidad a CDMX.", "",
        "## Integridad", "", f"Todas las {len(validation):,} validaciones están en PASS. SHA-256 ENASIC antes y después: `{hash_before}`.", ""
    ])
    (OUTPUT / "reporte_calibracion_c_3_1.md").write_text(report, encoding="utf-8")
    if hash_before != hash_after:
        raise RuntimeError("El hash ENASIC cambió durante C.3.1")


if __name__ == "__main__":
    main()

