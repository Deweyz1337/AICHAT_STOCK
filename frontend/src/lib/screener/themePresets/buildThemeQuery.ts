import type { FilterParams } from "../../../types/stock";
import { getBasketTickers } from "./baskets";
import { getThemeSegment } from "./presets";
import type { ThemeHardFilters, ThemeQueryPlan } from "./types";

const setRangeMin = (params: FilterParams, key: keyof FilterParams, value: number | undefined) => {
    if (value !== undefined) (params[key] as number | undefined) = value;
};

export function canonicalTickerList(tickers: string[]): string[] {
    return Array.from(new Set(tickers.map((ticker) => ticker.trim().toUpperCase()).filter(Boolean))).sort();
}

export function mapHardFiltersToParams(filters: ThemeHardFilters): FilterParams {
    const params: FilterParams = {};

    setRangeMin(params, "market_cap_min", filters.minMarketCapVnd);
    setRangeMin(params, "avg_trade_value_30d_min", filters.minAvgTradeValue30dVnd);
    setRangeMin(params, "roe_min", filters.minRoePct);
    setRangeMin(params, "revenue_growth_min", filters.minRevenueGrowthPct);
    setRangeMin(params, "profit_growth_min", filters.minProfitGrowthPct);
    setRangeMin(params, "div_yield_min", filters.minDividendYieldPct);
    setRangeMin(params, "valuation_obs_3y_min", filters.minValuationObservationDays3y);

    if (filters.maxPb !== undefined) params.pb_ratio_max = filters.maxPb;
    if (filters.maxPe !== undefined) params.pe_ratio_max = filters.maxPe;
    if (filters.maxDebtEquity !== undefined) params.debt_equity_max = filters.maxDebtEquity;
    if (filters.maxValuationDiscountTo3yMedianPct !== undefined) {
        params.valuation_discount_3y_pct_max = filters.maxValuationDiscountTo3yMedianPct;
    }
    if (filters.exchangeIn?.length) params.exchange__in = filters.exchangeIn.join(",");

    return params;
}

export function buildThemeQuery(presetId: string, segmentId = "default", availableCapabilities = new Set<string>()): ThemeQueryPlan {
    const presetSegment = getThemeSegment(presetId, segmentId);
    if (!presetSegment) {
        return {
            params: {},
            postFilters: {},
            requiredColumns: [],
            defaultOrdering: "ticker",
            disabledReason: "theme.unavailable",
        };
    }

    const missingCapability = (presetSegment.requiredCapabilities ?? []).find((capability) => !availableCapabilities.has(capability));
    if (missingCapability) {
        return {
            params: {},
            postFilters: presetSegment.hardFilters,
            requiredColumns: presetSegment.requiredColumns,
            defaultOrdering: presetSegment.defaultOrdering,
            disabledReason: `theme.capability.${missingCapability}.missing`,
        };
    }

    const tickers = canonicalTickerList(getBasketTickers(presetSegment.universe.basketIds));
    const params = mapHardFiltersToParams(presetSegment.hardFilters);

    if (tickers.length) {
        params.ticker__in = tickers.join(",");
        params.limit = 2000;
    }

    return {
        params,
        tickers: tickers.length ? tickers : undefined,
        postFilters: presetSegment.hardFilters,
        requiredColumns: presetSegment.requiredColumns,
        defaultOrdering: presetSegment.defaultOrdering,
    };
}
