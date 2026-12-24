# Datatón 2026 — Modelo de demanda de cuidados para personas mayores

## Propósito

El producto responde una pregunta operativa: **¿dónde crecerá la necesidad latente de servicios para personas adultas mayores en Ciudad de México?** Presenta proyecciones por alcaldía para 2026, 2027, 2029 y 2031 y una localización indicativa por AGEB, junto con contexto de establecimientos DENUE.

La versión de producción está congelada en `Data/production/modelo_demanda_v1/`. La API V1 y el frontend consumen ese paquete; no ejecutan modelos ni recalculan resultados al atender una consulta.

## Fuentes y método, en breve

- **CONAPO:** proyecciones de población por municipio, sexo y grupos quinquenales de edad.
- **Censo de Población y Vivienda 2020:** prevalencia funcional, estructura territorial AGEB y población de 60 años y más.
- **ENASIC 2022:** componente conductual de uso/necesidad de cuidados, transportado como supuesto nacional a CDMX.
- **CAAS 2015 y 2020:** benchmark histórico de establecimientos de asistencia social.
- **Censos Económicos:** contexto económico de establecimientos; no es ingreso de los hogares.
- **DENUE 2026:** establecimientos observados como capa contextual; no mide capacidad ni vacantes.

La documentación metodológica completa está en [docs/METODOLOGIA.md](docs/METODOLOGIA.md) y las restricciones de interpretación en [docs/LIMITACIONES.md](docs/LIMITACIONES.md).

## Estructura relevante

```text
Backend/                         API Django
Frontend/                        interfaz React + Vite
Data/production/modelo_demanda_v1/ paquete congelado consumido por V1
Data/processed/modelo_demanda/   trazabilidad de las etapas A–M
notebooks/                       scripts reproducibles por etapa
docs/                            metodología, límites y entrega
```

## Ejecución local

Requisitos: Python 3.11+ (o compatible con `Backend/requirements.txt`), Node.js 20+ y npm.

En una primera terminal:

```powershell
cd Backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py runserver 127.0.0.1:8000
```

En una segunda terminal:

```powershell
cd Frontend
npm install
npm run dev
```

Abra la URL que informe Vite, normalmente `http://localhost:5173/`. Para una verificación local antes de la demo:

```powershell
cd Backend
python manage.py check
python manage.py test apps.forecasting

cd ..\Frontend
npm run lint
npm run build
```

## API V1

La especificación vigente está en [Backend/API_V1.md](Backend/API_V1.md). Rutas principales:

- `/api/v1/metadata/`
- `/api/v1/alcaldias/` y `/api/v1/alcaldias/{cve}/`
- `/api/v1/servicios/`
- `/api/v1/resumen/`
- `/api/v1/agebs/`
- `/api/v1/denue/`
- `/api/v1/tooltips/`

Los servicios son `RESIDENCIAL`, `PERSONAL_ENFERMERIA` y `DIA_COMUNITARIO`; **no son mutuamente excluyentes y no deben sumarse**. Los `null` de AGEB representan información no disponible o indeterminada y nunca deben visualizarse como cero.

## Demo y versión final

El recorrido de 3–5 minutos, los pitches y las preguntas de jueces están en `Data/processed/modelo_demanda/etapa_m_2/`. La declaración de congelamiento e integridad está en [FINAL_VERSION.md](FINAL_VERSION.md). Use la lista de salida en [docs/CHECKLIST_ENTREGA.md](docs/CHECKLIST_ENTREGA.md).
