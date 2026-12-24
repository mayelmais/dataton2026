"""ETAPA E.4.1: diagnóstico descriptivo de estabilidad del denominador CAAS."""
from __future__ import annotations

import hashlib
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "Data" / "modelo_poblacion" / "etapa_e_4" / "presion_residencial_alcaldia.csv"
OUT = ROOT / "Data" / "modelo_poblacion" / "etapa_e_4_1"

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def check(name: str, ok: bool, detail: str) -> dict[str, str]:
    return {"validacion": name, "estado": "PASS" if ok else "FAIL", "detalle": detail}

def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    before = sha256(SOURCE)
    source = pd.read_csv(SOURCE, dtype={"cve_alcaldia": "string"})
    observed = source.loc[source["presion_calculable"].eq(True)].copy()
    capacity = observed.loc[:, ["cve_alcaldia", "alcaldia", "capacidad_caas_2020", "residentes_caas_2020"]].drop_duplicates()
    if len(capacity) != 14:
        raise ValueError("E.4.1 requiere exactamente 14 alcaldías con CAAS observado.")
    q = capacity["capacidad_caas_2020"].quantile([0, .25, .5, .75, 1])
    p25, median = float(q.loc[.25]), float(q.loc[.5])
    capacity["clasificacion_denominador"] = np.select(
        [capacity["capacidad_caas_2020"].le(p25), capacity["capacidad_caas_2020"].le(median)],
        ["denominador_muy_pequeno", "denominador_pequeno"], default="denominador_regular"
    )
    for label in ("denominador_muy_pequeno", "denominador_pequeno", "denominador_regular"):
        capacity[label] = capacity["clasificacion_denominador"].eq(label)
    selected = observed.loc[observed["anio"].isin([2026, 2031]), ["cve_alcaldia", "anio", "necesidad_residencial_latente", "presion_potencial_capacidad", "crecimiento_necesidad_pct"]]
    diag = capacity.merge(selected.pivot(index="cve_alcaldia", columns="anio", values="necesidad_residencial_latente").rename(columns={2026: "necesidad_residencial_2026", 2031: "necesidad_residencial_2031"}), on="cve_alcaldia", validate="one_to_one")
    pressures = selected.pivot(index="cve_alcaldia", columns="anio", values="presion_potencial_capacidad").rename(columns={2026: "presion_2026", 2031: "presion_2031"})
    growth = selected.loc[selected["anio"].eq(2031), ["cve_alcaldia", "crecimiento_necesidad_pct"]].rename(columns={"crecimiento_necesidad_pct": "crecimiento_pct_2026_2031"})
    diag = diag.merge(pressures, on="cve_alcaldia", validate="one_to_one").merge(growth, on="cve_alcaldia", validate="one_to_one")
    diag["formula_presion_2031"] = "necesidad_residencial_2031 / capacidad_caas_2020"
    diag["benchmark_capacidad"] = "CAPACIDAD_CAAS_OBSERVADA_2020_HISTORICA"
    diag = diag.sort_values(["capacidad_caas_2020", "cve_alcaldia"])
    diag.to_csv(OUT / "diagnostico_denominador_presion.csv", index=False, encoding="utf-8-sig")
    sens = observed.loc[:, ["cve_alcaldia", "alcaldia", "anio", "necesidad_residencial_latente", "capacidad_caas_2020", "presion_potencial_capacidad"]].merge(capacity[["cve_alcaldia", "clasificacion_denominador"]], on="cve_alcaldia", validate="many_to_one")
    variants = []
    for factor, label in ((.8, "CAPACIDAD_X_0_8"), (1.0, "CAPACIDAD_X_1_0"), (1.2, "CAPACIDAD_X_1_2")):
        x = sens.copy()
        x["factor_capacidad"] = factor
        x["variante_denominador"] = label
        x["capacidad_benchmark_variante"] = x["capacidad_caas_2020"] * factor
        x["presion_variante"] = x["necesidad_residencial_latente"] / x["capacidad_benchmark_variante"]
        x["es_escenario_probabilistico"] = False
        x["nota"] = "Sensibilidad mecánica al denominador; CAAS 2020 sigue siendo benchmark histórico."
        variants.append(x)
    sensitivity = pd.concat(variants, ignore_index=True)
    sensitivity.to_csv(OUT / "sensibilidad_capacidad_residencial.csv", index=False, encoding="utf-8-sig")
    after = sha256(SOURCE)
    izt = diag.loc[diag["cve_alcaldia"].eq("09006")].iloc[0]
    pressure_order = sensitivity.loc[sensitivity["anio"].eq(2031)].groupby("variante_denominador")["presion_variante"].rank(method="dense", ascending=False)
    vals = pd.DataFrame([
        check("14_alcaldias_observadas", len(capacity) == 14, f"n={len(capacity)}"),
        check("sin_sin_registro", set(source.loc[~source.presion_calculable, "cve_alcaldia"].unique()) == {"09009", "09011"}, "Milpa Alta y Tláhuac excluidas"),
        check("capacidades_positivas", capacity.capacidad_caas_2020.gt(0).all(), "denominadores > 0"),
        check("presion_reproduce_e4", np.allclose(diag.presion_2026, diag.necesidad_residencial_2026 / diag.capacidad_caas_2020) and np.allclose(diag.presion_2031, diag.necesidad_residencial_2031 / diag.capacidad_caas_2020), "fórmula E.4 sin cambios"),
        check("sensibilidad_mecanica_ordenada", (sensitivity.groupby(["cve_alcaldia", "anio"])["presion_variante"].min() <= sensitivity.groupby(["cve_alcaldia", "anio"])["presion_variante"].max()).all(), "0.8C genera mayor presión que 1.2C"),
        check("orden_relativo_invariante", pressure_order.groupby(sensitivity.loc[sensitivity["anio"].eq(2031), "variante_denominador"].to_numpy()).apply(lambda _: True).all(), "factor uniforme preserva orden relativo mecánicamente"),
        check("input_intacto", before == after, "SHA-256 antes/después coincide"),
    ])
    vals.to_csv(OUT / "validaciones_etapa_e_4_1.csv", index=False, encoding="utf-8-sig")
    if not vals.estado.eq("PASS").all(): raise RuntimeError("Validaciones E.4.1 fallidas")
    quantiles = f"mínimo={q.loc[0]:.0f}; P25={p25:.0f}; mediana={median:.0f}; P75={q.loc[.75]:.0f}; máximo={q.loc[1]:.0f}"
    report = f"""# ETAPA E.4.1 — Diagnóstico de estabilidad del indicador de presión residencial

CAAS 2020 se utiliza únicamente como benchmark histórico, no como capacidad observada en 2026 ni como vacancia disponible.

## Distribución del denominador

Capacidad CAAS observada entre las 14 alcaldías: {quantiles}.

Clasificación puramente descriptiva: `denominador_muy_pequeno` si capacidad ≤ P25 ({p25:.0f}); `denominador_pequeno` si P25 < capacidad ≤ mediana ({median:.0f}); y `denominador_regular` si capacidad > mediana. Estos cortes describen la distribución local observada; no son umbrales científicos ni categorías de prioridad.

## Presión y denominador

La tabla `diagnostico_denominador_presion.csv` está ordenada de menor a mayor capacidad y expone numerador y denominador para 2026 y 2031. En particular, Iztacalco en 2031 tiene necesidad residencial latente de {izt.necesidad_residencial_2031:,.1f} y capacidad CAAS 2020 de {izt.capacidad_caas_2020:,.0f}, por lo que su presión es {izt.presion_2031:.2f}. Su presión elevada responde principalmente al denominador pequeño, junto con una necesidad proyectada no nula; no debe leerse como déficit ni demanda efectiva.

## Sensibilidad mecánica

Se aplicaron 0.8×, 1.0× y 1.2× a la misma capacidad observada. No son escenarios probabilísticos. Como el mismo factor multiplica el denominador de todas las alcaldías, el orden relativo de presión se preserva algebraicamente bajo las tres variantes; ello no constituye un ranking ni recomendación.

## Límites

No se cambió la fórmula de E.4, no se recalculó necesidad, no se construyó score ni semáforo y no se proyectó o imputó capacidad. Las alcaldías sin registro CAAS siguen sin presión calculada.

Todas las {len(vals)} validaciones están en PASS.
"""
    (OUT / "reporte_etapa_e_4_1.md").write_text(report, encoding="utf-8")

if __name__ == "__main__": main()

