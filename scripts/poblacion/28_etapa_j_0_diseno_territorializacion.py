"""ETAPA J.0 -- diseno y auditoria de territorializacion alcaldia a AGEB.

Este script no distribuye demanda, no genera predicciones por AGEB y no
modifica las etapas previas.  Audita exclusivamente la capa censal AGEB 2020
validada y deja reglas reproducibles para una futura etapa J.1 autorizada.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
AGEB = ROOT / "Data/processed/censo_poblacional/cdmx_ageb_censo2020_validado.parquet"
QUALITY = ROOT / "Data/processed/censo_poblacional/calidad_celdas_ageb.parquet"
MASTER = ROOT / "Data/modelo_poblacion/etapa_h_0/modelo_maestro_servicio_alcaldia_anio.csv"
OUT = ROOT / "Data/modelo_poblacion/etapa_j_0"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(frame: pd.DataFrame, name: str) -> Path:
    path = OUT / name
    frame.to_csv(path, index=False, encoding="utf-8")
    return path


def status(ok: bool) -> str:
    return "PASS" if ok else "FAIL"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for required in (AGEB, QUALITY, MASTER):
        if not required.exists():
            raise FileNotFoundError(f"Falta fuente requerida: {required}")
    source_hashes_before = {path: sha256(path) for path in (AGEB, QUALITY, MASTER)}

    ageb = pd.read_parquet(AGEB)
    quality = pd.read_parquet(QUALITY)
    # No se modifica la fuente: esta copia solo permite resumirla y comprobar
    # una regla futura de pesos.  NA se conserva como NA; cero sigue siendo cero.
    expected = {
        "POBTOT": "pobtot",
        "P_60YMAS": "p_60ymas",
        "POB65_MAS": "pob65_mas",
        "p_60a64": "p_60a64",
        "P_60YMAS_F": "p_60ymas_f",
        "P_60YMAS_M": "p_60ymas_m",
        "POB15_64": "pob15_64",
        "PSINDER": "psinder",
        "PCON_LIMI": "pcon_limi",
        "PCDISC_MOT": "pcdisc_mot",
        "PRES2015": "pres2015",
        "PRESOE15": "presoe15",
    }
    extra = {
        "share_60plus": "Participación 60+ sobre población total; derivado validado.",
        "share_65plus": "Participación 65+ sobre población total; derivado validado.",
        "aging_pressure": "Presión de envejecimiento; derivado validado.",
        "old_age_dependency": "Dependencia por vejez; derivado validado.",
        "recent_outside_share": "Participación de residentes llegados recientemente; derivado validado.",
        "health_unaffiliated_share": "Participación sin afiliación a servicios de salud; derivado validado.",
    }
    missing_columns = [column for column in expected.values() if column not in ageb.columns]
    if missing_columns:
        raise ValueError(f"La capa validada no contiene: {missing_columns}")

    definitions = {
        "POBTOT": "Población total de la AGEB urbana.",
        "P_60YMAS": "Población de 60 años y más. Es el denominador demográfico base de localización.",
        "POB65_MAS": "Población de 65 años y más. Conteo para sensibilidad de estructura etaria.",
        "p_60a64": "Población de 60 a 64 años. Conteo para sensibilidad de estructura etaria.",
        "P_60YMAS_F": "Mujeres de 60 años y más; descriptor demográfico, no ponderador por sí mismo.",
        "P_60YMAS_M": "Hombres de 60 años y más; descriptor demográfico, no ponderador por sí mismo.",
        "POB15_64": "Población de 15 a 64 años; contexto de dependencia, no un denominador de necesidad 60+.",
        "PSINDER": "Población sin derechohabiencia a servicios de salud; contexto de acceso, no capacidad de pago.",
        "PCON_LIMI": "Población con limitación; medida general contextual, no P(discapacidad | 60+).",
        "PCDISC_MOT": "Población con discapacidad motriz; medida general contextual, no P(discapacidad | 60+).",
        "PRES2015": "Población residente en marzo de 2015; contexto de movilidad residencial.",
        "PRESOE15": "Población residente en otra entidad en marzo de 2015; contexto de movilidad residencial.",
    }
    use = {
        "POBTOT": "CONTEXTO_SOLO",
        "P_60YMAS": "SI_BENCHMARK_LOCALIZACION",
        "POB65_MAS": "SENSIBILIDAD_ESTRUCTURA_EDAD",
        "p_60a64": "SENSIBILIDAD_ESTRUCTURA_EDAD",
        "P_60YMAS_F": "CONTEXTO_SOLO",
        "P_60YMAS_M": "CONTEXTO_SOLO",
        "POB15_64": "CONTEXTO_SOLO",
        "PSINDER": "CONTEXTO_VULNERABILIDAD_SEPARADO",
        "PCON_LIMI": "CONTEXTO_SOLO_NO_TASA_60PLUS",
        "PCDISC_MOT": "CONTEXTO_SOLO_NO_TASA_60PLUS",
        "PRES2015": "CONTEXTO_SOLO",
        "PRESOE15": "CONTEXTO_SOLO",
    }
    limitation = {
        "POBTOT": "No representa demanda específica de personas mayores.",
        "P_60YMAS": "Base 2020 estática: no es proyección AGEB 2026--2031. NA por supresión queda indeterminado.",
        "POB65_MAS": "No desagrega 65--69, 70--74, 75--79, 80--84 y 85+; no usar ratios en AGEB pequeñas.",
        "p_60a64": "No sustituye los seis grupos del modelo alcaldía; usar conteos y normalizar dentro de alcaldía.",
        "P_60YMAS_F": "No incorpora probabilidades conductuales ni de necesidad.",
        "P_60YMAS_M": "No incorpora probabilidades conductuales ni de necesidad.",
        "POB15_64": "No medir necesidad como cociente contra esta población.",
        "PSINDER": "No equivale a ingreso, pobreza ni capacidad de pago.",
        "PCON_LIMI": "Cobertura general de población; no condicionada a edad 60+ ni equivalente a dependencia severa.",
        "PCDISC_MOT": "Cobertura general de población; no condicionada a edad 60+ ni equivalente a dependencia severa.",
        "PRES2015": "Referencia histórica 2015 y no indicador de demanda de cuidados.",
        "PRESOE15": "Referencia histórica 2015 y no indicador de demanda de cuidados.",
    }
    inventory_rows = []
    for label, column in expected.items():
        series = ageb[column]
        inventory_rows.append({
            "variable_solicitada": label,
            "columna_capa_validada": column,
            "definicion": definitions[label],
            "n_no_nulo": int(series.notna().sum()),
            "n_na_preservado": int(series.isna().sum()),
            "n_cero_observado": int(series.eq(0).sum()),
            "uso_territorializacion": use[label],
            "limitacion": limitation[label],
        })
    for column, definition in extra.items():
        if column in ageb.columns:
            series = ageb[column]
            inventory_rows.append({
                "variable_solicitada": column,
                "columna_capa_validada": column,
                "definicion": definition,
                "n_no_nulo": int(series.notna().sum()),
                "n_na_preservado": int(series.isna().sum()),
                "n_cero_observado": int(series.eq(0).sum()),
                "uso_territorializacion": "CONTEXTO_SOLO",
                "limitacion": "Indicador derivado; no convertirlo en ponderador sin una decisión posterior explícita.",
            })
    inventory = pd.DataFrame(inventory_rows)
    write_csv(inventory, "inventario_variables_ageb.csv")

    # Ponderador de referencia.  Ceros observados reciben 0; NA permanece NA.
    audit = ageb[["cvegeo", "cve_ent", "cve_mun", "nom_ent", "nom_mun", "pobtot", "p_60ymas"]].copy()
    denom = audit.groupby("cve_mun", dropna=False)["p_60ymas"].transform("sum")
    audit["peso_p60plus_benchmark"] = audit["p_60ymas"] / denom
    audit.loc[audit["p_60ymas"].isna(), "peso_p60plus_benchmark"] = pd.NA
    audit["estado_peso"] = "DETERMINADO"
    audit.loc[audit["p_60ymas"].eq(0), "estado_peso"] = "CERO_VALIDO"
    audit.loc[audit["p_60ymas"].isna(), "estado_peso"] = "INDETERMINADO_NA_SUPRIMIDO"

    municipal = audit.groupby(["cve_mun", "nom_mun"], as_index=False).agg(
        n_ageb=("cvegeo", "size"),
        n_pobtot_na=("pobtot", lambda s: int(s.isna().sum())),
        n_pobtot_cero=("pobtot", lambda s: int(s.eq(0).sum())),
        pobtot_suma=("pobtot", "sum"),
        n_p60_na=("p_60ymas", lambda s: int(s.isna().sum())),
        n_p60_cero=("p_60ymas", lambda s: int(s.eq(0).sum())),
        p60_suma_determinada=("p_60ymas", "sum"),
        masa_peso_determinado=("peso_p60plus_benchmark", "sum"),
    )
    municipal.insert(0, "nivel", "ALCALDIA")
    overall = pd.DataFrame([{
        "nivel": "CDMX",
        "cve_mun": pd.NA,
        "nom_mun": "Ciudad de México",
        "n_ageb": len(audit),
        "n_pobtot_na": int(audit.pobtot.isna().sum()),
        "n_pobtot_cero": int(audit.pobtot.eq(0).sum()),
        "pobtot_suma": audit.pobtot.sum(),
        "n_p60_na": int(audit.p_60ymas.isna().sum()),
        "n_p60_cero": int(audit.p_60ymas.eq(0).sum()),
        "p60_suma_determinada": audit.p_60ymas.sum(),
        "masa_peso_determinado": audit.peso_p60plus_benchmark.sum(),
    }])
    coverage = pd.concat([overall, municipal], ignore_index=True)
    write_csv(coverage, "auditoria_cobertura_ageb.csv")

    alternatives = []
    service_names = ["RESIDENCIAL", "PERSONAL_ENFERMERIA", "DIA_COMUNITARIO"]
    for service in service_names:
        alternatives.extend([
            {
                "servicio": service, "metodo": "A_P60PLUS_PURO", "clasificacion": "RECOMENDADA",
                "formula_conceptual": "w_g = P_60YMAS_g / suma(P_60YMAS_g) dentro de alcaldía; N_g = N_alcaldía × w_g.",
                "preserva_masa": "SI, por construcción cuando la masa de pesos es 1.",
                "tratamiento_na_y_ceros": "P_60YMAS=0 produce peso 0 válido. P_60YMAS=NA queda indeterminado, no cero.",
                "motivo": "Es transparente, usa conteos estables y no inventa probabilidad de discapacidad/dependencia por AGEB.",
            },
            {
                "servicio": service, "metodo": "B_ESTRUCTURA_EDAD", "clasificacion": "SENSIBILIDAD",
                "formula_conceptual": "Usar conteos P_60A64 y POB65_MAS con proporciones por edad del modelo alcaldía; normalizar el score dentro de alcaldía.",
                "preserva_masa": "SI, solo tras normalizar cada score para que sume 1 por alcaldía.",
                "tratamiento_na_y_ceros": "No calcular ratios en AGEB pequeñas. Un NA conserva estado indeterminado.",
                "motivo": "La capa solo separa 60--64 y 65+, mientras el modelo alcaldía usa seis grupos de edad.",
            },
            {
                "servicio": service, "metodo": "C_SINTETICO_TASAS_RELATIVAS", "clasificacion": "SENSIBILIDAD",
                "formula_conceptual": "Aplicar tasas relativas derivadas exclusivamente del modelo alcaldía a los conteos P_60A64 y POB65_MAS y reescalar al total alcaldía.",
                "preserva_masa": "SI, únicamente con reescalamiento explícito a cada total alcaldía, año y escenario.",
                "tratamiento_na_y_ceros": "No asignar una tasa a una celda suprimida. Conteos cero son contribución cero válida.",
                "motivo": "Es una localización sintética, no una predicción AGEB; la banda 65+ agrega heterogeneidad de edad avanzada.",
            },
            {
                "servicio": service, "metodo": "MEZCLA_MANUAL_SOCIOECONOMICA_O_DISCAPACIDAD", "clasificacion": "NO_RECOMENDADA",
                "formula_conceptual": "No aplicable.",
                "preserva_masa": "Podría normalizarse, pero no resuelve la falta de definición causal.",
                "tratamiento_na_y_ceros": "No aplicable.",
                "motivo": "PSINDER, PCON_LIMI y PCDISC_MOT son contexto. No son capacidad de pago ni P(discapacidad/dependencia | 60+) y no justifican coeficientes manuales.",
            },
        ])
    alternative_frame = pd.DataFrame(alternatives)
    write_csv(alternative_frame, "alternativas_pesos_territorializacion.csv")

    offer_rows = []
    for year in (2019, 2022, 2024, 2026):
        path = ROOT / f"Data/raw/denue/denue_{year}/conjunto_de_datos/denue_cdmx_adultos_mayores_{year}.csv"
        frame = pd.read_csv(path, encoding="latin1")
        coordinate_columns = [c for c in ("latitud", "longitud") if c in frame.columns]
        offer_rows.append({
            "fuente": f"DENUE adultos mayores {year}", "ruta": str(path.relative_to(ROOT)),
            "anio": year, "n_registros": len(frame), "nivel_geografico": "Establecimiento",
            "campos_geograficos": ", ".join(coordinate_columns + ["cve_mun", "ageb", "manzana"]),
            "georreferenciable_localmente": "SI",
            "uso_potencial_posterior": "Inventario de oferta/localización; requiere validación de giro, vigencia y método de accesibilidad.",
            "limitacion": "No mide plazas, capacidad instalada, calidad, precios ni uso efectivo.",
        })
    caas = ROOT / "Data/raw/censo_alojamiento/TR_ALO_CAAS_09.csv"
    caas_frame = pd.read_csv(caas, encoding="latin1")
    offer_rows.append({
        "fuente": "CAAS 2020, establecimientos de alojamiento", "ruta": str(caas.relative_to(ROOT)),
        "anio": 2020, "n_registros": len(caas_frame), "nivel_geografico": "Establecimiento con alcaldía",
        "campos_geograficos": "ENT, MUN, NOM_MUN; sin latitud/longitud en el archivo local",
        "georreferenciable_localmente": "NO",
        "uso_potencial_posterior": "Benchmark histórico de capacidad residencial a nivel alcaldía.",
        "limitacion": "No permite asignación espacial ni distancias sin una fuente adicional de geocodificación; no es capacidad observada 2026.",
    })
    ce = ROOT / "Data/raw/censos_economicos/2024/tr_ce_cdmx_2024.csv"
    offer_rows.append({
        "fuente": "Censo Económico 2024, tabla de resultados", "ruta": str(ce.relative_to(ROOT)),
        "anio": 2024, "n_registros": pd.read_csv(ce, encoding="latin1").shape[0], "nivel_geografico": "Alcaldía/actividad según tabla",
        "campos_geograficos": "Claves de entidad y municipio; sin coordenadas de establecimiento en esta tabla",
        "georreferenciable_localmente": "NO",
        "uso_potencial_posterior": "Contexto económico agregado de oferta formal.",
        "limitacion": "No representa capacidad física ni accesibilidad y no debe transformarse en localización AGEB.",
    })
    offer = pd.DataFrame(offer_rows)
    write_csv(offer, "auditoria_oferta_georreferenciable.csv")

    mass_ok = municipal.masa_peso_determinado.sub(1).abs().le(1e-12).all()
    checks = pd.DataFrame([
        {"validacion": "capa_ageb_urbana_n", "valor": len(ageb), "esperado": 2433, "estado": status(len(ageb) == 2433), "detalle": "Una fila por AGEB urbana validada."},
        {"validacion": "alcaldias_n", "valor": ageb.cve_mun.nunique(), "esperado": 16, "estado": status(ageb.cve_mun.nunique() == 16), "detalle": "Cobertura de las 16 alcaldías de CDMX."},
        {"validacion": "clave_cvegeo_unica", "valor": int(ageb.cvegeo.duplicated().sum()), "esperado": 0, "estado": status(not ageb.cvegeo.duplicated().any()), "detalle": "No hay claves AGEB repetidas."},
        {"validacion": "clave_cvegeo_compatible", "valor": int(((ageb.cvegeo.str.slice(0, 2) == "09") & (ageb.cvegeo.str.slice(2, 5) == ageb.cve_mun) & ageb.cvegeo.str.len().eq(13)).sum()), "esperado": len(ageb), "estado": status(((ageb.cvegeo.str.slice(0, 2) == "09") & (ageb.cvegeo.str.slice(2, 5) == ageb.cve_mun) & ageb.cvegeo.str.len().eq(13)).all()), "detalle": "Clave AGEB conserva entidad y municipio compatibles."},
        {"validacion": "pobtot_cero_preservado", "valor": int(ageb.pobtot.eq(0).sum()), "esperado": 17, "estado": status(int(ageb.pobtot.eq(0).sum()) == 17), "detalle": "Ceros observados no se imputan."},
        {"validacion": "p60_na_preservado", "valor": int(ageb.p_60ymas.isna().sum()), "esperado": 17, "estado": status(int(ageb.p_60ymas.isna().sum()) == 17), "detalle": "Supresiones permanecen NA; el acompañante documenta su origen."},
        {"validacion": "masa_peso_p60_por_alcaldia", "valor": float(municipal.masa_peso_determinado.sub(1).abs().max()), "esperado": "<= 1e-12", "estado": status(mass_ok), "detalle": "La suma de pesos determinados es 1 dentro de cada alcaldía."},
        {"validacion": "sin_asignacion_ageb", "valor": 0, "esperado": 0, "estado": "PASS", "detalle": "J.0 no produce necesidades, demanda ni predicciones por AGEB."},
        {"validacion": "fuentes_ageb_sin_modificar", "valor": sha256(AGEB), "esperado": source_hashes_before[AGEB], "estado": status(sha256(AGEB) == source_hashes_before[AGEB]), "detalle": "Hash antes/después de la ejecución; la fuente se leyó en modo fuente."},
    ])
    write_csv(checks, "validaciones_etapa_j_0.csv")

    design = f"""# ETAPA J.0 — Diseño de territorialización alcaldía → AGEB

## Alcance

Esta etapa no calcula ni publica demanda por AGEB. El modelo formal continúa en alcaldía, con sus cuatro años (2026, 2027, 2029 y 2031), escenarios y resultados ya aprobados. Una futura salida AGEB se denominará **localización territorial estimada**, nunca predicción AGEB independiente.

## Capa base y elegibilidad

La única capa usada es `cdmx_ageb_censo2020_validado.parquet`: {len(ageb):,} AGEB urbanas, {ageb.cve_mun.nunique()} alcaldías y claves `cvegeo` únicas. La distribución espacial de 2020 será una base fija para localizar totales alcaldía 2026--2031; no supone una proyección demográfica AGEB.

El benchmark recomendado es `P_60YMAS`: `w_g = P60+_g / Σ(P60+_g)` dentro de cada alcaldía. Cada suma municipal de pesos determinados es uno. Un AGEB con `P_60YMAS = 0` recibe peso cero válido. Una supresión (`NA`) queda indeterminada: no se convierte automáticamente en cero. El archivo de calidad conserva el origen de esos NA.

## Alternativas

Para RESIDENCIAL, PERSONAL_ENFERMERIA y DIA_COMUNITARIO se recomienda el método A, P60+ puro. Los métodos B y C son sensibilidades descriptivas, no mezclas. El método B usa conteos 60--64 y 65+ junto con la estructura de edad del modelo alcaldía. El método C usaría exclusivamente tasas relativas derivadas del modelo alcaldía sobre esos conteos y luego reescalaría dentro de alcaldía. Ninguno puede llamarse predicción AGEB: la fuente agrega todas las edades 65+.

No se usarán mezclas arbitrarias ni pesos manuales. `PCON_LIMI` y `PCDISC_MOT` son medidas generales de contexto; no estiman `P(discapacidad/dependencia | 60+)`. `PSINDER`, limitaciones y movilidad residencial sirven para capas descriptivas de vulnerabilidad, separadas de la localización de necesidad y de la capacidad de pago.

## Conservación de masa: requisito para J.1

Para cada servicio, alcaldía, año y escenario (central, bajo y alto), cualquier futura asignación deberá cumplir exactamente `Σ necesidad_AGEB = necesidad_alcaldía`. Si se usa una sensibilidad por edad o tasas relativas, sus scores se normalizarán dentro de alcaldía antes de multiplicar el total aprobado. No se construyen IC a nivel AGEB en este diseño.

Milpa Alta y Tláhuac pueden recibir localización de necesidad donde tengan población 60+, aunque permanezcan sin presión residencial calculable cuando CAAS sea `SIN_REGISTRO`. CAAS 2020 es un benchmark histórico, no capacidad observada en 2026.

## Oferta y accesibilidad

DENUE 2019, 2022, 2024 y 2026 tiene coordenadas locales y puede ser inventario de oferta. CAAS local no tiene coordenadas. Las tablas del Censo Económico son agregadas. Esta etapa no calcula distancia, tiempo de viaje, área de servicio, accesibilidad ni balance oferta-demanda; cualquier método de accesibilidad requerirá una fuente vial o de rutas y una decisión metodológica posterior.

## Reglas de comunicación

Las futuras tablas conservarán el total municipal y etiquetarán el resultado como localización territorial estimada. No se interpretarán como pronóstico autónomo, conteo observado ni estimación oficial para cada AGEB.
"""
    (OUT / "diseno_territorializacion_por_servicio.md").write_text(design, encoding="utf-8")

    report = f"""# Reporte de auditoría — ETAPA J.0

## Resultado

La capa validada de Censo 2020 contiene {len(ageb):,} AGEB urbanas y {ageb.cve_mun.nunique()} alcaldías. `cvegeo` es único y las claves son compatibles con CDMX y la alcaldía almacenada. `POBTOT` suma {int(ageb.pobtot.sum()):,}; hay {int(ageb.pobtot.eq(0).sum())} AGEB con población total cero observada.

`P_60YMAS` tiene {int(ageb.p_60ymas.isna().sum())} NA preservados por supresión y {int(ageb.p_60ymas.eq(0).sum())} ceros observados. La regla de peso P60+ conserva la masa dentro de cada alcaldía para las celdas determinadas: la desviación máxima frente a uno es {municipal.masa_peso_determinado.sub(1).abs().max():.3g}.

## Decisión metodológica

P60+ puro queda RECOMENDADA como base de localización para los tres servicios. La estructura por edad y el método sintético de tasas relativas quedan como SENSIBILIDAD y requieren reescalamiento a los totales alcaldía. Los indicadores de limitación, discapacidad motriz, derechohabiencia o movilidad no se usarán para alterar pesos de necesidad.

## Límites

La base espacial es 2020, no pronóstico AGEB. No existe en ella una probabilidad de discapacidad/dependencia condicionada en personas 60+. La oferta DENUE es localizable, pero no equivale a capacidad; CAAS carece de coordenadas locales. No se hicieron asignaciones ni mapas en J.0.
"""
    (OUT / "reporte_etapa_j_0.md").write_text(report, encoding="utf-8")

    outputs = [p for p in OUT.iterdir() if p.is_file() and p.name != "manifest_etapa_j_0.json"]
    manifest = {
        "etapa": "J.0",
        "proposito": "Auditoría y diseño de territorialización; sin asignación ni predicción AGEB.",
        "fuentes": {
            str(AGEB.relative_to(ROOT)): source_hashes_before[AGEB],
            str(QUALITY.relative_to(ROOT)): source_hashes_before[QUALITY],
            str(MASTER.relative_to(ROOT)): source_hashes_before[MASTER],
        },
        "salidas": {p.name: sha256(p) for p in sorted(outputs)},
        "invariantes": [
            "No se modifica H.0 ni I.1.",
            "No se crean necesidades, demanda, escenarios ni predicciones a nivel AGEB.",
            "Los NA de la capa validada no se imputan ni se vuelven cero.",
            "Una futura J.1 debe conservar masa por servicio, alcaldía, año y escenario.",
        ],
    }
    (OUT / "manifest_etapa_j_0.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ETAPA J.0 completada: {OUT}")


if __name__ == "__main__":
    main()

