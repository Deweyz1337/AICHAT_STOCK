import type { FilterParams } from "../../../types/stock";

export type ThemePresetMode = "theme" | "manual";

export type ThemeUniverseMode = "all" | "basket" | "icb" | "basket_or_icb";

export interface ThemeBasket {
    id: string;
    labelKey: string;
    tickers: string[];
    source: string;
    asOf: string;
    updatePolicy: string;
}

export interface ThemeHardFilters {
    minMarketCapVnd?: number;
    minAvgTradeValue30dVnd?: number;
    requirePositiveProfit?: boolean;
    minRoePct?: number;
    maxPb?: number;
    maxPe?: number;
    maxDebtEquity?: number;
    minRevenueGrowthPct?: number;
    minProfitGrowthPct?: number;
    minDividendYieldPct?: number;
    minDividendYearsPaid3y?: number;
    maxPayoutRatioPct?: number;
    maxValuationDiscountTo3yMedianPct?: number;
    minValuationObservationDays3y?: number;
    minForeignRoomPct?: number;
    exchangeIn?: string[];
}

export interface ThemeScoreWeights {
    marketCap?: number;
    liquidity?: number;
    foreignRoom?: number;
    dividendYield?: number;
    dividendConsistency?: number;
    roe?: number;
    roa?: number;
    earningsGrowth?: number;
    revenueGrowth?: number;
    marginQuality?: number;
    valuationDiscount?: number;
    balanceSheetQuality?: number;
    momentum?: number;
    basketPriority?: number;
}

export interface ThemePresetSegment {
    id: string;
    labelKey: string;
    descriptionKey: string;
    universe: {
        mode: ThemeUniverseMode;
        basketIds?: string[];
        icbLevel1Ids?: string[];
        icbLevel2Ids?: string[];
        icbLevel3Ids?: string[];
        icbLevel4Ids?: string[];
    };
    hardFilters: ThemeHardFilters;
    scoreWeights: ThemeScoreWeights;
    defaultOrdering: "theme_score" | "-market_cap" | "-avg_trade_value_30d" | string;
    requiredColumns: string[];
    explanationKeys: string[];
    requiredCapabilities?: string[];
}

export interface ThemePreset {
    id: string;
    labelKey: string;
    descriptionKey: string;
    sourceNoteKey: string;
    segments: ThemePresetSegment[];
}

export interface ThemeQueryPlan {
    params: FilterParams;
    tickers?: string[];
    postFilters: ThemeHardFilters;
    requiredColumns: string[];
    defaultOrdering: string;
    disabledReason?: string;
}

export interface ThemeScoredStock {
    ticker: string;
    theme_score: number;
    reasons: string[];
}
