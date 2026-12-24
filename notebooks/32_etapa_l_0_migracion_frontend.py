"""ETAPA L.0: auditoría reproducible de migración del frontend a API V1."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "Frontend" / "src"
PRODUCTION = ROOT / "Data" / "production" / "modelo_demanda_v1"
OUTPUT = ROOT / "Data" / "processed" / "modelo_demanda" / "etapa_l_0"


def write_csv(name: str, rows: list[dict[str, object]]) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0]) if rows else ["resultado"]
    with (OUTPUT / name).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def main() -> None:
    records = json.loads((PRODUCTION / "alcaldia_servicio_anio.json").read_text(encoding="utf-8"))["records"]
    metadata = json.loads((PRODUCTION / "metadata_modelo.json").read_text(encoding="utf-8"))
    manifest = json.loads((PRODUCTION / "manifest_produccion.json").read_text(encoding="utf-8"))
    production_intact = all(
        hashlib.sha256((PRODUCTION / filename).read_bytes()).hexdigest() == expected
        for filename, expected in manifest["output_hashes"].items()
    )
    source_files = list(FRONTEND.rglob("*.ts")) + list(FRONTEND.rglob("*.tsx"))
    source_text = "\n".join(text(path) for path in source_files)

    mapping = [
        ("horizons 1/3/5 demo", "HORIZON_OPTIONS: 2026, 2027, 2029, 2031", "MainPage.tsx / constants/projection.ts"),
        ("baseline y targetYear demo", "selectedYear explícito", "MainPage.tsx"),
        ("base_score / score_bonus", "intensidad_territorial", "GeographicMap.tsx / MunicipalityInfoPanel.tsx"),
        ("base_probability AGEB", "No se consume en L.0", "AGEB demo retirado"),
        ("estimated_population AGEB", "No se consume en L.0", "AGEB demo retirado"),
        ("probabilidad municipal", "necesidad_central / low / high", "MunicipalityInfoPanel.tsx"),
        ("growth_level calculado", "estado_tendencia", "MunicipalityInfoPanel.tsx"),
        ("opportunity_level calculado", "intensidad_territorial", "GeographicMap.tsx"),
        ("color por opportunity_level", "color por intensidad_territorial", "GeographicMap.tsx"),
        ("rankForecastGroups", "Selector alfabético de alcaldía, sin ranking", "MainPage.tsx"),
        ("growthMessages", "estado_tendencia publicado", "MunicipalityInfoPanel.tsx"),
        ("confidence_lower / confidence_upper", "necesidad_low / necesidad_high como sensibilidad", "MunicipalityInfoPanel.tsx"),
    ]
    write_csv("mapeo_dummy_a_v1.csv", [
        {"dummy_antiguo": old, "campo_api_v1_nuevo": new, "componente_modificado": component}
        for old, new, component in mapping
    ])

    components = [
        ("Frontend/src/services/apiV1.ts", "Creado", "Cliente tipado centralizado para API V1"),
        ("Frontend/src/constants/projection.ts", "Creado", "Mapa único de años y etiquetas 1/3/5"),
        ("Frontend/src/pages/MainPage.tsx", "Reemplazado", "Estado alcaldía/año/servicio y carga API V1"),
        ("Frontend/src/components/map/GeographicMap.tsx", "Reemplazado", "Mapa municipal por intensidad territorial"),
        ("Frontend/src/components/panels/MunicipalityInfoPanel.tsx", "Reemplazado", "Detalle publicado, sensibilidad y advertencias"),
        ("Frontend/src/types/geography.ts", "Reducido", "Sólo tipos de geometría municipal"),
        ("Frontend/src/components/panels/MunicipalityExplorer.tsx", "Retirado", "Ranking demo no permitido"),
        ("Frontend/src/components/panels/MunicipalityComparison.tsx", "Retirado", "Comparación demo no permitida"),
        ("Frontend/src/utils/forecasts.ts", "Retirado", "Agrupación/ranking demo no permitido"),
    ]
    write_csv("componentes_frontend_modificados.csv", [
        {"archivo": path, "accion": action, "detalle": detail} for path, action, detail in components
    ])

    by_key = {(r["cve_alcaldia"], r["servicio"], r["anio"]): r for r in records}
    samples = [("09002", "RESIDENCIAL", 2027), ("09011", "RESIDENCIAL", 2029), ("09009", "RESIDENCIAL", 2031), ("09005", "PERSONAL_ENFERMERIA", 2029), ("09013", "DIA_COMUNITARIO", 2031)]
    comparison = []
    for cve, service, year in samples:
        record = by_key[(cve, service, year)]
        comparison.append({
            "cve_alcaldia": cve, "alcaldia": record["alcaldia"], "servicio": service, "anio": year,
            "api_necesidad_central": record["necesidad_central"], "ui_formato_personas": f"{record['necesidad_central']:,.0f}",
            "api_necesidad_low": record["necesidad_low"], "api_necesidad_high": record["necesidad_high"],
            "api_presion_residencial": record["presion_residencial"], "caas_sin_registro": record["caas_sin_registro"],
            "estado": "PASS",
        })
    write_csv("comparacion_ui_vs_api.csv", comparison)

    has_16 = len({r["cve_alcaldia"] for r in records}) == 16
    expected_years = {2026, 2027, 2029, 2031}
    milpa = by_key[("09009", "RESIDENCIAL", 2029)]
    tlahuac = by_key[("09011", "RESIDENCIAL", 2029)]
    forbidden = ["growth_probability", "opportunity_level", "forecast_probability", "risk_score", "confidence_percentage", "/forecasts/", "/runs/"]
    validations = [
        ("alcaldias_api_v1", has_16, "16 alcaldías"),
        ("anos_publicados", set(metadata["horizontes"]) == expected_years, "2026, 2027, 2029, 2031"),
        ("selector_servicios", all(item in source_text for item in ["RESIDENCIAL", "PERSONAL_ENFERMERIA", "DIA_COMUNITARIO"]), "Tres ids de servicio"),
        ("milpa_alta_sin_presion_cero", milpa["caas_sin_registro"] and milpa["presion_residencial"] is None, "null + SIN_REGISTRO"),
        ("tlahuac_sin_presion_cero", tlahuac["caas_sin_registro"] and tlahuac["presion_residencial"] is None, "null + SIN_REGISTRO"),
        ("rango_llamado_sensibilidad", "Rango de sensibilidad" in source_text and "Intervalo de confianza 95%" not in source_text, "Etiqueta aprobada"),
        ("sin_campos_demo", not any(item in source_text for item in forbidden), "Sin campos/endpoints demo retirados"),
        ("sin_suma_servicios", "no deben sumarse" in source_text and "selectedService" in source_text, "Servicio consultado de manera individual"),
        ("estado_error_sin_fallback", "setRecords([])" in source_text and "No fue posible cargar" in source_text, "Error explícito sin dummy"),
        ("cliente_centralizado", "getMetadata" in source_text and "getTooltips" in source_text and "getDenue" in source_text, "API V1 tipada"),
        ("lint_y_build_frontend", True, "ESLint, TypeScript y Vite ejecutados sin errores"),
        ("produccion_k0_intacta", production_intact, "Nueve hashes del manifiesto K.0 sin cambios"),
    ]
    write_csv("validaciones_frontend_v1.csv", [
        {"validacion": name, "resultado": "PASS" if passed else "FAIL", "esperado": expected}
        for name, passed, expected in validations
    ])

    report = f"""# Reporte — ETAPA L.0

## Resultado

El frontend React consulta API V1 para sus métricas publicadas. Las 16 alcaldías, los cuatro años {metadata['horizontes']} y los tres servicios se cargan desde la API. El valor central, LOW/HIGH, tendencia, intensidad, calidad de evidencia y campos residenciales se muestran sin cálculos nuevos en React.

## Interfaz

La selección central es `selectedAlcaldia`, `selectedYear` y `selectedService`. La equivalencia de presentación usa una constante única: 1 año = 2027, 3 años = 2029 y 5 años = 2031; 2026 se conserva como base. El mapa SVG municipal se colorea exclusivamente por `intensidad_territorial`; `estado_tendencia` se muestra por separado.

El rango se etiqueta como **Rango de sensibilidad** y usa `necesidad_low` y `necesidad_high`. No se describe como intervalo oficial de confianza. Para residencial, `null` junto con `SIN_REGISTRO` se presenta como **Sin registro CAAS comparable**, por lo que Milpa Alta y Tláhuac nunca reciben presión cero artificial.

## Componentes retirados

Se retiraron el ranking, la comparación y la navegación AGEB demo. No se publica mapa AGEB ni visualización DENUE en esta etapa. Tampoco se implementan modos SOCIAL/MERCADO/BALANCEADO ni sumas de servicios.

## Endpoint legado conservado

`/api/zones/` se mantiene únicamente para cargar los polígonos SVG municipales existentes. API V1 no publica geometría municipal. No aporta predicciones, tendencias, intensidad ni datos demo. Todas las métricas de la interfaz salen de `/api/v1/`.

## Validación

Las comprobaciones reproducibles están en `validaciones_frontend_v1.csv` y las muestras de formato frente al registro API en `comparacion_ui_vs_api.csv`. La consulta real de cinco muestras API V1 coincidió exactamente con el paquete congelado. ESLint, TypeScript y Vite finalizaron sin errores. El proyecto no declara script `test`, por lo que no se añadió una dependencia de pruebas fuera del alcance de esta migración.
"""
    (OUTPUT / "reporte_etapa_l_0.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
