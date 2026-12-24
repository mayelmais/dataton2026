"""Integracion final del area de servicios: DENUE + CAAS."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


PESOS_DENUE_SCORE = {
    "probabilidad_expansion": 0.45,
    "probabilidad_estabilidad": 0.25,
    "crecimiento_normalizado": 0.20,
    "confianza_clasificacion": 0.10,
}
PESO_DENUE_SERVICIOS = 0.55
PESO_CAAS_SERVICIOS = 0.45
PESO_DENUE_PROB = 0.60
PESO_CAAS_PROB = 0.40


def raiz_repositorio() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    for padre in actual.parents:
        if (padre / "Data").exists():
            return padre
    raise FileNotFoundError("No se encontro la carpeta Data del repositorio.")


def percentil_por_horizonte(tabla: pd.DataFrame, columna: str) -> pd.Series:
    return tabla.groupby("anio_objetivo")[columna].rank(method="average", pct=True)


def clasificar_score(valor: float) -> str:
    if valor >= 0.67:
        return "servicios_fuertes"
    if valor >= 0.33:
        return "servicios_medios"
    return "rezago_servicios"


def clasificar_demanda(row: pd.Series) -> str:
    if row["probabilidad_deficit_servicios"] >= 0.50 and row["servicios_score"] < 0.40:
        return "demanda_insatisfecha_probable"
    if row["probabilidad_expansion_servicios"] >= 0.55 and row["servicios_score"] >= 0.55:
        return "oferta_en_expansion"
    if row["probabilidad_expansion"] >= 0.55 and row["probabilidad_deficit_caas"] >= 0.40:
        return "expansion_con_capacidad_tensionada"
    return "equilibrio_o_monitoreo"


def preparar_integracion(raiz: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    denue = pd.read_csv(
        raiz / "Data" / "modelo_denue" / "finales" / "denue_pronostico_alcaldia_total.csv",
        dtype={"cvegeo_mun": str, "cve_mun": str},
    )
    caas = pd.read_csv(
        raiz / "Data" / "modelo_caas" / "finales" / "caas_indice_alcaldia.csv",
        dtype={"cvegeo_mun": str, "cve_mun": str},
    )
    denue["crecimiento_normalizado"] = percentil_por_horizonte(denue, "crecimiento_mediano")
    denue["denue_score"] = (
        PESOS_DENUE_SCORE["probabilidad_expansion"] * denue["probabilidad_expansion"]
        + PESOS_DENUE_SCORE["probabilidad_estabilidad"] * denue["probabilidad_estabilidad"]
        + PESOS_DENUE_SCORE["crecimiento_normalizado"] * denue["crecimiento_normalizado"]
        + PESOS_DENUE_SCORE["confianza_clasificacion"] * denue["confianza_clasificacion"]
    ).clip(0, 1)

    columnas_caas = [
        "cvegeo_mun", "caas_score", "probabilidad_deficit_caas",
        "probabilidad_cobertura_esperada_caas", "probabilidad_cobertura_alta_caas",
        "clasificacion_caas", "confianza_caas", "alojamientos_observados",
        "capacidad_por_10k", "usuarios_por_10k", "ocupacion_estimada",
        "pct_con_servicio_medico",
    ]
    servicios = denue.merge(caas[columnas_caas], on="cvegeo_mun", how="left", validate="many_to_one")
    if servicios["caas_score"].isna().any():
        faltantes = servicios.loc[servicios["caas_score"].isna(), "cvegeo_mun"].unique().tolist()
        raise ValueError(f"Faltan resultados CAAS para: {faltantes}")

    servicios["servicios_score"] = (
        PESO_DENUE_SERVICIOS * servicios["denue_score"]
        + PESO_CAAS_SERVICIOS * servicios["caas_score"]
    ).clip(0, 1)

    servicios["probabilidad_expansion_servicios"] = (
        PESO_DENUE_PROB * servicios["probabilidad_expansion"]
        + PESO_CAAS_PROB * servicios["probabilidad_cobertura_alta_caas"]
    )
    servicios["probabilidad_deficit_servicios"] = (
        PESO_DENUE_PROB * servicios["probabilidad_contraccion"]
        + PESO_CAAS_PROB * servicios["probabilidad_deficit_caas"]
    )
    servicios["probabilidad_estabilidad_servicios"] = (
        1
        - servicios["probabilidad_expansion_servicios"]
        - servicios["probabilidad_deficit_servicios"]
    )

    probs = [
        "probabilidad_expansion_servicios",
        "probabilidad_estabilidad_servicios",
        "probabilidad_deficit_servicios",
    ]
    servicios[probs] = servicios[probs].clip(lower=0)
    suma = servicios[probs].sum(axis=1)
    servicios[probs] = servicios[probs].div(suma, axis=0)

    servicios["clasificacion_servicios_prob"] = servicios[probs].idxmax(axis=1).str.replace(
        "probabilidad_", "", regex=False
    ).str.replace("_servicios", "", regex=False)
    servicios["clasificacion_servicios_score"] = servicios["servicios_score"].map(clasificar_score)
    servicios["confianza_servicios"] = servicios[probs].max(axis=1)
    servicios["lectura_demanda"] = servicios.apply(clasificar_demanda, axis=1)
    servicios["estado_resultado"] = "final_servicios_denue_caas"

    columnas_finales = [
        "cvegeo_mun", "cve_mun", "municipio", "horizonte_anios", "anio_objetivo",
        "servicios_score", "clasificacion_servicios_score", "lectura_demanda",
        "probabilidad_expansion_servicios", "probabilidad_estabilidad_servicios",
        "probabilidad_deficit_servicios", "clasificacion_servicios_prob",
        "confianza_servicios", "denue_score", "caas_score",
        "conteo_base_observado", "conteo_esperado", "crecimiento_mediano",
        "probabilidad_expansion", "probabilidad_estabilidad", "probabilidad_contraccion",
        "confianza_clasificacion", "probabilidad_deficit_caas",
        "probabilidad_cobertura_esperada_caas", "probabilidad_cobertura_alta_caas",
        "clasificacion_caas", "confianza_caas", "alojamientos_observados",
        "capacidad_por_10k", "usuarios_por_10k", "ocupacion_estimada",
        "pct_con_servicio_medico", "estado_resultado",
    ]
    servicios = servicios[columnas_finales].copy()
    return servicios, denue, caas


def diagnosticar(servicios: pd.DataFrame) -> dict:
    probs = [
        "probabilidad_expansion_servicios",
        "probabilidad_estabilidad_servicios",
        "probabilidad_deficit_servicios",
    ]
    return {
        "estado_resultado": "final_servicios_denue_caas",
        "fuentes": {
            "denue": "Data/modelo_denue/finales/denue_pronostico_alcaldia_total.csv",
            "caas": "Data/modelo_caas/finales/caas_indice_alcaldia.csv",
        },
        "pesos": {
            "denue_score": PESOS_DENUE_SCORE,
            "servicios_score": {
                "denue_score": PESO_DENUE_SERVICIOS,
                "caas_score": PESO_CAAS_SERVICIOS,
            },
            "probabilidades": {
                "denue": PESO_DENUE_PROB,
                "caas": PESO_CAAS_PROB,
            },
        },
        "filas": int(len(servicios)),
        "horizontes": servicios["anio_objetivo"].sort_values().unique().astype(int).tolist(),
        "max_error_suma_probabilidades": float((servicios[probs].sum(axis=1) - 1).abs().max()),
        "probabilidades_en_rango": bool(((servicios[probs] >= 0) & (servicios[probs] <= 1)).all().all()),
        "score_en_rango": bool(servicios["servicios_score"].between(0, 1).all()),
        "clasificacion_score_por_horizonte": (
            servicios.groupby(["anio_objetivo", "clasificacion_servicios_score"])
            .size()
            .unstack(fill_value=0)
            .to_dict(orient="index")
        ),
        "lectura_demanda_por_horizonte": (
            servicios.groupby(["anio_objetivo", "lectura_demanda"])
            .size()
            .unstack(fill_value=0)
            .to_dict(orient="index")
        ),
    }


def escribir_reporte(salida: Path, servicios: pd.DataFrame, diagnosticos: dict) -> None:
    resumen_h = servicios.groupby("anio_objetivo").agg(
        servicios_score_promedio=("servicios_score", "mean"),
        prob_expansion_promedio=("probabilidad_expansion_servicios", "mean"),
        prob_deficit_promedio=("probabilidad_deficit_servicios", "mean"),
    )
    top_2031 = (
        servicios.loc[servicios["anio_objetivo"].eq(2031)]
        .sort_values("servicios_score", ascending=False)
        .head(3)["municipio"]
        .tolist()
    )
    bottom_2031 = (
        servicios.loc[servicios["anio_objetivo"].eq(2031)]
        .sort_values("servicios_score")
        .head(3)["municipio"]
        .tolist()
    )
    filas_resumen = ["| anio | servicios_score | prob_expansion | prob_deficit |", "|---:|---:|---:|---:|"]
    for anio, row in resumen_h.round(3).iterrows():
        filas_resumen.append(
            f"| {int(anio)} | {row['servicios_score_promedio']:.3f} | "
            f"{row['prob_expansion_promedio']:.3f} | {row['prob_deficit_promedio']:.3f} |"
        )
    tabla_resumen = "\n".join(filas_resumen)
    texto = f"""# Resumen final del area de servicios

Estado: `final_servicios_denue_caas`. Esta tabla integra DENUE y CAAS y queda lista para compararse con poblacion y economia.

## Formula

```text
servicios_score = 0.55 * denue_score + 0.45 * caas_score
```

DENUE aporta dinamica de oferta por horizonte. CAAS aporta capacidad estructural formal. Las probabilidades finales combinan 60% DENUE y 40% CAAS.

## Promedios por horizonte

{tabla_resumen}

## Lectura de demanda

El resultado cuenta donde la oferta de servicios parece expandirse y donde la infraestructura formal todavia queda corta. Una alcaldia puede tener expansion DENUE, pero si CAAS marca deficit, se interpreta como demanda potencial tensionada, no como cobertura suficiente.

Para 2031, las alcaldias con mejor score de servicios son: {', '.join(top_2031)}.

Para 2031, las alcaldias con menor score de servicios son: {', '.join(bottom_2031)}.

## Validaciones

- Filas: {diagnosticos['filas']}
- Probabilidades normalizadas: error maximo {diagnosticos['max_error_suma_probabilidades']:.3e}
- Scores en rango [0, 1]: {diagnosticos['score_en_rango']}
"""
    (salida / "resumen_modelo_servicios.md").write_text(texto, encoding="utf-8")


def main() -> None:
    raiz = raiz_repositorio()
    salida = raiz / "Data" / "modelo_servicios" / "finales"
    parciales = raiz / "Data" / "modelo_servicios" / "parciales"
    salida.mkdir(parents=True, exist_ok=True)
    parciales.mkdir(parents=True, exist_ok=True)

    servicios, denue_enriquecido, caas = preparar_integracion(raiz)
    denue_enriquecido.to_csv(parciales / "denue_score_integracion.csv", index=False, encoding="utf-8-sig")
    caas.to_csv(parciales / "caas_score_integracion.csv", index=False, encoding="utf-8-sig")
    servicios.to_csv(salida / "servicios_indice_alcaldia_horizonte.csv", index=False, encoding="utf-8-sig")

    diagnosticos = diagnosticar(servicios)
    (salida / "servicios_diagnosticos.json").write_text(
        json.dumps(diagnosticos, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    escribir_reporte(salida, servicios, diagnosticos)
    print(json.dumps(diagnosticos, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
