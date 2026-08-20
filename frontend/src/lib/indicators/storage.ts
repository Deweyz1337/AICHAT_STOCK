import type { CandleTimeframe } from '../utils/candleAggregator';
import { createDefaultIndicatorConfigs, normalizeIndicatorConfigs } from './manager';
import type { IndicatorConfig, PriceMode } from './types';

const STORAGE_PREFIX = 'tradingweb.chart.indicators.v1';

export function indicatorStorageKey(ticker: string): string {
    return `${STORAGE_PREFIX}.${ticker.toUpperCase()}`;
}

export function loadIndicatorConfigs(ticker: string, priceMode: PriceMode, timeframe: CandleTimeframe): IndicatorConfig[] {
    if (typeof window === 'undefined' || !ticker) {
        return createDefaultIndicatorConfigs(priceMode, timeframe);
    }
    try {
        const raw = window.localStorage.getItem(indicatorStorageKey(ticker));
        if (!raw) return createDefaultIndicatorConfigs(priceMode, timeframe);
        const parsed = JSON.parse(raw) as IndicatorConfig[];
        return normalizeIndicatorConfigs(Array.isArray(parsed) ? parsed : [], priceMode, timeframe);
    } catch {
        return createDefaultIndicatorConfigs(priceMode, timeframe);
    }
}

export function saveIndicatorConfigs(ticker: string, configs: IndicatorConfig[]): void {
    if (typeof window === 'undefined' || !ticker) return;
    window.localStorage.setItem(indicatorStorageKey(ticker), JSON.stringify(configs));
}
