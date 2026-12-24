from pathlib import Path
import re

import pandas as pd


# Clases SCIAN relacionadas con los servicios que estamos estudiando.
CLAVES_SCIAN = {
    "623111",
    "623112",
    "623311",
    "623312",
    "624121",
    "624122",
}

# Funciona si se ejecuta desde la raíz del proyecto o desde notebooks/.
raiz_proyecto = Path.cwd()
if not (raiz_proyecto / "Data").exists():
    raiz_proyecto = raiz_proyecto.parent

carpeta_denue = raiz_proyecto / "Data" / "raw" / "denue"
archivos = sorted(carpeta_denue.rglob("denue_inegi_09_.csv"))

if not archivos:
    raise FileNotFoundError(f"No se encontraron archivos DENUE en {carpeta_denue}")

for entrada in archivos:
    anio = re.search(r"denue_(\d{4})", str(entrada)).group(1)
    partes_filtradas = []
    filas_originales = 0

    # Se lee por bloques para no cargar todo el CSV en memoria.
    for bloque in pd.read_csv(
        entrada,
        dtype=str,
        encoding="latin-1",
        keep_default_na=False,
        chunksize=100_000,
    ):
        filas_originales += len(bloque)
        codigo = bloque["codigo_act"].str.strip()
        entidad = bloque["cve_ent"].str.strip().str.zfill(2)
        filtro = codigo.isin(CLAVES_SCIAN) & entidad.eq("09")
        partes_filtradas.append(bloque.loc[filtro].copy())

    resultado = pd.concat(partes_filtradas, ignore_index=True)
    salida = entrada.with_name(f"denue_cdmx_adultos_mayores_{anio}.csv")
    resultado.to_csv(salida, index=False, encoding="utf-8")

    print(
        f"{anio}: {filas_originales:,} filas originales -> "
        f"{len(resultado):,} filas guardadas en {salida.name}"
    )
