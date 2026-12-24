"""ETAPA J.1.1 -- diagnóstico final de cobertura espacial por supresión censal.

Diagnóstico de solo lectura sobre la capa AGEB validada y la salida J.1.
No imputa P_60YMAS, no altera pesos ni recalcula necesidades.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
AGEB = ROOT / "Data/processed/censo_poblacional/cdmx_ageb_censo2020_validado.parquet"
J1 = ROOT / "Data/modelo_poblacion/etapa_j_1/territorializacion_ageb_servicio_anio.csv"
J1_COVERAGE = ROOT / "Data/modelo_poblacion/etapa_j_1/cobertura_espacial_ageb.csv"
OUT = ROOT / "Data/modelo_poblacion/etapa_j_1_1"
TOL = 1e-12


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(frame: pd.DataFrame, name: str) -> Path:
    path = OUT / name
    frame.to_csv(path, index=False, encoding="utf-8")
    return path


def append_check(rows: list[dict[str, object]], validation: str, value: object,
                 expected: object, condition: bool, detail: str) -> None:
    rows.append({
        "validacion": validation, "valor": value, "esperado": expected,
        "estado": "PASS" if condition else "FAIL", "detalle": detail,
    })


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    required = (AGEB, J1, J1_COVERAGE)
    for path in required:
        if not path.exists():
            raise FileNotFoundError(f"Falta insumo requerido: {path}")
    hashes_before = {path: sha256(path) for path in required}

    ageb = pd.read_parquet(AGEB)
    j1 = pd.read_csv(J1, dtype={"cvegeo": "string", "cve_alcaldia": "string"})
    j1_coverage = pd.read_csv(J1_COVERAGE, dtype={"cve_alcaldia": "string"})
    required_columns = {"cvegeo", "cve_ent", "cve_mun", "nom_mun", "pobtot", "p_60ymas", "pob65_mas", "p_60a64", "p_60ymas_f", "p_60ymas_m"}
    if missing := required_columns.difference(ageb.columns):
        raise ValueError(f"Faltan columnas de la capa validada: {sorted(missing)}")

    base = ageb[[
        "cvegeo", "cve_ent", "cve_mun", "nom_mun", "pobtot", "p_60ymas", "pob65_mas", "p_60a64", "p_60ymas_f", "p_60ymas_m",
    ]].copy()
    base["cve_alcaldia"] = base.cve_ent.astype("string") + base.cve_mun.astype("string")
    base = base.rename(columns={
        "nom_mun": "alcaldia", "pobtot": "POBTOT", "p_60ymas": "P_60YMAS",
        "pob65_mas": "POB65_MAS", "p_60a64": "P_60A64",
        "p_60ymas_f": "P_60YMAS_F", "p_60ymas_m": "P_60YMAS_M",
    })
    base["ageb_dato_60plus_disponible"] = base.P_60YMAS.notna()
    base["mostrar_ageb_como_indeterminada"] = base.P_60YMAS.isna()
    base["tooltip_cobertura"] = np.where(
        base.mostrar_ageb_como_indeterminada,
        "Información de población 60+ suprimida en el Censo 2020. No se asignó una estimación territorial específica a esta AGEB.",
        "Información de población 60+ disponible en el Censo 2020.",
    )

    suppressed = base.loc[base.P_60YMAS.isna()].copy()
    suppressed["nota"] = "P_60YMAS suprimida: no se infiere ni imputa población 60+."
    suppressed = suppressed[[
        "cvegeo", "cve_alcaldia", "alcaldia", "POBTOT", "P_60YMAS", "POB65_MAS", "P_60A64", "P_60YMAS_F", "P_60YMAS_M", "nota",
    ]].sort_values(["cve_alcaldia", "cvegeo"])
    write_csv(suppressed, "diagnostico_supresion_ageb.csv")

    coverage = base.groupby(["cve_alcaldia", "alcaldia"], as_index=False).agg(
        n_ageb_total=("cvegeo", "size"),
        n_ageb_suprimidas=("P_60YMAS", lambda s: int(s.isna().sum())),
        pobtot_ageb_suprimidas=("POBTOT", lambda s: s.loc[s.index.intersection(base.index[base.P_60YMAS.isna()])].sum()),
        pobtot_alcaldia=("POBTOT", "sum"),
    )
    # La agregación explícita evita cualquier uso de POBTOT como sustituto de P60+.
    suppressed_pobtot = base.loc[base.P_60YMAS.isna()].groupby("cve_alcaldia", as_index=False)["POBTOT"].sum().rename(columns={"POBTOT": "pobtot_ageb_suprimidas"})
    coverage = coverage.drop(columns="pobtot_ageb_suprimidas").merge(suppressed_pobtot, on="cve_alcaldia", how="left")
    coverage["pobtot_ageb_suprimidas"] = coverage.pobtot_ageb_suprimidas.fillna(0).astype("Int64")
    coverage["pct_ageb_suprimidas"] = coverage.n_ageb_suprimidas / coverage.n_ageb_total
    coverage["pct_pobtot_en_ageb_suprimidas"] = coverage.pobtot_ageb_suprimidas / coverage.pobtot_alcaldia
    coverage["cobertura_espacial_estado"] = "COMPLETA"
    low_incomplete = coverage.n_ageb_suprimidas.eq(1) & coverage.pct_pobtot_en_ageb_suprimidas.lt(0.01)
    coverage.loc[coverage.n_ageb_suprimidas.gt(0) & low_incomplete, "cobertura_espacial_estado"] = "INCOMPLETA_BAJA"
    coverage.loc[coverage.n_ageb_suprimidas.gt(0) & ~low_incomplete, "cobertura_espacial_estado"] = "INCOMPLETA_RELEVANTE"
    coverage["regla_descriptiva"] = (
        "COMPLETA: 0 AGEB suprimidas. INCOMPLETA_BAJA: 1 AGEB suprimida y <1% de POBTOT en AGEB suprimidas. "
        "INCOMPLETA_RELEVANTE: cualquier otro caso con supresión. Clasificación descriptiva, no inferencia estadística."
    )
    coverage["aclaracion_pct_pobtot"] = (
        "No es porcentaje de población 60+ suprimida; sólo describe el tamaño territorial-demográfico de las AGEB afectadas."
    )
    coverage = coverage.sort_values("cve_alcaldia")
    write_csv(coverage, "cobertura_espacial_alcaldia.csv")

    ui = base[[
        "cvegeo", "cve_alcaldia", "alcaldia", "ageb_dato_60plus_disponible", "mostrar_ageb_como_indeterminada", "tooltip_cobertura",
    ]].sort_values("cvegeo")
    write_csv(ui, "campos_ui_cobertura_ageb.csv")

    # Comprobación de que la marca de supresión de J.1 coincide con la fuente
    # y de que sus pesos/necesidades continúan sin valor, no en cero.
    j1_suppressed = j1.loc[j1.peso_estado.eq("INDETERMINADO_SUPRESION")]
    grouped_j1 = j1.groupby(["cvegeo", "peso_estado"], as_index=False).agg(
        peso_p60=("peso_p60", "first"),
        central=("necesidad_ageb_central", "first"),
        low=("necesidad_ageb_low", "first"),
        high=("necesidad_ageb_high", "first"),
    )
    checks: list[dict[str, object]] = []
    append_check(checks, "ageb_base_n", len(base), 2433, len(base) == 2433, "Universo validado de AGEB urbanas.")
    append_check(checks, "alcaldias_n", base.cve_alcaldia.nunique(), 16, base.cve_alcaldia.nunique() == 16, "Universo de alcaldías.")
    append_check(checks, "cvegeo_unica", int(base.cvegeo.duplicated().sum()), 0, not base.cvegeo.duplicated().any(), "Clave AGEB única.")
    append_check(checks, "ageb_p60_suprimida_n", len(suppressed), 17, len(suppressed) == 17, "Supresiones P_60YMAS preservadas.")
    append_check(checks, "j1_supresiones_coinciden", j1_suppressed.cvegeo.nunique(), len(suppressed), set(j1_suppressed.cvegeo.unique()) == set(suppressed.cvegeo), "J.1 conserva exactamente las AGEB suprimidas de la capa validada.")
    append_check(checks, "j1_supresiones_sin_peso", int(j1_suppressed.peso_p60.notna().sum()), 0, j1_suppressed.peso_p60.isna().all(), "No se asigna peso cero ni observado a una supresión.")
    suppressed_needs = j1_suppressed[["necesidad_ageb_central", "necesidad_ageb_low", "necesidad_ageb_high"]]
    append_check(checks, "j1_supresiones_sin_necesidad", int(suppressed_needs.notna().sum().sum()), 0, suppressed_needs.isna().all().all(), "No se asigna necesidad a AGEB indeterminada.")
    append_check(checks, "campos_ui_indeterminados", int(ui.mostrar_ageb_como_indeterminada.sum()), 17, int(ui.mostrar_ageb_como_indeterminada.sum()) == 17, "La UI no debe mostrar cero en AGEB suprimidas.")
    append_check(checks, "regla_cobertura_completa", int(coverage.cobertura_espacial_estado.eq("COMPLETA").sum()), 5, int(coverage.cobertura_espacial_estado.eq("COMPLETA").sum()) == 5, "Alcaldías sin supresión P60+.")
    append_check(checks, "cobertura_j1_consistente", float(coverage.n_ageb_suprimidas.sum()), float(j1_coverage.n_ageb_indeterminadas_supresion.sum()), coverage.n_ageb_suprimidas.sum() == j1_coverage.n_ageb_indeterminadas_supresion.sum(), "Conteo de supresiones coincide con cobertura J.1.")
    for path in required:
        append_check(checks, f"hash_intacto::{path.name}", sha256(path), hashes_before[path], sha256(path) == hashes_before[path], "Hash antes/después; archivo leído sin modificar.")
    validation_frame = pd.DataFrame(checks)
    write_csv(validation_frame, "validaciones_etapa_j_1_1.csv")
    if not validation_frame.estado.eq("PASS").all():
        raise RuntimeError("Falló una validación J.1.1; revisar antes de usar los resultados.")

    state_counts = coverage.cobertura_espacial_estado.value_counts().to_dict()
    incomplete_names = coverage.loc[coverage.n_ageb_suprimidas.gt(0), "alcaldia"].tolist()
    report = f"""# ETAPA J.1.1 — Diagnóstico final de cobertura espacial por supresión censal

## Resultado

La capa validada conserva {len(suppressed)} AGEB con `P_60YMAS` suprimida. No se estimó ni imputó la población 60+ de esas AGEB. Las alcaldías afectadas son: {', '.join(incomplete_names)}.

## Regla descriptiva de cobertura

- `COMPLETA`: no hay AGEB con P60+ suprimida.
- `INCOMPLETA_BAJA`: una AGEB suprimida y menos de 1% de la `POBTOT` municipal se sitúa en la AGEB afectada.
- `INCOMPLETA_RELEVANTE`: cualquier otro caso con supresión.

La regla usa cantidad de AGEB y proporción de `POBTOT` afectada como contexto territorial-demográfico. No es una inferencia estadística ni estima el porcentaje de población 60+ suprimida. Resultado: {state_counts}.

## Efecto sobre J.1

En J.1, los pesos de las AGEB observadas se normalizan para sumar uno dentro de cada alcaldía. Así, la predicción municipal se conserva exactamente. Sin embargo, la concentración espacial dentro de una alcaldía con supresión debe interpretarse con cautela: las AGEB suprimidas no reciben cero, peso ni estimación territorial específica.

## UI futura

`campos_ui_cobertura_ageb.csv` proporciona banderas y texto para mostrar una AGEB suprimida como indeterminada. El tooltip requerido dice: “Información de población 60+ suprimida en el Censo 2020. No se asignó una estimación territorial específica a esta AGEB.”

## Restricciones preservadas

No se modificaron pesos J.1, totales de necesidad, territorialización, modelo alcaldía, API ni frontend. `POBTOT` se usó sólo para describir el tamaño de las AGEB afectadas y nunca como proxy para estimar población 60+.
"""
    (OUT / "reporte_etapa_j_1_1.md").write_text(report, encoding="utf-8")
    print(f"ETAPA J.1.1 completada: {OUT}")


if __name__ == "__main__":
    main()

