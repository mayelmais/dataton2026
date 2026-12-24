import { useEffect, useMemo, useState } from 'react'
import GeographicMap from '../components/map/GeographicMap'
import MunicipalityComparison from '../components/panels/MunicipalityComparison'
import MunicipalityExplorer from '../components/panels/MunicipalityExplorer'
import MunicipalityInfoPanel from '../components/panels/MunicipalityInfoPanel'
import type {
  ForecastIndicator,
  GeographicZone,
  ZoneForecast,
  ZonesResponse,
} from '../types/geography'
import {
  getAgebs,
  getAlcaldia,
  getMetadata,
  type AgebRecord,
  type AlcaldiaServicioAnio,
  type Metadata,
  type ServiceId,
} from '../services/apiV1'
import { groupForecastsByZone } from '../utils/forecasts'
import requestJson from '../utils/http'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? '/api'

const GEOGRAPHY_SOURCE = 'inegi_mg_2025_cdmx'
type MapMode = 'municipality' | 'ageb'
const HORIZONS = [1, 3, 5]
const BASE_YEAR = 2026
const SELECTED_SERVICE: ServiceId = 'RESIDENCIAL'

function levelFromPercentile(value: number | null | undefined): ZoneForecast['opportunity_level'] {
  if (value === null || value === undefined) {
    return 'low'
  }
  if (value >= 0.67) {
    return 'high'
  }
  if (value >= 0.33) {
    return 'medium'
  }
  return 'low'
}

function levelFromPriorityCategory(value: string | number | boolean | null | undefined) {
  if (value === 'prioridad_alta') {
    return 'high'
  }
  if (value === 'prioridad_media') {
    return 'medium'
  }
  if (value === 'prioridad_baja') {
    return 'low'
  }
  return null
}

function trendFromProduction(value: string | null | undefined): ZoneForecast['trend_direction'] {
  if (value === 'AUMENTO') {
    return 'increase'
  }
  if (value === 'DISMINUCION') {
    return 'decrease'
  }
  return 'stable'
}

function numberOrZero(value: number | null | undefined) {
  return value ?? 0
}

function numericField(record: AlcaldiaServicioAnio, key: string) {
  const value = record[key]
  return typeof value === 'number' ? value : null
}

function textField(record: AlcaldiaServicioAnio, key: string) {
  const value = record[key]
  return typeof value === 'string' ? value : null
}

function formatSigned(value: number | null | undefined, maximumFractionDigits = 0) {
  if (value === null || value === undefined) {
    return 'sin dato'
  }
  return new Intl.NumberFormat('es-MX', {
    maximumFractionDigits,
    signDisplay: 'always',
  }).format(value)
}

function formatPlain(value: number | null | undefined, maximumFractionDigits = 0) {
  if (value === null || value === undefined) {
    return 'sin dato'
  }
  return new Intl.NumberFormat('es-MX', {
    maximumFractionDigits,
  }).format(value)
}

function productionMunicipalityForecastToZoneForecast(
  record: AlcaldiaServicioAnio,
  index: number,
): ZoneForecast {
  const priorityScore = numericField(record, 'prioridad_puntos')
  const score = priorityScore ?? numberOrZero(record.percentil_intensidad) * 100
  const level =
    levelFromPriorityCategory(record.prioridad_categoria) ??
    levelFromPercentile(record.percentil_intensidad)
  const horizonYears = record.anio - BASE_YEAR
  const olderAdultPopulation = numericField(record, 'poblacion_60plus')
  const peopleWithNeed = numericField(record, 'personas_con_necesidad')
  const needGrowth = numericField(record, 'crecimiento_necesidad_abs')
  const servicesLow = numericField(record, 'cambio_servicios_low_abs')
  const servicesHigh = numericField(record, 'cambio_servicios_high_abs')
  const expectedServices = numericField(record, 'conteo_esperado')
  const peoplePerService = numericField(record, 'demanda_por_servicio_esperado')
  const caasPerThousand = numericField(record, 'capacidad_caas_por_1000_personas_necesidad')
  const economyCategory = textField(record, 'economia_categoria_simple')
  const priorityMessage =
    level === 'high'
      ? 'Prioridad alta de intervención'
      : level === 'medium'
        ? 'Prioridad media; revisar con contexto local'
        : 'Prioridad baja relativa'

  return {
    id: Number(`${record.cve_alcaldia}${record.anio}${index}`),
    run_id: 'production-modelo-demanda-v1',
    zone_id: `municipality:${record.cve_alcaldia}`,
    zone_name: record.alcaldia,
    zone_type: 'municipality',
    parent_zone_id: null,
    parent_zone_name: null,
    horizon_years: horizonYears,
    target_year: record.anio,
    baseline_value:
      numberOrZero(peopleWithNeed ?? record.necesidad_central) -
      numberOrZero(needGrowth ?? record.cambio_abs_vs_2026),
    predicted_value: numberOrZero(peopleWithNeed ?? record.necesidad_central),
    absolute_change: numberOrZero(needGrowth ?? record.cambio_abs_vs_2026),
    percentage_change:
      numericField(record, 'crecimiento_necesidad_pct') ?? record.cambio_pct_vs_2026,
    trend_direction: trendFromProduction(record.estado_tendencia),
    trend_display: record.estado_tendencia ?? 'No disponible',
    growth_probability: record.percentil_intensidad ?? 0,
    growth_level: level,
    confidence_lower: numberOrZero(numericField(record, 'prioridad_puntos_low')),
    confidence_upper: numberOrZero(numericField(record, 'prioridad_puntos_high')),
    opportunity_score: score,
    opportunity_level: level,
    indicators: {
      poblacion_60plus: {
        label: 'Personas adultas mayores',
        value: formatPlain(olderAdultPopulation),
        unit: 'personas',
      },
      necesidad_total: {
        label: 'Personas con necesidad de cuidado',
        value: formatPlain(peopleWithNeed ?? record.necesidad_central),
        unit: 'personas',
      },
      necesidad: {
        label: 'Demanda esperada',
        value: `${formatSigned(needGrowth ?? record.cambio_abs_vs_2026)} personas mayores con posible necesidad de cuidado`,
        unit: '',
      },
      oferta: {
        label: 'Oferta esperada',
        value:
          servicesLow !== null || servicesHigh !== null
            ? `entre ${formatSigned(servicesLow)} y ${formatSigned(servicesHigh)} servicios adicionales`
            : expectedServices !== null
              ? `${formatPlain(expectedServices, 1)} servicios esperados`
              : 'sin dato',
        unit: '',
      },
      capacidad: {
        label: 'Servicios generales',
        value:
          peoplePerService !== null
            ? `1 servicio por cada ${formatPlain(peoplePerService)} personas con necesidad`
            : 'sin dato',
        unit: '',
      },
      capacidad_caas: {
        label: 'Capacidad CAAS',
        value:
          caasPerThousand !== null
            ? `${formatPlain(caasPerThousand, 2)} alojamientos por cada 1,000 personas`
            : 'sin dato',
        unit: '',
      },
      economia: {
        label: 'Entorno económico',
        value: economyCategory
          ? economyCategory.replace('entorno_', '').replace('_', ' ')
          : 'No disponible',
        unit: '',
      },
      resultado: {
        label: 'Resultado',
        value: priorityMessage,
        unit: '',
      },
    },
    drivers: [],
    summary:
      textField(record, 'resultado_interpretacion') ??
      `${record.alcaldia}: necesidad estimada de ${formatPlain(peopleWithNeed ?? record.necesidad_central)} personas para ${record.anio}.`,
    quality_flags: ['production_modelo_demanda_v1', record.servicio],
  }
}

function productionAgebForecastToZoneForecast(
  record: AgebRecord,
  zone: GeographicZone,
  index: number,
  averageTargetPopulation: number,
): ZoneForecast {
  const share = record.share_necesidad_dentro_alcaldia ?? 0
  const targetPopulation = record.P_60YMAS
  const targetPopulationValue = numberOrZero(targetPopulation)
  const lowThreshold = averageTargetPopulation * 0.85
  const highThreshold = averageTargetPopulation * 1.15
  const level =
    targetPopulation === null || record.mostrar_ageb_como_indeterminada
      ? 'low'
      : targetPopulation < lowThreshold
        ? 'low'
        : targetPopulation > highThreshold
          ? 'high'
          : 'medium'
  const score =
    averageTargetPopulation > 0
      ? Math.min(100, (targetPopulationValue / averageTargetPopulation) * 50)
      : 0
  const horizonYears = record.anio - BASE_YEAR
  const indicators: Record<string, ForecastIndicator> =
    record.necesidad_central === null
      ? {}
      : {
          necesidad: {
            label: 'Personas con necesidad estimada',
            value: Math.floor(record.necesidad_central),
            unit: 'personas',
          },
        }

  return {
    id: Number(`${record.cvegeo}${record.anio}${index}`.replace(/\D/g, '').slice(0, 12)),
    run_id: 'production-modelo-demanda-v1',
    zone_id: zone.zone_id,
    zone_name: zone.name,
    zone_type: 'ageb',
    parent_zone_id: zone.parent_id,
    parent_zone_name: zone.parent_name,
    horizon_years: horizonYears,
    target_year: record.anio,
    baseline_value: 0,
    predicted_value: targetPopulationValue,
    absolute_change: 0,
    percentage_change: null,
    trend_direction: 'stable',
    trend_display: 'Población objetivo',
    growth_probability: share,
    growth_level: level,
    confidence_lower: lowThreshold,
    confidence_upper: highThreshold,
    opportunity_score: score,
    opportunity_level: level,
    indicators,
    drivers: [],
    summary: record.tooltip_cobertura ?? `${zone.name}: localización territorial estimada para ${record.anio}.`,
    quality_flags: ['production_modelo_demanda_v1', record.servicio],
  }
}

function MainPage() {
  const [municipalityZones, setMunicipalityZones] = useState<GeographicZone[]>([])
  const [agebZones, setAgebZones] = useState<GeographicZone[]>([])
  const [agebForecasts, setAgebForecasts] = useState<ZoneForecast[]>([])
  const [mapMode, setMapMode] = useState<MapMode>('municipality')
  const [selectedHorizon, setSelectedHorizon] = useState(5)
  const [selectedMunicipality, setSelectedMunicipality] = useState<GeographicZone | null>(null)
  const [selectedZone, setSelectedZone] = useState<GeographicZone | null>(null)
  const selectedZoneId = selectedZone?.zone_id
  const [allForecasts, setAllForecasts] = useState<ZoneForecast[]>([])
  const [productionSources, setProductionSources] = useState<Metadata['fuentes_principales']>([])
  const [comparisonZoneIds, setComparisonZoneIds] = useState<string[]>([])
  const [isComparisonOpen, setIsComparisonOpen] = useState(false)
  const [showRankingMap, setShowRankingMap] = useState(false)
  const [municipalitiesLoading, setMunicipalitiesLoading] = useState(true)
  const [agebsLoading, setAgebsLoading] = useState(false)
  const [dashboardLoading, setDashboardLoading] = useState(true)
  const [zonesError, setZonesError] = useState<string | null>(null)
  const [dashboardError, setDashboardError] = useState<string | null>(null)
  const forecastGroups = useMemo(() => groupForecastsByZone(allForecasts), [allForecasts])
  const agebForecastGroups = useMemo(() => groupForecastsByZone(agebForecasts), [agebForecasts])
  const municipalityZoneIds = useMemo(
    () => new Set(municipalityZones.map((zone) => zone.zone_id)),
    [municipalityZones],
  )
  const municipalityForecastGroups = useMemo(
    () =>
      Object.fromEntries(
        Object.entries(forecastGroups).filter(([zoneId]) => municipalityZoneIds.has(zoneId)),
      ),
    [forecastGroups, municipalityZoneIds],
  )
  const visibleZones = mapMode === 'municipality' ? municipalityZones : agebZones
  const visibleForecastGroups =
    mapMode === 'municipality' ? municipalityForecastGroups : agebForecastGroups
  const zonesLoading = mapMode === 'municipality' ? municipalitiesLoading : agebsLoading
  const targetYear = BASE_YEAR + selectedHorizon
  const selectedForecasts = useMemo(() => {
    if (!selectedZoneId) {
      return []
    }

    if (selectedZone?.zone_type === 'ageb') {
      return agebForecastGroups[selectedZoneId] ?? []
    }

    return municipalityForecastGroups[selectedZoneId] ?? []
  }, [agebForecastGroups, municipalityForecastGroups, selectedZone, selectedZoneId])

  async function loadMunicipalityForecasts(
    zones: GeographicZone[],
    signal: AbortSignal,
  ) {
    const forecastPayloads = await Promise.all(
      zones.map((zone) => getAlcaldia(zone.official_code, undefined, SELECTED_SERVICE, signal)),
    )

    return forecastPayloads.flatMap((records) =>
      records
        .filter((record) => record.anio !== BASE_YEAR)
        .map(productionMunicipalityForecastToZoneForecast),
    )
  }

  useEffect(() => {
    const controller = new AbortController()

    async function loadZones() {
      try {
        setMunicipalitiesLoading(true)
        setZonesError(null)

        const params = new URLSearchParams({
          source: GEOGRAPHY_SOURCE,
          zone_type: 'municipality',
        })
        const payload = await requestJson<ZonesResponse>(
          `${API_BASE_URL}/zones/?${params.toString()}`,
          controller.signal,
        )
        setMunicipalityZones(payload.zones)
        setSelectedMunicipality((currentZone) => currentZone ?? payload.zones[0] ?? null)
        setSelectedZone((currentZone) => currentZone ?? payload.zones[0] ?? null)
      } catch (caughtError) {
        if (caughtError instanceof DOMException && caughtError.name === 'AbortError') {
          return
        }

        setZonesError(
          caughtError instanceof Error
            ? caughtError.message
            : 'No fue posible cargar las zonas geográficas.',
        )
      } finally {
        if (!controller.signal.aborted) {
          setMunicipalitiesLoading(false)
        }
      }
    }

    loadZones()

    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (mapMode !== 'ageb' || !selectedMunicipality) {
      return
    }

    const controller = new AbortController()
    const parentZone = selectedMunicipality

    async function loadAgebs() {
      try {
        setAgebsLoading(true)
        setZonesError(null)

        const params = new URLSearchParams({
          parent_id: parentZone.zone_id,
          source: GEOGRAPHY_SOURCE,
          zone_type: 'ageb',
        })
        const [zonesPayload, agebRecords] = await Promise.all([
          requestJson<ZonesResponse>(
            `${API_BASE_URL}/zones/?${params.toString()}`,
            controller.signal,
          ),
          getAgebs(parentZone.official_code, targetYear, SELECTED_SERVICE, controller.signal),
        ])
        const zonesByOfficialCode = new Map(
          zonesPayload.zones.map((zone) => [zone.official_code, zone]),
        )
        const agebTargetPopulations = agebRecords
          .map((record) => record.P_60YMAS)
          .filter((value): value is number => typeof value === 'number')
        const averageTargetPopulation =
          agebTargetPopulations.length > 0
            ? agebTargetPopulations.reduce((total, value) => total + value, 0) /
              agebTargetPopulations.length
            : 0
        const productionForecasts = agebRecords.flatMap((record, index) => {
          const zone = zonesByOfficialCode.get(record.cvegeo)
          return zone
            ? [
                productionAgebForecastToZoneForecast(
                  record,
                  zone,
                  index,
                  averageTargetPopulation,
                ),
              ]
            : []
        })
        setAgebZones(zonesPayload.zones)
        setAgebForecasts(productionForecasts)
        setSelectedZone((currentZone) => {
          if (
            currentZone?.zone_type === 'ageb' &&
            currentZone.parent_id === parentZone.zone_id
          ) {
            return currentZone
          }

          return zonesPayload.zones[0] ?? parentZone
        })
      } catch (caughtError) {
        if (caughtError instanceof DOMException && caughtError.name === 'AbortError') {
          return
        }

        setAgebZones([])
        setAgebForecasts([])
        setZonesError(
          caughtError instanceof Error
            ? caughtError.message
            : 'No fue posible cargar las AGEB de la alcaldía.',
        )
      } finally {
        if (!controller.signal.aborted) {
          setAgebsLoading(false)
        }
      }
    }

    loadAgebs()

    return () => controller.abort()
  }, [mapMode, selectedMunicipality, targetYear])

  useEffect(() => {
    const controller = new AbortController()

    async function loadDashboardData() {
      try {
        setDashboardLoading(true)
        setDashboardError(null)

        const [municipalityForecasts, metadata] = await Promise.all([
          loadMunicipalityForecasts(municipalityZones, controller.signal),
          getMetadata(controller.signal),
        ])
        setAllForecasts(municipalityForecasts)
        setProductionSources(metadata.fuentes_principales)
      } catch (caughtError) {
        if (caughtError instanceof DOMException && caughtError.name === 'AbortError') {
          return
        }

        setDashboardError(
          caughtError instanceof Error
            ? caughtError.message
            : 'No fue posible cargar el ranking municipal.',
        )
      } finally {
        if (!controller.signal.aborted) {
          setDashboardLoading(false)
        }
      }
    }

    loadDashboardData()

    return () => controller.abort()
  }, [municipalityZones])

  function toggleComparison(zoneId: string) {
    setComparisonZoneIds((currentZoneIds) => {
      if (currentZoneIds.includes(zoneId)) {
        return currentZoneIds.filter((currentZoneId) => currentZoneId !== zoneId)
      }

      if (currentZoneIds.length >= 5) {
        return currentZoneIds
      }

      return [...currentZoneIds, zoneId]
    })
  }

  function selectMunicipality(zone: GeographicZone) {
    setSelectedMunicipality(zone)
    setSelectedZone(zone)
    if (mapMode === 'ageb') {
      setAgebZones([])
    }
  }

  function selectMapZone(zone: GeographicZone) {
    if (zone.zone_type === 'municipality') {
      selectMunicipality(zone)
      return
    }

    setSelectedZone(zone)
  }

  function changeMapMode(nextMode: MapMode) {
    setMapMode(nextMode)
    if (nextMode === 'municipality') {
      setSelectedZone(selectedMunicipality)
    }
  }

  return (
    <main className="main-page">
      <header className="hero-panel">
        <div>
          <h1>Prioridad territorial de atención para personas adultas mayores</h1>
        </div>
        <div className="summary-strip summary-strip--simple" aria-label="Resumen general">
          <article>
            <span>Año objetivo</span>
            <strong>{targetYear}</strong>
          </article>
          <article>
            <span>Alcaldías</span>
            <strong>{municipalityZones.length}</strong>
          </article>
          <article>
            <span>AGEB de alcaldía</span>
            <strong>{mapMode === 'ageb' ? agebZones.length : '—'}</strong>
          </article>
        </div>
      </header>

      <div className="dashboard-layout">
        <aside className="control-column" aria-label="Controles principales">
          <section className="control-panel">
            <div className="section-heading">
              <h2>Horizonte</h2>
            </div>
            <div className="control-group">
              <div className="segmented-control" role="group" aria-label="Horizonte de proyección">
                {HORIZONS.map((horizon) => (
                  <button
                    className={selectedHorizon === horizon ? 'is-active' : ''}
                    key={horizon}
                    onClick={() => setSelectedHorizon(horizon)}
                    type="button"
                  >
                    {horizon === 1 ? '1 año' : `${horizon} años`}
                  </button>
                ))}
              </div>
            </div>
          </section>

          <MunicipalityExplorer
            forecastGroups={municipalityForecastGroups}
            onOpenComparison={() => setIsComparisonOpen(true)}
            onSelectZone={selectMunicipality}
            onToggleRankingMap={() => setShowRankingMap((currentValue) => !currentValue)}
            showRankingMap={showRankingMap}
            selectedHorizon={selectedHorizon}
            selectedZoneId={selectedZoneId}
            zones={municipalityZones}
          />
        </aside>

        <section className="map-column" aria-label="Visualización geoespacial">
          <section aria-label="Mapa territorial" className="map-frame">
            {mapMode === 'ageb' && selectedMunicipality ? (
              <div className="map-overlay map-overlay--title">
                <strong>AGEB de {selectedMunicipality.name}</strong>
              </div>
            ) : null}
            <div className="map-overlay map-overlay--mode">
              <div className="map-mode-toggle" role="group" aria-label="Cambiar nivel territorial">
                <button
                  className={mapMode === 'municipality' ? 'is-active' : ''}
                  onClick={() => changeMapMode('municipality')}
                  type="button"
                >
                  Alcaldías
                </button>
                <button
                  className={mapMode === 'ageb' ? 'is-active' : ''}
                  disabled={!selectedMunicipality}
                  onClick={() => changeMapMode('ageb')}
                  type="button"
                >
                  AGEB
                </button>
              </div>
            </div>
            <div className="map-overlay map-overlay--legend" aria-label="Leyenda del semáforo">
              <span><i className="legend-dot legend-dot--high" />Alto</span>
              <span><i className="legend-dot legend-dot--medium" />Medio</span>
              <span><i className="legend-dot legend-dot--low" />Bajo</span>
              <span><i className="legend-dot legend-dot--empty" />Sin datos</span>
            </div>
            {zonesLoading ? <p className="map-message">Trazando zonas geográficas…</p> : null}
            {zonesError ? <p className="map-message map-message--error">{zonesError}</p> : null}
            {!zonesLoading && !zonesError ? (
              <GeographicMap
                forecastGroups={visibleForecastGroups}
                onSelectZone={selectMapZone}
                selectedHorizon={selectedHorizon}
                selectedZoneId={selectedZone?.zone_id}
                showRankingLabels={mapMode === 'municipality' && showRankingMap}
                zones={visibleZones}
              />
            ) : null}
          </section>
        </section>

        <MunicipalityInfoPanel
          error={dashboardError}
          forecasts={selectedForecasts}
          loading={dashboardLoading}
          selectedHorizon={selectedHorizon}
          selectedZone={selectedZone}
          productionSources={productionSources}
        />
        {dashboardError ? <p className="global-error">{dashboardError}</p> : null}
      </div>
      {isComparisonOpen ? (
        <MunicipalityComparison
          comparisonZoneIds={comparisonZoneIds}
          forecastGroups={municipalityForecastGroups}
          onClose={() => setIsComparisonOpen(false)}
          onToggleComparison={toggleComparison}
          selectedHorizon={selectedHorizon}
          zones={municipalityZones}
        />
      ) : null}
    </main>
  )
}

export default MainPage
