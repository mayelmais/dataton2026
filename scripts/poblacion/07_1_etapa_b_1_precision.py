"""ETAPA B.1: clasificación de precisión de las prevalencias de Etapa B.

Este script no recalcula prevalencias, errores estándar ni intervalos de
confianza. Clasifica exclusivamente los CV existentes en Etapa B.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
SOURCE_PATH = (
    ROOT
    / "Data"
    / "processed"
    / "modelo_demanda"
    / "etapa_b"
    / "prevalencia_necesidad_funcional_2020.csv"
)
OUTPUT_DIR = ROOT / "Data" / "modelo_poblacion" / "etapa_b_1"
OUTPUT_COLUMNS = [
    "cvegeo_mun",
    "nom_mun",
    "grupo_edad",
    "q_severe",
    "se_q_severe",
    "cv_q_severe",
    "ic95_inf",
    "ic95_sup",
    "ancho_ic95",
    "n_muestral_total",
    "poblacion_expandida_total",
    "precision_cv",
]
EXPECTED_GROUPS = {"60_64", "65_69", "70_74", "75_79", "80_84", "85_mas"}
ORDER = ["alta", "moderada", "baja"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for block in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def classify_precision(cv: pd.Series) -> pd.Series:
    result = pd.Series(pd.NA, index=cv.index, dtype="string")
    result.loc[cv < 0.15] = "alta"
    result.loc[cv.between(0.15, 0.30, inclusive="left")] = "moderada"
    result.loc[cv >= 0.30] = "baja"
    return result


def markdown_table(frame: pd.DataFrame, decimals: int = 6) -> str:
    columns = list(frame.columns)
    labels = [str(column) for column in columns]

    def render(value: object) -> str:
        if isinstance(value, float):
            return "" if pd.isna(value) else f"{value:.{decimals}f}"
        return str(value)

    lines = [
        "| " + " | ".join(labels) + " |",
        "| " + " | ".join("---" for _ in labels) + " |",
    ]
    for _, row in frame.iterrows():
        lines.append("| " + " | ".join(render(row[column]) for column in columns) + " |")
    return "\n".join(lines)


def validation_row(name: str, condition: bool, detail: str) -> dict[str, str]:
    return {"validacion": name, "estado": "PASS" if condition else "FAIL", "detalle": detail}


def main() -> None:
    if not SOURCE_PATH.exists():
        raise FileNotFoundError(f"No existe la fuente de Etapa B: {SOURCE_PATH}")
    source_hash_before = sha256(SOURCE_PATH)
    source = pd.read_csv(SOURCE_PATH)
    required = set(OUTPUT_COLUMNS) - {"precision_cv"}
    missing = required - set(source.columns)
    if missing:
        raise ValueError(f"Faltan columnas requeridas: {sorted(missing)}")

    derived = source.loc[:, [column for column in OUTPUT_COLUMNS if column != "precision_cv"]].copy()
    derived["precision_cv"] = classify_precision(derived["cv_q_severe"])
    derived["precision_cv"] = pd.Categorical(derived["precision_cv"], categories=ORDER, ordered=True)
    derived = derived.sort_values(["cvegeo_mun", "grupo_edad"]).reset_index(drop=True)

    overall = (
        derived["precision_cv"]
        .value_counts(dropna=False)
        .reindex(ORDER, fill_value=0)
        .rename_axis("precision_cv")
        .reset_index(name="n_celdas")
    )
    overall["porcentaje_celdas"] = overall["n_celdas"] / len(derived)
    low_cells = derived.loc[derived["cv_q_severe"] >= 0.30].sort_values("cv_q_severe", ascending=False)
    top_cv = derived.nlargest(10, "cv_q_severe")
    top_width = derived.nlargest(10, "ancho_ic95")

    by_age = (
        derived.groupby(["grupo_edad", "precision_cv"], observed=False)
        .size()
        .unstack(fill_value=0)
        .reindex(columns=ORDER, fill_value=0)
        .reset_index()
    )
    by_municipality = (
        derived.groupby(["cvegeo_mun", "nom_mun", "precision_cv"], observed=False)
        .size()
        .unstack(fill_value=0)
        .reindex(columns=ORDER, fill_value=0)
        .reset_index()
        .sort_values("cvegeo_mun")
    )
    precision_by_population = (
        derived.groupby("precision_cv", observed=False)[["poblacion_expandida_total", "n_muestral_total"]]
        .sum()
        .reindex(ORDER, fill_value=0)
        .reset_index()
    )
    non_high_by_age = by_age.copy()
    non_high_by_age["no_alta"] = non_high_by_age["moderada"] + non_high_by_age["baja"]
    municipal_non_high = by_municipality.loc[(by_municipality["moderada"] + by_municipality["baja"]) > 0].copy()
    low_cell_text = "No hay celdas con CV >=30%."
    if len(low_cells) == 1:
        low = low_cells.iloc[0]
        low_cell_text = (
            f"La única celda de precisión baja es {low['nom_mun']} ({low['cvegeo_mun']}), "
            f"{low['grupo_edad']}: q={low['q_severe']:.6f}, CV={low['cv_q_severe']:.6f}, "
            f"n={int(low['n_muestral_total'])} y población expandida={low['poblacion_expandida_total']:.0f}."
        )

    validation_rows = [
        validation_row("fuente_96_filas", len(source) == 96, f"filas={len(source)}"),
        validation_row("salida_96_filas", len(derived) == 96, f"filas={len(derived)}"),
        validation_row("16_alcaldias", derived["cvegeo_mun"].nunique() == 16, f"alcaldias={derived['cvegeo_mun'].nunique()}"),
        validation_row("6_grupos", set(derived["grupo_edad"]) == EXPECTED_GROUPS, f"grupos={sorted(derived['grupo_edad'].unique())}"),
        validation_row("clave_unica", not derived.duplicated(["cvegeo_mun", "grupo_edad"]).any(), "alcaldia_x_grupo unica"),
        validation_row("cv_sin_faltantes", derived["cv_q_severe"].notna().all(), "CV presentes"),
        validation_row("clasificacion_sin_faltantes", derived["precision_cv"].notna().all(), "clasificacion presente"),
        validation_row("umbral_alta", (derived.loc[derived["precision_cv"] == "alta", "cv_q_severe"] < 0.15).all(), "CV < 0.15"),
        validation_row("umbral_moderada", derived.loc[derived["precision_cv"] == "moderada", "cv_q_severe"].between(0.15, 0.30, inclusive="left").all(), "0.15 <= CV < 0.30"),
        validation_row("umbral_baja", (derived.loc[derived["precision_cv"] == "baja", "cv_q_severe"] >= 0.30).all(), "CV >= 0.30"),
        validation_row("q_preservada", derived["q_severe"].equals(source["q_severe"]), "q_severe copiada sin recalculo"),
        validation_row("se_preservado", derived["se_q_severe"].equals(source["se_q_severe"]), "se_q_severe copiada sin recalculo"),
        validation_row("ic_preservado", derived["ic95_inf"].equals(source["ic95_inf"]) and derived["ic95_sup"].equals(source["ic95_sup"]), "IC95 copiados sin recalculo"),
    ]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    precision_path = OUTPUT_DIR / "precision_necesidad_funcional.csv"
    report_path = OUTPUT_DIR / "reporte_precision_etapa_b.md"
    validation_path = OUTPUT_DIR / "validaciones_etapa_b_1.csv"
    derived.to_csv(precision_path, index=False, encoding="utf-8-sig")

    report = f"""# Etapa B.1 — Revisión de precisión estadística

## Alcance

Esta revisión clasifica los coeficientes de variación ya existentes en `prevalencia_necesidad_funcional_2020.csv`. No recalcula prevalencias, errores estándar ni intervalos de confianza; tampoco elimina, suaviza, sustituye o imputa estimaciones.

Los umbrales aplicados son: alta (`CV < 0.15`), moderada (`0.15 <= CV < 0.30`) y baja (`CV >= 0.30`). Son una clasificación de precisión, no una modificación de las estimaciones.

## Distribución general

{markdown_table(overall, decimals=4)}

## Distribución por grupo de edad

{markdown_table(by_age, decimals=0)}

## Distribución por alcaldía

{markdown_table(by_municipality, decimals=0)}

## Todas las celdas con CV >= 30%

{markdown_table(low_cells.loc[:, OUTPUT_COLUMNS], decimals=6)}

## Diez celdas con mayor CV

{markdown_table(top_cv.loc[:, OUTPUT_COLUMNS], decimals=6)}

## Diez celdas con mayor ancho de IC95

{markdown_table(top_width.loc[:, OUTPUT_COLUMNS], decimals=6)}

## Tamaño muestral y población expandida, por clasificación

{markdown_table(precision_by_population, decimals=0)}

## Lectura descriptiva

{low_cell_text}

Las celdas no altas se concentran en las siguientes alcaldías, sin aplicar un umbral externo para calificarlas como "pequeñas":

{markdown_table(municipal_non_high, decimals=0)}

Por edad, el número de celdas moderadas o bajas es:

{markdown_table(non_high_by_age.loc[:, ["grupo_edad", "no_alta"]], decimals=0)}

La clasificación no se concentra exclusivamente en edades avanzadas: `85_mas` tiene 16 celdas altas. Sin embargo, los mayores anchos de IC95 incluyen varias celdas de edades 80+ y con tamaños muestrales reducidos, por lo que CV y ancho absoluto de IC deben leerse conjuntamente. La única celda baja combina prevalencia relativamente baja con una alcaldía y población expandida de menor tamaño relativo dentro de las celdas revisadas; esta es una descripción, no una inferencia causal.

Las celdas con CV bajo, moderado o alto se conservan sin alteración. La concentración se describe a partir de alcaldía, grupo de edad, prevalencia, tamaño muestral y población expandida incluidos en las tablas; esta revisión no establece relaciones causales.

Las estimaciones con CV >=30% se conservan para trazabilidad, pero deben utilizarse con reserva. Antes de alimentar resultados finales de demanda se evaluará si requieren pooling, model-assisted estimation o mayor propagación de incertidumbre.

Los IC95 de Etapa B fueron calculados por el proyecto a partir del diseño muestral y no deben describirse como intervalos oficiales publicados por INEGI.
"""
    report_path.write_text(report, encoding="utf-8")

    source_hash_after = sha256(SOURCE_PATH)
    validation_rows.append(
        validation_row("hash_fuente_etapa_b_intacto", source_hash_before == source_hash_after, source_hash_after)
    )
    pd.DataFrame(validation_rows).to_csv(validation_path, index=False, encoding="utf-8-sig")
    if any(row["estado"] != "PASS" for row in validation_rows):
        raise RuntimeError("Falló una validación de Etapa B.1.")
    print(f"Filas={len(derived)}; validaciones={len(validation_rows)}; hash={source_hash_after}")


if __name__ == "__main__":
    main()

