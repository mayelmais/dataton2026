"""ETAPA A: capa demografica futura por alcaldia de la Ciudad de Mexico.

Entradas (solo lectura):
  - Data/processed/proyecciones/proyecciones_alcaldia_variables_modelo.csv
  - Data/raw/proyecciones/pobproy_inddemo.csv

Salidas:
  - Data/modelo_poblacion/etapa_a/proyeccion_demografica_alcaldia.csv
  - Data/modelo_poblacion/etapa_a/reporte_etapa_a_demografia.md
  - Data/modelo_poblacion/etapa_a/validaciones_etapa_a.csv
  - Data/modelo_poblacion/etapa_a/manifest_etapa_a.json

El script no estima demanda ni modifica las fuentes. Se puede ejecutar desde la
raiz del proyecto o desde notebooks/:
    python notebooks/06_etapa_a_proyeccion_demografica.py

Dependencias: Python 3.12, pandas y numpy.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


ANIO_BASE = 2026
ANIOS_FUENTE = [2020, 2026, 2027, 2029, 2031]
ANIOS_OBJETIVO = [2026, 2027, 2029, 2031]
HORIZONTES = {2026: 0, 2027: 1, 2029: 3, 2031: 5}
VARIABLES = [
    "pob_60_mas",
    "pob_65_mas",
    "edad_med",
    "ind_env_60",
    "ind_env_65",
    "raz_dep",
]
RAW_COLUMNS = {
    "pob_60_mas": "POB_60_MAS",
    "pob_65_mas": "POB_65_MAS",
    "edad_med": "EDAD_MED",
    "ind_env_60": "IND_ENV_60",
    "ind_env_65": "IND_ENV_65",
    "raz_dep": "RAZ_DEP",
}


class ValidationError(RuntimeError):
    """Raised when an input or output validation is not satisfied."""


@dataclass
class Check:
    validacion: str
    resultado: str
    detalle: str


def repo_root() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    if (actual.parent / "Data").exists():
        return actual.parent
    raise FileNotFoundError("No encontre la carpeta Data desde la ubicacion actual.")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def add_check(checks: list[Check], name: str, passed: bool, detail: str) -> None:
    checks.append(Check(name, "PASS" if passed else "FAIL", detail))
    if not passed:
        raise ValidationError(f"{name}: {detail}")


def numeric(series: pd.Series, column_name: str) -> pd.Series:
    converted = pd.to_numeric(series, errors="coerce")
    if converted.isna().any():
        raise ValidationError(
            f"La columna {column_name} contiene valores no numericos o faltantes."
        )
    return converted


def load_and_validate_inputs(
    processed_path: Path, raw_path: Path, checks: list[Check]
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    processed = pd.read_csv(
        processed_path,
        dtype={"cvegeo_mun": "string"},
        encoding="utf-8-sig",
        keep_default_na=False,
    )
    raw = pd.read_csv(raw_path, dtype=str, encoding="utf-8-sig", keep_default_na=False)

    required_processed = {"cvegeo_mun"}
    for variable in VARIABLES:
        required_processed.update(f"{variable}_{anio}" for anio in ANIOS_FUENTE)
    missing_processed = sorted(required_processed.difference(processed.columns))
    add_check(
        checks,
        "columnas_procesadas_requeridas",
        not missing_processed,
        "Todas las columnas centrales estan presentes."
        if not missing_processed
        else f"Faltan: {', '.join(missing_processed)}",
    )

    required_raw = {"CLAVE", "CLAVE_ENT", "NOM_MUN", "ANO", *RAW_COLUMNS.values()}
    missing_raw = sorted(required_raw.difference(raw.columns))
    add_check(
        checks,
        "columnas_raw_requeridas",
        not missing_raw,
        "Todas las columnas centrales de CONAPO estan presentes."
        if not missing_raw
        else f"Faltan: {', '.join(missing_raw)}",
    )

    processed["cvegeo_mun"] = processed["cvegeo_mun"].astype("string")
    add_check(
        checks,
        "claves_procesadas_string_cinco_digitos",
        processed["cvegeo_mun"].str.fullmatch(r"09\d{3}").all(),
        "Las claves procesadas se preservan como texto de cinco digitos con prefijo 09.",
    )
    add_check(
        checks,
        "dieciseis_alcaldias_procesadas",
        len(processed) == 16 and processed["cvegeo_mun"].nunique() == 16,
        f"Filas={len(processed)}, alcaldias_unicas={processed['cvegeo_mun'].nunique()}.",
    )
    add_check(
        checks,
        "cvegeo_mun_unico_procesado",
        not processed["cvegeo_mun"].duplicated().any(),
        "No hay claves geograficas duplicadas en la fuente procesada.",
    )

    raw["CLAVE_ENT"] = raw["CLAVE_ENT"].astype("string").str.zfill(2)
    raw["ANO"] = numeric(raw["ANO"], "ANO").astype(int)
    raw_cdmx = raw.loc[raw["CLAVE_ENT"].eq("09")].copy()
    raw_cdmx["cvegeo_mun"] = (
        numeric(raw_cdmx["CLAVE"], "CLAVE").astype(int).astype("string").str.zfill(5)
    )
    raw_target = raw_cdmx.loc[raw_cdmx["ANO"].isin(ANIOS_FUENTE)].copy()

    add_check(
        checks,
        "raw_conapo_dieciseis_alcaldias",
        raw_target["cvegeo_mun"].nunique() == 16,
        f"Alcaldias raw en anos de validacion={raw_target['cvegeo_mun'].nunique()}.",
    )
    coverage = raw_target.groupby("ANO")["cvegeo_mun"].nunique().to_dict()
    add_check(
        checks,
        "raw_conapo_cobertura_anios",
        coverage == {anio: 16 for anio in ANIOS_FUENTE},
        f"Cobertura por anio={coverage}.",
    )
    add_check(
        checks,
        "raw_conapo_clave_anio_unica",
        not raw_target.duplicated(["cvegeo_mun", "ANO"]).any(),
        "No hay duplicados de alcaldia y anio en la fuente raw.",
    )

    source_numeric_columns = [
        f"{variable}_{anio}" for variable in VARIABLES for anio in ANIOS_FUENTE
    ]
    source_values = processed[source_numeric_columns].replace("", np.nan)
    add_check(
        checks,
        "sin_missing_variables_procesadas",
        not source_values.isna().any().any(),
        f"Celdas faltantes={int(source_values.isna().sum().sum())}.",
    )
    for column in source_numeric_columns:
        processed[column] = numeric(processed[column], column)

    for raw_column in RAW_COLUMNS.values():
        raw_target[raw_column] = numeric(raw_target[raw_column], raw_column)

    raw_name_counts = raw_target.groupby("cvegeo_mun")["NOM_MUN"].nunique()
    add_check(
        checks,
        "nombre_alcaldia_consistente_en_raw",
        raw_name_counts.eq(1).all(),
        "Cada clave conserva un unico nombre municipal en los anos usados.",
    )
    names = (
        raw_target.loc[raw_target["ANO"].eq(ANIO_BASE), ["cvegeo_mun", "NOM_MUN"]]
        .rename(columns={"NOM_MUN": "nom_mun"})
        .sort_values("cvegeo_mun")
    )

    for variable, raw_column in RAW_COLUMNS.items():
        for anio in ANIOS_FUENTE:
            expected = (
                raw_target.loc[raw_target["ANO"].eq(anio), ["cvegeo_mun", raw_column]]
                .rename(columns={raw_column: "raw_value"})
                .sort_values("cvegeo_mun")
                .reset_index(drop=True)
            )
            observed = (
                processed[["cvegeo_mun", f"{variable}_{anio}"]]
                .rename(columns={f"{variable}_{anio}": "processed_value"})
                .sort_values("cvegeo_mun")
                .reset_index(drop=True)
            )
            same_keys = expected["cvegeo_mun"].equals(observed["cvegeo_mun"])
            same_values = same_keys and np.isclose(
                expected["raw_value"].to_numpy(dtype=float),
                observed["processed_value"].to_numpy(dtype=float),
                rtol=0,
                atol=0,
            ).all()
            add_check(
                checks,
                f"raw_vs_procesado_{variable}_{anio}",
                bool(same_values),
                f"Comparacion completa de 16 alcaldias; coincidencias={int(same_values) * 16}/16.",
            )

    for horizonte, anio in ((1, 2027), (3, 2029), (5, 2031)):
        for variable in ("pob_60_mas", "pob_65_mas"):
            expected = processed[f"{variable}_{anio}"] / processed[f"{variable}_{ANIO_BASE}"] - 1
            observed_column = f"crecimiento_{variable.split('_')[1]}_mas_{horizonte}y"
            if observed_column in processed.columns:
                observed = numeric(processed[observed_column], observed_column)
                add_check(
                    checks,
                    f"crecimiento_preexistente_{observed_column}",
                    np.isclose(expected, observed, rtol=0, atol=1e-12).all(),
                    "El crecimiento preexistente coincide con el cociente respecto de 2026.",
                )

    return processed.sort_values("cvegeo_mun").reset_index(drop=True), names, raw_target


def build_long_table(processed: pd.DataFrame, names: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    names_by_code = names.set_index("cvegeo_mun")["nom_mun"].to_dict()
    for _, source in processed.iterrows():
        code = str(source["cvegeo_mun"])
        base_60 = float(source[f"pob_60_mas_{ANIO_BASE}"])
        base_65 = float(source[f"pob_65_mas_{ANIO_BASE}"])
        for anio in ANIOS_OBJETIVO:
            pob_60 = float(source[f"pob_60_mas_{anio}"])
            pob_65 = float(source[f"pob_65_mas_{anio}"])
            rows.append(
                {
                    "cvegeo_mun": code,
                    "nom_mun": names_by_code[code],
                    "anio_base": ANIO_BASE,
                    "anio_objetivo": anio,
                    "horizonte_anios": HORIZONTES[anio],
                    "pob_60_mas": pob_60,
                    "pob_65_mas": pob_65,
                    "pob_60_64": pob_60 - pob_65,
                    "edad_med": float(source[f"edad_med_{anio}"]),
                    "ind_env_60": float(source[f"ind_env_60_{anio}"]),
                    "ind_env_65": float(source[f"ind_env_65_{anio}"]),
                    "raz_dep": float(source[f"raz_dep_{anio}"]),
                    "delta_abs_60_mas": pob_60 - base_60,
                    "growth_60_mas": pob_60 / base_60 - 1,
                    "delta_abs_65_mas": pob_65 - base_65,
                    "growth_65_mas": pob_65 / base_65 - 1,
                }
            )
    return pd.DataFrame(rows).sort_values(["cvegeo_mun", "anio_objetivo"]).reset_index(drop=True)


def validate_output(table: pd.DataFrame, checks: list[Check]) -> None:
    add_check(checks, "salida_64_filas", len(table) == 64, f"Filas={len(table)}.")
    add_check(
        checks,
        "salida_16_alcaldias",
        table["cvegeo_mun"].nunique() == 16,
        f"Alcaldias_unicas={table['cvegeo_mun'].nunique()}.",
    )
    counts = table.groupby("cvegeo_mun").size()
    add_check(
        checks,
        "salida_cuatro_observaciones_por_alcaldia",
        counts.eq(4).all(),
        f"Minimo={int(counts.min())}, maximo={int(counts.max())}.",
    )
    add_check(
        checks,
        "salida_anios_objetivo_validos",
        set(table["anio_objetivo"]) == set(ANIOS_OBJETIVO),
        f"Anios={sorted(table['anio_objetivo'].unique())}.",
    )
    add_check(
        checks,
        "salida_horizontes_validos",
        set(table["horizonte_anios"]) == set(HORIZONTES.values()),
        f"Horizontes={sorted(table['horizonte_anios'].unique())}.",
    )
    add_check(
        checks,
        "salida_clave_anio_unica",
        not table.duplicated(["cvegeo_mun", "anio_objetivo"]).any(),
        "No hay duplicados de alcaldia y anio objetivo.",
    )
    population_columns = ["pob_60_mas", "pob_65_mas", "pob_60_64"]
    add_check(
        checks,
        "salida_poblaciones_no_negativas",
        (table[population_columns] >= 0).all().all(),
        "Todas las poblaciones son no negativas.",
    )
    add_check(
        checks,
        "salida_65_menor_igual_60",
        (table["pob_65_mas"] <= table["pob_60_mas"]).all(),
        "pob_65_mas no supera pob_60_mas.",
    )
    add_check(
        checks,
        "salida_60_64_formula",
        np.isclose(
            table["pob_60_64"], table["pob_60_mas"] - table["pob_65_mas"], rtol=0, atol=0
        ).all(),
        "pob_60_64 coincide exactamente con pob_60_mas menos pob_65_mas.",
    )
    numeric_columns = table.select_dtypes(include="number").columns
    add_check(
        checks,
        "salida_sin_infinitos",
        np.isfinite(table[numeric_columns].to_numpy(dtype=float)).all(),
        "No hay infinitos ni NaN numericos.",
    )
    base = table.loc[table["anio_objetivo"].eq(ANIO_BASE)].set_index("cvegeo_mun")
    merged = table.join(
        base[["pob_60_mas", "pob_65_mas"]],
        on="cvegeo_mun",
        rsuffix="_base",
    )
    expected_growth_60 = merged["pob_60_mas"] / merged["pob_60_mas_base"] - 1
    expected_growth_65 = merged["pob_65_mas"] / merged["pob_65_mas_base"] - 1
    add_check(
        checks,
        "salida_delta_y_growth_60_correctos",
        np.isclose(
            merged["delta_abs_60_mas"], merged["pob_60_mas"] - merged["pob_60_mas_base"], rtol=0, atol=0
        ).all()
        and np.isclose(merged["growth_60_mas"], expected_growth_60, rtol=0, atol=1e-12).all(),
        "Delta y crecimiento de 60+ coinciden con la base 2026.",
    )
    add_check(
        checks,
        "salida_delta_y_growth_65_correctos",
        np.isclose(
            merged["delta_abs_65_mas"], merged["pob_65_mas"] - merged["pob_65_mas_base"], rtol=0, atol=0
        ).all()
        and np.isclose(merged["growth_65_mas"], expected_growth_65, rtol=0, atol=1e-12).all(),
        "Delta y crecimiento de 65+ coinciden con la base 2026.",
    )
    base_rows = table["anio_objetivo"].eq(ANIO_BASE)
    add_check(
        checks,
        "salida_2026_delta_growth_cero",
        (table.loc[base_rows, ["delta_abs_60_mas", "growth_60_mas", "delta_abs_65_mas", "growth_65_mas"]] == 0).all().all(),
        "Las variaciones de 2026 son cero.",
    )
    add_check(
        checks,
        "salida_solo_capa_demografica",
        not any(
            forbidden in column.lower()
            for column in table.columns
            for forbidden in ("demanda", "score", "oportunidad", "oferta", "brecha", "discapacidad")
        ),
        "La salida no incorpora variables fuera del alcance de la Etapa A.",
    )


def format_top(table: pd.DataFrame, column: str, anio: int) -> str:
    top = (
        table.loc[table["anio_objetivo"].eq(anio), ["nom_mun", column]]
        .sort_values(column, ascending=False)
        .head(3)
    )
    values = []
    for _, row in top.iterrows():
        value = float(row[column])
        shown = f"{value:,.0f}" if "delta" in column else f"{value:.2%}"
        values.append(f"{row['nom_mun']} ({shown})")
    return ", ".join(values)


def build_report(table: pd.DataFrame, checks: list[Check]) -> str:
    evolution = (
        table.groupby("anio_objetivo", as_index=False)
        .agg(
            poblacion_60_mas=("pob_60_mas", "sum"),
            poblacion_65_mas=("pob_65_mas", "sum"),
            edad_media_promedio=("edad_med", "mean"),
            ind_env_60_promedio=("ind_env_60", "mean"),
            ind_env_65_promedio=("ind_env_65", "mean"),
            raz_dep_promedio=("raz_dep", "mean"),
        )
        .sort_values("anio_objetivo")
    )
    evolution_lines = [
        "| Año | Población 60+ | Población 65+ | Edad media promedio simple | Índice envejecimiento 60+ promedio simple | Índice envejecimiento 65+ promedio simple | Razón dependencia promedio simple |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for _, row in evolution.iterrows():
        evolution_lines.append(
            "| {0:.0f} | {1:,.0f} | {2:,.0f} | {3:.3f} | {4:.3f} | {5:.3f} | {6:.3f} |".format(
                row["anio_objetivo"],
                row["poblacion_60_mas"],
                row["poblacion_65_mas"],
                row["edad_media_promedio"],
                row["ind_env_60_promedio"],
                row["ind_env_65_promedio"],
                row["raz_dep_promedio"],
            )
        )

    horizon_lines = []
    for anio in [2027, 2029, 2031]:
        horizon_lines.extend(
            [
                f"### {ANIO_BASE} → {anio} ({HORIZONTES[anio]} año(s))",
                f"- Mayor aumento absoluto de 65+: {format_top(table, 'delta_abs_65_mas', anio)}.",
                f"- Mayor aumento relativo de 65+: {format_top(table, 'growth_65_mas', anio)}.",
                f"- Mayor aumento absoluto de 60+: {format_top(table, 'delta_abs_60_mas', anio)}.",
                f"- Mayor aumento relativo de 60+: {format_top(table, 'growth_60_mas', anio)}.",
                "",
            ]
        )

    return "\n".join(
        [
            "# Reporte — Etapa A: proyección demográfica por alcaldía",
            "",
            "## Alcance",
            "Esta salida describe únicamente el escenario demográfico futuro de población adulta mayor por alcaldía. No estima demanda, utilización, oferta, brechas, puntajes, probabilidades ni intervalos de confianza.",
            "",
            "## Fuentes y unidad geográfica",
            "- Fuente operativa: `Data/processed/proyecciones/proyecciones_alcaldia_variables_modelo.csv`.",
            "- Validación: `Data/raw/proyecciones/pobproy_inddemo.csv`, filtrada a entidad 09 y a los años requeridos.",
            "- Unidad geográfica: 16 alcaldías de Ciudad de México, identificadas por `cvegeo_mun` como texto de cinco dígitos con ceros a la izquierda.",
            "- Años: 2026 (base), 2027 (1 año), 2029 (3 años) y 2031 (5 años).",
            "",
            "## Variables",
            "La tabla conserva, sin redefinir, los indicadores publicados en la fuente: `POB_60_MAS`, `POB_65_MAS`, `EDAD_MED`, `IND_ENV_60`, `IND_ENV_65` y `RAZ_DEP`, serializados en minúsculas en la salida. No se encontró en el workspace un diccionario específico de esta extracción de proyecciones que amplíe sus definiciones oficiales; por ello se preservan los nombres y valores de la fuente sin interpretar o reconstruir indicadores.",
            "",
            "## Transformaciones observables",
            "- Se validó la equivalencia completa de las seis variables para 2020, 2026, 2027, 2029 y 2031 entre la fuente raw y la procesada: 16 alcaldías por variable y año.",
            "- Se transformó la tabla ancha a una fila por alcaldía y año objetivo.",
            "- `pob_60_64 = pob_60_mas - pob_65_mas`. Es una señal explicativa aproximada de población de 60 a 64 años; las proyecciones de 65+ se toman directamente de CONAPO.",
            "- `delta_abs_60_mas = pob_60_mas_objetivo - pob_60_mas_2026`; `growth_60_mas = pob_60_mas_objetivo / pob_60_mas_2026 - 1`.",
            "- `delta_abs_65_mas = pob_65_mas_objetivo - pob_65_mas_2026`; `growth_65_mas = pob_65_mas_objetivo / pob_65_mas_2026 - 1`.",
            "- Los crecimientos se almacenan como proporciones, no multiplicados por 100. Para 2026, deltas y crecimientos son cero.",
            "",
            "## Validaciones",
            f"Se ejecutaron {len(checks)} validaciones automáticas y todas aprobaron. Incluyen cobertura, unicidad, faltantes, equivalencia raw/procesado, poblaciones no negativas, consistencia 65+ ≤ 60+, fórmula 60–64, infinitos y cálculos respecto de 2026.",
            "",
            "## Evolución agregada",
            "Las sumas corresponden a las 16 alcaldías. Los otros indicadores son promedios simples entre alcaldías y se presentan descriptivamente, sin reinterpretar su definición oficial.",
            *evolution_lines,
            "",
            "## Principales cambios demográficos",
            *horizon_lines,
            "## Supuesto demográfico",
            "Las proyecciones de población de CONAPO constituyen el escenario demográfico central del modelo. En esta etapa se toman como dadas y no se reestiman tasas de fecundidad, mortalidad o migración. La incertidumbre final de demanda se incorporará en etapas posteriores y no se inventa un intervalo de confianza demográfico que la fuente disponible no proporcione.",
            "",
            "## Limitaciones",
            "- Esta etapa no interpreta los cambios demográficos como demanda de cuidados.",
            "- La fuente operativa no incluye en el workspace un diccionario específico para expandir las definiciones de sus siglas.",
            "- El análisis se limita al nivel alcaldía; no produce resultados AGEB ni downscaling.",
        ]
    ) + "\n"


def main() -> None:
    root = repo_root()
    processed_path = root / "Data" / "processed" / "proyecciones" / "proyecciones_alcaldia_variables_modelo.csv"
    raw_path = root / "Data" / "raw" / "proyecciones" / "pobproy_inddemo.csv"
    output_dir = root / "Data" / "modelo_poblacion" / "etapa_a"
    output_csv = output_dir / "proyeccion_demografica_alcaldia.csv"
    validation_csv = output_dir / "validaciones_etapa_a.csv"
    report_path = output_dir / "reporte_etapa_a_demografia.md"
    manifest_path = output_dir / "manifest_etapa_a.json"

    if not processed_path.exists() or not raw_path.exists():
        raise FileNotFoundError("No se encontraron las dos fuentes autorizadas de proyecciones.")

    hashes_before = {str(path.relative_to(root)): sha256(path) for path in [processed_path, raw_path]}
    checks: list[Check] = []
    processed, names, _ = load_and_validate_inputs(processed_path, raw_path, checks)
    long_table = build_long_table(processed, names)
    validate_output(long_table, checks)

    output_dir.mkdir(parents=True, exist_ok=True)
    long_table.to_csv(output_csv, index=False, encoding="utf-8-sig")
    pd.DataFrame([check.__dict__ for check in checks]).to_csv(
        validation_csv, index=False, encoding="utf-8-sig"
    )
    report_path.write_text(build_report(long_table, checks), encoding="utf-8")

    hashes_after = {str(path.relative_to(root)): sha256(path) for path in [processed_path, raw_path]}
    if hashes_before != hashes_after:
        raise ValidationError("Una fuente autorizada cambio durante la ejecucion.")

    manifest = {
        "etapa": "A",
        "titulo": "Proyeccion demografica por alcaldia",
        "anio_base": ANIO_BASE,
        "anios_objetivo": ANIOS_OBJETIVO,
        "horizontes_anios": HORIZONTES,
        "unidad_geografica": "Alcaldia de Ciudad de Mexico",
        "filas_salida": int(len(long_table)),
        "alcaldias": int(long_table["cvegeo_mun"].nunique()),
        "variables": list(long_table.columns),
        "fuentes": [
            {
                "ruta": str(processed_path.relative_to(root)).replace("\\", "/"),
                "rol": "fuente_operativa",
                "sha256_antes": hashes_before[str(processed_path.relative_to(root))],
                "sha256_despues": hashes_after[str(processed_path.relative_to(root))],
            },
            {
                "ruta": str(raw_path.relative_to(root)).replace("\\", "/"),
                "rol": "validacion",
                "sha256_antes": hashes_before[str(raw_path.relative_to(root))],
                "sha256_despues": hashes_after[str(raw_path.relative_to(root))],
            },
        ],
        "fuentes_intactas_durante_ejecucion": hashes_before == hashes_after,
        "validaciones": {"total": len(checks), "fallidas": 0},
        "transformaciones": [
            "Conversión de formato ancho a longitudinal.",
            "pob_60_64 = pob_60_mas - pob_65_mas.",
            "Deltas y crecimientos calculados respecto de 2026.",
        ],
        "dependencias_python": {"python": sys.version.split()[0], "pandas": pd.__version__, "numpy": np.__version__},
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Tabla principal: {output_csv}")
    print(f"Filas: {len(long_table)}")
    print(f"Alcaldias: {long_table['cvegeo_mun'].nunique()}")
    print(f"Validaciones aprobadas: {len(checks)}")
    print("Fuentes originales intactas: si")


if __name__ == "__main__":
    main()

