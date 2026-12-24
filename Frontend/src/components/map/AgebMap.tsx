import { useMemo } from 'react'
import type { DenuePoint, Servicio, ServiceId } from '../../services/apiV1'
import type { MultiPolygonGeometry, PolygonGeometry, Position } from '../../types/geography'
import type { AgebMapFeature } from '../../utils/agebMapData'

const MAP_WIDTH = 800
const MAP_HEIGHT = 800
const MAP_PADDING = 28
type Bounds = { minLongitude: number; maxLongitude: number; minLatitude: number; maxLatitude: number }
type Props = { features: AgebMapFeature[]; denuePoints: DenuePoint[]; onSelect: (feature: AgebMapFeature) => void; selectedFeature: AgebMapFeature | null; service: Servicio | null }

function polygons(geometry: PolygonGeometry | MultiPolygonGeometry) { return geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates }
function positions(geometry: PolygonGeometry | MultiPolygonGeometry) { return polygons(geometry).flat(2) }
function bounds(features: AgebMapFeature[]): Bounds | null {
  const points = features.filter((feature) => feature.geometry).flatMap((feature) => positions(feature.geometry!))
  if (!points.length) return null
  return points.reduce<Bounds>((result, [lon, lat]) => ({ minLongitude: Math.min(result.minLongitude, lon), maxLongitude: Math.max(result.maxLongitude, lon), minLatitude: Math.min(result.minLatitude, lat), maxLatitude: Math.max(result.maxLatitude, lat) }), { minLongitude: Infinity, maxLongitude: -Infinity, minLatitude: Infinity, maxLatitude: -Infinity })
}
function projection(current: Bounds) {
  const lonRange = Math.max(current.maxLongitude - current.minLongitude, 0.001)
  const latRange = Math.max(current.maxLatitude - current.minLatitude, 0.001)
  const scale = Math.min((MAP_WIDTH - MAP_PADDING * 2) / lonRange, (MAP_HEIGHT - MAP_PADDING * 2) / latRange)
  const x = (MAP_WIDTH - lonRange * scale) / 2
  const y = (MAP_HEIGHT - latRange * scale) / 2
  return ([lon, lat]: Position): Position => [x + (lon - current.minLongitude) * scale, MAP_HEIGHT - y - (lat - current.minLatitude) * scale]
}
function path(geometry: PolygonGeometry | MultiPolygonGeometry, project: (value: Position) => Position) {
  return polygons(geometry).flatMap((polygon) => polygon.map((ring) => ring.map((point, index) => { const [x, y] = project(point); return `${index ? 'L' : 'M'} ${x.toFixed(2)} ${y.toFixed(2)}` }).join(' ').concat(' Z'))).join(' ')
}
function formatNumber(value: number | null) { return value === null ? 'No disponible' : new Intl.NumberFormat('es-MX', { maximumFractionDigits: 0 }).format(value) }
function formatPercent(value: number | null) { return value === null ? 'No disponible' : new Intl.NumberFormat('es-MX', { maximumFractionDigits: 2, style: 'percent' }).format(value) }
function denueClass(point: DenuePoint, service: ServiceId | undefined) {
  const code = String(point.codigo_scian)
  if (service === 'PERSONAL_ENFERMERIA') return 'denue-point--context'
  if (service === 'RESIDENCIAL' && (code === '623111' || code === '623311')) return 'denue-point--priority'
  if (service === 'DIA_COMUNITARIO' && code === '624121') return 'denue-point--priority'
  return `denue-point--${code}`
}

function AgebMap({ features, denuePoints, onSelect, selectedFeature, service }: Props) {
  const map = useMemo(() => {
    const currentBounds = bounds(features)
    if (!currentBounds) return null
    const observed = features.filter((feature) => feature.record?.ageb_dato_60plus_disponible && feature.record.share_necesidad_dentro_alcaldia !== null).sort((a, b) => (a.record!.share_necesidad_dentro_alcaldia ?? 0) - (b.record!.share_necesidad_dentro_alcaldia ?? 0))
    const rank = new Map(observed.map((feature, index) => [feature.cvegeo, Math.min(4, Math.floor((index / Math.max(observed.length, 1)) * 5))]))
    return { project: projection(currentBounds), rank }
  }, [features])
  if (!map) return <p className="map-message">No hay polígonos AGEB compatibles para esta alcaldía.</p>
  return <svg aria-labelledby="ageb-map-title ageb-map-description" className="geographic-map" role="img" viewBox={`0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`}>
<title id="ageb-map-title">Localización territorial estimada de necesidad latente</title><desc id="ageb-map-description">Los colores son cuantiles cartográficos de la participación en la necesidad latente municipal.</desc>
    <defs><pattern height="8" id="suppressed-hatch" patternUnits="userSpaceOnUse" width="8" patternTransform="rotate(45)"><rect fill="#edf0ef" height="8" width="8" /><line stroke="#85938d" strokeWidth="2" x1="0" x2="0" y2="8" /></pattern></defs>
    <rect className="map-background" height={MAP_HEIGHT} width={MAP_WIDTH} />
    <g>{features.filter((feature) => feature.geometry).map((feature) => {
      const record = feature.record!
      const suppressed = record.mostrar_ageb_como_indeterminada || !record.ageb_dato_60plus_disponible
const tooltip = [feature.cvegeo, record.alcaldia, `Año: ${record.anio}`, `Servicio: ${service?.etiqueta ?? record.servicio}`, `Necesidad latente AGEB: ${formatNumber(record.necesidad_central)}`, `Concentración dentro de la alcaldía: ${formatPercent(record.share_necesidad_dentro_alcaldia)}`, `Población 60+: ${formatNumber(record.P_60YMAS)}`, `Participación 60+: ${formatPercent(record.share_60plus_ageb)}`, `Cobertura: ${record.peso_estado ?? 'No disponible'}`, record.tooltip_cobertura ?? 'Información de cobertura no disponible.', 'Localización territorial estimada; no predicción independiente por AGEB.'].join('\n')
      return <path aria-label={tooltip} className={`ageb-shape ${suppressed ? 'ageb-shape--suppressed' : `ageb-shape--q${map.rank.get(feature.cvegeo) ?? 0}`}${selectedFeature?.cvegeo === feature.cvegeo ? ' is-selected' : ''}`} d={path(feature.geometry!, map.project)} fill={suppressed ? 'url(#suppressed-hatch)' : undefined} fillRule="evenodd" key={feature.cvegeo} onClick={() => onSelect(feature)} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onSelect(feature) } }} role="button" tabIndex={0}><title>{tooltip}</title></path>
    })}</g>
    <g>{denuePoints.map((point) => {
      const lon = Number(point.lon); const lat = Number(point.lat)
      if (!Number.isFinite(lon) || !Number.isFinite(lat)) return null
      const [x, y] = map.project([lon, lat])
      const label = `${point.nombre ?? 'Establecimiento'}\n${point.codigo_scian ?? 'SCIAN no disponible'}\nDENUE 2026: establecimiento observado; no capacidad ni vacantes.`
      return <circle aria-label={label} className={`denue-point ${denueClass(point, service?.id)}`} cx={x} cy={y} key={String(point.id)} r="4"><title>{label}</title></circle>
    })}</g>
  </svg>
}
export default AgebMap
