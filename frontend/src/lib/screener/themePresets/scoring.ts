import type { Stock } from "../../../types/stock";
import { getThemeSegment } from "./presets";
import type { ThemeScoredStock, ThemeScoreWeights } from "./types";

const clamp = (value: number, min = 0, max = 100) => Math.max(min, Math.min(max, value));

const asNumber = (value: unknown): number | null => {
    if (value === null || value === undefined || value === "") return null;
    const num = typeof value === "number" ? value : Number(value);
    return Number.isFinite(num) ? num : null;
};

const highScore = (value: unknown, max: number): number | null => {
    const num = asNumber(value);
    return num === null ? null : clamp((num / max) * 100);
};

const lowScore = (value: unknown, max: number): number | null => {
    const num = asNumber(value);
    return num === null ? null : clamp(100 - (num / max) * 100);
};

const metricScore = (stock: Stock, key: keyof ThemeScoreWeights): number | null => {
    switch (key) {
        case "marketCap":
            return highScore(stock.market_cap, 500_000_000_000_000);
        case "liquidity":
            return highScore(stock.avg_trade_value_30d ?? stock.trade_value, 500_000_000_000);
        case "foreignRoom":
            return highScore(stock.foreign_room_pct, 49);
        case "dividendYield":
            return highScore(stock.dividend_yield, 12);
        case "dividendConsistency":
            return highScore(stock.dividend_years_paid_3y, 3);
        case "roe":
            return highScore(stock.roe, 30);
        case "roa":
            return highScore(stock.roa, 10);
        case "earningsGrowth":
            return highScore(stock.profit_growth, 100);
        case "revenueGrowth":
            return highScore(stock.revenue_growth, 50);
        case "marginQuality":
            return highScore(stock.net_margin ?? stock.gross_margin, 30);
        case "valuationDiscount":
            if (asNumber(stock.valuation_discount_3y_pct) !== null) {
                return highScore(Math.max(0, -(asNumber(stock.valuation_discount_3y_pct) ?? 0)), 50);
            }
            return lowScore(stock.pe_ratio ?? stock.pb_ratio, 30);
        case "balanceSheetQuality":
            return lowScore(stock.debt_equity, 3);
        case "momentum":
            return highScore(stock.change_5d, 0.2);
        case "basketPriority":
            return 100;
        default:
            return null;
    }
};

export function scoreStockForTheme(stock: Stock, presetId: string, segmentId = "default"): ThemeScoredStock {
    const presetSegment = getThemeSegment(presetId, segmentId);
    if (!presetSegment) return { ticker: stock.ticker, theme_score: 0, reasons: [] };

    let weighted = 0;
    let weightTotal = 0;
    const reasons: string[] = [];

    for (const [key, weight] of Object.entries(presetSegment.scoreWeights) as [keyof ThemeScoreWeights, number][]) {
        const score = metricScore(stock, key);
        const normalized = score ?? 50;
        weighted += normalized * weight;
        weightTotal += weight;
        reasons.push(score === null ? `${key}:missing` : `${key}:${Math.round(normalized)}`);
    }

    return {
        ticker: stock.ticker,
        theme_score: weightTotal ? Math.round((weighted / weightTotal) * 100) / 100 : 0,
        reasons,
    };
}

export function scoreStocksForTheme(stocks: Stock[], presetId: string, segmentId = "default"): ThemeScoredStock[] {
    return stocks
        .map((stock) => scoreStockForTheme(stock, presetId, segmentId))
        .sort((a, b) => b.theme_score - a.theme_score || a.ticker.localeCompare(b.ticker));
}
