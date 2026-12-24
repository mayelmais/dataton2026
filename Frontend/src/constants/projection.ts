export const BASE_YEAR = 2026
export const HORIZON_TO_YEAR = { 1: 2027, 3: 2029, 5: 2031 } as const
export const PROJECTION_YEARS = [BASE_YEAR, ...Object.values(HORIZON_TO_YEAR)] as const

export const HORIZON_OPTIONS = [
  { year: BASE_YEAR, label: '2026 · Base' },
  { year: HORIZON_TO_YEAR[1], label: '1 año' },
  { year: HORIZON_TO_YEAR[3], label: '3 años' },
  { year: HORIZON_TO_YEAR[5], label: '5 años' },
] as const
