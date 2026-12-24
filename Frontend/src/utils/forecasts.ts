import type { ZoneForecast } from '../types/geography'

export function getForecastForHorizon(forecasts: ZoneForecast[], horizonYears: number) {
  return forecasts.find((forecast) => forecast.horizon_years === horizonYears)
}

export function getMainForecast(forecasts: ZoneForecast[]) {
  const sortedForecasts = [...forecasts].sort(
    (first, second) => first.horizon_years - second.horizon_years,
  )
  return sortedForecasts[sortedForecasts.length - 1]
}

export function groupForecastsByZone(forecasts: ZoneForecast[]) {
  return forecasts.reduce<Record<string, ZoneForecast[]>>((groups, forecast) => {
    groups[forecast.zone_id] = groups[forecast.zone_id] ?? []
    groups[forecast.zone_id].push(forecast)
    return groups
  }, {})
}

export function rankForecastGroups(groups: Record<string, ZoneForecast[]>, horizonYears = 5) {
  return Object.values(groups)
    .map((forecasts) => ({
      forecasts,
      mainForecast: getForecastForHorizon(forecasts, horizonYears) ?? getMainForecast(forecasts),
    }))
    .filter((item): item is { forecasts: ZoneForecast[]; mainForecast: ZoneForecast } =>
      Boolean(item.mainForecast),
    )
    .sort(
      (first, second) =>
        second.mainForecast.opportunity_score - first.mainForecast.opportunity_score ||
        second.mainForecast.growth_probability - first.mainForecast.growth_probability,
    )
}
