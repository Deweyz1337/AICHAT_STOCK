// === New filter types for screener enhancement ===

export type PriceChangePeriod = '1d' | '1w' | '1m' | '6m' | '1y' | '3y'

export interface PriceChangeFilter {
    period: PriceChangePeriod
    min?: number
    max?: number
}

export type MAType = 'SMA_20' | 'SMA_50' | 'EMA_20'
export type MADirection = 'above' | 'below'

export interface MAFilter {
    type: MAType
    direction: MADirection
}

export type MACDSignal = 'bullish' | 'bearish'

export interface MACDFilter {
    signal: MACDSignal
}

export type BBPosition = 'above_upper' | 'below_lower' | 'between'

export interface BBFilter {
    position: BBPosition
}

export interface FilterPreset {
    id: string
    name: string
    filters: Record<string, unknown>
    createdAt: number
}

// === End new filter types ===

// Stock data types matching API response
export interface Stock {
    ticker: string
    name: string
    name_en?: string | null
    name_cn?: string | null
    name_tw?: string | null
    names?: {
        vn?: string | null
        en?: string | null
        cn?: string | null
        tw?: string | null
    } | null
    exchange: string
    sector_name: string | null
    sector_code: string | null
    market_cap: string | null
    pe_ratio: string | null
    pb_ratio: string | null
    valuation_pe_ttm?: string | null
    valuation_pb?: string | null
    pe_median_3y?: string | null
    pb_median_3y?: string | null
    pe_obs_3y?: number | null
    pb_obs_3y?: number | null
    pe_discount_3y_pct?: string | null
    pb_discount_3y_pct?: string | null
    valuation_discount_3y_pct?: string | null
    roe: string | null
    roa: string | null
    eps?: string | null
    ps?: string | null
    ev_ebitda?: string | null
    peg?: string | null
    debt_equity?: string | null
    gross_margin?: string | null
    net_margin?: string | null
    revenue_growth?: string | null
    profit_growth?: string | null
    current_ratio?: string | null
    change_1d: number | null
    change_1w: number | null
    change_1m: number | null
    change_6m: number | null
    change_1y: number | null
    change_3y: number | null
    free_float: string | null
    free_float_rate?: string | null
    free_float_shares: number | null
    outstanding_shares?: number | null
    foreign_room?: string | null
    foreign_room_pct?: string | null
    foreign_ownership_pct?: string | null
    max_foreign_pct?: string | null
    trade_value?: number | null
    avg_trade_value_30d?: number | null
    deal_value?: number | null
    turnover_rate?: number | null
    free_float_turnover_rate?: number | null
    amplitude?: number | null
    change_5d?: number | null
    rsi_14?: number | null
    ma_value?: number | null
    macd_line?: number | null
    macd_signal_line?: number | null
    bb_position?: BBPosition | null
    volume: number | null
    avg_volume_30d: number | null
    dividend_yield?: string | null
    cash_dividend_ttm_per_share?: string | null
    dividend_years_paid_3y?: number | null
    icb_level1?: ICBLevel | null
    icb_level2?: ICBLevel | null
    icb_level3?: ICBLevel | null
    icb_level4?: ICBLevel | null
}

export interface ICBLevel {
    id: string | number
    code: string | number
    name: string
    name_en?: string | null
    name_cn?: string | null
    name_tw?: string | null
    names?: {
        vn?: string | null
        en?: string | null
        cn?: string | null
        tw?: string | null
    } | null
}

export type StocksResponse =
    | Stock[]
    | {
          count?: number
          next?: string | null
          previous?: string | null
          results: Stock[]
      }

export interface FilterParams {
    exchange?: string
    exchange__in?: string
    sector__code?: string
    industry__code?: string
    industry__code__in?: string
    icb_level1?: string
    icb_level2?: string
    icb_level3?: string
    icb_level4?: string
    ticker__in?: string
    limit?: number
    pe_ratio_min?: number
    pe_ratio_max?: number
    pb_ratio_min?: number
    pb_ratio_max?: number
    market_cap_min?: number
    market_cap_max?: number
    roe_min?: number
    roe_max?: number
    roa_min?: number
    roa_max?: number
    vol_min?: number
    vol_max?: number
    avg_trade_value_30d_min?: number
    avg_trade_value_30d_max?: number
    chg_period?: PriceChangePeriod
    chg_min?: number
    chg_max?: number
    ff_min?: number
    ff_max?: number
    rsi_min?: number
    rsi_max?: number
    ma_type?: MAType
    ma_dir?: MADirection
    macd_signal?: MACDSignal
    bb_pos?: BBPosition
    eps_min?: number
    eps_max?: number
    ps_min?: number
    ps_max?: number
    ev_ebitda_min?: number
    ev_ebitda_max?: number
    peg_min?: number
    peg_max?: number
    debt_equity_min?: number
    debt_equity_max?: number
    gross_margin_min?: number
    gross_margin_max?: number
    net_margin_min?: number
    net_margin_max?: number
    revenue_growth_min?: number
    revenue_growth_max?: number
    profit_growth_min?: number
    profit_growth_max?: number
    current_ratio_min?: number
    current_ratio_max?: number
    div_yield_min?: number
    div_yield_max?: number
    valuation_discount_3y_pct_min?: number
    valuation_discount_3y_pct_max?: number
    valuation_obs_3y_min?: number
    valuation_obs_3y_max?: number
    search?: string
    ordering?: string
}
