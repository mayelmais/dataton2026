export type Position = [longitude: number, latitude: number]

export type PolygonGeometry = {
  type: 'Polygon'
  coordinates: Position[][]
}

export type MultiPolygonGeometry = {
  type: 'MultiPolygon'
  coordinates: Position[][][]
}

export type GeographicZone = {
  zone_id: string
  official_code: string
  zone_type: 'ageb' | 'municipality'
  zone_type_display: string
  name: string
  parent_id: string | null
  parent_name: string | null
  geometry: PolygonGeometry | MultiPolygonGeometry
}

export type ZonesResponse = {
  zones: GeographicZone[]
}

export type ForecastIndicator = {
  label: string
  value: number | string
  unit: string
}

export type ForecastDriver = {
  key: string
  label: string
  direction: 'positive' | 'negative' | 'neutral'
  contribution: number
}

export type ZoneForecast = {
  id: number
  run_id: string
  zone_id: string
  zone_name: string
  zone_type: 'ageb' | 'municipality'
  parent_zone_id: string | null
  parent_zone_name: string | null
  horizon_years: number
  target_year: number
  baseline_value: number
  predicted_value: number
  absolute_change: number
  percentage_change: number | null
  trend_direction: 'increase' | 'stable' | 'decrease'
  trend_display: string
  growth_probability: number
  growth_level: 'high' | 'medium' | 'low'
  confidence_lower: number
  confidence_upper: number
  opportunity_score: number
  opportunity_level: 'high' | 'medium' | 'low'
  indicators: Record<string, ForecastIndicator>
  drivers: ForecastDriver[]
  summary: string
  quality_flags: string[]
}

export type ForecastRun = {
  run_id: string
  service_name: string
  base_year: number
  metric_name: string
  metric_unit: string
  model_name: string
  model_version: string
  confidence_level: number
  status: string
  status_display: string
  source_ids: number[]
  validation_metrics: Record<string, number | string>
  methodology: string
  limitations: string
}

export type DataSource = {
  id: number
  institution: string
  name: string
  edition: string
  temporal_start_year: number | null
  temporal_end_year: number | null
  geographic_coverage: string
  geographic_level: string
  reference_url: string
  notes: string
}
