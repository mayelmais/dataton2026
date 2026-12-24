import type { AgebRecord } from '../services/apiV1'
import type { GeographicZone } from '../types/geography'

export type GeometryState = 'GEOMETRIA_OK' | 'GEOMETRIA_NO_DISPONIBLE' | 'GEOMETRIA_EXTRA_NO_MODELO'

export type AgebMapFeature = {
  geometryState: GeometryState
  geometry: GeographicZone['geometry'] | null
  record: AgebRecord | null
  cvegeo: string
}

export type AgebJoinSummary = {
  features: AgebMapFeature[]
  missingGeometry: AgebMapFeature[]
  extraGeometry: AgebMapFeature[]
  duplicateModelKeys: string[]
  duplicateGeometryKeys: string[]
}

function duplicateKeys(values: string[]) {
  const seen = new Set<string>()
  const duplicates = new Set<string>()
  values.forEach((value) => (seen.has(value) ? duplicates.add(value) : seen.add(value)))
  return [...duplicates].sort()
}

export function prepareAgebJoin(records: AgebRecord[], zones: GeographicZone[]): AgebJoinSummary {
  const duplicateModelKeys = duplicateKeys(records.map((record) => record.cvegeo))
  const duplicateGeometryKeys = duplicateKeys(zones.map((zone) => zone.official_code))
  const geometryByKey = new Map(zones.map((zone) => [zone.official_code, zone]))
  const modelKeys = new Set(records.map((record) => record.cvegeo))
  const features = records.map((record) => {
    const zone = geometryByKey.get(record.cvegeo)
    return { cvegeo: record.cvegeo, record, geometry: zone?.geometry ?? null, geometryState: zone ? 'GEOMETRIA_OK' : 'GEOMETRIA_NO_DISPONIBLE' as GeometryState }
  })
  const extraGeometry = zones.filter((zone) => !modelKeys.has(zone.official_code)).map((zone) => ({
    cvegeo: zone.official_code, record: null, geometry: zone.geometry, geometryState: 'GEOMETRIA_EXTRA_NO_MODELO' as GeometryState,
  }))
  return { features, missingGeometry: features.filter((feature) => feature.geometryState === 'GEOMETRIA_NO_DISPONIBLE'), extraGeometry, duplicateModelKeys, duplicateGeometryKeys }
}
