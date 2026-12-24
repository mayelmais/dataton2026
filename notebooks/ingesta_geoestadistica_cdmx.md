# Ingesta geoestadistica CDMX

Fuente local:

`Data/raw/geoestadistico/09_ciudaddemexico/conjunto_de_datos`

Capas usadas por el backend:

- `09mun`: alcaldias de Ciudad de Mexico.
- `09a`: AGEB urbanas.
- `09ar`: AGEB rurales.

Comando de carga:

```powershell
cd Backend
.\venv\Scripts\python.exe manage.py ingest_geoestadistico_cdmx
```

El comando es idempotente: si una zona ya existe, actualiza sus atributos y
geometria en lugar de duplicarla.

Tambien genera cache procesado para el endpoint del mapa:

- `Data/processed/geoestadistico/cdmx_municipality.json`
- `Data/processed/geoestadistico/cdmx_ageb.json`

Para regenerar solo esos archivos sin escribir en Postgres:

```powershell
cd Backend
.\venv\Scripts\python.exe manage.py ingest_geoestadistico_cdmx --skip-db
```

Identificadores generados:

- Alcaldia: `municipality:{CVEGEO}`.
- AGEB: `ageb:{CVEGEO}`.

Campos principales:

- `official_code`: clave oficial `CVEGEO`.
- `zone_type`: `municipality` o `ageb`.
- `parent`: alcaldia a la que pertenece cada AGEB.
- `geometry`: poligono GeoJSON convertido a longitud/latitud.
- `map_geometry`: copia textual de la geometria para servir el mapa sin bloquear
  la lectura de JSONB.
- `properties.import_source`: `inegi_mg_2025_cdmx`.

Notas:

- Los shapefiles originales vienen en Lambert Conformal Conic Mexico ITRF2008.
- La ingesta convierte las coordenadas a `EPSG:4326`, que es lo que consume el frontend.
- Si se desea importar solo AGEB urbanas, usar `--skip-rural-ageb`.
