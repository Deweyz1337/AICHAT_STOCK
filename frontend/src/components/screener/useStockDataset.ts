import { useEffect, useMemo, useState } from "react";
import { useStocks } from "../../lib/hooks/useStocks";
import { useAuthStore } from "../../lib/store/authStore";
import { useFilterStore } from "../../lib/store/filterStore";
import { getCompanyDisplayName, getLanguageLocale, useLanguageStore } from "../../lib/store/languageStore";
import { useWatchlistStore } from "../../lib/store/watchlistStore";
import { scoreStockForTheme } from "../../lib/screener/themePresets";
import type { FilterParams, Stock } from "../../types/stock";
import { normalizeStockRows, parseNumberOrZero, type StockDisplayRow } from "./stockDisplayModel";

export interface StockDatasetModel {
  rows: StockDisplayRow[];
  allRows: StockDisplayRow[];
  isLoading: boolean;
  isError: boolean;
  errorMessage: string | null;
  ordering: string;
  setOrdering: (ordering: string) => void;
  sortColumn: string | null;
  sortDirection: "asc" | "desc" | null;
  clientSortColumn: string | null;
  clientSortDirection: "asc" | "desc";
  setClientSort: (columnId: string) => void;
  clearClientSort: () => void;
  latestUpdateTime: string;
  resultCount: number;
  totalCount: number;
}

interface UseStockDatasetOptions {
  activeFilters: Record<string, string[]>;
  showWatchlistOnly?: boolean;
  queryParams?: FilterParams;
  useStoreFilters?: boolean;
  sectorDisplayLevel?: 1 | 2 | 3 | 4;
  onCountChange?: (count: number) => void;
  themePresetId?: string;
  themeSegmentId?: string;
}

export const stockColumnToApiField: Record<string, string> = {
  ticker: "ticker",
  company: "name",
  exchange: "exchange",
  change1d: "change_1d",
  change5d: "change_5d",
  volume: "volume",
  tradeValue: "trade_value",
  marketCap: "market_cap",
  pe: "pe_ratio",
  pb: "pb_ratio",
  roe: "roe",
  roa: "roa",
  amplitude: "amplitude",
  turnoverRate: "turnover_rate",
  freeFloatTurnover: "free_float_turnover_rate",
  freeFloatPct: "free_float_rate",
  valuationPeTtm: "valuation_pe_ttm",
  valuationPb: "valuation_pb",
  peMedian3y: "pe_median_3y",
  pbMedian3y: "pb_median_3y",
  peObs3y: "pe_obs_3y",
  pbObs3y: "pb_obs_3y",
  peDiscount3yPct: "pe_discount_3y_pct",
  pbDiscount3yPct: "pb_discount_3y_pct",
  valuationDiscount3yPct: "valuation_discount_3y_pct",
  eps: "eps",
  ps: "ps",
  evEbitda: "ev_ebitda",
  peg: "peg",
  debtEquity: "debt_equity",
  grossMargin: "gross_margin",
  netMargin: "net_margin",
  revenueGrowth: "revenue_growth",
  profitGrowth: "profit_growth",
  currentRatio: "current_ratio",
  freeFloatRate: "free_float_rate",
  foreignRoom: "foreign_room",
  foreignRoomPct: "foreign_room_pct",
  foreignOwnershipPct: "foreign_ownership_pct",
  maxForeignPct: "max_foreign_pct",
  avgTradeValue30d: "avg_trade_value_30d",
  dividendYield: "dividend_yield",
  cashDividendTtmPerShare: "cash_dividend_ttm_per_share",
  dividendYearsPaid3y: "dividend_years_paid_3y",
  rsi14: "rsi_14",
  maValue: "ma_value",
  macdLine: "macd_line",
  macdSignalLine: "macd_signal_line",
  bbPosition: "bb_position",
  dealValue: "deal_value",
};

const stockApiFieldToColumn = Object.entries(stockColumnToApiField).reduce<Record<string, string>>(
  (acc, [column, apiField]) => {
    acc[apiField] = column;
    return acc;
  },
  {},
);

function getLocalizedLabel(
  names: { vn?: string | null; en?: string | null; cn?: string | null; tw?: string | null } | null | undefined,
  fallback: string,
  language: string,
) {
  if (!names) return fallback;
  if (language === "en") return names.en || names.vn || fallback;
  if (language === "cn") return names.cn || names.vn || fallback;
  if (language === "tw") return names.tw || names.vn || fallback;
  return names.vn || fallback;
}

function getIcbLevelName(row: Stock, level: 1 | 2 | 3 | 4, language: string) {
  const payload = row[`icb_level${level}`];
  return getLocalizedLabel(payload?.names, payload?.name || row.sector_name || "-", language);
}

export function useStockDataset({
  activeFilters,
  showWatchlistOnly = false,
  queryParams,
  useStoreFilters = true,
  sectorDisplayLevel = 3,
  onCountChange,
  themePresetId,
  themeSegmentId = "default",
}: UseStockDatasetOptions): StockDatasetModel {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const searchTerm = useFilterStore((state) => state.searchTerm);
  const ordering = useFilterStore((state) => state.ordering);
  const setOrdering = useFilterStore((state) => state.setOrdering);
  const language = useLanguageStore((state) => state.language);
  const locale = getLanguageLocale(language);
  const [clientSortColumn, setClientSortColumn] = useState<string | null>(null);
  const [clientSortDirection, setClientSortDirection] = useState<"asc" | "desc">("desc");

  const { sortColumn, sortDirection } = useMemo(() => {
    if (!ordering) return { sortColumn: null, sortDirection: null };
    const isDesc = ordering.startsWith("-");
    const apiField = isDesc ? ordering.slice(1) : ordering;
    return {
      sortColumn: stockApiFieldToColumn[apiField] || null,
      sortDirection: isDesc ? ("desc" as const) : ("asc" as const),
    };
  }, [ordering]);

  const effectiveQueryParams = useMemo<FilterParams | undefined>(() => {
    if (useStoreFilters) return queryParams;
    return {
      ...(queryParams || {}),
      ...(ordering ? { ordering } : {}),
    };
  }, [queryParams, ordering, useStoreFilters]);

  const { data, isLoading, error } = useStocks({ params: effectiveQueryParams, useStoreFilters });

  const allRows = useMemo<StockDisplayRow[]>(() => {
    if (!data) return [];
    const apiRows = Array.isArray(data) ? data : data.results;
    if (!apiRows) return [];

    return normalizeStockRows(apiRows).map((row) => {
      const raw = row.raw;
      const icbLevel1Name = getIcbLevelName(raw, 1, language);
      const icbLevel2Name = getIcbLevelName(raw, 2, language);
      const icbLevel3Name = getIcbLevelName(raw, 3, language);
      const icbLevel4Name = getIcbLevelName(raw, 4, language);
      const sectorByLevel = {
        1: icbLevel1Name,
        2: icbLevel2Name,
        3: icbLevel3Name,
        4: icbLevel4Name,
      };

      return {
        ...row,
        company: getCompanyDisplayName(raw, language, raw.ticker),
        companyName: getCompanyDisplayName(raw, language, raw.ticker),
        exchange: raw.exchange || "-",
        sector: sectorByLevel[sectorDisplayLevel] || icbLevel3Name || raw.sector_name || "-",
        sectorName: sectorByLevel[sectorDisplayLevel] || icbLevel3Name || raw.sector_name || "-",
        icbLevel1Name,
        icbLevel2Name,
        icbLevel3Name,
        icbLevel4Name,
        sectorCode: String((raw as Stock & { icb_level1_id?: string | number | null }).icb_level1_id ?? raw.sector_code ?? ""),
        industryCode: String((raw as Stock & { industry_code?: string | number | null }).industry_code ?? ""),
        change1d: parseNumberOrZero(raw.change_1d),
        change1w: parseNumberOrZero(raw.change_1w),
        change1m: parseNumberOrZero(raw.change_1m),
        change6m: parseNumberOrZero(raw.change_6m),
        change1y: parseNumberOrZero(raw.change_1y),
        change3y: parseNumberOrZero(raw.change_3y),
        change5d: raw.change_5d != null ? parseNumberOrZero(raw.change_5d) : null,
        freeFloatTurnover: raw.free_float_turnover_rate != null ? parseNumberOrZero(raw.free_float_turnover_rate) : null,
        freeFloatTurnoverRate: raw.free_float_turnover_rate != null ? parseNumberOrZero(raw.free_float_turnover_rate) : null,
        freeFloatPct: raw.free_float_rate != null
          ? parseNumberOrZero(raw.free_float_rate)
          : row.freeFloatPct,
        themeScore: themePresetId ? scoreStockForTheme(raw, themePresetId, themeSegmentId).theme_score : null,
        lastUpdated: (raw as Stock & { last_updated?: string | null }).last_updated || null,
      };
    });
  }, [data, language, sectorDisplayLevel, themePresetId, themeSegmentId]);

  const setClientSort = (columnId: string) => {
    setClientSortColumn((current) => {
      if (current === columnId) {
        setClientSortDirection((direction) => direction === "asc" ? "desc" : "asc");
        return current;
      }
      setClientSortDirection("desc");
      return columnId;
    });
    if (columnId === "themeScore") setOrdering("");
  };

  const rows = useMemo(() => {
    let results = allRows;

    if (searchTerm.trim()) {
      const term = searchTerm.trim().toUpperCase();
      return results.filter((stock) => stock.ticker.toUpperCase().includes(term));
    }

    if (activeFilters.exchange?.length) {
      results = results.filter((stock) => activeFilters.exchange.includes(stock.exchange));
    }

    if (activeFilters.sector?.length) {
      results = results.filter((stock) => activeFilters.sector.includes(stock.sectorCode));
    }

    if (activeFilters.industry?.length) {
      results = results.filter((stock) => activeFilters.industry.includes(stock.industryCode));
    }

    if (activeFilters.pe?.length) {
      results = results.filter((stock) => {
        const pe = stock.pe;
        if (pe === 0) return false;
        return activeFilters.pe.some((range) => {
          if (range === "low") return pe < 15;
          if (range === "medium") return pe >= 15 && pe <= 25;
          if (range === "high") return pe > 25;
          return false;
        });
      });
    }

    if (activeFilters.roe?.length) {
      results = results.filter((stock) => {
        const roe = stock.roe;
        if (roe === 0) return false;
        return activeFilters.roe.some((range) => {
          if (range === "low") return roe < 10;
          if (range === "medium") return roe >= 10 && roe <= 20;
          if (range === "high") return roe > 20;
          return false;
        });
      });
    }

    if (showWatchlistOnly && isAuthenticated) {
      const tickers = useWatchlistStore.getState().tickers;
      results = results.filter((stock) => tickers.has(stock.ticker));
    }

    if (clientSortColumn) {
      const direction = clientSortDirection === "asc" ? 1 : -1;
      results = [...results].sort((a, b) => {
        const aValue = a[clientSortColumn as keyof StockDisplayRow];
        const bValue = b[clientSortColumn as keyof StockDisplayRow];
        const aNum = typeof aValue === "number" ? aValue : Number.NEGATIVE_INFINITY;
        const bNum = typeof bValue === "number" ? bValue : Number.NEGATIVE_INFINITY;
        return (aNum - bNum) * direction || a.ticker.localeCompare(b.ticker);
      });
    } else if (themePresetId && !ordering) {
      results = [...results].sort((a, b) => (b.themeScore ?? -1) - (a.themeScore ?? -1) || a.ticker.localeCompare(b.ticker));
    }

    return results;
  }, [activeFilters, allRows, clientSortColumn, clientSortDirection, isAuthenticated, ordering, searchTerm, showWatchlistOnly, themePresetId]);

  useEffect(() => {
    onCountChange?.(rows.length);
  }, [rows.length, onCountChange]);

  const latestUpdateTime = useMemo(() => {
    if (allRows.length === 0) return new Date().toLocaleTimeString(locale);
    let latest = 0;
    allRows.forEach((row) => {
      if (row.lastUpdated) {
        const timestamp = new Date(row.lastUpdated).getTime();
        if (timestamp > latest) latest = timestamp;
      }
    });
    if (latest > 0) {
      const date = new Date(latest);
      return `${date.toLocaleTimeString(locale)} ${date.toLocaleDateString(locale)}`;
    }
    return new Date().toLocaleTimeString(locale);
  }, [allRows, locale]);

  return {
    rows,
    allRows,
    isLoading,
    isError: Boolean(error),
    errorMessage: error instanceof Error ? error.message : error ? "Lỗi tải dữ liệu. Vui lòng thử lại." : null,
    ordering: ordering ?? "",
    setOrdering,
    sortColumn,
    sortDirection,
    clientSortColumn,
    clientSortDirection,
    setClientSort,
    clearClientSort: () => setClientSortColumn(null),
    latestUpdateTime,
    resultCount: rows.length,
    totalCount: allRows.length,
  };
}
