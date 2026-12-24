import type {
  GeographicZone,
  ZoneForecast,
} from '../../types/geography'
import type { Metadata } from '../../services/apiV1'
import { getForecastForHorizon } from '../../utils/forecasts'

type MunicipalityInfoPanelProps = {
  error: string | null
  forecasts: ZoneForecast[]
  loading: boolean
  selectedHorizon: number
  selectedZone: GeographicZone | null
  productionSources: Metadata['fuentes_principales']
}

const priorityMessages = {
  high: 'Prioridad territorial de atención alta',
  medium: 'Prioridad territorial de atención media',
  low: 'Prioridad territorial de atención baja',
}

const denueServiceClasses = [
  {
    codes: '623111 / 623112',
    name: 'Residencias con cuidados de enfermería para personas convalecientes, en rehabilitación, incurables o terminales',
    sectors: 'sector privado y público',
  },
  {
    codes: '623311 / 623312',
    name: 'Asilos y otras residencias para el cuidado de personas adultas mayores',
    sectors: 'sector privado y público',
  },
  {
    codes: '624121 / 624122',
    name: 'Centros de atención y cuidado diurno para personas adultas mayores y personas con discapacidad',
    sectors: 'sector privado y público',
  },
]

function formatNumber(value: number) {
  return new Intl.NumberFormat('es-MX', {
    maximumFractionDigits: 1,
  }).format(value)
}

function formatWholeNumber(value: number) {
  return new Intl.NumberFormat('es-MX', {
    maximumFractionDigits: 0,
  }).format(Math.floor(value))
}

function formatPriorityIndex(value: number) {
  return `${Math.round(value)} / 100`
}

function formatPriorityRange(value: number) {
  return Math.round(value).toString()
}

function formatYears(value: number) {
  return value === 1 ? '1 año' : `${value} años`
}

function getVisibleIndicators(forecast?: ZoneForecast) {
  if (!forecast) {
    return []
  }

  const preferredIndicatorKeys = [
    'poblacion_60plus',
    'necesidad_total',
    'necesidad',
    'oferta',
    'capacidad',
    'capacidad_caas',
    'economia',
  ]
  const preferredIndicators = preferredIndicatorKeys
    .map((key) => [key, forecast.indicators[key]] as const)
    .filter((entry): entry is readonly [string, NonNullable<typeof entry[1]>] =>
      Boolean(entry[1]),
    )

  if (preferredIndicators.length > 0) {
    return preferredIndicators
  }

  return Object.entries(forecast.indicators).slice(0, 6)
}

function getSourceRows(
  selectedZone: GeographicZone,
  forecast: ZoneForecast,
  productionSources: Metadata['fuentes_principales'],
) {
  if (selectedZone.zone_type === 'municipality') {
    return [
      ...productionSources.map((source) => ({
        name: source.fuente,
        detail:
          source.fuente === 'DENUE'
            ? 'Años/referencia: 2019, 2022, 2024 y 2026'
            : `Año/referencia: ${source.anio_referencia}`,
      })),
      {
        name: 'INEGI Marco Geoestadístico',
        detail: 'Geometrías de alcaldías y AGEB usadas para el trazado del mapa.',
      },
    ]
  }

  const hasAgebNeed = Boolean(forecast.indicators.necesidad)
  return [
    {
      name: 'INEGI Censo 2020',
      detail: hasAgebNeed
        ? 'Personas con necesidades identificadas para la AGEB seleccionada.'
        : 'No hay variable de necesidad disponible para esta AGEB.',
    },
    {
      name: 'INEGI Marco Geoestadístico',
      detail: 'Polígono oficial de la AGEB seleccionada usado para el mapa.',
    },
  ]
}

function MunicipalityInfoPanel({
  error,
  forecasts,
  loading,
  selectedHorizon,
  selectedZone,
  productionSources,
}: MunicipalityInfoPanelProps) {
  const sortedForecasts = [...forecasts].sort(
    (first, second) => first.horizon_years - second.horizon_years,
  )
  const mainForecast = getForecastForHorizon(sortedForecasts, selectedHorizon)
  const isAgeb = selectedZone?.zone_type === 'ageb'
  const visibleIndicators = isAgeb ? [] : getVisibleIndicators(mainForecast)
  const sourceRows =
    selectedZone && mainForecast
      ? getSourceRows(selectedZone, mainForecast, productionSources)
      : []

  return (
    <aside className="info-panel" aria-label="Información de la zona seleccionada">
      {!selectedZone ? (
        <p className="info-panel__empty">Selecciona una zona en el mapa.</p>
      ) : (
        <>
          <h1>{selectedZone.name}</h1>

          {loading ? <p className="info-panel__empty">Cargando datos de producción...</p> : null}
          {error ? <p className="info-panel__error">{error}</p> : null}

          {!loading && !error && mainForecast ? (
            <>
              <section
                className={`decision-card decision-card--${mainForecast.opportunity_level}`}
              >
                {isAgeb ? (
                  <>
                    <strong>Población objetivo total</strong>
                    <b>{formatWholeNumber(mainForecast.predicted_value)} personas</b>
                  </>
                ) : (
                  <>
                    <strong>{priorityMessages[mainForecast.opportunity_level]}</strong>
                    <b>{formatPriorityIndex(mainForecast.opportunity_score)}</b>
                    <small>
                      Rango estimado: {formatPriorityRange(mainForecast.confidence_lower)}–
                      {formatPriorityRange(mainForecast.confidence_upper)}
                    </small>
                  </>
                )}
              </section>

              {isAgeb ? (
                <section className="info-section ageb-reference-note">
                  <div className="section-heading">
                    <h2>Limitaciones de lectura</h2>
                  </div>
                  <p>
                    Dato calculado con el último censo poblacional; no es una
                    proyección ni cambia con el horizonte seleccionado.
                  </p>
                  <p>
                    Esta información debe usarse como referencia territorial fina para
                    ubicar zonas dentro de la alcaldía. Sirve como base para futuro
                    desarrollo del análisis AGEB, no como estimación futura de demanda.
                  </p>
                </section>
              ) : null}

              {visibleIndicators.length > 0 ? (
                <section className="info-section">
                  <div className="section-heading">
                    <h2>Variables principales</h2>
                  </div>
                  <dl className="indicator-grid">
                    {visibleIndicators.map(([key, indicator]) => (
                      <div key={key}>
                        <dt>{indicator.label}</dt>
                        <dd>
                          {typeof indicator.value === 'number'
                            ? formatNumber(Math.floor(indicator.value))
                            : indicator.value}{' '}
                          {indicator.unit}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </section>
              ) : null}

              {!isAgeb ? (
                <section className="info-section">
                  <div className="section-heading">
                    <h2>Evolución de prioridad territorial</h2>
                  </div>
                  <div className="timeline-list">
                    {sortedForecasts.map((forecast) => (
                      <article
                        className={
                          forecast.horizon_years === selectedHorizon
                            ? 'timeline-item is-selected'
                            : 'timeline-item'
                        }
                        key={forecast.id}
                      >
                        <span>{formatYears(forecast.horizon_years)}</span>
                        <strong>{formatPriorityIndex(forecast.opportunity_score)}</strong>
                        <small>
                          {formatPriorityRange(forecast.confidence_lower)} -{' '}
                          {formatPriorityRange(forecast.confidence_upper)}
                        </small>
                      </article>
                    ))}
                  </div>
                </section>
              ) : null}

              <details className="details-panel">
                <summary>Ver fuentes utilizadas</summary>
                <dl>
                  {sourceRows.map((source) => (
                    <div key={`${source.name}-${source.detail}`}>
                      <dt>{source.name}</dt>
                      <dd>{source.detail}</dd>
                    </div>
                  ))}
                </dl>
              </details>

              {!isAgeb ? (
                <>
                  <details className="details-panel">
                    <summary>Servicios considerados</summary>
                    <dl>
                      <div>
                        <dt>Oferta general DENUE / SCIAN</dt>
                        <dd>
                          {denueServiceClasses.map((service) => (
                            <span className="service-class" key={service.codes}>
                              <strong>{service.codes}</strong> · {service.name} ({service.sectors})
                            </span>
                          ))}
                        </dd>
                      </div>
                      <div>
                        <dt>Alojamientos CAAS</dt>
                        <dd>
                          <span className="service-class">
                            <strong>Clase 02</strong> · Casa hogar para adultos mayores
                          </span>
                        </dd>
                      </div>
                    </dl>
                  </details>

                  <details className="details-panel">
                    <summary>Ver cómo se calculó</summary>
                    <dl>
                      <div>
                        <dt>Modelo</dt>
                        <dd>
                          Estima la prioridad territorial de atención combinando demanda
                          esperada, oferta disponible, capacidad relativa y contexto local.
                        </dd>
                      </div>
                      <div>
                        <dt>Intervalos probabilísticos</dt>
                        <dd>
                          Se obtienen simulando escenarios plausibles de demanda y oferta;
                          el rango muestra dónde cae el resultado final con mayor probabilidad.
                        </dd>
                      </div>
                    </dl>
                  </details>

                  <details className="details-panel">
                    <summary>Momentos históricos principales</summary>
                    <dl>
                      <div>
                        <dt>2026</dt>
                        <dd>Referencia más reciente para la oferta de servicios.</dd>
                      </div>
                      <div>
                        <dt>2024</dt>
                        <dd>Corte histórico intermedio para observar cambios recientes.</dd>
                      </div>
                      <div>
                        <dt>2022</dt>
                        <dd>Corte posterior a pandemia para comparar recuperación o ajuste territorial.</dd>
                      </div>
                      <div>
                        <dt>2019</dt>
                        <dd>Línea base previa a pandemia para contraste histórico.</dd>
                      </div>
                    </dl>
                  </details>
                </>
              ) : null}
            </>
          ) : null}

          {!loading && !error && !mainForecast ? (
            <p className="info-panel__empty">
              Esta zona aún no tiene datos de producción cargados.
            </p>
          ) : null}
        </>
      )}
    </aside>
  )
}

export default MunicipalityInfoPanel
