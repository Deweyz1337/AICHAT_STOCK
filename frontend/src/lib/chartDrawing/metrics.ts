import type { ChartDrawingPoint, ChartDrawingTool } from './drawingHistory';

export interface MeasureStats {
    bars: number;
    priceDelta: number;
    percentDelta: number;
}

export interface PositionStats {
    entry: number;
    target: number;
    stop: number;
    riskReward: number;
}

export function getMeasureStats(start: ChartDrawingPoint, end: ChartDrawingPoint): MeasureStats {
    const priceDelta = end.price - start.price;
    return {
        bars: Math.round(Math.abs(end.logical - start.logical)),
        priceDelta,
        percentDelta: start.price === 0 ? 0 : (priceDelta / start.price) * 100,
    };
}

export function getPositionStats(
    start: ChartDrawingPoint,
    end: ChartDrawingPoint,
    kind: Extract<ChartDrawingTool, 'long-position' | 'short-position'>,
): PositionStats {
    const entry = start.price;
    const target = end.price;
    const reward = Math.abs(target - entry);
    const stop = kind === 'long-position'
        ? entry - reward / 2
        : entry + reward / 2;
    const risk = Math.abs(entry - stop);
    return {
        entry,
        target,
        stop,
        riskReward: risk === 0 ? 0 : reward / risk,
    };
}
