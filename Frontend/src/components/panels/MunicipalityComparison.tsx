import { useState } from 'react'
import type { GeographicZone, ZoneForecast } from '../../types/geography'
import {
  getForecastForHorizon,
  getMainForecast,
  rankForecastGroups,
} from '../../utils/forecasts'

type MunicipalityComparisonProps = {
  comparisonZoneIds: string[]
  forecastGroups: Record<string, ZoneForecast[]>
  onClose: () => void
  onToggleComparison: (zoneId: string) => void
  selectedHorizon: number
  zones: GeographicZone[]
}

const levelLabels = {
  high: 'Alto',
  medium: 'Medio',
  low: 'Bajo',
}

const BASE_YEAR = 2026
const MAX_COMPARISON_ZONES = 5
const comparisonColumns = [
  { key: 'poblacion_60plus', header: 'Población adulta mayor' },
  { key: 'necesidad_total', header: 'Necesidad de cuidado' },
  { key: 'necesidad', header: 'Crecimiento esperado' },
  { key: 'oferta', header: 'Oferta' },
  { key: 'capacidad', header: 'Capacidad' },
  { key: 'capacidad_caas', header: 'CAAS' },
  { key: 'economia', header: 'Entorno económico' },
] as const

function normalize(value: string) {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
}

function formatNumber(value: number) {
  return new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1 }).format(value)
}

function formatInteger(value: number) {
  return Math.round(value).toString()
}

function formatIndicatorValue(indicator?: { value: number | string }) {
  if (!indicator) {
    return '—'
  }
  return typeof indicator.value === 'number'
    ? formatNumber(Math.floor(indicator.value))
    : indicator.value
}

function getIndicatorByKey(forecast: ZoneForecast, key: string) {
  return forecast.indicators[key]
}

function MunicipalityComparison({
  comparisonZoneIds,
  forecastGroups,
  onClose,
  onToggleComparison,
  selectedHorizon,
  zones,
}: MunicipalityComparisonProps) {
  const [comparisonQuery, setComparisonQuery] = useState('')
  const [isDropdownOpen, setIsDropdownOpen] = useState(false)
  const zonesById = new Map(zones.map((zone) => [zone.zone_id, zone]))
  const rankedOptions = rankForecastGroups(forecastGroups, selectedHorizon).flatMap((item) => {
    const zone = zonesById.get(item.mainForecast.zone_id)
    return zone ? [{ ...item, zone }] : []
  })
  const filteredOptions = rankedOptions.filter((item) =>
    !comparisonZoneIds.includes(item.zone.zone_id) &&
    normalize(item.zone.name).includes(normalize(comparisonQuery)),
  )
  const rows = comparisonZoneIds
    .map((zoneId) => {
      const zone = zonesById.get(zoneId)
      const forecasts = forecastGroups[zoneId] ?? []
      const mainForecast =
        getForecastForHorizon(forecasts, selectedHorizon) ?? getMainForecast(forecasts)
      return zone && mainForecast ? { mainForecast, zone } : null
    })
    .filter((row): row is NonNullable<typeof row> => Boolean(row))
  const targetYear = BASE_YEAR + selectedHorizon
  const canAddMore = comparisonZoneIds.length < MAX_COMPARISON_ZONES
  const selectedTags = comparisonZoneIds
    .map((zoneId) => zonesById.get(zoneId))
    .filter((zone): zone is GeographicZone => Boolean(zone))

  function addOption(zoneId: string) {
    if (!canAddMore) {
      return
    }

    onToggleComparison(zoneId)
    setComparisonQuery('')
    setIsDropdownOpen(false)
  }

  return (
    <div className="comparison-modal-backdrop" role="presentation">
      <section
        aria-label="Comparación entre alcaldías"
        aria-modal="true"
        className="comparison-modal"
        role="dialog"
      >
        <header className="comparison-modal__header">
          <div>
            <h2>Comparación de proyecciones para el año {targetYear}</h2>
          </div>
          <button onClick={onClose} type="button">Cerrar</button>
        </header>

        <section className="comparison-picker" aria-label="Agregar alcaldías a comparar">
          <div className="comparison-picker__heading">
            <h3>Agregar alcaldías</h3>
            <span>
              {comparisonZoneIds.length}/{MAX_COMPARISON_ZONES} seleccionadas
            </span>
          </div>
          <div
            className="comparison-search"
          >
            <div className="comparison-combobox">
              <input
                aria-expanded={isDropdownOpen}
                aria-controls="comparison-zone-dropdown"
                aria-label="Buscar alcaldía"
                disabled={!canAddMore}
                id="comparison-zone-search"
                onChange={(event) => {
                  setComparisonQuery(event.target.value)
                  setIsDropdownOpen(true)
                }}
                onFocus={() => setIsDropdownOpen(true)}
                placeholder={
                  canAddMore ? 'Escribe o elige una alcaldía' : 'Máximo alcanzado'
                }
                role="combobox"
                type="search"
                value={comparisonQuery}
              />
              <button
                aria-label="Mostrar alcaldías"
                disabled={!canAddMore}
                onClick={() => setIsDropdownOpen((currentValue) => !currentValue)}
                type="button"
                >
                  ▾
                </button>
              {isDropdownOpen && canAddMore ? (
                <div className="comparison-dropdown" id="comparison-zone-dropdown">
                  {filteredOptions.length > 0 ? (
                    filteredOptions.map((item) => (
                      <button
                        key={item.zone.zone_id}
                        onClick={() => addOption(item.zone.zone_id)}
                        type="button"
                      >
                        <span>{item.zone.name}</span>
                        <small>
                          {formatInteger(item.mainForecast.opportunity_score)} / 100 ·{' '}
                          {levelLabels[item.mainForecast.opportunity_level]}
                        </small>
                      </button>
                    ))
                  ) : (
                    <p>No hay alcaldías disponibles con esa búsqueda.</p>
                  )}
                </div>
              ) : null}
            </div>
          </div>
          {selectedTags.length > 0 ? (
            <div className="comparison-tag-strip" aria-label="Alcaldías seleccionadas">
              {selectedTags.map((zone) => (
                <button
                  className="is-active"
                  key={zone.zone_id}
                  onClick={() => onToggleComparison(zone.zone_id)}
                  type="button"
                  title={`Quitar ${zone.name}`}
                >
                  {zone.name}
                  <span aria-hidden="true">×</span>
                </button>
              ))}
            </div>
          ) : null}
        </section>

        {rows.length === 0 ? (
          <p className="comparison-modal__empty">
            Selecciona una o más alcaldías para iniciar la comparación.
          </p>
        ) : (
          <div className="comparison-table-scroll">
            <div className="comparison-table" role="table">
              <div role="row">
                <strong role="columnheader">Alcaldía</strong>
                <strong role="columnheader">Prioridad</strong>
                <strong role="columnheader">Rango estimado</strong>
                {comparisonColumns.map((column) => (
                  <strong key={column.key} role="columnheader">
                    {column.header}
                  </strong>
                ))}
              </div>
              {rows.map(({ mainForecast, zone }) => {
                return (
                  <div key={zone.zone_id} role="row">
                    <span role="cell">
                      <strong
                        className={`comparison-zone-tag comparison-zone-tag--${mainForecast.opportunity_level}`}
                      >
                        {zone.name}
                      </strong>
                    </span>
                    <span role="cell">{formatInteger(mainForecast.opportunity_score)} / 100</span>
                    <span role="cell">
                      {formatInteger(mainForecast.confidence_lower)}–
                      {formatInteger(mainForecast.confidence_upper)}
                      <small>índice / 100</small>
                    </span>
                    {comparisonColumns.map((column) => {
                      const indicator = getIndicatorByKey(mainForecast, column.key)

                      return (
                        <span key={column.key} role="cell">
                          <strong>
                            {formatIndicatorValue(indicator)} {indicator?.unit}
                          </strong>
                        </span>
                      )
                    })}
                  </div>
                )
              })}
            </div>
          </div>
        )}
      </section>
    </div>
  )
}

export default MunicipalityComparison
