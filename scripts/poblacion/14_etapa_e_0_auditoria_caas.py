"""ETAPA E.0 — auditoría descriptiva de CAAS 2015 y Alojamientos 2020.

No estima demanda, no proyecta, no geocodifica y no modifica las fuentes.
Los cocientes usuarios/capacidad se reportan sólo como utilización puntual
conceptualmente compatible según la documentación oficial, no como demanda.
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
OUT = ROOT / "Data" / "modelo_poblacion" / "etapa_e_0"
CAAS15 = RAW / "caas_2015"
CAAS20 = RAW / "censo_alojamiento"
DOC15 = RAW / "documentacion" / "caas" / "caas_2015_sintesis_metodologica_conceptual.pdf"
DOC20 = RAW / "documentacion" / "caas" / "caracteristicas_alojamientos_2020_sintesis_metodologica_conceptual.pdf"
DDI20 = RAW / "documentacion" / "censo2020_cuestionario_ampliado" / "censo2020_metadatos_rnm_v03.xml"

DOC_URLS = {
    DOC15: "https://www.inegi.org.mx/contenidos/productos/prod_serv/contenidos/espanol/bvinegi/productos/nueva_estruc/702825089870.pdf",
    DOC20: "https://www.inegi.org.mx/contenidos/productos/prod_serv/contenidos/espanol/bvinegi/productos/nueva_estruc/702825197704.pdf",
    DDI20: "https://www.inegi.org.mx/rnm/index.php/metadata/export/632/ddi",
}
DOC_DOWNLOAD_DATES = {DOC15: "2026-09-15", DOC20: "2026-09-15", DDI20: "2026-09-15"}
CAAS_CLASSES = {
    "01": ("Casa hogar para menores de edad", "Menores de edad", "No: población objetivo distinta"),
    "02": ("Casa hogar para adultos mayores", "Adultos mayores; puede admitir menores de 60 con necesidades similares", "Sí: clase explícitamente relevante"),
    "03": ("Albergue para indígenas", "Población indígena", "No automático; requiere evidencia de edad"),
    "04": ("Albergue para migrantes", "Personas migrantes", "No automático; requiere evidencia de edad"),
    "05": ("Albergue para mujeres o víctimas de violencia intrafamiliar", "Mujeres o víctimas de violencia intrafamiliar", "No automático; requiere evidencia de edad"),
    "06": ("Albergue o dormitorio público para personas en situación de calle", "Personas en situación de calle", "No automático; requiere evidencia de edad"),
    "07": ("Centro de rehabilitación para personas con adicciones", "Personas con adicciones", "No automático; requiere evidencia de edad"),
    "08": ("Hospital psiquiátrico, centro o residencia para trastornos mentales o discapacidad mental", "Personas con trastornos mentales o discapacidad mental", "Relacionado con discapacidad, pero no específico de personas mayores"),
    "09": ("Hospital o residencia para personas con enfermedades incurables o terminales", "Personas con enfermedades incurables o terminales", "No automático; requiere evidencia de edad"),
    "10": ("Albergue para familiares de personas hospitalizadas o en tratamiento", "Familiares de pacientes", "No: no es residencia de atención a mayores"),
    "11": ("Otra clase de albergue para población vulnerable", "Población vulnerable no clasificada", "Mixto o indeterminado; no agregar automáticamente"),
    "12": ("Refugio para mujeres, sus hijas e hijos en situación de violencia", "Mujeres, hijas e hijos en situación de violencia", "No: población objetivo distinta"),
}
SPECIAL_CANDIDATES = {888, 8888, 88888, 888888, 999, 9999, 99999, 999999, 9999999}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series.astype(str).str.strip().replace({"": np.nan, "nan": np.nan}), errors="coerce")


def read_xls(path: Path) -> pd.DataFrame:
    """Reads legacy CAAS 2015 XLS. xlrd 2.0.1 is required only for XLS input."""
    try:
        import xlrd  # noqa: F401
    except ImportError:
        extra = os.environ.get("CAAS_XLRD_PATH", "")
        if extra:
            sys.path.insert(0, extra)
        try:
            import xlrd  # noqa: F401
        except ImportError as exc:
            raise RuntimeError("Para leer los XLS de CAAS 2015 se requiere xlrd==2.0.1; no altera los archivos fuente.") from exc
    frame = pd.read_excel(path, engine="xlrd")
    return frame.dropna(how="all").copy()


def stats(series: pd.Series, valid: pd.Series | None = None) -> dict[str, object]:
    x = numeric(series)
    if valid is None:
        valid = x.notna()
    clean = x[valid & x.notna()]
    return {
        "n": int(len(x)), "n_validos": int(clean.shape[0]), "n_missing": int(x.isna().sum()),
        "n_cero": int((clean == 0).sum()), "minimo": float(clean.min()) if len(clean) else np.nan,
        "mediana": float(clean.median()) if len(clean) else np.nan,
        "p90": float(clean.quantile(.90)) if len(clean) else np.nan,
        "p95": float(clean.quantile(.95)) if len(clean) else np.nan,
        "maximo": float(clean.max()) if len(clean) else np.nan,
    }


def special_codes(series: pd.Series) -> str:
    vals = numeric(series)
    found = sorted({int(x) for x in vals.dropna().unique() if x in SPECIAL_CANDIDATES})
    return ",".join(map(str, found)) if found else "ninguno detectado"


def add_validation(rows: list[dict[str, str]], name: str, passed: bool, detail: str) -> None:
    rows.append({"validacion": name, "estado": "PASS" if passed else "FAIL", "detalle": detail})


def inventory() -> pd.DataFrame:
    terms = ("caas", "alojamiento", "asistencia", "adultos_mayores", "adultos mayores", "asil", "residenc", "casa_hogar", "alberg", "capacidad", "resident", "usuario", "cama", "plaza")
    roots = [RAW, ROOT / "Data" / "processed", ROOT / "notebooks", ROOT / "scripts"]
    records = []
    for folder in roots:
        if not folder.exists():
            continue
        for path in folder.rglob("*"):
            forced_document = path in {DOC15, DOC20, DDI20}
            if not path.is_file() or (not forced_document and not any(term in path.as_posix().lower() for term in terms)):
                continue
            ext = path.suffix.lower()
            dims, cols = "", ""
            try:
                if ext == ".csv":
                    df = pd.read_csv(path, encoding="utf-8-sig" if "processed" in path.as_posix() else "latin1", dtype=str, keep_default_na=False)
                    dims, cols = f"{df.shape[0]} x {df.shape[1]}", " | ".join(df.columns)
                elif ext == ".xlsx":
                    book = pd.ExcelFile(path)
                    dims, cols = f"hojas: {', '.join(book.sheet_names)}", "documentación/catálogos"
                elif ext == ".xls":
                    df = read_xls(path)
                    dims, cols = f"{df.shape[0]} x {df.shape[1]}", " | ".join(df.columns)
                elif ext in {".pdf", ".py", ".md", ".json"}:
                    dims = "no tabular"
            except Exception as exc:  # audit must retain read errors as evidence
                dims, cols = "lectura no disponible", str(exc)
            source = "INEGI CAAS 2015" if "caas_2015" in path.as_posix() else ("INEGI Censo 2020 / CAAS" if "censo_alojamiento" in path.as_posix() or "documentacion/caas" in path.as_posix() else "derivado/script del proyecto")
            year = "2015" if "caas_2015" in path.as_posix() or "caas_2015" in path.name else ("2020" if "censo_alojamiento" in path.as_posix() or "alojamientos_2020" in path.name else "derivado")
            records.append({"ruta": path.relative_to(ROOT).as_posix(), "formato": ext.removeprefix("."), "dimensiones": dims, "columnas": cols, "anio": year, "fuente": source, "bytes": path.stat().st_size, "sha256": sha256(path)})
    return pd.DataFrame(records).sort_values("ruta").reset_index(drop=True)


def dictionary() -> pd.DataFrame:
    rows = [
        ["2020", "TR_ALO_CAAS_09.csv", "ID_ALOJAMIENTO", "Identificador único de alojamientos de asistencia social", "Clave", "Alojamientos", "Sin categoría de cantidad", "ESTABLECIMIENTOS", "No usar para matching externo en E.0"],
        ["2020", "TR_ALO_CAAS_09.csv", "CLASEALOJA", "Clase de alojamiento según población que atiende", "Código 01–12", "Alojamientos", "No aplica", "ESTABLECIMIENTOS", "02 es la única clase explícitamente de adultos mayores"],
        ["2020", "TR_ALO_CAAS_09.csv", "ENT, MUN, NOM_MUN", "Entidad y municipio/demarcación territorial", "Claves y nombres", "Alojamientos", "Blanco en refugios protegidos puede responder a reserva de ubicación", "ESTABLECIMIENTOS", "Permite alcaldía; no se geocodifica"],
        ["2020", "TR_ALO_CAAS_09.csv", "CAPACIDAD", "Personas que podría alojar considerando espacio, instalaciones y personal", "Personas; cantidad abierta", "Alojamientos", "No se debe registrar 0 según cuestionario; blanco/códigos se auditan", "CAPACIDAD_FISICA", "No equivale a camas; puede ser superada en el levantamiento"],
        ["2020", "TR_ALO_CAAS_09.csv", "CAMAS", "Total de camas para personas alojadas", "Camas", "Alojamientos", "0 permitido en raw; no mide residentes", "CAPACIDAD_FISICA", "Literas cuentan como dos; no incluye catres/petates/hamacas"],
        ["2020", "TR_ALO_CAAS_09.csv", "DORMITORIO, CUNAS", "Espacios para dormir y cunas", "Conteos", "Alojamientos", "DORMITORIO no debe ser 0 según cuestionario", "CAPACIDAD_FISICA", "Características físicas, no utilización"],
        ["2020", "TR_ALO_CAAS_09.csv", "USUARIOS_RES", "Personas que reciben servicios y están alojadas actualmente", "Personas; fecha de levantamiento", "Alojamientos", "Códigos/valores extremos se conservan y auditan", "UTILIZACION", "No son admisiones anuales ni personas únicas"],
        ["2020", "TR_ALO_CAAS_09.csv", "TRABAJADORES", "Personas contratadas para el funcionamiento al momento del levantamiento", "Personas", "Alojamientos", "0 y faltantes se auditan", "PERSONAL", "No equivale a cuidadores"],
        ["2020", "TR_ALO_CAAS_09.csv", "VOLUNTARIOS_T, VOLUNTARIOS_H, VOLUNTARIOS_M", "Voluntariado que apoyó durante febrero de 2020", "Personas; mes específico", "Alojamientos", "0 válido para ausencia de voluntariado", "PERSONAL", "No relación laboral y no residente; no sumar a trabajadores"],
        ["2020", "TI_USU_CAAS_09.csv", "U_P_60A64, U_P_65A69, U_P_70A79, U_P_80YMAS", "Indicadores de población usuaria residente por edad", "Personas", "Usuarios residentes", "Indicadores derivados; revisar faltantes/códigos", "CARACTERISTICAS_RESIDENTES", "Permite total 60+ agregando las cuatro bandas si las cuatro son válidas"],
        ["2020", "TI_USU_CAAS_09.csv", "U_PCON_DISC, U_PCON_LIMI", "Población usuaria con discapacidad o limitación", "Personas", "Usuarios residentes", "Indicadores derivados", "CARACTERISTICAS_RESIDENTES", "No sustituye medida individual de dependencia"],
        ["2020", "TI_TRA_CAAS_09.csv", "T_POBTOT, T_OC_PROF_TEC, T_OC_REC_OT, T_OC_PAL_VIG", "Indicadores de población trabajadora y ocupaciones agrupadas", "Personas", "Trabajadores", "Indicadores derivados", "PERSONAL", "Cuidado está agrupado con preparación de alimentos y vigilancia; no separar como cuidadores"],
        ["2015", "alojamientos_de_asistencia_social.xls", "capacidad, camas, dormitorio", "Capacidad instalada, camas y dormitorios", "Conteos", "Alojamientos", "Blancos conforme diccionario", "CAPACIDAD_FISICA", "Misma temática, revisar definición temporal antes de comparar"],
        ["2015", "alojamientos_de_asistencia_social.xls", "t_residen, t_trabaja, t_volunta", "Residentes, trabajadores y voluntariado", "Conteos", "Alojamientos", "Blancos conforme diccionario", "UTILIZACION/PERSONAL", "No sumar trabajadores y voluntariado"],
        ["2015", "poblacion_usuaria_residente.xls", "r_t_60ym", "Población usuaria residente de 60 años y más", "Personas", "Usuarios residentes", "Blancos conforme diccionario", "CARACTERISTICAS_RESIDENTES", "No permite los cuatro grupos de edad de 2020"],
    ]
    return pd.DataFrame(rows, columns=["anio", "tabla", "variable", "definicion_oficial_o_diccionario", "unidad", "universo_unidad", "missing_cero_codigos", "clasificacion", "observacion_limitacion"])


def numeric_audit(frame: pd.DataFrame, variables: list[str], source: str, scope: str) -> pd.DataFrame:
    rows = []
    for col in variables:
        raw = frame[col] if col in frame else pd.Series(dtype="object")
        x = numeric(raw)
        special = x.isin(SPECIAL_CANDIDATES)
        # Special candidates are excluded from quantitative summaries, but their occurrence remains reported.
        s = stats(raw, x.notna() & ~special)
        rows.append({"fuente": source, "alcance": scope, "variable": col, "codigos_especiales_detectados": special_codes(raw), "n_codigos_especiales": int(special.sum()), **s})
    return pd.DataFrame(rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    validations: list[dict[str, str]] = []
    for path in [CAAS15 / "alojamientos_de_asistencia_social.xls", CAAS15 / "poblacion_trabajadora_del_alojamiento.xls", CAAS15 / "poblacion_usuaria_residente.xls", CAAS15 / "descripcion_de_archivos.xlsx", CAAS20 / "TR_ALO_CAAS_09.csv", CAAS20 / "TI_USU_CAAS_09.csv", CAAS20 / "TI_TRA_CAAS_09.csv", DOC15, DOC20, DDI20]:
        add_validation(validations, f"existe_{path.stem[:42]}", path.exists(), path.relative_to(ROOT).as_posix())

    a15 = read_xls(CAAS15 / "alojamientos_de_asistencia_social.xls")
    u15 = read_xls(CAAS15 / "poblacion_usuaria_residente.xls")
    t15 = read_xls(CAAS15 / "poblacion_trabajadora_del_alojamiento.xls")
    a20 = pd.read_csv(CAAS20 / "TR_ALO_CAAS_09.csv", encoding="latin1", dtype=str, keep_default_na=False)
    u20 = pd.read_csv(CAAS20 / "TI_USU_CAAS_09.csv", encoding="latin1", dtype=str, keep_default_na=False)
    t20 = pd.read_csv(CAAS20 / "TI_TRA_CAAS_09.csv", encoding="latin1", dtype=str, keep_default_na=False)
    a15.columns, u15.columns, t15.columns = a15.columns.str.lower(), u15.columns.str.lower(), t15.columns.str.lower()
    for frame in [a15, u15, t15]:
        for col in ["entidad", "mun", "clasealoja", "id_aloja"]:
            if col in frame:
                frame[col] = frame[col].astype("string").str.replace(r"\.0$", "", regex=True).str.zfill(2 if col in {"entidad", "mun", "clasealoja"} else 6)
    for frame in [a20, u20, t20]:
        for col in ["ENT", "MUN", "CLASEALOJA", "ID_ALOJAMIENTO"]:
            if col in frame:
                frame[col] = frame[col].astype("string").str.strip().str.zfill(2 if col in {"ENT", "MUN", "CLASEALOJA"} else 6)

    cd15 = a15[(a15["entidad"] == "09") & (a15["clasealoja"] == "02")].copy()
    cd20 = a20[(a20["ENT"] == "09") & (a20["CLASEALOJA"] == "02")].copy()
    users20 = u20[(u20["ENT"] == "09") & (u20["CLASEALOJA"] == "02")].copy()
    workers20 = t20[(t20["ENT"] == "09") & (t20["CLASEALOJA"] == "02")].copy()
    users15 = u15[(u15["entidad"] == "09") & (u15["clasealoja"] == "02")].copy()
    workers15 = t15[(t15["entidad"] == "09") & (t15["clasealoja"] == "02")].copy()

    add_validation(validations, "caas15_alojamientos_registros_nacional", len(a15) == 4700, f"registros observados: {len(a15)}")
    add_validation(validations, "caas20_alojamientos_cdmx", set(a20["ENT"]) == {"09"}, f"registros CDMX: {len(a20)}")
    add_validation(validations, "id_unico_caas2020", not a20["ID_ALOJAMIENTO"].duplicated().any(), f"duplicados: {int(a20['ID_ALOJAMIENTO'].duplicated().sum())}")
    add_validation(validations, "id_unico_caas2015", not a15["id_aloja"].duplicated().any(), f"duplicados: {int(a15['id_aloja'].duplicated().sum())}")
    add_validation(validations, "clase_adultos_mayores_02_2020", len(cd20) > 0 and set(cd20["CLASEALOJA"]) == {"02"}, f"alojamientos CDMX clase 02: {len(cd20)}")
    add_validation(validations, "cobertura_alcaldias_adultos_mayores_2020_documentada", cd20["MUN"].nunique() > 0, f"alcaldías observadas: {cd20['MUN'].nunique()} de 16; la cobertura no es completa")

    # Link selected user/worker indicators to facilities only for coverage diagnostics.
    link_u = cd20[["ID_ALOJAMIENTO"]].merge(users20[["ID_ALOJAMIENTO"]], on="ID_ALOJAMIENTO", how="left", indicator=True)
    link_t = cd20[["ID_ALOJAMIENTO"]].merge(workers20[["ID_ALOJAMIENTO"]], on="ID_ALOJAMIENTO", how="left", indicator=True)
    add_validation(validations, "usuarios2020_unicos_por_id", not users20["ID_ALOJAMIENTO"].duplicated().any(), f"duplicados: {int(users20['ID_ALOJAMIENTO'].duplicated().sum())}")
    add_validation(validations, "trabajadores2020_unicos_por_id", not workers20["ID_ALOJAMIENTO"].duplicated().any(), f"duplicados: {int(workers20['ID_ALOJAMIENTO'].duplicated().sum())}")

    # Capacity and use: official 2020 documentation explicitly supports relating current users to capacity.
    for col in ["CAPACIDAD", "USUARIOS_RES", "CAMAS", "TRABAJADORES", "VOLUNTARIOS_T"]:
        cd20[col + "_num"] = numeric(cd20[col])
    bad_special = cd20[[c + "_num" for c in ["CAPACIDAD", "USUARIOS_RES", "CAMAS", "TRABAJADORES", "VOLUNTARIOS_T"]]].isin(SPECIAL_CANDIDATES).any(axis=1)
    compatible = cd20["CAPACIDAD_num"].gt(0) & cd20["USUARIOS_RES_num"].ge(0) & ~bad_special
    cd20["razon_usuarios_residentes_capacidad"] = (cd20["USUARIOS_RES_num"] / cd20["CAPACIDAD_num"]).where(compatible)
    age_cols = ["U_P_60A64", "U_P_65A69", "U_P_70A79", "U_P_80YMAS"]
    users20["usuarios_mayores_60_estimados"] = users20[age_cols].apply(numeric).sum(axis=1, min_count=4)
    cd20 = cd20.merge(users20[["ID_ALOJAMIENTO", "usuarios_mayores_60_estimados", "U_PCON_DISC", "U_PCON_LIMI"]], on="ID_ALOJAMIENTO", how="left", validate="one_to_one")
    cd20["usuarios_mayores_60_estimados"] = numeric(cd20["usuarios_mayores_60_estimados"])
    cd20["residentes_mayores_60_estado"] = np.where(cd20["usuarios_mayores_60_estimados"].notna(), "CUATRO_GRUPOS_EDAD_DISPONIBLES", "SIN_INDICADORES_DE_USUARIOS")

    anomalies = pd.DataFrame({
        "id_alojamiento": cd20["ID_ALOJAMIENTO"], "mun": cd20["MUN"], "nom_mun": cd20["NOM_MUN"],
        "capacidad": cd20["CAPACIDAD_num"], "camas": cd20["CAMAS_num"], "usuarios_residentes": cd20["USUARIOS_RES_num"],
        "razon_usuarios_residentes_capacidad": cd20["razon_usuarios_residentes_capacidad"],
    })
    anomalies["residentes_mayores_capacidad"] = (anomalies["usuarios_residentes"] > anomalies["capacidad"]).where(compatible)
    anomalies["camas_cero_con_residentes"] = (anomalies["camas"].eq(0) & anomalies["usuarios_residentes"].gt(0)).where(~bad_special)
    anomalies["capacidad_cero_con_residentes"] = (anomalies["capacidad"].eq(0) & anomalies["usuarios_residentes"].gt(0)).where(~bad_special)
    add_validation(validations, "capacidad_positiva_caas2020_adultos", int(cd20["CAPACIDAD_num"].le(0).sum()) == 0, f"capacidad <=0: {int(cd20['CAPACIDAD_num'].le(0).sum())}")
    add_validation(validations, "usuarios_capacidad_compatibles_documentalmente", compatible.sum() > 0, f"pares cuantitativos válidos: {int(compatible.sum())}")

    audit20 = numeric_audit(cd20, ["CAPACIDAD", "CAMAS", "DORMITORIO", "USUARIOS_RES", "TRABAJADORES", "VOLUNTARIOS_T", "U_PCON_DISC", "U_PCON_LIMI", "usuarios_mayores_60_estimados"], "CAAS/Censo 2020", "CDMX, clase 02: casa hogar para adultos mayores")
    audit15 = numeric_audit(cd15, ["capacidad", "camas", "dormitorio", "t_residen", "t_trabaja", "t_volunta"], "CAAS 2015", "CDMX, clase 02: casa hogar para adultos mayores")
    anomaly_rows = [
        {"fuente": "CAAS/Censo 2020", "alcance": "CDMX clase 02", "variable": "residentes>capacidad", "n": int(anomalies["residentes_mayores_capacidad"].eq(True).sum()), "n_validos": int(compatible.sum()), "n_missing": int((~compatible).sum()), "n_cero": np.nan, "minimo": np.nan, "mediana": np.nan, "p90": np.nan, "p95": np.nan, "maximo": np.nan, "codigos_especiales_detectados": "ver variables base", "n_codigos_especiales": int(bad_special.sum())},
        {"fuente": "CAAS/Censo 2020", "alcance": "CDMX clase 02", "variable": "camas=0 con residentes>0", "n": int(anomalies["camas_cero_con_residentes"].eq(True).sum()), "n_validos": int((~bad_special).sum()), "n_missing": int(bad_special.sum()), "n_cero": np.nan, "minimo": np.nan, "mediana": np.nan, "p90": np.nan, "p95": np.nan, "maximo": np.nan, "codigos_especiales_detectados": "ver variables base", "n_codigos_especiales": int(bad_special.sum())},
        {"fuente": "CAAS/Censo 2020", "alcance": "CDMX clase 02", "variable": "capacidad=0 con residentes>0", "n": int(anomalies["capacidad_cero_con_residentes"].eq(True).sum()), "n_validos": int((~bad_special).sum()), "n_missing": int(bad_special.sum()), "n_cero": np.nan, "minimo": np.nan, "mediana": np.nan, "p90": np.nan, "p95": np.nan, "maximo": np.nan, "codigos_especiales_detectados": "ver variables base", "n_codigos_especiales": int(bad_special.sum())},
    ]
    audit = pd.concat([audit20, audit15, pd.DataFrame(anomaly_rows)], ignore_index=True)

    geography = []
    for label, frame, ent, mun, name in [("CAAS 2015", cd15, "entidad", "mun", None), ("CAAS/Censo 2020", cd20, "ENT", "MUN", "NOM_MUN")]:
        geography.append({"fuente": label, "alcance": "CDMX, clase 02", "n_establecimientos": len(frame), "n_alcaldias_cubiertas": frame[mun].replace("", np.nan).nunique(), "n_entidad_faltante": int(frame[ent].isna().sum() + frame[ent].eq("").sum()), "n_municipio_faltante": int(frame[mun].isna().sum() + frame[mun].eq("").sum()), "n_nombre_municipio_faltante": int(0 if name is None else (frame[name].isna().sum() + frame[name].eq("").sum())), "nivel_geografico_archivo_alojamientos": "entidad, municipio/delegación, localidad, AGEB, manzana y coordenadas en 2015; entidad, municipio/demarcación en extracto 2020", "geocodificacion_realizada": "No"})
    geo = pd.DataFrame(geography)

    classes = pd.DataFrame([[k, *v] for k, v in CAAS_CLASSES.items()], columns=["codigo", "descripcion", "poblacion_objetivo", "relevancia_proyecto"])
    classes["n_cdmx_2020"] = classes["codigo"].map(a20["CLASEALOJA"].value_counts()).fillna(0).astype(int)
    classes["n_cdmx_2015"] = classes["codigo"].map(a15[a15["entidad"] == "09"]["clasealoja"].value_counts()).fillna(0).astype(int)
    classes["anio"] = "2015 y 2020"
    classes["tabla_origen"] = "CLASEALOJA"
    classes["clasificacion"] = "ESTABLECIMIENTOS"

    temporal = pd.DataFrame([
        ["CAAS 2015", "2015", "Censo de Alojamientos de Asistencia Social", "Alojamientos; usuarios residentes; trabajadores", "Nacional, corte CDMX disponible", "4,700 alojamientos nacionales; tablas de usuarios/trabajadores 4,517", "Septiembre de 2015; voluntariado referido a agosto de 2015", "Once clases; clase 02 es casa hogar para adultos mayores", "Tiene capacidad, camas, residentes, trabajadores y voluntariado", "Comparable conceptualmente con 2020 para seguimiento descriptivo, no panel: ID y listado no prueban continuidad institucional"],
        ["CAAS/Censo 2020", "2020", "Características de los Alojamientos de Asistencia Social, operativo especial CPV 2020", "Alojamientos; usuarios residentes; trabajadores", "CDMX en archivos locales", "557 alojamientos; 521 tablas de usuarios; 448 de trabajadores", "Levantamiento Censo 2020; voluntariado referido a febrero de 2020", "Doce clases; agrega albergue para familiares de pacientes y reorganiza otras clases", "Tiene capacidad, camas, usuarios actuales, trabajadores y voluntariado", "Mantiene temática/definiciones de 2015, con nuevas preguntas y cambios de clases; comparar sólo variables armonizadas"],
        ["CE 623311", "Actividad 2018 y 2023", "Censos Económicos", "Unidades económicas de residencias para adultos mayores", "Alcaldía en extracto D.1", "Establecimientos económicos publicados; cobertura parcial/confidencialidad posible", "Año de actividad económica", "Actividad económica residencial específica para mayores", "UE y personal ocupado, no camas, capacidad física ni residentes", "No es el mismo universo: CAAS incluye establecimientos públicos, sociales y privados de asistencia; CE clasifica actividad económica"],
        ["CE 623111", "Actividad 2018 y 2023", "Censos Económicos", "Unidades económicas de hospitales psiquiátricos y de otras especialidades médicas", "Alcaldía en extracto D.1", "Establecimientos económicos publicados; cobertura parcial/confidencialidad posible", "Año de actividad económica", "Actividad clínica, no exclusiva de mayores", "UE y personal ocupado, no camas, capacidad física ni residentes", "No es equivalente a CAAS clase 02; puede solaparse conceptualmente con CAAS clase 08/09 sin ser match"],
    ], columns=["fuente", "anio", "nombre", "unidad_observacion", "cobertura", "tamano_archivo_o_extracto", "referencia_temporal", "clasificacion", "variables_relevantes", "comparabilidad_y_limites"])

    backtesting = f"""# Potencial de backtesting de CAAS

## Dictamen

- **A. Calibrar utilización residencial:** Sí, de forma descriptiva y sólo para los pares con `USUARIOS_RES` y `CAPACIDAD` cuantitativos válidos. La documentación 2020 autoriza relacionar personas alojadas actualmente y capacidad instalada para identificar subocupación o sobreocupación. No representa demanda territorial ni una tasa anual.
- **B. Calibrar capacidad residencial:** Sí, para caracterizar capacidad instalada y camas observadas en las casas hogar para adultos mayores (clase 02), con cobertura y calidad documentadas.
- **C. Validar retrospectivamente cambios:** Parcialmente. Existen 2015 y 2020, con temática continuada, pero no son un panel y cambian la clasificación y el contexto operativo. No se debe inferir aperturas, cierres ni trayectorias individuales por diferencias de conteo.
- **D. Ninguna:** No aplica; hay utilidad descriptiva limitada para A–C.

## Datos adicionales necesarios

Para un backtesting territorial o de utilización se requerirían: identificador longitudinal validado o directorio histórico depurado; fecha homogénea de referencia; geografía completa y estable; definición compatible de plazas/camas/capacidad; flujos de admisión, egreso y estancia; y una medida independiente de población elegible o demanda. También sería necesario incorporar varianza/incertidumbre de las estimaciones de necesidad, lo cual esta etapa no calcula.

No se realizó backtesting, proyección, matching, geocodificación, imputación ni brecha demanda-oferta.
"""

    inv = inventory()
    dic = pd.concat([dictionary(), classes.rename(columns={"codigo": "variable", "descripcion": "definicion_oficial_o_diccionario"})[["anio", "tabla_origen", "variable", "definicion_oficial_o_diccionario", "poblacion_objetivo", "clasificacion", "relevancia_proyecto"]].rename(columns={"tabla_origen": "tabla", "poblacion_objetivo": "unidad", "relevancia_proyecto": "observacion_limitacion"}).assign(universo_unidad="Alojamientos", missing_cero_codigos="Códigos de clase oficiales")], ignore_index=True, sort=False)
    inv.to_csv(OUT / "inventario_caas.csv", index=False, encoding="utf-8-sig")
    dic.to_csv(OUT / "diccionario_variables_caas_relevantes.csv", index=False, encoding="utf-8-sig")
    audit.to_csv(OUT / "auditoria_capacidad_caas.csv", index=False, encoding="utf-8-sig")
    geo.to_csv(OUT / "auditoria_geografia_caas.csv", index=False, encoding="utf-8-sig")
    temporal.to_csv(OUT / "comparabilidad_temporal_caas.csv", index=False, encoding="utf-8-sig")
    (OUT / "potencial_backtesting_caas.md").write_text(backtesting, encoding="utf-8")
    validation_df = pd.DataFrame(validations)
    validation_df.to_csv(OUT / "validaciones_etapa_e_0.csv", index=False, encoding="utf-8-sig")

    rate = stats(cd20["razon_usuarios_residentes_capacidad"])
    total_60 = cd20["usuarios_mayores_60_estimados"].sum(min_count=1)
    failed = int((validation_df["estado"] == "FAIL").sum())
    report = f"""# ETAPA E.0 — Auditoría de CAAS y capacidad residencial

## Fuente y alcance

El workspace contiene dos momentos: **CAAS 2015** (Censo de Alojamientos de Asistencia Social, INEGI) y **Características de los Alojamientos de Asistencia Social 2020**, captado mediante el Cuestionario para Alojamientos de Asistencia Social como operativo especial del Censo de Población y Vivienda 2020. Las unidades de observación son alojamientos, usuarios residentes y trabajadores. CAAS 2015 levantó información nacional del 1 al 30 de septiembre de 2015; la documentación 2020 describe continuidad temática, pero no un panel longitudinal.

## Qué hay en Ciudad de México

El extracto 2020 tiene **{len(a20):,}** alojamientos en CDMX. La clase `02` —Casa hogar para adultos mayores— contiene **{len(cd20):,}** establecimientos y cubre **{cd20['MUN'].nunique()}** alcaldías. La tabla de usuarios tiene datos para **{int((link_u['_merge']=='both').sum()):,}** de esos establecimientos y la de trabajadores para **{int((link_t['_merge']=='both').sum()):,}**. No se imputaron los registros sin tabla asociada.

La clase 02 es explícitamente relevante; la clase 08 se relaciona con discapacidad mental pero no identifica adultos mayores por sí misma. Las demás clases no se agregan automáticamente. El catálogo completo, su población objetivo y el número observado por año están en `diccionario_variables_caas_relevantes.csv`.

## Capacidad, residentes y utilización

`CAPACIDAD` es el número de personas que el establecimiento podría alojar considerando espacio, instalaciones y personal. `CAMAS` es un conteo de camas y `USUARIOS_RES` es la cantidad de personas alojadas actualmente al levantamiento; no son admisiones, estancia media, personas únicas anuales ni demanda. La documentación oficial permite relacionar usuarios actuales con capacidad para identificar subocupación/sobreocupación, por lo que se calculó únicamente el cociente puntual para pares cuantitativos válidos: **{rate['n_validos']:,}** pares, mediana **{rate['mediana']:.3f}**, P95 **{rate['p95']:.3f}**. No se usa para una brecha demanda-oferta.

El archivo de auditoría reporta n, faltantes, ceros, mínimo, mediana, P90, P95, máximo, posibles códigos especiales, `residentes > capacidad` y `camas = 0 con residentes > 0`. No se corrigieron estos casos. Las categorías con valores extremos/códigos potenciales se excluyen de los resúmenes cuantitativos y permanecen reportadas para revisión.

## Personas mayores, discapacidad y personal

La tabla `TI_USU_CAAS_09.csv` permite sumar los indicadores 60–64, 65–69, 70–79 y 80+ sólo cuando los cuatro están disponibles. En clase 02 el total descriptivo disponible es **{total_60:,.0f}** usuarios de 60+; no equivale a una población individual longitudinal ni a dependencia. También existen `U_PCON_DISC` y `U_PCON_LIMI`, que son indicadores agregados de usuarios con discapacidad/limitación.

Hay `TRABAJADORES` y `VOLUNTARIOS_T`: los voluntarios corresponden a febrero de 2020, no tienen relación laboral y no se suman a trabajadores. Las ocupaciones de trabajadores están agrupadas; en particular la categoría de preparación de alimentos, cuidado y vigilancia no permite aislar cuidadores.

## Geografía y comparabilidad

Los archivos 2015 incluyen entidad, municipio/delegación, localidad, AGEB, manzana y coordenadas; los extractos 2020 locales incluyen entidad y demarcación. Para clase 02, CAAS 2015 cubre **{cd15['mun'].nunique()}** alcaldías y el extracto 2020 cubre **{cd20['MUN'].nunique()}** de las 16: por tanto, ninguno ofrece cobertura completa de alcaldías para este universo. No se geocodificó. Los refugios de mujeres pueden ocultar ubicación por seguridad, pero no se incluyeron en el universo de clase 02.

CAAS y CE no se comparan como conteos equivalentes: CAAS observa alojamientos de asistencia social y residentes/capacidad; CE 623311 observa unidades económicas de residencia para adultos mayores; CE 623111 es residencial clínico/no exclusivo de mayores. Sus universos, clasificaciones y reglas de publicación difieren. No se hizo matching establecimiento por establecimiento.

## Integridad y límites

Se ejecutaron **{len(validation_df)}** validaciones: **{len(validation_df)-failed} PASS** y **{failed} FAIL**. La trazabilidad, URLs de documentación oficial y SHA-256 de insumos/salidas está en `manifest_etapa_e_0.json`.

Esta etapa no ejecutó E.1, demanda futura, CONAPO, M1, densidades, geocodificación, imputación, unión con DENUE/CE ni semáforos.
"""
    (OUT / "reporte_etapa_e_0.md").write_text(report, encoding="utf-8")
    artefacts = [OUT / x for x in ["inventario_caas.csv", "diccionario_variables_caas_relevantes.csv", "auditoria_capacidad_caas.csv", "auditoria_geografia_caas.csv", "comparabilidad_temporal_caas.csv", "potencial_backtesting_caas.md", "validaciones_etapa_e_0.csv", "reporte_etapa_e_0.md"]] + [Path(__file__)]
    manifest = {
        "etapa": "E.0", "fecha_ejecucion": date.today().isoformat(),
        "insumos_y_documentacion": [{"ruta": p.relative_to(ROOT).as_posix(), "url": DOC_URLS.get(p), "fecha_descarga": DOC_DOWNLOAD_DATES.get(p), "sha256": sha256(p)} for p in [CAAS15 / "alojamientos_de_asistencia_social.xls", CAAS15 / "poblacion_trabajadora_del_alojamiento.xls", CAAS15 / "poblacion_usuaria_residente.xls", CAAS15 / "descripcion_de_archivos.xlsx", CAAS20 / "TR_ALO_CAAS_09.csv", CAAS20 / "TI_USU_CAAS_09.csv", CAAS20 / "TI_TRA_CAAS_09.csv", DOC15, DOC20, DDI20]],
        "artefactos_con_hash": [{"ruta": p.relative_to(ROOT).as_posix(), "sha256": sha256(p)} for p in artefacts],
        "notas": ["Los XLS 2015 requieren xlrd==2.0.1 sólo para lectura.", "El manifiesto no se auto-hashea para evitar referencia circular.", "No se construyó demanda ni una brecha demanda-oferta."],
    }
    (OUT / "manifest_etapa_e_0.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ETAPA E.0 completada: {len(validation_df)-failed} PASS, {failed} FAIL")
    print(f"CAAS 2020 CDMX clase 02: {len(cd20)} establecimientos; pares uso/capacidad válidos: {int(compatible.sum())}")


if __name__ == "__main__":
    main()

