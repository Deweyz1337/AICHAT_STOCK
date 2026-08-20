import type { CandleTimeframe } from '../utils/candleAggregator';
import {
    calcATR,
    calcBBands,
    calcEMA,
    calcMACD,
    calcRSI,
    calcSMA,
    toHistogramData,
    toLineData,
} from './calculations';
import { normalizeCandles } from './dataAdapter';
import { DEFAULT_INDICATOR_COLORS, INDICATOR_REGISTRY } from './registry';
import type {
    IndicatorCode,
    IndicatorConfig,
    IndicatorEnableReason,
    IndicatorInputBar,
    IndicatorPane,
    IndicatorRenderPlan,
    IndicatorSeries,
    PriceMode,
} from './types';
import { MAX_ACTIVE_INDICATORS, MAX_INDICATOR_PANES, MAX_INDICATOR_SERIES } from './types';
import type { DailyCandle } from '../hooks/useDailyCandles';

let nextIndicatorId = 0;

export function createIndicatorConfig(
    code: IndicatorCode,
    priceMode: PriceMode,
    timeframe: CandleTimeframe,
    enabled = true
): IndicatorConfig {
    nextIndicatorId += 1;
    return {
        id: `${code.toLowerCase()}-${Date.now()}-${nextIndicatorId}`,
        code,
        enabled,
        params: { ...INDICATOR_REGISTRY[code].defaultParams },
        color: DEFAULT_INDICATOR_COLORS[code],
        priceMode,
        timeframe,
    };
}

export function createDefaultIndicatorConfigs(priceMode: PriceMode, timeframe: CandleTimeframe): IndicatorConfig[] {
    return [
        createIndicatorConfig('SMA', priceMode, timeframe, true),
        createIndicatorConfig('EMA', priceMode, timeframe, false),
        createIndicatorConfig('RSI', priceMode, timeframe, false),
    ];
}

export function normalizeIndicatorConfigs(
    configs: IndicatorConfig[],
    priceMode: PriceMode,
    timeframe: CandleTimeframe
): IndicatorConfig[] {
    return configs
        .filter((config) => isIndicatorCode(config.code))
        .map((config) => {
            const definition = INDICATOR_REGISTRY[config.code];
            const params = sanitizeParams(config.code, {
                ...definition.defaultParams,
                ...config.params,
            });
            return {
                ...config,
                enabled: Boolean(config.enabled),
                params,
                color: config.color || DEFAULT_INDICATOR_COLORS[config.code],
                priceMode,
                timeframe,
            };
        })
        .filter((config) => isValidConfig(config));
}

export function canEnableIndicator(
    configs: IndicatorConfig[],
    targetId?: string
): { ok: boolean; reason?: IndicatorEnableReason } {
    const activeConfigs = configs.filter((config) => config.enabled || config.id === targetId);
    if (activeConfigs.length > MAX_ACTIVE_INDICATORS) {
        return { ok: false, reason: { key: 'chart.indicator.limit.active', values: { count: MAX_ACTIVE_INDICATORS } } };
    }

    const seriesCost = activeConfigs.reduce((sum, config) => sum + INDICATOR_REGISTRY[config.code].seriesCost, 0);
    if (seriesCost > MAX_INDICATOR_SERIES) {
        return { ok: false, reason: { key: 'chart.indicator.limit.series', values: { count: MAX_INDICATOR_SERIES } } };
    }

    const subPaneCount = new Set(activeConfigs
        .filter((config) => INDICATOR_REGISTRY[config.code].panel === 'sub')
        .map((config) => config.id)).size;
    if (subPaneCount > MAX_INDICATOR_PANES) {
        return { ok: false, reason: { key: 'chart.indicator.limit.panes', values: { count: MAX_INDICATOR_PANES } } };
    }

    return { ok: true };
}

export function buildIndicatorRenderPlan(candles: DailyCandle[], configs: IndicatorConfig[]): IndicatorRenderPlan {
    const bars = normalizeCandles(candles);
    const activeConfigs = configs.filter((config) => config.enabled);
    const overlaySeries: IndicatorSeries[] = [];
    const panes: IndicatorPane[] = [];

    for (const config of activeConfigs) {
        const series = computeSeriesForConfig(bars, config);
        if (series.length === 0) continue;

        const definition = INDICATOR_REGISTRY[config.code];
        if (definition.panel === 'overlay') {
            overlaySeries.push(...series);
        } else {
            panes.push({
                id: `pane-${config.id}`,
                indicatorId: config.id,
                label: formatIndicatorLabel(config),
                series,
            });
        }
    }

    return {
        overlaySeries,
        panes,
        seriesCount: overlaySeries.length + panes.reduce((sum, pane) => sum + pane.series.length, 0),
        paneCount: panes.length,
    };
}

export function formatIndicatorLabel(config: IndicatorConfig): string {
    const params = config.params;
    switch (config.code) {
        case 'SMA':
        case 'EMA':
        case 'RSI':
        case 'ATR':
            return `${config.code}(${params.period})`;
        case 'BB':
            return `BB(${params.period}, ${params.stdDev})`;
        case 'MACD':
            return `MACD(${params.fast}, ${params.slow}, ${params.signal})`;
    }
}

export function sanitizeParams(code: IndicatorCode, rawParams: Record<string, number>): Record<string, number> {
    const defaults = INDICATOR_REGISTRY[code].defaultParams;
    const intParam = (name: string) => {
        const value = Number(rawParams[name]);
        return Number.isInteger(value) && value > 0 ? value : defaults[name];
    };
    const numberParam = (name: string) => {
        const value = Number(rawParams[name]);
        return Number.isFinite(value) && value > 0 ? value : defaults[name];
    };

    if (code === 'MACD') {
        const fast = intParam('fast');
        const slow = intParam('slow');
        return {
            fast,
            slow: slow > fast ? slow : defaults.slow,
            signal: intParam('signal'),
        };
    }
    if (code === 'BB') {
        return { period: intParam('period'), stdDev: numberParam('stdDev') };
    }
    return { period: intParam('period') };
}

function computeSeriesForConfig(bars: IndicatorInputBar[], config: IndicatorConfig): IndicatorSeries[] {
    if (bars.length === 0) return [];
    const close = bars.map((bar) => bar.close);
    const color = config.color || DEFAULT_INDICATOR_COLORS[config.code];
    const params = config.params;

    switch (config.code) {
        case 'SMA':
            return [lineSeries(config, formatIndicatorLabel(config), color, bars, calcSMA(close, params.period))];
        case 'EMA':
            return [lineSeries(config, formatIndicatorLabel(config), color, bars, calcEMA(close, params.period))];
        case 'BB': {
            const bands = calcBBands(close, params.period, params.stdDev);
            return [
                lineSeries(config, `${formatIndicatorLabel(config)} Upper`, '#c4b5fd', bars, bands.upper),
                lineSeries(config, `${formatIndicatorLabel(config)} Mid`, color, bars, bands.middle),
                lineSeries(config, `${formatIndicatorLabel(config)} Lower`, '#c4b5fd', bars, bands.lower),
            ];
        }
        case 'RSI':
            return [lineSeries(config, formatIndicatorLabel(config), color, bars, calcRSI(close, params.period))];
        case 'MACD': {
            const macd = calcMACD(close, params.fast, params.slow, params.signal);
            return [
                lineSeries(config, 'MACD', color, bars, macd.macd),
                lineSeries(config, 'Signal', '#f97316', bars, macd.signal),
                histogramSeries(config, 'Histogram', bars, macd.histogram),
            ];
        }
        case 'ATR':
            return [lineSeries(config, formatIndicatorLabel(config), color, bars, calcATR(bars, params.period))];
    }
}

function lineSeries(
    config: IndicatorConfig,
    label: string,
    color: string,
    bars: IndicatorInputBar[],
    values: Array<number | null>
): IndicatorSeries {
    return {
        id: `${config.id}-${label}`,
        indicatorId: config.id,
        label,
        type: 'line',
        color,
        data: toLineData(bars, values),
    };
}

function histogramSeries(
    config: IndicatorConfig,
    label: string,
    bars: IndicatorInputBar[],
    values: Array<number | null>
): IndicatorSeries {
    return {
        id: `${config.id}-${label}`,
        indicatorId: config.id,
        label,
        type: 'histogram',
        color: '#94a3b8',
        data: toHistogramData(bars, values),
    };
}

function isIndicatorCode(value: string): value is IndicatorCode {
    return Object.prototype.hasOwnProperty.call(INDICATOR_REGISTRY, value);
}

function isValidConfig(config: IndicatorConfig): boolean {
    if (config.code === 'MACD') return config.params.fast < config.params.slow;
    return Object.values(config.params).every((value) => Number.isFinite(value) && value > 0);
}
