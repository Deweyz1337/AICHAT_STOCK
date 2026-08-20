import { useCallback, useEffect, useMemo, useState, type Dispatch, type SetStateAction } from "react";

import type { DailyCandle } from "../../lib/hooks/useDailyCandles";
import { useAdjustmentStatus } from "../../lib/hooks/useAdjustmentStatus";
import { useDailyCandles } from "../../lib/hooks/useDailyCandles";
import {
  buildIndicatorRenderPlan,
  canEnableIndicator,
  createIndicatorConfig,
} from "../../lib/indicators/manager";
import { DEFAULT_INDICATOR_COLORS, INDICATOR_REGISTRY } from "../../lib/indicators/registry";
import { loadIndicatorConfigs, saveIndicatorConfigs } from "../../lib/indicators/storage";
import type { IndicatorCode, IndicatorConfig } from "../../lib/indicators/types";
import { formatTranslation, type Language } from "../../lib/store/languageStore";
import { aggregateCandles, type CandleTimeframe } from "../../lib/utils/candleAggregator";

export function useCompanyChartViewModel({
  ticker,
  language,
  isIndex,
  formatNumber,
  candleTimeframe,
  priceMode,
  setPriceMode,
  indicatorConfigs,
  setIndicatorConfigs,
  setEditingIndicator,
}: {
  ticker: string;
  language: Language;
  isIndex: boolean;
  formatNumber: (value: number, decimals?: number, abbreviate?: boolean) => string;
  candleTimeframe: CandleTimeframe;
  priceMode: "adjusted" | "unadjusted";
  setPriceMode: (mode: "adjusted" | "unadjusted") => void;
  indicatorConfigs: IndicatorConfig[];
  setIndicatorConfigs: Dispatch<SetStateAction<IndicatorConfig[]>>;
  setEditingIndicator: Dispatch<SetStateAction<IndicatorConfig | null>>;
}) {
  const {
    candles,
    isLoading: candlesLoading,
    isLoadingMore: candlesLoadingMore,
    hasMore: candlesHasMore,
    error: candlesError,
    loadMore: loadMoreCandles,
  } = useDailyCandles({
    ticker,
    batchSize: 300,
    priceMode,
    includeAdjustmentMeta: priceMode === "unadjusted",
    allowPartial: priceMode === "unadjusted",
  });
  const { status: adjustmentStatus } = useAdjustmentStatus(ticker);
  const [hoveredCandle, setHoveredCandle] = useState<DailyCandle | null>(null);

  useEffect(() => {
    if (priceMode === "unadjusted" && adjustmentStatus && !adjustmentStatus.available) {
      setPriceMode("adjusted");
    }
  }, [adjustmentStatus, priceMode, setPriceMode]);

  const chartCandles = useMemo(() => aggregateCandles(candles, candleTimeframe), [candles, candleTimeframe]);

  useEffect(() => {
    setHoveredCandle(null);
  }, [candleTimeframe, priceMode]);

  useEffect(() => {
    if (!ticker) return;
    setIndicatorConfigs(loadIndicatorConfigs(ticker, priceMode, candleTimeframe));
    setEditingIndicator(null);
  }, [ticker, priceMode, candleTimeframe, setEditingIndicator, setIndicatorConfigs]);

  useEffect(() => {
    if (!ticker || indicatorConfigs.length === 0) return;
    saveIndicatorConfigs(ticker, indicatorConfigs);
  }, [ticker, indicatorConfigs]);

  const indicatorRenderPlan = useMemo(
    () => buildIndicatorRenderPlan(chartCandles, indicatorConfigs),
    [chartCandles, indicatorConfigs],
  );

  const addIndicator = useCallback((code: IndicatorCode) => {
    setIndicatorConfigs((current) => {
      const next = [
        ...current,
        createIndicatorConfig(code, priceMode, candleTimeframe, true),
      ];
      const budget = canEnableIndicator(next);
      return budget.ok ? next : current;
    });
  }, [candleTimeframe, priceMode, setIndicatorConfigs]);

  const getAddIndicatorDisabledReason = useCallback((code: IndicatorCode) => {
    const previewConfig: IndicatorConfig = {
      id: `preview-${code}`,
      code,
      enabled: true,
      params: { ...INDICATOR_REGISTRY[code].defaultParams },
      color: DEFAULT_INDICATOR_COLORS[code],
      priceMode,
      timeframe: candleTimeframe,
    };
    const result = canEnableIndicator([...indicatorConfigs, previewConfig]);
    return result.reason ? formatTranslation(result.reason.key, language, result.reason.values) : undefined;
  }, [candleTimeframe, indicatorConfigs, priceMode, language]);

  const toggleIndicator = useCallback((id: string) => {
    setIndicatorConfigs((current) => {
      const target = current.find((config) => config.id === id);
      if (!target) return current;
      if (!target.enabled) {
        const budget = canEnableIndicator(current, id);
        if (!budget.ok) return current;
      }
      return current.map((config) => (
        config.id === id ? { ...config, enabled: !config.enabled } : config
      ));
    });
  }, [setIndicatorConfigs]);

  const removeIndicator = useCallback((id: string) => {
    setIndicatorConfigs((current) => current.filter((config) => config.id !== id));
    setEditingIndicator((current) => current?.id === id ? null : current);
  }, [setEditingIndicator, setIndicatorConfigs]);

  const saveEditedIndicator = useCallback((config: IndicatorConfig) => {
    setIndicatorConfigs((current) => current.map((item) => item.id === config.id ? config : item));
    setEditingIndicator(null);
  }, [setEditingIndicator, setIndicatorConfigs]);

  const latestCandle = useMemo(() => {
    if (!chartCandles || chartCandles.length === 0) return null;
    return chartCandles[chartCandles.length - 1];
  }, [chartCandles]);

  const displayCandle = hoveredCandle || latestCandle;
  const priceFormatter = useCallback(
    (price: number) => isIndex ? formatNumber(price, 2, true) : formatNumber(price * 1000, 0, true),
    [formatNumber, isIndex],
  );

  return {
    candles,
    candlesLoading,
    candlesLoadingMore,
    candlesHasMore,
    candlesError,
    loadMoreCandles,
    adjustmentStatus,
    chartCandles,
    indicatorRenderPlan,
    addIndicator,
    getAddIndicatorDisabledReason,
    toggleIndicator,
    removeIndicator,
    saveEditedIndicator,
    displayCandle,
    priceFormatter,
    setHoveredCandle,
  };
}
