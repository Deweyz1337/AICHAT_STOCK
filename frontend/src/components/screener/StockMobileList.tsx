import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { List } from "react-window";
import { formatTranslation, t, useLanguageStore } from "../../lib/store/languageStore";
import type { StockDisplayRow } from "./stockDisplayModel";
import { StockMobileRow } from "./StockMobileRow";
import { MobileSortSheet } from "./MobileSortSheet";

interface StockMobileListProps {
  rows: StockDisplayRow[];
  isLoading: boolean;
  isError: boolean;
  errorMessage: string | null;
  ordering: string;
  onSortChange: (ordering: string) => void;
}

function MobileRowRenderer({
  index,
  style,
  rows,
  onNavigate,
}: {
  index: number;
  style: React.CSSProperties;
  rows: StockDisplayRow[];
  onNavigate: (ticker: string) => void;
}) {
  return (
    <div style={style}>
      <StockMobileRow row={rows[index]} onNavigate={onNavigate} />
    </div>
  );
}

export function StockMobileList({
  rows,
  isLoading,
  isError,
  errorMessage,
  ordering,
  onSortChange,
}: StockMobileListProps) {
  const navigate = useNavigate();
  const language = useLanguageStore((state) => state.language);
  const containerRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<React.ComponentRef<typeof List>>(null);
  const [listHeight, setListHeight] = useState(400);
  const [isSortOpen, setIsSortOpen] = useState(false);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (entry?.contentRect) {
        setListHeight(Math.max(220, entry.contentRect.height));
      }
    });

    observer.observe(container);
    return () => observer.disconnect();
  }, []);

  const onNavigate = useCallback((ticker: string) => {
    navigate(`/stocks/${ticker}`);
  }, [navigate]);

  const rowProps = useMemo(() => ({ rows, onNavigate }), [onNavigate, rows]);

  if (isLoading) {
    return (
      <div className="flex h-full items-center justify-center text-sm text-[#d5c4ab]">
        Đang tải dữ liệu...
      </div>
    );
  }

  if (isError) {
    return (
      <div className="flex h-full items-center justify-center px-4 text-center text-sm text-red-400">
        {errorMessage || "Lỗi tải dữ liệu. Vui lòng thử lại."}
      </div>
    );
  }

  if (!rows.length) {
    return (
      <div className="flex h-full items-center justify-center px-4 text-center text-sm text-[#a8a8a8]">
        Không tìm thấy cổ phiếu phù hợp.
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col border border-[#2a2a2a] bg-[#0a0a0a]" data-mobile-stock-list>
      <div className="flex h-11 flex-none items-center justify-between border-b border-[#2a2a2a] bg-[#0c0f0f] px-3">
        <span className="text-xs font-semibold text-[#d5c4ab]">
          {formatTranslation("market.symbolCount", language, { count: rows.length.toLocaleString("vi-VN") })}
        </span>
        <button
          type="button"
          onClick={() => setIsSortOpen(true)}
          className="mobile-touch-target inline-flex h-9 items-center gap-2 px-2 text-xs font-semibold text-[#ffb800]"
        >
          <SlidersHorizontal className="h-4 w-4" />
          {t("ms.sortLabel", language)}
        </button>
      </div>
      <div ref={containerRef} className="min-h-0 flex-1">
        <List
          className="scrollbar-hide"
          style={{ height: listHeight, width: "100%" }}
          rowCount={rows.length}
          rowHeight={64}
          listRef={listRef}
          rowComponent={MobileRowRenderer}
          rowProps={rowProps as never}
          overscanCount={8}
        />
      </div>
      <MobileSortSheet
        open={isSortOpen}
        onOpenChange={setIsSortOpen}
        ordering={ordering}
        onSortChange={onSortChange}
      />
    </div>
  );
}
