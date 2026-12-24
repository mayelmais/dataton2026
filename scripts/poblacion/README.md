# Modelo poblacional / demanda

Esta carpeta contiene la tuberia que estima demanda potencial asociada a poblacion adulta mayor.

## Alcance

El flujo no estima oferta DENUE ni capacidad CAAS como modelo final de servicios. Usa poblacion, necesidad funcional y tasas transportadas desde ENASIC para estimar necesidades potenciales por alcaldia, servicio y horizonte.

## Entradas principales

- `Data/processed/proyecciones/proyecciones_alcaldia_variables_modelo.csv`
- `Data/raw/proyecciones/pobproy_inddemo.csv`
- `Data/raw/censo_poblacion_2020/Censo2020_CA_cdmx_csv.zip`
- `Data/raw/enasic_2022/enasic_2022_bd_csv.zip`
- capas auxiliares economicas, CAAS y CE usadas como contexto en etapas posteriores.

## Salidas

La trazabilidad completa queda en:

- `Data/modelo_poblacion/etapa_*`

Las copias finales listas para consumo quedan en:

- `Data/modelo_poblacion/finales/poblacion_indicadores_servicio_alcaldia.csv`
- `Data/modelo_poblacion/finales/poblacion_indicadores_alcaldia_wide.csv`
- `Data/modelo_poblacion/finales/poblacion_modelo_maestro_servicio_alcaldia_anio.csv`
- `Data/modelo_poblacion/finales/poblacion_proyeccion_demografica_alcaldia.csv`
- `Data/modelo_poblacion/finales/poblacion_necesidad_funcional_2026_2031.csv`

## Orden conceptual

1. Etapa A: proyeccion demografica 60+ y 65+ por alcaldia.
2. Etapa A.1: proyeccion por grupos quinquenales de edad.
3. Etapa B: prevalencia de necesidad funcional severa con Censo 2020.
4. Etapas C: tasas nacionales ENASIC de necesidad/insuficiencia de cuidados.
5. Etapas E/F/G: traduccion a modalidades de servicio: residencial, personal/enfermeria y dia comunitario.
6. Etapas H/I/J: integracion maestra, indicadores finales y territorializacion.

## Nota

Los scripts fueron movidos desde `notebooks/` y sus rutas fueron actualizadas a `Data/modelo_poblacion`. Las etapas K-M quedaron fuera de esta carpeta porque corresponden a integracion de app, QA y presentacion, no al modelo poblacional.

