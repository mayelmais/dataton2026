# Metodología resumida

## Qué se proyecta

Se proyecta **necesidad latente de tres modalidades de servicio para personas adultas mayores** por alcaldía de Ciudad de México: atención residencial, cuidados personales/enfermería y atención diurna/comunitaria. Los horizontes publicados son 2026, 2027, 2029 y 2031. No es una proyección de ventas, vacantes ni capacidad instalada.

## Insumos demográficos y funcionales

Las proyecciones CONAPO por municipio, sexo y grupos quinquenales sustentan los denominadores poblacionales futuros. La prevalencia de necesidad funcional se estima desde el Cuestionario Ampliado del Censo de Población y Vivienda 2020 usando el diseño muestral disponible. La incertidumbre de esas estimaciones se clasifica por CV para trazabilidad.

## Componente conductual

El modelo conductual M1 usa ENASIC 2022 para aproximar patrones de necesidad/uso de cuidados bajo la estructura definida en el proyecto. Sus predicciones fuera de muestra se auditaron para discriminación y calibración; M1 queda fijo. ENASIC tiene representatividad nacional, por lo que su aplicación a CDMX es un supuesto explícito, no una estimación local independiente.

## Servicios publicados

Las tres modalidades responden a necesidades que pueden coexistir en una persona o un hogar. Por ello, **RESIDENCIAL, PERSONAL_ENFERMERIA y DIA_COMUNITARIO no se suman** como un total de demanda.

## Escenarios LOW / CENTRAL / HIGH

`CENTRAL` es la proyección de referencia. `LOW` y `HIGH` expresan sensibilidad a los supuestos incorporados por el modelo. No son intervalos de confianza oficiales de INEGI, ni deben leerse como límites probabilísticos de cobertura determinada.

## Territorialización AGEB

La predicción se calcula a nivel alcaldía. Después, los pesos observados de población de 60 años y más del Censo 2020 localizan la cantidad municipal dentro de AGEB y se normalizan para conservar exactamente el total de cada alcaldía. Una AGEB es por tanto una **localización estimada, no una predicción independiente**. La estructura espacial de referencia se mantiene fija entre los horizontes.

Diecisiete AGEB tienen P_60YMAS censal suprimida: se publican como indeterminadas, sin imputarlas ni mostrarlas como cero.

## Oferta y capacidad

CAAS 2020 se usa únicamente como benchmark histórico para capacidad residencial observada y para interpretar presión residencial; no equivale a capacidad vigente en 2026. DENUE 2026 es una capa de establecimientos observados: no representa capacidad, vacantes, calidad ni demanda atendida.

## Contexto económico del hogar

Las variables económicas se auditaron separando ingreso, vulnerabilidad, seguridad social, estructura del hogar y proxies. `INGTRHOG` laboral no es ingreso total del hogar y no debe presentarse como capacidad de pago integral.

## Validación y trazabilidad

El proyecto documenta validaciones de diseño, la auditoría de calibración OOF, un backtest retrospectivo de CAAS con alcance limitado, conservación de masa entre alcaldía y AGEB y QA end-to-end del contrato de producción. La tabla de validaciones y los insumos por etapa permanecen en `Data/processed/modelo_demanda/`.

## Fuentes principales

- CONAPO, proyecciones de población a mitad de año por municipio y grupos quinquenales.
- INEGI, Censo de Población y Vivienda 2020, Cuestionario Ampliado y tabulados AGEB.
- INEGI, ENASIC 2022.
- Registros CAAS 2015 y 2020.
- INEGI, Censos Económicos.
- INEGI, DENUE 2026.
