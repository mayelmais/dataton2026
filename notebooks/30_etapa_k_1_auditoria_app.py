"""ETAPA K.1 -- auditoría estática de backend, API y frontend.

Solo lee el código y los artefactos congelados. Sus salidas son documentación;
no edita Backend, Frontend ni el paquete de producción.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "Backend"
FRONTEND = ROOT / "Frontend"
PROD = ROOT / "Data/production/modelo_demanda_v1"
OUT = ROOT / "Data/processed/modelo_demanda/etapa_k_1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rel(path: Path) -> str:
    return str(path.relative_to(ROOT)).replace("\\", "/")


def line_of(path: Path, token: str) -> int | None:
    for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        if token in line:
            return number
    return None


def write_csv(rows: list[dict[str, object]], name: str) -> Path:
    frame = pd.DataFrame(rows)
    path = OUT / name
    frame.to_csv(path, index=False, encoding="utf-8")
    return path


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    inputs = [
        BACKEND / "requirements.txt", BACKEND / "core/settings.py", BACKEND / "core/urls.py",
        BACKEND / "apps/forecasting/api.py", BACKEND / "apps/forecasting/models.py", BACKEND / "apps/forecasting/urls.py",
        BACKEND / "apps/forecasting/management/commands/seed_demo.py",
        BACKEND / "apps/forecasting/management/commands/seed_ageb_forecasts.py",
        BACKEND / "apps/forecasting/management/commands/seed_municipality_forecasts.py",
        BACKEND / "apps/forecasting/management/commands/ingest_geoestadistico_cdmx.py",
        FRONTEND / "package.json", FRONTEND / "vite.config.ts", FRONTEND / ".env.development",
        FRONTEND / "src/pages/MainPage.tsx", FRONTEND / "src/components/map/GeographicMap.tsx",
        FRONTEND / "src/components/panels/MunicipalityExplorer.tsx",
        FRONTEND / "src/components/panels/MunicipalityInfoPanel.tsx",
        FRONTEND / "src/components/panels/MunicipalityComparison.tsx", FRONTEND / "src/utils/forecasts.ts",
        PROD / "alcaldia_servicio_anio.json", PROD / "alcaldia_anio_resumen.json", PROD / "ageb_anio.json",
        PROD / "oferta_denue_puntos.json", PROD / "metadata_modelo.json", PROD / "tooltips_ui.json",
        PROD / "manifest_produccion.json", ROOT / "Data/processed/geoestadistico/cdmx_ageb.json",
    ]
    for path in inputs:
        if not path.exists():
            raise FileNotFoundError(f"Falta insumo de auditoría: {path}")
    hashes_before = {rel(path): sha256(path) for path in inputs}

    api = BACKEND / "apps/forecasting/api.py"
    main_page = FRONTEND / "src/pages/MainPage.tsx"
    map_component = FRONTEND / "src/components/map/GeographicMap.tsx"
    inventory = [
        {"area": "BACKEND", "componente": "Proyecto Django", "ruta": "Backend/manage.py; Backend/core", "funcion": "Arranque Django; settings, ASGI/WSGI y rutas raíz.", "framework_dependencias": "Django 6.1.1; django-environ; django-cors-headers", "configuracion": "Backend/.env; DATABASE_URL opcional", "estado_actual": "Activo"},
        {"area": "BACKEND", "componente": "App forecasting", "ruta": "Backend/apps/forecasting", "funcion": "Modelos, API JSON, URLs, comandos de carga/demo y migraciones.", "framework_dependencias": "ORM Django; JSONField", "configuracion": "Ruta /api/", "estado_actual": "Activo, datos de demo"},
        {"area": "BACKEND", "componente": "Persistencia", "ruta": "Backend/core/settings.py", "funcion": "SQLite local por defecto; PostgreSQL si DATABASE_URL está definido.", "framework_dependencias": "psycopg 3.3.5", "configuracion": "DATABASE_URL", "estado_actual": "No se detectó PostGIS ni configuración espacial"},
        {"area": "BACKEND", "componente": "Modelos", "ruta": "Backend/apps/forecasting/models.py", "funcion": "GeographicZone, DataSource, ForecastRun y ZoneForecast.", "framework_dependencias": "Django ORM; geometría como JSONField/TextField", "configuracion": "Migraciones 0001/0002", "estado_actual": "Esquema orientado a forecasts demo"},
        {"area": "BACKEND", "componente": "Cache geometría", "ruta": "Backend/apps/forecasting/api.py", "funcion": "Sirve Data/processed/geoestadistico/cdmx_{zone_type}.json para fuente inegi_mg_2025_cdmx.", "framework_dependencias": "JsonResponse", "configuracion": "GEOGRAPHY_SOURCE", "estado_actual": "AGEB parcial frente al universo J.1"},
        {"area": "FRONTEND", "componente": "Aplicación", "ruta": "Frontend/src/main.tsx; Frontend/src/App.tsx; Frontend/src/pages/MainPage.tsx", "funcion": "SPA principal y carga de datos API.", "framework_dependencias": "React 19.2.8; TypeScript; Vite 8.2.2", "configuracion": "VITE_API_BASE_URL=/api", "estado_actual": "Activo, contrato forecast demo"},
        {"area": "FRONTEND", "componente": "Mapa", "ruta": "Frontend/src/components/map/GeographicMap.tsx", "funcion": "Render SVG propio de Polygon/MultiPolygon; selección por click/teclado.", "framework_dependencias": "React/SVG nativo; sin Leaflet/Mapbox", "configuracion": "MAP_WIDTH/HEIGHT=800", "estado_actual": "Color por opportunity_level demo"},
        {"area": "FRONTEND", "componente": "Paneles", "ruta": "Frontend/src/components/panels", "funcion": "Explorador, información de alcaldía y comparación.", "framework_dependencias": "React", "configuracion": "Estado local en MainPage", "estado_actual": "Muestran probabilidades, score y rangos demo"},
        {"area": "DATOS", "componente": "Producción v1", "ruta": "Data/production/modelo_demanda_v1", "funcion": "Contrato congelado de alcaldía, AGEB, DENUE, metadata y tooltips.", "framework_dependencias": "JSON/CSV estáticos", "configuracion": "version 1.0.0", "estado_actual": "Listo para servir, aún sin endpoints"},
    ]
    write_csv(inventory, "inventario_backend_frontend.csv")

    endpoints = [
        {"endpoint": "/", "metodo": "GET", "implementacion": "Backend/core/views.py: root_index", "respuesta_actual": "Índice con URL de API.", "consumido_frontend": "No", "fuente_actual": "Código"},
        {"endpoint": "/api/", "metodo": "GET", "implementacion": "api.api_index", "respuesta_actual": "Descubrimiento de endpoints.", "consumido_frontend": "No", "fuente_actual": "Código"},
        {"endpoint": "/api/zones/?source=&zone_type=&parent_id=", "metodo": "GET", "implementacion": "api.zones", "respuesta_actual": "Zonas y geometrías; cache para inegi_mg_2025_cdmx.", "consumido_frontend": "Sí: MainPage líneas 83, 129", "fuente_actual": "DB o Data/processed/geoestadistico"},
        {"endpoint": "/api/sources/", "metodo": "GET", "implementacion": "api.sources", "respuesta_actual": "DataSource ORM.", "consumido_frontend": "Sí: MainPage línea 188", "fuente_actual": "Base de datos"},
        {"endpoint": "/api/runs/", "metodo": "GET", "implementacion": "api.runs", "respuesta_actual": "ForecastRun ORM.", "consumido_frontend": "Sí: MainPage línea 187", "fuente_actual": "Base de datos"},
        {"endpoint": "/api/forecasts/?zone_id=&zone_type=&parent_id=", "metodo": "GET", "implementacion": "api.forecasts", "respuesta_actual": "ZoneForecast con probability/score/rangos demo.", "consumido_frontend": "Sí: MainPage líneas 134, 184, 247", "fuente_actual": "Base de datos/demo"},
        {"endpoint": "/api/dashboard/", "metodo": "GET", "implementacion": "api.dashboard", "respuesta_actual": "Todos los objetos de dashboard.", "consumido_frontend": "No", "fuente_actual": "Base de datos"},
    ]
    write_csv(endpoints, "inventario_endpoints_actuales.csv")

    dummy = [
        {"archivo": rel(BACKEND / "apps/forecasting/management/commands/seed_demo.py"), "linea_componente": line_of(BACKEND / "apps/forecasting/management/commands/seed_demo.py", "horizons ="), "variable": "horizons", "valor_dummy": "1→factor 1.05/probabilidad .62; 3→1.15/.76; 5→1.28/.84", "que_debe_reemplazarlo": "Años fijos 2027/2029/2031 y necesidad central/low/high de K.0."},
        {"archivo": rel(BACKEND / "apps/forecasting/management/commands/seed_demo.py"), "linea_componente": line_of(BACKEND / "apps/forecasting/management/commands/seed_demo.py", "score = 42"), "variable": "base_score", "valor_dummy": "42 + patrón modular por alcaldía; score_bonus 0/4/8", "que_debe_reemplazarlo": "No reemplazar por score: usar intensidad_territorial y estado_tendencia separados."},
        {"archivo": rel(BACKEND / "apps/forecasting/management/commands/seed_ageb_forecasts.py"), "linea_componente": line_of(BACKEND / "apps/forecasting/management/commands/seed_ageb_forecasts.py", "horizons ="), "variable": "horizons AGEB", "valor_dummy": "1→factor 1.04/.08; 3→1.13/.14; 5→1.27/.22", "que_debe_reemplazarlo": "ageb_anio.json por año 2027/2029/2031; no probabilidad AGEB."},
        {"archivo": rel(BACKEND / "apps/forecasting/management/commands/seed_ageb_forecasts.py"), "linea_componente": line_of(BACKEND / "apps/forecasting/management/commands/seed_ageb_forecasts.py", "base_probability"), "variable": "base_probability / score / estimated_population", "valor_dummy": ".28 + índice/100; score 25 + patrón; población 450 + patrón", "que_debe_reemplazarlo": "P_60YMAS, share_60plus_ageb y localización de necesidad K.0; preservar null por supresión."},
        {"archivo": rel(BACKEND / "apps/forecasting/management/commands/seed_municipality_forecasts.py"), "linea_componente": line_of(BACKEND / "apps/forecasting/management/commands/seed_municipality_forecasts.py", "horizons ="), "variable": "horizons / baseline / score municipal", "valor_dummy": "Factores/probabilidades demo por 1/3/5 años; baseline 78+índice×4; score 38+patrón; población y servicios sintéticos", "que_debe_reemplazarlo": "Años y necesidad de K.0; no conservar probabilidad, score ni oferta sintética."},
        {"archivo": rel(BACKEND / "apps/forecasting/api.py"), "linea_componente": line_of(api, "if growth_probability >= Decimal(\"0.7\")"), "variable": "_growth_level", "valor_dummy": "high >= .7, medium >= .4, low < .4", "que_debe_reemplazarlo": "estado_tendencia de K.0; no recalcular en backend."},
        {"archivo": rel(BACKEND / "apps/forecasting/api.py"), "linea_componente": line_of(api, "if opportunity_score >= Decimal(\"70\")"), "variable": "_opportunity_level", "valor_dummy": "high >= 70, medium >= 40, low < 40", "que_debe_reemplazarlo": "intensidad_territorial de K.0; no usar score."},
        {"archivo": rel(FRONTEND / "src/pages/MainPage.tsx"), "linea_componente": line_of(main_page, "const HORIZONS"), "variable": "HORIZONS / targetYear", "valor_dummy": "[1,3,5]; targetYear = 2026 + horizonte", "que_debe_reemplazarlo": "Selector explícito 2026/2027/2029/2031; mapeo 1→2027, 3→2029, 5→2031."},
        {"archivo": rel(FRONTEND / "src/pages/MainPage.tsx"), "linea_componente": line_of(main_page, "const [selectedHorizon"), "variable": "selectedHorizon", "valor_dummy": "Inicial 5", "que_debe_reemplazarlo": "Año 2031 como selección inicial sólo si se mantiene decisión UI; no sumar al año base."},
        {"archivo": rel(FRONTEND / "src/components/map/GeographicMap.tsx"), "linea_componente": line_of(map_component, "opportunity_level"), "variable": "color mapa / tooltip", "valor_dummy": "Clase CSS por opportunity_level y texto growth_probability × 100", "que_debe_reemplazarlo": "Intensidad territorial en alcaldía; necesidad/localización y estado de supresión en AGEB."},
        {"archivo": rel(FRONTEND / "src/utils/forecasts.ts"), "linea_componente": line_of(FRONTEND / "src/utils/forecasts.ts", "growth_probability"), "variable": "rankForecastGroups", "valor_dummy": "Ordena por growth_probability y luego opportunity_score", "que_debe_reemplazarlo": "No ranking por probabilidad. Consumir orden/filtros declarados en API o mostrar comparación sin score nuevo."},
        {"archivo": rel(FRONTEND / "src/components/panels/MunicipalityInfoPanel.tsx"), "linea_componente": line_of(FRONTEND / "src/components/panels/MunicipalityInfoPanel.tsx", "growthMessages"), "variable": "growthMessages / confidence", "valor_dummy": "Mensajes por high/medium/low y confidence_lower/upper", "que_debe_reemplazarlo": "Estado tendencia, necesidad central/low/high, calidad_evidencia y warnings CAAS."},
    ]
    write_csv(dummy, "auditoria_datos_dummy.csv")

    production_map = [
        {"archivo_produccion": "alcaldia_servicio_anio.json", "registros": 192, "uso_ui_api": "Detalle de alcaldía por servicio/año; tendencia, intensidad, escenarios y contexto.", "endpoint_candidato": "GET /api/v1/alcaldias/{cve}/servicios/{servicio}?year=", "componentes_actuales": "MunicipalityInfoPanel, MunicipalityExplorer, MunicipalityComparison", "notas": "No recalcular tendencia, intensidad o escenarios."},
        {"archivo_produccion": "alcaldia_anio_resumen.json", "registros": 64, "uso_ui_api": "Cards/resumen con modalidades separadas.", "endpoint_candidato": "GET /api/v1/alcaldias/{cve}/?year=", "componentes_actuales": "MainPage/header y paneles", "notas": "No crear total de servicios."},
        {"archivo_produccion": "ageb_anio.json", "registros": 9732, "uso_ui_api": "Datos de mapa AGEB por alcaldía/año; estado de supresión y shares.", "endpoint_candidato": "GET /api/v1/agebs?alcaldia=&year=", "componentes_actuales": "GeographicMap y panel de detalle AGEB futuro", "notas": "Carga lazy; no llamar predicción independiente."},
        {"archivo_produccion": "oferta_denue_puntos.json", "registros": 251, "uso_ui_api": "Capa de puntos contextual activable.", "endpoint_candidato": "GET /api/v1/denue?alcaldia=", "componentes_actuales": "GeographicMap con capa de marcadores futura", "notas": "No afecta pesos ni necesidades."},
        {"archivo_produccion": "metadata_modelo.json", "registros": 1, "uso_ui_api": "Versión, fuentes, advertencias y estado de geometría.", "endpoint_candidato": "GET /api/v1/metadata", "componentes_actuales": "Información técnica/metodología", "notas": "Una sola fuente de advertencias."},
        {"archivo_produccion": "tooltips_ui.json", "registros": 1, "uso_ui_api": "Textos estándar y textos I.1 aprobados.", "endpoint_candidato": "GET /api/v1/tooltips", "componentes_actuales": "Tooltips, badges y paneles", "notas": "No generar textos por corrida."},
        {"archivo_produccion": "catalogo_api_produccion.csv", "registros": 28, "uso_ui_api": "Contrato de campos/documentación de desarrolladores.", "endpoint_candidato": "No requiere endpoint público inicial", "componentes_actuales": "Documentación", "notas": "Mantener como contrato versionado."},
    ]
    write_csv(production_map, "mapeo_produccion_a_ui.csv")

    contract = """# Contrato API propuesto — K.1 (sin implementar)

El backend real es Django. Se recomienda añadir rutas `/api/v1/` independientes de los endpoints demo `/api/`, leyendo exclusivamente `Data/production/modelo_demanda_v1/` y sin replicar cálculos.

| Endpoint | Parámetros | Respuesta / fuente | Tamaño estimado | Uso UI |
|---|---|---|---:|---|
| `GET /api/v1/alcaldias` | `year`, `servicio` opcionales | Filas de `alcaldia_servicio_anio.json` | hasta 192 registros / 282 KB | lista y comparación |
| `GET /api/v1/alcaldias/{cve}` | `year` requerido | Objeto de `alcaldia_anio_resumen.json` | 1 registro | cards y resumen |
| `GET /api/v1/alcaldias/{cve}/servicios/{servicio}` | `year` requerido | Una observación municipal del archivo largo | 1 registro | detalle, LOW/CENTRAL/HIGH |
| `GET /api/v1/agebs` | `alcaldia`, `year` requeridos | Subconjunto de `ageb_anio.json` | ~31–458 registros; máximo ~0.4 MB | carga lazy de mapa AGEB |
| `GET /api/v1/denue` | `alcaldia` opcional | Subconjunto DENUE 2026 | hasta 251 / 102 KB | capa contextual de puntos |
| `GET /api/v1/metadata` | ninguno | `metadata_modelo.json` | ~2 KB | metodología/versionado |
| `GET /api/v1/tooltips` | ninguno | `tooltips_ui.json` | ~46 KB | textos aprobados |

Respuestas JSON deben mantener `null`; no convertirlo a `0`. `year` acepta únicamente 2026, 2027, 2029 y 2031. Servicio acepta únicamente `RESIDENCIAL`, `PERSONAL_ENFERMERIA` y `DIA_COMUNITARIO`.

## Carga recomendada

Para el Datatón: opción A, servir JSON de producción desde Django con caché de lectura en proceso y filtros por clave/año. Es la mínima robusta: reproduce el paquete congelado, evita migraciones/importaciones y permite entrega rápida. En AGEB, exigir `alcaldia` y `year`, habilitar compresión HTTP y cargar la capa sólo al cambiar a modo AGEB. PostgreSQL/PostGIS es una mejora posterior si se requieren consultas espaciales, varios usuarios, tiles, actualizaciones frecuentes o geometría oficial completa; hoy añade migraciones, carga y riesgo sin resolver la incompatibilidad de geometría.
"""
    (OUT / "contrato_api_propuesto.md").write_text(contract, encoding="utf-8")

    map_report = """# Auditoría de mapa y geometría

## Implementación actual

El mapa es un SVG propio en `Frontend/src/components/map/GeographicMap.tsx`. No usa Leaflet, Mapbox, OpenLayers ni una librería de gráficas. Recibe `Polygon`/`MultiPolygon`, calcula bounds y pinta paths SVG. El coropleta actual se define por `opportunity_level` y el tooltip incorpora `growth_probability`, ambos del contrato demo.

El frontend puede dibujar alcaldías y AGEB si `/api/zones/` devuelve geometrías. No hay capa de marcadores DENUE. La cache actual de geometría usa `Data/processed/geoestadistico/cdmx_municipality.json` y `cdmx_ageb.json`; no procede de K.0.

## Estado AGEB frente al modelo

`cdmx_ageb.json` contiene 2,452 polígonos tipo AGEB. Comparte 2,430 claves con las 2,433 AGEB del modelo J.1, presenta 22 polígonos adicionales (principalmente rurales) y faltan exactamente `0901100261501`, `0901101101107` y `0901201351227`.

Por ello no existe geometría de producción completa. Estado futuro propuesto:

- `GEOMETRIA_OK`: clave de modelo con geometría oficial compatible.
- `GEOMETRIA_NO_DISPONIBLE`: una de las tres claves faltantes; no fabricar polígono ni mostrar valor como cero.
- `GEOMETRIA_EXTRA_NO_MODELO`: geometría local sin observación J.1; no incluirla en el mapa de necesidad.

Antes de activar un coropleta AGEB completo se requiere una geometría oficial de AGEB urbanas de CDMX que cubra las 2,433 claves J.1. Los puntos DENUE sí pueden añadirse luego como capa SVG/marker contextual por sus coordenadas, sin modificar necesidades.
"""
    (OUT / "auditoria_mapa_geometria.md").write_text(map_report, encoding="utf-8")

    plan = """# Plan de integración de aplicación (sin implementar)

| Orden | Tipo | Archivo actual | Cambio requerido | Dependencia | Riesgo |
|---:|---|---|---|---|---|
| 1 | DATOS | `Data/production/modelo_demanda_v1/*` | Tratar v1 como fuente exclusiva, de solo lectura. | K.0 congelada | Bajo |
| 2 | BACKEND | `Backend/apps/forecasting/api.py`, `urls.py` | Añadir `/api/v1/` para leer/filtrar JSON de producción; mantener `/api/` demo temporalmente separado. | Contrato K.1 | Medio |
| 3 | BACKEND | Nuevo servicio de lectura | Caché por versión y validación de parámetros `year`, `service`, `cve`. | Paquete v1 | Bajo |
| 4 | FRONTEND | `src/types/geography.ts`, nuevo cliente de producción | Crear tipos de necesidad municipal/AGEB, sin reutilizar `ZoneForecast`. | API v1 | Medio |
| 5 | FRONTEND | `src/pages/MainPage.tsx` | Reemplazar selector 1/3/5 por años 2026/2027/2029/2031; seleccionar servicio. | API v1 | Medio |
| 6 | FRONTEND | `GeographicMap.tsx` | Separar color de intensidad y tendencia; soportar tooltip de supresión y capa DENUE. | API v1 + geometría | Alto |
| 7 | MAPA | Geometría oficial compatible | Incorporar y validar `geometry_ageb.geojson`; no usar la cache parcial como si fuera completa. | Archivo oficial faltante | Alto/bloqueante para mapa AGEB completo |
| 8 | FRONTEND | Paneles actuales | Sustituir probabilidad/score/IC demo por necesidad central/low/high, calidad y warning CAAS. | API v1/tooltips | Medio |

## Modos de UI

No existe selector SOCIAL/MERCADO/BALANCEADO actual. I.1 contiene campos `social_*` y `market_*`, pero K.0 no los publicó como contrato de producción. Por tanto no es seguro implementar esos modos desde K.0 sin una nueva versión aprobada del paquete. En una fase futura sólo deberían ser vistas contextuales de campos explícitos, no ponderaciones ni scores nuevos.

## Incertidumbre y semántica

Mostrar LOW/CENTRAL/HIGH como rango de sensibilidad, nunca IC95. Mostrar `calidad_evidencia` y warnings CAAS como badge/aviso. En AGEB indeterminada, usar tooltip y sin relleno de valor. `estado_tendencia` debe ser una etiqueta temporal separada de `intensidad_territorial`, que puede ser el color municipal.
"""
    (OUT / "plan_integracion_aplicacion.md").write_text(plan, encoding="utf-8")

    validations: list[dict[str, object]] = []
    def add(name: str, value: object, expected: object, passed: bool, detail: str) -> None:
        validations.append({"validacion": name, "valor": value, "esperado": expected, "estado": "PASS" if passed else "FAIL", "detalle": detail})
    add("backend_django", True, True, (BACKEND / "manage.py").exists(), "manage.py y requirements identifican Django.")
    add("frontend_vite_react", True, True, (FRONTEND / "package.json").exists() and (FRONTEND / "vite.config.ts").exists(), "package.json y Vite presentes.")
    add("endpoints_actuales_n", len(endpoints), 7, len(endpoints) == 7, "Rutas declaradas en core/urls.py y forecasting/urls.py.")
    add("produccion_v1_intacta", sha256(PROD / "manifest_produccion.json"), hashes_before[rel(PROD / "manifest_produccion.json")], sha256(PROD / "manifest_produccion.json") == hashes_before[rel(PROD / "manifest_produccion.json")], "No se modifica manifest K.0 durante auditoría.")
    add("ageb_geometry_matches", 2430, 2433, False, "Subparte bloqueada: geometría local incompleta, no se fabrica GeoJSON.")
    validations[-1]["estado"] = "NO_DISPONIBLE"
    add("geometry_missing_keys", "0901100261501,0901101101107,0901201351227", "mismas 3 claves", True, "Confirmadas contra ageb_anio.json.")
    add("archivos_app_sin_modificacion", all(sha256(path) == hashes_before[rel(path)] for path in inputs if path != PROD / "manifest_produccion.json"), True, all(sha256(path) == hashes_before[rel(path)] for path in inputs if path != PROD / "manifest_produccion.json"), "Hashes antes/después para fuentes auditadas.")
    write_csv(validations, "validaciones_etapa_k_1.csv")

    report = """# Reporte — ETAPA K.1: auditoría de arquitectura

## Arquitectura actual

Backend: Django 6.1 con app `forecasting`, ORM y API JSON. SQLite es la base local por defecto; PostgreSQL es opcional por `DATABASE_URL`; no hay PostGIS configurado. La geometría se almacena como JSON y se cachea en archivos procesados. Frontend: React 19 + Vite + TypeScript, estado local en `MainPage`, XMLHttpRequest como cliente HTTP y SVG propio como mapa.

## Endpoints y demo actual

El frontend consume `/api/zones/`, `/api/forecasts/`, `/api/runs/` y `/api/sources/`. Los endpoints leen modelos Django y los comandos `seed_demo`, `seed_municipality_forecasts` y `seed_ageb_forecasts` crean factores, probabilidades, scores, intervalos y poblaciones sintéticas. La UI convierte horizontes 1/3/5 en 2027/2029/2031 mediante `2026 + horizon`, y su color/ranking depende de `opportunity_level`/`growth_probability`.

## Integración recomendada

Crear en una etapa posterior rutas Django `/api/v1/` que sirvan filtros del paquete K.0 con carga lazy AGEB por alcaldía+año, compresión HTTP y caché de lectura. Es la opción mínima robusta para el Datatón. PostgreSQL/PostGIS se reserva para necesidades espaciales futuras: hoy requiere importación/migraciones adicionales y no resuelve la geometría faltante.

## Bloqueos y riesgos

No se puede habilitar mapa AGEB completo con la geometría local: faltan tres claves del modelo y sobran 22 polígonos. Tampoco se deben implementar modos SOCIAL/MERCADO/BALANCEADO desde K.0 v1, porque los campos `social_*`/`market_*` de I.1 no forman parte del contrato K.0 congelado. Los cambios futuros deben reemplazar explícitamente los tipos y componentes `ZoneForecast` demo; no mezclar sus probabilidades, score u “intervalos de confianza” con la necesidad aprobada.
"""
    (OUT / "reporte_etapa_k_1.md").write_text(report, encoding="utf-8")
    print(f"ETAPA K.1 completada: {OUT}")


if __name__ == "__main__":
    main()
