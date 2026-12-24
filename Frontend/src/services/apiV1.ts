import requestJson from '../utils/http'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api'
const API_V1_BASE_URL = `${API_BASE_URL}/v1`

export type ServiceId = 'RESIDENCIAL' | 'PERSONAL_ENFERMERIA' | 'DIA_COMUNITARIO'
export type Trend = 'AUMENTO' | 'ESTABLE' | 'DISMINUCION' | 'INCIERTO'

export type Metadata = {
  version_modelo: string
  fecha_generacion_utc: string
  horizontes: number[]
  servicios: ServiceId[]
  fuentes_principales: Array<{ fuente: string; anio_referencia: number | string }>
  advertencias: string[]
}

export type Alcaldia = { cve_alcaldia: string; alcaldia: string }
export type Servicio = { id: ServiceId; etiqueta: string }

export const FRIENDLY_SERVICE_LABELS: Record<ServiceId, string> = {
  RESIDENCIAL: 'Atención residencial',
  PERSONAL_ENFERMERIA: 'Cuidados personales / enfermería',
  DIA_COMUNITARIO: 'Atención diurna / comunitaria',
}

export type AlcaldiaServicioAnio = {
  cve_alcaldia: string
  alcaldia: string
  servicio: ServiceId
  anio: number
  necesidad_central: number | null
  necesidad_low: number | null
  necesidad_high: number | null
  share_60plus: number | null
  cambio_abs_vs_2026: number | null
  cambio_pct_vs_2026: number | null
  estado_tendencia: Trend | string | null
  intensidad_territorial: string | null
  percentil_intensidad: number | null
  calidad_evidencia: string | null
  presion_residencial: number | null
  intensidad_presion_residencial: string | null
  warning_capacidad_caas: string | null
  caas_sin_registro: boolean | null
  denominador_pequeno: boolean | null
  contexto_economico_parcial: boolean | null
  [key: string]: string | number | boolean | null
}

export type ResumenAlcaldia = {
  cve_alcaldia: string
  alcaldia: string
  anio: number
  [key: string]: string | number | boolean | null
}

export type AgebRecord = {
  cvegeo: string
  cve_alcaldia: string
  alcaldia: string
  anio: number
  P_60YMAS: number | null
  POBTOT: number | null
  necesidad_central: number | null
  share_necesidad_dentro_alcaldia: number | null
  share_60plus_ageb: number | null
  peso_estado: string | null
  flag_cobertura_espacial_incompleta: boolean | null
  servicio: ServiceId
  ageb_dato_60plus_disponible: boolean
  mostrar_ageb_como_indeterminada: boolean
  tooltip_cobertura: string | null
  [key: string]: string | number | boolean | null
}

export type DenuePoint = {
  cve_alcaldia: string
  [key: string]: string | number | boolean | null
}

export type TooltipCatalog = {
  version: string
  textos_estandar: Record<string, string>
  interpretaciones_alcaldia_i1_aprobadas: Array<Record<string, string | number>>
}

type AlcaldiasResponse = { alcaldias: Alcaldia[] }
type ServiciosResponse = { servicios: Servicio[] }
type DetailResponse = { cve_alcaldia: string; records: AlcaldiaServicioAnio[] }
type ResumenResponse = { record: ResumenAlcaldia | null }
type AgebResponse = { records: AgebRecord[] }
type DenueResponse = { records: DenuePoint[] }

function withParams(path: string, values: Record<string, string | number | undefined>) {
  const parameters = new URLSearchParams()
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined) parameters.set(key, String(value))
  })
  const query = parameters.toString()
  return `${API_V1_BASE_URL}${path}${query ? `?${query}` : ''}`
}

export function getMetadata(signal?: AbortSignal) {
  return requestJson<Metadata>(`${API_V1_BASE_URL}/metadata/`, signal)
}

export async function getAlcaldias(signal?: AbortSignal) {
  return (await requestJson<AlcaldiasResponse>(`${API_V1_BASE_URL}/alcaldias/`, signal)).alcaldias
}

export async function getAlcaldia(
  cve: string,
  year?: number,
  service?: ServiceId,
  signal?: AbortSignal,
) {
  const response = await requestJson<DetailResponse>(
    withParams(`/alcaldias/${cve}/`, { year, service }),
    signal,
  )
  return response.records
}

export async function getServicios(signal?: AbortSignal) {
  return (await requestJson<ServiciosResponse>(`${API_V1_BASE_URL}/servicios/`, signal)).servicios.map((service) => ({
    ...service,
    etiqueta: FRIENDLY_SERVICE_LABELS[service.id],
  }))
}

export async function getResumen(alcaldia: string, year: number, signal?: AbortSignal) {
  return (
    await requestJson<ResumenResponse>(
      withParams('/resumen/', { alcaldia, year }),
      signal,
    )
  ).record
}

export async function getAgebs(
  alcaldia: string,
  year: number,
  service?: ServiceId,
  signal?: AbortSignal,
) {
  return (
    await requestJson<AgebResponse>(
      withParams('/agebs/', { alcaldia, year, service }),
      signal,
    )
  ).records
}

export async function getDenue(
  alcaldia?: string,
  codigoScian?: string,
  signal?: AbortSignal,
) {
  return (
    await requestJson<DenueResponse>(
      withParams('/denue/', { alcaldia, codigo_scian: codigoScian }),
      signal,
    )
  ).records
}

export function getTooltips(signal?: AbortSignal) {
  return requestJson<TooltipCatalog>(`${API_V1_BASE_URL}/tooltips/`, signal)
}
