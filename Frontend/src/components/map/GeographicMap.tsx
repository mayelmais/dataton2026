import { useMemo } from 'react'
import type {
  GeographicZone,
  MultiPolygonGeometry,
  PolygonGeometry,
  Position,
  ZoneForecast,
} from '../../types/geography'
import { getForecastForHorizon, getMainForecast } from '../../utils/forecasts'

const MAP_WIDTH = 800
const MAP_HEIGHT = 800
const MAP_PADDING = 36

type GeographicMapProps = {
  forecastGroups?: Record<string, ZoneForecast[]>
  onSelectZone?: (zone: GeographicZone) => void
  selectedZoneId?: string | null
  selectedHorizon: number
  showRankingLabels?: boolean
  zones: GeographicZone[]
}

type Bounds = {
  minLongitude: number
  maxLongitude: number
  minLatitude: number
  maxLatitude: number
}

function getPolygons(geometry: PolygonGeometry | MultiPolygonGeometry) {
  return geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
}

function getPositions(geometry: PolygonGeometry | MultiPolygonGeometry) {
  return getPolygons(geometry).flat(2)
}

function calculateBounds(zones: GeographicZone[]): Bounds | null {
  const positions = zones.flatMap((zone) => getPositions(zone.geometry))

  if (positions.length === 0) {
    return null
  }

  return positions.reduce<Bounds>(
    (bounds, [longitude, latitude]) => ({
      minLongitude: Math.min(bounds.minLongitude, longitude),
      maxLongitude: Math.max(bounds.maxLongitude, longitude),
      minLatitude: Math.min(bounds.minLatitude, latitude),
      maxLatitude: Math.max(bounds.maxLatitude, latitude),
    }),
    {
      minLongitude: Number.POSITIVE_INFINITY,
      maxLongitude: Number.NEGATIVE_INFINITY,
      minLatitude: Number.POSITIVE_INFINITY,
      maxLatitude: Number.NEGATIVE_INFINITY,
    },
  )
}

function createProjection(bounds: Bounds) {
  const longitudeRange = Math.max(bounds.maxLongitude - bounds.minLongitude, 0.001)
  const latitudeRange = Math.max(bounds.maxLatitude - bounds.minLatitude, 0.001)
  const usableWidth = MAP_WIDTH - MAP_PADDING * 2
  const usableHeight = MAP_HEIGHT - MAP_PADDING * 2
  const scale = Math.min(usableWidth / longitudeRange, usableHeight / latitudeRange)
  const horizontalOffset = (MAP_WIDTH - longitudeRange * scale) / 2
  const verticalOffset = (MAP_HEIGHT - latitudeRange * scale) / 2

  return ([longitude, latitude]: Position): Position => [
    horizontalOffset + (longitude - bounds.minLongitude) * scale,
    MAP_HEIGHT - verticalOffset - (latitude - bounds.minLatitude) * scale,
  ]
}

function geometryToPath(
  geometry: PolygonGeometry | MultiPolygonGeometry,
  project: (position: Position) => Position,
) {
  return getPolygons(geometry)
    .flatMap((polygon) =>
      polygon.map((ring) =>
        ring
          .map((position, index) => {
            const [x, y] = project(position)
            return `${index === 0 ? 'M' : 'L'} ${x.toFixed(2)} ${y.toFixed(2)}`
          })
          .join(' ')
          .concat(' Z'),
      ),
    )
    .join(' ')
}

function calculateRingArea(ring: Position[]) {
  const area = ring.reduce((currentArea, [x1, y1], index) => {
    const [x2, y2] = ring[(index + 1) % ring.length]
    return currentArea + x1 * y2 - x2 * y1
  }, 0)

  return Math.abs(area / 2)
}

function calculateCentroid(ring: Position[]): Position {
  const totals = ring.reduce(
    (currentTotals, [x, y]) => ({
      x: currentTotals.x + x,
      y: currentTotals.y + y,
    }),
    { x: 0, y: 0 },
  )

  return [
    totals.x / Math.max(ring.length, 1),
    totals.y / Math.max(ring.length, 1),
  ]
}

function isPointInsideRing([x, y]: Position, ring: Position[]) {
  return ring.reduce((isInside, [x1, y1], index) => {
    const [x2, y2] = ring[(index + 1) % ring.length]
    const intersects =
      y1 > y !== y2 > y && x < ((x2 - x1) * (y - y1)) / (y2 - y1 || 0.000001) + x1

    return intersects ? !isInside : isInside
  }, false)
}

function distanceToSegment([x, y]: Position, [x1, y1]: Position, [x2, y2]: Position) {
  const dx = x2 - x1
  const dy = y2 - y1
  const segmentLength = dx * dx + dy * dy
  const rawRatio = segmentLength === 0 ? 0 : ((x - x1) * dx + (y - y1) * dy) / segmentLength
  const ratio = Math.max(0, Math.min(1, rawRatio))
  const projectedX = x1 + ratio * dx
  const projectedY = y1 + ratio * dy

  return Math.hypot(x - projectedX, y - projectedY)
}

function distanceToRingEdges(point: Position, ring: Position[]) {
  return ring.reduce((shortestDistance, position, index) => {
    const nextPosition = ring[(index + 1) % ring.length]
    return Math.min(shortestDistance, distanceToSegment(point, position, nextPosition))
  }, Number.POSITIVE_INFINITY)
}

function calculateLabelPosition(
  geometry: PolygonGeometry | MultiPolygonGeometry,
  project: (position: Position) => Position,
): Position {
  const largestRing = getPolygons(geometry)
    .map((polygon) => polygon[0]?.map(project) ?? [])
    .filter((ring) => ring.length > 0)
    .sort((first, second) => calculateRingArea(second) - calculateRingArea(first))[0]

  if (!largestRing) {
    return calculateCentroid(getPositions(geometry).map(project))
  }

  const bounds = largestRing.reduce(
    (currentBounds, [x, y]) => ({
      minX: Math.min(currentBounds.minX, x),
      maxX: Math.max(currentBounds.maxX, x),
      minY: Math.min(currentBounds.minY, y),
      maxY: Math.max(currentBounds.maxY, y),
    }),
    {
      minX: Number.POSITIVE_INFINITY,
      maxX: Number.NEGATIVE_INFINITY,
      minY: Number.POSITIVE_INFINITY,
      maxY: Number.NEGATIVE_INFINITY,
    },
  )
  const columns = 20
  const rows = 20
  let bestPoint = calculateCentroid(largestRing)
  let bestDistance = isPointInsideRing(bestPoint, largestRing)
    ? distanceToRingEdges(bestPoint, largestRing)
    : -1

  for (let column = 1; column < columns; column += 1) {
    for (let row = 1; row < rows; row += 1) {
      const point: Position = [
        bounds.minX + ((bounds.maxX - bounds.minX) * column) / columns,
        bounds.minY + ((bounds.maxY - bounds.minY) * row) / rows,
      ]

      if (!isPointInsideRing(point, largestRing)) {
        continue
      }

      const distance = distanceToRingEdges(point, largestRing)

      if (distance > bestDistance) {
        bestPoint = point
        bestDistance = distance
      }
    }
  }

  return bestPoint
}

function GeographicMap({
  forecastGroups = {},
  onSelectZone,
  selectedHorizon,
  selectedZoneId,
  showRankingLabels = false,
  zones,
}: GeographicMapProps) {
  const mapData = useMemo(() => {
    const bounds = calculateBounds(zones)

    if (!bounds) {
      return null
    }

    const project = createProjection(bounds)
    const sortedZones = [...zones].sort((first, second) => {
      if (first.zone_type === second.zone_type) {
        return first.name.localeCompare(second.name)
      }

      return first.zone_type === 'municipality' ? -1 : 1
    })

    return { project, sortedZones }
  }, [zones])

  const rankingByZoneId = useMemo(() => {
    const rankedZones = zones
      .map((zone) => {
        const forecast =
          getForecastForHorizon(forecastGroups[zone.zone_id] ?? [], selectedHorizon) ??
          getMainForecast(forecastGroups[zone.zone_id] ?? [])

        return forecast ? { forecast, zone } : null
      })
      .filter((item): item is NonNullable<typeof item> => Boolean(item))
      .sort(
        (first, second) =>
          second.forecast.opportunity_score - first.forecast.opportunity_score ||
          second.forecast.growth_probability - first.forecast.growth_probability,
      )

    return new Map(rankedZones.map((item, index) => [item.zone.zone_id, index + 1]))
  }, [forecastGroups, selectedHorizon, zones])

  if (!mapData) {
    return <p className="map-message">No hay geometrías disponibles para dibujar.</p>
  }

  const { project, sortedZones } = mapData

  return (
    <svg
      aria-labelledby="map-title map-description"
      className="geographic-map"
      role="img"
      viewBox={`0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`}
    >
      <title id="map-title">Mapa de zonas registradas</title>
      <desc id="map-description">
        Polígonos geoestadísticos de Ciudad de México disponibles en la base de datos.
      </desc>

      <rect width={MAP_WIDTH} height={MAP_HEIGHT} className="map-background" />
      <g>
        {sortedZones.map((zone) => {
          const forecast =
            getForecastForHorizon(forecastGroups[zone.zone_id] ?? [], selectedHorizon) ??
            getMainForecast(forecastGroups[zone.zone_id] ?? [])
          const levelClass = forecast ? ` zone-shape--${forecast.opportunity_level}` : ''
          const probabilityText = forecast
            ? ` · necesidad estimada ${Math.round(forecast.predicted_value)} personas`
            : ' · sin datos de producción'

          return (
            <path
              aria-label={zone.name}
              className={`zone-shape zone-shape--${zone.zone_type}${levelClass}${
                zone.zone_id === selectedZoneId ? ' is-selected' : ''
              }`}
              d={geometryToPath(zone.geometry, project)}
              fillRule="evenodd"
              key={zone.zone_id}
              onClick={() => onSelectZone?.(zone)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault()
                  onSelectZone?.(zone)
                }
              }}
              role={onSelectZone ? 'button' : undefined}
              tabIndex={onSelectZone ? 0 : undefined}
            >
              <title>{`${zone.name}${probabilityText}`}</title>
            </path>
          )
        })}
      </g>
      {showRankingLabels ? (
        <g aria-hidden="true">
          {sortedZones.map((zone) => {
            const ranking = rankingByZoneId.get(zone.zone_id)

            if (!ranking) {
              return null
            }

            const [x, y] = calculateLabelPosition(zone.geometry, project)

            return (
              <g className="ranking-map-label" key={`${zone.zone_id}-ranking`}>
                <circle cx={x} cy={y} r="15" />
                <text dominantBaseline="middle" textAnchor="middle" x={x} y={y}>
                  {ranking}
                </text>
              </g>
            )
          })}
        </g>
      ) : null}
    </svg>
  )
}

export default GeographicMap
