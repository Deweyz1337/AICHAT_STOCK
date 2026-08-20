import { useCallback, useState } from "react";

import type { ChartDrawingAction, ChartDrawingTool } from "../../components/company/CandleVolumeChart";
import type { IndicatorConfig } from "../../lib/indicators/types";
import type { CandleTimeframe } from "../../lib/utils/candleAggregator";

export function useCompanyChartState() {
  const [candleTimeframe, setCandleTimeframe] = useState<CandleTimeframe>("1D");
  const [priceMode, setPriceMode] = useState<"adjusted" | "unadjusted">("adjusted");
  const [indicatorConfigs, setIndicatorConfigs] = useState<IndicatorConfig[]>([]);
  const [editingIndicator, setEditingIndicator] = useState<IndicatorConfig | null>(null);
  const [chartVisibleRange, setChartVisibleRange] = useState<{ from: number; to: number } | null>(null);
  const [selectedDrawingTool, setSelectedDrawingTool] = useState<ChartDrawingTool>("crosshair");
  const [drawingAction, setDrawingAction] = useState<{ id: number; type: ChartDrawingAction } | null>(null);
  const [chartSidebarTab, setChartSidebarTab] = useState<"vn30" | "indices">("vn30");

  const triggerDrawingAction = useCallback((type: ChartDrawingAction) => {
    setDrawingAction({ id: Date.now(), type });
    if (type === "clear-all") setSelectedDrawingTool("crosshair");
  }, []);

  return {
    candleTimeframe,
    setCandleTimeframe,
    priceMode,
    setPriceMode,
    indicatorConfigs,
    setIndicatorConfigs,
    editingIndicator,
    setEditingIndicator,
    chartVisibleRange,
    setChartVisibleRange,
    selectedDrawingTool,
    setSelectedDrawingTool,
    drawingAction,
    chartSidebarTab,
    setChartSidebarTab,
    triggerDrawingAction,
  };
}
