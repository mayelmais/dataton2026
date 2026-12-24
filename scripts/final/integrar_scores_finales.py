"""Integracion final de Poblacion, Servicios y Economia."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


PESO_POBLACION = 0.50
PESO_SERVICIOS = 0.30
PESO_ECONOMIA = 0.20
ANIOS_PROYECTADOS = [2027, 2029, 2031]


def raiz_repositorio() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    for padre in actual.parents:
        if (padre / "Data").exists():
            return padre
    raise FileNotFoundError("No se encontro la carpeta Data del repositorio.")


def normalizar_cvegeo(serie: pd.Series, ancho: int = 5) -> pd.Series:
    return serie.astype(str).str.replace(r"\.0$", "", regex=True).str.zfill(ancho)


def percentil_por_grupo(tabla: pd.DataFrame, grupo: list[str], columna: str) -> pd.Series:
    return tabla.groupby(grupo)[columna].rank(method="average", pct=True)


def clasificar_score(score: float) -> str:
    if score >= 0.67:
        return "alta_prioridad"
    if score >= 0.33:
        return "prioridad_media"
    return "prioridad_baja"


def cargar_fuentes(raiz: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    poblacion = pd.read_csv(
        raiz / "Data" / "modelo_poblacion" / "finales" / "poblacion_indicadores_servicio_alcaldia.csv",
        dtype={"cve_alcaldia": str},
    )
    servicios = pd.read_csv(
        raiz / "Data" / "modelo_servicios" / "finales" / "servicios_indice_alcaldia_horizonte.csv",
        dtype={"cvegeo_mun": str, "cve_mun": str},
    )
    economia = pd.read_csv(
        raiz / "Data" / "modelo_economia" / "finales" / "tendencias_territoriales_economia_adultos_mayores.csv",
        dtype={"cvegeo_mun": str, "cve_mun": str},
    )
    ageb = pd.read_csv(
        raiz / "Data" / "modelo_poblacion" / "etapa_j_1" / "territorializacion_ageb_servicio_anio.csv",
        dtype={"cvegeo": str, "cve_alcaldia": str},
    )
    poblacion["cvegeo_mun"] = normalizar_cvegeo(poblacion["cve_alcaldia"])
    servicios["cvegeo_mun"] = normalizar_cvegeo(servicios["cvegeo_mun"])
    economia["cvegeo_mun"] = normalizar_cvegeo(economia["cvegeo_mun"])
    ageb["cvegeo"] = normalizar_cvegeo(ageb["cvegeo"], ancho=13)
    ageb["cvegeo_mun"] = normalizar_cvegeo(ageb["cve_alcaldia"])
    return poblacion, servicios, economia, ageb


def construir_score_poblacion(poblacion: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    datos = poblacion.loc[poblacion["anio"].isin(ANIOS_PROYECTADOS)].copy()
    numericas = ["necesidad_central", "cambio_pct_vs_2026", "personas_unmet_care"]
    for columna in numericas:
        datos[columna] = pd.to_numeric(datos[columna], errors="coerce")

    datos["pct_necesidad_servicio"] = percentil_por_grupo(
        datos, ["servicio", "anio"], "necesidad_central"
    )
    datos["pct_crecimiento_servicio"] = percentil_por_grupo(
        datos, ["servicio", "anio"], "cambio_pct_vs_2026"
    )
    datos["pct_unmet_servicio"] = percentil_por_grupo(
        datos, ["servicio", "anio"], "personas_unmet_care"
    )
    datos["poblacion_score_servicio"] = (
        0.50 * datos["pct_necesidad_servicio"]
        + 0.30 * datos["pct_crecimiento_servicio"]
        + 0.20 * datos["pct_unmet_servicio"]
    ).clip(0, 1)

    agregado = (
        datos.groupby(["cvegeo_mun", "alcaldia", "anio"], as_index=False)
        .agg(
            poblacion_score=("poblacion_score_servicio", "mean"),
            poblacion_score_max_servicio=("poblacion_score_servicio", "max"),
            poblacion_necesidad_total_referencia=("necesidad_central", "sum"),
            poblacion_personas_unmet_care=("personas_unmet_care", "mean"),
            poblacion_crecimiento_promedio=("cambio_pct_vs_2026", "mean"),
            servicios_poblacion_incluidos=("servicio", "nunique"),
        )
    )
    # Las modalidades no son mutuamente excluyentes; la suma es referencia de
    # intensidad, no personas unicas. El score usa percentiles y promedios.
    return agregado, datos


def construir_score_economia(economia: pd.DataFrame) -> pd.DataFrame:
    cols = [
        "cvegeo_mun", "municipio", "probabilidad_aumento", "probabilidad_cambio_alto",
        "cambio_estimado", "intervalo_95_bajo", "intervalo_95_alto",
        "tendencia_territorial", "categoria_prioridad", "ranking",
    ]
    eco = economia[cols].copy()
    eco["economia_score"] = pd.to_numeric(eco["probabilidad_aumento"], errors="coerce").clip(0, 1)
    return eco


def integrar_alcaldia(
    poblacion_score: pd.DataFrame,
    servicios: pd.DataFrame,
    economia_score: pd.DataFrame,
) -> pd.DataFrame:
    serv_cols = [
        "cvegeo_mun", "municipio", "anio_objetivo", "servicios_score",
        "probabilidad_expansion_servicios", "probabilidad_estabilidad_servicios",
        "probabilidad_deficit_servicios", "lectura_demanda",
    ]
    serv = servicios[serv_cols].copy()
    serv = serv.rename(columns={"anio_objetivo": "anio"})
    datos = poblacion_score.merge(
        serv, on=["cvegeo_mun", "anio"], how="left", validate="one_to_one"
    )
    datos["municipio"] = datos["municipio"].fillna(datos["alcaldia"])
    datos = datos.merge(economia_score, on="cvegeo_mun", how="left", validate="many_to_one")
    datos["municipio"] = datos["municipio_x"].fillna(datos["municipio_y"]).fillna(datos["alcaldia"])
    datos = datos.drop(columns=[c for c in ["municipio_x", "municipio_y"] if c in datos.columns])

    datos["score_final"] = (
        PESO_POBLACION * datos["poblacion_score"]
        + PESO_SERVICIOS * datos["servicios_score"]
        + PESO_ECONOMIA * datos["economia_score"]
    ).clip(0, 1)
    datos["clasificacion_final"] = datos["score_final"].map(clasificar_score)
    datos["peso_poblacion"] = PESO_POBLACION
    datos["peso_servicios"] = PESO_SERVICIOS
    datos["peso_economia"] = PESO_ECONOMIA
    datos["nivel_geografico"] = "ALCALDIA"
    datos["certeza_geografica"] = "ALTA"
    datos["nota_metodologica"] = (
        "Poblacion, servicios y economia estan disponibles a nivel alcaldia."
    )
    columnas = [
        "nivel_geografico", "cvegeo_mun", "municipio", "anio", "score_final",
        "clasificacion_final", "poblacion_score", "servicios_score", "economia_score",
        "probabilidad_expansion_servicios", "probabilidad_estabilidad_servicios",
        "probabilidad_deficit_servicios", "lectura_demanda", "probabilidad_aumento",
        "probabilidad_cambio_alto", "tendencia_territorial", "categoria_prioridad",
        "poblacion_necesidad_total_referencia", "poblacion_personas_unmet_care",
        "poblacion_crecimiento_promedio", "servicios_poblacion_incluidos",
        "peso_poblacion", "peso_servicios", "peso_economia",
        "certeza_geografica", "nota_metodologica",
    ]
    return datos[columnas].sort_values(["anio", "score_final"], ascending=[True, False])


def construir_score_ageb(ageb: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    datos = ageb.loc[ageb["anio"].isin(ANIOS_PROYECTADOS)].copy()
    numericas = ["necesidad_ageb_central", "share_60plus_ageb", "share_necesidad_dentro_alcaldia"]
    for columna in numericas:
        datos[columna] = pd.to_numeric(datos[columna], errors="coerce")

    datos["pct_necesidad_ageb_servicio"] = percentil_por_grupo(
        datos, ["servicio", "anio"], "necesidad_ageb_central"
    )
    datos["pct_share_60plus_servicio"] = percentil_por_grupo(
        datos, ["servicio", "anio"], "share_60plus_ageb"
    )
    datos["pct_share_necesidad_alcaldia_servicio"] = percentil_por_grupo(
        datos, ["servicio", "anio"], "share_necesidad_dentro_alcaldia"
    )
    columnas_percentil = [
        "pct_necesidad_ageb_servicio",
        "pct_share_60plus_servicio",
        "pct_share_necesidad_alcaldia_servicio",
    ]
    # Cuando una AGEB tiene necesidad territorializada cero y no hay proporcion
    # de 60+ utilizable, no debe quedar sin score: representa prioridad
    # poblacional baja dentro del horizonte, no un dato final invalido.
    datos[columnas_percentil] = datos[columnas_percentil].fillna(0)
    datos["poblacion_score_ageb_servicio"] = (
        0.60 * datos["pct_necesidad_ageb_servicio"]
        + 0.25 * datos["pct_share_necesidad_alcaldia_servicio"]
        + 0.15 * datos["pct_share_60plus_servicio"]
    ).clip(0, 1)
    agregado = (
        datos.groupby(["cvegeo", "cvegeo_mun", "alcaldia", "anio"], as_index=False)
        .agg(
            poblacion_score=("poblacion_score_ageb_servicio", "mean"),
            poblacion_score_max_servicio=("poblacion_score_ageb_servicio", "max"),
            necesidad_ageb_total_referencia=("necesidad_ageb_central", "sum"),
            share_60plus_ageb=("share_60plus_ageb", "first"),
            flag_cobertura_espacial_incompleta=("flag_cobertura_espacial_incompleta", "max"),
            servicios_poblacion_incluidos=("servicio", "nunique"),
        )
    )
    return agregado, datos


def integrar_ageb(
    ageb_score: pd.DataFrame,
    alcaldia_final: pd.DataFrame,
    servicios: pd.DataFrame,
    economia_score: pd.DataFrame,
) -> pd.DataFrame:
    serv = servicios[["cvegeo_mun", "anio_objetivo", "servicios_score"]].rename(
        columns={"anio_objetivo": "anio"}
    )
    eco = economia_score[["cvegeo_mun", "economia_score", "probabilidad_aumento"]]
    datos = ageb_score.merge(serv, on=["cvegeo_mun", "anio"], how="left", validate="many_to_one")
    datos = datos.merge(eco, on="cvegeo_mun", how="left", validate="many_to_one")
    datos["score_final"] = (
        PESO_POBLACION * datos["poblacion_score"]
        + PESO_SERVICIOS * datos["servicios_score"]
        + PESO_ECONOMIA * datos["economia_score"]
    ).clip(0, 1)
    datos["clasificacion_final"] = datos["score_final"].map(clasificar_score)
    datos["nivel_geografico"] = "AGEB"
    datos["certeza_geografica"] = np.where(
        datos["flag_cobertura_espacial_incompleta"].astype(bool),
        "MEDIA_BAJA",
        "MEDIA",
    )
    datos["nota_metodologica"] = (
        "Poblacion se territorializa a AGEB con P_60YMAS Censo 2020; "
        "servicios y economia se heredan del nivel alcaldia. No es una "
        "prediccion directa AGEB para oferta/economia."
    )
    columnas = [
        "nivel_geografico", "cvegeo", "cvegeo_mun", "alcaldia", "anio",
        "score_final", "clasificacion_final", "poblacion_score",
        "servicios_score", "economia_score", "probabilidad_aumento",
        "necesidad_ageb_total_referencia", "share_60plus_ageb",
        "servicios_poblacion_incluidos", "flag_cobertura_espacial_incompleta",
        "certeza_geografica", "nota_metodologica",
    ]
    return datos[columnas].sort_values(["anio", "score_final"], ascending=[True, False])


def escribir_reporte(salida: Path, alcaldia: pd.DataFrame, ageb: pd.DataFrame) -> None:
    resumen = alcaldia.groupby("anio").agg(
        score_promedio=("score_final", "mean"),
        poblacion_promedio=("poblacion_score", "mean"),
        servicios_promedio=("servicios_score", "mean"),
        economia_promedio=("economia_score", "mean"),
    )
    filas = ["| anio | score_final | poblacion | servicios | economia |", "|---:|---:|---:|---:|---:|"]
    for anio, row in resumen.round(3).iterrows():
        filas.append(
            f"| {int(anio)} | {row['score_promedio']:.3f} | {row['poblacion_promedio']:.3f} | "
            f"{row['servicios_promedio']:.3f} | {row['economia_promedio']:.3f} |"
        )
    top_2031 = (
        alcaldia.loc[alcaldia["anio"].eq(2031)]
        .sort_values("score_final", ascending=False)
        .head(5)[["municipio", "score_final"]]
    )
    top_txt = ", ".join(f"{r.municipio} ({r.score_final:.3f})" for r in top_2031.itertuples())
    texto = f"""# Integracion final territorial

Estado: `final_integrado_poblacion_servicios_economia`.

## Formula

```text
score_final = 0.50 * poblacion_score + 0.30 * servicios_score + 0.20 * economia_score
```

`poblacion_score` se construye con percentiles de necesidad central, crecimiento contra 2026 y personas con insuficiencia de cuidados. `servicios_score` viene del modelo DENUE+CAAS. `economia_score` usa `probabilidad_aumento` del modelo economico.

## Promedios por horizonte

{chr(10).join(filas)}

## Ranking 2031

Mayores scores municipales en 2031: {top_txt}.

## AGEBS

La salida AGEB usa la territorializacion poblacional disponible en `Data/modelo_poblacion/etapa_j_1/territorializacion_ageb_servicio_anio.csv`. Servicios y economia no existen a nivel AGEB en estos modelos, por lo que se asignan desde la alcaldia correspondiente. Por eso la salida AGEB es util para visualizacion territorial fina, pero tiene menor certeza que la salida municipal.

Filas municipales: {len(alcaldia)}.

Filas AGEB: {len(ageb)}.
"""
    (salida / "resumen_integracion_final.md").write_text(texto, encoding="utf-8")


def main() -> None:
    raiz = raiz_repositorio()
    salida = raiz / "Data" / "modelo_final" / "finales"
    parciales = raiz / "Data" / "modelo_final" / "parciales"
    salida.mkdir(parents=True, exist_ok=True)
    parciales.mkdir(parents=True, exist_ok=True)

    poblacion, servicios, economia, ageb = cargar_fuentes(raiz)
    poblacion_score, poblacion_detalle = construir_score_poblacion(poblacion)
    economia_score = construir_score_economia(economia)
    final_alcaldia = integrar_alcaldia(poblacion_score, servicios, economia_score)
    ageb_score, ageb_detalle = construir_score_ageb(ageb)
    final_ageb = integrar_ageb(ageb_score, final_alcaldia, servicios, economia_score)

    poblacion_detalle.to_csv(parciales / "poblacion_score_servicio_alcaldia.csv", index=False, encoding="utf-8-sig")
    ageb_detalle.to_csv(parciales / "poblacion_score_ageb_servicio.csv", index=False, encoding="utf-8-sig")
    final_alcaldia.to_csv(salida / "score_final_alcaldia_anio.csv", index=False, encoding="utf-8-sig")
    final_ageb.to_csv(salida / "score_final_ageb_anio.csv", index=False, encoding="utf-8-sig")

    diagnosticos = {
        "estado_resultado": "final_integrado_poblacion_servicios_economia",
        "formula": "0.50*poblacion_score + 0.30*servicios_score + 0.20*economia_score",
        "anios": ANIOS_PROYECTADOS,
        "filas_alcaldia": int(len(final_alcaldia)),
        "filas_ageb": int(len(final_ageb)),
        "scores_alcaldia_en_rango": bool(final_alcaldia["score_final"].notna().all() and final_alcaldia["score_final"].between(0, 1).all()),
        "scores_ageb_en_rango": bool(final_ageb["score_final"].notna().all() and final_ageb["score_final"].between(0, 1).all()),
        "ageb_metodologia": (
            "Poblacion territorializada por AGEB; servicios y economia heredados de alcaldia."
        ),
        "pesos": {
            "poblacion": PESO_POBLACION,
            "servicios": PESO_SERVICIOS,
            "economia": PESO_ECONOMIA,
        },
    }
    (salida / "diagnosticos_integracion_final.json").write_text(
        json.dumps(diagnosticos, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    escribir_reporte(salida, final_alcaldia, final_ageb)
    print(json.dumps(diagnosticos, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
