import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactDOM from "react-dom";
import { Link } from "react-router-dom";
import { ArrowDown, ArrowUp, HelpCircle } from "lucide-react";
import { List } from "react-window";
import { getLanguageLocale, t, useLanguageStore } from "../../lib/store/languageStore";
import { useCurrencyFormatter } from "../../lib/hooks/useCurrencyFormatter";
import { useIsMobile } from "../../lib/hooks/useIsMobile";
import { formatNumber, formatVolume, type FormatLocale } from "../../lib/utils";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/ui/tooltip";
import { StockContextMenu, useStockContextMenu } from "./StockContextMenu";
import type { StockDisplayRow } from "./stockDisplayModel";
import { stockColumnToApiField, type StockDatasetModel } from "./useStockDataset";

interface Column {
  id: string;
  label: string;
  visible: boolean;
  frozen?: boolean;
  align?: "left" | "right" | "center";
  tooltip?: string;
}

interface StockDesktopTableProps {
  visibleColumns: Column[];
  density: "comfortable" | "compact";
  dataset: StockDatasetModel;
}

export default function StockDesktopTable({ visibleColumns, density, dataset }: StockDesktopTableProps) {
  const [hoveredTooltip, setHoveredTooltip] = useState<string | null>(null);
  const [tooltipPosition, setTooltipPosition] = useState<{ x: number; y: number } | null>(null);
  const language = useLanguageStore((state) => state.language);
  const locale = getLanguageLocale(language);
  const isMobile = useIsMobile();
  const fmtLocale = language as FormatLocale;
  const sharesLabel = language === "cn" || language === "tw" ? "股" : "CP";
  const { formatMarketCapFromVND, symbol: currencySymbol, convert } = useCurrencyFormatter(locale);
  const { menu: contextMenu, openMenu: openContextMenu, closeMenu: closeContextMenu } = useStockContextMenu();

  const rowHeightPx = density === "compact" ? 28 : 32;
  const headerHeightPx = 40;
  const containerRef = useRef<HTMLDivElement>(null);
  const listWrapperRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<React.ComponentRef<typeof List>>(null);
  const headerScrollRef = useRef<HTMLDivElement | null>(null);
  const [listHeight, setListHeight] = useState(400);
  const [containerWidth, setContainerWidth] = useState(856);

  const columnWidths = useMemo<Record<string, number>>(() => ({
    index: 44,
    ticker: 84,
    company: 310,
    exchange: 78,
    sector: 190,
    change1d: 88,
    change1w: 88,
    change1m: 88,
    change6m: 88,
    change1y: 88,
    change3y: 88,
    change5d: 88,
    amplitude: 88,
    volume: 108,
    avgVolume30d: 118,
    tradeValue: 120,
    dealValue: 120,
    turnoverRate: 90,
    freeFloatTurnover: 110,
    freeFloatPct: 110,
    marketCap: 150,
    avgTradeValue30d: 132,
    dividendYield: 106,
    cashDividendTtmPerShare: 144,
    dividendYearsPaid3y: 110,
    themeScore: 92,
    valuationPeTtm: 92,
    valuationPb: 92,
    peMedian3y: 104,
    pbMedian3y: 104,
    peObs3y: 92,
    pbObs3y: 92,
    peDiscount3yPct: 112,
    pbDiscount3yPct: 112,
    valuationDiscount3yPct: 128,
    eps: 90,
    ps: 78,
    evEbitda: 106,
    peg: 78,
    debtEquity: 110,
    grossMargin: 106,
    netMargin: 106,
    revenueGrowth: 118,
    profitGrowth: 118,
    currentRatio: 104,
    freeFloatRate: 100,
    foreignRoom: 118,
    foreignRoomPct: 112,
    foreignOwnershipPct: 128,
    maxForeignPct: 112,
    pe: 78,
    pb: 78,
    roe: 88,
    roa: 88,
    rsi14: 88,
    maValue: 110,
    macdLine: 96,
    macdSignalLine: 96,
    bbPosition: 110,
  }), []);

  const columnFlex = useMemo<Record<string, number>>(() => ({
    index: 0.25,
    ticker: 0.45,
    company: 1.2,
    exchange: 0.45,
    sector: 1.1,
    change1d: 0.6,
    change1w: 0.6,
    change1m: 0.6,
    change6m: 0.6,
    change1y: 0.6,
    change3y: 0.6,
    change5d: 0.6,
    amplitude: 0.6,
    volume: 0.7,
    avgVolume30d: 0.7,
    tradeValue: 0.85,
    dealValue: 0.85,
    turnoverRate: 0.6,
    freeFloatTurnover: 0.7,
    freeFloatPct: 0.7,
    marketCap: 1.1,
    avgTradeValue30d: 0.85,
    dividendYield: 0.7,
    cashDividendTtmPerShare: 0.9,
    dividendYearsPaid3y: 0.7,
    themeScore: 0.55,
    valuationPeTtm: 0.6,
    valuationPb: 0.6,
    peMedian3y: 0.65,
    pbMedian3y: 0.65,
    peObs3y: 0.55,
    pbObs3y: 0.55,
    peDiscount3yPct: 0.7,
    pbDiscount3yPct: 0.7,
    valuationDiscount3yPct: 0.8,
    eps: 0.6,
    ps: 0.55,
    evEbitda: 0.65,
    peg: 0.55,
    debtEquity: 0.65,
    grossMargin: 0.65,
    netMargin: 0.65,
    revenueGrowth: 0.75,
    profitGrowth: 0.75,
    currentRatio: 0.65,
    freeFloatRate: 0.65,
    foreignRoom: 0.75,
    foreignRoomPct: 0.7,
    foreignOwnershipPct: 0.75,
    maxForeignPct: 0.7,
    pe: 0.55,
    pb: 0.55,
    roe: 0.6,
    roa: 0.6,
    rsi14: 0.6,
    maValue: 0.75,
    macdLine: 0.65,
    macdSignalLine: 0.65,
    bbPosition: 0.75,
  }), []);

  const gridTemplateColumns = useMemo(() => {
    return visibleColumns
      .map((col) => {
        const minWidth = columnWidths[col.id] ?? 100;
        if (col.frozen) return `${minWidth}px`;
        const fr = columnFlex[col.id] ?? 0.6;
        return `minmax(${minWidth}px, ${fr}fr)`;
      })
      .join(" ");
  }, [columnFlex, columnWidths, visibleColumns]);

  const minTotalWidth = useMemo(() => {
    return visibleColumns.reduce((sum, col) => sum + (columnWidths[col.id] ?? 100), 0);
  }, [columnWidths, visibleColumns]);

  const tableWidth = Math.max(containerWidth, minTotalWidth);

  const frozenOffsets = useMemo<Record<string, number>>(() => {
    const offsets: Record<string, number> = {};
    let offset = 0;
    visibleColumns.forEach((col) => {
      if (col.frozen) {
        offsets[col.id] = offset;
        offset += columnWidths[col.id] ?? 100;
      }
    });
    return offsets;
  }, [columnWidths, visibleColumns]);

  useEffect(() => {
    const wrapper = listWrapperRef.current;
    if (!wrapper) return;

    const resizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.target === wrapper && entry.contentRect) {
          setListHeight(Math.max(200, entry.contentRect.height));
          setContainerWidth(entry.contentRect.width || 856);
        }
      }
    });

    resizeObserver.observe(wrapper);
    return () => resizeObserver.disconnect();
  }, [dataset.resultCount]);

  useEffect(() => {
    const wrapper = listWrapperRef.current;
    if (!wrapper) return;

    const handleScroll = () => {
      if (headerScrollRef.current) {
        headerScrollRef.current.scrollLeft = wrapper.scrollLeft;
      }
    };

    wrapper.addEventListener("scroll", handleScroll, { passive: true });
    return () => wrapper.removeEventListener("scroll", handleScroll);
  }, [listHeight]);

  const handleSort = useCallback((columnId: string) => {
    if (columnId === "themeScore") {
      dataset.setClientSort(columnId);
      return;
    }
    const apiField = stockColumnToApiField[columnId];
    if (!apiField) return;

    dataset.clearClientSort();
    if (dataset.sortColumn === columnId) {
      dataset.setOrdering(dataset.sortDirection === "asc" ? `-${apiField}` : apiField);
    } else {
      dataset.setOrdering(apiField);
    }
  }, [dataset]);

  const formatPercent = useCallback((value: number | null) => {
    if (value === null || value === undefined || typeof value !== "number") return "—";
    const displayValue = value * 100;
    if (displayValue === 0) return <span className="text-[#e2e2e2]">0.00%</span>;

    const isPositive = displayValue > 0;
    const colorClass = isPositive ? "text-[#ff3b30]" : "text-[#00c853]";

    return (
      <span className={`flex items-center gap-0.5 justify-end font-data-primary ${colorClass}`}>
        {isPositive ? "+" : ""}{displayValue.toFixed(2)}%
      </span>
    );
  }, []);

  const Row = useCallback(({ index, style, stocks }: { index: number; style: React.CSSProperties; stocks: StockDisplayRow[] }) => {
    const stock = stocks[index];
    const rowBg = index % 2 === 0 ? "bg-[#0a0a0a]" : "bg-[#111111]";
    const change = stock.change1d ?? 0;
    const isUp = change > 0;
    const isDown = change < 0;
    const textDirectionColor = isUp ? "text-[#ff3b30]" : isDown ? "text-[#00c853]" : "text-[#e2e2e2]";

    return (
      <div
        style={{
          ...style,
          display: "grid",
          gridTemplateColumns,
          alignItems: "center",
          width: tableWidth,
        }}
        className={`${rowBg} border-b border-[#2a2a2a] hover:bg-accent/40 cursor-pointer`}
        onContextMenu={(event) => openContextMenu(event, stock.ticker)}
      >
        {visibleColumns.map((col) => {
          const value = col.id === "index" ? index + 1 : stock[col.id as keyof StockDisplayRow];
          let content: React.ReactNode = value as React.ReactNode;

          switch (col.id) {
            case "index":
              content = <span className="text-[#d5c4ab] tabular-nums">{value as number}</span>;
              break;
            case "ticker":
              content = (
                <Link
                  to={`/stocks/${value}`}
                  className="font-bold text-[#e2e2e2] hover:text-[#ffb800] hover:underline"
                  onClick={(event) => event.stopPropagation()}
                >
                  {String(value ?? "")}
                </Link>
              );
              break;
            case "company":
              content = (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <span className="text-[#e2e2e2] truncate block cursor-help" title={String(value ?? "")}>
                      {String(value ?? "")}
                    </span>
                  </TooltipTrigger>
                  <TooltipContent>{String(value ?? "")}</TooltipContent>
                </Tooltip>
              );
              break;
            case "exchange":
              content = <span className="text-[#d5c4ab]">{String(value ?? "")}</span>;
              break;
            case "change1d":
            case "change1w":
            case "change1m":
            case "change6m":
            case "change1y":
            case "change3y":
            case "change5d":
              content = formatPercent(value as number | null);
              break;
            case "pe":
            case "pb":
              content = formatNumber(value as number, 2, false, fmtLocale);
              break;
            case "valuationPeTtm":
            case "valuationPb":
            case "peMedian3y":
            case "pbMedian3y":
            case "ps":
            case "evEbitda":
            case "peg":
            case "debtEquity":
            case "currentRatio":
              content = value != null ? formatNumber(value as number, 2, false, fmtLocale) : "—";
              break;
            case "eps":
            case "cashDividendTtmPerShare":
            case "dividendYearsPaid3y":
            case "peObs3y":
            case "pbObs3y":
              content = value != null ? formatNumber(value as number, col.id === "dividendYearsPaid3y" ? 0 : 0, false, fmtLocale) : "—";
              break;
            case "themeScore":
              content = value != null ? <span className="rounded bg-[#ffb800]/10 px-1.5 py-0.5 text-[#ffb800] tabular-nums">{formatNumber(value as number, 1, false, fmtLocale)}</span> : "—";
              break;
            case "roe":
            case "roa":
            case "grossMargin":
            case "netMargin":
            case "revenueGrowth":
            case "profitGrowth":
            case "freeFloatRate":
            case "foreignRoomPct":
            case "foreignOwnershipPct":
            case "maxForeignPct":
            case "dividendYield":
            case "peDiscount3yPct":
            case "pbDiscount3yPct":
            case "valuationDiscount3yPct":
              content = value !== 0 ? `${formatNumber(value as number, 2, false, fmtLocale)}%` : "—";
              break;
            case "rsi14":
            case "maValue":
            case "macdLine":
            case "macdSignalLine":
              content = value != null ? formatNumber(value as number, 2, false, fmtLocale) : "—";
              break;
            case "bbPosition":
              content = value ? String(value) : "—";
              break;
            case "amplitude":
              content = value != null
                ? <span className="text-[#e2e2e2] font-data-primary tabular-nums">{((value as number) * 100).toFixed(2)}%</span>
                : "—";
              break;
            case "turnoverRate":
            case "freeFloatTurnover":
              content = value != null
                ? <span className="text-[#d5c4ab] font-data-primary tabular-nums">{((value as number) * 100).toFixed(2)}%</span>
                : "—";
              break;
            case "freeFloatPct":
              content = value != null
                ? <span className="text-[#d5c4ab] font-data-primary tabular-nums">{formatNumber(value as number, 2, false, fmtLocale)}%</span>
                : "—";
              break;
            case "tradeValue":
            case "dealValue":
            case "avgTradeValue30d":
            case "foreignRoom":
            case "marketCap": {
              const amount = value as number;
              const formattedDisplay = formatMarketCapFromVND(amount, {
                withSymbol: true,
                symbolSpacer: " ",
                vndTrillionDecimals: 2,
                vndBillionDecimals: 0,
                fxBillionDecimals: 2,
                fxMillionDecimals: 2,
              });
              const convertedValue = convert(amount);
              content = amount > 0 ? (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <span className={`cursor-help whitespace-nowrap tabular-nums ${textDirectionColor}`}>{formattedDisplay}</span>
                  </TooltipTrigger>
                  <TooltipContent>{currencySymbol} {convertedValue.toLocaleString(locale, { maximumFractionDigits: 0 })}</TooltipContent>
                </Tooltip>
              ) : <span className={`whitespace-nowrap tabular-nums ${textDirectionColor}`}>{formattedDisplay}</span>;
              break;
            }
            case "volume":
            case "avgVolume30d": {
              const volume = value as number;
              content = volume > 0 ? (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <span className={`cursor-help whitespace-nowrap tabular-nums ${textDirectionColor}`}>{formatVolume(volume, fmtLocale)}</span>
                  </TooltipTrigger>
                  <TooltipContent>{volume.toLocaleString(locale)} {sharesLabel}</TooltipContent>
                </Tooltip>
              ) : <span className={`whitespace-nowrap tabular-nums ${textDirectionColor}`}>{formatVolume(volume, fmtLocale)}</span>;
              break;
            }
            case "sector":
              content = <span className="text-[#d5c4ab] truncate block">{String(value ?? "")}</span>;
              break;
            case "price":
              content = <span className={textDirectionColor}>{formatNumber(value as number, 2, false, fmtLocale)}</span>;
              break;
            default:
              content = value ? String(value) : "—";
          }

          const isSticky = col.frozen;
          const stickyStyle = isSticky
            ? { position: "sticky" as const, left: frozenOffsets[col.id], zIndex: 10 }
            : undefined;
          const alignClass = col.align === "right" ? "justify-end text-right" : col.align === "center" ? "justify-center text-center" : "justify-start text-left";
          const isColoredCol = ["change1d", "change1w", "change1m", "change6m", "change1y", "change3y", "change5d", "volume", "avgVolume30d", "marketCap", "tradeValue", "dealValue", "price"].includes(col.id);
          const cellColorClass = isColoredCol ? "" : (col.id === "ticker" || col.id === "company" ? "text-[#e2e2e2]" : "text-[#d5c4ab]");

          return (
            <div
              key={col.id}
              className={`${isMobile ? "px-1.5" : "px-2"} text-xs h-full min-w-0 flex items-center border-r border-[#2a2a2a] border-b border-[#2a2a2a] font-data-primary ${alignClass} ${cellColorClass} ${isSticky ? rowBg : ""}`}
              style={stickyStyle}
            >
              {content}
            </div>
          );
        })}
      </div>
    );
  }, [convert, currencySymbol, fmtLocale, formatMarketCapFromVND, formatPercent, frozenOffsets, gridTemplateColumns, isMobile, locale, openContextMenu, sharesLabel, tableWidth, visibleColumns]);

  const memoizedRowProps = useMemo(() => ({ stocks: dataset.rows }), [dataset.rows]);

  if (dataset.isLoading) {
    return (
      <div className="bg-card rounded-lg border border-border/30 p-8 text-center">
        <div className="flex items-center justify-center gap-2">
          <div className="w-4 h-4 border-2 border-primary border-t-transparent rounded-full animate-spin" />
          <p className="text-muted-foreground">Đang tải dữ liệu...</p>
        </div>
      </div>
    );
  }

  if (dataset.isError) {
    return (
      <div className="bg-card rounded-lg border border-border/30 p-8 text-center">
        <p className="text-red-500">{dataset.errorMessage || "Lỗi tải dữ liệu. Vui lòng thử lại."}</p>
      </div>
    );
  }

  if (dataset.rows.length === 0) {
    return (
      <div className="bg-card rounded-lg border border-border/30 p-8 text-center">
        <p className="text-muted-foreground">{t("screener.ui.noResults", language) || "Không tìm thấy cổ phiếu phù hợp với bộ lọc"}</p>
      </div>
    );
  }

  return (
    <>
      <div ref={containerRef} className="h-full w-full bg-[#0a0a0a] rounded-none border border-[#2a2a2a] overflow-hidden flex flex-col">
        <div
          ref={headerScrollRef}
          className="flex-none bg-[#1a1c1c] border-b border-[#2a2a2a]"
          style={{ overflowX: "hidden", overflowY: "visible" }}
        >
          <div
            style={{
              display: "grid",
              gridTemplateColumns,
              height: headerHeightPx,
              alignItems: "center",
              width: tableWidth,
            }}
          >
            {visibleColumns.map((col) => {
              const isSticky = col.frozen;
              const stickyStyle = isSticky
                ? { position: "sticky" as const, left: frozenOffsets[col.id], zIndex: 30 }
                : undefined;
              return (
                <div
                  key={col.id}
              className={`${isMobile ? "px-1.5" : "px-2"} text-[11px] font-bold text-[#d5c4ab] bg-[#1a1c1c] border-r border-[#2a2a2a] border-b border-[#2a2a2a] h-full min-w-0 flex items-center whitespace-nowrap relative ${stockColumnToApiField[col.id] || col.id === "themeScore" ? "cursor-pointer hover:bg-accent/20" : ""} ${col.align === "right" ? "text-right" : col.align === "center" ? "text-center" : "text-left"} ${isSticky ? "bg-[#1a1c1c]" : ""}`}
                  style={stickyStyle}
                  onClick={() => handleSort(col.id)}
                  onMouseEnter={(event) => {
                    if (col.tooltip) {
                      setHoveredTooltip(col.id);
                      const rect = event.currentTarget.getBoundingClientRect();
                      setTooltipPosition({
                        x: rect.left + rect.width / 2,
                        y: rect.top,
                      });
                    }
                  }}
                  onMouseLeave={() => {
                    setHoveredTooltip(null);
                    setTooltipPosition(null);
                  }}
                >
                  <div className="flex w-full min-w-0 items-center justify-center gap-1.5 relative text-center">
                    {col.label}
                    {col.tooltip && <HelpCircle className="w-3 h-3 text-muted-foreground/50" />}
                    {dataset.sortColumn === col.id && (
                      dataset.sortDirection === "asc"
                        ? <ArrowUp className="w-3.5 h-3.5 text-primary" />
                        : <ArrowDown className="w-3.5 h-3.5 text-primary" />
                    )}
                    {dataset.clientSortColumn === col.id && (
                      dataset.clientSortDirection === "asc"
                        ? <ArrowUp className="w-3.5 h-3.5 text-primary" />
                        : <ArrowDown className="w-3.5 h-3.5 text-primary" />
                    )}
                  </div>
                  {hoveredTooltip === col.id && col.tooltip && tooltipPosition && ReactDOM.createPortal(
                    <div
                      className="fixed px-2.5 py-1.5 bg-popover border border-border rounded-md shadow-lg text-xs font-normal normal-case tracking-normal whitespace-nowrap pointer-events-none"
                      style={{
                        left: tooltipPosition.x,
                        top: tooltipPosition.y - 8,
                        transform: "translate(-50%, -100%)",
                        zIndex: 9999,
                      }}
                    >
                      <div className="absolute top-full left-1/2 -translate-x-1/2 border-4 border-transparent border-t-popover" />
                      {col.tooltip}
                    </div>,
                    document.body,
                  )}
                </div>
              );
            })}
          </div>
        </div>

        <div ref={listWrapperRef} className="relative min-h-0 flex-1 overflow-x-auto overflow-y-hidden">
          <List
            className="scrollbar-hide"
            style={{ height: listHeight, width: tableWidth }}
            rowCount={dataset.rows.length}
            rowHeight={rowHeightPx}
            listRef={listRef}
            rowComponent={Row}
            rowProps={memoizedRowProps as never}
            overscanCount={50}
          />
        </div>

        <div className="flex-none h-[28px] px-2.5 border-t border-[#2a2a2a] bg-[#0c0f0f] flex items-center justify-between font-data-secondary text-[11px] text-[#d5c4ab] rounded-none">
          <div className="flex items-center gap-3">
            <span>
              {t("screener.ui.results", language) || "kết quả"}: <span className="text-[#e2e2e2]">{dataset.resultCount}</span>
            </span>
            <span>•</span>
            <span>
              {t("screener.ui.updatedAt", language) || "Cập nhật lúc"}: <span className="text-[#e2e2e2]">{dataset.latestUpdateTime}</span>
            </span>
          </div>
          <span>
            {t("screener.ui.total", language) || "Tổng"}: <span className="text-[#e2e2e2]">{dataset.totalCount}</span>
          </span>
        </div>
      </div>

      {contextMenu.visible && ReactDOM.createPortal(
        <StockContextMenu
          x={contextMenu.x}
          y={contextMenu.y}
          ticker={contextMenu.ticker}
          onClose={closeContextMenu}
        />,
        document.body,
      )}
    </>
  );
}
