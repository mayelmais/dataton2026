"""Modelo CAAS de cobertura estructural para servicios de adultos mayores."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

_RUNTIME = Path(__file__).resolve().parent / ".runtime"
_RUNTIME.mkdir(exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(_RUNTIME / "matplotlib"))
os.environ.setdefault("NUMBA_CACHE_DIR", str(_RUNTIME / "numba"))
os.environ.setdefault(
    "PYTENSOR_FLAGS",
    f"cxx=,base_compiledir={(_RUNTIME / 'pytensor').as_posix()}",
)

import arviz as az
import numpy as np
import pandas as pd
import pymc as pm


SEMILLA = 20260915
UMBRAL_DEFICIT = 0.80
UMBRAL_COBERTURA_ALTA = 1.20


def raiz_repositorio() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    for padre in actual.parents:
        if (padre / "Data").exists():
            return padre
    raise FileNotFoundError("No se encontro la carpeta Data del repositorio.")


def cargar_nombres_municipio(raiz: Path) -> dict[str, str]:
    ruta = raiz / "Data" / "processed" / "geoestadistico" / "cdmx_municipality.json"
    contenido = json.loads(ruta.read_text(encoding="utf-8-sig"))
    return {zona["official_code"]: zona["name"] for zona in contenido["zones"]}


def preparar_panel(raiz: Path) -> pd.DataFrame:
    caas = pd.read_csv(
        raiz / "Data" / "processed" / "censo_alojamiento" / "caas_adultos_mayores_municipio.csv",
        dtype={"cve_ent": str, "cve_mun": str},
    )
    poblacion = pd.read_csv(
        raiz / "Data" / "processed" / "censo_poblacional" / "censo2020_alcaldia_variables_modelo.csv",
        dtype={"cve_ent": str, "cve_mun": str, "cvegeo_mun": str},
    )
    nombres = cargar_nombres_municipio(raiz)
    caas["cve_mun"] = caas["cve_mun"].str.zfill(3)
    caas["cvegeo_mun"] = caas["cve_ent"].str.zfill(2) + caas["cve_mun"]
    poblacion["cve_mun"] = poblacion["cve_mun"].str.zfill(3)
    panel = caas.merge(
        poblacion[[
            "cvegeo_mun", "poblacion_60_mas_2020", "poblacion_65_mas_2020",
            "poblacion_con_discapacidad_2020", "poblacion_limitacion_motriz_2020",
        ]],
        on="cvegeo_mun",
        how="left",
        validate="one_to_one",
    )
    panel["municipio"] = panel["cvegeo_mun"].map(nombres).fillna(panel["municipio"])
    for columna in [
        "alojamientos_adultos_mayores", "capacidad_total", "camas_total",
        "usuarios_residentes", "ocupacion_estimada", "pct_con_servicio_medico",
        "poblacion_60_mas_2020", "poblacion_65_mas_2020",
    ]:
        panel[columna] = pd.to_numeric(panel[columna], errors="coerce")
    panel["poblacion_expuesta"] = panel["poblacion_60_mas_2020"].clip(lower=1)
    panel["alojamientos_por_10k"] = (
        panel["alojamientos_adultos_mayores"] / panel["poblacion_expuesta"] * 10_000
    )
    panel["capacidad_por_10k"] = panel["capacidad_total"] / panel["poblacion_expuesta"] * 10_000
    panel["usuarios_por_10k"] = panel["usuarios_residentes"] / panel["poblacion_expuesta"] * 10_000
    panel["camas_por_10k"] = panel["camas_total"] / panel["poblacion_expuesta"] * 10_000
    panel["usuarios_por_alojamiento"] = (
        panel["usuarios_residentes"] / panel["alojamientos_adultos_mayores"].replace(0, np.nan)
    )
    panel["camas_por_usuario"] = panel["camas_total"] / panel["usuarios_residentes"].replace(0, np.nan)
    panel["ocupacion_estimada"] = panel["ocupacion_estimada"].clip(lower=0, upper=1.5)
    return panel.sort_values("cvegeo_mun").reset_index(drop=True)


def construir_modelo(panel: pd.DataFrame) -> pm.Model:
    coords = {"municipio": panel["cvegeo_mun"].tolist()}
    with pm.Model(coords=coords) as modelo:
        log_poblacion = pm.Data(
            "log_poblacion",
            np.log(panel["poblacion_expuesta"].to_numpy(dtype=float)),
            dims="municipio",
        )
        alpha = pm.Normal("alpha", mu=np.log(2.0 / 10_000), sigma=1.5)
        sigma_u = pm.HalfNormal("sigma_u", sigma=0.8)
        u_raw = pm.Normal("u_raw", mu=0.0, sigma=1.0, dims="municipio")
        u = pm.Deterministic("u", u_raw * sigma_u, dims="municipio")
        phi = pm.HalfNormal("phi", sigma=10.0)
        eta = alpha + log_poblacion + u
        mu = pm.Deterministic("mu", pm.math.exp(eta), dims="municipio")
        tasa_relativa = pm.Deterministic("tasa_relativa", pm.math.exp(u), dims="municipio")
        pm.NegativeBinomial(
            "alojamientos",
            mu=mu,
            alpha=phi,
            observed=panel["alojamientos_adultos_mayores"].to_numpy(dtype=int),
            dims="municipio",
        )
    return modelo


def ajustar(panel: pd.DataFrame, draws: int, tune: int):
    modelo = construir_modelo(panel)
    with modelo:
        idata = pm.sample(
            draws=draws,
            tune=tune,
            chains=4,
            cores=4,
            target_accept=0.93,
            nuts_sampler="nutpie",
            random_seed=SEMILLA,
            return_inferencedata=True,
            progressbar=False,
        )
    return modelo, idata


def apilar(idata, variable: str) -> np.ndarray:
    valores = idata.posterior[variable].stack(muestra=("chain", "draw"))
    dims = [d for d in valores.dims if d != "muestra"] + ["muestra"]
    return np.asarray(valores.transpose(*dims))


def resumen_vector(valores: np.ndarray) -> dict[str, float]:
    q = np.quantile(valores, [0.025, 0.10, 0.50, 0.90, 0.975])
    return {
        "p02_5": float(q[0]), "p10": float(q[1]), "mediana": float(q[2]),
        "p90": float(q[3]), "p97_5": float(q[4]), "media": float(np.mean(valores)),
    }


def percentil_empirico(serie: pd.Series) -> pd.Series:
    serie = serie.astype(float)
    if serie.nunique(dropna=True) <= 1:
        return pd.Series(0.5, index=serie.index)
    return serie.rank(method="average", pct=True).fillna(0.5)


def diagnosticos_mcmc(idata) -> dict:
    resumen = az.summary(idata, var_names=["alpha", "sigma_u", "phi", "u"], round_to=None)
    divergencias = int(idata.sample_stats["diverging"].sum().item())
    return {
        "divergencias": divergencias,
        "rhat_max": float(resumen["r_hat"].max()),
        "ess_bulk_min": float(resumen["ess_bulk"].min()),
        "ess_tail_min": float(resumen["ess_tail"].min()),
    }


def generar_resultados(panel: pd.DataFrame, idata) -> tuple[pd.DataFrame, pd.DataFrame]:
    mu = apilar(idata, "mu")
    tasa_relativa = apilar(idata, "tasa_relativa")
    alpha = apilar(idata, "alpha").reshape(-1)
    phi = apilar(idata, "phi").reshape(-1)
    tasa_general_por_10k = np.exp(alpha) * 10_000

    score_aloj = percentil_empirico(panel["alojamientos_por_10k"])
    score_cap = percentil_empirico(panel["capacidad_por_10k"])
    score_usuarios = percentil_empirico(panel["usuarios_por_10k"])
    score_camas_usuario = percentil_empirico(panel["camas_por_usuario"].replace([np.inf, -np.inf], np.nan))
    score_medico = panel["pct_con_servicio_medico"].clip(0, 1).fillna(0.5)
    score_ocupacion = (
        1.0 - (panel["ocupacion_estimada"].sub(0.85).abs() / 0.85).clip(0, 1)
    ).fillna(0.5)

    score_estructural = (
        0.30 * score_aloj
        + 0.25 * score_cap
        + 0.15 * score_usuarios
        + 0.10 * score_camas_usuario
        + 0.10 * score_medico
        + 0.10 * score_ocupacion
    ).fillna(0.5)

    filas = []
    for i, row in panel.iterrows():
        cobertura = tasa_relativa[i]
        esperado = resumen_vector(mu[i])
        cobertura_resumen = resumen_vector(cobertura)
        prob_deficit = float(np.mean(cobertura < UMBRAL_DEFICIT))
        prob_alta = float(np.mean(cobertura > UMBRAL_COBERTURA_ALTA))
        prob_esperada = float(max(0.0, 1.0 - prob_deficit - prob_alta))
        probs = {
            "deficit": prob_deficit,
            "cobertura_esperada": prob_esperada,
            "cobertura_alta": prob_alta,
        }
        clasificacion = max(probs, key=probs.get)
        score_prob = 0.5 * prob_alta + 0.5 * prob_esperada
        caas_score = float(0.55 * score_estructural.iloc[i] + 0.45 * score_prob)
        filas.append({
            "cvegeo_mun": row["cvegeo_mun"],
            "cve_mun": row["cve_mun"],
            "municipio": row["municipio"],
            "alojamientos_observados": int(row["alojamientos_adultos_mayores"]),
            "alojamientos_esperados": esperado["mediana"],
            "alojamientos_95_bajo": esperado["p02_5"],
            "alojamientos_95_alto": esperado["p97_5"],
            "poblacion_60_mas_2020": row["poblacion_60_mas_2020"],
            "tasa_general_alojamientos_por_10k_mediana": float(np.median(tasa_general_por_10k)),
            "alojamientos_por_10k": row["alojamientos_por_10k"],
            "capacidad_por_10k": row["capacidad_por_10k"],
            "usuarios_por_10k": row["usuarios_por_10k"],
            "camas_por_10k": row["camas_por_10k"],
            "ocupacion_estimada": row["ocupacion_estimada"],
            "pct_con_servicio_medico": row["pct_con_servicio_medico"],
            "cobertura_relativa_mediana": cobertura_resumen["mediana"],
            "cobertura_relativa_95_bajo": cobertura_resumen["p02_5"],
            "cobertura_relativa_95_alto": cobertura_resumen["p97_5"],
            "probabilidad_deficit_caas": prob_deficit,
            "probabilidad_cobertura_esperada_caas": prob_esperada,
            "probabilidad_cobertura_alta_caas": prob_alta,
            "clasificacion_caas": clasificacion,
            "confianza_caas": max(probs.values()),
            "score_estructural_caas": score_estructural.iloc[i],
            "caas_score": caas_score,
            "estado_resultado": "final_caas_listo_para_servicios",
        })
    resultados = pd.DataFrame(filas)

    parametros = pd.DataFrame([
        {"parametro": "alpha", "nivel": "general", **resumen_vector(alpha)},
        {"parametro": "tasa_general_alojamientos_por_10k", "nivel": "general", **resumen_vector(tasa_general_por_10k)},
        {"parametro": "phi", "nivel": "general", **resumen_vector(phi)},
        {"parametro": "sigma_u", "nivel": "general", **resumen_vector(apilar(idata, "sigma_u").reshape(-1))},
    ])
    return resultados, parametros


def validar_resultados(resultados: pd.DataFrame) -> dict:
    cols = [
        "probabilidad_deficit_caas",
        "probabilidad_cobertura_esperada_caas",
        "probabilidad_cobertura_alta_caas",
    ]
    suma = resultados[cols].sum(axis=1)
    return {
        "max_error_suma_probabilidades": float((suma - 1).abs().max()),
        "probabilidades_en_rango": bool(((resultados[cols] >= 0) & (resultados[cols] <= 1)).all().all()),
        "score_en_rango": bool(resultados["caas_score"].between(0, 1).all()),
        "intervalos_no_negativos": bool((resultados["alojamientos_95_bajo"] >= 0).all()),
    }


def escribir_reporte(salida: Path, resultados: pd.DataFrame, diagnosticos: dict) -> None:
    total_aloj = int(resultados["alojamientos_observados"].sum())
    total_cap = float((resultados["capacidad_por_10k"] * resultados["poblacion_60_mas_2020"] / 10_000).sum())
    top = resultados.sort_values("caas_score", ascending=False).head(3)["municipio"].tolist()
    bottom = resultados.sort_values("caas_score", ascending=True).head(3)["municipio"].tolist()
    texto = f"""# Resumen del modelo CAAS

Estado: `final_caas_listo_para_servicios`. Estos resultados son finales para CAAS y quedan listos para combinarse con DENUE en el componente de servicios.

## Datos usados

Se uso `caas_adultos_mayores_municipio.csv` y la poblacion municipal 2020. La exposicion principal fue poblacion de 60 anos y mas.

- Alojamientos CAAS observados: {total_aloj}
- Capacidad total observada: {total_cap:.0f}
- Alcaldias modeladas: {len(resultados)}

## Modelo

```text
A_m ~ NegBin(mu_m, phi)
log(mu_m) = alpha + log(P_m) + u_m
u_m ~ Normal(0, sigma_u)
```

`A_m` es el numero de alojamientos, `P_m` es la poblacion de 60 anos y mas, `mu_m` es el conteo esperado y `u_m` es el ajuste propio de cada alcaldia. El offset `log(P_m)` permite comparar tasas y no conteos brutos.

## Diagnostico

- Divergencias MCMC: {diagnosticos['mcmc']['divergencias']}
- Rhat maximo: {diagnosticos['mcmc']['rhat_max']:.3f}
- ESS bulk minimo: {diagnosticos['mcmc']['ess_bulk_min']:.0f}
- Las probabilidades suman 1 y los scores quedan en [0, 1].

## Lectura

El modelo entrega `probabilidad_deficit_caas`, `probabilidad_cobertura_esperada_caas`, `probabilidad_cobertura_alta_caas` y `caas_score`. El score combina la cobertura relativa estimada por el modelo con indicadores estructurales: alojamientos por poblacion, capacidad, usuarios, camas por usuario, servicio medico y ocupacion.

Alcaldias con mayor score CAAS: {', '.join(top)}.

Alcaldias con menor score CAAS: {', '.join(bottom)}.
"""
    (salida / "resumen_modelo_caas.md").write_text(texto, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--draws", type=int, default=1200)
    parser.add_argument("--tune", type=int, default=1200)
    args = parser.parse_args()

    raiz = raiz_repositorio()
    salida = raiz / "Data" / "modelo_caas" / "finales"
    parciales = raiz / "Data" / "modelo_caas" / "parciales"
    salida.mkdir(parents=True, exist_ok=True)
    parciales.mkdir(parents=True, exist_ok=True)

    panel = preparar_panel(raiz)
    panel.to_csv(parciales / "caas_panel_modelo.csv", index=False, encoding="utf-8-sig")
    _, idata = ajustar(panel, args.draws, args.tune)
    resultados, parametros = generar_resultados(panel, idata)

    resultados.to_csv(salida / "caas_indice_alcaldia.csv", index=False, encoding="utf-8-sig")
    parametros.to_csv(salida / "caas_parametros.csv", index=False, encoding="utf-8-sig")
    idata.to_netcdf(salida / "caas_modelo_posterior.nc")

    diagnosticos = {
        "estado_resultado": "final_caas_listo_para_servicios",
        "modelo": "Binomial negativa bayesiana jerarquica con offset poblacional",
        "formula": "log(mu)=alpha+log(poblacion_60_mas)+u_municipio",
        "umbral_deficit": UMBRAL_DEFICIT,
        "umbral_cobertura_alta": UMBRAL_COBERTURA_ALTA,
        "filas_panel": len(panel),
        "mcmc": diagnosticos_mcmc(idata),
        "comprobaciones": validar_resultados(resultados),
    }
    (salida / "caas_diagnosticos.json").write_text(
        json.dumps(diagnosticos, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    escribir_reporte(salida, resultados, diagnosticos)
    print(json.dumps(diagnosticos, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
