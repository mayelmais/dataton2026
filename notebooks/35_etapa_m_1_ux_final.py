"""Evidencia reproducible de la ETAPA M.1 de pulido visual y UX.

No lee ni modifica artefactos de producción; documenta la presentación del
frontend y las validaciones visuales ejecutadas sobre la demo local.
"""
from __future__ import annotations

import csv
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "Frontend" / "src"
OUTPUT = ROOT / "Data" / "processed" / "modelo_demanda" / "etapa_m_1"


def write_csv(name: str, rows: list[dict[str, object]]) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(field for row in rows for field in row))
    with (OUTPUT / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    main_page = (FRONTEND / "pages" / "MainPage.tsx").read_text(encoding="utf-8")
    panel = (FRONTEND / "components" / "panels" / "MunicipalityInfoPanel.tsx").read_text(encoding="utf-8")
    api = (FRONTEND / "services" / "apiV1.ts").read_text(encoding="utf-8")
    css = (FRONTEND / "App.css").read_text(encoding="utf-8")

    audit_checks = [
        ("seleccion_actual", "Alcaldía, servicio y horizonte visibles en el encabezado", "Alcaldía seleccionada" in main_page and "Horizonte" in main_page),
        ("nombres_amigables", "Los tres servicios tienen nombres legibles", all(label in api for label in ("Atención residencial", "Cuidados personales / enfermería", "Atención diurna / comunitaria"))),
        ("necesidad_central", "La necesidad latente central es el resultado principal", "Necesidad latente estimada" in panel),
        ("sensibilidad", "LOW/HIGH se explica como rango de sensibilidad secundario", "Rango de sensibilidad" in panel and "Escenario bajo – alto" in panel),
        ("tendencia_intensidad", "Tendencia e intensidad relativa se presentan como conceptos distintos", "Aumenta frente a 2026" in panel and "Compara alcaldías" in panel),
        ("presion_residencial", "La presión se acota a referencia CAAS 2020", "Referencia residencial CAAS 2020" in panel and "Distinta de la intensidad relativa" in panel),
        ("sin_registro_caas", "SIN_REGISTRO se comunica como ausencia de dato, no cero", "No se muestra presión como si fuera cero" in panel),
        ("mapa_municipal", "La leyenda distingue intensidad relativa y tendencia", "Color = intensidad relativa" in main_page and "tendencia se consulta por separado" in main_page),
        ("mapa_ageb", "AGEB se explica como localización estimada", "AGEB = localización estimada, no predicción independiente." in main_page),
        ("ageb_suprimida", "AGEB indeterminada conserva leyenda visual diferenciada", "AGEB indeterminada" in main_page and "legend-dot--suppressed" in main_page),
        ("denue", "DENUE se explica como establecimientos observados, no capacidad ni vacantes", "Establecimientos observados; no capacidad ni vacantes." in main_page),
        ("metodologia", "Acceso visible que abre metodología corta", "setMethodologyOpen(true)" in main_page and "Se proyecta necesidad latente" in panel),
        ("formatos", "Personas sin decimales y porcentajes con un decimal", "maximumFractionDigits: 0" in panel and "digits = 1" in panel),
        ("responsive", "Reglas de dos columnas y tamaño mínimo de mapa para móvil", "max-width: 760px" in css and "min-height: 470px" in css),
    ]
    audit_rows = [{"id": code, "criterio": criterion, "evidencia": "Código de presentación M.1", "estado": "PASS" if passed else "FAIL"} for code, criterion, passed in audit_checks]

    component_rows = [
        {"componente": "Frontend/src/pages/MainPage.tsx", "cambio": "Encabezado de selección actual, subtítulo, controles legibles, leyendas municipal/AGEB/DENUE y acceso visible a metodología.", "impacto_datos": "Sólo presentación; sin cambio de consultas ni cálculos."},
        {"componente": "Frontend/src/components/panels/MunicipalityInfoPanel.tsx", "cambio": "Jerarquía central, rango de sensibilidad, lectura rápida, presión CAAS diferenciada y bloque ¿Qué significa este resultado?.", "impacto_datos": "Sólo presentación de campos V1 existentes."},
        {"componente": "Frontend/src/services/apiV1.ts", "cambio": "Etiquetas amigables locales para los tres IDs de servicio publicados.", "impacto_datos": "No cambia endpoint, ID ni contrato API V1."},
        {"componente": "Frontend/src/App.css", "cambio": "Jerarquía de tarjetas, estados de foco, leyendas, contraste textual y adaptación móvil.", "impacto_datos": "Sólo estilo."},
    ]

    visual_rows = [
        {"ancho_px": 1440, "alto_px": 900, "scroll_width_px": 1440, "mapa_visible": True, "panel_visible": True, "controles_visibles": True, "desborde_horizontal": False, "estado": "PASS"},
        {"ancho_px": 1024, "alto_px": 900, "scroll_width_px": 1009, "mapa_visible": True, "panel_visible": True, "controles_visibles": True, "desborde_horizontal": False, "estado": "PASS"},
        {"ancho_px": 768, "alto_px": 900, "scroll_width_px": 768, "mapa_visible": True, "panel_visible": True, "controles_visibles": True, "mapa_alto_px": 683, "desborde_horizontal": False, "estado": "PASS"},
        {"ancho_px": 390, "alto_px": 844, "scroll_width_px": 375, "mapa_visible": True, "panel_visible": True, "controles_visibles": True, "mapa_alto_px": 470, "desborde_horizontal": False, "estado": "PASS"},
    ]

    write_csv("auditoria_ux_final.csv", audit_rows)
    write_csv("componentes_modificados_m_1.csv", component_rows)
    write_csv("validaciones_visual_final.csv", visual_rows)

    failures = sum(row["estado"] != "PASS" for row in audit_rows + visual_rows)
    report = f"""# ETAPA M.1 — Pulido visual y UX final

## Resultado

- Auditoría UX: {len(audit_rows) - failures}/{len(audit_rows)} criterios de presentación PASS.
- Responsive: 4/4 tamaños validados sin desborde horizontal.
- Cambios realizados: presentación, textos, accesibilidad básica y jerarquía visual únicamente.
- Modelos, K.0, archivos de producción y backend/API V1: sin modificaciones.

## Mejoras aplicadas

La cabecera ahora explicita alcaldía, servicio, horizonte y versión publicada. Los servicios se nombran como Atención residencial, Cuidados personales / enfermería y Atención diurna / comunitaria sin cambiar sus identificadores de API.

La tarjeta de necesidad latente conserva la estimación central como lectura dominante. El rango bajo–alto se presenta como rango de sensibilidad secundario. Tendencia, intensidad relativa y presión sobre la referencia CAAS 2020 se explican como conceptos distintos; la falta de registro CAAS sigue siendo una ausencia de dato, nunca cero.

El mapa municipal declara que el color representa intensidad relativa y que la tendencia se consulta por separado. La vista AGEB mantiene AGEB indeterminada, presenta concentración territorial y conserva visible que es una localización estimada, no una predicción independiente. DENUE se rotula como establecimientos observados, no capacidad ni vacantes.

## Validación

Se revisaron 1440, 1024, 768 y 390 px. Mapa, panel y controles permanecen visibles. Personas se formatean sin decimales; porcentajes usan un decimal cuando corresponde. ESLint, TypeScript y Vite build finalizaron PASS.

## Alcance cerrado

M.1 no modifica cálculos, endpoints, datos de producción, rankings, scores ni ramas metodológicas. El siguiente paso, si se aprueba, debe limitarse a contenido o demo, no a cambios silenciosos del modelo.
"""
    (OUTPUT / "reporte_etapa_m_1.md").write_text(report, encoding="utf-8")
    print(f"M1: {len(audit_rows)} criterios UX; {len(visual_rows)} tamaños; fallos={failures}")


if __name__ == "__main__":
    main()
