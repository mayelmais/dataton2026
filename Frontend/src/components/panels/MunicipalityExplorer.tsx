import type { GeographicZone, ZoneForecast } from '../../types/geography'
import { getForecastForHorizon, rankForecastGroups } from '../../utils/forecasts'

type MunicipalityExplorerProps = {
  forecastGroups: Record<string, ZoneForecast[]>
  onOpenComparison: () => void
  onSelectZone: (zone: GeographicZone) => void
  onToggleRankingMap: () => void
  showRankingMap: boolean
  selectedHorizon: number
  selectedZoneId?: string
  zones: GeographicZone[]
}

function formatInteger(value: number) {
  return Math.round(value).toString()
}

function MunicipalityExplorer({
  forecastGroups,
  onOpenComparison,
  onSelectZone,
  onToggleRankingMap,
  showRankingMap,
  selectedHorizon,
  selectedZoneId,
  zones,
}: MunicipalityExplorerProps) {
  const zonesById = new Map(zones.map((zone) => [zone.zone_id, zone]))
  const rankedItems = rankForecastGroups(forecastGroups, selectedHorizon).flatMap((item) => {
    const zone = zonesById.get(item.mainForecast.zone_id)
    return zone ? [{ ...item, zone }] : []
  })

  const topItems = rankedItems.slice(0, 5)

  return (
    <aside className="explorer-panel" aria-label="Ranking de alcaldías">
      <section className="ranking-section">
        <div className="section-heading">
          <h2>Ranking de prioridad territorial</h2>
        </div>

        <div className="ranking-list">
          {topItems.map((item, index) => {
            const isSelected = item.zone.zone_id === selectedZoneId
            const mainForecast = getForecastForHorizon(item.forecasts, selectedHorizon)

            return (
              <article
                className={[
                  'ranking-item',
                  mainForecast ? `ranking-item--${mainForecast.opportunity_level}` : '',
                  isSelected ? 'is-selected' : '',
                ].filter(Boolean).join(' ')}
                key={item.zone.zone_id}
              >
                <button onClick={() => onSelectZone(item.zone)} type="button">
                  <span className="ranking-position">#{index + 1}</span>
                  <span className="ranking-zone-name">
                    <strong>{item.zone.name}</strong>
                    {mainForecast ? (
                      <small className="ranking-interval">
                        Rango estimado: {formatInteger(mainForecast.confidence_lower)}–
                        {formatInteger(mainForecast.confidence_upper)}
                      </small>
                    ) : null}
                  </span>
                  {mainForecast ? (
                    <span className="ranking-summary">
                      <strong>{formatInteger(mainForecast.opportunity_score)}</strong>
                      <small> / 100</small>
                    </span>
                  ) : null}
                </button>
              </article>
            )
          })}
        </div>
        <label className="ranking-map-toggle">
          <input
            checked={showRankingMap}
            onChange={onToggleRankingMap}
            type="checkbox"
          />
          <span>Ver numeración completa</span>
        </label>
        <button
          className="open-comparison-button"
          onClick={onOpenComparison}
          type="button"
        >
          Comparar alcaldías
        </button>
      </section>
    </aside>
  )
}

export default MunicipalityExplorer
