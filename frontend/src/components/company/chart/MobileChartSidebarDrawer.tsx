import { MobileSheet } from "../../ui/mobile/MobileSheet";
import { getLocalizedName, t, type Language } from "../../../lib/store/languageStore";
import type { Stock } from "../../../types/stock";

interface ChartIndexItem {
  code: string;
  label: string;
  group: string;
}

interface MobileChartSidebarDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  stocks: Stock[];
  activeTicker: string;
  language: Language;
  vn30Tickers: string[];
  indexList: ChartIndexItem[];
  onSelect: (ticker: string) => void;
}

export function MobileChartSidebarDrawer({
  open,
  onOpenChange,
  stocks,
  activeTicker,
  language,
  vn30Tickers,
  indexList,
  onSelect,
}: MobileChartSidebarDrawerProps) {
  const byTicker = new Map(stocks.map((stock) => [stock.ticker, stock]));
  const choose = (ticker: string) => {
    onSelect(ticker);
    onOpenChange(false);
  };

  return (
    <MobileSheet open={open} onOpenChange={onOpenChange} title="Watchlist" snapPoints={["60%", "85%"]}>
      <div className="space-y-4">
        <section className="space-y-2">
          <div className="text-xs font-bold uppercase tracking-wide text-[#8f8f8f]">{t("chart.workspace.vn30", language)}</div>
          {vn30Tickers.map((ticker) => {
            const stock = byTicker.get(ticker);
            return (
              <button
                key={ticker}
                type="button"
                onClick={() => choose(ticker)}
                className={`grid min-h-11 w-full grid-cols-[72px_minmax(0,1fr)] items-center border border-[#2a2a2a] px-3 text-left text-sm ${activeTicker === ticker ? "bg-[#1f1f1f] text-[#ffb800]" : "bg-[#111111] text-[#f1f1f1]"}`}
              >
                <span className="font-mono font-bold">{ticker}</span>
                <span className="truncate text-[#bdbdbd]">{getLocalizedName(stock, language) || "-"}</span>
              </button>
            );
          })}
        </section>
        <section className="space-y-2">
          <div className="text-xs font-bold uppercase tracking-wide text-[#8f8f8f]">{t("chart.workspace.indices", language)}</div>
          {indexList.map((item) => (
            <button
              key={item.code}
              type="button"
              onClick={() => choose(item.code)}
              className={`grid min-h-11 w-full grid-cols-[96px_minmax(0,1fr)] items-center border border-[#2a2a2a] px-3 text-left text-sm ${activeTicker === item.code ? "bg-[#1f1f1f] text-[#ffb800]" : "bg-[#111111] text-[#f1f1f1]"}`}
            >
              <span className="font-mono font-bold">{item.code}</span>
              <span className="truncate text-[#bdbdbd]">{item.label}</span>
            </button>
          ))}
        </section>
      </div>
    </MobileSheet>
  );
}
