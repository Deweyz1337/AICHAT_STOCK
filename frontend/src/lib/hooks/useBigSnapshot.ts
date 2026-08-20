import { useQuery } from '@tanstack/react-query'
import { apiClient } from '../api/client'

export interface BigSnapshotMacroRow {
    label_key: string
    mode: 'positive' | 'pmi' | 'inverse' | 'inverse_cpi_yoy' | 'inverse_rate' | 'inverse_fx_mom'
    format: 'pct_point' | 'number' | 'usd_bn' | 'vnd'
    values: (number | null)[]
    class_values?: (number | null)[]
}

export interface BigSnapshotIndex {
    code: string
    label: string
    latest_value: number | null
    change_1d: number | null
    monthly: Record<string, number | null>
    ytd: number | null
    year_2025: number | null
}

export interface BigSnapshotLiquidity {
    latest_value: number | null
    ma20: number | null
    ma60: number | null
    vs_ma20: number | null
    foreign_net: number | null
    history: { date: string; value: number }[]
}

export interface BigSnapshotValuationBand {
    values: { date: string; value: number }[]
    average: number | null
    plus_one_sd: number | null
    plus_two_sd: number | null
    minus_one_sd: number | null
    minus_two_sd: number | null
}

type RefineLater = any

export interface BigSnapshotSectorRow {
    icb_code: string; icb_name: string
    icb_name_en?: string; icb_name_cn?: string; icb_name_tw?: string
    market_cap: number | null; weight: number | null
    change_1d: number | null; change_1w: number | null
    change_1m: number | null; change_6m: number | null
    change_ytd: number | null; change_1y: number | null
    change_2y: number | null; change_5y: number | null
    stock_count: number | null
    foreign_net: number | null
    sparkline: number[]
    pe: MetricBand; pb: MetricBand; roe: MetricBand; roa: MetricBand
}

export interface MetricBand {
    current: number | null; min: number | null; max: number | null; count: number
}

export interface MinMaxRange {
    min: number | null; max: number | null
}

export interface BigSnapshotTop10Row {
    rank: number; symbol: string; name: string
    market_cap: number | null; pe: number | null; pb: number | null
    price: number | null; price_low_1y: number | null; price_high_1y: number | null
    foreign_room_pct: number | null; free_float_pct: number | null
    sector_weight: number | null
    pe_range: MinMaxRange; pb_range: MinMaxRange
}

export interface SectorDetailBenchmark {
    pe: number | null; pb: number | null
    metrics: Record<string, number | null>
}

export interface BigSnapshotSectorDetailCompany {
    symbol: string; name: string
    market_cap: number | null; sector_weight: number | null
    price: number | null; price_low_1y: number | null; price_high_1y: number | null
    pe: number | null; pb: number | null
    pe_range?: MinMaxRange; pb_range?: MinMaxRange
    foreign_room_pct: number | null; free_float_pct: number | null
    metrics: Record<string, number | null>
}

export interface BigSnapshotSectorDetail {
    icb_code: string; title: string
    title_en?: string; title_cn?: string; title_tw?: string
    metrics: { label: string; col: string; kind: string }[]
    companies: BigSnapshotSectorDetailCompany[]
    benchmark?: SectorDetailBenchmark
}

export interface BigSnapshotResponse {
    trading_date: string
    latest_quarter: { year: number; period: number } | null
    macro: { months: string[]; rows: BigSnapshotMacroRow[] } | null
    index_returns: { indexes: BigSnapshotIndex[] }
    liquidity: BigSnapshotLiquidity
    valuation: { pe: BigSnapshotValuationBand; pb: BigSnapshotValuationBand }
    earnings_q1: RefineLater
    vn30_earnings: RefineLater[]
    top10_market_cap: BigSnapshotTop10Row[]
    icb_l3_sectors: BigSnapshotSectorRow[]
    sector_details: BigSnapshotSectorDetail[]
    market_watch: RefineLater
}

async function fetchBigSnapshot(date?: string): Promise<BigSnapshotResponse> {
    const response = await apiClient.get<BigSnapshotResponse>('/snapshot/big/', {
        params: date ? { date } : {},
    })
    return response.data
}

export function useBigSnapshot(date?: string) {
    return useQuery<BigSnapshotResponse>({
        queryKey: ['big-snapshot', date ?? 'latest'],
        queryFn: () => fetchBigSnapshot(date),
        staleTime: 15 * 60 * 1000,
    })
}
