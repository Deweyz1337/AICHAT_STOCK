import { Star } from "lucide-react";
import { useCurrencyFormatter } from "../../lib/hooks/useCurrencyFormatter";
import { getLanguageLocale, useLanguageStore } from "../../lib/store/languageStore";
import { useWatchlistStore } from "../../lib/store/watchlistStore";
import type { StockDisplayRow } from "./stockDisplayModel";

interface StockMobileRowProps {
  row: StockDisplayRow;
  onNavigate: (ticker: string) => void;
}

export function StockMobileRow({ row, onNavigate }: StockMobileRowProps) {
  const language = useLanguageStore((state) => state.language);
  const locale = getLanguageLocale(language);
  const { formatMarketCapFromVND } = useCurrencyFormatter(locale);
  const isStarred = useWatchlistStore((state) => state.tickers.has(row.ticker));
  const toggleTicker = useWatchlistStore((state) => state.toggleTicker);
  const change = row.change1d ?? 0;
  const changeClass = change > 0 ? "text-[#ff3b30]" : change < 0 ? "text-[#00c853]" : "text-[#d5c4ab]";
  const changeLabel = `${change > 0 ? "+" : ""}${(change * 100).toFixed(2)}%`;
  const navigateToTicker = () => onNavigate(row.ticker);
  const handleRowKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    navigateToTicker();
  };

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={navigateToTicker}
      onKeyDown={handleRowKeyDown}
      className="grid h-16 w-full grid-cols-[minmax(0,1fr)_auto] items-center border-b border-[#242424] bg-[#0a0a0a] px-3 text-left active:bg-[#151515]"
    >
      <div className="min-w-0">
        <div className="flex min-w-0 items-center gap-2">
          <span className="font-data-primary text-sm font-bold text-[#f4ead3]">{row.ticker}</span>
          <span className="truncate text-xs text-[#a8a8a8]">{row.companyName}</span>
        </div>
        <div className="mt-1 flex min-w-0 items-center gap-2 text-[11px] text-[#d5c4ab]">
          <span>{row.exchange}</span>
          <span className="h-1 w-1 rounded-full bg-[#4a4a4a]" aria-hidden="true" />
          <span className="truncate">{row.sectorName}</span>
          <span className="ml-auto whitespace-nowrap tabular-nums">
            {formatMarketCapFromVND(row.marketCap, { withSymbol: true, symbolSpacer: " " })}
          </span>
        </div>
      </div>
      <div className="ml-2 flex items-center gap-1">
        <span className={`w-[70px] text-right font-data-primary text-sm font-semibold tabular-nums ${changeClass}`}>
          {changeLabel}
        </span>
        <button
          type="button"
          onClick={(event) => {
            event.stopPropagation();
            toggleTicker(row.ticker);
          }}
          className="mobile-touch-target flex h-11 w-11 items-center justify-center text-[#d5c4ab] active:text-[#ffb800]"
          aria-label={isStarred ? "Remove from watchlist" : "Add to watchlist"}
        >
          <Star className={`h-5 w-5 ${isStarred ? "fill-amber-400 text-amber-400" : "text-[#777777]"}`} />
        </button>
      </div>
    </div>
  );
}
