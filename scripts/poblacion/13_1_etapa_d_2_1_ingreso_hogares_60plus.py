"""ETAPA D.2.1 — auditoría descriptiva de INGTRHOG para viviendas con personas 60+.

No construye un índice de capacidad de pago, no modifica insumos ni integra
demanda. INGTRHOG se conserva como un proxy parcial de recursos laborales.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "Data" / "raw"
OUT = ROOT / "Data" / "modelo_poblacion" / "etapa_d_2_1"
CENSO_ZIP = RAW / "censo_poblacion_2020" / "Censo2020_CA_cdmx_csv.zip"
DOC_DIR = RAW / "documentacion" / "censo2020_cuestionario_ampliado"

MUN_NAMES = {
    "002": "Azcapotzalco", "003": "Coyoacán", "004": "Cuajimalpa de Morelos",
    "005": "Gustavo A. Madero", "006": "Iztacalco", "007": "Iztapalapa",
    "008": "La Magdalena Contreras", "009": "Milpa Alta", "010": "Álvaro Obregón",
    "011": "Tláhuac", "012": "Tlalpan", "013": "Xochimilco", "014": "Benito Juárez",
    "015": "Cuauhtémoc", "016": "Miguel Hidalgo", "017": "Venustiano Carranza",
}
DOC_URLS = {
    "censo2020_cuest_ampliado.pdf": "https://www.inegi.org.mx/contenidos/programas/ccpv/2020/doc/censo2020_cuest_ampliado.pdf",
    "censo2020_sintesis_metodologica_conceptual.pdf": "https://www.inegi.org.mx/contenido/productos/prod_serv/contenidos/espanol/bvinegi/productos/nueva_estruc/702825197537.pdf",
    "censo2020_metadatos_rnm_v03.json": "https://www.inegi.org.mx/rnm/index.php/metadata/export/632/json",
    "censo2020_metadatos_rnm_v03.xml": "https://www.inegi.org.mx/rnm/index.php/metadata/export/632/ddi",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def num(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def weighted_quantile(values: pd.Series, weights: pd.Series, q: float) -> float:
    data = pd.DataFrame({"value": num(values), "weight": num(weights)}).dropna()
    data = data[(data["weight"] > 0) & np.isfinite(data["value"])]
    if data.empty:
        return np.nan
    data = data.sort_values("value")
    return float(data.loc[data["weight"].cumsum() >= q * data["weight"].sum(), "value"].iloc[0])


def weighted_distribution(frame: pd.DataFrame, value: str, weight: str) -> dict[str, float]:
    data = frame[[value, weight]].copy()
    data[value], data[weight] = num(data[value]), num(data[weight])
    data = data.dropna()
    data = data[(data[weight] > 0) & (data[value] >= 0)]
    if data.empty:
        return {key: np.nan for key in ("media", "p10", "p25", "p50", "p75", "p90", "p95", "p99", "p995", "maximo")}
    return {
        "media": float(np.average(data[value], weights=data[weight])),
        "p10": weighted_quantile(data[value], data[weight], .10),
        "p25": weighted_quantile(data[value], data[weight], .25),
        "p50": weighted_quantile(data[value], data[weight], .50),
        "p75": weighted_quantile(data[value], data[weight], .75),
        "p90": weighted_quantile(data[value], data[weight], .90),
        "p95": weighted_quantile(data[value], data[weight], .95),
        "p99": weighted_quantile(data[value], data[weight], .99),
        "p995": weighted_quantile(data[value], data[weight], .995),
        "maximo": float(data[value].max()),
    }


def pct_weighted(frame: pd.DataFrame, condition: pd.Series, denominator: pd.Series | None = None) -> float:
    weights = num(frame["factor_vivienda"])
    if denominator is None:
        denominator = pd.Series(True, index=frame.index)
    valid = denominator.fillna(False) & weights.notna() & (weights > 0)
    total = weights[valid].sum()
    return np.nan if total == 0 else float(100 * weights[valid & condition.fillna(False)].sum() / total)


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def binary_indicator(raw: pd.Series, yes: int, no: int) -> tuple[pd.Series, pd.Series]:
    value = num(raw)
    indicator = pd.Series(pd.NA, index=value.index, dtype="Int64")
    indicator.loc[value == yes] = 1
    indicator.loc[value == no] = 0
    state = pd.Series("NO_ESPECIFICADO", index=value.index, dtype="string")
    state.loc[value == yes] = "SI"
    state.loc[value == no] = "NO"
    return indicator, state


def remittance_indicator(external: pd.Series, domestic: pd.Series) -> tuple[pd.Series, pd.Series]:
    ext, dom = num(external), num(domestic)
    result = pd.Series(pd.NA, index=ext.index, dtype="Int64")
    state = pd.Series("NO_ESPECIFICADO", index=ext.index, dtype="string")
    yes = (ext == 1) | (dom == 3)
    known_no = (ext == 2) & (dom == 4)
    result.loc[yes], state.loc[yes] = 1, "SI"
    result.loc[known_no], state.loc[known_no] = 0, "NO"
    return result, state


def status_ingtrhog(value: pd.Series) -> pd.Series:
    raw = num(value)
    result = pd.Series("FUERA_DE_DICCIONARIO", index=value.index, dtype="string")
    result.loc[raw.between(1, 999997)] = "VALOR_ESPECIFICADO"
    result.loc[raw == 0] = "CERO_VALIDO"
    result.loc[raw == 999998] = "TOP_CODE_MAYOR_A_999997"
    result.loc[(raw == 999999) | raw.isna()] = "NO_ESPECIFICADO"
    return result


def municipal_summary(hogares: pd.DataFrame, older_people: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for mun, name in MUN_NAMES.items():
        x = hogares[hogares["mun"] == mun].copy()
        old = older_people[older_people["mun"] == mun].copy()
        exact = x["estado_ingtrhog"].isin(["VALOR_ESPECIFICADO", "CERO_VALIDO"])
        observed = exact | x["estado_ingtrhog"].eq("TOP_CODE_MAYOR_A_999997")
        zero = x["estado_ingtrhog"].eq("CERO_VALIDO")
        missing = x["estado_ingtrhog"].eq("NO_ESPECIFICADO")
        stats = weighted_distribution(x.loc[exact], "ingtrhog_laboral_semanal_pesos_exacta", "factor_vivienda")
        percapita = weighted_distribution(x.loc[exact & (x["tamanio_hogar"] > 0)], "ingreso_laboral_hogar_percapita_semanal_pesos_exacta", "factor_vivienda")
        person_weight = num(old["factor_persona"])
        person_total = person_weight[person_weight > 0].sum()
        alone_weight = person_weight[(old["vive_solo_60plus"] == 1) & (person_weight > 0)].sum()
        row: dict[str, object] = {
            "cvegeo_mun": f"09{mun}", "mun": mun, "nom_mun": name,
            "n_hogares_60plus": len(x), "hogares_60plus_expandidos": float(num(x["factor_vivienda"]).sum()),
            "n_personas_60plus": len(old), "personas_60plus_expandidas": float(person_total),
            "n_ingtrhog_exactamente_cuantificado": int(exact.sum()),
            "n_ingtrhog_observado_incluye_topcode": int(observed.sum()),
            "n_ingtrhog_topcode": int((x["estado_ingtrhog"] == "TOP_CODE_MAYOR_A_999997").sum()),
            "n_ingtrhog_cero_valido": int(zero.sum()), "n_ingtrhog_no_especificado": int(missing.sum()),
            "cobertura_exacta_ponderada_pct": pct_weighted(x, exact),
            "cobertura_observada_ponderada_pct": pct_weighted(x, observed),
            "pct_cero_valido_entre_exactos_ponderada": pct_weighted(x, zero, exact),
            "pct_no_especificado_ponderada": pct_weighted(x, missing),
            "pct_personas_60plus_viviendo_solas_ponderada": np.nan if person_total == 0 else float(100 * alone_weight / person_total),
            "media_ingtrhog_semanal_ponderada": stats["media"], "mediana_ingtrhog_semanal_ponderada": stats["p50"],
            "p10_ingtrhog_semanal_ponderado": stats["p10"], "p25_ingtrhog_semanal_ponderado": stats["p25"],
            "p75_ingtrhog_semanal_ponderado": stats["p75"], "p90_ingtrhog_semanal_ponderado": stats["p90"],
            "maximo_ingtrhog_exacto": stats["maximo"], "mediana_percapita_laboral_semanal_ponderada": percapita["p50"],
        }
        for source, output in [("presencia_de_pension_indicador", "pension"), ("presencia_de_apoyo_indicador", "apoyo"), ("presencia_de_remesas_indicador", "remesas")]:
            known = x[source].notna()
            row[f"pct_{output}_indicador_ponderada"] = pct_weighted(x, x[source].eq(1), known)
            row[f"cobertura_{output}_indicador_ponderada_pct"] = pct_weighted(x, known)
        rows.append(row)
    return pd.DataFrame(rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    validations: list[dict[str, str]] = []
    add_validation(validations, "archivo_microdatos_existe", CENSO_ZIP.exists(), CENSO_ZIP.relative_to(ROOT).as_posix())
    for filename in DOC_URLS:
        path = DOC_DIR / filename
        add_validation(validations, f"documentacion_{path.stem}_existe", path.exists(), path.relative_to(ROOT).as_posix())

    person_cols = ["ENT", "MUN", "ID_VIV", "ID_PERSONA", "EDAD", "FACTOR", "ESTRATO", "UPM"]
    house_cols = ["ENT", "MUN", "ID_VIV", "FACTOR", "ESTRATO", "UPM", "NUMPERS", "TIPOHOG", "INGTRHOG", "INGR_PEROTROPAIS", "INGR_PERDENTPAIS", "INGR_AYUGOB", "INGR_JUBPEN"]
    with ZipFile(CENSO_ZIP) as zf:
        people = pd.read_csv(zf.open("Personas09.CSV"), encoding="latin1", dtype=str, usecols=person_cols, keep_default_na=False)
        houses = pd.read_csv(zf.open("Viviendas09.CSV"), encoding="latin1", dtype=str, usecols=house_cols, keep_default_na=False)
    people.columns = people.columns.str.upper()
    houses.columns = houses.columns.str.upper()
    for frame in (people, houses):
        frame["MUN"] = frame["MUN"].str.zfill(3)
        frame["ID_VIV"] = frame["ID_VIV"].str.strip()
    people["age_numeric"] = num(people["EDAD"])
    people["factor_persona"] = num(people["FACTOR"])
    houses["factor_vivienda"] = num(houses["FACTOR"])
    houses["tamanio_hogar"] = num(houses["NUMPERS"])
    houses["ingtrhog_raw"] = num(houses["INGTRHOG"])

    add_validation(validations, "entidad_cdmx_exclusiva", set(people["ENT"]) == {"09"} and set(houses["ENT"]) == {"09"}, "Personas09 y Viviendas09 contienen únicamente ENT=09")
    add_validation(validations, "dieciseis_alcaldias_personas", set(people["MUN"]) == set(MUN_NAMES), f"MUN observados: {','.join(sorted(people['MUN'].unique()))}")
    add_validation(validations, "dieciseis_alcaldias_viviendas", set(houses["MUN"]) == set(MUN_NAMES), f"MUN observados: {','.join(sorted(houses['MUN'].unique()))}")
    add_validation(validations, "id_viv_unico_en_viviendas", not houses["ID_VIV"].duplicated().any(), f"duplicados: {int(houses['ID_VIV'].duplicated().sum())}")
    add_validation(validations, "id_persona_unico", not people["ID_PERSONA"].duplicated().any(), f"duplicados: {int(people['ID_PERSONA'].duplicated().sum())}")

    counts_all = people.groupby("ID_VIV").size().rename("personas_registradas")
    house_check = houses[["ID_VIV", "tamanio_hogar"]].merge(counts_all, left_on="ID_VIV", right_index=True, how="left")
    mismatch_size = ((house_check["tamanio_hogar"] != house_check["personas_registradas"]) | house_check["personas_registradas"].isna()).sum()
    add_validation(validations, "numpers_coincide_con_personas_por_id_viv", mismatch_size == 0, f"viviendas no coincidentes: {int(mismatch_size)}")
    person_design = people.groupby("ID_VIV")[["FACTOR", "ESTRATO", "UPM", "ENT", "MUN"]].nunique(dropna=False).max(axis=1)
    add_validation(validations, "diseno_y_geografia_constantes_por_id_viv", bool((person_design == 1).all()), f"ID_VIV con inconsistencia: {int((person_design != 1).sum())}")

    age_valid = people["age_numeric"].between(0, 130)
    older_people = people.loc[people["age_numeric"].between(60, 130)].copy()
    older_by_house = older_people.groupby("ID_VIV").agg(
        mun=("MUN", "first"), n_60plus=("ID_PERSONA", "size"), factor_persona=("factor_persona", "first"),
        estrato_persona=("ESTRATO", "first"), upm_persona=("UPM", "first")
    ).reset_index()
    houses_for_link = houses.rename(columns={"MUN": "mun_vivienda", "ENT": "ent_vivienda"})
    hogares = older_by_house.merge(houses_for_link, on="ID_VIV", how="left", validate="one_to_one", indicator=True)
    older_people = older_people.merge(hogares[["ID_VIV", "tamanio_hogar", "n_60plus"]], on="ID_VIV", how="left", validate="many_to_one")
    older_people["mun"] = older_people["MUN"]
    unlinked = hogares["_merge"].ne("both").sum()
    linked_people = int(older_people["tamanio_hogar"].notna().sum())
    add_validation(validations, "personas_60plus_vinculadas_sin_ambiguedad", unlinked == 0 and linked_people == len(older_people), f"personas 60+={len(older_people)}; sin vínculo={int(len(older_people)-linked_people)}")
    linked = hogares["_merge"].eq("both")
    add_validation(validations, "geografia_persona_vivienda_coincide", bool((hogares.loc[linked, "mun"] == hogares.loc[linked, "mun_vivienda"]).all()), f"ID_VIV con MUN no coincidente: {int((hogares.loc[linked, 'mun'] != hogares.loc[linked, 'mun_vivienda']).sum())}")
    add_validation(validations, "factor_estrato_upm_persona_vivienda_coinciden", bool(((hogares.loc[linked, "factor_persona"] == hogares.loc[linked, "factor_vivienda"]) & (hogares.loc[linked, "estrato_persona"] == hogares.loc[linked, "ESTRATO"]) & (hogares.loc[linked, "upm_persona"] == hogares.loc[linked, "UPM"])).all()), "Se compararon FACTOR, ESTRATO y UPM de Personas09 y Viviendas09 por ID_VIV")
    hogares = hogares[hogares["_merge"].eq("both")].copy().drop(columns="_merge")
    hogares["cvegeo_mun"] = "09" + hogares["mun"]
    hogares["nom_mun"] = hogares["mun"].map(MUN_NAMES)
    hogares["vive_solo_60plus"] = ((hogares["n_60plus"] == 1) & (hogares["tamanio_hogar"] == 1)).astype("Int64")
    older_people["vive_solo_60plus"] = ((older_people["n_60plus"] == 1) & (older_people["tamanio_hogar"] == 1)).astype("Int64")
    hogares["estado_ingtrhog"] = status_ingtrhog(hogares["ingtrhog_raw"])
    exact = hogares["estado_ingtrhog"].isin(["VALOR_ESPECIFICADO", "CERO_VALIDO"])
    hogares["ingtrhog_laboral_semanal_pesos_exacta"] = hogares["ingtrhog_raw"].where(exact)
    hogares["ingreso_laboral_hogar_percapita_semanal_pesos_exacta"] = hogares["ingtrhog_laboral_semanal_pesos_exacta"] / hogares["tamanio_hogar"].where(hogares["tamanio_hogar"] > 0)
    hogares["presencia_de_pension_indicador"], hogares["estado_pension"] = binary_indicator(hogares["INGR_JUBPEN"], 7, 8)
    hogares["presencia_de_apoyo_indicador"], hogares["estado_apoyo"] = binary_indicator(hogares["INGR_AYUGOB"], 5, 6)
    hogares["presencia_de_remesas_indicador"], hogares["estado_remesas"] = remittance_indicator(hogares["INGR_PEROTROPAIS"], hogares["INGR_PERDENTPAIS"])
    hogares["clasificacion_ingtrhog"] = "RECURSOS_LABORALES"
    hogares["clasificacion_transferencias"] = "TRANSFERENCIA_INDICADOR"
    hogares["clasificacion_estructura"] = "ESTRUCTURA_HOGAR"
    hogares["clasificacion_vive_solo"] = "VULNERABILIDAD"
    hogares["clasificacion_uso"] = "PROXY_CAPACIDAD_ECONOMICA"

    add_validation(validations, "cvegeo_mun_compatible_etapa_a", hogares["cvegeo_mun"].str.fullmatch(r"09\d{3}").all(), "cvegeo_mun se construye como ENT 09 + MUN de tres dígitos")
    add_validation(validations, "edad_60plus_sin_codigo_especial", bool(older_people["age_numeric"].between(60, 130).all()), "Se excluyó EDAD=999 no especificada")
    add_validation(validations, "factor_vivienda_positivo", bool((hogares["factor_vivienda"] > 0).all()), f"factor no positivo/faltante: {int((hogares['factor_vivienda'] <= 0).sum() + hogares['factor_vivienda'].isna().sum())}")
    add_validation(validations, "ingtrhog_codigos_documentados", hogares["estado_ingtrhog"].ne("FUERA_DE_DICCIONARIO").all(), f"fuera de diccionario: {int(hogares['estado_ingtrhog'].eq('FUERA_DE_DICCIONARIO').sum())}")
    add_validation(validations, "dieciseis_alcaldias_universo_60plus", set(hogares["mun"]) == set(MUN_NAMES), f"alcaldías con hogares 60+: {hogares['mun'].nunique()}")

    summary = municipal_summary(hogares, older_people)
    global_stats = weighted_distribution(hogares.loc[exact], "ingtrhog_laboral_semanal_pesos_exacta", "factor_vivienda")
    global_percapita = weighted_distribution(hogares.loc[exact & (hogares["tamanio_hogar"] > 0)], "ingreso_laboral_hogar_percapita_semanal_pesos_exacta", "factor_vivienda")
    observed = exact | hogares["estado_ingtrhog"].eq("TOP_CODE_MAYOR_A_999997")
    audit_rows: list[dict[str, object]] = [
        {"seccion": "definicion_oficial", "indicador": "INGTRHOG", "valor": "Ingresos por trabajo en el hogar", "nota": "Variable derivada: total de percepciones en dinero que las personas ocupadas integrantes del hogar censal declaran recibir por su(s) trabajo(s) en la semana de referencia."},
        {"seccion": "definicion_oficial", "indicador": "unidad_y_periodo", "valor": "pesos; semana de referencia; no mensual", "nota": "No mide ingreso total, disponible ni gasto del hogar."},
        {"seccion": "definicion_oficial", "indicador": "universo", "valor": "viviendas particulares habitadas, salvo locales no construidos para habitación, viviendas móviles y refugios", "nota": "Según diccionario RNM INEGI."},
        {"seccion": "codificacion", "indicador": "INGTRHOG", "valor": "0=no recibe ingresos; 1–999997=ingreso especificado; 999998=>999997 pesos; 999999=no especificado", "nota": "999998 se separa de los estadísticos monetarios exactos; 0 se conserva como valor válido."},
        {"seccion": "vinculacion", "indicador": "personas_60plus_total", "valor": len(older_people), "nota": "EDAD entre 60 y 130; se excluye código 999."},
        {"seccion": "vinculacion", "indicador": "personas_60plus_vinculadas", "valor": linked_people, "nota": "Vinculación por ID_VIV a una sola fila de Viviendas09."},
        {"seccion": "vinculacion", "indicador": "personas_60plus_sin_vinculo", "valor": int(len(older_people) - linked_people), "nota": ""},
        {"seccion": "vinculacion", "indicador": "viviendas_con_60plus", "valor": len(hogares), "nota": "Una fila por ID_VIV; INGTRHOG no se replica por persona."},
        {"seccion": "vinculacion", "indicador": "viviendas_con_multiples_60plus", "valor": int((hogares["n_60plus"] > 1).sum()), "nota": ""},
        {"seccion": "calidad", "indicador": "n_ingtrhog_exactamente_cuantificado", "valor": int(exact.sum()), "nota": "Incluye cero válido; excluye top-code y no especificado para media/percentiles."},
        {"seccion": "calidad", "indicador": "n_ingtrhog_observado_incluye_topcode", "valor": int(observed.sum()), "nota": ""},
        {"seccion": "calidad", "indicador": "n_cero_valido", "valor": int(hogares["estado_ingtrhog"].eq("CERO_VALIDO").sum()), "nota": ""},
        {"seccion": "calidad", "indicador": "n_topcode", "valor": int(hogares["estado_ingtrhog"].eq("TOP_CODE_MAYOR_A_999997").sum()), "nota": "Censurado, no tratado como monto exacto."},
        {"seccion": "calidad", "indicador": "n_no_especificado", "valor": int(hogares["estado_ingtrhog"].eq("NO_ESPECIFICADO").sum()), "nota": "Incluye campo vacío/NA o código 999999."},
        {"seccion": "calidad", "indicador": "cobertura_exacta_ponderada_pct", "valor": pct_weighted(hogares, exact), "nota": "Denominador: todos los hogares 60+."},
        {"seccion": "calidad", "indicador": "cobertura_observada_ponderada_pct", "valor": pct_weighted(hogares, observed), "nota": "Incluye top-code."},
        {"seccion": "distribucion_ponderada", "indicador": "media_ingtrhog_semanal", "valor": global_stats["media"], "nota": "Sólo valores exactos, factor de vivienda."},
        *[{"seccion": "distribucion_ponderada", "indicador": key, "valor": global_stats[key], "nota": "Sólo valores exactos, factor de vivienda."} for key in ("p10", "p25", "p50", "p75", "p90", "p95", "p99", "p995", "maximo")],
        {"seccion": "distribucion_ponderada", "indicador": "mediana_percapita_laboral_semanal", "valor": global_percapita["p50"], "nota": "INGTRHOG exacto / NUMPERS; no equivale a ingreso disponible per cápita."},
        {"seccion": "estructura", "indicador": "masa_cero_ponderada_pct", "valor": pct_weighted(hogares, hogares["estado_ingtrhog"].eq("CERO_VALIDO"), exact), "nota": "Denominador: ingresos exactos."},
    ]
    audit = pd.DataFrame(audit_rows)

    output_cols = ["ID_VIV", "cvegeo_mun", "mun", "nom_mun", "factor_vivienda", "ESTRATO", "UPM", "TIPOHOG", "tamanio_hogar", "n_60plus", "vive_solo_60plus", "ingtrhog_raw", "estado_ingtrhog", "ingtrhog_laboral_semanal_pesos_exacta", "ingreso_laboral_hogar_percapita_semanal_pesos_exacta", "presencia_de_pension_indicador", "estado_pension", "presencia_de_apoyo_indicador", "estado_apoyo", "presencia_de_remesas_indicador", "estado_remesas", "clasificacion_ingtrhog", "clasificacion_transferencias", "clasificacion_estructura", "clasificacion_vive_solo", "clasificacion_uso"]
    hogares[output_cols].sort_values(["mun", "ID_VIV"]).to_csv(OUT / "hogares_60plus_ingreso_descriptivo.csv", index=False, encoding="utf-8-sig")
    summary.to_csv(OUT / "resumen_economico_60plus_alcaldia.csv", index=False, encoding="utf-8-sig")
    audit.to_csv(OUT / "auditoria_ingtrhog.csv", index=False, encoding="utf-8-sig")
    validation_df = pd.DataFrame(validations)
    validation_df.to_csv(OUT / "validaciones_etapa_d_2_1.csv", index=False, encoding="utf-8-sig")

    failed = int((validation_df["estado"] == "FAIL").sum())
    municipal_table = ["| Alcaldía | n hogares 60+ | Mediana semanal | Media semanal | % no especificado | % 60+ viviendo solos |", "|---|---:|---:|---:|---:|---:|"]
    for row in summary.itertuples(index=False):
        municipal_table.append(
            f"| {row.nom_mun} | {row.n_hogares_60plus:,} | ${row.mediana_ingtrhog_semanal_ponderada:,.0f} | ${row.media_ingtrhog_semanal_ponderada:,.0f} | {row.pct_no_especificado_ponderada:.1f}% | {row.pct_personas_60plus_viviendo_solas_ponderada:.1f}% |"
        )
    municipal_table_text = "\n".join(municipal_table)
    report = f"""# ETAPA D.2.1 — Validación descriptiva de INGTRHOG en hogares 60+

## Alcance

Se construyó un universo de **{len(hogares):,}** registros de Viviendas09 con al menos una persona de 60 años o más, vinculados por `ID_VIV`. No se construyó un índice de capacidad de pago, no se integró demanda, ni se modificaron fuentes o etapas previas.

## Definición oficial y alcance analítico

El diccionario RNM de INEGI etiqueta `INGTRHOG` como **Ingresos por trabajo en el hogar** y lo define como el total de percepciones en dinero que las personas ocupadas integrantes del hogar censal declaran recibir por su(s) trabajo(s) en la **semana de referencia**. Está expresado en pesos y **no es mensual**. Su universo es viviendas particulares habitadas, con las exclusiones documentadas en `auditoria_ingtrhog.csv`.

Por tanto, `INGTRHOG` mide exclusivamente recursos laborales del hogar censal: **no mide ingreso total ni ingreso disponible**, y su ausencia o valor cero puede coexistir con pensiones, transferencias, patrimonio, ahorro o apoyo familiar. `INGTRMEN` es distinto: ingreso laboral individual mensual de población ocupada, y no se usa como sustituto de `INGTRHOG`.

La codificación oficial aplicada fue: 0 = no recibe ingresos (cero válido); 1–999997 = monto especificado; 999998 = más de 999,997 pesos (top-code); 999999 = no especificado. Los top-codes se conservan como observados censurados, pero no se incorporan a estadísticas monetarias exactas.

## Vínculo y unidad de análisis

Hay **{len(older_people):,}** personas 60+; **{linked_people:,}** se vincularon a Viviendas09 y **{len(older_people)-linked_people:,}** quedaron sin vínculo. Se observaron **{int((hogares['n_60plus'] > 1).sum()):,}** viviendas con más de una persona 60+. `ID_VIV` es único en Viviendas09 y el registro de vivienda se usa una sola vez: el ingreso no se duplica por cada persona mayor.

El archivo provee un registro `Viviendas09` por `ID_VIV` y `NUMPERS` coincide con el recuento de Personas09 para ese identificador. Se describe prudentemente como vivienda/hogar censal tal como lo entrega el microdato; no existe una clave de hogar separada para desagregar hipotéticos hogares múltiples dentro de una vivienda.

## Calidad y distribución

La cobertura exacta ponderada de `INGTRHOG` es **{pct_weighted(hogares, exact):.2f}%**; la cobertura observada incluyendo top-code es **{pct_weighted(hogares, observed):.2f}%**. Se registran **{int(hogares['estado_ingtrhog'].eq('CERO_VALIDO').sum()):,}** ceros válidos, **{int(hogares['estado_ingtrhog'].eq('NO_ESPECIFICADO').sum()):,}** no especificados y **{int(hogares['estado_ingtrhog'].eq('TOP_CODE_MAYOR_A_999997').sum()):,}** top-codes. La mediana semanal ponderada de los valores exactos es **${global_stats['p50']:,.0f}**, la media es **${global_stats['media']:,.0f}**, P95 **${global_stats['p95']:,.0f}**, P99 **${global_stats['p99']:,.0f}**, P99.5 **${global_stats['p995']:,.0f}** y máximo exacto **${global_stats['maximo']:,.0f}**.

La diferencia media–mediana, los percentiles altos y la masa en cero indican asimetría y ceros estructurales. En análisis exploratorios futuros podría evaluarse una transformación `log1p` para una variable monetaria exacta, pero **no se aplicó** ninguna transformación, winsorización ni truncamiento en esta etapa; tampoco resolvería que el ingreso es parcial.

## Variables complementarias

`vive_solo_60plus` identifica una persona de 60+ en una vivienda de tamaño uno; `n_60plus` cuenta personas mayores y `tamanio_hogar` usa `NUMPERS`. Pensión, apoyo gubernamental y remesas son indicadores de recepción, no montos: pensión usa `INGR_JUBPEN`; apoyo `INGR_AYUGOB`; remesas combina recepción desde otro país o desde otra vivienda del país. Sus códigos se conservaron con estado SI/NO/NO_ESPECIFICADO.

Las categorías de uso son: `INGTRHOG` = RECURSOS_LABORALES y PROXY_CAPACIDAD_ECONOMICA; pensión/apoyo/remesas = TRANSFERENCIA_INDICADOR; composición = ESTRUCTURA_HOGAR; vivir solo = VULNERABILIDAD. Ninguna de ellas se combina en un score.

## Resultados territoriales y limitaciones

`resumen_economico_60plus_alcaldia.csv` contiene las 16 alcaldías, sin ranking, con hogares 60+, distribución ponderada, cobertura, ceros/no especificados, mediana laboral per cápita semanal y los indicadores complementarios. La medida per cápita sólo divide el ingreso laboral semanal exacto entre `NUMPERS`; no representa ingreso disponible per cápita, equivalencia económica ni capacidad de pago.

{municipal_table_text}

Las estimaciones usan `FACTOR` de Viviendas09 para estadísticas de vivienda/hogar y `FACTOR` de Personas09 para el porcentaje de personas mayores viviendo solas. Este descriptivo no incorpora varianza muestral, pobreza, gasto, activos, deudas, precios, ENIGH ni una regla de elegibilidad de mercado.

## Validaciones y trazabilidad

Se ejecutaron {len(validation_df)} validaciones: **{len(validation_df)-failed} PASS** y **{failed} FAIL**. Los hashes SHA-256 de insumos, documentación oficial y salidas se encuentran en `manifest_etapa_d_2_1.json`. La documentación oficial descargada y sus URL se registran allí; no se usó ninguna fuente comercial.
    """
    (OUT / "reporte_etapa_d_2_1.md").write_text(report, encoding="utf-8")
    docs_manifest = [{"ruta": path.relative_to(ROOT).as_posix(), "url": DOC_URLS[path.name], "fecha_descarga": date.today().isoformat(), "sha256": sha256(path)} for path in (DOC_DIR / x for x in DOC_URLS)]
    output_paths = [
        OUT / "hogares_60plus_ingreso_descriptivo.csv", OUT / "resumen_economico_60plus_alcaldia.csv",
        OUT / "auditoria_ingtrhog.csv", OUT / "validaciones_etapa_d_2_1.csv", OUT / "reporte_etapa_d_2_1.md",
        Path(__file__),
    ]
    manifest = {
        "etapa": "D.2.1", "fecha_ejecucion": date.today().isoformat(),
        "insumos": [{"ruta": CENSO_ZIP.relative_to(ROOT).as_posix(), "sha256": sha256(CENSO_ZIP)}],
        "documentacion_oficial": docs_manifest,
        "artefactos_con_hash": [{"ruta": path.relative_to(ROOT).as_posix(), "sha256": sha256(path)} for path in output_paths],
        "notas": ["No se construyó índice ni se integró demanda.", "INGTRHOG se trató como recurso laboral semanal parcial, no como ingreso total.", "El manifiesto no contiene su propio hash para evitar una referencia circular."],
    }
    (OUT / "manifest_etapa_d_2_1.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ETAPA D.2.1 completada: {len(validation_df)-failed} PASS, {failed} FAIL")
    print(f"Hogares/viviendas 60+: {len(hogares):,}; personas 60+: {len(older_people):,}")


if __name__ == "__main__":
    main()

