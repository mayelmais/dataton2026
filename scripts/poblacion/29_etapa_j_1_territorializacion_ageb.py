"""ETAPA J.1 -- localización territorial estimada alcaldía → AGEB.

Distribuye exclusivamente los totales ya aprobados de I.1 mediante P60+ del
Censo 2020 validado. No recalcula el modelo alcaldía, no imputa supresiones y
no produce una predicción independiente por AGEB.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
I1 = ROOT / "Data/modelo_poblacion/etapa_i_1/indicadores_finales_servicio_alcaldia.csv"
AGEB = ROOT / "Data/processed/censo_poblacional/cdmx_ageb_censo2020_validado.parquet"
J0_COVERAGE = ROOT / "Data/modelo_poblacion/etapa_j_0/auditoria_cobertura_ageb.csv"
J0_ALTERNATIVES = ROOT / "Data/modelo_poblacion/etapa_j_0/alternativas_pesos_territorializacion.csv"
OUT = ROOT / "Data/modelo_poblacion/etapa_j_1"
SERVICES = ("RESIDENCIAL", "PERSONAL_ENFERMERIA", "DIA_COMUNITARIO")
YEARS = (2026, 2027, 2029, 2031)
TOL = 1e-9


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


def check_frame(validations: list[dict[str, object]], name: str, value: object,
                expected: object, condition: bool, detail: str) -> None:
    validations.append({
        "validacion": name, "valor": value, "esperado": expected,
        "estado": "PASS" if condition else "FAIL", "detalle": detail,
    })


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    required = (I1, AGEB, J0_COVERAGE, J0_ALTERNATIVES)
    for source in required:
        if not source.exists():
            raise FileNotFoundError(f"Falta insumo autorizado: {source}")
    input_hashes_before = {str(source.relative_to(ROOT)): sha256(source) for source in required}

    totals = pd.read_csv(I1, dtype={"cve_alcaldia": "string"})
    ageb_source = pd.read_parquet(AGEB)
    # Se leen los productos J.0 para comprobar la trazabilidad de la decisión,
    # sin reconstruir los insumos desde la fuente cruda.
    j0_coverage = pd.read_csv(J0_COVERAGE, dtype={"cve_mun": "string"})
    j0_alternatives = pd.read_csv(J0_ALTERNATIVES)

    needed_ageb = {"cvegeo", "cve_ent", "cve_mun", "nom_mun", "pobtot", "p_60ymas"}
    if missing := needed_ageb.difference(ageb_source.columns):
        raise ValueError(f"Faltan columnas en capa AGEB validada: {sorted(missing)}")
    needed_totals = {"cve_alcaldia", "alcaldia", "servicio", "anio", "necesidad_central", "necesidad_low", "necesidad_high"}
    if missing := needed_totals.difference(totals.columns):
        raise ValueError(f"Faltan columnas en I.1: {sorted(missing)}")
    if not set(SERVICES).issubset(totals.servicio.unique()):
        raise ValueError("I.1 no contiene los tres servicios aprobados.")
    if not set(YEARS).issubset(set(totals.anio.unique())):
        raise ValueError("I.1 no contiene los cuatro años aprobados.")
    recommended = j0_alternatives.query("metodo == 'A_P60PLUS_PURO' and clasificacion == 'RECOMENDADA'")
    if recommended.servicio.nunique() != len(SERVICES):
        raise ValueError("J.0 no confirma P60+ puro como método recomendado para los tres servicios.")

    base = ageb_source[["cvegeo", "cve_ent", "cve_mun", "nom_mun", "pobtot", "p_60ymas"]].copy()
    base["cve_alcaldia"] = base["cve_ent"].astype("string") + base["cve_mun"].astype("string")
    base = base.rename(columns={"nom_mun": "alcaldia", "p_60ymas": "P_60YMAS", "pobtot": "POBTOT"})
    base["peso_estado"] = np.where(base["P_60YMAS"].isna(), "INDETERMINADO_SUPRESION", "OBSERVADO")
    denominator = base.groupby("cve_alcaldia", dropna=False)["P_60YMAS"].transform("sum")
    base["peso_p60"] = base["P_60YMAS"] / denominator
    # Impedir explícitamente que un NA pueda convertirse en 0 mediante alguna operación posterior.
    base.loc[base["P_60YMAS"].isna(), "peso_p60"] = pd.NA
    base["share_60plus_ageb"] = base["P_60YMAS"] / base["POBTOT"]
    base.loc[base["POBTOT"].isna() | base["POBTOT"].eq(0), "share_60plus_ageb"] = pd.NA
    incomplete = base.groupby("cve_alcaldia")["P_60YMAS"].transform(lambda value: value.isna().any())
    base["flag_cobertura_espacial_incompleta"] = incomplete.astype(bool)

    # I.1 contiene 16 × 3 × 4 totales. El cross join no altera ninguno de ellos.
    totals = totals.loc[
        totals.servicio.isin(SERVICES) & totals.anio.isin(YEARS),
        ["cve_alcaldia", "alcaldia", "servicio", "anio", "necesidad_central", "necesidad_low", "necesidad_high"],
    ].copy()
    totals["cve_alcaldia"] = totals["cve_alcaldia"].astype("string")
    spatial = base.merge(
        totals.drop(columns="alcaldia"), on="cve_alcaldia", how="inner", validate="many_to_many"
    )
    expected_rows = len(base) * len(SERVICES) * len(YEARS)
    if len(spatial) != expected_rows:
        raise ValueError(f"El cruce base × I.1 produjo {len(spatial)} filas, se esperaban {expected_rows}.")
    for scenario in ("central", "low", "high"):
        spatial[f"necesidad_ageb_{scenario}"] = spatial[f"necesidad_{scenario}"] * spatial["peso_p60"]
    spatial["share_necesidad_dentro_alcaldia"] = spatial["necesidad_ageb_central"] / spatial["necesidad_central"]
    # Una necesidad alcaldía se proyecta positiva en los insumos; conservar NA si alguna vez no lo fuera.
    spatial.loc[spatial["necesidad_central"].eq(0), "share_necesidad_dentro_alcaldia"] = pd.NA
    spatial["metodo_territorializacion"] = "P60PLUS_CENSO2020"
    spatial["presion_residencial_ageb"] = "NO_APLICA"
    spatial["etiqueta_resultado"] = "localización territorial estimada de la necesidad"

    column_order = [
        "cvegeo", "cve_alcaldia", "alcaldia", "servicio", "anio", "P_60YMAS", "POBTOT",
        "share_60plus_ageb", "peso_p60", "peso_estado", "necesidad_ageb_central",
        "necesidad_ageb_low", "necesidad_ageb_high", "share_necesidad_dentro_alcaldia",
        "flag_cobertura_espacial_incompleta", "metodo_territorializacion", "presion_residencial_ageb",
        "etiqueta_resultado",
    ]
    spatial = spatial[column_order].sort_values(["cvegeo", "servicio", "anio"]).reset_index(drop=True)
    write_csv(spatial, "territorializacion_ageb_servicio_anio.csv")

    # Sensibilidad por edad no se calcula: los insumos autorizados carecen de la
    # distribución de necesidad por edad y servicio; P60A64/POB65_MAS por sí
    # solos no definen una tasa relativa válida. Se deja trazabilidad explícita.
    sensitivity = pd.DataFrame([
        {
            "servicio": service, "anio": year,
            "peso_sensibilidad_edad": pd.NA,
            "necesidad_ageb_sensibilidad": pd.NA,
            "estado_sensibilidad": "NO_DISPONIBLE_CON_INPUTS_AUTORIZADOS",
            "motivo": "I.1 tiene totales alcaldía, pero no necesidad o tasas relativas por edad y servicio. J.0 aporta conteos 60-64 y 65+, insuficientes para derivar pesos sin importar fuentes no autorizadas.",
        }
        for service in SERVICES for year in YEARS
    ])
    write_csv(sensitivity, "sensibilidad_territorializacion_edad.csv")

    coverage = base.groupby(["cve_alcaldia", "alcaldia"], as_index=False).agg(
        n_ageb_base=("cvegeo", "size"),
        n_ageb_observadas_p60=("peso_estado", lambda s: int(s.eq("OBSERVADO").sum())),
        n_ageb_indeterminadas_supresion=("peso_estado", lambda s: int(s.eq("INDETERMINADO_SUPRESION").sum())),
        p60_observado_suma=("P_60YMAS", "sum"),
        suma_peso_observado=("peso_p60", "sum"),
        flag_cobertura_espacial_incompleta=("flag_cobertura_espacial_incompleta", "first"),
    )
    coverage["nota"] = np.where(
        coverage.flag_cobertura_espacial_incompleta,
        "La masa se redistribuye sólo entre AGEB P60+ observadas; la localización intramunicipal es incompleta en AGEB suprimidas.",
        "Cobertura espacial completa para P60+ observado.",
    )
    write_csv(coverage, "cobertura_espacial_ageb.csv")

    # Tabla candidata a mapa: una fila por AGEB y año. Es una vista de las
    # mismas localizaciones, sin presión CAAS y sin crear un score.
    index_cols = [
        "cvegeo", "cve_alcaldia", "alcaldia", "anio", "P_60YMAS", "POBTOT", "share_60plus_ageb",
        "peso_p60", "peso_estado", "flag_cobertura_espacial_incompleta", "metodo_territorializacion",
        "presion_residencial_ageb", "etiqueta_resultado",
    ]
    wide_values = spatial.pivot(index=index_cols, columns="servicio", values="necesidad_ageb_central").reset_index()
    wide_shares = spatial.pivot(index=index_cols, columns="servicio", values="share_necesidad_dentro_alcaldia").reset_index()
    service_map = {"RESIDENCIAL": "residencial", "PERSONAL_ENFERMERIA": "personal", "DIA_COMUNITARIO": "dia"}
    wide_values = wide_values.rename(columns=service_map)
    wide_shares = wide_shares.rename(columns={service: f"share_{label}_dentro_alcaldia" for service, label in service_map.items()})
    wide = wide_values.merge(wide_shares, on=index_cols, how="inner", validate="one_to_one")
    wide = wide.rename(columns={
        "residencial": "residencial_central", "personal": "personal_central", "dia": "dia_central",
    }).sort_values(["cvegeo", "anio"]).reset_index(drop=True)
    write_csv(wide, "territorializacion_ageb_anio_wide.csv")

    # Conservación de masa por escenario. El cálculo se realiza sólo sobre
    # celdas observadas; NA no entra silenciosamente al total.
    grouped = spatial.groupby(["cve_alcaldia", "alcaldia", "servicio", "anio"], as_index=False).agg(
        necesidad_ageb_central=("necesidad_ageb_central", "sum"),
        necesidad_ageb_low=("necesidad_ageb_low", "sum"),
        necesidad_ageb_high=("necesidad_ageb_high", "sum"),
    )
    targets = totals.rename(columns={
        "necesidad_central": "objetivo_central", "necesidad_low": "objetivo_low", "necesidad_high": "objetivo_high",
    })
    mass = grouped.merge(targets, on=["cve_alcaldia", "alcaldia", "servicio", "anio"], validate="one_to_one")
    for scenario in ("central", "low", "high"):
        mass[f"diferencia_{scenario}"] = mass[f"necesidad_ageb_{scenario}"] - mass[f"objetivo_{scenario}"]
    max_mass_error = float(mass[["diferencia_central", "diferencia_low", "diferencia_high"]].abs().to_numpy().max())
    if max_mass_error > TOL:
        raise RuntimeError(f"Falla conservación de masa: error máximo {max_mass_error}")

    aggregate_service = mass.groupby(["servicio", "anio"], as_index=False).agg(
        necesidad_central_ageb=("necesidad_ageb_central", "sum"),
        necesidad_low_ageb=("necesidad_ageb_low", "sum"),
        necesidad_high_ageb=("necesidad_ageb_high", "sum"),
        necesidad_central_alcaldia=("objetivo_central", "sum"),
    )

    validations: list[dict[str, object]] = []
    check_frame(validations, "ageb_base_n", len(base), 2433, len(base) == 2433, "Universo de AGEB urbanas validado en J.0.")
    check_frame(validations, "alcaldias_n", base.cve_alcaldia.nunique(), 16, base.cve_alcaldia.nunique() == 16, "Cobertura de alcaldías en la capa base.")
    check_frame(validations, "cvegeo_unica_base", int(base.cvegeo.duplicated().sum()), 0, not base.cvegeo.duplicated().any(), "No hay AGEB repetidas en la capa base.")
    check_frame(validations, "servicios_n", spatial.servicio.nunique(), 3, spatial.servicio.nunique() == 3, "Tres servicios aprobados.")
    check_frame(validations, "anios_n", spatial.anio.nunique(), 4, spatial.anio.nunique() == 4, "2026, 2027, 2029 y 2031.")
    check_frame(validations, "filas_long", len(spatial), expected_rows, len(spatial) == expected_rows, "AGEB × servicio × año.")
    check_frame(validations, "p60_na_preservado", int(base.P_60YMAS.isna().sum()), 17, int(base.P_60YMAS.isna().sum()) == 17, "Supresiones permanecen NA.")
    suppressed = spatial.peso_estado.eq("INDETERMINADO_SUPRESION")
    check_frame(validations, "supresiones_sin_cero_asignado", int(spatial.loc[suppressed, "peso_p60"].notna().sum()), 0, spatial.loc[suppressed, "peso_p60"].isna().all(), "Una AGEB suprimida no recibe peso ni necesidad asignada.")
    check_frame(validations, "suma_pesos_por_alcaldia", float(coverage.suma_peso_observado.sub(1).abs().max()), f"<= {TOL}", coverage.suma_peso_observado.sub(1).abs().le(TOL).all(), "P60+ observado suma 1 dentro de cada alcaldía.")
    check_frame(validations, "conservacion_masa_central_low_high", max_mass_error, f"<= {TOL}", max_mass_error <= TOL, "Para cada alcaldía × servicio × año.")
    observed = spatial.peso_estado.eq("OBSERVADO")
    min_need = float(spatial.loc[observed, ["necesidad_ageb_central", "necesidad_ageb_low", "necesidad_ageb_high"]].min().min())
    check_frame(validations, "necesidad_ageb_no_negativa", min_need, ">= 0", min_need >= 0, "Valores de AGEB con P60+ observado.")
    check_frame(validations, "presion_caas_no_territorializada", spatial.presion_residencial_ageb.eq("NO_APLICA").sum(), len(spatial), spatial.presion_residencial_ageb.eq("NO_APLICA").all(), "CAAS no se distribuye a AGEB.")
    check_frame(validations, "metodo_principal", spatial.metodo_territorializacion.eq("P60PLUS_CENSO2020").sum(), len(spatial), spatial.metodo_territorializacion.eq("P60PLUS_CENSO2020").all(), "Método transparente aprobado por J.0.")
    for source in required:
        relative = str(source.relative_to(ROOT))
        check_frame(validations, f"hash_intacto::{source.name}", sha256(source), input_hashes_before[relative], sha256(source) == input_hashes_before[relative], "Hash antes/después de J.1.")
    validation_frame = pd.DataFrame(validations)
    write_csv(validation_frame, "validaciones_etapa_j_1.csv")
    if not validation_frame.estado.eq("PASS").all():
        raise RuntimeError("Una o más validaciones J.1 fallaron.")

    incomplete_names = coverage.loc[coverage.flag_cobertura_espacial_incompleta, "alcaldia"].tolist()
    aggregate_headers = aggregate_service.columns.tolist()
    aggregate_markdown = ["| " + " | ".join(aggregate_headers) + " |", "| " + " | ".join(["---"] * len(aggregate_headers)) + " |"]
    for record in aggregate_service.itertuples(index=False, name=None):
        aggregate_markdown.append("| " + " | ".join(str(value) for value in record) + " |")
    report_lines = [
        "# Reporte — ETAPA J.1: territorialización de necesidad alcaldía → AGEB",
        "",
        "## Alcance y resultado",
        "",
        f"Se territorializaron {len(base):,} AGEB urbanas para {len(SERVICES)} servicios y {len(YEARS)} años, generando {len(spatial):,} filas. Los valores son **localización territorial estimada de la necesidad**, no predicciones independientes por AGEB.",
        "",
        "Los valores AGEB no son predicciones independientes. Distribuyen la proyección de la alcaldía según la concentración observada de población 60+ en el Censo 2020.",
        "",
        "La estructura espacial intramunicipal se mantiene fija como supuesto de localización para 2026–2031.",
        "",
        "## Cobertura y supresiones",
        "",
        f"Hay {int(base.P_60YMAS.isna().sum())} AGEB con P60+ suprimida. Se mantienen como `INDETERMINADO_SUPRESION`, sin peso ni necesidad asignada. Las alcaldías con cobertura espacial incompleta son: {', '.join(incomplete_names)}.",
        "",
        "Para cada una de esas alcaldías, el total se distribuye entre las AGEB con P60+ observado. Esto conserva la masa municipal, pero deja incompleta la localización dentro de las AGEB suprimidas; no constituye imputación de su población 60+.",
        "",
        "## Conservación de masa",
        "",
        f"La diferencia absoluta máxima entre la suma AGEB y el total alcaldía, para CENTRAL/LOW/HIGH y cada combinación alcaldía × servicio × año, fue {max_mass_error:.3g} (tolerancia {TOL:g}).",
        "",
        "## Sensibilidad espacial",
        "",
        "No se calculó sensibilidad por edad. Los insumos autorizados I.1 y J.0 contienen totales alcaldía y conteos AGEB 60–64/65+, pero no la estructura de necesidad o tasas relativas por edad y servicio requerida. Importar fuentes adicionales habría incumplido el alcance. El método principal P60+ no fue sustituido.",
        "",
        "## Límites",
        "",
        "No se usaron indicadores generales de discapacidad, vulnerabilidad, DENUE o capacidad CAAS para alterar pesos. La presión residencial permanece `NO_APLICA` a nivel AGEB. No se calcularon accesibilidad, score, semáforo ni mapas, y no se modificó API o frontend.",
        "",
        "## Campos listos para mapa",
        "",
        "La tabla wide contiene una fila por AGEB × año con `residencial_central`, `personal_central`, `dia_central`, los shares de cada servicio, `share_60plus_ageb`, estado de peso, flag de cobertura y el método. Estas capas deben mostrarse separadas de presión residencial municipal.",
        "",
        "## Totales agregados por servicio y año",
        "",
        *aggregate_markdown,
    ]
    (OUT / "reporte_etapa_j_1.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    output_paths = [path for path in OUT.iterdir() if path.is_file() and path.name != "manifest_etapa_j_1.json"]
    manifest = {
        "etapa": "J.1",
        "titulo": "Localización territorial estimada de necesidad alcaldía → AGEB",
        "metodo_principal": "P60PLUS_CENSO2020",
        "universe": {"ageb_urbanas": int(len(base)), "alcaldias": int(base.cve_alcaldia.nunique()), "servicios": list(SERVICES), "anios": list(YEARS)},
        "tratamiento_supresion": "P_60YMAS=NA conserva INDETERMINADO_SUPRESION; no recibe cero, peso ni necesidad.",
        "sensibilidad_edad": "NO_DISPONIBLE_CON_INPUTS_AUTORIZADOS",
        "restricciones": [
            "No se recalculan modelos ni totales alcaldía I.1.",
            "No se asigna presión CAAS a AGEB.",
            "No se usan discapacidad general, vulnerabilidad o DENUE para modificar pesos.",
            "No se actualiza API ni frontend.",
        ],
        "input_hashes": input_hashes_before,
        "output_hashes": {path.name: sha256(path) for path in sorted(output_paths)},
    }
    (OUT / "manifest_etapa_j_1.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ETAPA J.1 completada: {OUT}")


if __name__ == "__main__":
    main()

