import type { DailyCandle } from '../hooks/useDailyCandles';

export type CandleTimeframe = '1D' | '1W' | '1M' | '3M' | '1Y' | 'All';

/**
 * Aggregate daily candles into higher timeframes
 */
export function aggregateCandles(
    candles: DailyCandle[],
    timeframe: CandleTimeframe
): DailyCandle[] {
    if (timeframe === '1D' || timeframe === 'All' || candles.length === 0) {
        return candles;
    }

    // Sort by date ascending for correct aggregation
    const sorted = [...candles].sort((a, b) =>
        new Date(a.date).getTime() - new Date(b.date).getTime()
    );

    const groups = new Map<string, DailyCandle[]>();

    for (const candle of sorted) {
        const key = getGroupKey(candle.date, timeframe);
        if (!groups.has(key)) {
            groups.set(key, []);
        }
        groups.get(key)!.push(candle);
    }

    const aggregated: DailyCandle[] = [];

    for (const [, group] of groups) {
        if (group.length === 0) continue;

        // Use the last date in the group as the candle date
        const lastCandle = group[group.length - 1];
        const firstCandle = group[0];

        aggregated.push({
            id: firstCandle.id,
            ticker: firstCandle.ticker,
            date: lastCandle.date, // Use end date of period
            open: firstCandle.open, // Open of first candle
            high: Math.max(...group.map(c => Number(c.high))),
            low: Math.min(...group.map(c => Number(c.low))),
            close: lastCandle.close, // Close of last candle
            volume: group.reduce((sum, c) => sum + Number(c.volume || 0), 0),
        });
    }

    // Return sorted by date ascending (for chart display)
    return aggregated.sort((a, b) =>
        new Date(a.date).getTime() - new Date(b.date).getTime()
    );
}

function getGroupKey(dateStr: string, timeframe: CandleTimeframe): string {
    const date = new Date(dateStr);
    const year = date.getFullYear();
    const month = date.getMonth();

    switch (timeframe) {
        case '1W': {
            // ISO week number
            const firstDayOfYear = new Date(year, 0, 1);
            const dayOfYear = Math.floor(
                (date.getTime() - firstDayOfYear.getTime()) / (24 * 60 * 60 * 1000)
            );
            const weekNumber = Math.ceil((dayOfYear + firstDayOfYear.getDay() + 1) / 7);
            return `${year}-W${weekNumber.toString().padStart(2, '0')}`;
        }
        case '1M': {
            return `${year}-${(month + 1).toString().padStart(2, '0')}`;
        }
        case '3M': {
            const quarter = Math.floor(month / 3) + 1;
            return `${year}-Q${quarter}`;
        }
        case '1Y': {
            return `${year}`;
        }
        default:
            return dateStr;
    }
}
