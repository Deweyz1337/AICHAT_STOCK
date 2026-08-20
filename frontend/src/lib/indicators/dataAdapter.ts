import type { DailyCandle } from '../hooks/useDailyCandles';
import type { IndicatorInputBar } from './types';

export function normalizeCandles(candles: DailyCandle[]): IndicatorInputBar[] {
    return candles
        .map((candle) => ({
            time: candle.date,
            open: Number(candle.open),
            high: Number(candle.high),
            low: Number(candle.low),
            close: Number(candle.close),
            volume: Number(candle.volume || 0),
        }))
        .filter((bar) =>
            Boolean(bar.time) &&
            Number.isFinite(bar.open) &&
            Number.isFinite(bar.high) &&
            Number.isFinite(bar.low) &&
            Number.isFinite(bar.close)
        );
}
