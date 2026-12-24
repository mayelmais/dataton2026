# Modelo final interpretable v2

Estado: `final_interpretable_v2`.

Esta version sustituye la lectura antigua de "probabilidad final" por una prioridad territorial interpretable. La version anterior se conserva como legado en `Data/modelo_final/finales/score_final_alcaldia_anio.csv`.

## Lectura correcta

El porcentaje ya no debe leerse como "la alcaldia crecera X%". El resultado principal es:

```text
prioridad territorial = score 0-100
```

El score resume cuatro bloques:

```text
prioridad = 0.40 demanda + 0.25 brecha_oferta + 0.25 brecha_capacidad + 0.10 economia
```

- `demanda`: personas mayores con necesidad y crecimiento frente a 2026.
- `brecha_oferta`: demanda por servicio DENUE y bajo crecimiento esperado de oferta.
- `brecha_capacidad`: baja cobertura CAAS relativa a la poblacion con necesidad.
- `economia`: entorno economico territorial; no es proyeccion anual.

## Variables que se muestran en el dashboard

1. **Score**: prioridad territorial 0-100 y rango de referencia.
2. **Demanda**: poblacion 60+, personas con necesidad y crecimiento contra 2026.
3. **Oferta**: servicios DENUE observados/esperados y rango de cambio probable.
4. **Capacidad**: servicios o alojamientos por cada 1,000 personas con necesidad.
5. **Economia**: entorno alto, medio o bajo.
6. **Resultado**: frase automatica de interpretacion.

## Promedios por horizonte

| año | prioridad | demanda promedio | oferta promedio | servicios por 1,000 |
|---:|---:|---:|---:|---:|
| 2027 | 44.8 | 19,852 | 15.9 | 0.92 |
| 2029 | 50.3 | 21,260 | 16.4 | 0.89 |
| 2031 | 54.0 | 22,703 | 17.1 | 0.87 |

## Ranking 2031

| lugar | alcaldía | prioridad | demanda | servicios esperados |
|---:|---|---:|---:|---:|
| 1 | Iztapalapa | 81.9 | 68,719 | 43.0 |
| 2 | Gustavo A. Madero | 78.9 | 59,660 | 29.3 |
| 3 | Iztacalco | 71.9 | 18,167 | 7.7 |
| 4 | Azcapotzalco | 71.5 | 22,059 | 7.4 |
| 5 | Venustiano Carranza | 67.7 | 17,710 | 12.3 |

## Confianza e incertidumbre

La incertidumbre se muestra como rangos:

- Demanda: usa `demanda_servicios_low` y `demanda_servicios_high`.
- Oferta: usa el intervalo 95% del modelo binomial negativa DENUE.
- Capacidad: usa el rango CAAS de cobertura relativa.
- Score: se reporta como `prioridad_puntos_low` a `prioridad_puntos_high`.

## Recomendacion para exposicion

Decir:

```text
El modelo no predice que la alcaldia crecera X%. El modelo calcula una prioridad territorial.
Esa prioridad combina cuantas personas podrian necesitar servicios, cuantos servicios se esperan,
que tanta capacidad formal existe y si el entorno economico ayuda a sostener la expansion.
```
