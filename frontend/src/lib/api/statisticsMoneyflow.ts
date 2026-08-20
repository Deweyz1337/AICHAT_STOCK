import { apiClient } from './client'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface ForeignSummary {
    total_buy: number | null
    total_sell: number | null
    net: number | null
    net_buy_count: number
    total_stocks: number
}

export interface ProprietarySummary {
    net: number | null
    total_buy: number | null
    total_sell: number | null
}

export interface WolfSummary {
    buy: number | null
    sell: number | null
    net: number | null
}

export interface MoneyFlowKPI {
    foreign: ForeignSummary
    proprietary: ProprietarySummary
    wolf: WolfSummary
}

export interface FlowTrendPoint {
    date: string
    foreign_net: number | null
    proprietary_net: number | null
    vn_index: number | null
}

export interface TopForeignItem {
    symbol: string
    foreign_buy: number | null
    foreign_sell: number | null
    net: number | null
    price_change: number | null
    pct_change: number | null
    total_volume: number | null
    total_value: number | null
}

export interface TopProprietaryItem {
    symbol: string
    rank: number
    value: number | null
    volume: number | null
    match_price: number | null
    ref_price: number | null
}

export interface ConfluenceItem {
    symbol: string
    foreign_net: number | null
    pct_change: number | null
    foreign_direction: number
    proprietary_direction: number
    whale_direction: number
    whale_bias: string | null
    flow_bias: string | null
    confluence_count: number
}

export interface MoneyFlowOverviewResponse {
    date: string | null
    summary_kpi: MoneyFlowKPI
    trend: FlowTrendPoint[]
    top_foreign_buy: TopForeignItem[]
    top_foreign_sell: TopForeignItem[]
    top_proprietary_buy: TopProprietaryItem[]
    top_proprietary_sell: TopProprietaryItem[]
    confluence: ConfluenceItem[]
}

export interface MoneyFlowDatesResponse {
    market_scope: string
    dates: string[]
    latest_date: string | null
}

export interface MoneyFlowSectorRow {
    icb_code: string | null
    industry_name: string
    industry_name_en: string | null
    industry_name_cn: string | null
    industry_name_tw: string | null
    symbol_count: number
    total_value: number | null
    foreign_buy: number | null
    foreign_sell: number | null
    foreign_net: number | null
    market_cap: number | null
    up_value: number | null
    flat_value: number | null
    down_value: number | null
    weighted_pct_change: number | null
}

export interface MoneyFlowStockRow {
    symbol: string
    company_name: string | null
    company_name_en: string | null
    company_name_cn: string | null
    company_name_tw: string | null
    pct_change: number | null
    total_volume: number | null
    total_value: number | null
    foreign_buy: number | null
    foreign_sell: number | null
    foreign_net: number | null
}

export interface MoneyFlowSectorsResponse {
    date: string | null
    market_scope: string
    note?: string
    rows: MoneyFlowSectorRow[]
}

export interface MoneyFlowSectorDetailResponse {
    date: string | null
    market_scope: string
    icb_code: string | null
    rows: MoneyFlowStockRow[]
}

export interface MoneyFlowTopSummary {
    total_buy: number | null
    total_sell: number | null
    net: number | null
    total_buy_volume: number | null
    total_sell_volume: number | null
    net_volume: number | null
    net_buy_count?: number
    total_stocks?: number
}

export interface MoneyFlowTopRow {
    symbol: string
    company_name: string | null
    company_name_en: string | null
    company_name_cn: string | null
    company_name_tw: string | null
    rank: number | null
    buy_value: number | null
    sell_value: number | null
    net_value: number | null
    buy_volume: number | null
    sell_volume: number | null
    net_volume: number | null
    pct_change: number | null
    total_value: number | null
    match_price: number | null
    ref_price: number | null
}

export interface MoneyFlowTopResponse {
    date: string | null
    market_scope: string
    note?: string
    summary: MoneyFlowTopSummary
    top_buy: MoneyFlowTopRow[]
    top_sell: MoneyFlowTopRow[]
}

// ---------------------------------------------------------------------------
// API call
// ---------------------------------------------------------------------------

export async function fetchMoneyFlowOverview(
    date?: string
): Promise<MoneyFlowOverviewResponse> {
    const response = await apiClient.get<MoneyFlowOverviewResponse>(
        '/statistics/moneyflow/overview/',
        { params: date ? { date } : {} }
    )
    return response.data
}

export async function fetchMoneyFlowDates(): Promise<MoneyFlowDatesResponse> {
    const response = await apiClient.get<MoneyFlowDatesResponse>('/statistics/moneyflow/dates/')
    return response.data
}

export async function fetchMoneyFlowSectors(date?: string): Promise<MoneyFlowSectorsResponse> {
    const response = await apiClient.get<MoneyFlowSectorsResponse>(
        '/statistics/moneyflow/sectors/',
        { params: date ? { date } : {} }
    )
    return response.data
}

export async function fetchMoneyFlowSectorDetail(
    icbCode: string,
    date?: string
): Promise<MoneyFlowSectorDetailResponse> {
    const response = await apiClient.get<MoneyFlowSectorDetailResponse>(
        '/statistics/moneyflow/sector-detail/',
        { params: { icb_code: icbCode, ...(date ? { date } : {}) } }
    )
    return response.data
}

export async function fetchMoneyFlowForeign(date?: string): Promise<MoneyFlowTopResponse> {
    const response = await apiClient.get<MoneyFlowTopResponse>(
        '/statistics/moneyflow/foreign/',
        { params: date ? { date } : {} }
    )
    return response.data
}

export async function fetchMoneyFlowProprietary(date?: string): Promise<MoneyFlowTopResponse> {
    const response = await apiClient.get<MoneyFlowTopResponse>(
        '/statistics/moneyflow/proprietary/',
        { params: date ? { date } : {} }
    )
    return response.data
}
