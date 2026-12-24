from pathlib import Path

import numpy as np
import pandas as pd


ANIOS_DENUE = [2019, 2022, 2024, 2026]
HORIZONTES = {
    1: 2027,
    3: 2029,
    5: 2031,
}

PESOS = {
    1: {"poblacion": 0.40, "servicios": 0.35, "economia": 0.25},
    3: {"poblacion": 0.50, "servicios": 0.30, "economia": 0.20},
    5: {"poblacion": 0.60, "servicios": 0.25, "economia": 0.15},
}

MARGEN_INTERVALO = {
    1: 0.08,
    3: 0.12,
    5: 0.16,
}


def repo_root() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    if (actual.parent / "Data").exists():
        return actual.parent
    raise FileNotFoundError("No encontre la carpeta Data desde la ubicacion actual.")


def limpiar_numero(serie: pd.Series) -> pd.Series:
    texto = serie.astype(str).str.strip()
    texto = texto.replace({"*": np.nan, "N/A": np.nan, "nan": np.nan, "": np.nan})
    return pd.to_numeric(texto, errors="coerce")


def minmax(serie: pd.Series, invertir: bool = False) -> pd.Series:
    valores = pd.to_numeric(serie, errors="coerce")
    minimo = valores.min()
    maximo = valores.max()
    if pd.isna(minimo) or pd.isna(maximo) or maximo == minimo:
        resultado = pd.Series(0.5, index=serie.index)
    else:
        resultado = (valores - minimo) / (maximo - minimo)
    if invertir:
        resultado = 1 - resultado
    return resultado.fillna(0.5).clip(0, 1)


def crecimiento(valor_final, valor_inicial):
    if pd.isna(valor_inicial) or valor_inicial == 0:
        return pd.NA
    return valor_final / valor_inicial - 1


def tendencia(valor):
    if pd.isna(valor):
        return "sin dato"
    if valor > 0.05:
        return "aumenta"
    if valor < -0.05:
        return "disminuye"
    return "estable"


def categoria(score):
    if score >= 0.67:
        return "alta"
    if score >= 0.34:
        return "media"
    return "baja"


def cargar_geografia(raiz: Path) -> pd.DataFrame:
    ruta = raiz / "Data" / "processed" / "geoestadistico" / "cdmx_municipality.json"
    geo = pd.read_json(ruta)
    zonas = pd.json_normalize(geo["zones"])
    return zonas.rename(
        columns={
            "official_code": "cvegeo_mun",
            "name": "municipio",
        }
    )[["zone_id", "cvegeo_mun", "municipio"]]


def preparar_censo(raiz: Path) -> pd.DataFrame:
    ruta = raiz / "Data" / "raw" / "censo_poblacion_2020" / "RESAGEBURB_09CSV20.csv"
    columnas = [
        "ENTIDAD",
        "MUN",
        "LOC",
        "AGEB",
        "MZA",
        "POBTOT",
        "POBFEM",
        "POBMAS",
        "P_60YMAS",
        "P_60YMAS_F",
        "P_60YMAS_M",
        "POB65_MAS",
        "PCON_DISC",
        "PCDISC_MOT",
        "PCON_LIMI",
        "PCLIM_MOT2",
    ]
    datos = pd.read_csv(ruta, dtype=str, usecols=columnas, encoding="utf-8-sig")

    ageb = datos[
        (datos["ENTIDAD"] == "09")
        & (datos["MUN"] != "000")
        & (datos["LOC"] != "0000")
        & (datos["AGEB"] != "0000")
        & (datos["MZA"] == "000")
    ].copy()

    for columna in columnas[5:]:
        ageb[columna] = limpiar_numero(ageb[columna]).fillna(0)

    resumen = ageb.groupby("MUN", as_index=False)[columnas[5:]].sum()
    resumen["cve_ent"] = "09"
    resumen["cve_mun"] = resumen["MUN"].astype(str).str.zfill(3)
    resumen["cvegeo_mun"] = resumen["cve_ent"] + resumen["cve_mun"]

    return resumen.rename(
        columns={
            "POBTOT": "poblacion_total_2020",
            "POBFEM": "poblacion_femenina_2020",
            "POBMAS": "poblacion_masculina_2020",
            "P_60YMAS": "poblacion_60_mas_2020",
            "P_60YMAS_F": "poblacion_60_mas_femenina_2020",
            "P_60YMAS_M": "poblacion_60_mas_masculina_2020",
            "POB65_MAS": "poblacion_65_mas_2020",
            "PCON_DISC": "poblacion_con_discapacidad_2020",
            "PCDISC_MOT": "poblacion_discapacidad_motriz_2020",
            "PCON_LIMI": "poblacion_con_limitacion_2020",
            "PCLIM_MOT2": "poblacion_limitacion_motriz_2020",
        }
    ).drop(columns=["MUN"])


def preparar_proyecciones(raiz: Path) -> pd.DataFrame:
    ruta = raiz / "Data" / "raw" / "proyecciones" / "pobproy_inddemo.csv"
    datos = pd.read_csv(ruta, encoding="utf-8-sig")
    datos = datos[(datos["CLAVE_ENT"] == 9) & (datos["ANO"].isin([2020, 2026, 2027, 2029, 2031]))].copy()
    datos["cvegeo_mun"] = datos["CLAVE"].astype(int).astype(str).str.zfill(5)

    columnas_valor = [
        "POB_60_MAS",
        "POB_65_MAS",
        "EDAD_MED",
        "IND_ENV_60",
        "IND_ENV_65",
        "RAZ_DEP",
    ]
    tabla = datos.pivot(index="cvegeo_mun", columns="ANO", values=columnas_valor)
    tabla.columns = [f"{columna.lower()}_{anio}" for columna, anio in tabla.columns]
    tabla = tabla.reset_index()

    for horizonte, anio in HORIZONTES.items():
        tabla[f"crecimiento_60_mas_{horizonte}y"] = [
            crecimiento(final, inicial)
            for final, inicial in zip(tabla[f"pob_60_mas_{anio}"], tabla["pob_60_mas_2026"])
        ]
        tabla[f"crecimiento_65_mas_{horizonte}y"] = [
            crecimiento(final, inicial)
            for final, inicial in zip(tabla[f"pob_65_mas_{anio}"], tabla["pob_65_mas_2026"])
        ]

    return tabla


def preparar_denue(raiz: Path) -> pd.DataFrame:
    carpeta = raiz / "Data" / "processed" / "denue"
    registros = []
    for anio in ANIOS_DENUE:
        ruta = carpeta / f"denue_cdmx_adultos_mayores_{anio}_limpio.csv"
        datos = pd.read_csv(
            ruta,
            encoding="utf-8-sig",
            dtype={"Cve_Ent": str, "Cve_Mun": str, "Codigo_SCIAN": str},
        )
        datos["cve_ent"] = datos["Cve_Ent"].str.zfill(2)
        datos["cve_mun"] = datos["Cve_Mun"].str.zfill(3)
        datos["cvegeo_mun"] = datos["cve_ent"] + datos["cve_mun"]
        datos["es_residencia_mayores"] = datos["Codigo_SCIAN"].isin(["623311", "623312"]).astype(int)
        registros.append(
            datos.groupby("cvegeo_mun", as_index=False).agg(
                **{
                    f"denue_establecimientos_{anio}": ("ID", "count"),
                    f"denue_publicos_{anio}": ("Es_Publico", "sum"),
                    f"denue_tamanio_promedio_{anio}": ("Tamanio_Numerico", "mean"),
                    f"denue_residencias_mayores_{anio}": ("es_residencia_mayores", "sum"),
                }
            )
        )

    tabla = registros[0]
    for registro in registros[1:]:
        tabla = tabla.merge(registro, on="cvegeo_mun", how="outer")
    tabla = tabla.fillna(0)

    anios = np.array(ANIOS_DENUE)
    predicciones = []
    for _, fila in tabla.iterrows():
        y = np.array([fila[f"denue_establecimientos_{anio}"] for anio in ANIOS_DENUE], dtype=float)
        pendiente, intercepto = np.polyfit(anios, y, 1)
        actual = fila["denue_establecimientos_2026"]
        prediccion = {"cvegeo_mun": fila["cvegeo_mun"], "denue_pendiente_anual": pendiente}
        for horizonte, anio in HORIZONTES.items():
            estimado = max(0, pendiente * anio + intercepto)
            prediccion[f"denue_establecimientos_pred_{horizonte}y"] = estimado
            prediccion[f"denue_crecimiento_pred_{horizonte}y"] = crecimiento(estimado, actual)
        predicciones.append(prediccion)

    return tabla.merge(pd.DataFrame(predicciones), on="cvegeo_mun", how="left")


def preparar_caas(raiz: Path) -> pd.DataFrame:
    ruta = raiz / "Data" / "processed" / "censo_alojamiento" / "caas_adultos_mayores_municipio.csv"
    datos = pd.read_csv(ruta, encoding="utf-8-sig")
    datos["cve_ent"] = datos["cve_ent"].astype(int).astype(str).str.zfill(2)
    datos["cve_mun"] = datos["cve_mun"].astype(int).astype(str).str.zfill(3)
    datos["cvegeo_mun"] = datos["cve_ent"] + datos["cve_mun"]
    return datos.drop(columns=["cve_ent", "cve_mun", "entidad", "municipio"])


def preparar_economia(raiz: Path) -> pd.DataFrame:
    ruta = (
        raiz
        / "Data"
        / "processed"
        / "censos_economicos"
        / "economia_adultos_mayores_alcaldia_2019_2024.csv"
    )
    return pd.read_csv(ruta, encoding="utf-8-sig", dtype={"cvegeo_mun": str})


def agregar_scores(tabla: pd.DataFrame) -> pd.DataFrame:
    tabla = tabla.copy()

    tabla["servicios_por_10k_65_2026"] = (
        tabla["denue_establecimientos_2026"] / tabla["pob_65_mas_2026"] * 10_000
    ).replace([np.inf, -np.inf], np.nan)
    tabla["camas_por_10k_65"] = (
        tabla["camas_total"] / tabla["pob_65_mas_2026"] * 10_000
    ).replace([np.inf, -np.inf], np.nan)
    tabla["brecha_servicios_2026"] = (
        tabla["pob_65_mas_2026"] / (tabla["denue_establecimientos_2026"] + 1)
    ).replace([np.inf, -np.inf], np.nan)

    tabla["score_economia"] = (
        0.30 * minmax(tabla["produccion_bruta_total_cambio_pct"])
        + 0.25 * minmax(tabla["remuneraciones_cambio_pct"])
        + 0.20 * minmax(tabla["ue_cambio_pct"])
        + 0.15 * minmax(tabla["utilidad_cambio_pct"])
        + 0.10 * minmax(tabla["remuneracion_por_persona_2024"])
    ).clip(0, 1)

    for horizonte in HORIZONTES:
        tabla[f"score_poblacion_{horizonte}y"] = (
            0.40 * minmax(tabla[f"crecimiento_65_mas_{horizonte}y"])
            + 0.30 * minmax(tabla[f"crecimiento_60_mas_{horizonte}y"])
            + 0.20 * minmax(tabla[f"ind_env_65_{HORIZONTES[horizonte]}"])
            + 0.10 * minmax(tabla[f"raz_dep_{HORIZONTES[horizonte]}"])
        ).clip(0, 1)

        tabla[f"score_servicios_{horizonte}y"] = (
            0.45 * minmax(tabla["brecha_servicios_2026"])
            + 0.25 * minmax(tabla["ocupacion_estimada"])
            + 0.15 * minmax(tabla[f"denue_crecimiento_pred_{horizonte}y"], invertir=True)
            + 0.15 * minmax(tabla["servicios_por_10k_65_2026"], invertir=True)
        ).clip(0, 1)

        pesos = PESOS[horizonte]
        tabla[f"probabilidad_oportunidad_{horizonte}y"] = (
            pesos["poblacion"] * tabla[f"score_poblacion_{horizonte}y"]
            + pesos["servicios"] * tabla[f"score_servicios_{horizonte}y"]
            + pesos["economia"] * tabla["score_economia"]
        ).clip(0, 1)
        tabla[f"intervalo_bajo_{horizonte}y"] = (
            tabla[f"probabilidad_oportunidad_{horizonte}y"] - MARGEN_INTERVALO[horizonte]
        ).clip(0, 1)
        tabla[f"intervalo_alto_{horizonte}y"] = (
            tabla[f"probabilidad_oportunidad_{horizonte}y"] + MARGEN_INTERVALO[horizonte]
        ).clip(0, 1)
        tabla[f"categoria_oportunidad_{horizonte}y"] = tabla[
            f"probabilidad_oportunidad_{horizonte}y"
        ].apply(categoria)
        tabla[f"tendencia_poblacion_{horizonte}y"] = tabla[
            f"crecimiento_65_mas_{horizonte}y"
        ].apply(tendencia)
        tabla[f"tendencia_servicios_{horizonte}y"] = tabla[
            f"denue_crecimiento_pred_{horizonte}y"
        ].apply(tendencia)

    return tabla


def main():
    raiz = repo_root()
    carpeta_salida = raiz / "Data" / "processed" / "prediccion"
    carpeta_salida.mkdir(parents=True, exist_ok=True)
    carpeta_censo = raiz / "Data" / "processed" / "censo_poblacional"
    carpeta_proyecciones = raiz / "Data" / "processed" / "proyecciones"
    carpeta_censo.mkdir(parents=True, exist_ok=True)
    carpeta_proyecciones.mkdir(parents=True, exist_ok=True)

    geo = cargar_geografia(raiz)
    censo = preparar_censo(raiz)
    proyecciones = preparar_proyecciones(raiz)
    denue = preparar_denue(raiz)
    caas = preparar_caas(raiz)
    economia = preparar_economia(raiz)

    censo.to_csv(
        carpeta_censo / "censo2020_alcaldia_variables_modelo.csv",
        index=False,
        encoding="utf-8-sig",
    )
    proyecciones.to_csv(
        carpeta_proyecciones / "proyecciones_alcaldia_variables_modelo.csv",
        index=False,
        encoding="utf-8-sig",
    )

    tabla = (
        geo.merge(censo, on="cvegeo_mun", how="left")
        .merge(proyecciones, on="cvegeo_mun", how="left")
        .merge(denue, on="cvegeo_mun", how="left")
        .merge(caas, on="cvegeo_mun", how="left")
        .merge(economia.drop(columns=["cve_ent", "cve_mun", "municipio"], errors="ignore"), on="cvegeo_mun", how="left")
    )

    columnas_numericas = tabla.select_dtypes(include=["number"]).columns
    tabla[columnas_numericas] = tabla[columnas_numericas].fillna(0)
    tabla = agregar_scores(tabla)

    salida_ancha = carpeta_salida / "prediccion_alcaldia_base.csv"
    tabla.to_csv(salida_ancha, index=False, encoding="utf-8-sig")

    filas = []
    columnas_base = ["zone_id", "cvegeo_mun", "municipio"]
    for _, fila in tabla.iterrows():
        for horizonte, anio_objetivo in HORIZONTES.items():
            filas.append(
                {
                    **{columna: fila[columna] for columna in columnas_base},
                    "horizonte_anios": horizonte,
                    "anio_objetivo": anio_objetivo,
                    "probabilidad_oportunidad": fila[f"probabilidad_oportunidad_{horizonte}y"],
                    "intervalo_bajo": fila[f"intervalo_bajo_{horizonte}y"],
                    "intervalo_alto": fila[f"intervalo_alto_{horizonte}y"],
                    "categoria_oportunidad": fila[f"categoria_oportunidad_{horizonte}y"],
                    "score_poblacion": fila[f"score_poblacion_{horizonte}y"],
                    "score_servicios": fila[f"score_servicios_{horizonte}y"],
                    "score_economia": fila["score_economia"],
                    "tendencia_poblacion": fila[f"tendencia_poblacion_{horizonte}y"],
                    "tendencia_servicios": fila[f"tendencia_servicios_{horizonte}y"],
                    "poblacion_65_mas_base": fila["pob_65_mas_2026"],
                    "poblacion_65_mas_objetivo": fila[f"pob_65_mas_{anio_objetivo}"],
                    "denue_establecimientos_base": fila["denue_establecimientos_2026"],
                    "denue_establecimientos_objetivo": fila[f"denue_establecimientos_pred_{horizonte}y"],
                    "servicios_por_10k_65_2026": fila["servicios_por_10k_65_2026"],
                    "camas_por_10k_65": fila["camas_por_10k_65"],
                    "ocupacion_estimada": fila["ocupacion_estimada"],
                    "produccion_bruta_total_cambio_pct": fila["produccion_bruta_total_cambio_pct"],
                    "remuneraciones_cambio_pct": fila["remuneraciones_cambio_pct"],
                    "ue_cambio_pct": fila["ue_cambio_pct"],
                }
            )

    salida_larga = carpeta_salida / "prediccion_alcaldia_horizontes.csv"
    pd.DataFrame(filas).to_csv(salida_larga, index=False, encoding="utf-8-sig")

    print(f"Tabla base guardada: {salida_ancha}")
    print(f"Tabla por horizontes guardada: {salida_larga}")
    print(f"Alcaldias: {len(tabla)}")
    print(f"Filas por horizonte: {len(filas)}")


if __name__ == "__main__":
    main()
