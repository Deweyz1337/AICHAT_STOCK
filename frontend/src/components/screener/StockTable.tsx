import React from "react";
import type { FilterParams } from "../../types/stock";
import { useFilterStore } from "../../lib/store/filterStore";
import StockDesktopTable from "./StockDesktopTable";
import type { StockDisplayRow } from "./stockDisplayModel";
import { useStockDataset } from "./useStockDataset";

interface Column {
  id: string;
  label: string;
  visible: boolean;
  frozen?: boolean;
  align?: "left" | "right" | "center";
  tooltip?: string;
}

interface StockTableProps {
  visibleColumns: Column[];
  density: "comfortable" | "compact";
  activeFilters: Record<string, string[]>;
  showWatchlistOnly?: boolean;
  queryParams?: FilterParams;
  useStoreFilters?: boolean;
  sectorDisplayLevel?: 1 | 2 | 3 | 4;
  onCountChange?: (count: number) => void;
  themePresetId?: string;
  themeSegmentId?: string;
}

export interface StockTableRef {
  exportToCsv: () => void;
}

function exportRowsToCsv(rows: StockDisplayRow[], visibleColumns: Column[], showWatchlistOnly: boolean) {
  if (!rows.length) return;

  const state = useFilterStore.getState();
  const icbFilters = [state.icb_level1, state.icb_level2, state.icb_level3, state.icb_level4].filter(Boolean);

  const filterRows: string[] = [];
  filterRows.push(`"Bộ lọc được áp dụng ngày: ${new Date().toLocaleDateString("vi-VN")} ${new Date().toLocaleTimeString("vi-VN")}"`);
  filterRows.push(`"Tổng số mã: ${rows.length}"`);
  if (showWatchlistOnly) filterRows.push('"Chế độ: Chỉ hiển thị danh mục theo dõi (Watchlist)"');
  if (state.exchange?.length) filterRows.push(`"Sàn giao dịch: ${state.exchange.join(", ")}"`);
  if (icbFilters.length) filterRows.push(`"Ngành nghề (ICB IDs): ${icbFilters.join(" > ")}"`);
  if (state.peFilter) filterRows.push(`"P/E: ${state.peFilter.min ?? "Min"} - ${state.peFilter.max ?? "Max"}"`);
  if (state.pbFilter) filterRows.push(`"P/B: ${state.pbFilter.min ?? "Min"} - ${state.pbFilter.max ?? "Max"}"`);
  if (state.roeFilter) filterRows.push(`"ROE (%): ${state.roeFilter.min ?? "Min"} - ${state.roeFilter.max ?? "Max"}"`);
  if (state.roaFilter) filterRows.push(`"ROA (%): ${state.roaFilter.min ?? "Min"} - ${state.roaFilter.max ?? "Max"}"`);
  if (state.marketCapFilter) filterRows.push(`"Vốn hóa (tỷ VNĐ): ${state.marketCapFilter.min ?? "Min"} - ${state.marketCapFilter.max ?? "Max"}"`);

  filterRows.push("");

  const headerRow = visibleColumns.map((col) => `"${col.label}"`).join(",");
  const csvRows = rows.map((stock) => {
    return visibleColumns.map((col) => {
      let value = stock[col.id as keyof StockDisplayRow];

      if (
        col.id === "change1d" ||
        col.id === "change1w" ||
        col.id === "change1m" ||
        col.id === "change6m" ||
        col.id === "change1y" ||
        col.id === "change3y"
      ) {
        value = value !== null && value !== undefined ? `${(value as number).toFixed(2)}%` : "";
      } else if (col.id === "change5d") {
        value = value !== null && value !== undefined ? `${((value as number) * 100).toFixed(2)}%` : "";
      } else if (col.id === "amplitude" || col.id === "turnoverRate" || col.id === "freeFloatTurnover") {
        value = value != null ? `${((value as number) * 100).toFixed(2)}%` : "";
      } else if (col.id === "roe" || col.id === "roa") {
        value = value !== 0 ? `${(value as number).toFixed(2)}%` : "";
      } else if (col.id === "pe" || col.id === "pb") {
        value = (value as number)?.toFixed(2) || "";
      } else if (["marketCap", "volume", "avgVolume30d", "tradeValue", "dealValue"].includes(col.id)) {
        value = value || 0;
      }

      const strValue = String(value ?? "").replace(/"/g, '""');
      return `"${strValue}"`;
    }).join(",");
  });

  const csvContent = [...filterRows, headerRow, ...csvRows].join("\n");
  const blob = new Blob(["\uFEFF" + csvContent], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", `YueGuXiaoPan_Screener_${new Date().toISOString().slice(0, 10)}.csv`);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

const StockTableComponent = React.forwardRef<StockTableRef, StockTableProps>((props, ref) => {
  const {
    visibleColumns,
    activeFilters,
    showWatchlistOnly = false,
    queryParams,
    useStoreFilters = true,
    sectorDisplayLevel = 3,
    onCountChange,
    themePresetId,
    themeSegmentId,
  } = props;

  const dataset = useStockDataset({
    activeFilters,
    showWatchlistOnly,
    queryParams,
    useStoreFilters,
    sectorDisplayLevel,
    onCountChange,
    themePresetId,
    themeSegmentId,
  });

  React.useImperativeHandle(ref, () => ({
    exportToCsv: () => exportRowsToCsv(dataset.rows, visibleColumns, showWatchlistOnly),
  }), [dataset.rows, showWatchlistOnly, visibleColumns]);

  return <StockDesktopTable {...props} dataset={dataset} />;
});

const StockTable = React.memo(StockTableComponent);
export default StockTable;
