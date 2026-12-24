# Modelo de servicios: DENUE + CAAS

Este documento explica como se construyo el resultado final del area de servicios, desde los datos procesados hasta la tabla lista para compararse con poblacion y economia.

## 1. Explicacion simple

El area de servicios se construye con dos fuentes:

- DENUE: dice como se mueve la oferta de servicios en el tiempo.
- CAAS: dice que tanta capacidad formal existe para atender personas adultas mayores.

DENUE sirve para responder:

```text
Hacia donde parece crecer o contraerse la oferta de servicios?
```

CAAS sirve para responder:

```text
Que tan cubierta esta cada alcaldia con infraestructura formal?
```

Despues se combinan ambas senales:

```text
servicios_score = 0.55 * denue_score + 0.45 * caas_score
```

El resultado final es una tabla por alcaldia y horizonte:

```text
alcaldia x 2027
alcaldia x 2029
alcaldia x 2031
```

Cada fila contiene:

- `servicios_score`: valor principal para mapa o ranking.
- `probabilidad_expansion_servicios`: probabilidad de mejora/expansion.
- `probabilidad_deficit_servicios`: probabilidad de rezago o demanda no cubierta.
- `lectura_demanda`: interpretacion para dashboard.

La salida final esta en:

```text
Data/modelo_servicios/finales/servicios_indice_alcaldia_horizonte.csv
```

## 2. Datos utilizados

### DENUE

Entradas:

```text
Data/processed/denue/denue_cdmx_adultos_mayores_2019_limpio.csv
Data/processed/denue/denue_cdmx_adultos_mayores_2022_limpio.csv
Data/processed/denue/denue_cdmx_adultos_mayores_2024_limpio.csv
Data/processed/denue/denue_cdmx_adultos_mayores_2026_limpio.csv
```

Variables usadas:

- `Cve_Mun`: alcaldia.
- `Codigo_SCIAN`: tipo de servicio.
- `ID`: identificador original DENUE.
- `Latitud`, `Longitud`: ubicacion.
- `Estrato_Personal`, `Tamanio_Numerico`: tamano aproximado.
- `Es_Publico`: indicador de sector publico.

Ademas, para revisar cambios de identidad se usaron archivos raw de DENUE con:

- nombre del establecimiento,
- razon social,
- direccion,
- SCIAN,
- coordenadas.

Esto evita interpretar automaticamente cambios de `ID` como aperturas o cierres.

### CAAS

Entradas:

```text
Data/processed/censo_alojamiento/caas_adultos_mayores_municipio.csv
Data/processed/censo_poblacional/censo2020_alcaldia_variables_modelo.csv
```

Variables usadas:

- `alojamientos_adultos_mayores`: numero de alojamientos CAAS.
- `capacidad_total`: capacidad reportada.
- `camas_total`: camas reportadas.
- `usuarios_residentes`: personas residentes/usuarias.
- `ocupacion_estimada`: usuarios sobre capacidad.
- `pct_con_servicio_medico`: proporcion con servicio medico.
- `poblacion_60_mas_2020`: poblacion expuesta principal.
- `poblacion_65_mas_2020`: variable contextual.

## 3. Modelo DENUE

Para DENUE se construyo un panel:

```text
alcaldia m x SCIAN s x anio t
```

La variable modelada es:

```text
Y_mst = numero de establecimientos DENUE
```

Se usa una regresion binomial negativa bayesiana jerarquica:

```text
Y_mst ~ NegBin(mu_mst, phi)
log(mu_mst) = alpha + gamma_s + u_m + (beta + delta_s) * (anio_t - 2026)
```

Donde:

- `mu_mst`: conteo esperado de servicios.
- `phi`: sobredispersion; permite que la varianza sea mayor que la media.
- `alpha`: nivel base general.
- `gamma_s`: ajuste por tipo de servicio SCIAN.
- `u_m`: ajuste propio de cada alcaldia.
- `beta`: tendencia anual general.
- `delta_s`: tendencia particular de cada SCIAN.

La distribucion binomial negativa se usa porque los conteos de servicios no varian como una Poisson simple. En Poisson:

```text
Var(Y) = E(Y)
```

Pero en datos reales de establecimientos suele haber sobredispersion:

```text
Var(Y) > E(Y)
```

La binomial negativa permite:

```text
Var(Y_mst) = mu_mst + mu_mst^2 / phi
```

Para cada horizonte se calculan probabilidades:

```text
Pr(crecimiento > 5%)      = probabilidad_expansion
Pr(-5% <= crecimiento <= 5%) = probabilidad_estabilidad
Pr(crecimiento < -5%)     = probabilidad_contraccion
```

Salidas DENUE:

```text
Data/modelo_denue/finales/denue_pronostico_alcaldia_total.csv
Data/modelo_denue/finales/denue_pronostico_alcaldia_scian.csv
```

## 4. Control de identidad DENUE

Entre 2024 y 2026 habia muchos `ID` nuevos y desaparecidos. Antes de llamar a eso aperturas o cierres se construyo una identidad longitudinal usando:

- mismo `ID`,
- similitud de nombre,
- similitud de razon social,
- similitud de direccion,
- municipio,
- SCIAN,
- distancia entre coordenadas.

La salida esta en:

```text
Data/modelo_denue/parciales/denue_identidad_longitudinal.csv
Data/modelo_denue/parciales/denue_cambios_identidad.csv
Data/modelo_denue/parciales/denue_posibles_duplicados.csv
```

Este control se usa como precaucion metodologica. El modelo principal DENUE se basa en conteos agregados por alcaldia y SCIAN, no en aperturas/cierres directos por `ID`.

## 5. Modelo CAAS

CAAS mide capacidad estructural. La variable principal es:

```text
A_m = numero de alojamientos CAAS en alcaldia m
```

Como alcaldias con mas adultos mayores naturalmente requieren mas servicios, se usa poblacion 60+ como exposicion:

```text
P_m = poblacion de 60 anos y mas
```

Modelo:

```text
A_m ~ NegBin(mu_m, phi)
log(mu_m) = alpha + log(P_m) + u_m
u_m ~ Normal(0, sigma_u)
```

Donde:

- `A_m`: alojamientos observados.
- `mu_m`: alojamientos esperados.
- `log(P_m)`: offset poblacional.
- `alpha`: tasa promedio general.
- `u_m`: ajuste de cobertura propia de cada alcaldia.
- `phi`: sobredispersion.

La forma equivalente es:

```text
mu_m = exp(alpha + u_m) * P_m
```

Esto compara tasas, no conteos brutos.

Despues se calculan indicadores estructurales:

```text
alojamientos_por_10k = alojamientos / poblacion_60_mas * 10000
capacidad_por_10k = capacidad_total / poblacion_60_mas * 10000
usuarios_por_10k = usuarios_residentes / poblacion_60_mas * 10000
camas_por_usuario = camas_total / usuarios_residentes
ocupacion = usuarios_residentes / capacidad_total
```

Con eso se obtiene:

- `caas_score`
- `probabilidad_deficit_caas`
- `probabilidad_cobertura_esperada_caas`
- `probabilidad_cobertura_alta_caas`

Salida CAAS:

```text
Data/modelo_caas/finales/caas_indice_alcaldia.csv
```

## 6. Integracion final de servicios

Primero se construye un score DENUE:

```text
denue_score =
0.45 * probabilidad_expansion
+ 0.25 * probabilidad_estabilidad
+ 0.20 * crecimiento_normalizado
+ 0.10 * confianza_clasificacion
```

Donde:

```text
crecimiento_normalizado = percentil del crecimiento_mediano dentro de cada horizonte
```

Luego se combina con CAAS:

```text
servicios_score =
0.55 * denue_score
+ 0.45 * caas_score
```

Las probabilidades finales se calculan asi:

```text
probabilidad_expansion_servicios =
0.60 * probabilidad_expansion_denue
+ 0.40 * probabilidad_cobertura_alta_caas
```

```text
probabilidad_deficit_servicios =
0.60 * probabilidad_contraccion_denue
+ 0.40 * probabilidad_deficit_caas
```

```text
probabilidad_estabilidad_servicios =
1 - probabilidad_expansion_servicios - probabilidad_deficit_servicios
```

Si por redondeo alguna probabilidad queda fuera de rango, se recorta y se normaliza para que las tres sumen 1.

La clasificacion final por probabilidad es:

```text
argmax(expansion, estabilidad, deficit)
```

La clasificacion por score es:

```text
servicios_score >= 0.67 -> servicios_fuertes
0.33 a 0.67             -> servicios_medios
< 0.33                  -> rezago_servicios
```

## 7. Resultado final

Archivo final:

```text
Data/modelo_servicios/finales/servicios_indice_alcaldia_horizonte.csv
```

Columnas principales:

- `cvegeo_mun`
- `municipio`
- `horizonte_anios`
- `anio_objetivo`
- `servicios_score`
- `probabilidad_expansion_servicios`
- `probabilidad_estabilidad_servicios`
- `probabilidad_deficit_servicios`
- `clasificacion_servicios_score`
- `clasificacion_servicios_prob`
- `confianza_servicios`
- `lectura_demanda`
- `denue_score`
- `caas_score`

La columna recomendada para mapa/ranking es:

```text
servicios_score
```

La columna recomendada para explicar la historia en el dashboard es:

```text
lectura_demanda
```

## 8. Que cuenta el modelo sobre demanda

El modelo no mide demanda directamente como personas solicitando un servicio. Lo que mide es presion potencial de demanda a partir de oferta y capacidad:

- Si DENUE crece y CAAS esta fuerte, hay expansion con buena base.
- Si DENUE crece pero CAAS marca deficit, hay demanda potencial tensionada.
- Si DENUE no crece y CAAS es bajo, puede haber rezago de servicios.
- Si ambos son medios, se recomienda monitoreo.

Por eso `servicios_score` no debe leerse solo como "hay muchos servicios", sino como:

```text
Que tan preparada parece estar la alcaldia para responder a la demanda de servicios de adultos mayores?
```

## 9. Preguntas y respuestas

### Por que no usamos solo DENUE?

Porque DENUE cuenta establecimientos, pero no mide capacidad formal. Una alcaldia puede tener muchos registros pequenos y poca capacidad real.

### Por que no usamos solo CAAS?

Porque CAAS mide estructura actual, pero no da una tendencia temporal reciente como DENUE.

### Por que DENUE pesa 55% y CAAS 45%?

Porque el resultado final tiene horizontes 2027, 2029 y 2031. DENUE aporta la parte dinamica por horizonte. CAAS pesa casi la mitad porque representa capacidad formal real.

### Por que se usa una binomial negativa?

Porque trabajamos con conteos y hay sobredispersion. En servicios reales la variabilidad entre alcaldias es mayor que la que permitiria una Poisson simple.

### Que significa que el modelo sea bayesiano?

Significa que no entrega solo un numero, sino una distribucion de valores posibles. De ahi salen probabilidades, intervalos y niveles de confianza.

### Que significa que sea jerarquico?

Significa que las alcaldias y los tipos SCIAN comparten informacion. Esto evita que una alcaldia con pocos datos genere resultados extremos por ruido.

### Por que se usa poblacion 60+ en CAAS?

Porque es la poblacion expuesta al servicio. Asi no comparamos conteos brutos entre alcaldias grandes y pequenas.

### Que significa `probabilidad_deficit_servicios`?

Es la probabilidad combinada de que la oferta no este alcanzando una cobertura suficiente, considerando contraccion DENUE y deficit CAAS.

### Que significa `probabilidad_expansion_servicios`?

Es la probabilidad combinada de expansion de oferta, considerando crecimiento DENUE y cobertura alta CAAS.

### Que significa `lectura_demanda`?

Es una etiqueta interpretativa para el dashboard. Resume si la alcaldia parece estar en expansion, monitoreo o tension por capacidad.

### Se pueden comparar estos resultados con poblacion y economia?

Si. El resultado final ya esta en escala 0 a 1 mediante `servicios_score`, y tiene probabilidades y confianza asociadas.

### Cual es la limitacion principal?

DENUE tiene pocos cortes temporales y CAAS es principalmente estructural. Por eso el resultado debe interpretarse como evidencia probabilistica, no como certeza absoluta.

### Que archivo se debe usar para el dashboard?

```text
Data/modelo_servicios/finales/servicios_indice_alcaldia_horizonte.csv
```

