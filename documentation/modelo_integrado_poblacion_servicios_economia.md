# Documentacion final: modelo integrado de demanda territorial

Este documento resume como se combinan los tres componentes del proyecto:

- Poblacion / demanda
- Servicios / oferta y capacidad
- Economia / entorno territorial

El objetivo final es producir un `score_final` por alcaldia y anio proyectado, listo para usarse en el dashboard web como ranking, mapa o semaforo territorial.

## 1. Explicacion simple

El modelo final responde:

```text
En que alcaldias conviene priorizar servicios para personas adultas mayores?
```

Para eso junta tres preguntas:

1. Poblacion: donde habra mas personas con posible necesidad de cuidado?
2. Servicios: donde existe o crece la oferta de servicios, y donde puede haber deficit?
3. Economia: donde hay un entorno economico mas favorable para sostener o ampliar servicios?

Cada area se transforma a un score entre 0 y 1. Luego se combinan asi:

```text
score_final = 0.50 * poblacion_score
            + 0.30 * servicios_score
            + 0.20 * economia_score
```

Interpretacion:

- Cercano a `1`: mayor prioridad / oportunidad territorial.
- Cercano a `0`: menor prioridad relativa.
- No representa una cantidad de personas ni una probabilidad pura; es un indice comparativo.

## 2. Datos finales utilizados

### Poblacion

Archivo principal:

```text
Data/modelo_poblacion/finales/poblacion_indicadores_servicio_alcaldia.csv
```

Variables relevantes:

- `alcaldia`
- `cve_alcaldia`
- `anio`
- `servicio`
- `necesidad_central`
- `cambio_pct_vs_2026`
- `personas_unmet_care`

El modelo poblacional estima demanda potencial para tres modalidades:

- `RESIDENCIAL`
- `PERSONAL_ENFERMERIA`
- `DIA_COMUNITARIO`

### Servicios

Archivo principal:

```text
Data/modelo_servicios/finales/servicios_indice_alcaldia_horizonte.csv
```

Variables relevantes:

- `cvegeo_mun`
- `municipio`
- `anio_objetivo`
- `servicios_score`
- `probabilidad_expansion_servicios`
- `probabilidad_estabilidad_servicios`
- `probabilidad_deficit_servicios`
- `lectura_demanda`

Este componente integra DENUE y CAAS:

```text
servicios_score = 0.55 * denue_score + 0.45 * caas_score
```

DENUE aporta dinamica de establecimientos. CAAS aporta capacidad formal y presion de cobertura.

### Economia

Archivo principal:

```text
Data/modelo_economia/finales/tendencias_territoriales_economia_adultos_mayores.csv
```

Variables relevantes:

- `cvegeo_mun`
- `municipio`
- `probabilidad_aumento`
- `probabilidad_cambio_alto`
- `cambio_estimado`
- `intervalo_95_bajo`
- `intervalo_95_alto`
- `tendencia_territorial`
- `categoria_prioridad`

Economia no se proyecta por anio. Se usa como escalar fijo por alcaldia para todos los horizontes, porque solo hay dos cortes comparables: 2019 y 2024.

## 3. Modelo poblacional

### Funcionamiento simple

El modelo de poblacion estima cuantas personas adultas mayores podrian necesitar servicios de cuidado. No mide oferta; mide demanda potencial.

Primero proyecta poblacion adulta mayor por alcaldia y anio. Luego combina esa poblacion con tasas de necesidad funcional y probabilidades de insuficiencia de cuidados. Finalmente reparte la demanda en tres modalidades de servicio.

### Definicion matematica resumida

Para cada alcaldia `m`, anio `t` y servicio `s`, se obtiene una necesidad central:

```text
N_mts = Poblacion_60plus_mt * tasa_necesidad_mt * tasa_servicio_s
```

Despues se construyen percentiles relativos entre alcaldias:

```text
pct_necesidad_mts = percentil(N_mts)
pct_crecimiento_mts = percentil(cambio_pct_vs_2026_mts)
pct_unmet_mts = percentil(personas_unmet_care_mts)
```

El score poblacional por servicio es:

```text
poblacion_score_servicio_mts =
    0.50 * pct_necesidad_mts
  + 0.30 * pct_crecimiento_mts
  + 0.20 * pct_unmet_mts
```

Como el dashboard final necesita una sola lectura por alcaldia y anio, se promedia sobre los servicios:

```text
poblacion_score_mt = promedio_s(poblacion_score_servicio_mts)
```

### Interpretacion

Un `poblacion_score` alto significa que la alcaldia combina mayor volumen de necesidad, mayor crecimiento esperado o mayor presion por cuidados insuficientes.

No significa que ya existan servicios suficientes.

## 4. Modelo de servicios

### Funcionamiento simple

El componente de servicios mide la oferta y la presion de cobertura.

Usa dos fuentes:

- DENUE: establecimientos relacionados con cuidados, salud, asistencia y servicios para adultos mayores.
- CAAS: infraestructura formal de atencion y capacidad reportada.

### DENUE

DENUE observa conteos de establecimientos por alcaldia y anio. Para evitar interpretar falsamente cambios administrativos como aperturas o cierres, se construyo una identidad longitudinal mas robusta que el `ID` original, considerando nombre, ubicacion, razon social, SCIAN y coordenadas.

El modelo principal trabaja con conteos. Como los conteos pueden variar mas que lo esperado bajo una Poisson simple, se usa una binomial negativa:

```text
Y_mt ~ NegBin(mu_mt, alpha)
```

Donde:

- `Y_mt`: numero de establecimientos observados en alcaldia `m` y anio `t`.
- `mu_mt`: conteo esperado.
- `alpha`: sobredispersion; permite que la varianza sea mayor que la media.

La media se modela con una liga logaritmica:

```text
log(mu_mt) = beta_0 + beta_t * tiempo_t + u_m
```

Donde:

- `beta_0`: nivel base.
- `beta_t`: tendencia temporal.
- `u_m`: efecto propio de cada alcaldia.

Esto permite proyectar la oferta esperada y derivar probabilidades de expansion, estabilidad o deficit relativo.

### CAAS

CAAS no se usa para contar establecimientos nuevos, sino para medir capacidad formal y presion de cobertura.

De forma simplificada, compara capacidad disponible contra demanda potencial:

```text
presion_mt = demanda_mt / capacidad_mt
```

Luego transforma esa presion en un score:

```text
caas_score_mt = f(cobertura_mt, presion_mt, calidad_dato_mt)
```

Un score CAAS alto indica mejor capacidad relativa o menor presion de cobertura.

### Integracion DENUE + CAAS

El resultado final de servicios es:

```text
servicios_score_mt =
    0.55 * denue_score_mt
  + 0.45 * caas_score_mt
```

Interpretacion:

- `servicios_score` alto: mejor posicion relativa de oferta/capacidad.
- `probabilidad_expansion_servicios` alta: DENUE sugiere crecimiento de oferta.
- `probabilidad_deficit_servicios` alta: hay senal de presion o insuficiencia.
- `lectura_demanda`: texto ya listo para el dashboard.

## 5. Modelo economico

### Funcionamiento simple

El modelo economico no predice cada anio. Funciona como una senal territorial fija que dice si una alcaldia tiene un entorno economico mas o menos favorable para sostener servicios.

Usa Censos Economicos 2019 y 2024 en ramas relacionadas con servicios para personas adultas mayores.

### Definicion matematica resumida

Primero se calcula un indice de cambio economico a partir de variables como unidades economicas, ingresos, produccion, personal, remuneraciones y utilidad:

```text
indice_cambio_m = promedio(z(cambio_1), z(cambio_2), ..., z(cambio_k))
```

Luego se ajusta un modelo bayesiano robusto:

```text
indice_cambio_m ~ StudentT(mu_m, sigma, nu)
mu_m = X_m beta
```

Donde:

- `m`: alcaldia.
- `X_m`: variables base de 2019, como unidades economicas, ingresos y personal.
- `beta`: pesos aprendidos por el modelo.
- `sigma`: variabilidad residual.
- `nu`: grados de libertad de la t de Student.

Se usa t de Student porque resiste mejor valores extremos que una normal. Esto importa porque con solo 16 alcaldias, una observacion rara podria distorsionar mucho el resultado.

La salida principal para el modelo final es:

```text
economia_score_m = probabilidad_aumento_m
```

### Interpretacion

Un `economia_score` alto significa que el entorno economico observado entre 2019 y 2024 fue relativamente favorable.

Debe interpretarse como condicion territorial, no como pronostico anual.

## 6. Integracion final

La integracion final junta los tres componentes por alcaldia y anio:

```text
score_final_mt =
    0.50 * poblacion_score_mt
  + 0.30 * servicios_score_mt
  + 0.20 * economia_score_m
```

Los pesos reflejan la logica del proyecto:

- Poblacion pesa mas porque representa la demanda potencial.
- Servicios pesa segundo porque indica si existe oferta/capacidad.
- Economia pesa menos porque solo ajusta el contexto territorial.

### Clasificacion

El score se clasifica asi:

```text
score_final >= 0.67 -> alta_prioridad
score_final >= 0.33 -> prioridad_media
score_final <  0.33 -> prioridad_baja
```

## 7. Resultados finales

Archivo municipal:

```text
Data/modelo_final/finales/score_final_alcaldia_anio.csv
```

Archivo AGEB:

```text
Data/modelo_final/finales/score_final_ageb_anio.csv
```

Resumen:

| nivel | filas | horizontes |
|---|---:|---|
| Alcaldia | 48 | 2027, 2029, 2031 |
| AGEB | 7299 | 2027, 2029, 2031 |

Promedios municipales:

| anio | score_final | poblacion | servicios | economia |
|---:|---:|---:|---:|---:|
| 2027 | 0.495 | 0.531 | 0.468 | 0.444 |
| 2029 | 0.502 | 0.531 | 0.493 | 0.444 |
| 2031 | 0.507 | 0.531 | 0.509 | 0.444 |

Mayores scores municipales en 2031:

| lugar | alcaldia | score_final |
|---:|---|---:|
| 1 | Iztapalapa | 0.734 |
| 2 | Gustavo A. Madero | 0.695 |
| 3 | Alvaro Obregon | 0.641 |
| 4 | Tlalpan | 0.636 |
| 5 | Coyoacan | 0.616 |

Menores scores municipales en 2031:

| lugar | alcaldia | score_final |
|---:|---|---:|
| 1 | Milpa Alta | 0.289 |
| 2 | Miguel Hidalgo | 0.316 |
| 3 | Cuauhtemoc | 0.391 |
| 4 | Xochimilco | 0.393 |
| 5 | Cuajimalpa de Morelos | 0.430 |

## 8. Como interpretarlo en el dashboard

### Mapa de alcaldias

Usar:

```text
score_final_alcaldia_anio.csv
```

Campos recomendados:

- `municipio`
- `anio`
- `score_final`
- `clasificacion_final`
- `poblacion_score`
- `servicios_score`
- `economia_score`
- `lectura_demanda`
- `certeza_geografica`

Lectura sugerida:

```text
Esta alcaldia tiene prioridad alta/media/baja por la combinacion de demanda poblacional,
oferta de servicios y entorno economico.
```

### Ranking

Ordenar por:

```text
score_final desc
```

El ranking debe cambiar al seleccionar `2027`, `2029` o `2031`.

### Tarjetas o tooltips

Mostrar los tres componentes para explicar el resultado:

```text
Score final: 0.734
Poblacion: 0.869
Servicios: 0.470
Economia: 0.794
Clasificacion: alta prioridad
```

Esto evita que el usuario piense que el score sale de una sola fuente.

### Semaforo

Recomendacion:

- Alta prioridad: rojo o magenta.
- Prioridad media: amarillo/naranja.
- Prioridad baja: verde/azul.

No usar el color como sinonimo de "bueno" o "malo". Una prioridad alta significa mayor necesidad de atencion o decision, no necesariamente peor desempeno.

## 9. Uso de AGEB

La salida AGEB existe en:

```text
Data/modelo_final/finales/score_final_ageb_anio.csv
```

Pero debe mostrarse con advertencia.

La parte poblacional si viene territorializada a AGEB desde:

```text
Data/modelo_poblacion/etapa_j_1/territorializacion_ageb_servicio_anio.csv
```

Servicios y economia no estan modelados directamente a AGEB. Se heredan desde la alcaldia correspondiente.

Por eso:

- AGEB sirve para visualizar concentraciones territoriales dentro de alcaldias.
- No debe venderse como prediccion fina completa.
- Debe mostrarse `certeza_geografica`.
- En tooltip conviene incluir `nota_metodologica`.

Texto sugerido para dashboard:

```text
La estimacion AGEB desagrega la demanda poblacional disponible, pero servicios y economia
se asignan desde la alcaldia. Use esta capa como orientacion territorial, no como medicion
directa de oferta o economia a nivel AGEB.
```

## 10. Columnas principales del archivo final municipal

| columna | significado |
|---|---|
| `nivel_geografico` | Nivel de la fila: alcaldia |
| `cvegeo_mun` | Codigo geoestadistico municipal/alcaldia |
| `municipio` | Nombre de alcaldia |
| `anio` | Horizonte proyectado |
| `score_final` | Indice final integrado |
| `clasificacion_final` | Alta, media o baja prioridad |
| `poblacion_score` | Demanda potencial relativa |
| `servicios_score` | Oferta/capacidad relativa DENUE+CAAS |
| `economia_score` | Entorno economico relativo |
| `probabilidad_expansion_servicios` | Senal de expansion de servicios |
| `probabilidad_deficit_servicios` | Senal de deficit o presion |
| `lectura_demanda` | Interpretacion textual para UI |
| `probabilidad_aumento` | Probabilidad economica de aumento |
| `tendencia_territorial` | Lectura del modelo economico |
| `certeza_geografica` | Calidad geografica del dato |
| `nota_metodologica` | Advertencia interpretativa |

## 11. Que se puede afirmar

Si una alcaldia tiene score alto, se puede decir:

```text
El modelo la identifica como territorio prioritario porque combina alta demanda potencial,
condiciones de servicios relevantes y una senal economica que modifica la factibilidad.
```

Si una alcaldia tiene poblacion alta pero servicios bajos:

```text
Hay demanda potencial fuerte, pero la oferta/capacidad podria no estar acompanando.
```

Si servicios es alto pero poblacion baja:

```text
Existe oferta o capacidad relativa, pero la demanda proyectada no la coloca entre las prioridades principales.
```

Si economia es alta:

```text
El contexto economico observado favorece la sostenibilidad o expansion, pero no sustituye la demanda.
```

## 12. Limitaciones

1. El score es relativo: compara alcaldias entre si, no mide una verdad absoluta.
2. Economia se usa fija para todos los anios porque no hay suficientes cortes temporales.
3. CAAS y DENUE no necesariamente capturan toda la oferta informal o comunitaria.
4. Las AGEB tienen menor certeza porque servicios y economia se heredan desde alcaldia.
5. Algunas tasas poblacionales provienen de encuestas y se transportan territorialmente; por eso conviene mostrar resultados como estimaciones.

## 13. Respuesta corta para exposicion

El modelo final combina demanda, oferta y entorno economico. Primero estima donde crecera la necesidad de servicios para personas adultas mayores. Despues mide si la oferta observada en DENUE y la capacidad CAAS parecen suficientes o tensionadas. Finalmente incorpora una senal economica robusta basada en Censos Economicos 2019-2024. Todo se normaliza en scores de 0 a 1 y se integra con pesos 50% poblacion, 30% servicios y 20% economia. El resultado es un ranking territorial por alcaldia y anio, con una capa AGEB auxiliar para visualizacion fina, marcada con menor certeza cuando corresponde.

