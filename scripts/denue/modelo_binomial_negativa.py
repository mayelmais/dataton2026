"""Pronóstico DENUE con una binomial negativa bayesiana jerárquica."""

from __future__ import annotations

import argparse
import json
import os
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

# Evita intentos de escritura fuera del proyecto y la compilación C ausente en Windows.
_RUNTIME = Path(__file__).resolve().parent / ".runtime"
_RUNTIME.mkdir(exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(_RUNTIME / "matplotlib"))
os.environ.setdefault("NUMBA_CACHE_DIR", str(_RUNTIME / "numba"))
os.environ.setdefault(
    "PYTENSOR_FLAGS",
    f"cxx=,base_compiledir={(_RUNTIME / 'pytensor').as_posix()}",
)

import arviz as az
import numpy as np
import pandas as pd
import pymc as pm


ANIOS = (2019, 2022, 2024, 2026)
HORIZONTES = {1: 2027, 3: 2029, 5: 2031}
UMBRAL_TENDENCIA = 0.05
SEMILLA = 20260915
UMBRAL_IDENTIDAD = 0.72
DISTANCIA_MAXIMA_METROS = 120.0


def raiz_repositorio() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    for padre in actual.parents:
        if (padre / "Data").exists():
            return padre
    raise FileNotFoundError("No se encontró la carpeta Data del repositorio.")


def cargar_panel(raiz: Path, anios: tuple[int, ...] = ANIOS) -> tuple[pd.DataFrame, list[str], list[str]]:
    partes: list[pd.DataFrame] = []
    for anio in anios:
        ruta = raiz / "Data" / "processed" / "denue" / f"denue_cdmx_adultos_mayores_{anio}_limpio.csv"
        datos = pd.read_csv(
            ruta,
            encoding="utf-8-sig",
            dtype={"Cve_Ent": str, "Cve_Mun": str, "Codigo_SCIAN": str},
        )
        datos["municipio"] = datos["Cve_Mun"].str.strip().str.zfill(3)
        datos["scian"] = datos["Codigo_SCIAN"].str.strip()
        conteos = datos.groupby(["municipio", "scian"], as_index=False).size()
        conteos["anio"] = anio
        partes.append(conteos.rename(columns={"size": "conteo"}))

    observados = pd.concat(partes, ignore_index=True)
    municipios = sorted(observados["municipio"].unique().tolist())
    scianes = sorted(observados["scian"].unique().tolist())
    indice = pd.MultiIndex.from_product(
        [municipios, scianes, list(anios)], names=["municipio", "scian", "anio"]
    )
    panel = (
        observados.set_index(["municipio", "scian", "anio"])
        .reindex(indice, fill_value=0)
        .reset_index()
    )
    panel["municipio_idx"] = pd.Categorical(panel["municipio"], categories=municipios).codes
    panel["scian_idx"] = pd.Categorical(panel["scian"], categories=scianes).codes
    panel["tiempo"] = panel["anio"] - 2026
    return panel, municipios, scianes


def cargar_nombres_municipio(raiz: Path) -> dict[str, str]:
    ruta = raiz / "Data" / "processed" / "geoestadistico" / "cdmx_municipality.json"
    contenido = json.loads(ruta.read_text(encoding="utf-8-sig"))
    return {zona["official_code"]: zona["name"] for zona in contenido["zones"]}


def normalizar_texto(valor) -> str:
    if pd.isna(valor):
        return ""
    texto = unicodedata.normalize("NFKD", str(valor).upper())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^A-Z0-9 ]+", " ", texto)
    texto = re.sub(
        r"\b(SA|DE|CV|SAPI|AC|IAP|SC|RL|EL|LA|LOS|LAS|DEL|Y|EN)\b",
        " ",
        texto,
    )
    return re.sub(r"\s+", " ", texto).strip()


def similitud(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def distancia_metros(lat1, lon1, lat2, lon2) -> float:
    if any(pd.isna(v) for v in [lat1, lon1, lat2, lon2]):
        return float("inf")
    dy = (float(lat1) - float(lat2)) * 111_320.0
    lat_prom = np.deg2rad((float(lat1) + float(lat2)) / 2.0)
    dx = (float(lon1) - float(lon2)) * 111_320.0 * np.cos(lat_prom)
    return float(np.sqrt(dx * dx + dy * dy))


def cargar_denue_crudo(raiz: Path, anio: int) -> pd.DataFrame:
    ruta = (
        raiz
        / "Data"
        / "raw"
        / "denue"
        / f"denue_{anio}"
        / "conjunto_de_datos"
        / f"denue_cdmx_adultos_mayores_{anio}.csv"
    )
    datos = pd.read_csv(
        ruta,
        encoding="utf-8-sig",
        dtype={"id": str, "codigo_act": str, "cve_mun": str, "ageb": str, "clee": str},
    )
    for columna in ["clee", "fecha_alta"]:
        if columna not in datos.columns:
            datos[columna] = ""
    datos["anio"] = anio
    datos["id_denue"] = datos["id"].astype(str).str.strip()
    datos["municipio_codigo"] = datos["cve_mun"].astype(str).str.strip().str.zfill(3)
    datos["scian"] = datos["codigo_act"].astype(str).str.strip()
    datos["nombre_norm"] = datos["nom_estab"].map(normalizar_texto)
    datos["razon_norm"] = datos["raz_social"].map(normalizar_texto)
    datos["nombre_identidad"] = (
        datos["nombre_norm"].where(datos["nombre_norm"].ne(""), datos["razon_norm"])
    )
    direccion = (
        datos.get("tipo_vial", "").fillna("").astype(str)
        + " "
        + datos.get("nom_vial", "").fillna("").astype(str)
        + " "
        + datos.get("numero_ext", "").fillna("").astype(str)
        + " "
        + datos.get("nomb_asent", "").fillna("").astype(str)
        + " "
        + datos.get("cod_postal", "").fillna("").astype(str)
    )
    datos["direccion_norm"] = direccion.map(normalizar_texto)
    datos["latitud"] = pd.to_numeric(datos["latitud"], errors="coerce")
    datos["longitud"] = pd.to_numeric(datos["longitud"], errors="coerce")
    columnas = [
        "anio", "id_denue", "clee", "nom_estab", "raz_social", "nombre_identidad",
        "direccion_norm", "municipio_codigo", "municipio", "scian", "nombre_act",
        "per_ocu", "latitud", "longitud", "fecha_alta",
    ]
    return datos[columnas].copy()


def puntuar_identidad(actual: pd.Series, previo: pd.Series) -> tuple[float, float, float, float, float]:
    nombre = max(
        similitud(actual["nombre_identidad"], previo["nombre_identidad"]),
        similitud(normalizar_texto(actual.get("raz_social")), normalizar_texto(previo.get("raz_social"))),
    )
    direccion = similitud(actual["direccion_norm"], previo["direccion_norm"])
    distancia = distancia_metros(actual["latitud"], actual["longitud"], previo["latitud"], previo["longitud"])
    geo = max(0.0, 1.0 - distancia / DISTANCIA_MAXIMA_METROS)
    mismo_scian = float(actual["scian"] == previo["scian"])
    score = 0.45 * nombre + 0.20 * direccion + 0.20 * geo + 0.15 * mismo_scian
    return float(score), float(nombre), float(direccion), float(geo), float(distancia)


def construir_identidad_longitudinal(raiz: Path, anios: tuple[int, ...] = ANIOS) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    registros = {anio: cargar_denue_crudo(raiz, anio) for anio in anios}
    identidades_previas: dict[str, str] = {}
    filas: list[dict] = []
    pares: list[dict] = []
    siguiente = 1

    previo = registros[anios[0]].copy()
    previo["identidad_longitudinal"] = [f"DENUE_LON_{i:05d}" for i in range(1, len(previo) + 1)]
    siguiente = len(previo) + 1
    for _, fila in previo.iterrows():
        identidades_previas[fila["id_denue"]] = fila["identidad_longitudinal"]
        filas.append({**fila.to_dict(), "identidad_longitudinal": fila["identidad_longitudinal"],
                      "metodo_union": "anio_inicial", "score_union": 1.0,
                      "id_denue_anterior": "", "cambio_scian": False, "distancia_union_m": 0.0})

    for anio in anios[1:]:
        actual = registros[anio].copy()
        usados_previos: set[int] = set()
        asignaciones: list[dict] = []

        prev_por_id = {row["id_denue"]: idx for idx, row in previo.iterrows()}
        for idx, row in actual.iterrows():
            idx_previo = prev_por_id.get(row["id_denue"])
            if idx_previo is not None and idx_previo not in usados_previos:
                p = previo.loc[idx_previo]
                usados_previos.add(idx_previo)
                asignaciones.append({
                    "idx_actual": idx, "idx_previo": idx_previo,
                    "identidad": p["identidad_longitudinal"], "metodo": "mismo_id",
                    "score": 1.0, "nombre": 1.0, "direccion": 1.0, "geo": 1.0,
                    "distancia": distancia_metros(row["latitud"], row["longitud"], p["latitud"], p["longitud"]),
                })

        actual_asignados = {a["idx_actual"] for a in asignaciones}
        for idx, row in actual.loc[~actual.index.isin(actual_asignados)].iterrows():
            candidatos = previo.loc[
                (~previo.index.isin(usados_previos))
                & (previo["municipio_codigo"].eq(row["municipio_codigo"]))
            ]
            mejor = None
            for idx_previo, p in candidatos.iterrows():
                score, nombre, direccion, geo, distancia = puntuar_identidad(row, p)
                if distancia > 300 and nombre < 0.82:
                    continue
                if mejor is None or score > mejor["score"]:
                    mejor = {
                        "idx_actual": idx, "idx_previo": idx_previo,
                        "identidad": p["identidad_longitudinal"], "metodo": "union_probable",
                        "score": score, "nombre": nombre, "direccion": direccion,
                        "geo": geo, "distancia": distancia,
                    }
            if mejor and mejor["score"] >= UMBRAL_IDENTIDAD:
                usados_previos.add(mejor["idx_previo"])
                asignaciones.append(mejor)

        asignacion_por_idx = {a["idx_actual"]: a for a in asignaciones}
        identidades_actuales = []
        for idx, row in actual.iterrows():
            asignacion = asignacion_por_idx.get(idx)
            if asignacion:
                p = previo.loc[asignacion["idx_previo"]]
                identidad = asignacion["identidad"]
                metodo = asignacion["metodo"]
                score = asignacion["score"]
                id_anterior = p["id_denue"]
                cambio_scian = row["scian"] != p["scian"]
                distancia = asignacion["distancia"]
                pares.append({
                    "anio_anterior": int(p["anio"]), "anio_actual": anio,
                    "identidad_longitudinal": identidad, "id_denue_anterior": id_anterior,
                    "id_denue_actual": row["id_denue"], "metodo_union": metodo,
                    "score_union": score, "similitud_nombre": asignacion["nombre"],
                    "similitud_direccion": asignacion["direccion"], "score_geo": asignacion["geo"],
                    "distancia_union_m": distancia, "scian_anterior": p["scian"],
                    "scian_actual": row["scian"], "cambio_id": id_anterior != row["id_denue"],
                    "cambio_scian": cambio_scian,
                })
            else:
                identidad = f"DENUE_LON_{siguiente:05d}"
                siguiente += 1
                metodo = "sin_union_nueva_identidad"
                score = 0.0
                id_anterior = ""
                cambio_scian = False
                distancia = np.nan
            identidades_actuales.append(identidad)
            filas.append({**row.to_dict(), "identidad_longitudinal": identidad,
                          "metodo_union": metodo, "score_union": score,
                          "id_denue_anterior": id_anterior, "cambio_scian": cambio_scian,
                          "distancia_union_m": distancia})

        actual["identidad_longitudinal"] = identidades_actuales
        previo = actual

    identidad = pd.DataFrame(filas)
    cambios = pd.DataFrame(pares)
    resumen = {
        "metodo": "Union longitudinal por ID, nombre/razon social, direccion, municipio, SCIAN y distancia.",
        "umbral_identidad": UMBRAL_IDENTIDAD,
        "distancia_maxima_metros_score": DISTANCIA_MAXIMA_METROS,
        "registros_por_anio": identidad.groupby("anio").size().astype(int).to_dict(),
        "identidades_unicas": int(identidad["identidad_longitudinal"].nunique()),
        "uniones_probables_cambio_id": int(cambios.loc[cambios["cambio_id"]].shape[0]) if not cambios.empty else 0,
        "uniones_con_reclasificacion_scian": int(cambios.loc[cambios["cambio_scian"]].shape[0]) if not cambios.empty else 0,
        "nuevas_identidades_por_anio": identidad.loc[
            identidad["metodo_union"].eq("sin_union_nueva_identidad")
        ].groupby("anio").size().astype(int).to_dict(),
    }
    if not cambios.empty:
        resumen["uniones_por_metodo"] = cambios.groupby("metodo_union").size().astype(int).to_dict()
    return identidad, cambios, resumen


def detectar_posibles_duplicados(identidad: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    filas: list[dict] = []
    for anio, datos_anio in identidad.groupby("anio"):
        datos_anio = datos_anio.reset_index(drop=True)
        for i in range(len(datos_anio)):
            a = datos_anio.iloc[i]
            for j in range(i + 1, len(datos_anio)):
                b = datos_anio.iloc[j]
                if a["municipio_codigo"] != b["municipio_codigo"]:
                    continue
                nombre = similitud(a["nombre_identidad"], b["nombre_identidad"])
                direccion = similitud(a["direccion_norm"], b["direccion_norm"])
                distancia = distancia_metros(a["latitud"], a["longitud"], b["latitud"], b["longitud"])
                if distancia > 150 and nombre < 0.90:
                    continue
                geo = max(0.0, 1.0 - distancia / DISTANCIA_MAXIMA_METROS)
                mismo_scian = a["scian"] == b["scian"]
                score = 0.55 * nombre + 0.25 * direccion + 0.20 * geo
                if score >= 0.85:
                    filas.append({
                        "anio": int(anio),
                        "id_denue_1": a["id_denue"],
                        "id_denue_2": b["id_denue"],
                        "identidad_1": a["identidad_longitudinal"],
                        "identidad_2": b["identidad_longitudinal"],
                        "municipio_codigo": a["municipio_codigo"],
                        "municipio": a["municipio"],
                        "scian_1": a["scian"],
                        "scian_2": b["scian"],
                        "mismo_scian": bool(mismo_scian),
                        "score_duplicado": float(score),
                        "similitud_nombre": float(nombre),
                        "similitud_direccion": float(direccion),
                        "distancia_m": float(distancia),
                        "nombre_1": a["nom_estab"],
                        "nombre_2": b["nom_estab"],
                    })
    duplicados = pd.DataFrame(filas)
    resumen = {
        "criterio": "Pares del mismo anio y municipio con score >= 0.85 usando nombre, direccion y distancia.",
        "pares_posibles_duplicados": int(len(duplicados)),
    }
    if not duplicados.empty:
        resumen["pares_por_anio"] = duplicados.groupby("anio").size().astype(int).to_dict()
    return duplicados, resumen


def construir_modelo(panel: pd.DataFrame, municipios: list[str], scianes: list[str]) -> pm.Model:
    coords = {
        "observacion": np.arange(len(panel)),
        "municipio": municipios,
        "scian": scianes,
    }
    with pm.Model(coords=coords) as modelo:
        municipio_idx = pm.Data("municipio_idx", panel["municipio_idx"].to_numpy(), dims="observacion")
        scian_idx = pm.Data("scian_idx", panel["scian_idx"].to_numpy(), dims="observacion")
        tiempo = pm.Data("tiempo", panel["tiempo"].to_numpy(dtype=float), dims="observacion")

        alpha = pm.Normal("alpha", mu=np.log(2.0), sigma=1.5)
        beta = pm.Normal("beta", mu=0.0, sigma=0.10)

        gamma_raw = pm.Normal("gamma_raw", mu=0.0, sigma=1.0, dims="scian")
        delta_raw = pm.Normal("delta_raw", mu=0.0, sigma=0.08, dims="scian")
        gamma = pm.Deterministic("gamma", gamma_raw - pm.math.mean(gamma_raw), dims="scian")
        delta = pm.Deterministic("delta", delta_raw - pm.math.mean(delta_raw), dims="scian")

        sigma_u = pm.HalfNormal("sigma_u", sigma=1.0)
        u_raw = pm.Normal("u_raw", mu=0.0, sigma=1.0, dims="municipio")
        u = pm.Deterministic("u", u_raw * sigma_u, dims="municipio")

        phi = pm.HalfNormal("phi", sigma=10.0)
        eta = alpha + gamma[scian_idx] + u[municipio_idx] + (
            beta + delta[scian_idx]
        ) * tiempo
        mu = pm.Deterministic("mu", pm.math.exp(eta), dims="observacion")
        pm.NegativeBinomial(
            "conteo",
            mu=mu,
            alpha=phi,
            observed=panel["conteo"].to_numpy(dtype=int),
            dims="observacion",
        )
    return modelo


def ajustar(panel: pd.DataFrame, municipios: list[str], scianes: list[str], draws: int, tune: int):
    modelo = construir_modelo(panel, municipios, scianes)
    with modelo:
        idata = pm.sample(
            draws=draws,
            tune=tune,
            chains=4,
            cores=4,
            target_accept=0.92,
            nuts_sampler="nutpie",
            random_seed=SEMILLA,
            return_inferencedata=True,
            progressbar=False,
        )
    return modelo, idata


def apilar(idata, variable: str) -> np.ndarray:
    valores = idata.posterior[variable].stack(muestra=("chain", "draw"))
    dims = [d for d in valores.dims if d != "muestra"] + ["muestra"]
    return np.asarray(valores.transpose(*dims))


def parametros_posteriores(idata):
    return {
        "alpha": apilar(idata, "alpha").reshape(-1),
        "beta": apilar(idata, "beta").reshape(-1),
        "gamma": apilar(idata, "gamma"),
        "delta": apilar(idata, "delta"),
        "u": apilar(idata, "u"),
        "phi": apilar(idata, "phi").reshape(-1),
    }


def clasificar_probabilidades(crecimiento: np.ndarray) -> tuple[float, float, float]:
    p_exp = float(np.mean(crecimiento > UMBRAL_TENDENCIA))
    p_con = float(np.mean(crecimiento < -UMBRAL_TENDENCIA))
    p_est = float(1.0 - p_exp - p_con)
    return p_exp, max(0.0, p_est), p_con


def resumen_vector(valores: np.ndarray) -> dict[str, float]:
    q = np.quantile(valores, [0.025, 0.10, 0.50, 0.90, 0.975])
    return {
        "p02_5": float(q[0]), "p10": float(q[1]), "mediana": float(q[2]),
        "p90": float(q[3]), "p97_5": float(q[4]), "media": float(np.mean(valores)),
    }


def simular_resultados(idata, panel: pd.DataFrame, municipios: list[str], scianes: list[str], nombres: dict[str, str]):
    p = parametros_posteriores(idata)
    rng = np.random.default_rng(SEMILLA + 1)
    filas_scian: list[dict] = []
    filas_total: list[dict] = []
    mu_base_todos: dict[tuple[int, int], np.ndarray] = {}
    base_observado: dict[tuple[int, int], int] = {}
    panel_base = panel.loc[panel["anio"].eq(2026)].set_index(["municipio", "scian"])["conteo"]

    for i, municipio in enumerate(municipios):
        for s, scian in enumerate(scianes):
            eta0 = p["alpha"] + p["gamma"][s] + p["u"][i]
            base = int(panel_base.get((municipio, scian), 0))
            base_observado[(i, s)] = base
            # Ancla la proyección al último conteo real; para una celda en cero
            # conserva la intensidad posterior para permitir nuevas aperturas.
            mu_base_todos[(i, s)] = np.full_like(p["alpha"], base, dtype=float) if base > 0 else np.exp(eta0)

    for horizonte, anio_objetivo in HORIZONTES.items():
        mu_futuro_todos: dict[tuple[int, int], np.ndarray] = {}
        y_futuro_todos: dict[tuple[int, int], np.ndarray] = {}
        for i, municipio in enumerate(municipios):
            for s, scian in enumerate(scianes):
                pendiente = p["beta"] + p["delta"][s]
                mu_base = mu_base_todos[(i, s)]
                mu_futuro = mu_base * np.exp(pendiente * horizonte)
                # Gamma-Poisson equivale a NB2 y admite phi no entero.
                intensidad = rng.gamma(shape=p["phi"], scale=mu_futuro / p["phi"])
                y_futuro = rng.poisson(intensidad)
                crecimiento = mu_futuro / mu_base - 1.0
                p_exp, p_est, p_con = clasificar_probabilidades(crecimiento)
                pred = resumen_vector(y_futuro)
                esperado = resumen_vector(mu_futuro)
                crec = resumen_vector(crecimiento)
                mu_futuro_todos[(i, s)] = mu_futuro
                y_futuro_todos[(i, s)] = y_futuro
                filas_scian.append({
                    "cvegeo_mun": f"09{municipio}", "cve_mun": municipio,
                    "municipio": nombres.get(f"09{municipio}", municipio), "codigo_scian": scian,
                    "anio_base": 2026, "conteo_base_observado": base_observado[(i, s)],
                    "horizonte_anios": horizonte, "anio_objetivo": anio_objetivo,
                    "conteo_esperado": esperado["mediana"], "conteo_media": esperado["media"],
                    "intervalo_80_bajo": pred["p10"], "intervalo_80_alto": pred["p90"],
                    "intervalo_95_bajo": pred["p02_5"], "intervalo_95_alto": pred["p97_5"],
                    "crecimiento_mediano": crec["mediana"], "crecimiento_95_bajo": crec["p02_5"],
                    "crecimiento_95_alto": crec["p97_5"], "probabilidad_expansion": p_exp,
                    "probabilidad_estabilidad": p_est, "probabilidad_contraccion": p_con,
                    "clasificacion": max({"expansion": p_exp, "estabilidad": p_est, "contraccion": p_con}, key={"expansion": p_exp, "estabilidad": p_est, "contraccion": p_con}.get),
                    "confianza_clasificacion": max(p_exp, p_est, p_con),
                    "estado_resultado": "final_denue_pendiente_caas",
                })

        for i, municipio in enumerate(municipios):
            # El agregado se ancla exactamente al total observado de 2026. Las
            # celdas SCIAN en cero requieren un modelo de aperturas separado y
            # no deben inflar el total municipal por simple suavizado.
            mu_base = sum(
                np.full_like(p["alpha"], base_observado[(i, s)], dtype=float)
                for s in range(len(scianes))
            )
            mu_futuro = sum(
                base_observado[(i, s)] * np.exp((p["beta"] + p["delta"][s]) * horizonte)
                for s in range(len(scianes))
            )
            intensidad_total = rng.gamma(shape=p["phi"], scale=mu_futuro / p["phi"])
            y_futuro = rng.poisson(intensidad_total)
            crecimiento = mu_futuro / mu_base - 1.0
            p_exp, p_est, p_con = clasificar_probabilidades(crecimiento)
            pred = resumen_vector(y_futuro)
            esperado = resumen_vector(mu_futuro)
            crec = resumen_vector(crecimiento)
            probs = {"expansion": p_exp, "estabilidad": p_est, "contraccion": p_con}
            filas_total.append({
                "cvegeo_mun": f"09{municipio}", "cve_mun": municipio,
                "municipio": nombres.get(f"09{municipio}", municipio), "anio_base": 2026,
                "conteo_base_observado": sum(base_observado[(i, s)] for s in range(len(scianes))),
                "horizonte_anios": horizonte, "anio_objetivo": anio_objetivo,
                "conteo_esperado": esperado["mediana"], "conteo_media": esperado["media"],
                "intervalo_80_bajo": pred["p10"], "intervalo_80_alto": pred["p90"],
                "intervalo_95_bajo": pred["p02_5"], "intervalo_95_alto": pred["p97_5"],
                "crecimiento_mediano": crec["mediana"], "crecimiento_95_bajo": crec["p02_5"],
                "crecimiento_95_alto": crec["p97_5"], "probabilidad_expansion": p_exp,
                "probabilidad_estabilidad": p_est, "probabilidad_contraccion": p_con,
                "clasificacion": max(probs, key=probs.get), "confianza_clasificacion": max(probs.values()),
                "estado_resultado": "final_denue_pendiente_caas",
            })
    return pd.DataFrame(filas_scian), pd.DataFrame(filas_total)


def resumir_parametros(idata, municipios: list[str], scianes: list[str]):
    p = parametros_posteriores(idata)
    filas_fijas = []
    for nombre, valores in [("intercepto_general", p["alpha"]), ("pendiente_general_anual", p["beta"]), ("dispersion_phi", p["phi"])]:
        r = resumen_vector(valores)
        filas_fijas.append({"parametro": nombre, "nivel": "general", **r})
    for s, scian in enumerate(scianes):
        for nombre, valores in [("efecto_nivel_scian", p["gamma"][s]), ("efecto_pendiente_scian", p["delta"][s])]:
            r = resumen_vector(valores)
            filas_fijas.append({"parametro": nombre, "nivel": scian, **r})

    filas_mun = []
    for i, municipio in enumerate(municipios):
        for nombre, valores in [("efecto_nivel_alcaldia", p["u"][i])]:
            r = resumen_vector(valores)
            filas_mun.append({"cvegeo_mun": f"09{municipio}", "cve_mun": municipio, "parametro": nombre, **r})
    return pd.DataFrame(filas_fijas), pd.DataFrame(filas_mun)


def diagnosticos_mcmc(idata) -> dict:
    vars_revision = ["alpha", "beta", "gamma", "delta", "sigma_u", "phi", "u"]
    resumen = az.summary(idata, var_names=vars_revision, round_to=None)
    divergencias = int(idata.sample_stats["diverging"].sum().values)
    return {
        "divergencias": divergencias,
        "rhat_max": float(resumen["r_hat"].max()),
        "ess_bulk_min": float(resumen["ess_bulk"].min()),
        "ess_tail_min": float(resumen["ess_tail"].min()),
    }


def validar_probabilidades(tabla: pd.DataFrame) -> dict:
    suma = tabla[["probabilidad_expansion", "probabilidad_estabilidad", "probabilidad_contraccion"]].sum(axis=1)
    intervalos = (
        (tabla["intervalo_95_bajo"] <= tabla["conteo_esperado"])
        & (tabla["conteo_esperado"] <= tabla["intervalo_95_alto"])
        & (tabla["intervalo_80_bajo"] <= tabla["conteo_esperado"])
        & (tabla["conteo_esperado"] <= tabla["intervalo_80_alto"])
    )
    return {
        "max_error_suma_probabilidades": float(np.max(np.abs(suma - 1.0))),
        "probabilidades_en_rango": bool(((tabla.filter(like="probabilidad_") >= 0) & (tabla.filter(like="probabilidad_") <= 1)).all().all()),
        "pronosticos_dentro_intervalos": bool(intervalos.all()),
        "intervalos_no_negativos": bool((tabla["intervalo_95_bajo"] >= 0).all()),
    }


def categoria_observada(base: int, futuro: int) -> str:
    if base == 0:
        return "expansion" if futuro > 0 else "estabilidad"
    crecimiento = futuro / base - 1.0
    if crecimiento > UMBRAL_TENDENCIA:
        return "expansion"
    if crecimiento < -UMBRAL_TENDENCIA:
        return "contraccion"
    return "estabilidad"


def validacion_temporal(raiz: Path, draws: int, tune: int) -> pd.DataFrame:
    filas = []
    for entrenamiento, objetivo in [((2019, 2022), 2024), ((2019, 2022, 2024), 2026)]:
        panel, municipios, scianes = cargar_panel(raiz, entrenamiento)
        _, idata = ajustar(panel, municipios, scianes, draws=draws, tune=tune)
        p = parametros_posteriores(idata)
        real, _, _ = cargar_panel(raiz, (objetivo,))
        mapa_real = real.set_index(["municipio", "scian"])["conteo"].to_dict()
        ultimo_anio = max(entrenamiento)
        mapa_base = panel.loc[panel["anio"].eq(ultimo_anio)].set_index(["municipio", "scian"])["conteo"].to_dict()
        tiempo_obj = objetivo - 2026
        tiempo_base = ultimo_anio - 2026
        rng = np.random.default_rng(SEMILLA + objetivo)
        for i, municipio in enumerate(municipios):
            acumulado_mu_obj = np.zeros_like(p["alpha"])
            acumulado_mu_base = np.zeros_like(p["alpha"])
            acumulado_sim = np.zeros_like(p["alpha"], dtype=int)
            observado_total = 0
            base_total = 0
            for s, scian in enumerate(scianes):
                pendiente = p["beta"] + p["delta"][s]
                eta_base = p["alpha"] + p["gamma"][s] + p["u"][i] + (p["beta"] + p["delta"][s]) * tiempo_base
                observado = int(mapa_real.get((municipio, scian), 0))
                base = int(mapa_base.get((municipio, scian), 0))
                mu_base = np.full_like(p["alpha"], base, dtype=float) if base > 0 else np.exp(eta_base)
                mu = mu_base * np.exp(pendiente * (objetivo - ultimo_anio))
                crecimiento = mu / mu_base - 1.0
                p_exp, p_est, p_con = clasificar_probabilidades(crecimiento)
                probs = {"expansion": p_exp, "estabilidad": p_est, "contraccion": p_con}
                intensidad = rng.gamma(shape=p["phi"], scale=mu / p["phi"])
                sim = rng.poisson(intensidad)
                q = np.quantile(sim, [0.025, 0.5, 0.975])
                prediccion_puntual = float(np.median(mu))
                clase_real = categoria_observada(base, observado)
                clase_predicha = max(probs, key=probs.get)
                brier = sum((probs[c] - float(c == clase_real)) ** 2 for c in probs)
                filas.append({
                    "anios_entrenamiento": "-".join(map(str, entrenamiento)), "anio_objetivo": objetivo,
                    "nivel": "alcaldia_scian", "cvegeo_mun": f"09{municipio}",
                    "codigo_scian": scian, "observado": observado,
                    "prediccion_mediana": prediccion_puntual, "intervalo_95_bajo": float(q[0]),
                    "intervalo_95_alto": float(q[2]), "error_absoluto": float(abs(prediccion_puntual - observado)),
                    "error_absoluto_persistencia": float(abs(base - observado)),
                    "cubierto_95": bool(q[0] <= observado <= q[2]), "conteo_base": base,
                    "probabilidad_expansion": p_exp, "probabilidad_estabilidad": p_est,
                    "probabilidad_contraccion": p_con, "clase_observada": clase_real,
                    "clase_predicha": clase_predicha, "clasificacion_correcta": clase_real == clase_predicha,
                    "brier_multiclase": float(brier),
                })
                if base > 0:
                    acumulado_mu_obj += base * np.exp(pendiente * (objetivo - ultimo_anio))
                    acumulado_mu_base += base
                observado_total += observado
                base_total += base

            crecimiento_total = acumulado_mu_obj / acumulado_mu_base - 1.0
            p_exp, p_est, p_con = clasificar_probabilidades(crecimiento_total)
            probs = {"expansion": p_exp, "estabilidad": p_est, "contraccion": p_con}
            intensidad_total = rng.gamma(shape=p["phi"], scale=acumulado_mu_obj / p["phi"])
            acumulado_sim = rng.poisson(intensidad_total)
            q = np.quantile(acumulado_sim, [0.025, 0.5, 0.975])
            prediccion_puntual = float(np.median(acumulado_mu_obj))
            clase_real = categoria_observada(base_total, observado_total)
            clase_predicha = max(probs, key=probs.get)
            brier = sum((probs[c] - float(c == clase_real)) ** 2 for c in probs)
            filas.append({
                "anios_entrenamiento": "-".join(map(str, entrenamiento)), "anio_objetivo": objetivo,
                "nivel": "alcaldia_total", "cvegeo_mun": f"09{municipio}", "codigo_scian": "TOTAL",
                "observado": observado_total, "prediccion_mediana": prediccion_puntual,
                "intervalo_95_bajo": float(q[0]), "intervalo_95_alto": float(q[2]),
                "error_absoluto": float(abs(prediccion_puntual - observado_total)),
                "error_absoluto_persistencia": float(abs(base_total - observado_total)),
                "cubierto_95": bool(q[0] <= observado_total <= q[2]), "conteo_base": base_total,
                "probabilidad_expansion": p_exp, "probabilidad_estabilidad": p_est,
                "probabilidad_contraccion": p_con, "clase_observada": clase_real,
                "clase_predicha": clase_predicha, "clasificacion_correcta": clase_real == clase_predicha,
                "brier_multiclase": float(brier),
            })
    return pd.DataFrame(filas)


def guardar_identidad_longitudinal(raiz: Path, parciales: Path, finales: Path) -> dict:
    parciales.mkdir(parents=True, exist_ok=True)
    identidad, cambios_identidad, resumen_identidad = construir_identidad_longitudinal(raiz)
    duplicados, resumen_duplicados = detectar_posibles_duplicados(identidad)
    identidad.to_csv(parciales / "denue_identidad_longitudinal.csv", index=False, encoding="utf-8-sig")
    cambios_identidad.to_csv(parciales / "denue_cambios_identidad.csv", index=False, encoding="utf-8-sig")
    duplicados.to_csv(parciales / "denue_posibles_duplicados.csv", index=False, encoding="utf-8-sig")
    resumen_identidad["posibles_duplicados"] = resumen_duplicados
    (parciales / "denue_resumen_identidad.json").write_text(
        json.dumps(resumen_identidad, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    diagnosticos_ruta = finales / "denue_diagnosticos.json"
    if diagnosticos_ruta.exists():
        diagnosticos = json.loads(diagnosticos_ruta.read_text(encoding="utf-8"))
        diagnosticos["identidad_longitudinal"] = resumen_identidad
        diagnosticos_ruta.write_text(
            json.dumps(diagnosticos, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return resumen_identidad


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--draws", type=int, default=1200)
    parser.add_argument("--tune", type=int, default=1200)
    parser.add_argument("--validation-draws", type=int, default=600)
    parser.add_argument("--validation-tune", type=int, default=600)
    parser.add_argument("--skip-validation", action="store_true")
    parser.add_argument("--solo-identidad", action="store_true")
    args = parser.parse_args()

    raiz = raiz_repositorio()
    base_salida = raiz / "Data" / "modelo_denue"
    salida = base_salida / "finales"
    parciales = base_salida / "parciales"
    salida.mkdir(parents=True, exist_ok=True)
    parciales.mkdir(parents=True, exist_ok=True)

    resumen_identidad = guardar_identidad_longitudinal(raiz, parciales, salida)
    if args.solo_identidad:
        print(json.dumps({"identidad_longitudinal": resumen_identidad}, ensure_ascii=False, indent=2))
        return

    panel, municipios, scianes = cargar_panel(raiz)
    nombres = cargar_nombres_municipio(raiz)
    modelo, idata = ajustar(panel, municipios, scianes, args.draws, args.tune)
    por_scian, total = simular_resultados(idata, panel, municipios, scianes, nombres)
    parametros, efectos = resumir_parametros(idata, municipios, scianes)

    por_scian.to_csv(salida / "denue_pronostico_alcaldia_scian.csv", index=False, encoding="utf-8-sig")
    total.to_csv(salida / "denue_pronostico_alcaldia_total.csv", index=False, encoding="utf-8-sig")
    parametros.to_csv(salida / "denue_parametros_fijos.csv", index=False, encoding="utf-8-sig")
    efectos.to_csv(salida / "denue_efectos_alcaldia.csv", index=False, encoding="utf-8-sig")
    idata.to_netcdf(salida / "denue_modelo_posterior.nc")

    validacion = pd.DataFrame()
    if not args.skip_validation:
        validacion = validacion_temporal(raiz, args.validation_draws, args.validation_tune)
        validacion.to_csv(salida / "denue_validacion_temporal.csv", index=False, encoding="utf-8-sig")

    diagnosticos = {
        "estado_resultado": "final_denue_pendiente_caas",
        "modelo": "Binomial negativa bayesiana jerárquica",
        "formula": "log(mu)=alpha+gamma_scian+u_municipio+(beta+delta_scian)*(anio-2026)",
        "anios": list(ANIOS), "horizontes": HORIZONTES, "umbral_tendencia": UMBRAL_TENDENCIA,
        "filas_panel": len(panel), "municipios": len(municipios), "clases_scian": len(scianes),
        "mcmc": diagnosticos_mcmc(idata),
        "comprobaciones_scian": validar_probabilidades(por_scian),
        "comprobaciones_total": validar_probabilidades(total),
        "identidad_longitudinal": resumen_identidad,
    }
    if not validacion.empty:
        validacion_total = validacion.loc[validacion["nivel"].eq("alcaldia_total")]
        diagnosticos["validacion_temporal"] = {
            "nivel_principal": "alcaldia_total",
            "mae": float(validacion_total["error_absoluto"].mean()),
            "mae_persistencia": float(validacion_total["error_absoluto_persistencia"].mean()),
            "cobertura_95": float(validacion_total["cubierto_95"].mean()),
            "brier_multiclase": float(validacion_total["brier_multiclase"].mean()),
            "exactitud_clasificacion": float(validacion_total["clasificacion_correcta"].mean()),
            "por_corte": validacion_total.groupby("anio_objetivo").agg(
                mae=("error_absoluto", "mean"),
                mae_persistencia=("error_absoluto_persistencia", "mean"),
                cobertura_95=("cubierto_95", "mean"),
                brier_multiclase=("brier_multiclase", "mean"),
                exactitud_clasificacion=("clasificacion_correcta", "mean"),
            ).to_dict(orient="index"),
        }
    (salida / "denue_diagnosticos.json").write_text(json.dumps(diagnosticos, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(diagnosticos, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
