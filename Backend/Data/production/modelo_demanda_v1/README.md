# Modelo de demanda v1.0.0: paquete de producción

## Propósito

Estos son los únicos archivos que API y frontend deben consumir. No dependan de carpetas intermedias A--J. El modelo estadístico, los resultados municipales y la territorialización AGEB están congelados en esta versión.

## Archivos y joins

- `alcaldia_servicio_anio.json`: una fila por `cve_alcaldia` × `servicio` × `anio`.
- `alcaldia_anio_resumen.json`: una fila por `cve_alcaldia` × `anio`, con objetos separados para las tres modalidades. No hay total de servicios.
- `ageb_anio.json`: una fila por `cvegeo` × `anio`; join de datos espacial por `cvegeo` cuando haya geometría oficial completa.
- `oferta_denue_puntos.json`: puntos DENUE 2026 ya filtrados en el proyecto; capa contextual que no modifica necesidad.
- `metadata_modelo.json`, `tooltips_ui.json` y `catalogo_api_produccion.csv`: contrato, advertencias y definiciones.

## Años y servicios

Horizontes: 2026, 2027, 2029 y 2031. Servicios: RESIDENCIAL, PERSONAL_ENFERMERIA y DIA_COMUNITARIO. No son mutuamente excluyentes: nunca sumar sus necesidades.

## Semántica de null

`null` significa no disponible o indeterminado. Nunca debe sustituirse por cero. En particular, `P_60YMAS`, pesos y necesidades de las 17 AGEB con supresión censal permanecen `null` y la UI debe usar el tooltip correspondiente.

## Advertencias de interpretación

Las necesidades AGEB son localización territorial estimada de las proyecciones de alcaldía mediante población 60+ del Censo 2020, no predicciones independientes. La estructura espacial se mantiene fija como supuesto 2026--2031. ENASIC nacional se transporta a CDMX como supuesto. CAAS 2020 es benchmark histórico. INGTRHOG laboral no es ingreso total del hogar.

## Geometría

No se incluyó `geometry_ageb.geojson`: la geometría local inspeccionada coincide con 2430 de 2433 AGEB J.1 y no permite un mapa poligonal completo. Antes de activar dicho mapa, incorporar una geometría oficial de AGEB urbanas CDMX compatible con las claves faltantes: 0901100261501, 0901101101107, 0901201351227.

## Ejemplos

Buscar la necesidad municipal residencial de 2029 con `cve_alcaldia`, `servicio = RESIDENCIAL` y `anio = 2029`. Para la capa AGEB, filtrar `ageb_anio.json` por `anio`, respetar `mostrar_ageb_como_indeterminada` y nunca mostrar un `null` como cero.
