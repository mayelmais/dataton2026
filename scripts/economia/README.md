# Modelo economico

Scripts de la parte economica para servicios de adultos mayores.

## Orden de ejecucion

Desde la raiz del repositorio:

```powershell
python scripts/economia/filtrar_censo_economico_2019.py
python scripts/economia/filtrar_censo_economico_2024.py
python scripts/economia/tabla_final_economia.py
python scripts/economia/tendencias_territoriales_economia.py
```

En esta computadora se puede usar el Python del entorno existente:

```powershell
scripts/denue/.venv/Scripts/python.exe scripts/economia/tendencias_territoriales_economia.py
```

## Entradas

- `Data/raw/censos_economicos/2019/tr_ce_cdmx_2019.csv`
- `Data/raw/censos_economicos/2024/tr_ce_cdmx_2024.csv`

## Salidas

Parciales:

- `Data/modelo_economia/parciales/tr_ce_cdmx_adultos_mayores_2019.csv`
- `Data/modelo_economia/parciales/tr_ce_cdmx_adultos_mayores_2024.csv`

Finales:

- `Data/modelo_economia/finales/economia_adultos_mayores_alcaldia_2019_2024.csv`
- `Data/modelo_economia/finales/tendencias_territoriales_economia_adultos_mayores.csv`

## Que hace

Primero filtra los Censos Economicos a ramas SCIAN relacionadas con servicios de adultos mayores: `6231`, `6233` y `6241`.

Despues agrega por alcaldia las variables economicas 2019 y 2024:

- unidades economicas,
- produccion bruta total,
- gastos,
- ingresos,
- personal ocupado,
- remuneraciones,
- utilidad.

Finalmente construye un indice territorial de cambio economico y ajusta un modelo bayesiano simple con errores Student-t para estimar tendencia, probabilidad de aumento y prioridad territorial.

