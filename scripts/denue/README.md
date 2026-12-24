# Modelo bayesiano DENUE

Modelo binomial negativo bayesiano jerárquico para pronosticar el número de
establecimientos de servicios para personas adultas mayores por alcaldía y
clase SCIAN.

## Entradas

Los cuatro cortes limpios de `Data/processed/denue/` correspondientes a 2019,
2022, 2024 y 2026. Para la capa de identidad longitudinal tambien se usan los
archivos raw de DENUE en `Data/raw/denue/`, porque ahi estan nombre, razon
social, direccion, CLEE y fecha de alta.

## Salidas

El programa escribe en `Data/modelo_denue/finales/`:

- `denue_pronostico_alcaldia_scian.csv`: pronóstico por alcaldía, SCIAN y horizonte.
- `denue_pronostico_alcaldia_total.csv`: suma de las seis clases por alcaldía.
- `denue_parametros_fijos.csv`: efectos posteriores generales y por SCIAN.
- `denue_efectos_alcaldia.csv`: niveles y pendientes municipales.
- `denue_validacion_temporal.csv`: resultados de cortes retrospectivos.
- `denue_diagnosticos.json`: convergencia, calibración y comprobaciones finales.
- `denue_modelo_posterior.nc`: muestras posteriores reproducibles.

Y escribe resultados parciales en `Data/modelo_denue/parciales/`:

- `denue_identidad_longitudinal.csv`: registros raw enriquecidos con una identidad robusta.
- `denue_cambios_identidad.csv`: pares unidos entre cortes consecutivos.
- `denue_resumen_identidad.json`: resumen de cambios de ID y reclasificaciones.

Estas son salidas finales del componente DENUE, no del componente completo de
servicios; todavía deben combinarse con CAAS.

## Ejecución

Desde la raíz del repositorio:

```powershell
python scripts/denue/modelo_binomial_negativa.py
```

La semilla se fija en el programa. Los conteos faltantes en el producto
cartesiano alcaldía-SCIAN-año se representan explícitamente como cero.

## Modelo

`Y[i,s,t] ~ NegBin(mu[i,s,t], phi)` y

`log(mu[i,s,t]) = alpha + gamma[s] + u[i] + (beta + delta[s]) * (t - 2026)`.

Los efectos SCIAN se restringen a sumar cero. Los efectos de alcaldía son
jerárquicos y se estiman de forma no centrada. Las pendientes se comparten por
SCIAN porque cuatro cortes no identifican de forma fiable 16 pendientes
municipales adicionales. La tendencia se clasifica sobre
la intensidad posterior: expansión por encima de 5%, estabilidad entre -5% y
5%, y contracción por debajo de -5% en cada horizonte.

## Precaucion sobre aperturas y cierres

El modelo no interpreta directamente altas y bajas de `ID` como aperturas y
cierres. Antes se genera una identidad longitudinal que une registros por `ID`
cuando es posible y, cuando el `ID` cambia, usa similitud de nombre, razon
social, direccion, municipio, SCIAN y distancia entre coordenadas. Esto permite
separar cambios plausibles de identificador, razon social, ubicacion o SCIAN de
nuevas identidades reales.
