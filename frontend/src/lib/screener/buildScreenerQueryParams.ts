import type { RangeFilter } from "../store/filterStore";
import type { BBFilter, FilterParams, MACDFilter, MAFilter, PriceChangeFilter } from "../../types/stock";

export interface ScreenerFilterSnapshot {
    exchange?: string[];
    peFilter?: RangeFilter;
    pbFilter?: RangeFilter;
    roeFilter?: RangeFilter;
    roaFilter?: RangeFilter;
    marketCapFilter?: RangeFilter;
    volumeFilter?: RangeFilter;
    priceChangeFilter?: PriceChangeFilter;
    freeFloatFilter?: RangeFilter;
    rsiFilter?: RangeFilter;
    maFilter?: MAFilter;
    macdFilter?: MACDFilter;
    bbFilter?: BBFilter;
    epsFilter?: RangeFilter;
    psFilter?: RangeFilter;
    evEbitdaFilter?: RangeFilter;
    pegFilter?: RangeFilter;
    debtEquityFilter?: RangeFilter;
    grossMarginFilter?: RangeFilter;
    netMarginFilter?: RangeFilter;
    revenueGrowthFilter?: RangeFilter;
    profitGrowthFilter?: RangeFilter;
    currentRatioFilter?: RangeFilter;
    dividendYieldFilter?: RangeFilter;
    icb_level1?: string;
    icb_level2?: string;
    icb_level3?: string;
    icb_level4?: string;
}

const applyRange = (
    params: FilterParams,
    filter: RangeFilter | undefined,
    minKey: keyof FilterParams,
    maxKey: keyof FilterParams,
) => {
    if (filter?.min !== undefined) {
        (params[minKey] as number | undefined) = filter.min;
    }
    if (filter?.max !== undefined) {
        (params[maxKey] as number | undefined) = filter.max;
    }
};

export function buildScreenerQueryParams(filters: ScreenerFilterSnapshot): FilterParams {
    const params: FilterParams = {};

    if (filters.exchange?.length) params.exchange__in = filters.exchange.join(",");
    applyRange(params, filters.peFilter, "pe_ratio_min", "pe_ratio_max");
    applyRange(params, filters.pbFilter, "pb_ratio_min", "pb_ratio_max");
    applyRange(params, filters.roeFilter, "roe_min", "roe_max");
    applyRange(params, filters.roaFilter, "roa_min", "roa_max");
    applyRange(params, filters.marketCapFilter, "market_cap_min", "market_cap_max");
    applyRange(params, filters.volumeFilter, "vol_min", "vol_max");

    if (filters.priceChangeFilter) {
        params.chg_period = filters.priceChangeFilter.period;
        if (filters.priceChangeFilter.min !== undefined) params.chg_min = filters.priceChangeFilter.min;
        if (filters.priceChangeFilter.max !== undefined) params.chg_max = filters.priceChangeFilter.max;
    }

    applyRange(params, filters.freeFloatFilter, "ff_min", "ff_max");
    applyRange(params, filters.rsiFilter, "rsi_min", "rsi_max");
    if (filters.maFilter) {
        params.ma_type = filters.maFilter.type;
        params.ma_dir = filters.maFilter.direction;
    }
    if (filters.macdFilter) params.macd_signal = filters.macdFilter.signal;
    if (filters.bbFilter) params.bb_pos = filters.bbFilter.position;

    applyRange(params, filters.epsFilter, "eps_min", "eps_max");
    applyRange(params, filters.psFilter, "ps_min", "ps_max");
    applyRange(params, filters.evEbitdaFilter, "ev_ebitda_min", "ev_ebitda_max");
    applyRange(params, filters.pegFilter, "peg_min", "peg_max");
    applyRange(params, filters.debtEquityFilter, "debt_equity_min", "debt_equity_max");
    applyRange(params, filters.grossMarginFilter, "gross_margin_min", "gross_margin_max");
    applyRange(params, filters.netMarginFilter, "net_margin_min", "net_margin_max");
    applyRange(params, filters.revenueGrowthFilter, "revenue_growth_min", "revenue_growth_max");
    applyRange(params, filters.profitGrowthFilter, "profit_growth_min", "profit_growth_max");
    applyRange(params, filters.currentRatioFilter, "current_ratio_min", "current_ratio_max");
    applyRange(params, filters.dividendYieldFilter, "div_yield_min", "div_yield_max");

    if (filters.icb_level1) params.icb_level1 = filters.icb_level1;
    if (filters.icb_level2) params.icb_level2 = filters.icb_level2;
    if (filters.icb_level3) params.icb_level3 = filters.icb_level3;
    if (filters.icb_level4) params.icb_level4 = filters.icb_level4;

    return params;
}
