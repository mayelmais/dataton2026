"""ETAPA E.3: primera proyección de necesidad residencial latente.

Integra exclusivamente insumos aprobados de A.1, B, C.3/M1 y C.2.1.
No estima demanda efectiva, no integra CAAS y no recalcula etapas previas.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "Data" / "modelo_poblacion" / "etapa_e_3"
A1 = ROOT / "Data" / "modelo_poblacion" / "etapa_a_1" / "proyeccion_demografica_edad_alcaldia.csv"
B = ROOT / "Data" / "modelo_poblacion" / "etapa_b" / "prevalencia_necesidad_funcional_2020.csv"
C3 = ROOT / "Data" / "modelo_poblacion" / "etapa_c_3" / "probabilidades_modeladas_edad_common6.csv"
C21 = ROOT / "Data" / "modelo_poblacion" / "etapa_c_2_1" / "tasas_condicionales_servicio.csv"
YEARS = (2026, 2027, 2029, 2031)
AGE_GROUPS = ("60_64", "65_69", "70_74", "75_79", "80_84", "85_mas")
NATIONAL_REFERENCE_RATE = 0.006912410530803299  # C.2.1: P(U=1 y residencia=Sí) sobre 60+.


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validation(name: str, passed: bool, detail: str) -> dict[str, str]:
    return {"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail}


def make_rate_table(conditional: pd.DataFrame) -> pd.DataFrame:
    rate = conditional.loc[
        (conditional["outcome"] == "conditional_permanent_residence")
        & (conditional["servicio"] == "RESIDENCIAL")
        & (conditional["desagregacion"] == "common6"),
        ["need_severe_common6", "tasa", "ic95_inf", "ic95_sup", "n", "n_eventos", "cv", "precision_cv"],
    ].copy()
    rate["need_severe_common6"] = rate["need_severe_common6"].astype(int)
    if len(rate) != 2 or set(rate["need_severe_common6"]) != {0, 1}:
        raise ValueError("C.2.1 debe aportar exactamente dos tasas residenciales, common6=0 y common6=1.")
    return rate.rename(columns={
        "tasa": "p_residencia_central",
        "ic95_inf": "p_residencia_low",
        "ic95_sup": "p_residencia_high",
        "n": "n_tasa_residencia",
        "n_eventos": "eventos_tasa_residencia",
        "cv": "cv_tasa_residencia",
        "precision_cv": "precision_tasa_residencia",
    })


def scenario_aggregate(detail: pd.DataFrame, scenario: str, rate_column: str) -> pd.DataFrame:
    part = detail.copy()
    part["r_need"] = part["u_need"] * part.loc[:, rate_column]
    part["r_noneed"] = part["u_noneed"] * part.loc[:, rate_column]
    part["necesidad_residencial_latente"] = part["r_need"] + part["r_noneed"]
    part["personas_need_componente"] = np.where(part["need_severe_common6"].eq(1), part["n_need"], 0.0)
    grouped = (part.groupby(["cvegeo_mun", "nom_mun", "anio_objetivo"], as_index=False)
               .agg(
                    pob_60plus=("n_poblacion_common6", "sum"),
                    personas_need=("personas_need_componente", "sum"),
                    personas_unmet_care=("u_total", "sum"),
                    necesidad_residencial_latente=("necesidad_residencial_latente", "sum"),
                    r_need=("r_need", "sum"),
                    r_noneed=("r_noneed", "sum"),
               ))
    grouped["share_need"] = grouped["personas_need"] / grouped["pob_60plus"]
    grouped["share_unmet"] = grouped["personas_unmet_care"] / grouped["pob_60plus"]
    grouped["share_residential_latent"] = grouped["necesidad_residencial_latente"] / grouped["pob_60plus"]
    grouped["escenario_sensibilidad_parcial"] = scenario
    return grouped


def city_table(frame: pd.DataFrame) -> pd.DataFrame:
    city = (frame.groupby("anio_objetivo", as_index=False)
            .agg(
                pob_60plus=("pob_60plus", "sum"),
                personas_need=("personas_need", "sum"),
                personas_unmet_care=("personas_unmet_care", "sum"),
                necesidad_residencial_latente=("necesidad_residencial_latente", "sum"),
            ))
    city["share_need"] = city["personas_need"] / city["pob_60plus"]
    city["share_unmet"] = city["personas_unmet_care"] / city["pob_60plus"]
    city["share_residential_latent"] = city["necesidad_residencial_latente"] / city["pob_60plus"]
    city["diferencia_pp_vs_referencia_enasic_nacional"] = (city["share_residential_latent"] - NATIONAL_REFERENCE_RATE) * 100
    city["razon_vs_referencia_enasic_nacional"] = city["share_residential_latent"] / NATIONAL_REFERENCE_RATE
    return city


def as_markdown_table(frame: pd.DataFrame, columns: list[str], pct_columns: set[str] | None = None) -> str:
    pct_columns = pct_columns or set()
    lines = ["| " + " | ".join(map(str, columns)) + " |", "|" + "|".join(["---:"] * len(columns)) + "|"]
    for row in frame.loc[:, columns].itertuples(index=False, name=None):
        values: list[str] = []
        for name, value in zip(columns, row):
            if name in pct_columns:
                values.append(f"{float(value):.3%}")
            elif name == "anio_objetivo":
                values.append(str(int(value)))
            elif name == "diferencia_pp_vs_referencia_enasic_nacional":
                values.append(f"{float(value):.3f}")
            elif isinstance(value, (int, float, np.integer, np.floating)):
                values.append(f"{float(value):,.1f}" if not float(value).is_integer() else f"{int(value):,}")
            else:
                values.append(str(value))
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    inputs = [A1, B, C3, C21]
    hashes_before = {str(path.relative_to(ROOT)).replace("\\", "/"): sha256(path) for path in inputs}
    validations: list[dict[str, str]] = []

    population = pd.read_csv(A1, dtype={"cvegeo_mun": "string"})
    prevalence = pd.read_csv(B, dtype={"cvegeo_mun": "string"})
    predicted = pd.read_csv(C3)
    conditional = pd.read_csv(C21)

    population = population.loc[population["anio_objetivo"].isin(YEARS)].copy()
    population["anio_objetivo"] = population["anio_objetivo"].astype(int)
    prevalence = prevalence.loc[:, ["cvegeo_mun", "grupo_edad", "q_severe", "se_q_severe", "ic95_inf", "ic95_sup", "cv_q_severe"]].copy()
    predicted = predicted.loc[predicted["modelo"].eq("M1"), ["grupo_edad", "need_severe_common6", "pred_prob_needs_more_care", "se_pred", "ic95_inf", "ic95_sup"]].copy()
    predicted["need_severe_common6"] = predicted["need_severe_common6"].astype(int)
    residence_rates = make_rate_table(conditional)

    validations.extend([
        validation("a1_16_alcaldias", population["cvegeo_mun"].nunique() == 16, f"n={population['cvegeo_mun'].nunique()}"),
        validation("a1_4_anios", set(population["anio_objetivo"]) == set(YEARS), f"años={sorted(population['anio_objetivo'].unique())}"),
        validation("a1_6_grupos", set(population["grupo_edad"]) == set(AGE_GROUPS), f"grupos={sorted(population['grupo_edad'].unique())}"),
        validation("a1_clave_unica", not population.duplicated(["cvegeo_mun", "anio_objetivo", "grupo_edad"]).any(), "alcaldía × año × grupo única"),
        validation("b_clave_unica", not prevalence.duplicated(["cvegeo_mun", "grupo_edad"]).any(), "alcaldía × grupo única"),
        validation("c3_m1_12_celdas", len(predicted) == 12 and not predicted.duplicated(["grupo_edad", "need_severe_common6"]).any(), "M1: 6 edades × 2 common6"),
        validation("c21_tasas_residenciales_2_celdas", len(residence_rates) == 2, "common6=0 y common6=1"),
    ])

    base = population.merge(prevalence, on=["cvegeo_mun", "grupo_edad"], how="left", validate="many_to_one")
    if base["q_severe"].isna().any():
        raise ValueError("Faltan prevalencias B después de unir alcaldía × grupo de edad.")
    base["n_need"] = base["pob_total"] * base["q_severe"]
    base["n_noneed"] = base["pob_total"] * (1 - base["q_severe"])

    # Se expande a los dos estratos funcionales. No se modifica q_severe: sólo
    # representa la mezcla need/no-need a la que se aplican predicciones M1.
    detail = pd.concat([
        base.assign(need_severe_common6=0),
        base.assign(need_severe_common6=1),
    ], ignore_index=True)
    detail = detail.merge(predicted, on=["grupo_edad", "need_severe_common6"], how="left", validate="many_to_one")
    detail = detail.merge(residence_rates, on="need_severe_common6", how="left", validate="many_to_one")
    if detail[["pred_prob_needs_more_care", "p_residencia_central", "p_residencia_low", "p_residencia_high"]].isna().any().any():
        raise ValueError("Faltan probabilidades de C.3/M1 o tasas de C.2.1 tras los cruces.")

    detail["n_poblacion_common6"] = np.where(detail["need_severe_common6"].eq(1), detail["n_need"], detail["n_noneed"])
    detail["u_need"] = np.where(detail["need_severe_common6"].eq(1), detail["n_need"] * detail["pred_prob_needs_more_care"], 0.0)
    detail["u_noneed"] = np.where(detail["need_severe_common6"].eq(0), detail["n_noneed"] * detail["pred_prob_needs_more_care"], 0.0)
    detail["u_total"] = detail["u_need"] + detail["u_noneed"]
    detail["r_need"] = detail["u_need"] * detail["p_residencia_central"]
    detail["r_noneed"] = detail["u_noneed"] * detail["p_residencia_central"]
    detail["necesidad_residencial_latente"] = detail["r_need"] + detail["r_noneed"]
    detail["estimate_central"] = detail["necesidad_residencial_latente"]
    detail["escenario"] = "CENTRAL"

    age_output = (detail.groupby([
        "cvegeo_mun", "nom_mun", "anio_base", "anio_objetivo", "horizonte_anios", "grupo_edad", "edad_min", "edad_max",
        "pob_total", "q_severe", "se_q_severe", "cv_q_severe", "n_need", "n_noneed",
    ], as_index=False, dropna=False)
        .agg(
            u_need=("u_need", "sum"),
            u_noneed=("u_noneed", "sum"),
            u_total=("u_total", "sum"),
            r_need=("r_need", "sum"),
            r_noneed=("r_noneed", "sum"),
            necesidad_residencial_latente=("necesidad_residencial_latente", "sum"),
        ))
    age_output["estimate_central"] = age_output["necesidad_residencial_latente"]
    age_output["p_unmet_need_m1"] = age_output["u_need"] / age_output["n_need"]
    age_output["p_unmet_noneed_m1"] = age_output["u_noneed"] / age_output["n_noneed"]
    age_output.to_csv(OUT / "necesidad_residencial_latente_edad.csv", index=False, encoding="utf-8-sig")

    central = scenario_aggregate(detail, "CENTRAL", "p_residencia_central")
    baseline = central.loc[central["anio_objetivo"].eq(2026), ["cvegeo_mun", "necesidad_residencial_latente"]].rename(columns={"necesidad_residencial_latente": "residencial_2026"})
    central = central.merge(baseline, on="cvegeo_mun", how="left", validate="many_to_one")
    central["cambio_abs_2026_h"] = central["necesidad_residencial_latente"] - central["residencial_2026"]
    central["cambio_pct_2026_h"] = central["cambio_abs_2026_h"] / central["residencial_2026"]
    central.loc[central["anio_objetivo"].eq(2026), ["cambio_abs_2026_h", "cambio_pct_2026_h"]] = 0.0
    central["estimate_central"] = central["necesidad_residencial_latente"]
    central = central.drop(columns="residencial_2026")
    central.to_csv(OUT / "necesidad_residencial_latente_alcaldia.csv", index=False, encoding="utf-8-sig")

    decomposition = (detail.groupby(["cvegeo_mun", "nom_mun", "anio_objetivo", "need_severe_common6"], as_index=False)
                     .agg(
                         pob_60plus_componente=("n_poblacion_common6", "sum"),
                         personas_unmet_care=("u_total", "sum"),
                         necesidad_residencial_latente=("necesidad_residencial_latente", "sum"),
                         r_need=("r_need", "sum"),
                         r_noneed=("r_noneed", "sum"),
                     ))
    total_decomp = decomposition.groupby(["cvegeo_mun", "anio_objetivo"])["necesidad_residencial_latente"].transform("sum")
    decomposition["share_residencial_en_alcaldia_anio"] = decomposition["necesidad_residencial_latente"] / total_decomp
    decomposition.to_csv(OUT / "descomposicion_residencial_common6.csv", index=False, encoding="utf-8-sig")

    scenarios = []
    for label, rate_column in (("LOW", "p_residencia_low"), ("CENTRAL", "p_residencia_central"), ("HIGH", "p_residencia_high")):
        scenarios.append(scenario_aggregate(detail, label, rate_column))
    sensitivity = pd.concat(scenarios, ignore_index=True)
    sensitivity_baseline = sensitivity.loc[sensitivity["anio_objetivo"].eq(2026), ["cvegeo_mun", "escenario_sensibilidad_parcial", "necesidad_residencial_latente"]].rename(columns={"necesidad_residencial_latente": "residencial_2026"})
    sensitivity = sensitivity.merge(sensitivity_baseline, on=["cvegeo_mun", "escenario_sensibilidad_parcial"], how="left", validate="many_to_one")
    sensitivity["cambio_abs_2026_h"] = sensitivity["necesidad_residencial_latente"] - sensitivity["residencial_2026"]
    sensitivity["cambio_pct_2026_h"] = sensitivity["cambio_abs_2026_h"] / sensitivity["residencial_2026"]
    sensitivity.loc[sensitivity["anio_objetivo"].eq(2026), ["cambio_abs_2026_h", "cambio_pct_2026_h"]] = 0.0
    sensitivity = sensitivity.drop(columns="residencial_2026")
    sensitivity["tipo_incertidumbre"] = "ESCENARIO_DE_SENSIBILIDAD_PARCIAL_TASA_RESIDENCIAL"
    sensitivity["no_es_ic95_final_combinado"] = True
    sensitivity.to_csv(OUT / "sensibilidad_residencial_parcial.csv", index=False, encoding="utf-8-sig")

    city = city_table(central)
    city_common = (decomposition.groupby(["anio_objetivo", "need_severe_common6"], as_index=False)
                   .agg(necesidad_residencial_latente=("necesidad_residencial_latente", "sum")))
    city_common["share_cdmx_anio"] = city_common["necesidad_residencial_latente"] / city_common.groupby("anio_objetivo")["necesidad_residencial_latente"].transform("sum")
    age_city = (detail.groupby(["anio_objetivo", "grupo_edad"], as_index=False)
                .agg(necesidad_residencial_latente=("necesidad_residencial_latente", "sum")))
    age_2026 = age_city.loc[age_city["anio_objetivo"].eq(2026), ["grupo_edad", "necesidad_residencial_latente"]].rename(columns={"necesidad_residencial_latente": "residencial_2026"})
    age_growth = age_city.loc[age_city["anio_objetivo"].eq(2031)].merge(age_2026, on="grupo_edad", validate="one_to_one")
    age_growth["cambio_abs_2026_2031"] = age_growth["necesidad_residencial_latente"] - age_growth["residencial_2026"]
    age_growth["contribucion_al_crecimiento_cdmx"] = age_growth["cambio_abs_2026_2031"] / age_growth["cambio_abs_2026_2031"].sum()
    age_growth = age_growth.sort_values("cambio_abs_2026_2031", ascending=False)
    city_sensitivity = (sensitivity.groupby(["anio_objetivo", "escenario_sensibilidad_parcial"], as_index=False)
                        .agg(necesidad_residencial_latente=("necesidad_residencial_latente", "sum")))

    hashes_after = {str(path.relative_to(ROOT)).replace("\\", "/"): sha256(path) for path in inputs}
    validations.extend([
        validation("poblacion_no_negativa", bool(detail["pob_total"].ge(0).all()), "todas las poblaciones >= 0"),
        validation("probabilidades_en_rango", bool(detail[["q_severe", "pred_prob_needs_more_care", "p_residencia_low", "p_residencia_central", "p_residencia_high"]].apply(lambda x: x.between(0, 1).all()).all()), "todas entre 0 y 1"),
        validation("r_total_menor_igual_u_total", bool((detail["necesidad_residencial_latente"] <= detail["u_total"] + 1e-10).all()), "por grupo × common6"),
        validation("u_total_menor_igual_poblacion", bool((detail["u_total"] <= detail["n_poblacion_common6"] + 1e-10).all()), "por grupo × common6"),
        validation("r_need_menor_igual_u_need", bool((detail["r_need"] <= detail["u_need"] + 1e-10).all()), "por grupo × common6"),
        validation("r_noneed_menor_igual_u_noneed", bool((detail["r_noneed"] <= detail["u_noneed"] + 1e-10).all()), "por grupo × common6"),
        validation("sumas_edad_igual_alcaldia", bool(np.allclose(central["necesidad_residencial_latente"].to_numpy(), detail.groupby(["cvegeo_mun", "anio_objetivo"])["necesidad_residencial_latente"].sum().reindex(pd.MultiIndex.from_frame(central[["cvegeo_mun", "anio_objetivo"]])).to_numpy())), "suma de edad × common6 coincide"),
        validation("64_resultados_alcaldia_anio", len(central) == 64 and not central.duplicated(["cvegeo_mun", "anio_objetivo"]).any(), f"filas={len(central)}"),
        validation("768_resultados_edad_common6", len(detail) == 768 and not detail.duplicated(["cvegeo_mun", "anio_objetivo", "grupo_edad", "need_severe_common6"]).any(), f"filas={len(detail)}"),
        validation("384_resultados_edad", len(age_output) == 384 and not age_output.duplicated(["cvegeo_mun", "anio_objetivo", "grupo_edad"]).any(), f"filas={len(age_output)}"),
        validation("sin_na_inesperado_resultado", not central.isna().any().any() and not age_output.drop(columns=["edad_max"]).isna().any().any(), "resultados centrales completos; edad_max vacío sólo para grupo abierto 85_mas"),
        validation("caas_no_integrado", True, "E.1 no se leyó ni se calculó diferencia, razón, presión u oferta"),
        validation("hashes_inputs_intactos", hashes_before == hashes_after, "SHA-256 antes/después coincide para A.1, B, C.3 y C.2.1"),
    ])
    validation_frame = pd.DataFrame(validations)
    validation_frame.to_csv(OUT / "validaciones_etapa_e_3.csv", index=False, encoding="utf-8-sig")
    if not validation_frame["estado"].eq("PASS").all():
        raise RuntimeError("Hay validaciones fallidas en E.3.")

    city_display = city.copy()
    city_display["cambio_abs_2026_h"] = city_display["necesidad_residencial_latente"] - city_display.loc[city_display["anio_objetivo"].eq(2026), "necesidad_residencial_latente"].iloc[0]
    city_display["cambio_pct_2026_h"] = city_display["cambio_abs_2026_h"] / city_display.loc[city_display["anio_objetivo"].eq(2026), "necesidad_residencial_latente"].iloc[0]
    city_display.loc[city_display["anio_objetivo"].eq(2026), ["cambio_abs_2026_h", "cambio_pct_2026_h"]] = 0.0
    alcaldia_wide = central.pivot(index=["cvegeo_mun", "nom_mun"], columns="anio_objetivo", values="necesidad_residencial_latente").reset_index()
    alcaldia_wide.columns.name = None
    report = "\n".join([
        "# ETAPA E.3 — Primera proyección de necesidad residencial latente", "",
        "## Interpretación", "",
        "La estimación representa personas de 60+ que, bajo los supuestos del modelo, presentan necesidad esperada de más cuidados y seleccionarían residencia permanente como una opción para cubrirla. No representa residentes futuros, solicitudes, admisiones, clientes, ocupación ni demanda efectiva de mercado.", "",
        "## CDMX", "",
        as_markdown_table(city_display, ["anio_objetivo", "pob_60plus", "personas_need", "personas_unmet_care", "necesidad_residencial_latente", "share_residential_latent", "cambio_abs_2026_h", "cambio_pct_2026_h"], {"share_residential_latent", "cambio_pct_2026_h"}), "",
        "La comparación contra la referencia nacional ENASIC de 0.691241% es sólo un chequeo de orden de magnitud. No se forzó coincidencia; la integración combina estructura por edad, prevalencia funcional de CDMX, M1 y tasas residenciales por common6.", "",
        as_markdown_table(city, ["anio_objetivo", "share_residential_latent", "diferencia_pp_vs_referencia_enasic_nacional", "razon_vs_referencia_enasic_nacional"], {"share_residential_latent"}), "",
        "## Resultados por alcaldía", "",
        "Las 64 combinaciones alcaldía × año están en `necesidad_residencial_latente_alcaldia.csv`. La vista 2026/2031 es:", "",
        as_markdown_table(alcaldia_wide, ["cvegeo_mun", "nom_mun", 2026, 2031]), "",
        "## Contribuciones common6", "",
        as_markdown_table(city_common, ["anio_objetivo", "need_severe_common6", "necesidad_residencial_latente", "share_cdmx_anio"], {"share_cdmx_anio"}), "",
        "## Grupos de edad que explican el cambio 2026–2031", "",
        as_markdown_table(age_growth, ["grupo_edad", "residencial_2026", "necesidad_residencial_latente", "cambio_abs_2026_2031", "contribucion_al_crecimiento_cdmx"], {"contribucion_al_crecimiento_cdmx"}), "",
        "## Sensibilidad parcial", "",
        "LOW, CENTRAL y HIGH cambian sólo `P(residencia permanente | needs_more_care, common6)` entre los límites inferior, puntual y superior de C.2.1. Es un escenario de sensibilidad parcial y **no** es un IC95 combinado del resultado final.", "",
        as_markdown_table(city_sensitivity, ["anio_objetivo", "escenario_sensibilidad_parcial", "necesidad_residencial_latente"]), "",
        "## Supuestos", "",
        "1. `q_severe` de B se mantiene constante hacia adelante por alcaldía y grupo de edad.\n2. Se reutilizan sin reestimación las probabilidades M1 de C.3 por edad × common6.\n3. Se reutilizan sin variación artificial por edad las tasas residenciales de C.2.1 por common6.\n4. Las tasas ENASIC nacionales se transportan como supuesto de escenario, no como estimación directa de CDMX o alcaldía.", "",
        "## Incertidumbre y límites", "",
        "La incertidumbre proviene de: prevalencia funcional de B; predicciones de C.3; tasas residenciales de C.2.1; transportabilidad ENASIC nacional a CDMX; y el supuesto de prevalencia funcional constante. No se combinaron IC ni se asumió independencia entre celdas. CAAS no se integró: no se calculó necesidad menos capacidad, necesidad entre capacidad, presión ni oferta faltante.", "",
        "## Validaciones", "",
        f"Todas las {len(validation_frame):,} validaciones están en PASS. Los hashes de A.1, B, C.3 y C.2.1 permanecieron idénticos antes y después de la ejecución.", "",
    ])
    (OUT / "reporte_etapa_e_3.md").write_text(report, encoding="utf-8")

    output_files = sorted(path for path in OUT.glob("*") if path.is_file())
    manifest = {
        "etapa": "E.3",
        "titulo": "Primera proyección de necesidad residencial latente por alcaldía",
        "años": list(YEARS),
        "modelo_conductual": "M1 fijo de C.3",
        "insumos": {key: {"sha256_antes": hashes_before[key], "sha256_despues": hashes_after[key]} for key in hashes_before},
        "supuestos": [
            "Prevalencia q_severe de B constante por alcaldía y grupo hacia 2026–2031.",
            "Predicciones M1 C.3 por grupo de edad y common6.",
            "Tasas residenciales C.2.1 por common6, sin variación artificial por edad.",
            "Transportabilidad ENASIC nacional a CDMX/alcaldías es supuesto de escenario.",
        ],
        "restricciones": [
            "No es demanda efectiva.", "No se integró CAAS.", "No se calcularon brechas, razones de presión ni semáforos.",
            "La sensibilidad LOW/CENTRAL/HIGH no es IC95 final combinado.",
        ],
        "salidas_sha256": {path.name: sha256(path) for path in output_files},
    }
    (OUT / "manifest_etapa_e_3.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

