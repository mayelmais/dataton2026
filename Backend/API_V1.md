# API v1 — paquete de producción congelado

Las rutas v1 sirven exclusivamente `Data/production/modelo_demanda_v1/`. No usan modelos Django, no recalculan métricas y mantienen `null` como no disponible o indeterminado. Los endpoints demo existentes bajo `/api/` siguen intactos.

La carga usa `functools.lru_cache` por proceso en `apps.forecasting.services.production_data`: cada JSON se lee una vez. Para publicar otra versión aprobada, reinicie el proceso después de cambiar explícitamente el paquete configurado.

| Ruta | Parámetros | Ejemplo | Fuente |
|---|---|---|---|
| `GET /api/v1/metadata/` | — | `/api/v1/metadata/` | `metadata_modelo.json` |
| `GET /api/v1/alcaldias/` | — | `/api/v1/alcaldias/` | `alcaldia_servicio_anio.json` |
| `GET /api/v1/alcaldias/{cve}/` | `year`, `service` opcionales | `/api/v1/alcaldias/09002/?year=2029&service=RESIDENCIAL` | archivo municipal largo |
| `GET /api/v1/servicios/` | — | `/api/v1/servicios/` | catálogo de presentación estable |
| `GET /api/v1/resumen/` | `alcaldia`, `year` obligatorios | `/api/v1/resumen/?alcaldia=09002&year=2029` | `alcaldia_anio_resumen.json` |
| `GET /api/v1/agebs/` | `alcaldia`, `year` obligatorios; `service` opcional | `/api/v1/agebs/?alcaldia=09002&year=2029` | `ageb_anio.json` |
| `GET /api/v1/denue/` | `alcaldia`, `codigo_scian` opcionales | `/api/v1/denue/?alcaldia=09014` | `oferta_denue_puntos.json` |
| `GET /api/v1/tooltips/` | — | `/api/v1/tooltips/` | `tooltips_ui.json` |

`year` acepta sólo 2026, 2027, 2029 o 2031. `service` acepta sólo `RESIDENCIAL`, `PERSONAL_ENFERMERIA` o `DIA_COMUNITARIO`. Parámetros inválidos devuelven HTTP 400. Una alcaldía inexistente devuelve HTTP 404. AGEB exige ambos filtros obligatorios y nunca entrega las 9,732 filas sin ellos.

Las modalidades de servicio no son mutuamente excluyentes y no se deben sumar. Las necesidades AGEB son localización territorial estimada, no predicciones independientes. `null` en AGEB suprimida debe mostrarse como dato indeterminado, nunca como cero.
