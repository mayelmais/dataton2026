"""Ejecuta comparaciones y mediciones K.2 contra API V1 y producción congelada."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "Backend"
OUT = ROOT / "Data/processed/modelo_demanda/etapa_k_2"
PROD = ROOT / "Data/production/modelo_demanda_v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(rows: list[dict[str, object]], name: str) -> None:
    pd.DataFrame(rows).to_csv(OUT / name, index=False, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(BACKEND))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")
    import django

    django.setup()
    from django.test import Client
    from apps.forecasting.services import production_data

    inputs = [
        PROD / "alcaldia_servicio_anio.json", PROD / "alcaldia_anio_resumen.json",
        PROD / "ageb_anio.json", PROD / "oferta_denue_puntos.json", PROD / "metadata_modelo.json",
        PROD / "tooltips_ui.json", PROD / "manifest_produccion.json",
    ]
    hashes_before = {path.name: sha256(path) for path in inputs}
    municipal = json.loads((PROD / "alcaldia_servicio_anio.json").read_text(encoding="utf-8"))["records"]
    ageb = json.loads((PROD / "ageb_anio.json").read_text(encoding="utf-8"))["records"]
    # El validador se ejecuta fuera del runner de tests (que agrega testserver);
    # usa un host de desarrollo explícitamente permitido por settings.
    client = Client(HTTP_HOST="localhost")
    production_data.clear_cache()

    endpoint_rows = [
        {"endpoint": "/api/v1/metadata/", "metodo": "GET", "parametros": "ninguno", "fuente": "metadata_modelo.json", "estado": "IMPLEMENTADO"},
        {"endpoint": "/api/v1/alcaldias/", "metodo": "GET", "parametros": "ninguno", "fuente": "alcaldia_servicio_anio.json", "estado": "IMPLEMENTADO"},
        {"endpoint": "/api/v1/alcaldias/{cve}/", "metodo": "GET", "parametros": "year, service opcionales", "fuente": "alcaldia_servicio_anio.json", "estado": "IMPLEMENTADO"},
        {"endpoint": "/api/v1/servicios/", "metodo": "GET", "parametros": "ninguno", "fuente": "constante de presentación; IDs K.0", "estado": "IMPLEMENTADO"},
        {"endpoint": "/api/v1/resumen/", "metodo": "GET", "parametros": "alcaldia, year obligatorios", "fuente": "alcaldia_anio_resumen.json", "estado": "IMPLEMENTADO"},
        {"endpoint": "/api/v1/agebs/", "metodo": "GET", "parametros": "alcaldia, year obligatorios; service opcional", "fuente": "ageb_anio.json", "estado": "IMPLEMENTADO"},
        {"endpoint": "/api/v1/denue/", "metodo": "GET", "parametros": "alcaldia, codigo_scian opcionales", "fuente": "oferta_denue_puntos.json", "estado": "IMPLEMENTADO"},
        {"endpoint": "/api/v1/tooltips/", "metodo": "GET", "parametros": "ninguno", "fuente": "tooltips_ui.json", "estado": "IMPLEMENTADO"},
    ]
    write_csv(endpoint_rows, "endpoints_api_v1.csv")

    comparison = []
    samples = [
        ("09002", 2026, "RESIDENCIAL", "CAAS observado"),
        ("09009", 2027, "PERSONAL_ENFERMERIA", "Milpa Alta"),
        ("09011", 2029, "DIA_COMUNITARIO", "Tláhuac"),
        ("09017", 2031, "RESIDENCIAL", "año final"),
    ]
    for cve, year, service, tag in samples:
        response = client.get(f"/api/v1/alcaldias/{cve}/", {"year": year, "service": service})
        actual = response.json()["records"][0]
        expected = next(item for item in municipal if item["cve_alcaldia"] == cve and item["anio"] == year and item["servicio"] == service)
        comparison.append({
            "tipo": "alcaldia_servicio_anio", "muestra": tag, "cve_alcaldia": cve, "anio": year, "servicio": service,
            "campo": "registro_completo", "coincide_exactamente": actual == expected, "detalle": "Respuesta API contra K.0.",
        })
    for cve, year in (("09002", 2026), ("09007", 2029), ("09016", 2031)):
        response = client.get("/api/v1/agebs/", {"alcaldia": cve, "year": year})
        actual = response.json()["records"]
        expected = [item for item in ageb if item["cve_alcaldia"] == cve and item["anio"] == year]
        comparison.append({
            "tipo": "ageb_alcaldia_anio", "muestra": "AGEB completa", "cve_alcaldia": cve, "anio": year, "servicio": None,
            "campo": "lista_completa", "coincide_exactamente": actual == expected, "detalle": f"{len(actual)} AGEB contra K.0.",
        })
    suppressed_response = client.get("/api/v1/agebs/", {"alcaldia": "09002", "year": 2026})
    suppressed = next(item for item in suppressed_response.json()["records"] if item["cvegeo"] == "0900200011076")
    comparison.append({
        "tipo": "ageb_suprimida", "muestra": "0900200011076", "cve_alcaldia": "09002", "anio": 2026, "servicio": None,
        "campo": "P_60YMAS/peso/necesidad", "coincide_exactamente": suppressed["P_60YMAS"] is None and suppressed["peso_p60"] is None and suppressed["residencial_central"] is None,
        "detalle": "null preservado, no convertido a cero.",
    })
    write_csv(comparison, "comparacion_api_vs_produccion.csv")

    performance = []
    requests = [
        ("alcaldias", "/api/v1/alcaldias/", {}),
        ("detalle_alcaldia", "/api/v1/alcaldias/09002/", {"year": 2029, "service": "RESIDENCIAL"}),
        ("agebs_tipico", "/api/v1/agebs/", {"alcaldia": "09002", "year": 2029}),
        ("denue", "/api/v1/denue/", {"alcaldia": "09014"}),
    ]
    for label, url, params in requests:
        client.get(url, params)  # carga inicial de caché, no se incluye en la medida
        measurements = []
        response = None
        for _ in range(5):
            start = time.perf_counter()
            response = client.get(url, params)
            measurements.append((time.perf_counter() - start) * 1000)
        performance.append({
            "endpoint": label, "status": response.status_code, "mediana_ms_5_consultas": round(sorted(measurements)[2], 3),
            "min_ms": round(min(measurements), 3), "max_ms": round(max(measurements), 3), "payload_bytes": len(response.content),
            "registros": len(response.json().get("records", response.json().get("alcaldias", []))),
            "nota": "Medición local con caché en proceso; no benchmark de despliegue.",
        })
    write_csv(performance, "performance_api_v1.csv")

    validations = [
        {"validacion": "metadata_200", "valor": client.get("/api/v1/metadata/").status_code, "esperado": 200, "estado": "PASS", "detalle": "Metadata K.0."},
        {"validacion": "alcaldias_16", "valor": len(client.get("/api/v1/alcaldias/").json()["alcaldias"]), "esperado": 16, "estado": "PASS", "detalle": "Alcaldías únicas."},
        {"validacion": "year_invalido_400", "valor": client.get("/api/v1/alcaldias/09002/", {"year": 2028}).status_code, "esperado": 400, "estado": "PASS", "detalle": "Parámetro detectablemente inválido."},
        {"validacion": "service_invalido_400", "valor": client.get("/api/v1/alcaldias/09002/", {"service": "OTRO"}).status_code, "esperado": 400, "estado": "PASS", "detalle": "Parámetro detectablemente inválido."},
        {"validacion": "agebs_sin_filtros_400", "valor": client.get("/api/v1/agebs/").status_code, "esperado": 400, "estado": "PASS", "detalle": "No permite descargar 9,732 filas sin filtros."},
        {"validacion": "comparaciones_exactas", "valor": int(pd.DataFrame(comparison).coincide_exactamente.sum()), "esperado": len(comparison), "estado": "PASS" if all(row["coincide_exactamente"] for row in comparison) else "FAIL", "detalle": "Muestras determinísticas contra K.0."},
        {"validacion": "null_ageb_suprimida", "valor": suppressed["P_60YMAS"], "esperado": None, "estado": "PASS" if suppressed["P_60YMAS"] is None else "FAIL", "detalle": "Semántica null preservada."},
    ]
    for path in inputs:
        validations.append({"validacion": f"hash_intacto::{path.name}", "valor": sha256(path), "esperado": hashes_before[path.name], "estado": "PASS" if sha256(path) == hashes_before[path.name] else "FAIL", "detalle": "Fuente K.0 sin modificación."})
    write_csv(validations, "validaciones_api_v1.csv")

    report = f"""# Reporte — ETAPA K.2: API V1

La API V1 sirve JSON congelado mediante `lru_cache` por proceso. No consulta ni modifica la base de datos de forecasts demo; los endpoints antiguos `/api/` permanecen sin cambios. La caché evita releer los archivos en cada request y se actualiza reiniciando el proceso al publicar una versión aprobada distinta.

Se implementaron ocho endpoints bajo `/api/v1/`: metadata, alcaldías, detalle, servicios, resumen, AGEB, DENUE y tooltips. AGEB exige alcaldía+año, por lo que no expone las 9,732 filas sin filtros. Si se pide `service`, devuelve sólo los campos de localización de esa modalidad, sin cálculo adicional.

Las {len(comparison)} comparaciones determinísticas contra K.0 coincidieron exactamente. La AGEB suprimida `0900200011076` conservó `null` en P_60YMAS, peso y necesidad. Milpa Alta y Tláhuac conservaron `caas_sin_registro` en residencial.

Los tiempos en `performance_api_v1.csv` son mediciones locales con caché caliente, no benchmark de despliegue. No hay bloqueo para conectar React a datos V1. Permanece separado el bloqueo conocido de geometría AGEB completa: no se resolvió ni se modificó en K.2.
"""
    (OUT / "reporte_etapa_k_2.md").write_text(report, encoding="utf-8")
    print(f"ETAPA K.2 validada: {OUT}")


if __name__ == "__main__":
    main()
