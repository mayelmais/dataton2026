from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

import csv


# Ramas SCIAN relacionadas con servicios para personas adultas mayores.
RAMAS_SCIAN = {
    "6231",
    "6233",
    "6241",
}

# Clases SCIAN exactas solicitadas.
CLAVES_SCIAN = {
    "623111",
    "623311",
    "624121",
}

COLUMNAS_SALIDA = [
    "E04",  # municipio/alcaldia
    "RAMA",
    "CODIGO",  # codigo de identificacion de las actividades economicas
    "UE",  # clave de unidad economica
    "A111A",  # produccion bruta total (millones de pesos)
    "A700A",  # total de gastos
    "A800A",  # total de ingresos
    "H001A",
    "J000A",
    "UTILIDAD",
]

COLUMNAS_ENTRADA = [
    "E04",
    "RAMA",
    "CODIGO",
    "UE",
    "A111A",
    "A700A",
    "A800A",
    "H001A",
    "J000A",
]

COLUMNAS_REQUERIDAS = COLUMNAS_ENTRADA + ["ID_ESTRATO"]


def calcular_utilidad(total_ingresos, total_gastos):
    if not total_ingresos or not total_gastos:
        return ""

    try:
        utilidad = Decimal(total_ingresos) - Decimal(total_gastos)
    except InvalidOperation:
        return ""

    return format(utilidad.normalize(), "f")


# Funciona si se ejecuta desde la raiz del proyecto o desde notebooks/.
raiz_proyecto = Path.cwd()
if not (raiz_proyecto / "Data").exists():
    raiz_proyecto = raiz_proyecto.parent

entrada = (
    raiz_proyecto
    / "Data"
    / "raw"
    / "censos_economicos"
    / "2019"
    / "tr_ce_cdmx_2019.csv"
)
salida = (
    raiz_proyecto
    / "Data"
    / "modelo_economia"
    / "parciales"
    / "tr_ce_cdmx_adultos_mayores_2019.csv"
)
salida.parent.mkdir(parents=True, exist_ok=True)
salida_temporal = salida.with_suffix(salida.suffix + ".tmp")

if not entrada.exists():
    raise FileNotFoundError(f"No se encontro el archivo de entrada: {entrada}")

filas_originales = 0
filas_por_rama = 0
filas_sin_estrato = 0
conteo_rama = Counter()
conteo_codigo = Counter()
codigos_vacios = 0
e04_total_cdmx = 0

with entrada.open("r", newline="", encoding="utf-8-sig") as archivo_entrada:
    lector = csv.DictReader(archivo_entrada)
    faltantes = [col for col in COLUMNAS_REQUERIDAS if col not in lector.fieldnames]
    if faltantes:
        raise ValueError(
            "Faltan columnas requeridas en el archivo de entrada: "
            + ", ".join(faltantes)
        )

    with salida_temporal.open("w", newline="", encoding="utf-8") as archivo_salida:
        escritor = csv.DictWriter(archivo_salida, fieldnames=COLUMNAS_SALIDA)
        escritor.writeheader()

        for fila in lector:
            filas_originales += 1

            rama = fila["RAMA"].strip()
            if rama not in RAMAS_SCIAN:
                continue
            filas_por_rama += 1

            if fila["ID_ESTRATO"].strip():
                continue
            filas_sin_estrato += 1

            fila_limpia = {col: fila[col].strip() for col in COLUMNAS_ENTRADA}
            fila_limpia["UTILIDAD"] = calcular_utilidad(
                fila_limpia["A800A"], fila_limpia["A700A"]
            )

            if not fila_limpia["E04"]:
                fila_limpia["E04"] = "1"
                e04_total_cdmx += 1

            if fila_limpia["CODIGO"] not in CLAVES_SCIAN:
                fila_limpia["CODIGO"] = ""
                codigos_vacios += 1
            else:
                conteo_codigo[fila_limpia["CODIGO"]] += 1

            conteo_rama[fila_limpia["RAMA"]] += 1
            escritor.writerow(fila_limpia)

try:
    salida_temporal.replace(salida)
except PermissionError as error:
    raise PermissionError(
        "No se pudo reemplazar el archivo de salida. "
        "Cierra el CSV si esta abierto en Excel u otra aplicacion y vuelve a ejecutar."
    ) from error

print(f"Filas originales: {filas_originales:,}")
print(f"Filas filtradas por RAMA {sorted(RAMAS_SCIAN)}: {filas_por_rama:,}")
print(f"Filas finales sin estrato: {filas_sin_estrato:,}")
print("Conteo por RAMA:")
for rama, total in sorted(conteo_rama.items()):
    print(f"  {rama}: {total:,}")
print("Conteo por CODIGO exacto conservado:")
for codigo, total in sorted(conteo_codigo.items()):
    print(f"  {codigo}: {total:,}")
print(f"CODIGO vacio por regla de ramas: {codigos_vacios:,}")
print(f"Filas con E04 = 1 (total CDMX): {e04_total_cdmx:,}")
print(f"Archivo guardado: {salida}")
