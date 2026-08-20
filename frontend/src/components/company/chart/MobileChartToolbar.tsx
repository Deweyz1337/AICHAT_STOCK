import { Layers3, PanelRight, PenLine } from "lucide-react";

import { t, useLanguageStore } from "../../../lib/store/languageStore";
import type { CandleTimeframe } from "../../../lib/utils/candleAggregator";

const TIMEFRAMES: CandleTimeframe[] = ["1D", "1W", "1M", "3M", "1Y", "All"];

interface MobileChartToolbarProps {
  timeframe: CandleTimeframe;
  onTimeframeChange: (timeframe: CandleTimeframe) => void;
  priceMode: "adjusted" | "unadjusted";
  onPriceModeChange: (mode: "adjusted" | "unadjusted") => void;
  canUseUnadjusted?: boolean;
  onOpenIndicators: () => void;
  onOpenDrawingTools: () => void;
  onOpenSidebar?: () => void;
}

export function MobileChartToolbar({
  timeframe,
  onTimeframeChange,
  priceMode,
  onPriceModeChange,
  canUseUnadjusted = true,
  onOpenIndicators,
  onOpenDrawingTools,
  onOpenSidebar,
}: MobileChartToolbarProps) {
  const language = useLanguageStore((state) => state.language);

  const adjCode =
    priceMode === "adjusted"
      ? t("chart.workspace.adjustedShort", language)
      : t("chart.workspace.unadjustedShort", language);
  const adjHint =
    priceMode === "adjusted"
      ? t("chart.workspace.adjusted", language)
      : t("chart.workspace.unadjusted", language);
  // Avoid duplicate lines when short/long i18n strings are identical (e.g. zh).
  const showAdjHint = adjHint.trim() !== adjCode.trim();
  const indicatorLabel = t("chart.indicator.short", language);
  const drawingLabel = t("chart.drawing.short", language);
  const listLabel = t("chart.workspace.listShort", language);

  return (
    <div className="shrink-0 space-y-1.5 border-b border-[#2a2a2a] bg-[#0d0d0d] px-2 py-2">
      <div
        className="flex overflow-x-auto rounded-none border border-[#2a2a2a] bg-[#0b0b0b] p-0.5"
        role="group"
        aria-label={t("chart.timeframe", language)}
      >
        {TIMEFRAMES.map((item) => {
          const active = timeframe === item;
          return (
            <button
              key={item}
              type="button"
              onClick={() => onTimeframeChange(item)}
              className={`h-9 min-w-[2.75rem] flex-1 px-1 text-[11px] font-bold transition-colors ${
                active ? "bg-[#ffb800] text-[#0a0a0a]" : "text-[#c8c8c8] active:bg-[#1a1c1c]"
              }`}
            >
              {item}
            </button>
          );
        })}
      </div>

      <div className={`grid gap-1.5 ${onOpenSidebar ? "grid-cols-4" : "grid-cols-3"}`}>
        <button
          type="button"
          onClick={() =>
            onPriceModeChange(priceMode === "adjusted" && canUseUnadjusted ? "unadjusted" : "adjusted")
          }
          disabled={priceMode === "adjusted" && !canUseUnadjusted}
          className={`mobile-touch-target flex flex-col items-center justify-center gap-0.5 border px-1 py-1.5 transition-colors ${
            priceMode === "unadjusted"
              ? "border-[#ffb800] bg-[#1a1608] text-[#ffb800]"
              : "border-[#2a2a2a] bg-[#111111] text-[#e2e2e2] active:border-[#514532]"
          } disabled:opacity-45`}
          aria-pressed={priceMode === "unadjusted"}
          aria-label={adjHint}
          title={adjHint}
        >
          <span className="font-mono text-[11px] font-bold leading-none">{adjCode}</span>
          {showAdjHint ? (
            <span className="max-w-full truncate text-[9px] font-medium leading-tight text-[#8f8f8f]">
              {adjHint}
            </span>
          ) : null}
        </button>

        <button
          type="button"
          onClick={onOpenIndicators}
          className="mobile-touch-target flex flex-col items-center justify-center gap-0.5 border border-[#2a2a2a] bg-[#111111] px-1 py-1.5 text-[#e2e2e2] active:border-[#ffb800] active:text-[#ffb800]"
          aria-label={t("chart.indicator.title", language)}
          title={t("chart.indicator.title", language)}
        >
          <Layers3 className="h-4 w-4" />
          <span className="max-w-full truncate text-[9px] font-semibold leading-tight text-[#8f8f8f]">
            {indicatorLabel}
          </span>
        </button>

        <button
          type="button"
          onClick={onOpenDrawingTools}
          className="mobile-touch-target flex flex-col items-center justify-center gap-0.5 border border-[#2a2a2a] bg-[#111111] px-1 py-1.5 text-[#e2e2e2] active:border-[#ffb800] active:text-[#ffb800]"
          aria-label={t("chart.drawing.title", language)}
          title={t("chart.drawing.title", language)}
        >
          <PenLine className="h-4 w-4" />
          <span className="max-w-full truncate text-[9px] font-semibold leading-tight text-[#8f8f8f]">
            {drawingLabel}
          </span>
        </button>

        {onOpenSidebar ? (
          <button
            type="button"
            onClick={onOpenSidebar}
            className="mobile-touch-target flex flex-col items-center justify-center gap-0.5 border border-[#2a2a2a] bg-[#111111] px-1 py-1.5 text-[#e2e2e2] active:border-[#ffb800] active:text-[#ffb800]"
            aria-label={t("chart.workspace.watchlist", language)}
            title={t("chart.workspace.watchlist", language)}
          >
            <PanelRight className="h-4 w-4" />
            <span className="max-w-full truncate text-[9px] font-semibold leading-tight text-[#8f8f8f]">
              {listLabel}
            </span>
          </button>
        ) : null}
      </div>
    </div>
  );
}
