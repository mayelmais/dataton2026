# Modelo CAAS

Modelo bayesiano de cobertura estructural CAAS para servicios de adultos mayores por alcaldia.

## Entradas

- `Data/processed/censo_alojamiento/caas_adultos_mayores_municipio.csv`
- `Data/processed/censo_poblacional/censo2020_alcaldia_variables_modelo.csv`
- `Data/processed/geoestadistico/cdmx_municipality.json`

La exposicion principal es la poblacion de 60 anos y mas.

## Salidas

El programa escribe resultados finales en `Data/modelo_caas/finales/`:

- `caas_indice_alcaldia.csv`: score CAAS, probabilidades y clasificacion por alcaldia.
- `caas_parametros.csv`: parametros posteriores generales.
- `caas_diagnosticos.json`: convergencia y comprobaciones.
- `caas_modelo_posterior.nc`: muestras posteriores reproducibles.
- `resumen_modelo_caas.md`: reporte corto.

Tambien escribe `Data/modelo_caas/parciales/caas_panel_modelo.csv`, que es la tabla municipal usada por el modelo.

## Ejecucion

Desde la raiz del repositorio:

```powershell
python scripts/caas/modelo_caas.py
```

## Modelo

```text
A_m ~ NegBin(mu_m, phi)
log(mu_m) = alpha + log(P_m) + u_m
u_m ~ Normal(0, sigma_u)
```

`A_m` es el numero de alojamientos CAAS, `P_m` es la poblacion de 60 anos y mas, `mu_m` es el conteo esperado y `u_m` es el efecto especifico de alcaldia. El offset `log(P_m)` permite comparar cobertura relativa en lugar de conteos brutos.

El resultado final `caas_score` combina la cobertura relativa del modelo con indicadores estructurales: alojamientos por poblacion, capacidad, usuarios, camas por usuario, servicio medico y ocupacion.
