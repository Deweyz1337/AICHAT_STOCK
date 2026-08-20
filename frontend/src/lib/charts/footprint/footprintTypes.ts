import type { Time } from 'lightweight-charts'

export type FootprintMode = '1d' | '15m'
export type FootprintImbalance = 'buy' | 'sell' | 'neutral'

export interface FootprintCell {
    price: number
    buy: number
    sell: number
    total: number
    delta: number
    imbalance: FootprintImbalance
}

export interface FootprintBar {
    time: string
    open: number
    high: number
    low: number
    close: number
    buy_volume: number
    sell_volume: number
    total_volume: number
    delta: number
    poc_price: number | null
    cells: FootprintCell[]
}

export interface FootprintProfile {
    poc_price: number | null
    vah: number | null
    val: number | null
    buy_volume: number
    sell_volume: number
    total_volume: number
    delta: number
    profile: FootprintCell[]
}

export interface FootprintResponse {
    symbol: string
    date: string | null
    mode: FootprintMode
    interval_minutes: number
    sessions: number
    session_dates: string[]
    price_step: number | null
    bars: FootprintBar[]
    session_profile: FootprintProfile | null
}

export interface FootprintSeriesData {
    time: Time
    open: number
    high: number
    low: number
    close: number
    buyVolume: number
    sellVolume: number
    totalVolume: number
    delta: number
    pocPrice: number | null
    priceStep: number
    cells: FootprintCell[]
}

export interface FootprintSeriesOptions {
    cellBuyColor: string
    cellSellColor: string
    cellNeutralColor: string
    buyTextColor: string
    sellTextColor: string
    pocFillColor: string
    sideProfileColor: string
    deltaPositiveColor: string
    deltaNegativeColor: string
    gridColor: string
    textColor: string
    fontFamily: string
    minTextCellWidth: number
    minTextCellHeight: number
    imbalanceRatio: number
    showCellText: boolean
    showDeltaFooter: boolean
    showImbalance: boolean
    showSideProfile: boolean
}
