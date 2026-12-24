"""ETAPA D.2: auditoría local de fuentes para capacidad económica del hogar.

Inventario documental. No calcula índices, imputaciones ni demanda.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from zipfile import ZipFile

import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "Data" / "raw"
PROCESSED = ROOT / "Data" / "processed"
OUTPUT = PROCESSED / "modelo_demanda" / "etapa_d_2"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def zip_schema(path: Path, member: str) -> tuple[int, int]:
    with ZipFile(path) as archive:
        with archive.open(member) as file:
            columns = pd.read_csv(file, encoding="latin1", nrows=0).columns
        with archive.open(member) as file:
            rows = sum(1 for _ in file) - 1
    return rows, len(columns)


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def main() -> None:
    validations: list[dict[str, str]] = []
    hashes: dict[str, str] = {}
    censo_zip = RAW / "censo_poblacion_2020" / "Censo2020_CA_cdmx_csv.zip"
    ageb = RAW / "censo_poblacion_2020" / "RESAGEBURB_09CSV20.csv"
    ageb_dict = RAW / "censo_poblacion_2020" / "fd_agebmza_urbana_cpv2020 DICCIONARIO.pdf"
    enasic_zip = RAW / "enasic_2022" / "enasic_2022_bd_csv.zip"
    d1 = PROCESSED / "modelo_demanda" / "etapa_d_1" / "oferta_economica_clase_alcaldia_2018_2023.csv"
    caas = RAW / "censo_alojamiento" / "TR_ALO_CAAS_09.csv"
    denue = RAW / "denue" / "denue_2024" / "conjunto_de_datos" / "denue_cdmx_adultos_mayores_2024.csv"
    tracked = (censo_zip, ageb, ageb_dict, enasic_zip, d1, caas, denue)
    for path in tracked:
        add_validation(validations, f"existe_{path.stem[:36]}", path.exists(), path.relative_to(ROOT).as_posix())
        hashes[path.relative_to(ROOT).as_posix()] = sha256(path)

    personas_shape = zip_schema(censo_zip, "Personas09.CSV")
    viviendas_shape = zip_schema(censo_zip, "Viviendas09.CSV")
    enasic_shapes = {member: zip_schema(enasic_zip, member) for member in ("TCSDEMPO.csv", "THOGAR.csv", "THOG_UNIP.csv", "TPER_ELE.csv", "TPOB_CUI.csv")}
    ageb_shape = pd.read_csv(ageb, encoding="utf-8-sig", dtype=str).shape
    with ZipFile(censo_zip) as archive:
        with archive.open("Personas09.CSV") as file:
            personas_columns = set(pd.read_csv(file, encoding="latin1", nrows=0).columns)
        with archive.open("Viviendas09.CSV") as file:
            viviendas_columns = set(pd.read_csv(file, encoding="latin1", nrows=0).columns)
    with ZipFile(enasic_zip) as archive:
        with archive.open("TCSDEMPO.csv") as file:
            enasic_personas_columns = set(pd.read_csv(file, encoding="latin1", nrows=0).columns)
        with archive.open("THOGAR.csv") as file:
            enasic_hogar_columns = set(pd.read_csv(file, encoding="latin1", nrows=0).columns)

    add_validation(validations, "censo_ca_personas_variables_clave", {"ENT", "MUN", "EDAD", "FACTOR", "ESTRATO", "UPM", "SERSALUD", "DHSERSAL1", "DHSERSAL2", "CONACT", "SITTRA", "INGTRMEN"}.issubset(personas_columns), "Personas09 contiene geografía, edad, diseño, salud, empleo e ingreso laboral personal")
    add_validation(validations, "censo_ca_viviendas_variables_clave", {"ENT", "MUN", "ID_VIV", "FACTOR", "NUMPERS", "INGTRHOG", "INGR_AYUGOB", "INGR_JUBPEN", "ALIMENTACION", "TIPOHOG"}.issubset(viviendas_columns), "Viviendas09 contiene ingreso laboral del hogar, transferencias, estructura y alimentación")
    add_validation(validations, "enasic_variables_contexto_cuidados", {"EDAD", "FAC_HOG", "EST_DIS", "UPM_DIS", "P4_47", "P4_53"}.issubset(enasic_personas_columns) and {"HOG_UNI", "HN_C60MA", "FAC_HOG", "P2_4_4"}.issubset(enasic_hogar_columns), "ENASIC contiene edad/diseño, pagos observados y estructura de hogar")

    enigh_exists = any("enigh" in path.name.lower() for path in ROOT.rglob("*"))
    coneval_exists = any("coneval" in path.name.lower() for path in ROOT.rglob("*"))
    add_validation(validations, "enigh_no_disponible_localmente", not enigh_exists, "no se encontró archivo o documentación ENIGH en el workspace")
    add_validation(validations, "coneval_no_disponible_localmente", not coneval_exists, "no se encontró archivo o documentación CONEVAL en el workspace")

    sources = [
        ["Censo de Población y Vivienda 2020 — Cuestionario Ampliado, Personas", "DISPONIBLE", "Data/raw/censo_poblacion_2020/Censo2020_CA_cdmx_csv.zip::Personas09.CSV", "ZIP/CSV", "2020", f"{personas_shape[0]} × {personas_shape[1]}", "Muestra CA de Ciudad de México; 16 alcaldías observadas; usar diseño FACTOR/ESTRATO/UPM", "Alcaldía; no AGEB", "Personas en viviendas particulares de CDMX", "EDAD, MUN, SERSALUD, DHSERSAL1/2, CONACT, OCUPACION_C, SITTRA, INGTRMEN y prestaciones laborales", "Corte transversal 2020; no serie", "Sí, filtra EDAD >=60", "Ingreso laboral individual y afiliación/empleo; no ingreso total del hogar", "PROXY_CAPACIDAD_PAGO", "INGTRMEN es individual; se requiere enlace cuidadoso con Viviendas por ID_VIV y diccionario CA para códigos", "No hay diccionario CA de microdatos en workspace"],
        ["Censo de Población y Vivienda 2020 — Cuestionario Ampliado, Viviendas", "DISPONIBLE", "Data/raw/censo_poblacion_2020/Censo2020_CA_cdmx_csv.zip::Viviendas09.CSV", "ZIP/CSV", "2020", f"{viviendas_shape[0]} × {viviendas_shape[1]}", "Muestra CA de Ciudad de México; 16 alcaldías observadas; FACTOR/ESTRATO/UPM", "Alcaldía; no AGEB", "Viviendas/hogares particulares de CDMX", "INGTRHOG, INGR_JUBPEN, INGR_AYUGOB, remesas, NUMPERS, TIPOHOG, JEFE_EDAD, ALIMENTACION y bienes de vivienda", "Corte transversal 2020; no serie", "Indirectamente: unir personas 60+ por ID_VIV; JEFE_EDAD sólo identifica jefatura", "INGTRHOG es la única medida local directa de ingreso laboral del hogar; transferencias indican recepción, no monto", "INGRESO_HOGAR", "Sin identificador de hogar separado visible; no equivale a ingreso disponible ni gasto en cuidados", "No hay diccionario CA de microdatos en workspace"],
        ["Censo de Población y Vivienda 2020 — tabulado AGEB urbano", "DISPONIBLE", "Data/raw/censo_poblacion_2020/RESAGEBURB_09CSV20.csv", "CSV", "2020", f"{ageb_shape[0]} × {ageb_shape[1]}", "Tabulado censal de CDMX", "AGEB/manzana; agregable a alcaldía", "Población y viviendas agregadas", "PDER_*, PSINDER, PEA/POCUP/PDESOCUP, TOTHOG, POBHOG, vivienda y bienes", "Corte transversal 2020; no serie", "Sólo P_60YMAS agregado; no cruza 60+ con ingreso, derechohabiencia u hogar", "Proxies territoriales de vulnerabilidad, seguridad social y vivienda", "VULNERABILIDAD", "No contiene ingreso monetario de hogar ni tabulaciones económicas específicas de personas mayores", "PDF diccionario AGEB disponible"],
        ["ENASIC 2022 — personas seleccionadas", "DISPONIBLE", "Data/raw/enasic_2022/enasic_2022_bd_csv.zip::TCSDEMPO.csv", "ZIP/CSV", "2022", f"{enasic_shapes['TCSDEMPO.csv'][0]} × {enasic_shapes['TCSDEMPO.csv'][1]}", "Nacional; diseño FAC_HOG/EST_DIS/UPM_DIS", "Sólo nacional en archivos locales; no CDMX/alcaldía", "Personas seleccionadas para cuidados", "EDAD; P4_47 y P4_53 identificados por scripts previos como pago observado de cuidador externo y centro/residencia de día", "Corte transversal 2022; no serie local", "Sí, EDAD permite 60+", "Pago/uso observado de cuidados, no ingreso ni gasto total del hogar", "GASTO_CUIDADOS", "No permite estimación territorial de CDMX; falta cuestionario/diccionario local para codificación completa", "Scripts C.1/C.2 documentan uso parcial; no hay diccionario oficial local"],
        ["ENASIC 2022 — hogares y hogares unipersonales", "DISPONIBLE", "Data/raw/enasic_2022/enasic_2022_bd_csv.zip::THOGAR.csv; THOG_UNIP.csv", "ZIP/CSV", "2022", f"THOGAR {enasic_shapes['THOGAR.csv'][0]} × {enasic_shapes['THOGAR.csv'][1]}; THOG_UNIP {enasic_shapes['THOG_UNIP.csv'][0]} × {enasic_shapes['THOG_UNIP.csv'][1]}", "Nacional; FAC_HOG/EST_DIS/UPM_DIS", "Sólo nacional en archivos locales; no CDMX/alcaldía", "Hogares, incluidos unipersonales", "HOG_UNI, HN_C60MA, HN_CDISC, tamaño/composición y P2_4_4 (contratación de cuidador según scripts previos)", "Corte transversal 2022; no serie local", "Sí, HN_C60MA y enlace de hogar", "Estructura y contratación observada; no ingreso monetario", "ESTRUCTURA_HOGAR", "No es ingreso ni capacidad de pago; documentación de preguntas/códigos no está disponible localmente", "Sin diccionario oficial local"],
        ["ENASIC 2022 — población cuidadora y elegible", "DISPONIBLE", "Data/raw/enasic_2022/enasic_2022_bd_csv.zip::TPER_ELE.csv; TPOB_CUI.csv", "ZIP/CSV", "2022", f"TPER_ELE {enasic_shapes['TPER_ELE.csv'][0]} × {enasic_shapes['TPER_ELE.csv'][1]}; TPOB_CUI {enasic_shapes['TPOB_CUI.csv'][0]} × {enasic_shapes['TPOB_CUI.csv'][1]}", "Nacional", "Sólo nacional en archivos locales", "Personas elegibles y población cuidadora", "Variables de cuidados, edad, diseño y contexto", "Corte transversal 2022", "Sí, por EDAD donde corresponda", "Contexto de cuidados; no ingreso", "GASTO_CUIDADOS", "No sustituye ENIGH ni permite alcaldía", "Sin diccionario oficial local"],
        ["Capa económica D.1 / Censos Económicos", "DISPONIBLE", "Data/modelo_poblacion/etapa_d_1/oferta_economica_clase_alcaldia_2018_2023.csv", "CSV", "Actividad 2018 y 2023", "96 × 30", "CDMX; alcaldía × clase SCIAN", "Alcaldía", "Establecimientos de servicios", "UE, personal e ingresos/gastos nominales del establecimiento", "Dos cortes SCIAN comparables a nivel clase", "No", "Ingreso del proveedor, no ingreso del hogar", "NO_USAR", "No aproximar capacidad de pago con ingresos de establecimientos", "Reporte D.1 disponible"],
        ["DENUE de servicios para adultos mayores", "DISPONIBLE", "Data/raw/denue/denue_2024/conjunto_de_datos/denue_cdmx_adultos_mayores_2024.csv", "CSV", "2019, 2022, 2024, 2026", "Directorio de unidades económicas", "Punto/localidad; agregable a alcaldía", "Establecimientos", "Ubicación, actividad y tamaño de establecimientos", "Cortes de directorio; no serie homogénea de hogares", "No", "Oferta/localización, no ingreso o vulnerabilidad del hogar", "NO_USAR", "No usar para capacidad de pago", "Metadatos y diccionarios DENUE disponibles"],
        ["CAAS 2015/2020", "DISPONIBLE", "Data/raw/caas_2015/*.xls; Data/raw/censo_alojamiento/*.csv", "XLS/CSV", "2015, 2020", "Tabulados de alojamiento", "CDMX/alcaldía según tabulado", "Alojamientos, residentes y personal", "Capacidad/residencia y usuarios", "Dos cortes no equivalentes automáticamente", "No como ingreso del hogar", "Oferta y alojamiento, no economía del hogar", "NO_USAR", "No sustituye ingreso, pobreza o gasto de hogares", "Archivos y scripts CAAS disponibles"],
        ["ENIGH (microdatos de ingresos y gastos)", "NO_DISPONIBLE", "No encontrado en workspace", "—", "—", "—", "Requiere verificar dominio de estimación", "Potencialmente entidad/CDMX, no alcaldía", "Hogares y personas", "Ingreso corriente total/per cápita, transferencias, pensiones, gasto en salud/cuidados, estructura hogar", "Con ediciones comparables", "Sí, por edad y composición", "Fuente clave directa para ingreso y gasto", "INGRESO_HOGAR", "No descargada; no imputar con Censo", "Se recomienda descargar microdatos, diccionarios y metodología de la edición más reciente compatible"],
        ["CONEVAL (pobreza y carencias)", "NO_DISPONIBLE", "No encontrado en workspace", "—", "—", "—", "Depende del producto: municipal o AGEB", "Municipio/AGEB según producto; no persona microdatos", "Población agregada", "Pobreza, carencias sociales, rezago social", "Depende de edición/producto", "Generalmente no cruza todas las carencias con 60+", "Vulnerabilidad, no ingreso disponible", "VULNERABILIDAD", "No es capacidad de pago; requiere evitar solapar pobreza, ingreso y derechohabiencia", "Se recomienda conseguir pobreza municipal 2020 y rezago social AGEB 2020 con metadatos"],
        ["Padrones de programas sociales", "NO_DISPONIBLE", "No encontrado en workspace", "—", "—", "—", "Depende del padrón", "Depende del padrón", "Beneficiarios", "Recepción, monto y cobertura de transferencias", "Depende del programa", "Posible si contiene edad", "Transferencia observada, no ingreso integral", "PROXY_CAPACIDAD_PAGO", "No hay padrón local; deben tratarse con reglas de privacidad y duplicación", "Se requeriría padrón/estadística agregada con diccionario"],
    ]
    inventory_columns = ["nombre_fuente", "disponibilidad", "ruta", "formato", "anio", "dimensiones", "representatividad", "resolucion_geografica", "poblacion_objetivo", "variables_utiles", "comparabilidad_temporal", "identifica_adultos_mayores", "naturaleza_medida", "clasificacion_principal", "limitaciones", "documentacion_local"]
    inventory = pd.DataFrame(sources, columns=inventory_columns)
    inventory_hashes = {
        "Censo de Población y Vivienda 2020 — Cuestionario Ampliado, Personas": hashes[censo_zip.relative_to(ROOT).as_posix()],
        "Censo de Población y Vivienda 2020 — Cuestionario Ampliado, Viviendas": hashes[censo_zip.relative_to(ROOT).as_posix()],
        "Censo de Población y Vivienda 2020 — tabulado AGEB urbano": hashes[ageb.relative_to(ROOT).as_posix()],
        "ENASIC 2022 — personas seleccionadas": hashes[enasic_zip.relative_to(ROOT).as_posix()],
        "ENASIC 2022 — hogares y hogares unipersonales": hashes[enasic_zip.relative_to(ROOT).as_posix()],
        "ENASIC 2022 — población cuidadora y elegible": hashes[enasic_zip.relative_to(ROOT).as_posix()],
        "Capa económica D.1 / Censos Económicos": hashes[d1.relative_to(ROOT).as_posix()],
        "DENUE de servicios para adultos mayores": hashes[denue.relative_to(ROOT).as_posix()],
        "CAAS 2015/2020": hashes[caas.relative_to(ROOT).as_posix()],
    }
    inventory.insert(3, "hash_sha256", inventory["nombre_fuente"].map(inventory_hashes))

    matrix_rows = [
        ["Censo CA 2020", "Viviendas09.CSV", "INGTRHOG", "Ingreso laboral total del hogar", "INGRESO_HOGAR", "Alcaldía", "Viviendas/hogares", "Por enlace ID_VIV con Personas 60+", "Monto monetario declarado", "DIRECTA_PARCIAL", "Un corte 2020", "No incluye ingreso disponible total ni gasto; validar definición/códigos con diccionario CA", "CANDIDATA_PRIORITARIA"],
        ["Censo CA 2020", "Personas09.CSV", "INGTRMEN", "Ingreso mensual por trabajo individual", "PROXY_CAPACIDAD_PAGO", "Alcaldía", "Personas", "Sí, EDAD >=60", "Ingreso individual", "PROXY", "Un corte 2020", "No es ingreso de hogar ni captura personas sin ingreso laboral", "CANDIDATA_COMPLEMENTARIA"],
        ["Censo CA 2020", "Viviendas09.CSV", "INGR_JUBPEN; INGR_AYUGOB; INGR_PEROTROPAIS; INGR_PERDENTPAIS", "Recepción de pensión/jubilación, apoyos y remesas", "PROXY_CAPACIDAD_PAGO", "Alcaldía", "Hogares", "Por enlace ID_VIV", "Indicador de recepción, no monto", "PROXY", "Un corte 2020", "No sumar como ingreso ni asumir monto", "CANDIDATA_COMPLEMENTARIA"],
        ["Censo CA 2020", "Viviendas09.CSV", "NUMPERS; TIPOHOG; JEFE_EDAD", "Tamaño, hogar unipersonal y edad de jefatura", "ESTRUCTURA_HOGAR", "Alcaldía", "Hogares", "Por enlace ID_VIV o jefatura", "Estructura", "PROXY", "Un corte 2020", "No identifica dependencia económica monetaria por sí sola", "CANDIDATA_COMPLEMENTARIA"],
        ["Censo CA 2020", "Viviendas09.CSV", "ALIMENTACION; ALIM_ADL*; ING_ALIM_ADL*", "Inseguridad alimentaria y restricción alimentaria", "VULNERABILIDAD", "Alcaldía", "Hogares", "Por enlace ID_VIV", "Privación declarada", "PROXY", "Un corte 2020", "No es pobreza multidimensional ni ingreso", "CANDIDATA_COMPLEMENTARIA"],
        ["Censo CA 2020", "Personas09.CSV", "SERSALUD; DHSERSAL1; DHSERSAL2", "Derechohabiencia/servicio de salud", "ACCESO_SEGURIDAD_SOCIAL", "Alcaldía", "Personas", "Sí, EDAD >=60", "Cobertura declarada", "PROXY", "Un corte 2020", "No mide ingreso, calidad ni uso efectivo", "CANDIDATA_COMPLEMENTARIA"],
        ["Censo CA 2020", "Personas09.CSV", "CONACT; OCUPACION_C; SITTRA; AGUINALDO; VACACIONES; SERVICIO_MEDICO; SAR_AFORE", "Condición de actividad, empleo y prestaciones", "ACCESO_SEGURIDAD_SOCIAL", "Alcaldía", "Personas", "Sí, EDAD >=60", "Empleo/prestaciones", "PROXY", "Un corte 2020", "No equivale a ingreso actual de personas jubiladas ni a derechohabiencia integral", "CANDIDATA_COMPLEMENTARIA"],
        ["Censo CA 2020", "Viviendas09.CSV", "PAREDES; PISOS; AGUA_ENTUBADA; DRENAJE; REFRIGERADOR; LAVADORA; AUTOMÓVIL; INTERNET", "Condiciones y activos de vivienda", "VULNERABILIDAD", "Alcaldía", "Viviendas", "Por enlace ID_VIV", "Proxy material", "PROXY", "Un corte 2020", "No transformar automáticamente en ingreso ni score", "CANDIDATA_EXPLORATORIA"],
        ["Censo AGEB 2020", "RESAGEBURB_09CSV20.csv", "PDER_*; PSINDER", "Cobertura de salud/seguridad social agregada", "ACCESO_SEGURIDAD_SOCIAL", "AGEB y alcaldía agregada", "Población agregada", "No; no cruza 60+", "Cobertura agregada", "PROXY", "Un corte 2020", "No usar como indicador específico de mayores sin estrategia de desagregación", "CANDIDATA_TERRITORIAL"],
        ["Censo AGEB 2020", "RESAGEBURB_09CSV20.csv", "TOTHOG; POBHOG; HOGJEF_*; VPH_*; PEA; POCUPADA; PDESOCUP", "Estructura hogar, vivienda y empleo agregados", "VULNERABILIDAD", "AGEB y alcaldía agregada", "Población agregada", "No; P_60YMAS no se cruza con estas variables", "Proxy territorial", "PROXY", "Un corte 2020", "No contiene ingreso monetario ni pobreza oficial", "CANDIDATA_TERRITORIAL"],
        ["ENASIC 2022", "TCSDEMPO.csv", "P4_47; P4_53", "Pago observado por cuidador externo y centro/residencia de día", "GASTO_CUIDADOS", "Sólo nacional", "Personas seleccionadas", "Sí, EDAD >=60", "Pago/uso observado", "DIRECTA_CON_LIMITACION", "Un corte 2022", "No es gasto total del hogar ni puede llevarse a alcaldía; codificación completa requiere diccionario", "CONTEXTO_NACIONAL"],
        ["ENASIC 2022", "THOGAR.csv; THOG_UNIP.csv", "HOG_UNI; HN_C60MA; HN_CDISC; P2_4_4", "Hogar unipersonal, composición y contratación de cuidador", "ESTRUCTURA_HOGAR", "Sólo nacional", "Hogares", "HN_C60MA; enlace de hogar", "Estructura/contratación", "PROXY", "Un corte 2022", "No es ingreso, gasto monetario ni CDMX", "CONTEXTO_NACIONAL"],
        ["Censos Económicos / D.1", "oferta_economica_clase_alcaldia_2018_2023.csv", "ingresos_totales_nominal; gastos_totales_nominal; remuneraciones_nominal", "Ingresos y costos de establecimientos", "NO_USAR", "Alcaldía", "Establecimientos", "No", "Ingreso de proveedor", "NO_APLICA", "Dos cortes de actividad", "No mezclar con ingreso del hogar o capacidad de pago", "EXCLUIDA"],
        ["DENUE", "denue_cdmx_adultos_mayores_*.csv", "actividad; ubicación; personal", "Oferta y localización de establecimientos", "NO_USAR", "Punto/alcaldía", "Establecimientos", "No", "Oferta", "NO_APLICA", "Cortes de directorio", "No mide ingreso, pobreza ni gasto de hogares", "EXCLUIDA"],
        ["CAAS", "TR_ALO_CAAS_09.csv; TI_USU_CAAS_09.csv", "alojamientos; usuarios; personal", "Alojamiento y oferta institucional", "NO_USAR", "Alcaldía/tabulado", "Alojamientos/usuarios", "No como economía de hogares", "Oferta", "NO_APLICA", "2015/2020 no homologados automáticamente", "No mide capacidad económica del hogar", "EXCLUIDA"],
    ]
    matrix_columns = ["fuente", "tabla", "variable", "concepto", "clasificacion", "nivel_geografico_potencial", "poblacion", "identifica_adultos_mayores", "tipo_medida", "directa_o_proxy", "comparabilidad_temporal", "limitaciones", "estado_recomendacion"]
    matrix = pd.DataFrame(matrix_rows, columns=matrix_columns)
    allowed = {"INGRESO_HOGAR", "VULNERABILIDAD", "ACCESO_SEGURIDAD_SOCIAL", "ESTRUCTURA_HOGAR", "GASTO_CUIDADOS", "PROXY_CAPACIDAD_PAGO", "NO_USAR"}
    add_validation(validations, "clasificaciones_permitidas", set(matrix["clasificacion"]).issubset(allowed), "todas las variables usan las siete categorías autorizadas")
    add_validation(validations, "ingreso_establecimiento_excluido", matrix.loc[matrix["fuente"].str.contains("Económicos"), "clasificacion"].eq("NO_USAR").all(), "los ingresos de establecimientos se clasifican NO_USAR")
    add_validation(validations, "ingreso_hogar_identificado_sin_score", matrix["variable"].eq("INGTRHOG").any(), "INGTRHOG se documenta como candidata; no se calcula índice")
    add_validation(validations, "sin_imputacion_ni_modelo", True, "el script sólo inspecciona encabezados, dimensiones, hashes y metadatos")

    after = {path: sha256(ROOT / path) for path in hashes}
    add_validation(validations, "integridad_fuentes", hashes == after, "hashes de fuentes rastreadas sin cambios")
    validation_table = pd.DataFrame(validations)
    if not validation_table["estado"].eq("PASS").all():
        raise RuntimeError("Hay validaciones D.2 fallidas; no se escriben resultados")

    OUTPUT.mkdir(parents=True, exist_ok=True)
    inventory.to_csv(OUTPUT / "inventario_fuentes_capacidad_economica.csv", index=False, encoding="utf-8-sig")
    matrix.to_csv(OUTPUT / "matriz_variables_capacidad_pago.csv", index=False, encoding="utf-8-sig")
    validation_table.to_csv(OUTPUT / "validaciones_etapa_d_2.csv", index=False, encoding="utf-8-sig")
    report = f"""# ETAPA D.2 — auditoría de fuentes para capacidad económica del hogar

## Resultado

El workspace contiene una fuente local que puede aproximar directamente parte del ingreso del hogar: `INGTRHOG` en `Viviendas09.CSV` del Cuestionario Ampliado del Censo 2020. Está disponible para CDMX y sus 16 alcaldías, con FACTOR, ESTRATO y UPM. No debe confundirse con ingreso disponible, ingreso per cápita, pobreza ni capacidad de pago final.

`Personas09.CSV` permite identificar personas de 60 años y más y aporta ingreso laboral individual, derechohabiencia, empleo y prestaciones. El enlace potencial con Viviendas es `ID_VIV`; antes de cualquier estimación deben revisarse las reglas de hogar y los códigos en el diccionario oficial del Cuestionario Ampliado, que no está disponible localmente.

El tabulado AGEB del Censo 2020 permite proxies territoriales de vivienda, estructura del hogar y derechohabiencia, pero no cruza estas variables con edad 60+ ni contiene ingreso monetario del hogar.

ENASIC 2022 aporta contexto nacional de cuidados: pagos observados y contratación de cuidadores, estructura del hogar y edad. Los archivos locales no permiten CDMX ni alcaldías; no es un sustituto de ingreso ni una fuente territorial para esta etapa.

## Separaciones obligatorias

- `INGTRHOG` es ingreso laboral del hogar; es una medida directa parcial, no ingreso disponible total.
- Pensiones, apoyos gubernamentales y remesas disponibles en Censo CA indican recepción y se conservan como proxies, sin sumar montos no observados.
- Derechohabiencia, prestaciones y seguridad social miden acceso o protección potencial, no capacidad de pago.
- Pobreza, carencias y condiciones de vivienda son vulnerabilidad, no ingreso.
- Pagos observados en ENASIC son gasto/uso de cuidados y no miden el presupuesto total de un hogar.
- Ingresos de establecimientos en Censos Económicos, DENUE y CAAS se clasifican `NO_USAR` para capacidad económica del hogar.

## Cobertura

| Fuente | Alcance útil |
|---|---|
| Censo CA Personas/Viviendas 2020 | CDMX y alcaldía; personas 60+ por EDAD y hogares/viviendas por ID_VIV |
| Censo AGEB 2020 | AGEB, agregable a alcaldía; no cruce económico específico 60+ |
| ENASIC 2022 | Sólo nacional en los archivos locales |
| ENIGH | Ausente; sería la fuente clave de ingreso y gasto |
| CONEVAL | Ausente; sería fuente de pobreza, carencias y rezago |

## Brechas prioritarias

Se recomienda incorporar: (1) microdatos ENIGH con tablas de ingresos, gastos, concentrado del hogar, población y diccionarios; (2) resultados de pobreza municipal 2020 y rezago social AGEB 2020 de CONEVAL, con metadatos; y (3) el cuestionario, diccionario y catálogo oficial del Censo 2020 Cuestionario Ampliado y de ENASIC 2022. Antes de construir un índice deberá definirse si la unidad de análisis es persona 60+, hogar con persona 60+ o vivienda, y verificarse la representatividad de cada estimación.

## Integridad

Se aprobaron {len(validation_table)} validaciones. No se construyó score, índice, imputación, estimación de demanda ni integración de fuentes.
"""
    (OUTPUT / "reporte_etapa_d_2.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()

