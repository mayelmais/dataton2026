from pathlib import Path

import numpy as np
import pandas as pd


VARIABLES_INDICE_COMPLETO = [
    "ue_cambio_pct",
    "ingresos_totales_cambio_pct",
    "produccion_bruta_total_cambio_pct",
    "personal_ocupado_total_cambio_pct",
    "remuneraciones_cambio_pct",
    "utilidad_cambio_pct",
]

PREDICTORES_BASE = [
    "ue_2019",
    "ingresos_totales_2019",
    "personal_ocupado_total_2019",
]

RNG_SEED = 20260916


def repo_root() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    if (actual.parent / "Data").exists():
        return actual.parent
    raise FileNotFoundError("No encontre la carpeta Data desde la ubicacion actual.")


def estandarizar(serie: pd.Series) -> pd.Series:
    desviacion = serie.std(ddof=0)
    if pd.isna(desviacion) or desviacion == 0:
        return pd.Series(0.0, index=serie.index)
    return (serie - serie.mean()) / desviacion


def construir_indice(datos: pd.DataFrame, variables: list[str]) -> pd.Series:
    estandarizadas = [estandarizar(datos[columna].astype(float)) for columna in variables]
    return pd.concat(estandarizadas, axis=1).mean(axis=1, skipna=True)


def matriz_diseno(datos: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
    columnas = ["intercepto"]
    x = [np.ones(len(datos))]

    for columna in PREDICTORES_BASE:
        nombre = f"log1p_{columna}"
        columnas.append(nombre)
        x.append(np.log1p(datos[columna].astype(float).to_numpy()))

    matriz = np.column_stack(x)
    matriz[:, 1:] = (matriz[:, 1:] - matriz[:, 1:].mean(axis=0)) / matriz[:, 1:].std(axis=0)
    return matriz, columnas


def log_posterior(parametros: np.ndarray, x: np.ndarray, y: np.ndarray) -> float:
    beta = parametros[:-2]
    log_sigma = parametros[-2]
    log_nu_menos_2 = parametros[-1]

    sigma = np.exp(log_sigma)
    nu = 2.0 + np.exp(log_nu_menos_2)
    residuales = y - x @ beta
    z = residuales / sigma

    # Verosimilitud Student-t sin constantes que no dependen de los parametros.
    log_like = np.sum(
        -log_sigma
        - ((nu + 1.0) / 2.0) * np.log1p((z**2) / nu)
    )

    # Priors debiles para estabilizar una muestra territorial pequena.
    log_prior_beta = -0.5 * np.sum((beta / 2.5) ** 2)
    log_prior_sigma = -0.5 * (log_sigma / 1.0) ** 2
    log_prior_nu = -0.5 * (log_nu_menos_2 / 1.0) ** 2
    return float(log_like + log_prior_beta + log_prior_sigma + log_prior_nu)


def ajustar_student_t_bayesiano(
    x: np.ndarray,
    y: np.ndarray,
    draws: int = 18000,
    burn_in: int = 5000,
    thin: int = 5,
    seed: int = RNG_SEED,
) -> tuple[np.ndarray, float]:
    rng = np.random.default_rng(seed)
    beta_ols, *_ = np.linalg.lstsq(x, y, rcond=None)
    residuales = y - x @ beta_ols
    sigma_inicial = max(float(np.std(residuales, ddof=x.shape[1])), 0.15)
    actual = np.r_[beta_ols, np.log(sigma_inicial), np.log(6.0)]
    actual_lp = log_posterior(actual, x, y)

    escalas = np.r_[np.repeat(0.08, x.shape[1]), 0.06, 0.08]
    muestras = []
    aceptadas = 0

    for paso in range(draws):
        propuesta = actual + rng.normal(0.0, escalas)
        propuesta_lp = log_posterior(propuesta, x, y)
        if np.log(rng.uniform()) < propuesta_lp - actual_lp:
            actual = propuesta
            actual_lp = propuesta_lp
            aceptadas += 1
        if paso >= burn_in and (paso - burn_in) % thin == 0:
            muestras.append(actual.copy())

    return np.asarray(muestras), aceptadas / draws


def intervalos_prediccion(
    muestras: np.ndarray,
    x: np.ndarray,
    seed: int = RNG_SEED + 1,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    betas = muestras[:, :-2]
    sigmas = np.exp(muestras[:, -2])
    nus = 2.0 + np.exp(muestras[:, -1])
    mu = betas @ x.T
    ruido = rng.standard_t(nus[:, None], size=mu.shape) * sigmas[:, None]
    return mu + ruido


def clasificar_tendencia(probabilidad_aumento: float) -> str:
    if probabilidad_aumento >= 0.70:
        return "aumenta"
    if probabilidad_aumento <= 0.30:
        return "disminuye"
    return "estable"


def clasificar_prioridad(
    tendencia: str,
    cambio_estimado: float,
    tercio_superior: float,
    tercio_medio: float,
) -> str:
    if tendencia == "aumenta" and cambio_estimado >= tercio_superior:
        return "alta"
    if tendencia == "aumenta" or cambio_estimado >= tercio_medio:
        return "media"
    return "baja"


def main():
    raiz = repo_root()
    finales = raiz / "Data" / "modelo_economia" / "finales"
    finales.mkdir(parents=True, exist_ok=True)
    entrada = finales / "economia_adultos_mayores_alcaldia_2019_2024.csv"
    salida = finales / "tendencias_territoriales_economia_adultos_mayores.csv"

    datos = pd.read_csv(entrada, encoding="utf-8-sig")
    for columna in VARIABLES_INDICE_COMPLETO + PREDICTORES_BASE:
        datos[columna] = pd.to_numeric(datos[columna], errors="coerce")

    if datos[PREDICTORES_BASE].isna().any().any():
        faltantes = datos[PREDICTORES_BASE].isna().sum()
        raise ValueError(f"Hay valores faltantes en columnas del modelo:\n{faltantes[faltantes > 0]}")

    datos["indice_cambio_demanda"] = construir_indice(datos, VARIABLES_INDICE_COMPLETO)
    if datos["indice_cambio_demanda"].isna().any():
        alcaldias = datos.loc[datos["indice_cambio_demanda"].isna(), "municipio"].tolist()
        raise ValueError(f"No se pudo calcular el indice para: {alcaldias}")
    x, _ = matriz_diseno(datos)
    y = datos["indice_cambio_demanda"].to_numpy()

    muestras, _ = ajustar_student_t_bayesiano(x, y)
    predicciones = intervalos_prediccion(muestras, x)
    cambio_estimado = np.mean(predicciones, axis=0)
    intervalo_bajo = np.quantile(predicciones, 0.025, axis=0)
    intervalo_alto = np.quantile(predicciones, 0.975, axis=0)
    probabilidad_aumento = np.mean(predicciones > 0.0, axis=0)
    umbral_alto = np.quantile(cambio_estimado, 0.75)
    umbral_medio = np.quantile(cambio_estimado, 1 / 3)
    probabilidad_cambio_alto = np.mean(predicciones > umbral_alto, axis=0)

    resultado = datos.drop(columns=["indice_cambio_demanda"]).copy()
    resultado["cambio_estimado"] = cambio_estimado
    resultado["intervalo_95_bajo"] = intervalo_bajo
    resultado["intervalo_95_alto"] = intervalo_alto
    resultado["probabilidad_aumento"] = probabilidad_aumento
    resultado["probabilidad_cambio_alto"] = probabilidad_cambio_alto
    resultado["tendencia_territorial"] = [
        clasificar_tendencia(prob) for prob in resultado["probabilidad_aumento"]
    ]
    resultado["categoria_prioridad"] = [
        clasificar_prioridad(tendencia, cambio, umbral_alto, umbral_medio)
        for tendencia, cambio in zip(
            resultado["tendencia_territorial"], resultado["cambio_estimado"]
        )
    ]
    resultado["ranking"] = (
        resultado["cambio_estimado"].rank(ascending=False, method="first").astype(int)
    )

    resultado = resultado.sort_values("ranking")
    resultado.to_csv(salida, index=False, encoding="utf-8-sig")

    print(f"Alcaldias modeladas: {len(resultado)}")
    print(f"Archivo de resultados: {salida}")


if __name__ == "__main__":
    main()
