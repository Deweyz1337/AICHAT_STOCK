import { apiClient } from './client'

export interface IntradayStatisticsRecord {
    symbol: string
    session_date: string
    as_of: string
    is_final: boolean
    feature_version: string
    data_phase: string
    buy_vol: number | null
    sell_vol: number | null
    ofi: number | null
    vwap: number | null
    trade_count: number | null
    morning_ofi: number | null
    afternoon_ofi: number | null
    last_30m_ofi: number | null
    atc_ofi: number | null
    coverage_ratio: number | null
    warnings: string | null
    updated_at: string
}

export interface IntradayStatisticsResponse {
    count: number
    results: IntradayStatisticsRecord[]
    audit_status: string
}

export interface IntradayStatisticsParams {
    date?: string
    limit?: number
    offset?: number
}

export async function fetchIntradayStatistics(
    params: IntradayStatisticsParams = {}
): Promise<IntradayStatisticsResponse> {
    const response = await apiClient.get<IntradayStatisticsResponse>(
        '/statistics/intraday/',
        { params }
    )
    return response.data
}
