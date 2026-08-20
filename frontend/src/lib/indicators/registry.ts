import type { IndicatorCode, IndicatorDefinition } from './types';

export const INDICATOR_REGISTRY: Record<IndicatorCode, IndicatorDefinition> = {
    SMA: {
        code: 'SMA',
        label: 'SMA',
        labelKey: 'chart.indicator.name.SMA',
        panel: 'overlay',
        defaultParams: { period: 20 },
        seriesCost: 1,
    },
    EMA: {
        code: 'EMA',
        label: 'EMA',
        labelKey: 'chart.indicator.name.EMA',
        panel: 'overlay',
        defaultParams: { period: 50 },
        seriesCost: 1,
    },
    BB: {
        code: 'BB',
        label: 'Bollinger Bands',
        labelKey: 'chart.indicator.name.BB',
        panel: 'overlay',
        defaultParams: { period: 20, stdDev: 2 },
        seriesCost: 3,
    },
    RSI: {
        code: 'RSI',
        label: 'RSI',
        labelKey: 'chart.indicator.name.RSI',
        panel: 'sub',
        defaultParams: { period: 14 },
        seriesCost: 1,
    },
    MACD: {
        code: 'MACD',
        label: 'MACD',
        labelKey: 'chart.indicator.name.MACD',
        panel: 'sub',
        defaultParams: { fast: 12, slow: 26, signal: 9 },
        seriesCost: 3,
    },
    ATR: {
        code: 'ATR',
        label: 'ATR',
        labelKey: 'chart.indicator.name.ATR',
        panel: 'sub',
        defaultParams: { period: 14 },
        seriesCost: 1,
    },
};

export const INDICATOR_CODES = Object.keys(INDICATOR_REGISTRY) as IndicatorCode[];

export const DEFAULT_INDICATOR_COLORS: Record<IndicatorCode, string> = {
    SMA: '#facc15',
    EMA: '#38bdf8',
    BB: '#a78bfa',
    RSI: '#fb923c',
    MACD: '#38bdf8',
    ATR: '#2dd4bf',
};
