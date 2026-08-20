import { useState, useRef, useEffect, useMemo, useCallback } from "react";
import { Columns3, Download, X, ChevronDown, Star, Loader2 } from "lucide-react";
import { ICBFilterDropdown } from "./ICBFilterDropdown";
import { RangeFilterDropdown } from "./RangeFilterDropdown";
import { useLanguageStore, getLanguageLocale, t } from "../../lib/store/languageStore";
import { useCurrencyFormatter } from "../../lib/hooks/useCurrencyFormatter";

interface Column {
  id: string;
  label: string;
  visible: boolean;
  frozen?: boolean;
  align?: "left" | "right" | "center";
}

interface ICBFilter {
  icb_level1?: string;
  icb_level2?: string;
  icb_level3?: string;
  icb_level4?: string;
}

interface RangeFilter {
  min?: number;
  max?: number;
}

interface TableToolbarProps {
  columns: Column[];
  onColumnsChange: (columns: Column[]) => void;
  density: "comfortable" | "compact";
  onDensityChange: (density: "comfortable" | "compact") => void;
  icbFilter?: ICBFilter;
  onICBFilterApply?: (filters: ICBFilter) => void;
  onICBFilterClear?: () => void;
  selectedExchanges?: string[];
  onExchangeChange?: (exchanges: string[]) => void;
  // Range filters
  peFilter?: RangeFilter;
  onPEFilterChange?: (min: number | null, max: number | null) => void;
  pbFilter?: RangeFilter;
  onPBFilterChange?: (min: number | null, max: number | null) => void;
  roeFilter?: RangeFilter;
  onROEFilterChange?: (min: number | null, max: number | null) => void;
  roaFilter?: RangeFilter;
  onROAFilterChange?: (min: number | null, max: number | null) => void;
  marketCapFilter?: RangeFilter;
  onMarketCapFilterChange?: (min: number | null, max: number | null) => void;
  onClearAllFilters?: () => void;
  showWatchlistOnly?: boolean;
  onWatchlistToggle?: () => void;
  isAuthenticated?: boolean;
  onExport?: () => void;
}

export function TableToolbar({
  columns,
  onColumnsChange,
  density,
  onDensityChange,
  icbFilter,
  onICBFilterApply,
  onICBFilterClear,
  selectedExchanges = [],
  onExchangeChange,
  peFilter,
  onPEFilterChange,
  pbFilter,
  onPBFilterChange,
  roeFilter,
  onROEFilterChange,
  roaFilter,
  onROAFilterChange,
  marketCapFilter,
  onMarketCapFilterChange,
  onClearAllFilters,
  showWatchlistOnly = false,
  onWatchlistToggle,
  isAuthenticated = false,
  onExport,
}: TableToolbarProps) {
  const [showColumnPanel, setShowColumnPanel] = useState(false);
  const [showExchangeDropdown, setShowExchangeDropdown] = useState(false);
  // Export and Clear loading states
  const [isExporting, setIsExporting] = useState(false);
  const [isClearing, setIsClearing] = useState(false);

  const language = useLanguageStore(state => state.language);

  const exchangeRef = useRef<HTMLDivElement>(null);
  const columnRef = useRef<HTMLDivElement>(null);

  // Close dropdowns on outside click
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (exchangeRef.current && !exchangeRef.current.contains(event.target as Node)) {
        setShowExchangeDropdown(false);
      }
      if (columnRef.current && !columnRef.current.contains(event.target as Node)) {
        setShowColumnPanel(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleExportClick = async () => {
    if (!onExport) return;
    setIsExporting(true);
    // Allow React to render the spinner before starting the heavy export process
    await new Promise(resolve => setTimeout(resolve, 50));
    try {
      await onExport();
    } finally {
      // Small delay to ensure the spinner is visible for at least a moment to show feedback
      setTimeout(() => setIsExporting(false), 300);
    }
  };

  const handleClearClick = async () => {
    if (!onClearAllFilters) return;
    setIsClearing(true);
    // Allow React to render the spinner before executing the clear
    await new Promise(resolve => setTimeout(resolve, 50));
    try {
      onClearAllFilters();
    } finally {
      // Keep it spinning for a moment for visual feedback
      setTimeout(() => setIsClearing(false), 300);
    }
  };

  const handleExchangeClick = () => {
    setShowExchangeDropdown(!showExchangeDropdown);
    setShowColumnPanel(false);
  };

  const handleColumnClick = () => {
    setShowColumnPanel(!showColumnPanel);
    setShowExchangeDropdown(false);
  };

  const handleICBOpen = (isOpen: boolean) => {
    if (isOpen) {
      setShowExchangeDropdown(false);
      setShowColumnPanel(false);
    }
  };

  const toggleColumn = (columnId: string) => {
    const updatedColumns = columns.map((col) =>
      col.id === columnId ? { ...col, visible: !col.visible } : col
    );
    onColumnsChange(updatedColumns);
  };

  const exchanges = [
    { value: "HOSE", label: "HOSE" },
    { value: "HNX", label: "HNX" },
    { value: "UPCOM", label: "UPCOM" },
  ];

  const locale = getLanguageLocale(language);
  const { formatNumberMax, formatMarketCapFromVND, unconvert } = useCurrencyFormatter(locale);

  const handleMarketCapChange = (min: number | null, max: number | null, isCustom?: boolean) => {
    if (!onMarketCapFilterChange) return;
    if (!isCustom) {
      // Preset option click, already holds raw VND value
      onMarketCapFilterChange(min, max);
      return;
    }
    // Custom user input -> just unconvert back to VND
    const finalMin = min !== null ? unconvert(min) : null;
    const finalMax = max !== null ? unconvert(max) : null;

    onMarketCapFilterChange(finalMin, finalMax);
  };

  const formatRangeLabel = useCallback((min?: number, max?: number, suffix = "") => {
    const formatValue = (val: number) => `${formatNumberMax(val, 2, true)}${suffix}`;
    if (min !== undefined && max !== undefined) {
      return `${formatValue(min)} - ${formatValue(max)}`;
    }
    if (min !== undefined) {
      return `>= ${formatValue(min)}`;
    }
    if (max !== undefined) {
      return `<= ${formatValue(max)}`;
    }
    return "";
  }, [formatNumberMax]);

  const formatMarketCapValue = useCallback((amountVND: number) => {
    return formatMarketCapFromVND(amountVND, {
      withSymbol: true,
      symbolSpacer: " ",
      vndTrillionDecimals: 2,
      vndBillionDecimals: 2,
      fxBillionDecimals: 2,
      fxMillionDecimals: 2,
      useMaxDecimals: true,
    });
  }, [formatMarketCapFromVND]);

  const formatMarketCapRange = useCallback((min?: number, max?: number) => {
    if (min !== undefined && max !== undefined) {
      return `${formatMarketCapValue(min)} - ${formatMarketCapValue(max)}`;
    }
    if (min !== undefined) {
      return `>= ${formatMarketCapValue(min)}`;
    }
    if (max !== undefined) {
      return `<= ${formatMarketCapValue(max)}`;
    }
    return "";
  }, [formatMarketCapValue]);

  const labelWithRange = useCallback((key: string, min?: number, max?: number, suffix = "") => {
    const base = t(key, language) || "";
    const range = formatRangeLabel(min, max, suffix);
    return range ? `${base} (${range})` : base;
  }, [language, formatRangeLabel]);

  const labelWithMarketCap = useCallback((key: string, min?: number, max?: number) => {
    const base = t(key, language) || "";
    const range = formatMarketCapRange(min, max);
    return range ? `${base} (${range})` : base;
  }, [language, formatMarketCapRange]);

  const peOptions = useMemo(
    () => [
      {
        key: "pe-low",
        max: 15,
        label: labelWithRange("filter.pe.low", undefined, 15),
      },
      {
        key: "pe-medium",
        min: 15,
        max: 25,
        label: labelWithRange("filter.pe.medium", 15, 25),
      },
      {
        key: "pe-high",
        min: 25,
        label: labelWithRange("filter.pe.high", 25, undefined),
      },
    ],
    [labelWithRange]
  );

  const pbOptions = useMemo(
    () => [
      {
        key: "pb-low",
        max: 1,
        label: labelWithRange("filter.pb.low", undefined, 1),
      },
      {
        key: "pb-medium",
        min: 1,
        max: 2,
        label: labelWithRange("filter.pb.medium", 1, 2),
      },
      {
        key: "pb-high",
        min: 2,
        label: labelWithRange("filter.pb.high", 2, undefined),
      },
    ],
    [labelWithRange]
  );

  const roeOptions = useMemo(
    () => [
      {
        key: "roe-low",
        max: 10,
        label: labelWithRange("filter.roe.low", undefined, 10, "%"),
      },
      {
        key: "roe-medium",
        min: 10,
        max: 20,
        label: labelWithRange("filter.roe.medium", 10, 20, "%"),
      },
      {
        key: "roe-high",
        min: 20,
        label: labelWithRange("filter.roe.high", 20, undefined, "%"),
      },
    ],
    [labelWithRange]
  );

  const roaOptions = useMemo(
    () => [
      {
        key: "roa-low",
        max: 5,
        label: labelWithRange("filter.roa.low", undefined, 5, "%"),
      },
      {
        key: "roa-medium",
        min: 5,
        max: 10,
        label: labelWithRange("filter.roa.medium", 5, 10, "%"),
      },
      {
        key: "roa-high",
        min: 10,
        label: labelWithRange("filter.roa.high", 10, undefined, "%"),
      },
    ],
    [labelWithRange]
  );

  const marketCapOptions = useMemo(
    () => [
      {
        key: "mc-small",
        max: 2_000_000_000_000,
        label: labelWithMarketCap("filter.marketCap.small", undefined, 2_000_000_000_000),
      },
      {
        key: "mc-mid",
        min: 2_000_000_000_000,
        max: 10_000_000_000_000,
        label: labelWithMarketCap("filter.marketCap.mid", 2_000_000_000_000, 10_000_000_000_000),
      },
      {
        key: "mc-large",
        min: 10_000_000_000_000,
        max: 200_000_000_000_000,
        label: labelWithMarketCap("filter.marketCap.large", 10_000_000_000_000, 200_000_000_000_000),
      },
      {
        key: "mc-mega",
        min: 200_000_000_000_000,
        label: labelWithMarketCap("filter.marketCap.mega", 200_000_000_000_000, undefined),
      },
    ],
    [labelWithMarketCap]
  );

  const handleExchangeToggle = (exchange: string) => {
    if (!onExchangeChange) return;
    const updated = selectedExchanges.includes(exchange)
      ? selectedExchanges.filter(e => e !== exchange)
      : [...selectedExchanges, exchange];
    onExchangeChange(updated);
  };

  const clearExchanges = () => {
    if (onExchangeChange) {
      onExchangeChange([]);
    }
  };

  const getExchangeLabel = () => {
    if (selectedExchanges.length === 0) return t('filter.exchange', language) || 'Exchange';
    if (selectedExchanges.length === 1) return selectedExchanges[0];
    return `${selectedExchanges.length}`;
  };

  const hasAnyFilters =
    selectedExchanges.length > 0 ||
    !!icbFilter?.icb_level1 ||
    !!icbFilter?.icb_level2 ||
    !!icbFilter?.icb_level3 ||
    !!icbFilter?.icb_level4 ||
    peFilter?.min !== undefined ||
    peFilter?.max !== undefined ||
    pbFilter?.min !== undefined ||
    pbFilter?.max !== undefined ||
    roeFilter?.min !== undefined ||
    roeFilter?.max !== undefined ||
    roaFilter?.min !== undefined ||
    roaFilter?.max !== undefined ||
    marketCapFilter?.min !== undefined ||
    marketCapFilter?.max !== undefined;

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-foreground">Stock Screener</h1>
      </div>

      {/* Toolbar Actions */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          {/* Column Chooser */}
          <div className="relative" ref={columnRef}>
            <button
              onClick={handleColumnClick}
              className="inline-flex items-center gap-2 px-3 py-2 bg-secondary text-secondary-foreground rounded-lg text-sm hover:bg-secondary/80 transition-colors"
            >
              <Columns3 className="w-4 h-4" />
              {t('screener.ui.columnsBtn', language) || 'Columns'}
            </button>

            {showColumnPanel && (
              <div className="absolute top-full left-0 mt-2 w-64 bg-popover border border-border rounded-lg shadow-lg z-50 p-3">
                <div className="space-y-2">
                  <div className="flex items-center justify-between pb-2 border-b border-border">
                    <span className="text-sm font-medium text-foreground">
                      {t('screener.ui.columns', language) || 'Hiển thị cột'}
                    </span>
                    <button
                      onClick={() => setShowColumnPanel(false)}
                      className="text-muted-foreground hover:text-foreground"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                  <div className="space-y-1 max-h-64 overflow-y-auto">
                    {columns.map((column) => (
                      <label
                        key={column.id}
                        className="flex items-center gap-2 py-1.5 px-2 rounded hover:bg-secondary/50 cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={column.visible}
                          onChange={() => toggleColumn(column.id)}
                          className="w-4 h-4 rounded border-border text-primary focus:ring-2 focus:ring-primary/20"
                        />
                        <span className="text-sm text-foreground">{column.label}</span>
                        {column.frozen && (
                          <span className="ml-auto text-xs text-muted-foreground">
                            {t('screener.ui.frozen', language) || '(Cố định)'}
                          </span>
                        )}
                      </label>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Density Toggle */}
          <div className="flex items-center gap-0.5 bg-secondary rounded-lg p-0.5">
            <button
              onClick={() => onDensityChange("comfortable")}
              className={`px-3 py-1.5 rounded text-sm font-medium transition-colors ${density === "comfortable"
                ? "bg-primary text-primary-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground hover:bg-muted"
                }`}
            >
              {t('screener.ui.comfortable', language) || 'Comfortable'}
            </button>
            <button
              onClick={() => onDensityChange("compact")}
              className={`px-3 py-1.5 rounded text-sm font-medium transition-colors ${density === "compact"
                ? "bg-primary text-primary-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground hover:bg-muted"
                }`}
            >
              {t('screener.ui.compact', language) || 'Compact'}
            </button>
          </div>

          {/* Watchlist Toggle */}
          {isAuthenticated && onWatchlistToggle && (
            <button
              onClick={onWatchlistToggle}
              className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-all cursor-pointer ${showWatchlistOnly
                ? 'bg-amber-500/15 text-amber-500 border border-amber-500/30 shadow-sm shadow-amber-500/10'
                : 'bg-secondary text-secondary-foreground hover:bg-secondary/80'
                }`}
            >
              <Star size={14} className={showWatchlistOnly ? 'fill-amber-400 text-amber-400' : ''} />
              {t('filter.watchlist', language) || 'Watchlist'}
            </button>
          )}

          {/* Separator */}
          <div className="w-px h-6 bg-border mx-1" />

          {/* Exchange Filter */}
          {onExchangeChange && (
            <div className="relative" ref={exchangeRef}>
              <div
                onClick={handleExchangeClick}
                className={`inline-flex items-center gap-2 px-3 py-2 rounded-lg text-sm transition-colors cursor-pointer ${selectedExchanges.length > 0
                  ? 'bg-primary/10 text-primary border border-primary/30'
                  : 'bg-secondary text-secondary-foreground hover:bg-secondary/80'
                  }`}
              >
                <span>{getExchangeLabel()}</span>
                {selectedExchanges.length > 0 && (
                  <span
                    onClick={(e) => {
                      e.stopPropagation();
                      clearExchanges();
                    }}
                    className="p-0.5 hover:bg-primary/20 rounded cursor-pointer"
                  >
                    <X className="w-3 h-3" />
                  </span>
                )}
                <ChevronDown className={`w-3.5 h-3.5 transition-transform ${showExchangeDropdown ? 'rotate-180' : ''}`} />
              </div>

              {showExchangeDropdown && (
                <div className="absolute top-full left-0 mt-2 w-40 bg-popover border border-border rounded-lg shadow-lg z-50 py-1">
                  {exchanges.map(ex => (
                    <div
                      key={ex.value}
                      onClick={() => handleExchangeToggle(ex.value)}
                      className={`w-full flex items-center gap-2 px-3 py-2 text-sm transition-colors cursor-pointer ${selectedExchanges.includes(ex.value)
                        ? 'bg-primary/10 text-primary'
                        : 'text-foreground hover:bg-accent/50'
                        }`}
                    >
                      <div className={`w-4 h-4 rounded border flex items-center justify-center ${selectedExchanges.includes(ex.value)
                        ? 'bg-primary border-primary'
                        : 'border-muted-foreground/50'
                        }`}>
                        {selectedExchanges.includes(ex.value) && (
                          <svg className="w-3 h-3 text-primary-foreground" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
                            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                          </svg>
                        )}
                      </div>
                      {ex.label}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* ICB Filter */}
          {onICBFilterApply && onICBFilterClear && (
            <ICBFilterDropdown
              onApplyFilter={onICBFilterApply}
              onClearFilter={onICBFilterClear}
              activeICBFilter={icbFilter}
              onOpenChange={handleICBOpen}
            />
          )}

          {/* Range Filters */}
          {onPEFilterChange && (
            <RangeFilterDropdown
              label="P/E"
              labelKey="stats.pe"
              min={peFilter?.min}
              max={peFilter?.max}
              onApply={onPEFilterChange}
              onClear={() => onPEFilterChange(null, null)}
              options={peOptions}
            />
          )}

          {onPBFilterChange && (
            <RangeFilterDropdown
              label="P/B"
              labelKey="stats.pb"
              min={pbFilter?.min}
              max={pbFilter?.max}
              onApply={onPBFilterChange}
              onClear={() => onPBFilterChange(null, null)}
              options={pbOptions}
            />
          )}

          {onROEFilterChange && (
            <RangeFilterDropdown
              label="ROE"
              labelKey="stats.roe"
              min={roeFilter?.min}
              max={roeFilter?.max}
              onApply={onROEFilterChange}
              onClear={() => onROEFilterChange(null, null)}
              options={roeOptions}
            />
          )}

          {onROAFilterChange && (
            <RangeFilterDropdown
              label="ROA"
              labelKey="stats.roa"
              min={roaFilter?.min}
              max={roaFilter?.max}
              onApply={onROAFilterChange}
              onClear={() => onROAFilterChange(null, null)}
              options={roaOptions}
            />
          )}

          {onMarketCapFilterChange && (
            <RangeFilterDropdown
              label="Market Cap"
              labelKey="filter.marketCap"
              min={marketCapFilter?.min}
              max={marketCapFilter?.max}
              onApply={handleMarketCapChange}
              onClear={() => onMarketCapFilterChange(null, null)}
              options={marketCapOptions}
              showZerosHelpers={true}
              formatValue={formatMarketCapValue}
            />
          )}
        </div>

        <div className="flex items-center gap-2">
          {onClearAllFilters && (
            <button
              onClick={handleClearClick}
              disabled={!hasAnyFilters || isClearing}
              className={`inline-flex items-center gap-2 px-3 py-2 rounded-lg text-sm transition-colors ${isClearing || !hasAnyFilters
                ? 'bg-muted/50 text-muted-foreground/50 cursor-not-allowed'
                : 'bg-secondary text-secondary-foreground hover:bg-secondary/80'
                }`}
            >
              {isClearing ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  {t('common.processing', language) || 'Đang xử lý...'}
                </>
              ) : (
                <>
                  <X className="w-4 h-4" />
                  {t('filter.clearFilters', language) || 'Clear filters'}
                </>
              )}
            </button>
          )}

          {/* Export Button */}
          <button
            onClick={handleExportClick}
            disabled={isExporting}
            className={`inline-flex items-center gap-2 px-3 py-2 rounded-lg text-sm transition-colors ${isExporting
              ? 'bg-secondary/50 text-secondary-foreground/50 cursor-not-allowed'
              : 'bg-secondary text-secondary-foreground hover:bg-secondary/80'
              }`}
          >
            {isExporting ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                {t('common.processing', language) || 'Đang xử lý...'}
              </>
            ) : (
              <>
                <Download className="w-4 h-4" />
                {t('filter.export', language) || 'Export'}
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
