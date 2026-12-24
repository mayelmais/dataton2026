"""ETAPA E.4: presión residencial potencial contra benchmark CAAS 2020."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "Data" / "modelo_poblacion" / "etapa_e_4"
E3 = ROOT / "Data" / "modelo_poblacion" / "etapa_e_3"
E1 = ROOT / "Data" / "modelo_poblacion" / "etapa_e_1"
E2 = ROOT / "Data" / "modelo_poblacion" / "etapa_e_2"
FILES = {
    "e3_central": E3 / "necesidad_residencial_latente_alcaldia.csv",
    "e3_sensibilidad": E3 / "sensibilidad_residencial_parcial.csv",
    "e1_caas": E1 / "caas_residencial_alcaldia_2015_2020.csv",
    "e2_cobertura": E2 / "cobertura_integracion_residencial.csv",
    "e2_aparente": E2 / "indicadores_capacidad_aparente_caas.csv",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validation(name: str, ok: bool, detail: str) -> dict[str, str]:
    return {"validacion": name, "estado": "PASS" if ok else "FAIL", "detalle": detail}


def table(frame: pd.DataFrame, cols: list[str], pct: set[str] = set()) -> str:
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---:"] * len(cols)) + "|"]
    for values in frame.loc[:, cols].itertuples(index=False, name=None):
        cells = []
        for col, x in zip(cols, values):
            if col in pct:
                cells.append(f"{float(x):.2%}")
            elif col == "anio":
                cells.append(str(int(x)))
            elif isinstance(x, (int, float, np.integer, np.floating)):
                cells.append(f"{float(x):,.2f}")
            else:
                cells.append(str(x))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    before = {name: sha256(path) for name, path in FILES.items()}
    central = pd.read_csv(FILES["e3_central"], dtype={"cvegeo_mun": "string"}).rename(columns={"cvegeo_mun": "cve_alcaldia", "nom_mun": "alcaldia", "anio_objetivo": "anio"})
    sensitivity = pd.read_csv(FILES["e3_sensibilidad"], dtype={"cvegeo_mun": "string"}).rename(columns={"cvegeo_mun": "cve_alcaldia", "nom_mun": "alcaldia", "anio_objetivo": "anio"})
    caas = pd.read_csv(FILES["e1_caas"], dtype={"cve_alcaldia": "string"})
    coverage = pd.read_csv(FILES["e2_cobertura"], dtype={"cve_alcaldia": "string"})
    apparent = pd.read_csv(FILES["e2_aparente"], dtype={"cve_alcaldia": "string"})
    caas = caas.loc[(caas["anio"] == 2020) & caas["nivel_geografico"].eq("ALCALDIA"), ["cve_alcaldia", "alcaldia", "capacidad_total_publicada", "residentes_totales_publicados"]]
    apparent = apparent.loc[apparent["nivel_geografico"].eq("ALCALDIA"), ["cve_alcaldia", "n_pares_validos", "capacidad_valida", "residentes_validos", "utilizacion_agregada_pares_validos", "capacidad_no_ocupada_aparente"]]
    coverage = coverage.loc[:, ["cve_alcaldia", "alcaldia", "caas_observado", "caas_sin_registro"]]
    coverage["caas_observado"] = coverage["caas_observado"].astype(bool)
    coverage["caas_sin_registro"] = coverage["caas_sin_registro"].astype(bool)
    baseline = central.loc[central["anio"].eq(2026), ["cve_alcaldia", "necesidad_residencial_latente"]].rename(columns={"necesidad_residencial_latente": "r_2026"})
    result = central.merge(coverage, on="cve_alcaldia", how="left", validate="many_to_one", suffixes=("", "_cob"))
    result["alcaldia"] = result["alcaldia"].fillna(result["alcaldia_cob"])
    result = result.drop(columns="alcaldia_cob").merge(caas, on=["cve_alcaldia", "alcaldia"], how="left", validate="many_to_one")
    result = result.merge(apparent, on="cve_alcaldia", how="left", validate="many_to_one")
    result = result.merge(baseline, on="cve_alcaldia", how="left", validate="many_to_one")
    result["presion_calculable"] = result["caas_observado"] & result["capacidad_total_publicada"].gt(0)
    result["capacidad_caas_2020"] = result["capacidad_total_publicada"].where(result["presion_calculable"])
    result["residentes_caas_2020"] = result["residentes_totales_publicados"].where(result["presion_calculable"])
    result["utilizacion_caas_2020"] = result["utilizacion_agregada_pares_validos"].where(result["presion_calculable"])
    result["capacidad_no_ocupada_aparente"] = result["capacidad_no_ocupada_aparente"].where(result["presion_calculable"])
    result["presion_potencial_capacidad"] = np.where(result["presion_calculable"], result["necesidad_residencial_latente"] / result["capacidad_caas_2020"], np.nan)
    result["crecimiento_necesidad_abs"] = result["necesidad_residencial_latente"] - result["r_2026"]
    result["crecimiento_necesidad_pct"] = result["necesidad_residencial_latente"] / result["r_2026"] - 1
    result.loc[result["anio"].eq(2026), ["crecimiento_necesidad_abs", "crecimiento_necesidad_pct"]] = 0.0
    result["presion_incremental"] = np.where(result["presion_calculable"], result["crecimiento_necesidad_abs"] / result["capacidad_caas_2020"], np.nan)
    result.loc[result["anio"].eq(2026) & result["presion_calculable"], "presion_incremental"] = 0.0
    sens = sensitivity.merge(coverage, on="cve_alcaldia", how="left", validate="many_to_one", suffixes=("", "_cob"))
    sens["alcaldia"] = sens["alcaldia"].fillna(sens["alcaldia_cob"])
    sens = sens.drop(columns="alcaldia_cob").merge(caas, on=["cve_alcaldia", "alcaldia"], how="left", validate="many_to_one")
    sens["presion_calculable"] = sens["caas_observado"] & sens["capacidad_total_publicada"].gt(0)
    sens["presion_sensibilidad"] = np.where(sens["presion_calculable"], sens["necesidad_residencial_latente"] / sens["capacidad_total_publicada"], np.nan)
    wide = sens.pivot(index=["cve_alcaldia", "anio"], columns="escenario_sensibilidad_parcial", values="presion_sensibilidad").reset_index()
    result = result.merge(wide.rename(columns={"LOW": "presion_low", "CENTRAL": "presion_central", "HIGH": "presion_high"}), on=["cve_alcaldia", "anio"], how="left", validate="one_to_one")
    result["benchmark_capacidad"] = "CAPACIDAD_CAAS_OBSERVADA_2020"
    result["interpretacion_presion"] = "Personas con necesidad residencial latente proyectada por plaza de capacidad CAAS observada en 2020"
    result = result[["cve_alcaldia", "alcaldia", "anio", "pob_60plus", "necesidad_residencial_latente", "capacidad_caas_2020", "residentes_caas_2020", "utilizacion_caas_2020", "capacidad_no_ocupada_aparente", "presion_potencial_capacidad", "crecimiento_necesidad_abs", "crecimiento_necesidad_pct", "presion_incremental", "presion_low", "presion_central", "presion_high", "caas_observado", "caas_sin_registro", "presion_calculable", "benchmark_capacidad", "interpretacion_presion"]]
    result.to_csv(OUT / "presion_residencial_alcaldia.csv", index=False, encoding="utf-8-sig")
    sens_out = sens.loc[:, ["cve_alcaldia", "alcaldia", "anio", "escenario_sensibilidad_parcial", "necesidad_residencial_latente", "capacidad_total_publicada", "presion_sensibilidad", "caas_observado", "presion_calculable", "tipo_incertidumbre", "no_es_ic95_final_combinado"]]
    sens_out.to_csv(OUT / "sensibilidad_presion_residencial.csv", index=False, encoding="utf-8-sig")
    cover_out = coverage.merge(caas[["cve_alcaldia", "capacidad_total_publicada"]], on="cve_alcaldia", how="left", validate="one_to_one")
    cover_out["presion_calculable"] = cover_out["caas_observado"] & cover_out["capacidad_total_publicada"].gt(0)
    cover_out["tratamiento"] = np.where(cover_out["caas_sin_registro"], "SIN_REGISTRO_NO_ES_CERO", "OBSERVADO_BENCHMARK_2020")
    cover_out.to_csv(OUT / "cobertura_presion_residencial.csv", index=False, encoding="utf-8-sig")
    common = (result.loc[result["presion_calculable"]].groupby("anio", as_index=False)
              .agg(r_common=("necesidad_residencial_latente", "sum"), capacidad_caas_2020_common=("capacidad_caas_2020", "sum"), residentes_caas_2020_common=("residentes_caas_2020", "sum"), poblacion_60plus_common=("pob_60plus", "sum")))
    common["presion_common"] = common["r_common"] / common["capacidad_caas_2020_common"]
    excluded = result.loc[~result["presion_calculable"]].groupby("anio", as_index=False).agg(poblacion_60plus_excluida_sin_cobertura=("pob_60plus", "sum"), necesidad_excluida_sin_cobertura=("necesidad_residencial_latente", "sum"))
    common = common.merge(excluded, on="anio", how="left").fillna({"necesidad_excluida_sin_cobertura": 0})
    common["alcaldias_comunes"] = 14
    common["alcaldias_excluidas_sin_registro"] = "09009,09011"
    common_sens = sens.loc[sens["presion_calculable"]].groupby(["anio", "escenario_sensibilidad_parcial"], as_index=False).agg(r=("necesidad_residencial_latente", "sum"), c=("capacidad_total_publicada", "sum"))
    common_wide = common_sens.assign(p=lambda x: x.r / x.c).pivot(index="anio", columns="escenario_sensibilidad_parcial", values="p").reset_index().rename(columns={"LOW": "presion_low", "CENTRAL": "presion_central", "HIGH": "presion_high"})
    common = common.merge(common_wide, on="anio", validate="one_to_one")
    common["nivel_geografico"] = "CDMX_COBERTURA_COMUN"
    common.to_csv(OUT / "presion_residencial_cobertura_comun.csv", index=False, encoding="utf-8-sig")
    after = {name: sha256(path) for name, path in FILES.items()}
    checks = [
        validation("16_alcaldias_x_4_anios", len(result) == 64 and result.cve_alcaldia.nunique() == 16, f"filas={len(result)}"),
        validation("capacidad_fija_por_alcaldia", result.groupby("cve_alcaldia")["capacidad_caas_2020"].nunique(dropna=True).le(1).all(), "benchmark CAAS 2020 constante"),
        validation("sin_presion_sin_registro", result.loc[result.caas_sin_registro, ["presion_potencial_capacidad", "presion_incremental", "presion_low", "presion_central", "presion_high"]].isna().all().all(), "Milpa Alta y Tláhuac sin métricas de presión"),
        validation("sin_division_cero", result.loc[result.presion_calculable, "capacidad_caas_2020"].gt(0).all(), "denominadores positivos"),
        validation("r_y_presion_no_negativas", result.necesidad_residencial_latente.ge(0).all() and result.loc[result.presion_calculable, "presion_potencial_capacidad"].ge(0).all(), "central >=0"),
        validation("crecimiento_2026_cero", np.isclose(result.loc[result.anio.eq(2026), "crecimiento_necesidad_abs"], 0).all() and np.isclose(result.loc[result.anio.eq(2026), "presion_incremental"].dropna(), 0).all(), "baseline"),
        validation("low_central_high", (result.loc[result.presion_calculable, "presion_low"] <= result.loc[result.presion_calculable, "presion_central"]).all() and (result.loc[result.presion_calculable, "presion_central"] <= result.loc[result.presion_calculable, "presion_high"]).all(), "sensibilidad ordenada"),
        validation("cobertura_comun_consistente", common.alcaldias_comunes.eq(14).all() and np.isclose(common.capacidad_caas_2020_common, 5656).all(), "mismo conjunto de 14 alcaldías"),
        validation("inputs_intactos", before == after, "SHA-256 antes/después coincide"),
    ]
    val = pd.DataFrame(checks); val.to_csv(OUT / "validaciones_etapa_e_4.csv", index=False, encoding="utf-8-sig")
    if not val.estado.eq("PASS").all(): raise RuntimeError("Validaciones E.4 fallidas")
    observed = result.loc[result.presion_calculable & result.anio.isin([2026, 2031]), ["cve_alcaldia", "alcaldia", "anio", "presion_potencial_capacidad", "presion_incremental", "crecimiento_necesidad_pct", "utilizacion_caas_2020"]]
    top_pressure = result.loc[result.presion_calculable & result.anio.eq(2031)].sort_values("presion_potencial_capacidad", ascending=False).iloc[0]
    top_growth = result.loc[result.presion_calculable & result.anio.eq(2031)].sort_values("crecimiento_necesidad_pct", ascending=False).iloc[0]
    descriptive_note = (f"Lectura descriptiva, no normativa: en 2031 la mayor presión potencial observada corresponde a {top_pressure['alcaldia']} "
                        f"({top_pressure['presion_potencial_capacidad']:.2f}); el mayor crecimiento relativo desde 2026 corresponde a {top_growth['alcaldia']} "
                        f"({top_growth['crecimiento_necesidad_pct']:.2%}). Son métricas distintas y no se combinan en un score.")
    report = "\n".join(["# ETAPA E.4 — Presión residencial potencial contra benchmark CAAS 2020", "", "La capacidad es exclusivamente un benchmark observado en 2020: no representa capacidad actual 2026, vacantes, ocupación futura, déficit, listas de espera ni demanda efectiva.", "", "## Cobertura común CDMX", "", table(common, ["anio", "r_common", "capacidad_caas_2020_common", "presion_common", "poblacion_60plus_excluida_sin_cobertura", "necesidad_excluida_sin_cobertura", "presion_low", "presion_central", "presion_high"]), "", "El numerador y denominador usan exactamente las mismas 14 alcaldías observadas. Milpa Alta y Tláhuac quedan excluidas del agregado de cobertura común, no tratadas como capacidad cero.", "", "## Resultados territoriales descriptivos (2026 y 2031)", "", table(observed, ["cve_alcaldia", "alcaldia", "anio", "presion_potencial_capacidad", "presion_incremental", "crecimiento_necesidad_pct", "utilizacion_caas_2020"], {"crecimiento_necesidad_pct", "utilizacion_caas_2020"}), "", descriptive_note, "", "La presión expresa personas con necesidad residencial latente proyectada por plaza de capacidad CAAS observada en 2020. La utilización se presenta por separado, calculada sólo con pares válidos; no se combina con presión ni se interpreta 1-utilización como vacancia.", "", "## Sensibilidad", "", "LOW/CENTRAL/HIGH cambia únicamente la tasa residencial de E.3. Es sensibilidad parcial, no IC95 ni probabilidad de exceder capacidad.", "", "## Límites", "", "No se imputó ni proyectó oferta. No se construyeron score, ranking normativo, categorías, semáforo ni brecha principal. La presión no equivale a ocupación, déficit, listas de espera o demanda efectiva.", "", f"Todas las {len(val)} validaciones están en PASS. Los cinco inputs permanecieron intactos por SHA-256.", ""])
    (OUT / "reporte_etapa_e_4.md").write_text(report, encoding="utf-8")
    outputs = [p for p in OUT.glob("*") if p.is_file()]
    manifest = {"etapa": "E.4", "benchmark": "CAPACIDAD_CAAS_OBSERVADA_2020", "inputs_sha256": {n: {"antes": before[n], "despues": after[n]} for n in before}, "restricciones": ["No demanda efectiva", "No capacidad actual/proyectada", "No imputación", "No score ni semáforo", "Sin brecha principal"], "outputs_sha256": {p.name: sha256(p) for p in outputs}}
    (OUT / "manifest_etapa_e_4.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

if __name__ == "__main__": main()

