# Backend del Dataton 2026

Backend Django para servir las geometrías del mapa y el paquete congelado de
producción `Data/production/modelo_demanda_v1`.

## Puesta en marcha

Desde esta carpeta:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

El panel administrativo queda disponible en `http://127.0.0.1:8000/admin/`.

No ejecutes comandos `seed_*`: fueron retirados para evitar mezclar datos demo
o modelos anteriores con producción. Si necesitas limpiar restos legacy de la
base, ejecuta:

```powershell
python manage.py purge_legacy_model_data
```

Ese comando elimina predicciones, ejecuciones y fuentes legacy, conservando las
zonas geográficas que usa `/api/zones/` para dibujar el mapa.

## Base de datos

Sin configuracion adicional se utiliza SQLite para facilitar el desarrollo
local. Para PostgreSQL, copia `.env.example` como `.env` y define
`DATABASE_URL`:

```text
DATABASE_URL=postgresql://usuario:password@localhost:5432/dataton
```

Los campos flexibles y la geometria GeoJSON se almacenan como JSON durante el
desarrollo y como `jsonb` al utilizar PostgreSQL. El contrato de datos no cambia
entre ambos motores.

## API de produccion

Los valores del producto se consultan exclusivamente desde `/api/v1/`:

- `/api/v1/metadata/`
- `/api/v1/alcaldias/`
- `/api/v1/alcaldias/{cve}/`
- `/api/v1/resumen/`
- `/api/v1/agebs/`
- `/api/v1/denue/`
- `/api/v1/tooltips/`

Los endpoints legacy de modelo (`/api/forecasts/`, `/api/runs/`,
`/api/sources/`, `/api/dashboard/`) devuelven 410 para evitar confusiones.
