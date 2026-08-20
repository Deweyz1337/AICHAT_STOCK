import { useEffect, useState } from "react";
import {
  Crosshair,
  MousePointer2,
  Redo2,
  Search,
  Trash2,
  Undo2,
} from "lucide-react";

import type { ChartDrawingAction, ChartDrawingTool } from "../../components/company/CandleVolumeChart";
import { CHART_DRAWING_TOOL_GROUPS } from "../../lib/chartDrawing/toolCatalog";
import type { AdjustmentStatus } from "../../lib/hooks/useAdjustmentStatus";
import {
  getCompanyDisplayName,
  getLocalizedName,
  t,
  type Language,
} from "../../lib/store/languageStore";
import type { CandleTimeframe } from "../../lib/utils/candleAggregator";
import type { Stock } from "../../types/stock";
import type { CompanyData } from "./useCompanyData";

export const VN30_TICKERS = [
  "ACB", "BCM", "BID", "BVH", "CTG", "FPT", "GAS", "GVR", "HDB", "HPG",
  "LPB", "MBB", "MSN", "MWG", "PLX", "SAB", "SHB", "SSB", "SSI", "STB",
  "TCB", "TPB", "VCB", "VHM", "VIB", "VIC", "VJC", "VNM", "VPB", "VRE",
];

export const INDEX_LIST: { code: string; label: string; group: string }[] = [
  { code: "VNINDEX", label: "VN INDEX", group: "main" },
  { code: "VN30", label: "VN 30", group: "main" },
  { code: "VN100", label: "VN 100", group: "main" },
  { code: "VNDIAMOND", label: "VN DIAMOND", group: "main" },
  { code: "VNFIN", label: "VN FINANCIAL", group: "sector" },
  { code: "VNFINLEAD", label: "VN FIN LEAD", group: "sector" },
  { code: "VNFINSELECT", label: "VN FIN SELECT", group: "sector" },
  { code: "VNCOND", label: "VN CONSUMER DISC.", group: "sector" },
  { code: "VNCONS", label: "VN CONSUMER STAPLES", group: "sector" },
  { code: "VNIND", label: "VN INDUSTRIAL", group: "sector" },
  { code: "VNMAT", label: "VN MATERIAL", group: "sector" },
  { code: "VNENE", label: "VN ENERGY", group: "sector" },
  { code: "VNHEAL", label: "VN HEALTH CARE", group: "sector" },
  { code: "VNIT", label: "VN IT", group: "sector" },
  { code: "VNREAL", label: "VN REAL ESTATE", group: "sector" },
  { code: "VNUTI", label: "VN UTILITIES", group: "sector" },
  { code: "HNXIndex", label: "HNX INDEX", group: "hnx" },
  { code: "HNX30", label: "HNX 30", group: "hnx" },
];

function DrawingToolIcon({ iconKey, className = "h-4 w-4" }: { iconKey: string; className?: string }) {
  const common = {
    className,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.7,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
  };

  if (iconKey.includes("fib") || iconKey === "pitchfan") {
    if (iconKey.includes("circle") || iconKey.includes("arc")) {
      return <svg {...common}><circle cx="9" cy="12" r="3" /><circle cx="9" cy="12" r="7" opacity=".7" /><path d="M16 5l3 14" /></svg>;
    }
    if (iconKey.includes("time")) {
      return <svg {...common}><path d="M4 19h16" /><path d="M6 5v14" /><path d="M10 8v11" /><path d="M15 6v13" /><path d="M20 10v9" /></svg>;
    }
    if (iconKey.includes("fan") || iconKey === "pitchfan" || iconKey.includes("wedge")) {
      return <svg {...common}><path d="M4 19L20 5" /><path d="M4 19l16-2" /><path d="M4 19l11-14" /><path d="M4 19l5-14" /></svg>;
    }
    return <svg {...common}><path d="M4 7h16" /><path d="M4 11h16" opacity=".75" /><path d="M4 15h16" opacity=".75" /><path d="M4 19h16" /><path d="M6 5l12 16" /></svg>;
  }
  if (iconKey.includes("channel") || iconKey.includes("trend") || iconKey.includes("flat")) {
    return <svg {...common}><path d="M4 17L17 4" /><path d="M7 20L20 7" /><path d="M4 17h4" /><path d="M16 4h4" /></svg>;
  }
  if (iconKey.includes("position")) {
    const isShort = iconKey.includes("short");
    return <svg {...common}><rect x="5" y="5" width="14" height="14" rx="1" /><path d={isShort ? "M8 9h8M12 9v6" : "M12 8v8M8 12h8"} /></svg>;
  }
  if (iconKey.includes("forecast") || iconKey === "ghost-feed" || iconKey === "bar-pattern" || iconKey === "sector") {
    return <svg {...common}><path d="M4 18c4-9 8 3 16-10" /><path d="M14 8h6v6" /><path d="M6 20h12" opacity=".65" /></svg>;
  }
  if (iconKey.includes("horizontal")) return <svg {...common}><path d="M4 12h16" /><circle cx="7" cy="12" r="1.5" /><circle cx="17" cy="12" r="1.5" /></svg>;
  if (iconKey.includes("vertical")) return <svg {...common}><path d="M12 4v16" /><circle cx="12" cy="7" r="1.5" /><circle cx="12" cy="17" r="1.5" /></svg>;
  if (iconKey === "cross-line") return <svg {...common}><path d="M12 4v16" /><path d="M4 12h16" /></svg>;
  if (iconKey === "rectangle") return <svg {...common}><rect x="5" y="6" width="14" height="12" /></svg>;
  if (iconKey === "freehand") return <svg {...common}><path d="M4 17c4-9 5 4 9-5 2-4 3-5 7-4" /></svg>;
  if (iconKey === "measure") return <svg {...common}><path d="M5 19L19 5" /><path d="M7 17l-2-2" /><path d="M11 13l-2-2" /><path d="M15 9l-2-2" /></svg>;
  return <svg {...common}><path d="M5 18L19 6" /><circle cx="5" cy="18" r="1.8" /><circle cx="19" cy="6" r="1.8" /></svg>;
}

export function ChartSymbolSearch({
  currentTicker,
  onSubmit,
  label,
}: {
  currentTicker: string;
  onSubmit: (ticker: string) => void;
  label: string;
}) {
  const [value, setValue] = useState(currentTicker);

  useEffect(() => {
    setValue(currentTicker);
  }, [currentTicker]);

  return (
    <form
      className="flex h-8 items-center border border-[#2a2a2a] bg-[#111111]"
      onSubmit={(event) => {
        event.preventDefault();
        const next = value.trim().toUpperCase();
        if (next) onSubmit(next);
      }}
    >
      <Search className="ml-2 h-3.5 w-3.5 text-[#8f8f8f]" />
      <input
        value={value}
        onChange={(event) => setValue(event.target.value.toUpperCase())}
        className="h-full w-24 bg-transparent px-2 font-mono text-xs font-bold text-[#f1f1f1] outline-none"
        aria-label={label}
      />
    </form>
  );
}

export function ChartOnlyTopBar({
  ticker,
  company,
  language,
  locale,
  candleTimeframe,
  priceMode,
  adjustmentStatus,
  onSubmitTicker,
  onSetCandleTimeframe,
  onSetPriceMode,
  formatNumber,
  formatTradingPrice,
  compact = false,
}: {
  ticker: string;
  company: CompanyData | null;
  language: Language;
  locale: string;
  candleTimeframe: CandleTimeframe;
  priceMode: "adjusted" | "unadjusted";
  adjustmentStatus: AdjustmentStatus | null;
  onSubmitTicker: (ticker: string) => void;
  onSetCandleTimeframe: (timeframe: CandleTimeframe) => void;
  onSetPriceMode: (mode: "adjusted" | "unadjusted") => void;
  formatNumber: (value: number, decimals?: number, abbreviate?: boolean) => string;
  formatTradingPrice?: (value: number) => string;
  /** Mobile: quote strip only — timeframe/adj live in MobileChartToolbar. */
  compact?: boolean;
}) {
  const changePct = company?.priceChangePercent || 0;
  const changeClass =
    changePct > 0 ? "text-[#ff4d4f]" : changePct < 0 ? "text-[#00c087]" : "text-[#8f8f8f]";

  return (
    <div
      className={`flex items-center gap-2 border-b border-[#2a2a2a] bg-[#111111] px-2 ${
        compact ? "h-11 shrink-0" : "min-h-10 flex-wrap py-1"
      }`}
    >
      <ChartSymbolSearch
        currentTicker={ticker}
        onSubmit={onSubmitTicker}
        label={t("chart.workspace.searchSymbol", language)}
      />
      <div className="flex min-w-0 flex-1 items-center gap-2 px-1">
        <span className="font-mono text-sm font-bold text-[#f1f1f1]">{ticker}</span>
        {!compact && (
          <span className="hidden max-w-[280px] truncate text-xs text-[#d5c4ab] sm:inline">
            {getCompanyDisplayName(company, language, company?.ticker || ticker)}
          </span>
        )}
        {formatTradingPrice && company?.currentPrice != null && company.currentPrice > 0 && (
          <span className="font-mono text-xs font-semibold text-[#f1f1f1]">
            {formatTradingPrice(company.currentPrice)}
          </span>
        )}
        <span className={`text-xs font-semibold ${changeClass}`}>
          {changePct > 0 ? "+" : ""}
          {formatNumber(changePct, 2, true)}%
        </span>
      </div>

      {!compact && (
        <>
          <div className="flex h-8 items-center border border-[#2a2a2a] bg-[#0b0b0b] p-0.5">
            {(["1D", "1W", "1M", "3M", "1Y"] as CandleTimeframe[]).map((tf) => (
              <button
                key={tf}
                type="button"
                onClick={() => onSetCandleTimeframe(tf)}
                className={`h-7 px-2 text-[11px] font-bold ${candleTimeframe === tf ? "bg-[#ffb800] text-[#0a0a0a]" : "text-[#d8d8d8] hover:bg-[#1a1c1c]"}`}
              >
                {tf}
              </button>
            ))}
          </div>
          <div className="flex h-8 items-center border border-[#2a2a2a] bg-[#0b0b0b] p-0.5">
            <button
              type="button"
              onClick={() => onSetPriceMode("adjusted")}
              className={`h-7 px-2 text-[11px] font-bold ${priceMode === "adjusted" ? "bg-[#ffb800] text-[#0a0a0a]" : "text-[#d8d8d8] hover:bg-[#1a1c1c]"}`}
            >
              {t("chart.workspace.adjusted", language)}
            </button>
            <button
              type="button"
              onClick={() => {
                if (adjustmentStatus?.available) onSetPriceMode("unadjusted");
              }}
              disabled={!adjustmentStatus?.available}
              className={`h-7 px-2 text-[11px] font-bold disabled:cursor-not-allowed disabled:opacity-45 ${priceMode === "unadjusted" ? "bg-[#ffb800] text-[#0a0a0a]" : "text-[#d8d8d8] hover:bg-[#1a1c1c]"}`}
            >
              {t("chart.workspace.unadjusted", language)}
            </button>
          </div>
          {adjustmentStatus && !adjustmentStatus.available && (
            <div className="text-xs text-[#8f8f8f]">
              {adjustmentStatus.price_rows_materialized.toLocaleString(locale)}/
              {adjustmentStatus.price_rows_total.toLocaleString(locale)}
            </div>
          )}
        </>
      )}
    </div>
  );
}

export function ChartDrawingToolbar({
  selectedTool,
  language,
  onSelectTool,
  onAction,
}: {
  selectedTool: ChartDrawingTool;
  language: Language;
  onSelectTool: (tool: ChartDrawingTool) => void;
  onAction: (action: ChartDrawingAction) => void;
}) {
  const [openGroupKey, setOpenGroupKey] = useState<string | null>(null);

  const selectTool = (tool: ChartDrawingTool) => {
    onSelectTool(tool);
    setOpenGroupKey(null);
  };

  return (
    <div
      className="flex w-10 shrink-0 flex-col items-center gap-1 self-start border border-[#2a2a2a] bg-[#111111] p-1"
      data-chart-drawing-toolbar
      data-selected-drawing-tool={selectedTool}
    >
      <button
        type="button"
        onClick={() => selectTool("cursor")}
        className={`grid h-8 w-8 place-items-center ${selectedTool === "cursor" ? "bg-[#2a2a2a] text-[#ffb800]" : "text-[#d8d8d8] hover:bg-[#1a1c1c]"}`}
        title={t("chart.drawing.action.cursor", language)}
      >
        <MousePointer2 className="h-4 w-4" />
      </button>
      <button
        type="button"
        onClick={() => selectTool("crosshair")}
        className={`grid h-8 w-8 place-items-center ${selectedTool === "crosshair" ? "bg-[#2a2a2a] text-[#ffb800]" : "text-[#d8d8d8] hover:bg-[#1a1c1c]"}`}
        title={t("chart.drawing.action.crosshair", language)}
      >
        <Crosshair className="h-4 w-4" />
      </button>
      {CHART_DRAWING_TOOL_GROUPS.map((group) => {
        const isOpen = openGroupKey === group.labelKey;
        return (
        <div key={group.labelKey} className="relative">
          <button
            type="button"
            onClick={() => setOpenGroupKey(group.labelKey)}
            onMouseEnter={() => setOpenGroupKey(group.labelKey)}
            className={`grid h-8 w-8 place-items-center ${isOpen ? "bg-[#2a2a2a] text-[#ffb800]" : "text-[#d8d8d8] hover:bg-[#1a1c1c]"}`}
            title={t(group.labelKey, language)}
            aria-label={t(group.labelKey, language)}
            aria-expanded={isOpen}
            data-chart-drawing-group={group.labelKey}
          >
            <DrawingToolIcon iconKey={group.iconKey} />
          </button>
          {isOpen && (
          <div
            className="absolute left-0 top-9 z-50 min-w-[240px] border border-[#2a2a2a] bg-[#1f1f1f] py-2 shadow-xl lg:left-10 lg:top-0"
            onMouseLeave={() => setOpenGroupKey(null)}
          >
            <div className="px-3 pb-1 text-[10px] font-bold uppercase tracking-wide text-[#8f8f8f]">{t(group.labelKey, language)}</div>
            {group.tools.map((tool) => (
              <button
                key={tool.id}
                type="button"
                onClick={() => selectTool(tool.id)}
                className={`flex h-8 w-full items-center gap-3 px-3 text-left text-xs hover:bg-[#2a2a2a] ${selectedTool === tool.id ? "text-[#ffb800]" : "text-[#f1f1f1]"}`}
                aria-label={t(tool.labelKey, language)}
                data-chart-drawing-tool={tool.id}
              >
                <DrawingToolIcon iconKey={tool.iconKey} />
                <span className="flex-1">{t(tool.labelKey, language)}</span>
                {tool.shortcut && <span className="text-[10px] text-[#8f8f8f]">{tool.shortcut}</span>}
              </button>
            ))}
          </div>
          )}
        </div>
        );
      })}
      <div className="mx-1 h-6 w-px bg-[#2a2a2a] lg:mx-0 lg:h-px lg:w-6" />
      <button type="button" onClick={() => onAction("undo")} className="grid h-8 w-8 place-items-center text-[#d8d8d8] hover:bg-[#1a1c1c]" title={t("chart.drawing.action.undo", language)}>
        <Undo2 className="h-4 w-4" />
      </button>
      <button type="button" onClick={() => onAction("redo")} className="grid h-8 w-8 place-items-center text-[#d8d8d8] hover:bg-[#1a1c1c]" title={t("chart.drawing.action.redo", language)}>
        <Redo2 className="h-4 w-4" />
      </button>
      <button type="button" onClick={() => onAction("delete-selected")} className="grid h-8 w-8 place-items-center text-[#d8d8d8] hover:bg-[#1a1c1c]" title={t("chart.drawing.action.deleteSelected", language)}>
        <Trash2 className="h-4 w-4" />
      </button>
      <button type="button" onClick={() => selectTool("clear-all")} className="grid h-8 w-8 place-items-center text-[#d8d8d8] hover:bg-[#1a1c1c]" title={t("chart.drawing.action.clearAll", language)}>
        <Trash2 className="h-4 w-4" />
      </button>
    </div>
  );
}

export function ChartOnlyWatchlist({
  stocks,
  activeTicker,
  language,
  onSelect,
  sidebarTab,
  setSidebarTab,
}: {
  stocks: Stock[];
  activeTicker: string;
  language: Language;
  onSelect: (ticker: string) => void;
  sidebarTab: "vn30" | "indices";
  setSidebarTab: (tab: "vn30" | "indices") => void;
}) {
  const byTicker = new Map(stocks.map((stock) => [stock.ticker, stock]));

  return (
    <aside className="hidden h-full min-h-0 w-[300px] border-l border-[#2a2a2a] bg-[#0b0b0b] xl:flex xl:flex-col">
      <div className="flex h-9 border-b border-[#2a2a2a] flex-shrink-0">
        <button
          type="button"
          onClick={() => setSidebarTab("vn30")}
          className={`flex-1 text-xs font-bold transition-colors ${sidebarTab === "vn30" ? "text-[#ffb800] border-b-2 border-[#ffb800] bg-[#111]" : "text-[#8f8f8f] hover:text-[#d8d8d8] hover:bg-[#111]"}`}
        >
          {t("chart.workspace.vn30", language)}
          <span className="ml-1.5 text-[10px] font-normal text-[#8f8f8f]">{VN30_TICKERS.length}</span>
        </button>
        <button
          type="button"
          onClick={() => setSidebarTab("indices")}
          className={`flex-1 text-xs font-bold transition-colors ${sidebarTab === "indices" ? "text-[#ffb800] border-b-2 border-[#ffb800] bg-[#111]" : "text-[#8f8f8f] hover:text-[#d8d8d8] hover:bg-[#111]"}`}
        >
          {t("chart.workspace.indices", language)}
          <span className="ml-1.5 text-[10px] font-normal text-[#8f8f8f]">{INDEX_LIST.length}</span>
        </button>
      </div>

      {sidebarTab === "vn30" ? (
        <>
          <div className="grid grid-cols-[72px_minmax(0,1fr)_64px] border-b border-[#2a2a2a] px-3 py-1.5 text-[10px] uppercase text-[#8f8f8f] flex-shrink-0">
            <span>{t("chart.workspace.symbol", language)}</span>
            <span>{t("chart.workspace.name", language)}</span>
            <span className="text-right">{t("chart.workspace.changePct", language)}</span>
          </div>
          <div className="overflow-y-auto flex-1">
            {VN30_TICKERS.map((ticker) => {
              const stock = byTicker.get(ticker);
              const change = stock?.change_1d;
              return (
                <button
                  key={ticker}
                  type="button"
                  onClick={() => onSelect(ticker)}
                  className={`grid h-8 w-full grid-cols-[72px_minmax(0,1fr)_64px] items-center px-3 text-left text-xs hover:bg-[#1a1c1c] ${activeTicker === ticker ? "bg-[#1f1f1f] text-[#ffb800]" : "text-[#f1f1f1]"}`}
                >
                  <span className="font-mono font-bold">{ticker}</span>
                  <span className="truncate text-[#bdbdbd]">{getLocalizedName(stock, language) || "-"}</span>
                  <span className={`text-right font-mono ${change && change > 0 ? "text-[#00c087]" : change && change < 0 ? "text-[#ff4d4f]" : "text-[#8f8f8f]"}`}>
                    {typeof change === "number" ? `${change > 0 ? "+" : ""}${change.toFixed(2)}%` : "-"}
                  </span>
                </button>
              );
            })}
          </div>
        </>
      ) : (
        <>
          <div className="grid grid-cols-[minmax(0,1fr)_auto] border-b border-[#2a2a2a] px-3 py-1.5 text-[10px] uppercase text-[#8f8f8f] flex-shrink-0">
            <span>{t("chart.workspace.colIndex", language)}</span>
          </div>
          <div className="overflow-y-auto flex-1">
            {(["main", "sector", "hnx"] as const).map((group) => {
              const groupLabel = group === "main" ? "HOSE" : group === "sector"
                ? (language === "vi" ? "Ngành" : language === "cn" ? "行业" : language === "tw" ? "行業" : "Sector")
                : "HNX";
              const items = INDEX_LIST.filter((idx) => idx.group === group);
              return (
                <div key={group}>
                  <div className="sticky top-0 z-10 bg-[#151515] border-b border-[#222] px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-[#666]">
                    {groupLabel}
                  </div>
                  {items.map((idx) => (
                    <button
                      key={idx.code}
                      type="button"
                      onClick={() => onSelect(idx.code)}
                      className={`flex h-8 w-full items-center px-3 text-left text-xs hover:bg-[#1a1c1c] transition-colors ${activeTicker === idx.code ? "bg-[#1f1f1f] text-[#ffb800]" : "text-[#f1f1f1]"}`}
                    >
                      <span className="font-mono font-bold min-w-[90px]">{idx.code}</span>
                      <span className="truncate text-[#bdbdbd] text-[11px]">{idx.label}</span>
                    </button>
                  ))}
                </div>
              );
            })}
          </div>
        </>
      )}
    </aside>
  );
}
