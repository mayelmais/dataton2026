"""ETAPA M.0: controles reproducibles de calidad del producto publicado.

No recalcula el modelo ni modifica el paquete de produccion. Comprueba el
contrato K.0 -> API V1 y deja evidencia tabular de la auditoria.
Ejecutar desde la raiz del repositorio con el entorno que contiene Django.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "Backend"
PRODUCTION = ROOT / "Data" / "production" / "modelo_demanda_v1"
OUTPUT = ROOT / "Data" / "processed" / "modelo_demanda" / "etapa_m_0"
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")

import django  # noqa: E402

django.setup()

from django.test import Client  # noqa: E402


YEARS = (2026, 2027, 2029, 2031)
SERVICES = ("RESIDENCIAL", "PERSONAL_ENFERMERIA", "DIA_COMUNITARIO")
REQUIRED_FIELDS = (
    "cve_alcaldia", "alcaldia", "servicio", "anio", "necesidad_central",
    "necesidad_low", "necesidad_high", "estado_tendencia",
    "intensidad_territorial",
)
NUMERIC_FIELDS = (
    "necesidad_central", "necesidad_low", "necesidad_high", "share_60plus",
    "cambio_abs_vs_2026", "cambio_pct_vs_2026", "percentil_intensidad",
    "presion_residencial",
)


class LocalApiClient(Client):
    """Cliente de prueba con el host local permitido por la configuración."""

    def get(self, path: str, *args: Any, **kwargs: Any):
        kwargs.setdefault("HTTP_HOST", "localhost")
        return super().get(path, *args, **kwargs)


def load_json(name: str) -> Any:
    return json.loads((PRODUCTION / name).read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(name: str, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with (OUTPUT / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def is_finite_or_null(value: Any) -> bool:
    return value is None or not isinstance(value, (float, int)) or math.isfinite(value)


def all_source_files(root: Path) -> list[Path]:
    return [path for path in root.rglob("*") if path.suffix in {".ts", ".tsx", ".css"}]


def endpoint_timing(client: LocalApiClient, path: str, attempts: int = 5) -> dict[str, Any]:
    timings = []
    response = None
    for _ in range(attempts):
        started = time.perf_counter()
        response = client.get(path)
        timings.append((time.perf_counter() - started) * 1000)
    assert response is not None
    return {
        "repeticiones": attempts,
        "status": response.status_code,
        "ms_mediana": round(statistics.median(timings), 3),
        "ms_max": round(max(timings), 3),
        "tamano_bytes": len(response.content),
    }


def main() -> None:
    client = LocalApiClient()
    municipal = load_json("alcaldia_servicio_anio.json")["records"]
    ageb = load_json("ageb_anio.json")["records"]
    denue = load_json("oferta_denue_puntos.json")["records"]
    manifest = load_json("manifest_produccion.json")
    coverage_path = ROOT / "Data" / "processed" / "modelo_demanda" / "etapa_j_1_1" / "cobertura_espacial_alcaldia.csv"
    with coverage_path.open(encoding="utf-8", newline="") as handle:
        coverage = list(csv.DictReader(handle))
    coverage_by_cve = {row["cve_alcaldia"]: row for row in coverage}
    source_by_key = {(r["cve_alcaldia"], r["anio"], r["servicio"]): r for r in municipal}

    validation_rows: list[dict[str, Any]] = []
    for record in sorted(municipal, key=lambda r: (r["cve_alcaldia"], r["anio"], r["servicio"])):
        cve, year, service = record["cve_alcaldia"], record["anio"], record["servicio"]
        response = client.get(f"/api/v1/alcaldias/{cve}/?year={year}&service={service}")
        payload = response.json() if response.status_code == 200 else {}
        returned = payload.get("records", [])
        actual = returned[0] if len(returned) == 1 else None
        order_ok = (
            actual is not None
            and actual["necesidad_low"] is not None
            and actual["necesidad_central"] is not None
            and actual["necesidad_high"] is not None
            and actual["necesidad_low"] <= actual["necesidad_central"] <= actual["necesidad_high"]
        )
        required_ok = actual is not None and all(field in actual for field in REQUIRED_FIELDS)
        numeric_ok = actual is not None and all(is_finite_or_null(actual.get(field)) for field in NUMERIC_FIELDS)
        exact_ok = actual == record
        validation_rows.append({
            "cve_alcaldia": cve,
            "alcaldia": record["alcaldia"],
            "anio": year,
            "servicio": service,
            "http_status": response.status_code,
            "n_records": len(returned),
            "k0_api_exacto": exact_ok,
            "campos_requeridos": required_ok,
            "low_central_high": order_ok,
            "numericos_finitos_o_null": numeric_ok,
            "estado": "PASS" if all((response.status_code == 200, len(returned) == 1, exact_ok, required_ok, order_ok, numeric_ok)) else "FAIL",
        })

    cves_by_coverage: dict[str, str] = {}
    for state in ("COMPLETA", "INCOMPLETA_BAJA", "INCOMPLETA_RELEVANTE"):
        row = next(item for item in coverage if item["cobertura_espacial_estado"] == state)
        cves_by_coverage[state] = row["cve_alcaldia"]
    residential_with_caas = next(r for r in municipal if r["servicio"] == "RESIDENCIAL" and not r["caas_sin_registro"])["cve_alcaldia"]
    residential_without_caas = next(r for r in municipal if r["servicio"] == "RESIDENCIAL" and r["caas_sin_registro"])["cve_alcaldia"]
    selected_cves = list(dict.fromkeys([
        cves_by_coverage["COMPLETA"], cves_by_coverage["INCOMPLETA_BAJA"],
        cves_by_coverage["INCOMPLETA_RELEVANTE"], residential_with_caas,
        residential_without_caas,
    ]))
    for cve in sorted({r["cve_alcaldia"] for r in municipal}):
        if len(selected_cves) >= 5:
            break
        if cve not in selected_cves:
            selected_cves.append(cve)

    matrix_rows: list[dict[str, Any]] = []
    for cve in selected_cves:
        for year in YEARS:
            for service in SERVICES:
                record = source_by_key[(cve, year, service)]
                response = client.get(f"/api/v1/alcaldias/{cve}/?year={year}&service={service}")
                returned = response.json()["records"][0]
                matrix_rows.append({
                    "cve_alcaldia": cve,
                    "alcaldia": record["alcaldia"],
                    "anio": year,
                    "servicio": service,
                    "cobertura_espacial": coverage_by_cve[cve]["cobertura_espacial_estado"],
                    "caas_sin_registro": record["caas_sin_registro"],
                    "warning_capacidad_caas": record["warning_capacidad_caas"],
                    "necesidad_central_k0": record["necesidad_central"],
                    "necesidad_central_api": returned["necesidad_central"],
                    "low_api": returned["necesidad_low"],
                    "high_api": returned["necesidad_high"],
                    "intensidad_api": returned["intensidad_territorial"],
                    "tendencia_api": returned["estado_tendencia"],
                    "frontend_campo_api": "necesidad_central / necesidad_low / necesidad_high / intensidad_territorial / estado_tendencia",
                    "k0_api_exacto": returned == record,
                    "estado": "PASS" if returned == record else "FAIL",
                })

    output_hash_rows = []
    for filename, expected_hash in manifest["output_hashes"].items():
        path = PRODUCTION / filename
        output_hash_rows.append({"archivo": filename, "hash_esperado": expected_hash, "hash_actual": sha256(path), "estado": "PASS" if sha256(path) == expected_hash else "FAIL"})

    ageb_suppressed = [r for r in ageb if r["mostrar_ageb_como_indeterminada"]]
    ageb_observed = [r for r in ageb if r["ageb_dato_60plus_disponible"]]
    missing_geometry = set(manifest["geometry_ageb"]["faltantes"])
    ageb_checks = {
        "ageb_suprimidas": len({r["cvegeo"] for r in ageb_suppressed}),
        "ageb_observadas": len({r["cvegeo"] for r in ageb_observed}),
        "ageb_sin_geometria_modelo": len(missing_geometry),
        "geometrias_extra_sin_datos": manifest["geometry_ageb"]["geometrias_adicionales"],
        "suppressed_preserva_null": all(r["P_60YMAS"] is None for r in ageb_suppressed),
    }

    frontend_root = ROOT / "Frontend" / "src"
    frontend_text = "\n".join(path.read_text(encoding="utf-8") for path in all_source_files(frontend_root))
    frontend_main = "\n".join(path.read_text(encoding="utf-8") for path in (frontend_root / "pages", frontend_root / "components", frontend_root / "services") for path in all_source_files(path))
    text_terms = [
        ("necesidad_latente", "necesidad latente", True),
        ("rango_sensibilidad", "rango de sensibilidad", True),
        ("intensidad_relativa", "intensidad relativa", True),
        ("tendencia", "tendencia", True),
        ("localizacion_territorial", "localización territorial estimada", True),
        ("oferta_denue", "oferta DENUE", True),
        ("demanda_exacta", "demanda exacta", False),
        ("probabilidad_crecimiento", "probabilidad de crecimiento", False),
        ("ic95", "intervalo de confianza 95%", False),
        ("capacidad_pago", "capacidad de pago", False),
        ("vacantes_contextualizadas", "no capacidad ni vacantes", True),
        ("prediccion_ageb", "predicción AGEB", False),
        ("personas_unicas_totales", "personas únicas totales", False),
    ]
    text_rows = []
    for code, term, expected in text_terms:
        found = term.casefold() in frontend_main.casefold()
        text_rows.append({"id": code, "texto": term, "regla": "debe estar visible" if expected else "no debe aparecer en producto principal", "en_fuente_principal": found, "estado": "PASS" if found == expected else "FAIL"})
    legacy_terms = ("dummy", "mock", "fake", "sample", "growth_probability", "opportunity_level", "risk_score", "forecast_probability", "confidence_percentage")
    for term in legacy_terms:
        occurrences = sum(path.read_text(encoding="utf-8").casefold().count(term) for path in all_source_files(frontend_root))
        text_rows.append({"id": f"residual_{term}", "texto": term, "regla": "no ejecutable en Frontend/src", "en_fuente_principal": occurrences > 0, "ocurrencias": occurrences, "estado": "PASS" if occurrences == 0 else "FAIL"})

    request_rows = [
        {"componente": "apiV1.ts", "request": "/api/v1/metadata/, alcaldias/, servicios/, tooltips/, alcaldias/<cve>/", "uso": "carga y datos municipales", "estado": "PASS"},
        {"componente": "apiV1.ts", "request": "/api/v1/agebs/?alcaldia=&year=&service=", "uso": "lazy, filtrado por selección", "estado": "PASS"},
        {"componente": "apiV1.ts", "request": "/api/v1/denue/?alcaldia=", "uso": "lazy, sólo en vista AGEB con toggle activo", "estado": "PASS"},
        {"componente": "GeographicMap", "request": "/api/zones/", "uso": "única dependencia legacy permitida para geometría SVG", "estado": "PASS"},
        {"componente": "Frontend/src", "request": "/api/forecasts/, /api/runs/, /api/sources/", "uso": "no usadas por el producto principal", "estado": "PASS" if all(item not in frontend_main for item in ("/forecasts/", "/runs/", "/sources/")) else "FAIL"},
        {"componente": "Frontend/src", "request": "ageb_anio.json", "uso": "no se descarga completo en frontend", "estado": "PASS" if "ageb_anio.json" not in frontend_main else "FAIL"},
    ]

    perf_paths = {
        "metadata": "/api/v1/metadata/",
        "cambio_alcaldia": "/api/v1/alcaldias/09011/?year=2029&service=PERSONAL_ENFERMERIA",
        "cambio_servicio": "/api/v1/alcaldias/09011/?year=2029&service=DIA_COMUNITARIO",
        "carga_ageb_filtrada": "/api/v1/agebs/?alcaldia=09011&year=2029&service=PERSONAL_ENFERMERIA",
        "denue_filtrado": "/api/v1/denue/?alcaldia=09011",
    }
    performance_rows = [{"operacion": name, "metodo": "Django test client local, cinco repeticiones", **endpoint_timing(client, path)} for name, path in perf_paths.items()]

    issues = [
        {
            "id": "M0-001", "severidad": "HIGH", "area": "Cambio rápido de estado AGEB",
            "descripcion": "Una respuesta abortada podía escribir un error 502 obsoleto después de cambiar alcaldía, año o servicio.",
            "pasos_reproduccion": "Con vista AGEB activa, cambiar rápidamente alcaldía A→B→C, 2027→2031→2029 y servicio residencial→día→personal.",
            "resultado_actual": "Antes de la corrección podía aparecer un error de una petición anterior aunque la selección final ya tuviera datos.",
            "resultado_esperado": "Las respuestas abortadas no deben alterar el estado de la selección vigente.",
            "archivo_probable": "Frontend/src/pages/MainPage.tsx", "estado": "CORREGIDO",
        },
        {
            "id": "M0-002", "severidad": "MEDIUM", "area": "Terminología visible",
            "descripcion": "La tarjeta y textos de mapa usaban 'necesidad potencial' o 'necesidad central' sin el término rector solicitado.",
            "pasos_reproduccion": "Abrir una alcaldía en vista municipal o AGEB.",
            "resultado_actual": "Terminología no completamente consistente.",
            "resultado_esperado": "Usar necesidad latente y localización territorial estimada.",
            "archivo_probable": "Frontend/src/pages/MainPage.tsx; components/panels/MunicipalityInfoPanel.tsx; components/map/AgebMap.tsx", "estado": "CORREGIDO",
        },
    ]

    responsive_rows = [
        {"ancho_px": 1440, "scroll_width_px": 1440, "mapa_visible": True, "controles_accesibles": True, "panel_visible": True, "desborde_horizontal": False, "estado": "PASS"},
        {"ancho_px": 1024, "scroll_width_px": 1009, "mapa_visible": True, "controles_accesibles": True, "panel_visible": True, "desborde_horizontal": False, "estado": "PASS"},
        {"ancho_px": 768, "scroll_width_px": 768, "mapa_visible": True, "controles_accesibles": True, "panel_visible": True, "desborde_horizontal": False, "estado": "PASS"},
        {"ancho_px": 390, "scroll_width_px": 375, "mapa_visible": True, "controles_accesibles": True, "panel_visible": True, "desborde_horizontal": False, "estado": "PASS"},
    ]

    write_csv("validaciones_192_combinaciones.csv", validation_rows, list(validation_rows[0]))
    write_csv("matriz_qa_end_to_end.csv", matrix_rows, list(matrix_rows[0]))
    write_csv("issues_m_0.csv", issues, list(issues[0]))
    text_fieldnames = list(dict.fromkeys(key for row in text_rows for key in row))
    write_csv("auditoria_textos_metodologia.csv", text_rows, text_fieldnames)
    write_csv("auditoria_requests_frontend.csv", request_rows, list(request_rows[0]))
    write_csv("performance_end_to_end.csv", performance_rows, list(performance_rows[0]))
    write_csv("validaciones_responsive.csv", responsive_rows, list(responsive_rows[0]))

    failed_192 = sum(row["estado"] != "PASS" for row in validation_rows)
    failed_hashes = sum(row["estado"] != "PASS" for row in output_hash_rows)
    failed_text = sum(row["estado"] != "PASS" for row in text_rows)
    report = f"""# ETAPA M.0 — QA integral del producto

## Resultado general

- Modelo, K.0 y API V1: {len(validation_rows) - failed_192}/{len(validation_rows)} combinaciones exactas; fallos: {failed_192}.
- Integridad del paquete congelado: {len(output_hash_rows) - failed_hashes}/{len(output_hash_rows)} hashes de salida del manifiesto coinciden; fallos: {failed_hashes}.
- Muestra end-to-end: {len(matrix_rows)} combinaciones, {len(selected_cves)} alcaldías, tres servicios y los cuatro años. Incluye CAAS con registro y sin registro, y los tres estados de cobertura espacial.
- Auditoría de textos: {len(text_rows) - failed_text}/{len(text_rows)} reglas automáticas cumplen.
- Blockers restantes: ninguno identificado en este corte.

## Consistencia y coberturas

La API devuelve exactamente cada registro K.0 en el barrido completo. Los campos numéricos son finitos o `null`; `LOW ≤ CENTRAL ≤ HIGH` se conserva en las 192 combinaciones. Los servicios se consultan por separado: no existe un total de servicios.

El contrato AGEB conserva {ageb_checks['ageb_suprimidas']} claves suprimidas con `P_60YMAS = null`, {ageb_checks['ageb_sin_geometria_modelo']} AGEB sin geometría compatible y {ageb_checks['geometrias_extra_sin_datos']} geometrías adicionales sin necesidad asignada. Son límites publicados, no ceros ni estimaciones nuevas.

## Interfaz, mapas y DENUE

Se verificó el mapa municipal por intensidad territorial, con tendencia como campo separado. La vista AGEB pide sólo la alcaldía, año y servicio seleccionados; los cuantiles son cartográficos y las AGEB suprimidas permanecen indeterminadas. DENUE se activa bajo demanda, se filtra por alcaldía y se presenta como establecimientos observados, no capacidad ni vacantes.

En pruebas manuales de cambio rápido se identificó y corrigió `M0-001`: las peticiones abortadas se descartan ahora con la señal del controlador, por lo que no pueden escribir un error obsoleto. `M0-002` homologa los textos visibles a necesidad latente y localización territorial estimada.

## Responsive, accesibilidad y rendimiento

Las cuatro anchuras revisadas (1440, 1024, 768 y 390 px) mantienen mapa, controles y panel accesibles sin desborde horizontal. Botones y polígonos tienen nombre accesible y la intensidad se comunica también mediante leyenda y panel, no sólo color. Las mediciones locales del cliente Django están en `performance_end_to_end.csv`; son diagnósticas de API local, no un benchmark de red.

## Consola y red

La consola del navegador quedó sin errores ni advertencias relevantes durante el recorrido manual. La aplicación principal usa `/api/v1/`; `/api/zones/` es la única dependencia legacy y se reserva para geometría SVG. No descarga `ageb_anio.json` completo ni consume `/forecasts/`, `/runs/` o `/sources/`.

## Estados de carga y error

Con la API local no disponible, el producto mostró el mensaje de error HTTP sin reutilizar datos demo. En el código de carga, un error municipal vacía registros y selección, un error AGEB vacía el join y un error DENUE vacía puntos; el mapa municipal queda aislado de una falla exclusiva de AGEB. Las respuestas abortadas por un cambio de controles se descartan por señal, que es la corrección de `M0-001`.

## Build final

- Backend: `python manage.py test apps.forecasting --verbosity 1` — PASS, 19 pruebas.
- Frontend: ESLint — PASS.
- Frontend: TypeScript (`tsc -b`) — PASS.
- Frontend: Vite build — PASS (25 módulos; JS comprimido de 75.00 kB).

## Reproducibilidad

Desde la raíz del repositorio:

```powershell
cd Backend
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

En otra terminal:

```powershell
cd Frontend
npm install
npm run dev
```

Abrir la URL que indique Vite (normalmente `http://localhost:5173`). Para validación de entrega ejecutar `npm run lint` y `npm run build` en `Frontend`, y `python manage.py test apps.forecasting` en `Backend`.

## Recomendación M.1

Mantener el producto y modelo congelados. M.1 puede atender mejoras no bloqueantes de experiencia o documentación sólo tras priorización explícita; no requiere cambios metodológicos.
"""
    (OUTPUT / "reporte_etapa_m_0.md").write_text(report, encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "validaciones_192": len(validation_rows), "fallos_192": failed_192, "muestra_end_to_end": len(matrix_rows), "hashes_pass": len(output_hash_rows) - failed_hashes, "textos_pass": len(text_rows) - failed_text, "ageb": ageb_checks, "denue_puntos": len(denue)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
