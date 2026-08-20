import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useCurrencyFormatter } from "../../lib/hooks/useCurrencyFormatter";
import { getLanguageLocale, t, useLanguageStore, type Language } from "../../lib/store/languageStore";
import type { StockDisplayRow } from "./stockDisplayModel";
import { stockColumnToApiField } from "./useStockDataset";

export type StockMobileScannerColumnId =
  | "change1d"
  | "change5d"
  | "marketCap"
  | "volume"
  | "tradeValue"
  | "turnoverRate"
  | "freeFloatTurnover"
  | "freeFloatPct"
  | "avgTradeValue30d"
  | "dividendYield"
  | "cashDividendTtmPerShare"
  | "dividendYearsPaid3y"
  | "themeScore"
  | "valuationPeTtm"
  | "valuationPb"
  | "peMedian3y"
  | "pbMedian3y"
  | "peObs3y"
  | "pbObs3y"
  | "peDiscount3yPct"
  | "pbDiscount3yPct"
  | "valuationDiscount3yPct"
  | "eps"
  | "ps"
  | "evEbitda"
  | "peg"
  | "debtEquity"
  | "grossMargin"
  | "netMargin"
  | "revenueGrowth"
  | "profitGrowth"
  | "currentRatio"
  | "freeFloatRate"
  | "foreignRoom"
  | "foreignRoomPct"
  | "foreignOwnershipPct"
  | "maxForeignPct"
  | "pe"
  | "pb"
  | "roe"
  | "roa"
  | "rsi14"
  | "maValue"
  | "macdLine"
  | "macdSignalLine"
  | "bbPosition";

export interface StockMobileScannerColumn {
  id: StockMobileScannerColumnId;
  label: string;
  width?: number;
}

interface StockMobileScannerTableProps {
  rows: StockDisplayRow[];
  isLoading: boolean;
  isError: boolean;
  errorMessage: string | null;
  sortColumn: string | null;
  sortDirection: "asc" | "desc" | null;
  onSortChange: (ordering: string) => void;
  onClientSort?: (columnId: string) => void;
  variant?: "market" | "screener";
  columns?: StockMobileScannerColumn[];
}

const DEFAULT_MARKET_COLUMNS: StockMobileScannerColumn[] = [
  { id: "change1d", label: "1D", width: 68 },
  { id: "change5d", label: "5D", width: 68 },
  { id: "marketCap", label: "marketCap", width: 110 },
  { id: "tradeValue", label: "tradeValue", width: 106 },
  { id: "turnoverRate", label: "turnoverRate", width: 88 },
  { id: "freeFloatTurnover", label: "freeFloatTurnover", width: 104 },
  { id: "pe", label: "P/E", width: 64 },
  { id: "pb", label: "P/B", width: 64 },
  { id: "roe", label: "ROE", width: 72 },
];

const localizedDefaultLabel = (column: StockMobileScannerColumn, language: Language) => {
  if (column.label === "marketCap") return t("screener.marketCap", language);
  if (column.label === "tradeValue") return t("screener.tradeValue", language);
  if (column.label === "turnoverRate") return t("screener.turnoverRate", language);
  if (column.label === "freeFloatTurnover") return t("screener.freeFloatTurnover", language);
  return column.label;
};

function pct(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return "-";
  return `${value > 0 ? "+" : ""}${(value * 100).toFixed(digits)}%`;
}

function valueClass(value: number | null | undefined): string {
  if (value == null) return "text-[#888]";
  return value > 0 ? "text-[#ff3b30]" : value < 0 ? "text-[#00c853]" : "text-[#d5c4ab]";
}

function ratio(value: number | null | undefined): string {
  if (value == null || value === 0 || !Number.isFinite(value)) return "-";
  return value.toFixed(2);
}

function bbLabel(value: string | null | undefined): string {
  if (!value) return "-";
  if (value === "above_upper") return "Upper";
  if (value === "below_lower") return "Lower";
  if (value === "between") return "Mid";
  return value;
}

export function formatPercentPoint(value: number | null | undefined): string {
  if (value == null || value === 0 || !Number.isFinite(value)) return "-";
  return `${value.toFixed(2)}%`;
}

export function StockMobileScannerTable({
  rows,
  isLoading,
  isError,
  errorMessage,
  sortColumn,
  sortDirection,
  onSortChange,
  onClientSort,
  variant = "market",
  columns,
}: StockMobileScannerTableProps) {
  const navigate = useNavigate();
  const language = useLanguageStore((state) => state.language);
  const locale = getLanguageLocale(language);
  const { formatMarketCapFromVND } = useCurrencyFormatter(locale);
  const formatMoneyValue = (value: number) => formatMarketCapFromVND(value, { withSymbol: true, symbolSpacer: " " });
  const resolvedColumns = columns?.length ? columns : DEFAULT_MARKET_COLUMNS;
  const sortBy = (columnId: string) => {
    const apiField = columnId === "ticker" ? "ticker" : stockColumnToApiField[columnId];
    if (!apiField && columnId === "themeScore") {
      onClientSort?.(columnId);
      return;
    }
    if (!apiField) return;
    onSortChange(sortColumn === columnId && sortDirection === "asc" ? `-${apiField}` : apiField);
  };
  const sortAttr = (columnId: string) => {
    if (sortColumn !== columnId) return "none";
    return sortDirection === "desc" ? "descending" : "ascending";
  };
  const renderHeaderButton = (columnId: string, children: ReactNode, align: "left" | "right" = "right") => (
    <button
      type="button"
      aria-sort={sortAttr(columnId)}
      onClick={() => sortBy(columnId)}
      className={`w-full ${align === "left" ? "text-left" : "text-right"} text-inherit`}
    >
      {children}
    </button>
  );
  const renderCell = (row: StockDisplayRow, columnId: StockMobileScannerColumnId) => {
    switch (columnId) {
      case "change1d":
        return <span className={valueClass(row.change1d)}>{pct(row.change1d)}</span>;
      case "change5d":
        return <span className={valueClass(row.change5d)}>{pct(row.change5d)}</span>;
      case "marketCap":
        return <span className="text-[#e2e2e2]">{formatMoneyValue(row.marketCap)}</span>;
      case "avgTradeValue30d":
        return <span className="text-[#d5c4ab]">{row.avgTradeValue30d != null ? formatMoneyValue(row.avgTradeValue30d) : "-"}</span>;
      case "foreignRoom":
        return <span className="text-[#d5c4ab]">{row.foreignRoom != null ? formatMoneyValue(row.foreignRoom) : "-"}</span>;
      case "volume":
        return <span className="text-[#d5c4ab]">{new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 }).format(row.volume)}</span>;
      case "tradeValue":
        return <span className="text-[#d5c4ab]">{formatMoneyValue(row.tradeValue)}</span>;
      case "turnoverRate":
        return <span className="text-[#d5c4ab]">{pct(row.turnoverRate)}</span>;
      case "freeFloatTurnover":
        return <span className="text-[#d5c4ab]">{pct(row.freeFloatTurnoverRate)}</span>;
      case "freeFloatPct":
        return <span className="text-[#d5c4ab]">{formatPercentPoint(row.freeFloatPct)}</span>;
      case "freeFloatRate":
        return <span className="text-[#d5c4ab]">{formatPercentPoint(row.freeFloatRate)}</span>;
      case "dividendYield":
        return <span className="text-[#d5c4ab]">{formatPercentPoint(row.dividendYield)}</span>;
      case "peDiscount3yPct":
      case "pbDiscount3yPct":
      case "valuationDiscount3yPct":
        return <span className={valueClass(row[columnId])}>{formatPercentPoint(row[columnId])}</span>;
      case "grossMargin":
      case "netMargin":
      case "revenueGrowth":
      case "profitGrowth":
      case "foreignRoomPct":
      case "foreignOwnershipPct":
      case "maxForeignPct":
        return <span className={valueClass(row[columnId])}>{formatPercentPoint(row[columnId])}</span>;
      case "pe":
        return <span className="text-[#d5c4ab]">{ratio(row.pe)}</span>;
      case "pb":
        return <span className="text-[#d5c4ab]">{ratio(row.pb)}</span>;
      case "valuationPeTtm":
      case "valuationPb":
      case "peMedian3y":
      case "pbMedian3y":
      case "ps":
      case "evEbitda":
      case "peg":
      case "debtEquity":
      case "currentRatio":
        return <span className="text-[#d5c4ab]">{ratio(row[columnId])}</span>;
      case "eps":
      case "cashDividendTtmPerShare":
      case "dividendYearsPaid3y":
      case "peObs3y":
      case "pbObs3y":
        return <span className="text-[#d5c4ab]">{row[columnId] == null ? "-" : new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(row[columnId] as number)}</span>;
      case "themeScore":
        return <span className="rounded bg-[#ffb800]/10 px-1.5 py-0.5 text-[#ffb800]">{row.themeScore == null ? "-" : row.themeScore.toFixed(1)}</span>;
      case "roe":
        return <span className={valueClass(row.roe)}>{formatPercentPoint(row.roe)}</span>;
      case "roa":
        return <span className={valueClass(row.roa)}>{formatPercentPoint(row.roa)}</span>;
      case "rsi14":
        return <span className="text-[#d5c4ab]">{ratio(row.rsi14)}</span>;
      case "maValue":
        return <span className="text-[#d5c4ab]">{ratio(row.maValue)}</span>;
      case "macdLine":
        return <span className="text-[#d5c4ab]">{ratio(row.macdLine)}</span>;
      case "macdSignalLine":
        return <span className="text-[#d5c4ab]">{ratio(row.macdSignalLine)}</span>;
      case "bbPosition":
        return <span className="text-[#d5c4ab]">{bbLabel(row.bbPosition)}</span>;
    }
  };
  const tableDataProps = variant === "screener"
    ? { "data-mobile-screener-table": true }
    : { "data-mobile-market-scanner": true };

  if (isLoading) {
    return (
      <div className="flex h-full items-center justify-center text-sm text-[#d5c4ab]">
        {t("action.loading", language)}
      </div>
    );
  }

  if (isError) {
    return (
      <div className="flex h-full items-center justify-center px-4 text-center text-sm text-red-400">
        {errorMessage || t("action.error", language)}
      </div>
    );
  }

  if (!rows.length) {
    return (
      <div className="flex h-full items-center justify-center px-4 text-center text-sm text-[#a8a8a8]">
        {t("screener.ui.noResults", language)}
      </div>
    );
  }

  return (
    <div
      {...tableDataProps}
      className="h-full overflow-auto border border-[#2a2a2a] bg-[#0a0a0a] overscroll-x-contain"
    >
      <table
        className="w-full table-fixed border-collapse text-xs"
        style={{ minWidth: 136 + resolvedColumns.reduce((sum, column) => sum + (column.width ?? 84), 0) }}
      >
        <colgroup>
          <col className="w-[136px]" />
          {resolvedColumns.map((column) => (
            <col key={column.id} style={{ width: column.width ?? 84 }} />
          ))}
        </colgroup>
        <thead className="sticky top-0 z-20 bg-[#0c0f0f] text-[#888]">
          <tr className="border-b border-[#2a2a2a]">
            <th
              data-mobile-market-sticky-cell
              className="sticky left-0 z-30 bg-[#0c0f0f] px-3 py-2 text-left shadow-[8px_0_12px_-12px_rgba(255,184,0,0.65)]"
            >
              {renderHeaderButton("ticker", t("screener.ticker", language), "left")}
            </th>
            {resolvedColumns.map((column) => (
              <th key={column.id} className="px-2 py-2 text-right">
                {renderHeaderButton(column.id, localizedDefaultLabel(column, language))}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={row.ticker}
              className={`border-b border-[#242424] ${index % 2 === 0 ? "bg-[#0a0a0a]" : "bg-[#0f1111]"}`}
            >
              <td
                data-mobile-market-sticky-cell
                className="sticky left-0 z-10 bg-inherit px-3 py-2 shadow-[8px_0_12px_-12px_rgba(255,184,0,0.55)]"
              >
                <button
                  type="button"
                  onClick={() => navigate(`/stocks/${row.ticker}`)}
                  className="block min-h-11 w-full text-left"
                >
                  <span className="block font-data-primary text-sm font-bold text-[#ffb800]">{row.ticker}</span>
                  <span className="block truncate text-[10px] text-[#a8a8a8]">{row.companyName}</span>
                </button>
              </td>
              {resolvedColumns.map((column) => (
                <td key={column.id} className="px-2 py-2 text-right font-data-primary tabular-nums">
                  {renderCell(row, column.id)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
