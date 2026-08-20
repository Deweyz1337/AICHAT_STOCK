import type { ThemePreset, ThemePresetSegment } from "./types";

const baseColumns = ["ticker", "marketCap", "avgTradeValue30d", "themeScore"];

const segment = (input: ThemePresetSegment): ThemePresetSegment => input;

export const THEME_PRESETS: ThemePreset[] = [
    {
        id: "high_cash_dividend",
        labelKey: "theme.highCashDividend.title",
        descriptionKey: "theme.highCashDividend.description",
        sourceNoteKey: "theme.highCashDividend.source",
        segments: [
            segment({
                id: "default",
                labelKey: "theme.segment.default",
                descriptionKey: "theme.highCashDividend.description",
                universe: { mode: "all" },
                hardFilters: {
                    minDividendYieldPct: 5,
                    minDividendYearsPaid3y: 2,
                    requirePositiveProfit: true,
                    minRoePct: 8,
                    minAvgTradeValue30dVnd: 3_000_000_000,
                },
                scoreWeights: { dividendYield: 0.4, dividendConsistency: 0.25, roe: 0.2, liquidity: 0.15 },
                defaultOrdering: "theme_score",
                requiredColumns: ["ticker", "dividendYield", "dividendYearsPaid3y", "cashDividendTtmPerShare", "roe", "marketCap", "avgTradeValue30d", "themeScore"],
                explanationKeys: ["dividendYield", "dividendConsistency", "roe", "liquidity"],
            }),
        ],
    },
    {
        id: "ftse_upgrade",
        labelKey: "theme.ftseUpgrade.title",
        descriptionKey: "theme.ftseUpgrade.description",
        sourceNoteKey: "theme.ftseUpgrade.source",
        segments: [
            segment({
                id: "ftse_direct",
                labelKey: "theme.ftseUpgrade.direct",
                descriptionKey: "theme.ftseUpgrade.directDescription",
                universe: { mode: "basket", basketIds: ["ftse_eligible_2026_watchlist"] },
                hardFilters: { minMarketCapVnd: 10_000_000_000_000, minAvgTradeValue30dVnd: 20_000_000_000, exchangeIn: ["HOSE", "HNX", "UPCOM"] },
                scoreWeights: { marketCap: 0.35, liquidity: 0.3, foreignRoom: 0.2, momentum: 0.15 },
                defaultOrdering: "theme_score",
                requiredColumns: [...baseColumns, "foreignRoomPct", "foreignOwnershipPct", "freeFloatRate"],
                explanationKeys: ["basketPriority", "marketCap", "liquidity", "foreignRoom"],
            }),
            segment({
                id: "ftse_banks",
                labelKey: "theme.ftseUpgrade.banks",
                descriptionKey: "theme.ftseUpgrade.banksDescription",
                universe: { mode: "basket_or_icb", basketIds: ["vietnam_listed_banks_liquid"] },
                hardFilters: { minMarketCapVnd: 15_000_000_000_000, minAvgTradeValue30dVnd: 10_000_000_000, minRoePct: 10 },
                scoreWeights: { marketCap: 0.2, liquidity: 0.2, roe: 0.25, earningsGrowth: 0.2, valuationDiscount: 0.15 },
                defaultOrdering: "theme_score",
                requiredColumns: [...baseColumns, "roe", "pb", "profitGrowth"],
                explanationKeys: ["marketCap", "liquidity", "roe", "profitGrowth"],
            }),
            segment({
                id: "ftse_securities",
                labelKey: "theme.ftseUpgrade.securities",
                descriptionKey: "theme.ftseUpgrade.securitiesDescription",
                universe: { mode: "basket_or_icb", basketIds: ["vietnam_securities_liquid"] },
                hardFilters: { minAvgTradeValue30dVnd: 5_000_000_000, requirePositiveProfit: true, minRoePct: 5 },
                scoreWeights: { liquidity: 0.35, earningsGrowth: 0.25, roe: 0.2, valuationDiscount: 0.1, momentum: 0.1 },
                defaultOrdering: "theme_score",
                requiredColumns: ["ticker", "avgTradeValue30d", "roe", "pb", "profitGrowth", "themeScore"],
                explanationKeys: ["liquidity", "profitGrowth", "roe"],
            }),
        ],
    },
    {
        id: "public_investment_infrastructure",
        labelKey: "theme.publicInvestment.title",
        descriptionKey: "theme.publicInvestment.description",
        sourceNoteKey: "theme.publicInvestment.source",
        segments: [
            segment({
                id: "default",
                labelKey: "theme.segment.default",
                descriptionKey: "theme.publicInvestment.description",
                universe: { mode: "basket_or_icb", basketIds: ["public_investment_contractors", "construction_materials"] },
                hardFilters: { minAvgTradeValue30dVnd: 3_000_000_000, requirePositiveProfit: true, maxDebtEquity: 2.5 },
                scoreWeights: { earningsGrowth: 0.25, revenueGrowth: 0.2, valuationDiscount: 0.2, roe: 0.15, liquidity: 0.1, momentum: 0.1 },
                defaultOrdering: "theme_score",
                requiredColumns: [...baseColumns, "revenueGrowth", "profitGrowth", "roe", "debtEquity"],
                explanationKeys: ["basketPriority", "profitGrowth", "revenueGrowth", "debtEquity"],
            }),
        ],
    },
    {
        id: "fdi_industrial_logistics",
        labelKey: "theme.fdiIndustrial.title",
        descriptionKey: "theme.fdiIndustrial.description",
        sourceNoteKey: "theme.fdiIndustrial.source",
        segments: [
            segment({
                id: "default",
                labelKey: "theme.segment.default",
                descriptionKey: "theme.fdiIndustrial.description",
                universe: { mode: "basket_or_icb", basketIds: ["industrial_parks", "ports_logistics", "industrial_support"] },
                hardFilters: { minAvgTradeValue30dVnd: 3_000_000_000, requirePositiveProfit: true, minRoePct: 5 },
                scoreWeights: { basketPriority: 0.2, earningsGrowth: 0.25, valuationDiscount: 0.2, roe: 0.15, liquidity: 0.1, momentum: 0.1 },
                defaultOrdering: "theme_score",
                requiredColumns: [...baseColumns, "roe", "profitGrowth", "pb"],
                explanationKeys: ["basketPriority", "profitGrowth", "roe", "liquidity"],
            }),
        ],
    },
    {
        id: "domestic_consumption_selective",
        labelKey: "theme.domesticConsumption.title",
        descriptionKey: "theme.domesticConsumption.description",
        sourceNoteKey: "theme.domesticConsumption.source",
        segments: [
            segment({
                id: "default",
                labelKey: "theme.segment.default",
                descriptionKey: "theme.domesticConsumption.description",
                universe: { mode: "basket_or_icb", basketIds: ["domestic_consumption"] },
                hardFilters: { minAvgTradeValue30dVnd: 3_000_000_000, requirePositiveProfit: true, minRoePct: 8, minRevenueGrowthPct: 0 },
                scoreWeights: { revenueGrowth: 0.25, earningsGrowth: 0.25, marginQuality: 0.2, roe: 0.15, valuationDiscount: 0.15 },
                defaultOrdering: "theme_score",
                requiredColumns: ["ticker", "revenueGrowth", "profitGrowth", "grossMargin", "netMargin", "roe", "pe", "themeScore"],
                explanationKeys: ["revenueGrowth", "profitGrowth", "marginQuality", "roe"],
            }),
        ],
    },
    {
        id: "power_energy_equipment",
        labelKey: "theme.powerEnergy.title",
        descriptionKey: "theme.powerEnergy.description",
        sourceNoteKey: "theme.powerEnergy.source",
        segments: [
            segment({
                id: "default",
                labelKey: "theme.segment.default",
                descriptionKey: "theme.powerEnergy.description",
                universe: { mode: "basket_or_icb", basketIds: ["electrical_equipment_grid", "stable_power", "selective_renewables"] },
                hardFilters: { requirePositiveProfit: true, minRoePct: 5, minAvgTradeValue30dVnd: 2_000_000_000, maxDebtEquity: 2.5 },
                scoreWeights: { earningsGrowth: 0.25, roe: 0.2, balanceSheetQuality: 0.2, valuationDiscount: 0.15, liquidity: 0.1, momentum: 0.1 },
                defaultOrdering: "theme_score",
                requiredColumns: ["ticker", "profitGrowth", "roe", "debtEquity", "pb", "avgTradeValue30d", "themeScore"],
                explanationKeys: ["profitGrowth", "roe", "debtEquity", "liquidity"],
            }),
        ],
    },
    {
        id: "valuation_below_3y_average",
        labelKey: "theme.valuationBelow3y.title",
        descriptionKey: "theme.valuationBelow3y.description",
        sourceNoteKey: "theme.valuationBelow3y.source",
        segments: [
            segment({
                id: "default",
                labelKey: "theme.segment.default",
                descriptionKey: "theme.valuationBelow3y.description",
                universe: { mode: "all" },
                hardFilters: {
                    maxValuationDiscountTo3yMedianPct: -20,
                    minValuationObservationDays3y: 250,
                    requirePositiveProfit: true,
                    minRoePct: 8,
                    minAvgTradeValue30dVnd: 3_000_000_000,
                },
                scoreWeights: { valuationDiscount: 0.4, roe: 0.25, earningsGrowth: 0.2, liquidity: 0.15 },
                defaultOrdering: "theme_score",
                requiredColumns: ["ticker", "pe", "peMedian3y", "pb", "pbMedian3y", "valuationDiscount3yPct", "roe", "profitGrowth", "themeScore"],
                explanationKeys: ["valuationDiscount", "roe", "profitGrowth", "liquidity"],
            }),
        ],
    },
];

export function getThemePreset(id: string): ThemePreset | undefined {
    return THEME_PRESETS.find((preset) => preset.id === id);
}

export function getThemeSegment(presetId: string, segmentId = "default"): ThemePresetSegment | undefined {
    return getThemePreset(presetId)?.segments.find((segmentItem) => segmentItem.id === segmentId);
}

export function getThemeRequiredColumns(presetId: string, segmentId = "default"): string[] {
    return getThemeSegment(presetId, segmentId)?.requiredColumns ?? [];
}

export function isThemeDisabled(preset: ThemePreset, availableCapabilities: Set<string>): boolean {
    return preset.segments.every((presetSegment) =>
        (presetSegment.requiredCapabilities ?? []).some((capability) => !availableCapabilities.has(capability)),
    );
}
