import { CandleVolumeChart, type ChartDrawingAction, type ChartDrawingTool } from "../../components/company/CandleVolumeChart";
import { IndicatorLegend } from "../../components/company/chart/IndicatorLegend";
import { IndicatorPaneChart } from "../../components/company/chart/IndicatorPaneChart";
import { IndicatorToolbar } from "../../components/company/chart/IndicatorToolbar";
import { MobileChartToolbar } from "../../components/company/chart/MobileChartToolbar";
import { TechnicalChartWorkspace } from "../../components/company/chart/TechnicalChartWorkspace";
import type { DailyCandle } from "../../lib/hooks/useDailyCandles";
import type { AdjustmentStatus } from "../../lib/hooks/useAdjustmentStatus";
import type { IndicatorCode, IndicatorConfig, IndicatorPane, IndicatorSeries } from "../../lib/indicators/types";
import { t, type Language } from "../../lib/store/languageStore";
import type { CandleTimeframe } from "../../lib/utils/candleAggregator";
import { ChartDrawingToolbar, ChartOnlyTopBar } from "./CompanyChartChrome";
import type { CompanyData } from "./useCompanyData";

interface CompanyChartSectionProps {
  chartOnly: boolean;
  isMobile: boolean;
  /** Phone + tablet (&lt; lg): compact toolbars / sheets instead of desktop side rails. */
  isCompactChart: boolean;
  ticker: string;
  company: CompanyData | null;
  language: Language;
  locale: string;
  chartHeight: number;
  chartState: {
    candleTimeframe: CandleTimeframe;
    priceMode: "adjusted" | "unadjusted";
    selectedDrawingTool: ChartDrawingTool;
    drawingAction: { id: number; type: ChartDrawingAction } | null;
    chartVisibleRange: { from: number; to: number } | null;
  };
  chartData: {
    candles: DailyCandle[];
    chartCandles: DailyCandle[];
    displayCandle: DailyCandle | null;
    candlesLoading: boolean;
    candlesLoadingMore: boolean;
    candlesHasMore: boolean;
    candlesError: string | null;
    overlaySeries: IndicatorSeries[];
    panes: IndicatorPane[];
  };
  indicators: {
    configs: IndicatorConfig[];
    getAddDisabledReason: (code: IndicatorCode) => string | undefined;
  };
  actions: {
    setCandleTimeframe: (timeframe: CandleTimeframe) => void;
    setPriceMode: (mode: "adjusted" | "unadjusted") => void;
    setSelectedDrawingTool: (tool: ChartDrawingTool) => void;
    triggerDrawingAction: (action: ChartDrawingAction) => void;
    setChartVisibleRange: (range: { from: number; to: number } | null) => void;
    setHoveredCandle: (candle: DailyCandle | null) => void;
    loadMoreCandles: () => void;
    addIndicator: (code: IndicatorCode) => void;
    toggleIndicator: (id: string) => void;
    setEditingIndicator: (config: IndicatorConfig | null) => void;
    removeIndicator: (id: string) => void;
    navigateToTicker: (ticker: string) => void;
    openIndicatorSheet: () => void;
    openDrawingSheet: () => void;
    openChartSidebar: () => void;
  };
  formatters: {
    formatNumber: (value: number, decimals?: number, abbreviate?: boolean) => string;
    formatTradingPrice: (value: number) => string;
    priceFormatter: (value: number) => string;
  };
  adjustmentStatus: AdjustmentStatus | null;
}

export function CompanyChartSection({
  chartOnly,
  isMobile,
  isCompactChart,
  ticker,
  company,
  language,
  locale,
  chartHeight,
  chartState,
  chartData,
  indicators,
  actions,
  formatters,
  adjustmentStatus,
}: CompanyChartSectionProps) {
  const {
    candleTimeframe,
    priceMode,
    selectedDrawingTool,
    drawingAction,
    chartVisibleRange,
  } = chartState;
  const {
    candles,
    chartCandles,
    displayCandle,
    candlesLoading,
    candlesLoadingMore,
    candlesHasMore,
    candlesError,
    overlaySeries,
    panes,
  } = chartData;

  const compactToolbar = (
    <MobileChartToolbar
      timeframe={candleTimeframe}
      onTimeframeChange={actions.setCandleTimeframe}
      priceMode={priceMode}
      onPriceModeChange={(mode) => {
        if (mode === "unadjusted" && !adjustmentStatus?.available) return;
        actions.setPriceMode(mode);
      }}
      canUseUnadjusted={Boolean(adjustmentStatus?.available)}
      onOpenIndicators={actions.openIndicatorSheet}
      onOpenDrawingTools={actions.openDrawingSheet}
      onOpenSidebar={actions.openChartSidebar}
    />
  );

  return (
    <div className={chartOnly ? "flex h-full min-h-0 flex-col" : undefined}>
      {chartOnly && (
        <ChartOnlyTopBar
          ticker={ticker}
          company={company}
          language={language}
          locale={locale}
          candleTimeframe={candleTimeframe}
          priceMode={priceMode}
          adjustmentStatus={adjustmentStatus}
          onSubmitTicker={actions.navigateToTicker}
          onSetCandleTimeframe={actions.setCandleTimeframe}
          onSetPriceMode={actions.setPriceMode}
          formatNumber={formatters.formatNumber}
          formatTradingPrice={formatters.formatTradingPrice}
          compact={isCompactChart}
        />
      )}

      {/* Phone + tablet: compact TF/tools. Avoid desktop side-rail layout under lg. */}
      {isCompactChart && compactToolbar}

      {!chartOnly && !isCompactChart && (
        <DesktopChartToolbar
          language={language}
          locale={locale}
          candleTimeframe={candleTimeframe}
          priceMode={priceMode}
          adjustmentStatus={adjustmentStatus}
          onSetCandleTimeframe={actions.setCandleTimeframe}
          onSetPriceMode={actions.setPriceMode}
        />
      )}

      {/* Wide desktop chart-only: side drawing rail + fill height. Compact: stacked. */}
      <div
        className={
          chartOnly
            ? isCompactChart
              ? "flex min-h-0 flex-1 flex-col"
              : "flex min-h-0 flex-1 items-stretch gap-0"
            : "mb-6"
        }
      >
        {chartOnly && !isCompactChart && (
          <ChartDrawingToolbar
            selectedTool={selectedDrawingTool}
            language={language}
            onSelectTool={actions.setSelectedDrawingTool}
            onAction={actions.triggerDrawingAction}
          />
        )}
        <div className={`min-h-0 min-w-0 w-full ${chartOnly ? "flex flex-1 flex-col" : ""}`}>
          <TechnicalChartWorkspace
            fill={chartOnly && !isCompactChart}
            toolbar={!isCompactChart ? (
              <IndicatorToolbar
                getDisabledReason={indicators.getAddDisabledReason}
                onAdd={actions.addIndicator}
              />
            ) : null}
            legend={chartOnly || isCompactChart ? null : (
              <IndicatorLegend
                configs={indicators.configs}
                onToggle={actions.toggleIndicator}
                onEdit={actions.setEditingIndicator}
                onRemove={actions.removeIndicator}
              />
            )}
            overlayLegend={chartOnly && !isCompactChart ? (
              <IndicatorLegend
                configs={indicators.configs}
                onToggle={actions.toggleIndicator}
                onEdit={actions.setEditingIndicator}
                onRemove={actions.removeIndicator}
                variant="text-overlay"
              />
            ) : null}
            chart={renderChartSurface({
              language,
              candles,
              chartCandles,
              chartHeight,
              priceFormatter: formatters.priceFormatter,
              overlaySeries,
              candlesLoading,
              candlesError,
              candlesHasMore,
              candlesLoadingMore,
              loadMoreCandles: actions.loadMoreCandles,
              setChartVisibleRange: actions.setChartVisibleRange,
              candleTimeframe,
              priceMode,
              selectedDrawingTool,
              drawingAction,
              setSelectedDrawingTool: actions.setSelectedDrawingTool,
              isMobile,
              setHoveredCandle: actions.setHoveredCandle,
              fillParent: chartOnly && !isCompactChart,
            })}
            panes={!candlesLoading && !candlesError && chartCandles.length > 0 ? (
              <>
                {panes.map((pane) => (
                  <IndicatorPaneChart
                    key={pane.id}
                    pane={pane}
                    visibleRange={chartVisibleRange}
                  />
                ))}
              </>
            ) : null}
            stats={null}
          />
        </div>
      </div>

      {!chartOnly && (
        <OhlcvMiniTable
          language={language}
          locale={locale}
          displayCandle={displayCandle}
          formatTradingPrice={formatters.formatTradingPrice}
        />
      )}
    </div>
  );
}

function DesktopChartToolbar({
  language,
  locale,
  candleTimeframe,
  priceMode,
  adjustmentStatus,
  onSetCandleTimeframe,
  onSetPriceMode,
}: {
  language: Language;
  locale: string;
  candleTimeframe: CandleTimeframe;
  priceMode: "adjusted" | "unadjusted";
  adjustmentStatus: AdjustmentStatus | null;
  onSetCandleTimeframe: (timeframe: CandleTimeframe) => void;
  onSetPriceMode: (mode: "adjusted" | "unadjusted") => void;
}) {
  return (
    <>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between mb-4 gap-3">
        <h2 className="text-xl sm:text-2xl font-bold text-foreground">
          {t("company.tradingChart", language) || "Trading Chart"}
        </h2>
        <div className="grid grid-cols-5 gap-1 bg-[#111111] border border-[#2a2a2a] p-1 w-full sm:w-auto rounded-none">
          {(["1D", "1W", "1M", "3M", "1Y"] as CandleTimeframe[]).map((timeframe) => (
            <button
              key={timeframe}
              onClick={() => onSetCandleTimeframe(timeframe)}
              className={`px-2 py-2 sm:px-4 text-xs sm:text-sm font-medium rounded-none transition-colors ${candleTimeframe === timeframe
                  ? "bg-[#ffb800] text-[#0a0a0a] font-bold shadow-sm"
                  : "text-muted-foreground hover:text-foreground hover:bg-[#1a1c1c]"
                }`}
            >
              {timeframe}
            </button>
          ))}
        </div>
      </div>
      <div className="mb-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="grid grid-cols-2 gap-1 bg-[#111111] border border-[#2a2a2a] p-1 w-full sm:w-auto rounded-none">
          <button
            type="button"
            onClick={() => onSetPriceMode("adjusted")}
            className={`px-3 py-2 text-xs sm:text-sm font-medium rounded-none transition-colors ${priceMode === "adjusted"
                ? "bg-[#ffb800] text-[#0a0a0a] font-bold shadow-sm"
                : "text-muted-foreground hover:text-foreground hover:bg-[#1a1c1c]"
              }`}
          >
            {t("chart.workspace.adjusted", language)}
          </button>
          <button
            type="button"
            onClick={() => {
              if (adjustmentStatus?.available) onSetPriceMode("unadjusted");
            }}
            disabled={!adjustmentStatus?.available}
            className={`px-3 py-2 text-xs sm:text-sm font-medium rounded-none transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${priceMode === "unadjusted"
                ? "bg-[#ffb800] text-[#0a0a0a] font-bold shadow-sm"
                : "text-muted-foreground hover:text-foreground hover:bg-[#1a1c1c]"
              }`}
          >
            {t("chart.workspace.unadjusted", language)}
          </button>
        </div>
        {adjustmentStatus && !adjustmentStatus.available && (
          <div className="text-xs text-muted-foreground">
            {adjustmentStatus.price_rows_materialized.toLocaleString(locale)}/{adjustmentStatus.price_rows_total.toLocaleString(locale)} phiên có dữ liệu chưa điều chỉnh
          </div>
        )}
      </div>
    </>
  );
}

function renderChartSurface({
  language,
  candles,
  chartCandles,
  chartHeight,
  priceFormatter,
  overlaySeries,
  candlesLoading,
  candlesError,
  candlesHasMore,
  candlesLoadingMore,
  loadMoreCandles,
  setChartVisibleRange,
  candleTimeframe,
  priceMode,
  selectedDrawingTool,
  drawingAction,
  setSelectedDrawingTool,
  isMobile,
  setHoveredCandle,
  fillParent = false,
}: {
  language: Language;
  candles: DailyCandle[];
  chartCandles: DailyCandle[];
  chartHeight: number;
  priceFormatter: (value: number) => string;
  overlaySeries: IndicatorSeries[];
  candlesLoading: boolean;
  candlesError: string | null;
  candlesHasMore: boolean;
  candlesLoadingMore: boolean;
  loadMoreCandles: () => void;
  setChartVisibleRange: (range: { from: number; to: number } | null) => void;
  candleTimeframe: CandleTimeframe;
  priceMode: "adjusted" | "unadjusted";
  selectedDrawingTool: ChartDrawingTool;
  drawingAction: { id: number; type: ChartDrawingAction } | null;
  setSelectedDrawingTool: (tool: ChartDrawingTool) => void;
  isMobile: boolean;
  setHoveredCandle: (candle: DailyCandle | null) => void;
  fillParent?: boolean;
}) {
  if (candlesLoading) {
    return (
      <div className={`${fillParent ? "h-full min-h-[200px]" : "h-[340px] sm:h-[420px]"} flex items-center justify-center gap-2 text-muted-foreground`}>
        <div className="w-5 h-5 border-2 border-primary border-t-transparent rounded-full animate-spin" />
        <span>{t("company.priceDataLoading", language) || "Loading price data..."}</span>
      </div>
    );
  }

  if (candlesError) {
    return (
      <div className={`${fillParent ? "h-full min-h-[120px]" : "h-[200px]"} flex items-center justify-center text-sm text-red-400`}>
        {(t("company.priceDataError", language) || "Unable to load data")}: {candlesError}
      </div>
    );
  }

  if (candles.length === 0) {
    return (
      <div className={`${fillParent ? "h-full min-h-[120px]" : "h-[200px]"} flex items-center justify-center text-muted-foreground`}>
        {t("company.priceDataEmpty", language) || "No price data"}
      </div>
    );
  }

  return (
    <CandleVolumeChart
      data={chartCandles}
      height={chartHeight}
      fillParent={fillParent}
      priceFormatter={priceFormatter}
      overlaySeries={overlaySeries}
      hasMore={candlesHasMore}
      isLoadingMore={candlesLoadingMore}
      onLoadMore={loadMoreCandles}
      onVisibleLogicalRangeChange={setChartVisibleRange}
      resetKey={`${candleTimeframe}-${priceMode}`}
      drawingTool={selectedDrawingTool}
      drawingAction={drawingAction}
      onDrawingToolConsumed={() => setSelectedDrawingTool("crosshair")}
      isMobileViewport={isMobile}
      onHoverCandle={(candle) => {
        if (!candle) {
          setHoveredCandle(null);
          return;
        }
        const timeStr = toDateString(candle.time);
        const found = chartCandles.find((item) => item.date === timeStr);
        setHoveredCandle(found || null);
      }}
    />
  );
}

function toDateString(timeVal: unknown) {
  if (typeof timeVal === "string") return timeVal;
  if (typeof timeVal === "number") {
    return new Date(timeVal * 1000).toISOString().slice(0, 10);
  }
  if (timeVal && typeof timeVal === "object" && "year" in timeVal) {
    const date = timeVal as { year: number; month: number; day: number };
    const month = String(date.month).padStart(2, "0");
    const day = String(date.day).padStart(2, "0");
    return `${date.year}-${month}-${day}`;
  }
  return "";
}

function OhlcvMiniTable({
  language,
  locale,
  displayCandle,
  formatTradingPrice,
}: {
  language: Language;
  locale: string;
  displayCandle: DailyCandle | null;
  formatTradingPrice: (value: number) => string;
}) {
  const items = [
    { label: t("chart.open", language) || "Open", value: displayCandle ? formatTradingPrice(displayCandle.open) : "-", className: "text-foreground" },
    { label: t("chart.high", language) || "High", value: displayCandle ? formatTradingPrice(displayCandle.high) : "-", className: "text-[#ff3b30]" },
    { label: t("chart.low", language) || "Low", value: displayCandle ? formatTradingPrice(displayCandle.low) : "-", className: "text-[#00c853]" },
    { label: t("chart.close", language) || "Close", value: displayCandle ? formatTradingPrice(displayCandle.close) : "-", className: "text-foreground" },
    { label: t("chart.volume", language) || "Volume", value: displayCandle ? displayCandle.volume.toLocaleString(locale) : "-", className: "text-foreground" },
  ];

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-5 gap-2">
      {items.map((item) => (
        <div key={item.label} className="bg-[#141414] border border-[#2a2a2a] rounded-none px-2 py-2 sm:px-4 sm:py-3">
          <p className="text-xs text-muted-foreground mb-1">{item.label}</p>
          <p className={`text-xs sm:text-sm font-semibold ${item.className}`}>{item.value}</p>
        </div>
      ))}
    </div>
  );
}
