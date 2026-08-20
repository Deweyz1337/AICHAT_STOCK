import type { HistogramData, LineData, WhitespaceData } from 'lightweight-charts';
import type { IndicatorInputBar } from './types';

type NumberPoint = number | null;

function isPositiveInteger(value: number): boolean {
    return Number.isInteger(value) && value > 0;
}

function blank(time: string): WhitespaceData {
    return { time };
}

export function toLineData(bars: IndicatorInputBar[], values: NumberPoint[]): Array<LineData | WhitespaceData> {
    return bars.map((bar, index) => {
        const value = values[index];
        return value !== null && Number.isFinite(value)
            ? { time: bar.time, value }
            : blank(bar.time);
    });
}

export function toHistogramData(
    bars: IndicatorInputBar[],
    values: NumberPoint[],
    positiveColor = 'rgba(34, 197, 94, 0.55)',
    negativeColor = 'rgba(239, 68, 68, 0.55)'
): Array<HistogramData | WhitespaceData> {
    return bars.map((bar, index) => {
        const value = values[index];
        return value !== null && Number.isFinite(value)
            ? { time: bar.time, value, color: value >= 0 ? positiveColor : negativeColor }
            : blank(bar.time);
    });
}

export function calcSMA(values: number[], period: number): NumberPoint[] {
    if (!isPositiveInteger(period)) return values.map(() => null);
    const result: NumberPoint[] = values.map(() => null);
    let sum = 0;
    for (let index = 0; index < values.length; index += 1) {
        sum += values[index];
        if (index >= period) sum -= values[index - period];
        if (index >= period - 1) result[index] = sum / period;
    }
    return result;
}

export function calcEMA(values: number[], period: number): NumberPoint[] {
    if (!isPositiveInteger(period)) return values.map(() => null);
    const result: NumberPoint[] = values.map(() => null);
    const multiplier = 2 / (period + 1);
    let sum = 0;
    let ema: number | null = null;

    for (let index = 0; index < values.length; index += 1) {
        const value = values[index];
        if (index < period) sum += value;
        if (index === period - 1) {
            ema = sum / period;
            result[index] = ema;
            continue;
        }
        if (index >= period && ema !== null) {
            ema = (value - ema) * multiplier + ema;
            result[index] = ema;
        }
    }
    return result;
}

export function calcBBands(values: number[], period: number, stdDev: number): { middle: NumberPoint[]; upper: NumberPoint[]; lower: NumberPoint[] } {
    if (!isPositiveInteger(period) || !Number.isFinite(stdDev) || stdDev <= 0) {
        const empty = values.map(() => null);
        return { middle: empty, upper: empty, lower: empty };
    }

    const middle = calcSMA(values, period);
    const upper: NumberPoint[] = values.map(() => null);
    const lower: NumberPoint[] = values.map(() => null);

    for (let index = period - 1; index < values.length; index += 1) {
        const mean = middle[index];
        if (mean === null) continue;
        let variance = 0;
        for (let offset = index - period + 1; offset <= index; offset += 1) {
            variance += (values[offset] - mean) ** 2;
        }
        const deviation = Math.sqrt(variance / period);
        upper[index] = mean + deviation * stdDev;
        lower[index] = mean - deviation * stdDev;
    }
    return { middle, upper, lower };
}

export function calcRSI(values: number[], period: number): NumberPoint[] {
    if (!isPositiveInteger(period)) return values.map(() => null);
    const result: NumberPoint[] = values.map(() => null);
    if (values.length <= period) return result;

    let gainSum = 0;
    let lossSum = 0;
    for (let index = 1; index <= period; index += 1) {
        const change = values[index] - values[index - 1];
        if (change >= 0) gainSum += change;
        else lossSum += Math.abs(change);
    }

    let avgGain = gainSum / period;
    let avgLoss = lossSum / period;
    result[period] = rsiFromAverages(avgGain, avgLoss);

    for (let index = period + 1; index < values.length; index += 1) {
        const change = values[index] - values[index - 1];
        const gain = Math.max(change, 0);
        const loss = Math.max(-change, 0);
        avgGain = (avgGain * (period - 1) + gain) / period;
        avgLoss = (avgLoss * (period - 1) + loss) / period;
        result[index] = rsiFromAverages(avgGain, avgLoss);
    }
    return result;
}

function rsiFromAverages(avgGain: number, avgLoss: number): number {
    if (avgLoss === 0 && avgGain === 0) return 50;
    if (avgLoss === 0) return 100;
    const rs = avgGain / avgLoss;
    return 100 - 100 / (1 + rs);
}

export function calcMACD(values: number[], fast: number, slow: number, signal: number): { macd: NumberPoint[]; signal: NumberPoint[]; histogram: NumberPoint[] } {
    const empty = values.map(() => null);
    if (!isPositiveInteger(fast) || !isPositiveInteger(slow) || !isPositiveInteger(signal) || fast >= slow) {
        return { macd: empty, signal: empty, histogram: empty };
    }

    const fastEma = calcEMA(values, fast);
    const slowEma = calcEMA(values, slow);
    const macd: NumberPoint[] = values.map((_, index) => {
        const fastValue = fastEma[index];
        const slowValue = slowEma[index];
        return fastValue !== null && slowValue !== null ? fastValue - slowValue : null;
    });

    const compactMacd = macd.filter((value): value is number => value !== null);
    const compactSignal = calcEMA(compactMacd, signal);
    const signalLine: NumberPoint[] = values.map(() => null);
    let compactIndex = 0;
    for (let index = 0; index < macd.length; index += 1) {
        if (macd[index] === null) continue;
        signalLine[index] = compactSignal[compactIndex] ?? null;
        compactIndex += 1;
    }

    const histogram = macd.map((value, index) => {
        const signalValue = signalLine[index];
        return value !== null && signalValue !== null ? value - signalValue : null;
    });

    return { macd, signal: signalLine, histogram };
}

export function calcATR(bars: IndicatorInputBar[], period: number): NumberPoint[] {
    if (!isPositiveInteger(period)) return bars.map(() => null);
    const trueRanges = bars.map((bar, index) => {
        if (index === 0) return bar.high - bar.low;
        const prevClose = bars[index - 1].close;
        return Math.max(
            bar.high - bar.low,
            Math.abs(bar.high - prevClose),
            Math.abs(bar.low - prevClose)
        );
    });

    const result: NumberPoint[] = bars.map(() => null);
    if (trueRanges.length < period) return result;

    let atr = trueRanges.slice(0, period).reduce((sum, value) => sum + value, 0) / period;
    result[period - 1] = atr;
    for (let index = period; index < trueRanges.length; index += 1) {
        atr = (atr * (period - 1) + trueRanges[index]) / period;
        result[index] = atr;
    }
    return result;
}
