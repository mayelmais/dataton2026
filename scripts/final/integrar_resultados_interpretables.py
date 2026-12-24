"""Resultados finales interpretables para el dashboard.

Esta version reemplaza la lectura antigua de "probabilidad final" por
variables con unidades claras: demanda, oferta, capacidad, economia y una
prioridad territorial 0-100.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


ANIOS = [2027, 2029, 2031]
BASE_YEAR = 2026

PESOS = {
    "demanda": 0.40,
    "brecha_oferta": 0.25,
    "brecha_capacidad": 0.25,
    "economia": 0.10,
}

TEXT_FIXES = {
    "\ufffdlvaro Obreg\ufffdn": "Álvaro Obregón",
    "Alvaro Obregon": "Álvaro Obregón",
    "Coyoac\ufffdn": "Coyoacán",
    "Cuauht\ufffdmoc": "Cuauhtémoc",
    "Tl\ufffdhuac": "Tláhuac",
}


def repo_root() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    for parent in actual.parents:
        if (parent / "Data").exists():
            return parent
    raise FileNotFoundError("No se encontro la raiz del repositorio.")


def clean_text(value) -> str:
    rendered = "" if pd.isna(value) else str(value)
    for bad, good in TEXT_FIXES.items():
        rendered = rendered.replace(bad, good)
    return rendered


def normalizar_cvegeo(serie: pd.Series, ancho: int = 5) -> pd.Series:
    return serie.astype(str).str.replace(r"\.0$", "", regex=True).str.zfill(ancho)


def percentil(serie: pd.Series) -> pd.Series:
    return serie.rank(method="average", pct=True).fillna(0.5)


def inv_percentil(serie: pd.Series) -> pd.Series:
    return 1 - percentil(serie)


def clasificar(score_0_100: float) -> str:
    if score_0_100 >= 67:
        return "prioridad_alta"
    if score_0_100 >= 33:
        return "prioridad_media"
    return "prioridad_baja"


def categoria_economia(score_0_100: float) -> str:
    if score_0_100 >= 67:
        return "entorno_alto"
    if score_0_100 >= 33:
        return "entorno_medio"
    return "entorno_bajo"


def leer_fuentes(root: Path):
    poblacion = pd.read_csv(
        root / "Data" / "modelo_poblacion" / "finales" / "poblacion_indicadores_servicio_alcaldia.csv",
        dtype={"cve_alcaldia": str},
    )
    denue = pd.read_csv(
        root / "Data" / "modelo_denue" / "finales" / "denue_pronostico_alcaldia_total.csv",
        dtype={"cvegeo_mun": str},
    )
    caas = pd.read_csv(
        root / "Data" / "modelo_caas" / "finales" / "caas_indice_alcaldia.csv",
        dtype={"cvegeo_mun": str},
    )
    economia = pd.read_csv(
        root / "Data" / "modelo_economia" / "finales" / "tendencias_territoriales_economia_adultos_mayores.csv",
        dtype={"cvegeo_mun": str},
    )

    poblacion["cvegeo_mun"] = normalizar_cvegeo(poblacion["cve_alcaldia"])
    for tabla in [denue, caas, economia]:
        tabla["cvegeo_mun"] = normalizar_cvegeo(tabla["cvegeo_mun"])

    return poblacion, denue, caas, economia


def construir_demanda(poblacion: pd.DataFrame) -> pd.DataFrame:
    datos = poblacion.copy()
    for col in [
        "pob_60plus",
        "personas_need",
        "personas_unmet_care",
        "necesidad_central",
        "necesidad_low",
        "necesidad_high",
    ]:
        datos[col] = pd.to_numeric(datos[col], errors="coerce")

    # La poblacion 60+ y personas_need se repiten por modalidad; se toma el
    # primer valor por alcaldia-anio. La necesidad por modalidad se suma como
    # "personas equivalentes de servicio", no como personas unicas.
    agregado = (
        datos.groupby(["cvegeo_mun", "alcaldia", "anio"], as_index=False)
        .agg(
            poblacion_60plus=("pob_60plus", "first"),
            personas_con_necesidad=("personas_need", "first"),
            personas_sin_cuidado_suficiente=("personas_unmet_care", "first"),
            demanda_servicios_equivalentes=("necesidad_central", "sum"),
            demanda_servicios_low=("necesidad_low", "sum"),
            demanda_servicios_high=("necesidad_high", "sum"),
            modalidades_incluidas=("servicio", "nunique"),
        )
    )

    base = agregado.loc[agregado["anio"].eq(BASE_YEAR), [
        "cvegeo_mun",
        "poblacion_60plus",
        "personas_con_necesidad",
        "demanda_servicios_equivalentes",
    ]].rename(
        columns={
            "poblacion_60plus": "poblacion_60plus_base",
            "personas_con_necesidad": "personas_con_necesidad_base",
            "demanda_servicios_equivalentes": "demanda_servicios_equivalentes_base",
        }
    )
    agregado = agregado.merge(base, on="cvegeo_mun", how="left")
    agregado["crecimiento_poblacion_60plus_abs"] = (
        agregado["poblacion_60plus"] - agregado["poblacion_60plus_base"]
    )
    agregado["crecimiento_poblacion_60plus_pct"] = (
        agregado["crecimiento_poblacion_60plus_abs"] / agregado["poblacion_60plus_base"]
    )
    agregado["crecimiento_necesidad_abs"] = (
        agregado["personas_con_necesidad"] - agregado["personas_con_necesidad_base"]
    )
    agregado["crecimiento_necesidad_pct"] = (
        agregado["crecimiento_necesidad_abs"] / agregado["personas_con_necesidad_base"]
    )
    agregado["crecimiento_demanda_servicios_abs"] = (
        agregado["demanda_servicios_equivalentes"]
        - agregado["demanda_servicios_equivalentes_base"]
    )
    agregado = agregado.loc[agregado["anio"].isin(ANIOS)].copy()
    return agregado


def construir_oferta(denue: pd.DataFrame) -> pd.DataFrame:
    cols = [
        "cvegeo_mun",
        "municipio",
        "horizonte_anios",
        "anio_objetivo",
        "conteo_base_observado",
        "conteo_esperado",
        "intervalo_95_bajo",
        "intervalo_95_alto",
        "crecimiento_mediano",
        "crecimiento_95_bajo",
        "crecimiento_95_alto",
        "probabilidad_expansion",
        "probabilidad_estabilidad",
        "probabilidad_contraccion",
        "clasificacion",
        "confianza_clasificacion",
    ]
    oferta = denue[cols].rename(
        columns={
            "anio_objetivo": "anio",
            "intervalo_95_bajo": "servicios_95_bajo",
            "intervalo_95_alto": "servicios_95_alto",
        }
    ).copy()
    for col in [
        "conteo_base_observado",
        "conteo_esperado",
        "servicios_95_bajo",
        "servicios_95_alto",
    ]:
        oferta[col] = pd.to_numeric(oferta[col], errors="coerce")
    oferta["cambio_servicios_esperado_abs"] = (
        oferta["conteo_esperado"] - oferta["conteo_base_observado"]
    )
    oferta["cambio_servicios_low_abs"] = (
        oferta["servicios_95_bajo"] - oferta["conteo_base_observado"]
    )
    oferta["cambio_servicios_high_abs"] = (
        oferta["servicios_95_alto"] - oferta["conteo_base_observado"]
    )
    return oferta


def construir_capacidad(caas: pd.DataFrame) -> pd.DataFrame:
    cols = [
        "cvegeo_mun",
        "alojamientos_observados",
        "alojamientos_esperados",
        "alojamientos_95_bajo",
        "alojamientos_95_alto",
        "capacidad_por_10k",
        "usuarios_por_10k",
        "camas_por_10k",
        "ocupacion_estimada",
        "pct_con_servicio_medico",
        "cobertura_relativa_mediana",
        "cobertura_relativa_95_bajo",
        "cobertura_relativa_95_alto",
        "probabilidad_deficit_caas",
        "clasificacion_caas",
        "confianza_caas",
        "score_estructural_caas",
        "caas_score",
    ]
    capacidad = caas[cols].copy()
    for col in cols:
        if col not in ["cvegeo_mun", "clasificacion_caas"]:
            capacidad[col] = pd.to_numeric(capacidad[col], errors="coerce")
    return capacidad


def construir_economia(economia: pd.DataFrame) -> pd.DataFrame:
    cols = [
        "cvegeo_mun",
        "probabilidad_aumento",
        "probabilidad_cambio_alto",
        "cambio_estimado",
        "intervalo_95_bajo",
        "intervalo_95_alto",
        "tendencia_territorial",
        "categoria_prioridad",
        "ue_2019",
        "ue_2024",
        "ue_cambio_abs",
        "ue_cambio_pct",
        "ingresos_totales_cambio_pct",
        "personal_ocupado_total_cambio_pct",
    ]
    eco = economia[cols].copy()
    eco["economia_score"] = pd.to_numeric(eco["probabilidad_aumento"], errors="coerce").clip(0, 1)
    eco["economia_puntos"] = 100 * eco["economia_score"]
    eco["economia_categoria_simple"] = eco["economia_puntos"].map(categoria_economia)
    return eco


def integrar() -> pd.DataFrame:
    root = repo_root()
    poblacion, denue, caas, economia = leer_fuentes(root)
    demanda = construir_demanda(poblacion)
    oferta = construir_oferta(denue)
    capacidad = construir_capacidad(caas)
    eco = construir_economia(economia)

    df = demanda.merge(oferta, on=["cvegeo_mun", "anio"], how="left", validate="one_to_one")
    df["municipio"] = df["municipio"].fillna(df["alcaldia"])
    df = df.merge(capacidad, on="cvegeo_mun", how="left", validate="many_to_one")
    df = df.merge(eco, on="cvegeo_mun", how="left", validate="many_to_one")

    df["municipio"] = df["municipio"].map(clean_text)
    df["alcaldia"] = df["alcaldia"].map(clean_text)

    df["servicios_por_1000_personas_necesidad"] = (
        1000 * df["conteo_esperado"] / df["personas_con_necesidad"]
    )
    df["capacidad_caas_por_1000_personas_necesidad"] = (
        1000 * df["alojamientos_observados"] / df["personas_con_necesidad"]
    )
    df["capacidad_caas_low_por_1000"] = (
        1000 * df["alojamientos_95_bajo"] / df["personas_con_necesidad"]
    )
    df["capacidad_caas_high_por_1000"] = (
        1000 * df["alojamientos_95_alto"] / df["personas_con_necesidad"]
    )
    df["demanda_por_servicio_esperado"] = (
        df["personas_con_necesidad"] / df["conteo_esperado"]
    )

    # Los percentiles se calculan contra todos los horizontes juntos, no por
    # cada anio. Asi el score puede moverse de 2027 a 2031 y no queda como un
    # ranking relativo que siempre promedia lo mismo.
    df["demanda_score"] = (
        0.55 * percentil(df["personas_con_necesidad"])
        + 0.45 * percentil(df["crecimiento_necesidad_abs"])
    )
    # Alta brecha = mucha demanda por servicio y poco crecimiento esperado de
    # oferta.
    df["brecha_oferta_score"] = (
        0.70 * percentil(df["demanda_por_servicio_esperado"])
        + 0.30 * inv_percentil(df["cambio_servicios_esperado_abs"])
    )
    # Alta brecha de capacidad = poca cobertura CAAS relativa.
    df["brecha_capacidad_score"] = inv_percentil(
        df["capacidad_caas_por_1000_personas_necesidad"]
    )
    df["prioridad_score"] = (
        PESOS["demanda"] * df["demanda_score"]
        + PESOS["brecha_oferta"] * df["brecha_oferta_score"]
        + PESOS["brecha_capacidad"] * df["brecha_capacidad_score"]
        + PESOS["economia"] * df["economia_score"]
    )
    df["prioridad_puntos"] = (100 * df["prioridad_score"]).clip(0, 100)
    df["demanda_puntos"] = 100 * df["demanda_score"]
    df["brecha_oferta_puntos"] = 100 * df["brecha_oferta_score"]
    df["brecha_capacidad_puntos"] = 100 * df["brecha_capacidad_score"]

    # Rango de interpretacion del score: no intenta ser intervalo exacto de la
    # formula completa; resume incertidumbre disponible en demanda, DENUE y CAAS.
    demanda_rel_width = (
        (df["demanda_servicios_high"] - df["demanda_servicios_low"])
        / df["demanda_servicios_equivalentes"].replace(0, np.nan)
    ).clip(0, 2).fillna(0.25)
    oferta_rel_width = (
        (df["servicios_95_alto"] - df["servicios_95_bajo"])
        / df["conteo_esperado"].replace(0, np.nan)
    ).clip(0, 3).fillna(0.50)
    caas_rel_width = (
        (df["cobertura_relativa_95_alto"] - df["cobertura_relativa_95_bajo"])
        / df["cobertura_relativa_mediana"].replace(0, np.nan)
    ).clip(0, 3).fillna(0.50)
    margen = 100 * (
        0.40 * demanda_rel_width
        + 0.25 * oferta_rel_width
        + 0.25 * caas_rel_width
    ) * 0.20
    df["prioridad_puntos_low"] = (df["prioridad_puntos"] - margen).clip(0, 100)
    df["prioridad_puntos_high"] = (df["prioridad_puntos"] + margen).clip(0, 100)
    df["prioridad_categoria"] = df["prioridad_puntos"].map(clasificar)

    df["resultado_interpretacion"] = df.apply(texto_resultado, axis=1)

    columnas = [
        "cvegeo_mun",
        "municipio",
        "anio",
        "horizonte_anios",
        # Score
        "prioridad_puntos",
        "prioridad_puntos_low",
        "prioridad_puntos_high",
        "prioridad_categoria",
        "demanda_puntos",
        "brecha_oferta_puntos",
        "brecha_capacidad_puntos",
        "economia_puntos",
        # Demanda
        "poblacion_60plus",
        "crecimiento_poblacion_60plus_abs",
        "crecimiento_poblacion_60plus_pct",
        "personas_con_necesidad",
        "crecimiento_necesidad_abs",
        "crecimiento_necesidad_pct",
        "personas_sin_cuidado_suficiente",
        "demanda_servicios_equivalentes",
        "demanda_servicios_low",
        "demanda_servicios_high",
        # Oferta
        "conteo_base_observado",
        "conteo_esperado",
        "servicios_95_bajo",
        "servicios_95_alto",
        "cambio_servicios_esperado_abs",
        "cambio_servicios_low_abs",
        "cambio_servicios_high_abs",
        "clasificacion",
        "probabilidad_expansion",
        "probabilidad_estabilidad",
        "probabilidad_contraccion",
        # Capacidad
        "servicios_por_1000_personas_necesidad",
        "demanda_por_servicio_esperado",
        "alojamientos_observados",
        "capacidad_caas_por_1000_personas_necesidad",
        "capacidad_caas_low_por_1000",
        "capacidad_caas_high_por_1000",
        "capacidad_por_10k",
        "ocupacion_estimada",
        "clasificacion_caas",
        "probabilidad_deficit_caas",
        # Economia
        "economia_categoria_simple",
        "tendencia_territorial",
        "ue_2019",
        "ue_2024",
        "ue_cambio_abs",
        "ue_cambio_pct",
        "ingresos_totales_cambio_pct",
        "personal_ocupado_total_cambio_pct",
        # Resultado
        "resultado_interpretacion",
    ]
    return df[columnas].sort_values(["anio", "prioridad_puntos"], ascending=[True, False])


def texto_resultado(row) -> str:
    cambio_servicios_low = int(np.floor(row["cambio_servicios_low_abs"]))
    cambio_servicios_high = int(np.ceil(row["cambio_servicios_high_abs"]))
    necesidad = row["personas_con_necesidad"]
    crecimiento = row["crecimiento_necesidad_abs"]
    servicios_por_1000 = row["servicios_por_1000_personas_necesidad"]
    categoria = row["prioridad_categoria"].replace("_", " ")
    return (
        f"{clean_text(row['municipio'])} tiene {categoria} para {int(row['anio'])}: "
        f"se estiman {necesidad:,.0f} personas mayores con necesidad "
        f"({crecimiento:+,.0f} vs 2026), una oferta probable de "
        f"{row['conteo_esperado']:.1f} servicios DENUE "
        f"({cambio_servicios_low:+d} a {cambio_servicios_high:+d} vs 2026) "
        f"y {servicios_por_1000:.2f} servicios por cada 1,000 personas con necesidad."
    )


def escribir_documento(root: Path, final: pd.DataFrame) -> None:
    doc_path = root / "documentation" / "modelo_final_interpretable_v2.md"
    resumen = final.groupby("anio").agg(
        prioridad_promedio=("prioridad_puntos", "mean"),
        demanda_promedio=("personas_con_necesidad", "mean"),
        oferta_promedio=("conteo_esperado", "mean"),
        servicios_por_1000_promedio=("servicios_por_1000_personas_necesidad", "mean"),
    )
    filas = ["| año | prioridad | demanda promedio | oferta promedio | servicios por 1,000 |", "|---:|---:|---:|---:|---:|"]
    for anio, row in resumen.round(2).iterrows():
        filas.append(
            f"| {int(anio)} | {row['prioridad_promedio']:.1f} | "
            f"{row['demanda_promedio']:,.0f} | {row['oferta_promedio']:.1f} | "
            f"{row['servicios_por_1000_promedio']:.2f} |"
        )

    top = final.loc[final["anio"].eq(2031)].head(5)
    top_rows = ["| lugar | alcaldía | prioridad | demanda | servicios esperados |", "|---:|---|---:|---:|---:|"]
    for idx, row in enumerate(top.itertuples(), start=1):
        top_rows.append(
            f"| {idx} | {row.municipio} | {row.prioridad_puntos:.1f} | "
            f"{row.personas_con_necesidad:,.0f} | {row.conteo_esperado:.1f} |"
        )

    texto = f"""# Modelo final interpretable v2

Estado: `final_interpretable_v2`.

Esta version sustituye la lectura antigua de "probabilidad final" por una prioridad territorial interpretable. La version anterior se conserva como legado en `Data/modelo_final/finales/score_final_alcaldia_anio.csv`.

## Lectura correcta

El porcentaje ya no debe leerse como "la alcaldia crecera X%". El resultado principal es:

```text
prioridad territorial = score 0-100
```

El score resume cuatro bloques:

```text
prioridad = 0.40 demanda + 0.25 brecha_oferta + 0.25 brecha_capacidad + 0.10 economia
```

- `demanda`: personas mayores con necesidad y crecimiento frente a 2026.
- `brecha_oferta`: demanda por servicio DENUE y bajo crecimiento esperado de oferta.
- `brecha_capacidad`: baja cobertura CAAS relativa a la poblacion con necesidad.
- `economia`: entorno economico territorial; no es proyeccion anual.

## Variables que se muestran en el dashboard

1. **Score**: prioridad territorial 0-100 y rango de referencia.
2. **Demanda**: poblacion 60+, personas con necesidad y crecimiento contra 2026.
3. **Oferta**: servicios DENUE observados/esperados y rango de cambio probable.
4. **Capacidad**: servicios o alojamientos por cada 1,000 personas con necesidad.
5. **Economia**: entorno alto, medio o bajo.
6. **Resultado**: frase automatica de interpretacion.

## Promedios por horizonte

{chr(10).join(filas)}

## Ranking 2031

{chr(10).join(top_rows)}

## Confianza e incertidumbre

La incertidumbre se muestra como rangos:

- Demanda: usa `demanda_servicios_low` y `demanda_servicios_high`.
- Oferta: usa el intervalo 95% del modelo binomial negativa DENUE.
- Capacidad: usa el rango CAAS de cobertura relativa.
- Score: se reporta como `prioridad_puntos_low` a `prioridad_puntos_high`.

## Recomendacion para exposicion

Decir:

```text
El modelo no predice que la alcaldia crecera X%. El modelo calcula una prioridad territorial.
Esa prioridad combina cuantas personas podrian necesitar servicios, cuantos servicios se esperan,
que tanta capacidad formal existe y si el entorno economico ayuda a sostener la expansion.
```
"""
    doc_path.write_text(texto, encoding="utf-8")


def escribir_legado(root: Path) -> None:
    legado = root / "Data" / "modelo_final" / "legado"
    legado.mkdir(parents=True, exist_ok=True)
    readme = legado / "README.md"
    readme.write_text(
        """# Resultados legado

Los archivos `Data/modelo_final/finales/score_final_alcaldia_anio.csv` y
`score_final_ageb_anio.csv` corresponden a la version anterior del resultado.

Esa version integraba poblacion, servicios y economia como un score/probabilidad
normalizada. Se conserva para trazabilidad, pero ya no es la salida recomendada
para dashboard ni presentacion porque puede confundirse con crecimiento porcentual.

La salida recomendada ahora es:

```text
Data/modelo_final/finales/prioridad_territorial_interpretable_alcaldia_anio.csv
```
""",
        encoding="utf-8",
    )


def main() -> None:
    root = repo_root()
    salida = root / "Data" / "modelo_final" / "finales"
    salida.mkdir(parents=True, exist_ok=True)
    final = integrar()
    out_csv = salida / "prioridad_territorial_interpretable_alcaldia_anio.csv"
    out_json = salida / "prioridad_territorial_interpretable_alcaldia_anio.json"
    final.to_csv(out_csv, index=False, encoding="utf-8-sig")
    final.to_json(out_json, orient="records", force_ascii=False, indent=2)

    diagnostico = {
        "estado_resultado": "final_interpretable_v2",
        "archivo_principal": str(out_csv.relative_to(root)),
        "archivo_json": str(out_json.relative_to(root)),
        "filas": int(len(final)),
        "anios": ANIOS,
        "pesos": PESOS,
        "score_en_rango": bool(final["prioridad_puntos"].between(0, 100).all()),
        "version_anterior": "Data/modelo_final/finales/score_final_alcaldia_anio.csv",
    }
    (salida / "diagnosticos_interpretable_v2.json").write_text(
        json.dumps(diagnostico, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    escribir_documento(root, final)
    escribir_legado(root)
    print(json.dumps(diagnostico, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
