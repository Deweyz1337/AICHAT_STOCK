import { apiClient } from './client'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface FactorICSummaryRow {
    factor: string
    horizon: number
    family: string | null
    ic_mean: number | null
    rank_ic_mean: number | null
    ic_std_adj: number | null
    ic_ir: number | null
    t_stat: number | null
    p_ic_gt_002: number | null
    p_ic_lt_002: number | null
    rolling_ic_60d: number | null
    baseline_ic: number | null
    baseline_ic_ir: number | null
    drop_pct: number | null
    status: string | null
    computed_at: string | null
}

export interface FactorICSummaryResponse {
    count: number
    rows: FactorICSummaryRow[]
}

export interface FactorICDecayPoint {
    lag: number
    rank_ic_mean: number | null
}

export interface FactorICDecayResponse {
    factor: string
    points: FactorICDecayPoint[]
}

export type FactorRankingMode = 'composite' | 'single' | 'custom'

export interface FactorComboLeg {
    factor: string
    weight: number
}

export interface FactorStockRankRow {
    symbol: string
    ic_score: number | null
    rank: number | null
    quintile: number | null
    top_factors: string | null
    eval_horizon: number | null
    factor?: string | null
    z_score?: number | null
    direction?: number | null
}

export interface FactorStockRankResponse {
    mode?: FactorRankingMode
    horizon?: number
    factor?: string | null
    combo?: FactorComboLeg[]
    date: string | null
    count: number
    available_dates: string[]
    warnings?: string[]
    excluded_factors?: string[]
    rows: FactorStockRankRow[]
}

export interface FactorICHeatmapFactor {
    factor: string
    family: string | null
    ic_by_horizon: Record<string, number | null>
    ic_ir_by_horizon: Record<string, number | null>
    status_by_horizon: Record<string, string | null>
}

export interface FactorICHeatmapResponse {
    horizons: number[]
    factors: FactorICHeatmapFactor[]
    last_ic_date: string | null
    last_ranking_date: string | null
    computed_at: string | null
}

// ---------------------------------------------------------------------------
// API calls
// ---------------------------------------------------------------------------

export async function fetchFactorICSummary(
    horizon?: number,
    family?: string
): Promise<FactorICSummaryResponse> {
    const params: Record<string, string | number> = {}
    if (horizon !== undefined) params.horizon = horizon
    if (family) params.family = family
    const response = await apiClient.get<FactorICSummaryResponse>(
        '/statistics/factor-ic/summary/',
        { params }
    )
    return response.data
}

export async function fetchFactorICHeatmap(): Promise<FactorICHeatmapResponse> {
    const response = await apiClient.get<FactorICHeatmapResponse>(
        '/statistics/factor-ic/heatmap/'
    )
    return response.data
}

export async function fetchFactorICDecay(
    factor: string
): Promise<FactorICDecayResponse> {
    const response = await apiClient.get<FactorICDecayResponse>(
        '/statistics/factor-ic/decay/',
        { params: { factor } }
    )
    return response.data
}

export async function fetchFactorStockRanking(
    date?: string,
    limit?: number,
    mode: FactorRankingMode = 'composite',
    horizon = 20,
    factor?: string | null,
    combo?: FactorComboLeg[],
): Promise<FactorStockRankResponse> {
    const params: Record<string, string | number> = { mode, horizon }
    if (date) params.date = date
    if (limit !== undefined) params.limit = limit
    if (factor) params.factor = factor
    if (combo && combo.length) params.combo = JSON.stringify(combo)
    const response = await apiClient.get<FactorStockRankResponse>(
        '/statistics/factor-ic/ranking/',
        { params }
    )
    return response.data
}

// ---------------------------------------------------------------------------
// Daily IC Time-Series
// ---------------------------------------------------------------------------

export interface FactorICDailySeriesData {
    dates: string[]
    rank_ic: (number | null)[]
    rolling_ic_ir_60d: (number | null)[]
}

export interface FactorICDailySeriesResponse {
    factor: string
    horizon: number
    count: number
    data: FactorICDailySeriesData
}

export async function fetchFactorICDailySeries(
    factor: string,
    horizon: number,
    startDate?: string
): Promise<FactorICDailySeriesResponse> {
    const params: Record<string, string | number> = { factor, horizon }
    if (startDate) params.start_date = startDate
    const response = await apiClient.get<FactorICDailySeriesResponse>(
        '/statistics/factor-ic/daily-series/',
        { params }
    )
    return response.data
}
