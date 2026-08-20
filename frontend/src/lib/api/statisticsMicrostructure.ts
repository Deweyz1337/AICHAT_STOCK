import { apiClient } from './client'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface RegimeSummary {
    market_state: Record<string, number>
    flow_bias: Record<string, number>
    liquidity_regime: Record<string, number>
}

export interface ScannerRow {
    symbol: string
    ofi: number | null
    buy_vol: number | null
    sell_vol: number | null
    buy_sell_ratio: number | null
    vwap: number | null
    trade_count: number | null
    trade_intensity: number | null
    large_order_share: number | null
    whale_pressure: number | null
    vpin: number | null
    kyle_lambda: number | null
    amihud: number | null
    realized_vol: number | null
    efficiency_ratio: number | null
    morning_ofi: number | null
    afternoon_ofi: number | null
    last_30m_ofi: number | null
    atc_ofi: number | null
    coverage_ratio: number | null
    market_state: string | null
    flow_bias: string | null
    whale_bias: string | null
    liquidity_regime: string | null
    risk_flags: string[]
}

export interface BigOrderSummaryItem {
    trade_type: string
    side: string
    count: number
    total_value: number | null
}

export interface BigOrderTop {
    symbol: string
    time: string | null
    price: number | null
    volume: number | null
    side: string
    trade_type: string
    value: number | null
}

export interface MicrostructureScannerResponse {
    date: string | null
    regime_summary: RegimeSummary
    scanner_rows: ScannerRow[]
    bigorder_summary: BigOrderSummaryItem[]
    bigorder_top: BigOrderTop[]
}

export interface FlowBar {
    bar_start: string | null
    bar_size: string | null
    ofi: number | null
    buy_vol: number | null
    sell_vol: number | null
    buy_sell_ratio: number | null
    vwap: number | null
    trade_count: number | null
    whale_score: number | null
    vpin: number | null
    kyle_lambda: number | null
    realized_vol: number | null
    flow_bias: string | null
    coverage_ratio: number | null
}

export interface FlowBarsResponse {
    date: string | null
    symbol: string
    bars: FlowBar[]
}

// ---------------------------------------------------------------------------
// API calls
// ---------------------------------------------------------------------------

export interface MicrostructureScannerParams {
    date?: string
    flow_bias?: string
    whale_bias?: string
    liquidity_regime?: string
}

export async function fetchMicrostructureScanner(
    params: MicrostructureScannerParams = {}
): Promise<MicrostructureScannerResponse> {
    const response = await apiClient.get<MicrostructureScannerResponse>(
        '/statistics/microstructure/scanner/',
        { params }
    )
    return response.data
}

export async function fetchFlowBars(
    symbol: string,
    date?: string
): Promise<FlowBarsResponse> {
    const response = await apiClient.get<FlowBarsResponse>(
        '/statistics/microstructure/flow-bars/',
        { params: { symbol, date } }
    )
    return response.data
}
