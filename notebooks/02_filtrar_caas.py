from pathlib import Path

import pandas as pd


CLASE_ADULTOS_MAYORES = "02"
CODIGO_SI_SERVICIO_MEDICO = "5"
CODIGOS_FALTANTES = {"", "999", "9999", "99999", "999999", "9999999"}


def repo_root() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    if (actual.parent / "Data").exists():
        return actual.parent
    raise FileNotFoundError("No encontre la carpeta Data desde la ubicacion actual.")


def limpiar_numero(serie: pd.Series) -> pd.Series:
    texto = serie.astype(str).str.strip()
    texto = texto.mask(texto.isin(CODIGOS_FALTANTES))
    return pd.to_numeric(texto, errors="coerce")


def main() -> None:
    raiz = repo_root()
    entrada = raiz / "Data" / "raw" / "censo_alojamiento" / "TR_ALO_CAAS_09.csv"
    salida_dir = raiz / "Data" / "processed" / "censo_alojamiento"
    salida_dir.mkdir(parents=True, exist_ok=True)

    alojamientos = pd.read_csv(
        entrada,
        dtype=str,
        keep_default_na=False,
        encoding="latin1",
    )
    municipios = (
        alojamientos[["ENT", "NOM_ENT", "MUN", "NOM_MUN"]]
        .loc[lambda df: df["MUN"].astype(str).str.strip().ne("")]
        .drop_duplicates()
        .rename(
            columns={
                "ENT": "cve_ent",
                "NOM_ENT": "entidad",
                "MUN": "cve_mun",
                "NOM_MUN": "municipio",
            }
        )
    )

    adultos_mayores = alojamientos[
        alojamientos["CLASEALOJA"].astype(str).str.zfill(2).eq(CLASE_ADULTOS_MAYORES)
    ].copy()

    adultos_mayores["capacidad"] = limpiar_numero(adultos_mayores["CAPACIDAD"])
    adultos_mayores["camas"] = limpiar_numero(adultos_mayores["CAMAS"])
    adultos_mayores["usuarios_residentes"] = limpiar_numero(
        adultos_mayores["USUARIOS_RES"]
    )
    adultos_mayores["con_servicio_medico"] = (
        adultos_mayores["S_MEDICO"].astype(str).str.strip()
        == CODIGO_SI_SERVICIO_MEDICO
    )

    columnas_detalle = [
        "ID_ALOJAMIENTO",
        "ENT",
        "NOM_ENT",
        "MUN",
        "NOM_MUN",
        "CLASEALOJA",
        "capacidad",
        "camas",
        "usuarios_residentes",
        "con_servicio_medico",
    ]

    detalle = adultos_mayores[columnas_detalle].rename(
        columns={
            "ID_ALOJAMIENTO": "id_alojamiento",
            "ENT": "cve_ent",
            "NOM_ENT": "entidad",
            "MUN": "cve_mun",
            "NOM_MUN": "municipio",
            "CLASEALOJA": "clase_alojamiento",
        }
    )

    resumen = (
        detalle.groupby(["cve_ent", "entidad", "cve_mun", "municipio"], as_index=False)
        .agg(
            alojamientos_adultos_mayores=("id_alojamiento", "count"),
            capacidad_total=("capacidad", "sum"),
            camas_total=("camas", "sum"),
            usuarios_residentes=("usuarios_residentes", "sum"),
            alojamientos_con_servicio_medico=("con_servicio_medico", "sum"),
        )
        .sort_values(["cve_ent", "cve_mun"])
    )

    resumen = municipios.merge(
        resumen,
        on=["cve_ent", "entidad", "cve_mun", "municipio"],
        how="left",
    )
    resumen = resumen.sort_values(["cve_ent", "cve_mun"]).reset_index(drop=True)

    columnas_enteras = [
        "alojamientos_adultos_mayores",
        "capacidad_total",
        "camas_total",
        "usuarios_residentes",
        "alojamientos_con_servicio_medico",
    ]
    resumen[columnas_enteras] = resumen[columnas_enteras].fillna(0).astype("int64")

    resumen["ocupacion_estimada"] = (
        resumen["usuarios_residentes"].where(resumen["capacidad_total"].gt(0))
        / resumen["capacidad_total"].where(resumen["capacidad_total"].gt(0))
    )
    resumen["pct_con_servicio_medico"] = (
        resumen["alojamientos_con_servicio_medico"]
        .where(resumen["alojamientos_adultos_mayores"].gt(0))
        / resumen["alojamientos_adultos_mayores"].where(
            resumen["alojamientos_adultos_mayores"].gt(0)
        )
    )
    resumen["ocupacion_estimada"] = resumen["ocupacion_estimada"].round(6)
    resumen["pct_con_servicio_medico"] = resumen["pct_con_servicio_medico"].round(6)

    resumen = resumen[
        [
            "cve_ent",
            "entidad",
            "cve_mun",
            "municipio",
            "alojamientos_adultos_mayores",
            "capacidad_total",
            "camas_total",
            "usuarios_residentes",
            "ocupacion_estimada",
            "pct_con_servicio_medico",
        ]
    ]

    detalle.to_csv(
        salida_dir / "caas_adultos_mayores_detalle.csv",
        index=False,
        encoding="utf-8-sig",
    )
    resumen.to_csv(
        salida_dir / "caas_adultos_mayores_municipio.csv",
        index=False,
        encoding="utf-8-sig",
    )

    print(f"Alojamientos filtrados: {len(detalle)}")
    print(f"Municipios en resumen: {len(resumen)}")
    print(salida_dir / "caas_adultos_mayores_municipio.csv")


if __name__ == "__main__":
    main()
