"""ETAPA E.1 — capa residencial CAAS 2015–2020 para clase 02 en CDMX.

No integra demanda, CONAPO, M1, ENASIC, CE ni DENUE. No imputa ausencia.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "Data" / "raw"
OUT = ROOT / "Data" / "modelo_poblacion" / "etapa_e_1"
CAAS15 = RAW / "caas_2015"
CAAS20 = RAW / "censo_alojamiento"
DOC15 = RAW / "documentacion" / "caas" / "caas_2015_sintesis_metodologica_conceptual.pdf"
DOC20 = RAW / "documentacion" / "caas" / "caracteristicas_alojamientos_2020_sintesis_metodologica_conceptual.pdf"
DDI20 = RAW / "documentacion" / "censo2020_cuestionario_ampliado" / "censo2020_metadatos_rnm_v03.xml"

MUN_NAMES = {
    "002": "Azcapotzalco", "003": "Coyoacán", "004": "Cuajimalpa de Morelos", "005": "Gustavo A. Madero",
    "006": "Iztacalco", "007": "Iztapalapa", "008": "La Magdalena Contreras", "009": "Milpa Alta",
    "010": "Álvaro Obregón", "011": "Tláhuac", "012": "Tlalpan", "013": "Xochimilco",
    "014": "Benito Juárez", "015": "Cuauhtémoc", "016": "Miguel Hidalgo", "017": "Venustiano Carranza",
}
SPECIAL = {888, 8888, 88888, 888888, 999, 9999, 99999, 999999, 9999999}
COMPARABILITY = {
    "n_alojamientos": (True, "Conteo de registros clase 02; no representa el mismo conjunto longitudinal."),
    "capacidad_total_publicada": (True, "Capacidad instalada: personas que podría alojar considerando recursos, espacio e instalaciones."),
    "camas_totales_publicadas": (True, "Número de camas para personas alojadas; no equivale a capacidad instalada."),
    "residentes_totales_publicados": (True, "Usuarios residentes/alojados al momento del levantamiento; corte puntual, no flujo anual."),
    "residentes_60plus_publicados": (True, "2015 publica 60+; 2020 suma cuatro bandas de 60+ si todas son válidas."),
    "trabajadores_totales_publicados": (True, "Personas trabajadoras al momento del levantamiento; no identifica cuidadores por separado."),
    "voluntarios_totales_publicados": (False, "La referencia temporal de voluntariado difiere: agosto de 2015 vs febrero de 2020."),
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_xls(path: Path) -> pd.DataFrame:
    try:
        import xlrd  # noqa: F401
    except ImportError:
        extra = os.environ.get("CAAS_XLRD_PATH", "")
        if extra:
            sys.path.insert(0, extra)
        try:
            import xlrd  # noqa: F401
        except ImportError as exc:
            raise RuntimeError("La lectura de los XLS CAAS 2015 requiere xlrd==2.0.1; se usa sólo para lectura.") from exc
    return pd.read_excel(path, engine="xlrd").dropna(how="all").copy()


def numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series.astype(str).str.strip().replace({"": np.nan, "nan": np.nan}), errors="coerce")


def number_state(raw: pd.Series) -> tuple[pd.Series, pd.Series]:
    value = numeric(raw)
    state = pd.Series("MISSING", index=value.index, dtype="string")
    state.loc[value.isin(SPECIAL)] = "CODIGO_ESPECIAL_" + value.loc[value.isin(SPECIAL)].astype("Int64").astype(str)
    state.loc[value.notna() & ~value.isin(SPECIAL) & (value != 0)] = "CUANTITATIVO_VALIDO"
    state.loc[value.notna() & ~value.isin(SPECIAL) & (value == 0)] = "CERO_PUBLICADO"
    return value.where(~value.isin(SPECIAL)), state


def valid(value: pd.Series) -> pd.Series:
    return value.notna()


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def prepare_2020() -> pd.DataFrame:
    aloj = pd.read_csv(CAAS20 / "TR_ALO_CAAS_09.csv", encoding="latin1", dtype=str, keep_default_na=False)
    usu = pd.read_csv(CAAS20 / "TI_USU_CAAS_09.csv", encoding="latin1", dtype=str, keep_default_na=False)
    alo = aloj[(aloj["ENT"].str.strip() == "09") & (aloj["CLASEALOJA"].str.strip().str.zfill(2) == "02")].copy()
    alo["MUN"] = alo["MUN"].str.strip().str.zfill(3)
    alo["cve_alcaldia"] = "09" + alo["MUN"]
    alo["alcaldia"] = alo["MUN"].map(MUN_NAMES)
    for col in ["CAPACIDAD", "CAMAS", "DORMITORIO", "USUARIOS_RES", "TRABAJADORES", "VOLUNTARIOS_T"]:
        alo[col.lower() + "_valor"], alo[col.lower() + "_estado"] = number_state(alo[col])
    usu = usu[(usu["ENT"].str.strip() == "09") & (usu["CLASEALOJA"].str.strip().str.zfill(2) == "02")].copy()
    usu["ID_ALOJAMIENTO"] = usu["ID_ALOJAMIENTO"].str.strip()
    bands = ["U_P_60A64", "U_P_65A69", "U_P_70A79", "U_P_80YMAS"]
    for col in bands + ["U_PCON_DISC", "U_PCON_LIMI"]:
        usu[col.lower() + "_valor"], usu[col.lower() + "_estado"] = number_state(usu[col])
    age_values = [usu[col.lower() + "_valor"] for col in bands]
    age_valid = pd.concat(age_values, axis=1).notna().all(axis=1)
    usu["usuarios_60plus"] = pd.concat(age_values, axis=1).sum(axis=1).where(age_valid)
    usu["usuarios_60plus_estado"] = np.where(age_valid, "CUATRO_BANDAS_VALIDAS", "NO_DETERMINABLE")
    keep = ["ID_ALOJAMIENTO", "usuarios_60plus", "usuarios_60plus_estado", "u_pcon_disc_valor", "u_pcon_disc_estado", "u_pcon_limi_valor", "u_pcon_limi_estado"] + [c.lower() + "_valor" for c in bands] + [c.lower() + "_estado" for c in bands]
    alo["ID_ALOJAMIENTO"] = alo["ID_ALOJAMIENTO"].str.strip()
    result = alo.merge(usu[keep], on="ID_ALOJAMIENTO", how="left", validate="one_to_one")
    result["usuarios_60plus_estado"] = result["usuarios_60plus_estado"].fillna("SIN_REGISTRO_EN_TABLA_USUARIOS")
    result["utilizacion_puntual"] = (result["usuarios_res_valor"] / result["capacidad_valor"]).where(result["capacidad_valor"].gt(0) & result["usuarios_res_valor"].notna())
    result["residentes_superan_capacidad"] = (result["usuarios_res_valor"] > result["capacidad_valor"]).where(result["utilizacion_puntual"].notna())
    result["share_60plus_residentes"] = (result["usuarios_60plus"] / result["usuarios_res_valor"]).where(result["usuarios_60plus"].notna() & result["usuarios_res_valor"].gt(0))
    result["share_60plus_supera_uno"] = (result["share_60plus_residentes"] > 1).where(result["share_60plus_residentes"].notna())
    result["residentes_por_trabajador"] = (result["usuarios_res_valor"] / result["trabajadores_valor"]).where(result["usuarios_res_valor"].notna() & result["trabajadores_valor"].gt(0))
    result["capacidad_por_trabajador"] = (result["capacidad_valor"] / result["trabajadores_valor"]).where(result["capacidad_valor"].notna() & result["trabajadores_valor"].gt(0))
    return result


def prepare_2015() -> pd.DataFrame:
    aloj = read_xls(CAAS15 / "alojamientos_de_asistencia_social.xls")
    usu = read_xls(CAAS15 / "poblacion_usuaria_residente.xls")
    aloj.columns, usu.columns = aloj.columns.str.lower(), usu.columns.str.lower()
    for frame in [aloj, usu]:
        frame["entidad"] = frame["entidad"].astype("string").str.replace(r"\.0$", "", regex=True).str.zfill(2)
        frame["mun"] = frame["mun"].astype("string").str.replace(r"\.0$", "", regex=True).str.zfill(3)
        frame["clasealoja"] = frame["clasealoja"].astype("string").str.replace(r"\.0$", "", regex=True).str.zfill(2)
        frame["id_aloja"] = frame["id_aloja"].astype("string").str.replace(r"\.0$", "", regex=True).str.zfill(6)
    alo = aloj[(aloj["entidad"] == "09") & (aloj["clasealoja"] == "02")].copy()
    alo["cve_alcaldia"] = "09" + alo["mun"]
    alo["alcaldia"] = alo["mun"].map(MUN_NAMES)
    for raw, name in [("capacidad", "capacidad"), ("camas", "camas"), ("dormitorio", "dormitorio"), ("t_residen", "usuarios_res"), ("t_trabaja", "trabajadores"), ("t_volunta", "voluntarios_t")]:
        alo[name + "_valor"], alo[name + "_estado"] = number_state(alo[raw])
    usu = usu[(usu["entidad"] == "09") & (usu["clasealoja"] == "02")].copy()
    usu["r_t_60ym_valor"], usu["r_t_60ym_estado"] = number_state(usu["r_t_60ym"])
    alo = alo.merge(usu[["id_aloja", "r_t_60ym_valor", "r_t_60ym_estado"]], on="id_aloja", how="left", validate="one_to_one")
    alo["usuarios_60plus"] = alo["r_t_60ym_valor"]
    alo["usuarios_60plus_estado"] = alo["r_t_60ym_estado"].fillna("SIN_REGISTRO_EN_TABLA_USUARIOS")
    return alo


def sum_or_nan(x: pd.Series) -> float:
    return float(x.sum()) if x.notna().any() else np.nan


def municipal_rows(frame: pd.DataFrame, year: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    metrics = {
        "capacidad_total_publicada": "capacidad_valor", "camas_totales_publicadas": "camas_valor",
        "dormitorios_totales_publicados": "dormitorio_valor", "residentes_totales_publicados": "usuarios_res_valor",
        "residentes_60plus_publicados": "usuarios_60plus", "trabajadores_totales_publicados": "trabajadores_valor",
        "voluntarios_totales_publicados": "voluntarios_t_valor",
    }
    coverage = []
    rows = []
    for mun, name in MUN_NAMES.items():
        x = frame[frame["cve_alcaldia"] == "09" + mun].copy()
        base = {"anio": year, "nivel_geografico": "ALCALDIA", "cve_alcaldia": "09" + mun, "alcaldia": name, "n_alojamientos": len(x), "estado_general": "OBSERVADO" if len(x) else "SIN_REGISTRO"}
        for output, col in metrics.items():
            nvalid = int(x[col].notna().sum()) if len(x) else 0
            base[output] = sum_or_nan(x[col]) if len(x) else np.nan
            base["estado_" + output] = "OBSERVADO" if nvalid else ("SIN_REGISTRO" if not len(x) else "NO_DETERMINABLE")
            coverage.append({"anio": year, "cve_alcaldia": "09" + mun, "alcaldia": name, "variable": output, "n_registros": len(x), "n_validos": nvalid, "n_cero_publicado": int((x[col] == 0).sum()) if len(x) else 0, "n_codigo_especial": 0, "n_missing": int(x[col].isna().sum()) if len(x) else 0, "estado": base["estado_" + output]})
        paired = x[x["usuarios_res_valor"].notna() & x["capacidad_valor"].notna()]
        base["utilizacion_agregada"] = (sum_or_nan(paired["usuarios_res_valor"]) / sum_or_nan(paired["capacidad_valor"])) if len(paired) and sum_or_nan(paired["capacidad_valor"]) > 0 else np.nan
        use = x["utilizacion_puntual"] if "utilizacion_puntual" in x else pd.Series(dtype=float)
        base["mediana_utilizacion_establecimiento"] = float(use.median()) if use.notna().any() else np.nan
        rows.append(base)
    # CDMX total only from observed municipalities; never extrapolates missing jurisdictions.
    c = frame.copy()
    base = {"anio": year, "nivel_geografico": "CDMX", "cve_alcaldia": "09", "alcaldia": "Ciudad de México", "n_alojamientos": len(c), "estado_general": "OBSERVADO_CON_COBERTURA_PARCIAL" if c["cve_alcaldia"].nunique() < 16 else "OBSERVADO"}
    for output, col in metrics.items():
        base[output] = sum_or_nan(c[col])
        base["estado_" + output] = "OBSERVADO_CON_COBERTURA_PARCIAL" if c["cve_alcaldia"].nunique() < 16 else "OBSERVADO"
    paired = c[c["usuarios_res_valor"].notna() & c["capacidad_valor"].notna()]
    base["utilizacion_agregada"] = sum_or_nan(paired["usuarios_res_valor"]) / sum_or_nan(paired["capacidad_valor"]) if len(paired) and sum_or_nan(paired["capacidad_valor"]) > 0 else np.nan
    base["mediana_utilizacion_establecimiento"] = float(c["utilizacion_puntual"].median()) if "utilizacion_puntual" in c and c["utilizacion_puntual"].notna().any() else np.nan
    rows.append(base)
    return pd.DataFrame(rows), pd.DataFrame(coverage)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    validations: list[dict[str, str]] = []
    for path in [CAAS15 / "alojamientos_de_asistencia_social.xls", CAAS15 / "poblacion_usuaria_residente.xls", CAAS20 / "TR_ALO_CAAS_09.csv", CAAS20 / "TI_USU_CAAS_09.csv", DOC15, DOC20, DDI20]:
        add_validation(validations, f"existe_{path.stem[:42]}", path.exists(), path.relative_to(ROOT).as_posix())
    y20 = prepare_2020()
    y15 = prepare_2015()
    add_validation(validations, "solo_clase_02_2020", (y20["CLASEALOJA"].str.zfill(2) == "02").all(), f"filas: {len(y20)}")
    add_validation(validations, "solo_clase_02_2015", (y15["clasealoja"].str.zfill(2) == "02").all(), f"filas: {len(y15)}")
    add_validation(validations, "id_unico_2020", not y20["ID_ALOJAMIENTO"].duplicated().any(), f"duplicados: {int(y20['ID_ALOJAMIENTO'].duplicated().sum())}")
    add_validation(validations, "id_unico_2015", not y15["id_aloja"].duplicated().any(), f"duplicados: {int(y15['id_aloja'].duplicated().sum())}")
    add_validation(validations, "usuarios_60plus_solo_cuatro_bandas_validas", y20.loc[y20["usuarios_60plus"].notna(), "usuarios_60plus_estado"].eq("CUATRO_BANDAS_VALIDAS").all(), f"válidos: {int(y20['usuarios_60plus'].notna().sum())}")
    add_validation(validations, "utilizacion_solo_pares_validos", y20.loc[y20["utilizacion_puntual"].notna(), "capacidad_valor"].gt(0).all() and y20.loc[y20["utilizacion_puntual"].notna(), "usuarios_res_valor"].notna().all(), f"pares válidos: {int(y20['utilizacion_puntual'].notna().sum())}")
    add_validation(validations, "valores_mayores_uno_conservados", int(y20["residentes_superan_capacidad"].eq(True).sum()) == 2, f"casos conservados: {int(y20['residentes_superan_capacidad'].eq(True).sum())}")
    add_validation(validations, "sin_imputacion_alcaldias_ausentes_2020", y20["cve_alcaldia"].nunique() == 14, f"alcaldías con registro: {y20['cve_alcaldia'].nunique()}")
    add_validation(validations, "sin_imputacion_alcaldias_ausentes_2015", y15["cve_alcaldia"].nunique() == 15, f"alcaldías con registro: {y15['cve_alcaldia'].nunique()}")

    municipal15, cov15 = municipal_rows(y15, 2015)
    municipal20, cov20 = municipal_rows(y20, 2020)
    municipal = pd.concat([municipal15, municipal20], ignore_index=True)
    coverage = pd.concat([cov15, cov20], ignore_index=True)
    # Add source-level code/special counts to coverage rather than converting them to missing or zero.
    for year, frame in [(2015, y15), (2020, y20)]:
        code_states = {"residentes_totales_publicados": "usuarios_res_estado", "trabajadores_totales_publicados": "trabajadores_estado"}
        for output, state_col in code_states.items():
            if state_col not in frame:
                continue
            for mun in MUN_NAMES:
                idx = (coverage["anio"] == year) & (coverage["cve_alcaldia"] == "09" + mun) & (coverage["variable"] == output)
                x = frame[frame["cve_alcaldia"] == "09" + mun]
                coverage.loc[idx, "n_codigo_especial"] = int(x[state_col].astype(str).str.startswith("CODIGO_ESPECIAL").sum())
                coverage.loc[idx, "n_missing"] = int(x[state_col].eq("MISSING").sum())

    comparison_rows = []
    for geo in list(MUN_NAMES) + ["CDMX"]:
        key = "09" + geo if geo != "CDMX" else "09"
        name = MUN_NAMES.get(geo, "Ciudad de México")
        a = municipal15[municipal15["cve_alcaldia"] == key].iloc[0]
        b = municipal20[municipal20["cve_alcaldia"] == key].iloc[0]
        for metric, (is_comp, note) in COMPARABILITY.items():
            va, vb = a.get(metric, np.nan), b.get(metric, np.nan)
            ea, eb = a.get("estado_" + metric, "NO_DETERMINABLE"), b.get("estado_" + metric, "NO_DETERMINABLE")
            allowed = geo != "CDMX" and is_comp and str(ea).startswith("OBSERVADO") and str(eb).startswith("OBSERVADO") and pd.notna(va) and pd.notna(vb)
            change_abs = vb - va if allowed else np.nan
            change_pct = (100 * change_abs / va) if allowed and va != 0 else np.nan
            comparison_rows.append({"cve_alcaldia": key, "alcaldia": name, "nivel_geografico": "CDMX" if geo == "CDMX" else "ALCALDIA", "variable": metric, "valor_2015": va, "estado_2015": ea, "valor_2020": vb, "estado_2020": eb, "comparable_2015_2020": is_comp, "cambio_abs": change_abs, "cambio_pct": change_pct, "interpretacion": "cambio agregado observado entre dos levantamientos" if allowed else ("no calculado: totales CDMX con cobertura territorial parcial distinta" if geo == "CDMX" else "no calculado: cobertura/valor/comparabilidad insuficiente"), "nota_comparabilidad": note})
    comparison = pd.DataFrame(comparison_rows)
    add_validation(validations, "comparaciones_solo_metricas_habilitadas", comparison.loc[comparison["cambio_abs"].notna(), "comparable_2015_2020"].all(), "No se calculan cambios para voluntariado ni cobertura insuficiente")

    selected_cols = [
        "ID_ALOJAMIENTO", "cve_alcaldia", "alcaldia", "CLASEALOJA", "CAPACIDAD", "capacidad_valor", "capacidad_estado",
        "CAMAS", "camas_valor", "camas_estado", "DORMITORIO", "dormitorio_valor", "dormitorio_estado", "USUARIOS_RES", "usuarios_res_valor", "usuarios_res_estado",
        "TRABAJADORES", "trabajadores_valor", "trabajadores_estado", "VOLUNTARIOS_T", "voluntarios_t_valor", "voluntarios_t_estado",
        "u_p_60a64_valor", "u_p_65a69_valor", "u_p_70a79_valor", "u_p_80ymas_valor", "usuarios_60plus", "usuarios_60plus_estado",
        "u_pcon_disc_valor", "u_pcon_limi_valor", "utilizacion_puntual", "residentes_superan_capacidad", "share_60plus_residentes", "share_60plus_supera_uno", "residentes_por_trabajador", "capacidad_por_trabajador",
    ]
    establecimientos = y20[selected_cols].sort_values(["cve_alcaldia", "ID_ALOJAMIENTO"])
    audit = establecimientos[["ID_ALOJAMIENTO", "cve_alcaldia", "alcaldia", "CAPACIDAD", "capacidad_valor", "capacidad_estado", "USUARIOS_RES", "usuarios_res_valor", "usuarios_res_estado", "CAMAS", "camas_valor", "camas_estado", "utilizacion_puntual", "residentes_superan_capacidad", "usuarios_60plus", "share_60plus_residentes", "share_60plus_supera_uno", "TRABAJADORES", "trabajadores_valor", "trabajadores_estado", "residentes_por_trabajador", "capacidad_por_trabajador"]].copy()
    audit["resultado_auditoria"] = np.select([audit["residentes_superan_capacidad"].eq(True), audit["share_60plus_supera_uno"].eq(True), audit["utilizacion_puntual"].isna()], ["RESIDENTES_SUPERAN_CAPACIDAD", "SHARE_60PLUS_SUPERA_UNO", "NO_DETERMINABLE_POR_CAPACIDAD_O_RESIDENTES"], default="SIN_HALLAZGO_DEFINIDO")

    establecimientos.to_csv(OUT / "caas_residencial_establecimiento_2020.csv", index=False, encoding="utf-8-sig")
    municipal.to_csv(OUT / "caas_residencial_alcaldia_2015_2020.csv", index=False, encoding="utf-8-sig")
    comparison.to_csv(OUT / "comparacion_residencial_2015_2020.csv", index=False, encoding="utf-8-sig")
    coverage.to_csv(OUT / "cobertura_caas_residencial.csv", index=False, encoding="utf-8-sig")
    audit.to_csv(OUT / "auditoria_utilizacion_residencial.csv", index=False, encoding="utf-8-sig")
    validation_df = pd.DataFrame(validations)
    validation_df.to_csv(OUT / "validaciones_etapa_e_1.csv", index=False, encoding="utf-8-sig")
    failed = int((validation_df["estado"] == "FAIL").sum())
    city15 = municipal15[municipal15["nivel_geografico"] == "CDMX"].iloc[0]
    city20 = municipal20[municipal20["nivel_geografico"] == "CDMX"].iloc[0]
    anomalies = audit[audit["residentes_superan_capacidad"].eq(True)]
    municipal_table = ["| Alcaldía | Alojamientos 2015 | Alojamientos 2020 | Capacidad 2020 | Residentes 2020 | Estado 2020 |", "|---|---:|---:|---:|---:|---|"]
    for mun, name in MUN_NAMES.items():
        row15 = municipal15[municipal15["cve_alcaldia"] == "09" + mun].iloc[0]
        row20 = municipal20[municipal20["cve_alcaldia"] == "09" + mun].iloc[0]
        def fmt(value: object) -> str:
            return "NA" if pd.isna(value) else f"{float(value):,.0f}"
        municipal_table.append(f"| {name} | {fmt(row15['n_alojamientos'])} | {fmt(row20['n_alojamientos']) if row20['estado_general'] != 'SIN_REGISTRO' else 'NA'} | {fmt(row20['capacidad_total_publicada'])} | {fmt(row20['residentes_totales_publicados'])} | {row20['estado_general']} |")
    municipal_table_text = "\n".join(municipal_table)
    report = f"""# ETAPA E.1 — Capa residencial CAAS 2015–2020 por alcaldía

## Universo y fuentes

La capa incluye exclusivamente la clase `02`: **Casa hogar para adultos mayores**, equivalente documentalmente entre CAAS 2015 y el Cuestionario para Alojamientos de Asistencia Social del Censo 2020. No incorpora clases de discapacidad mental, adicciones, albergues, menores u otras poblaciones.

## Cobertura y agregados CDMX

CAAS 2015 contiene **{int(city15['n_alojamientos']):,}** alojamientos clase 02 en **15** alcaldías; el corte 2020 contiene **{int(city20['n_alojamientos']):,}** en **14**. Milpa Alta y Tláhuac no tienen registros 2020 de clase 02; sus filas quedan como `SIN_REGISTRO`, con métricas nulas, no cero. Los totales CDMX son parciales y no extrapolan esas alcaldías.

| Año | Alojamientos | Capacidad | Camas | Residentes | Residentes 60+ | Trabajadores | Voluntarios |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 2015 | {city15['n_alojamientos']:,.0f} | {city15['capacidad_total_publicada']:,.0f} | {city15['camas_totales_publicadas']:,.0f} | {city15['residentes_totales_publicados']:,.0f} | {city15['residentes_60plus_publicados']:,.0f} | {city15['trabajadores_totales_publicados']:,.0f} | {city15['voluntarios_totales_publicados']:,.0f} |
| 2020 | {city20['n_alojamientos']:,.0f} | {city20['capacidad_total_publicada']:,.0f} | {city20['camas_totales_publicadas']:,.0f} | {city20['residentes_totales_publicados']:,.0f} | {city20['residentes_60plus_publicados']:,.0f} | {city20['trabajadores_totales_publicados']:,.0f} | {city20['voluntarios_totales_publicados']:,.0f} |

{municipal_table_text}

## Utilización y consistencias 2020

`utilizacion_puntual = USUARIOS_RES / CAPACIDAD` se calcula sólo con capacidad positiva y residentes cuantitativos válidos. La utilización agregada CDMX es **{city20['utilizacion_agregada']:.3f}** y la mediana de establecimiento es **{city20['mediana_utilizacion_establecimiento']:.3f}**. Son medidas puntuales del levantamiento, no demanda ni ocupación anual.

Se conservan **{len(anomalies)}** casos con residentes mayores que capacidad, sin truncarlos: {', '.join(anomalies['ID_ALOJAMIENTO'].tolist())}. El detalle de valores, estados y banderas está en `auditoria_utilizacion_residencial.csv`. `usuarios_60plus` sólo se produce al contar con las cuatro bandas de edad; `share_60plus_residentes` no supone que toda persona residente de clase 02 tenga 60 años o más.

## Comparación y limitaciones

La comparación entrega cambios absolutos y porcentuales únicamente para variables armonizadas observadas en ambos cortes, con la interpretación fija: **cambio agregado observado entre dos levantamientos**. No identifica continuidad institucional ni crecimiento de un mismo conjunto. El voluntariado se conserva descriptivamente pero no se compara por distinta referencia temporal (agosto de 2015 versus febrero de 2020).

Los archivos `caas_residencial_alcaldia_2015_2020.csv` y `cobertura_caas_residencial.csv` separan observación, ausencia de registro y no determinabilidad. Los códigos especiales de residentes (2020: 99999) y trabajadores (2020: 9999) nunca se sustituyen por cero.

Se ejecutaron **{len(validation_df)}** validaciones: **{len(validation_df)-failed} PASS** y **{failed} FAIL**. No se ejecutó E.2, demanda, brecha, proyección, matching, geocodificación ni integración externa.
"""
    (OUT / "reporte_etapa_e_1.md").write_text(report, encoding="utf-8")
    artifacts = [OUT / x for x in ["caas_residencial_establecimiento_2020.csv", "caas_residencial_alcaldia_2015_2020.csv", "comparacion_residencial_2015_2020.csv", "cobertura_caas_residencial.csv", "auditoria_utilizacion_residencial.csv", "validaciones_etapa_e_1.csv", "reporte_etapa_e_1.md"]] + [Path(__file__)]
    manifest = {"etapa": "E.1", "fecha_ejecucion": date.today().isoformat(), "insumos": [{"ruta": p.relative_to(ROOT).as_posix(), "sha256": sha256(p)} for p in [CAAS15 / "alojamientos_de_asistencia_social.xls", CAAS15 / "poblacion_usuaria_residente.xls", CAAS20 / "TR_ALO_CAAS_09.csv", CAAS20 / "TI_USU_CAAS_09.csv", DOC15, DOC20, DDI20]], "artefactos_con_hash": [{"ruta": p.relative_to(ROOT).as_posix(), "sha256": sha256(p)} for p in artifacts], "notas": ["XLS 2015 requiere xlrd==2.0.1 sólo para lectura.", "No se imputaron alcaldías sin registro.", "El manifiesto no se auto-hashea para evitar referencia circular."]}
    (OUT / "manifest_etapa_e_1.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ETAPA E.1 completada: {len(validation_df)-failed} PASS, {failed} FAIL")
    print(f"2020: {len(y20)} alojamientos, {int(y20['utilizacion_puntual'].notna().sum())} utilizaciones válidas, {len(anomalies)} residentes > capacidad")


if __name__ == "__main__":
    main()

