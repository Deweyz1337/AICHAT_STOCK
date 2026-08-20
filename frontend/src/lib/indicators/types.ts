import type { HistogramData, LineData, WhitespaceData } from 'lightweight-charts';
import type { CandleTimeframe } from '../utils/candleAggregator';

export type PriceMode = 'adjusted' | 'unadjusted';
export type IndicatorPanel = 'overlay' | 'sub';
export type IndicatorCode = 'SMA' | 'EMA' | 'BB' | 'RSI' | 'MACD' | 'ATR';

export interface IndicatorConfig {
    id: string;
    code: IndicatorCode;
    enabled: boolean;
    params: Record<string, number>;
    color?: string;
    priceMode: PriceMode;
    timeframe: CandleTimeframe;
}

export interface IndicatorDefinition {
    code: IndicatorCode;
    label: string;
    labelKey: string;
    panel: IndicatorPanel;
    defaultParams: Record<string, number>;
    seriesCost: number;
}

export interface IndicatorEnableReason {
    key: string;
    values: Record<string, number>;
}

export interface IndicatorInputBar {
    time: string;
    open: number;
    high: number;
    low: number;
    close: number;
    volume: number;
}

export type IndicatorPoint = LineData | HistogramData | WhitespaceData;

export interface IndicatorSeries {
    id: string;
    indicatorId: string;
    label: string;
    type: 'line' | 'histogram';
    color: string;
    data: IndicatorPoint[];
}

export interface IndicatorPane {
    id: string;
    indicatorId: string;
    label: string;
    series: IndicatorSeries[];
}

export interface IndicatorRenderPlan {
    overlaySeries: IndicatorSeries[];
    panes: IndicatorPane[];
    seriesCount: number;
    paneCount: number;
}

export const MAX_INDICATOR_SERIES = 8;
export const MAX_INDICATOR_PANES = 2;
export const MAX_ACTIVE_INDICATORS = 5;
