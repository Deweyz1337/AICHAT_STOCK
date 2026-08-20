import { apiClient } from './client'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface ContractInfo {
    contract_code: string
    close_price: number | null
    reference_price: number | null
    change: number | null
    pct_change: number | null
    volume: number | null
    open_interest: number | null
    foreign_buy: number | null
    foreign_sell: number | null
    foreign_net: number | null
}

export interface BasisOiPoint {
    date: string
    futures_close: number | null
    vn30_spot: number | null
    basis: number | null
    open_interest: number | null
    volume: number | null
}

export interface ForeignFuturesFlowPoint {
    date: string
    buy: number | null
    sell: number | null
    net: number | null
}

export interface DerivativesOverviewResponse {
    date: string | null
    contract_header: ContractInfo | null
    contracts: ContractInfo[]
    basis_oi: BasisOiPoint[]
    foreign_flow: ForeignFuturesFlowPoint[]
}

export interface VolumeProfilePoint {
    price: number | null
    buy_volume: number | null
    sell_volume: number | null
    total_volume: number | null
}

export interface VolumeProfileResponse {
    date: string | null
    contract_code: string
    poc_price: number | null
    profile: VolumeProfilePoint[]
}

export interface StatisticsDatesResponse {
    intraday: string[]
    trading: string[]
    derivatives: string[]
}

// ---------------------------------------------------------------------------
// API calls
// ---------------------------------------------------------------------------

export async function fetchDerivativesOverview(
    date?: string
): Promise<DerivativesOverviewResponse> {
    const response = await apiClient.get<DerivativesOverviewResponse>(
        '/statistics/derivatives/overview/',
        { params: date ? { date } : {} }
    )
    return response.data
}

export async function fetchVolumeProfile(
    contract: string,
    date?: string
): Promise<VolumeProfileResponse> {
    const response = await apiClient.get<VolumeProfileResponse>(
        '/statistics/derivatives/volume-profile/',
        { params: { contract, ...(date ? { date } : {}) } }
    )
    return response.data
}

export async function fetchStatisticsDates(): Promise<StatisticsDatesResponse> {
    const response = await apiClient.get<StatisticsDatesResponse>(
        '/statistics/dates/'
    )
    return response.data
}
