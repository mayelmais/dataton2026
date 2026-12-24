from pathlib import Path

import pandas as pd


COLUMNAS_NUMERICAS = ["UE", "A111A", "A700A", "A800A", "H001A", "J000A", "UTILIDAD"]

RENOMBRES_METRICAS = {
    "UE": "ue",
    "A111A": "produccion_bruta_total",
    "A700A": "gastos_totales",
    "A800A": "ingresos_totales",
    "H001A": "personal_ocupado_total",
    "J000A": "remuneraciones",
    "UTILIDAD": "utilidad",
}

NOMBRES_ALCALDIAS = {
    2: "Azcapotzalco",
    3: "Coyoacán",
    4: "Cuajimalpa de Morelos",
    5: "Gustavo A. Madero",
    6: "Iztacalco",
    7: "Iztapalapa",
    8: "La Magdalena Contreras",
    9: "Milpa Alta",
    10: "Álvaro Obregón",
    11: "Tláhuac",
    12: "Tlalpan",
    13: "Xochimilco",
    14: "Benito Juárez",
    15: "Cuauhtémoc",
    16: "Miguel Hidalgo",
    17: "Venustiano Carranza",
}


def repo_root() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    if (actual.parent / "Data").exists():
        return actual.parent
    raise FileNotFoundError("No encontre la carpeta Data desde la ubicacion actual.")


def cargar_anio(ruta: Path, anio: int) -> pd.DataFrame:
    datos = pd.read_csv(ruta, encoding="utf-8-sig")
    datos["E04"] = pd.to_numeric(datos["E04"], errors="coerce")

    # E04 = 1 representa el total de CDMX. Se excluye para no duplicar conteos
    # cuando se modela por alcaldia.
    datos = datos[datos["E04"].between(2, 17)].copy()

    for columna in COLUMNAS_NUMERICAS:
        datos[columna] = pd.to_numeric(datos[columna], errors="coerce").fillna(0)

    resumen = datos.groupby("E04", as_index=False)[COLUMNAS_NUMERICAS].sum()
    resumen["anio"] = anio
    return resumen


def cambio_pct(valor_final, valor_inicial):
    if pd.isna(valor_inicial) or valor_inicial == 0:
        return pd.NA
    return valor_final / valor_inicial - 1


def main():
    raiz = repo_root()
    parciales = raiz / "Data" / "modelo_economia" / "parciales"
    finales = raiz / "Data" / "modelo_economia" / "finales"
    finales.mkdir(parents=True, exist_ok=True)
    ruta_2019 = parciales / "tr_ce_cdmx_adultos_mayores_2019.csv"
    ruta_2024 = parciales / "tr_ce_cdmx_adultos_mayores_2024.csv"
    salida = finales / "economia_adultos_mayores_alcaldia_2019_2024.csv"

    datos_2019 = cargar_anio(ruta_2019, 2019)
    datos_2024 = cargar_anio(ruta_2024, 2024)

    tabla = datos_2019.merge(
        datos_2024,
        on="E04",
        how="outer",
        suffixes=("_2019", "_2024"),
    ).sort_values("E04")

    tabla["cve_ent"] = "09"
    tabla["cve_mun"] = tabla["E04"].astype(int).astype(str).str.zfill(3)
    tabla["cvegeo_mun"] = tabla["cve_ent"] + tabla["cve_mun"]
    tabla["municipio"] = tabla["E04"].astype(int).map(NOMBRES_ALCALDIAS)

    columnas_salida = ["cve_ent", "cve_mun", "cvegeo_mun", "municipio"]

    for columna_original, nombre_limpio in RENOMBRES_METRICAS.items():
        col_2019 = f"{columna_original}_2019"
        col_2024 = f"{columna_original}_2024"
        tabla[f"{nombre_limpio}_2019"] = tabla[col_2019]
        tabla[f"{nombre_limpio}_2024"] = tabla[col_2024]
        tabla[f"{nombre_limpio}_cambio_abs"] = tabla[col_2024] - tabla[col_2019]
        tabla[f"{nombre_limpio}_cambio_pct"] = [
            cambio_pct(final, inicial)
            for final, inicial in zip(tabla[col_2024], tabla[col_2019])
        ]
        columnas_salida.extend(
            [
                f"{nombre_limpio}_2019",
                f"{nombre_limpio}_2024",
                f"{nombre_limpio}_cambio_abs",
                f"{nombre_limpio}_cambio_pct",
            ]
        )

    tabla["remuneracion_por_persona_2019"] = (
        tabla["J000A_2019"] / tabla["H001A_2019"]
    ).where(tabla["H001A_2019"] != 0)
    tabla["remuneracion_por_persona_2024"] = (
        tabla["J000A_2024"] / tabla["H001A_2024"]
    ).where(tabla["H001A_2024"] != 0)
    tabla["remuneracion_por_persona_cambio_abs"] = (
        tabla["remuneracion_por_persona_2024"]
        - tabla["remuneracion_por_persona_2019"]
    )
    tabla["remuneracion_por_persona_cambio_pct"] = [
        cambio_pct(final, inicial)
        for final, inicial in zip(
            tabla["remuneracion_por_persona_2024"],
            tabla["remuneracion_por_persona_2019"],
        )
    ]
    columnas_salida.extend(
        [
            "remuneracion_por_persona_2019",
            "remuneracion_por_persona_2024",
            "remuneracion_por_persona_cambio_abs",
            "remuneracion_por_persona_cambio_pct",
        ]
    )

    tabla = tabla[columnas_salida]
    tabla.to_csv(salida, index=False, encoding="utf-8-sig")

    print(f"Alcaldias guardadas: {len(tabla)}")
    print(f"Columnas guardadas: {len(tabla.columns)}")
    print(f"Archivo guardado: {salida}")


if __name__ == "__main__":
    main()
