import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, BarChart3, ChevronDown, SlidersHorizontal, Sparkles, X } from "lucide-react";
import StockTable from "../components/screener/StockTable";
import { ICBFilterDropdown } from "../components/screener/ICBFilterDropdown";
import { MobileFilterSheet } from "../components/screener/MobileFilterSheet";
import { StockMobileScannerTable } from "../components/screener/StockMobileScannerTable";
import type { StockMobileScannerColumn } from "../components/screener/StockMobileScannerTable";
import { useStockDataset } from "../components/screener/useStockDataset";
import { MobileSheet } from "../components/ui/mobile/MobileSheet";
import {
    formatNumber,
    parseNumber,
    WorkbenchRangeRow,
    WorkbenchShell,
} from "../components/screener/FilterWorkbench";
import {
    getMarketCapMaxDisplay,
    getMarketCapStep,
    toMarketCapDisplayRange,
    toMarketCapStoredRange,
} from "../components/screener/marketCapRange";
import { useFilterUrlSync } from "../lib/hooks/useFilterUrlSync";
import { useIsMobile } from "../lib/hooks/useIsMobile";
import { buildScreenerQueryParams } from "../lib/screener/buildScreenerQueryParams";
import { buildThemeQuery, THEME_PRESETS } from "../lib/screener/themePresets";
import type { ThemePresetMode } from "../lib/screener/themePresets";
import { useFilterStore } from "../lib/store/filterStore";
import { formatTranslation, useLanguageStore, t } from "../lib/store/languageStore";
import { buildApiUrl } from "../lib/api/base";
import type {
    BBPosition,
    MACDSignal,
    MADirection,
    MAType,
    PriceChangePeriod,
    FilterParams,
} from "../types/stock";

const EMPTY_EXCHANGES: string[] = [];

const INDEX_GROUPS = [
    "VN30",
    "VNX50",
    "VN100",
    "VNALL",
    "VNCOND",
    "VNCONS",
    "VNDIAMOND",
    "VNENE",
    "VNFIN",
    "VNFINLEAD",
    "VNFINSELECT",
    "VNHEAL",
    "VNIND",
    "VNIT",
    "VNMAT",
    "VNMID",
    "VNREAL",
    "VNSI",
    "VNSML",
    "VNUTI",
    "VNXALL",
] as const;

type FilterCategory = "general" | "technical" | "ratios";

type ScreenerColumn = {
    id: string;
    label: string;
    visible: boolean;
    frozen?: boolean;
    align?: "left" | "right" | "center";
};

export default function Screener() {
    useFilterUrlSync();

    const language = useLanguageStore((state) => state.language);
    const isMobile = useIsMobile();
    const [filterPanelOpen, setFilterPanelOpen] = useState(true);
    const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false);
    const [activeCategory, setActiveCategory] = useState<FilterCategory>("general");
    const [resultCount, setResultCount] = useState(0);
    const [filterMode, setFilterMode] = useState<ThemePresetMode>("theme");
    const [activeThemeId, setActiveThemeId] = useState(THEME_PRESETS[0]?.id ?? "");
    const [activeThemeSegmentId, setActiveThemeSegmentId] = useState(THEME_PRESETS[0]?.segments[0]?.id ?? "default");
    // TODO: tạm ẩn state lưu tên bộ lọc — sẽ hiện lại sau
    // const [presetName, setPresetName] = useState("");
    // const [showPresetInput, setShowPresetInput] = useState(false);
    // const [presetError, setPresetError] = useState("");

    const [selectedIndex, setSelectedIndex] = useState<string | null>(null);
    const [indexSymbols, setIndexSymbols] = useState<string[]>([]);
    const [isIndexOpen, setIsIndexOpen] = useState(false);
    const indexRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        const handleClickOutside = (event: MouseEvent) => {
            if (indexRef.current && !indexRef.current.contains(event.target as Node)) {
                setIsIndexOpen(false);
            }
        };
        document.addEventListener("mousedown", handleClickOutside);
        return () => document.removeEventListener("mousedown", handleClickOutside);
    }, []);

    useEffect(() => {
        if (!selectedIndex) {
            setIndexSymbols([]);
            return;
        }
        let cancelled = false;
        fetch(buildApiUrl(`/index-groups/${selectedIndex}/`))
            .then((res) => (res.ok ? res.json() : Promise.reject(res.status)))
            .then((data) => {
                if (!cancelled) {
                    setIndexSymbols(Array.isArray(data.symbols) ? data.symbols : []);
                }
            })
            .catch(() => {
                if (!cancelled) setIndexSymbols([]);
            });
        return () => {
            cancelled = true;
        };
    }, [selectedIndex]);

    const filters = useFilterStore();
    const selectedExchanges = filters.exchange || EMPTY_EXCHANGES;
    const hasActiveFilters = filters.hasActiveFilters();
    const activeFilterCount = filters.getActiveFilterCount();
    const resultLabel = formatTranslation("filter.resultCountFormatted", language, { count: resultCount });
    const availableThemeCapabilities = useMemo(() => new Set<string>(), []);
    const activeTheme = useMemo(() => THEME_PRESETS.find((preset) => preset.id === activeThemeId) ?? THEME_PRESETS[0], [activeThemeId]);
    const activeThemeSegment = useMemo(() => activeTheme?.segments.find((segment) => segment.id === activeThemeSegmentId) ?? activeTheme?.segments[0], [activeTheme, activeThemeSegmentId]);
    const themePlan = useMemo(() => {
        if (!activeTheme || !activeThemeSegment) {
            return { params: {}, requiredColumns: [], postFilters: {}, defaultOrdering: "ticker", disabledReason: "theme.unavailable" };
        }
        return buildThemeQuery(activeTheme.id, activeThemeSegment.id, availableThemeCapabilities);
    }, [activeTheme, activeThemeSegment, availableThemeCapabilities]);
    const themeDisabled = Boolean(themePlan.disabledReason);
    const visibleFilterCount = filterMode === "theme" ? 1 : activeFilterCount;

    useEffect(() => {
        if (activeTheme && !activeTheme.segments.some((segment) => segment.id === activeThemeSegmentId)) {
            setActiveThemeSegmentId(activeTheme.segments[0]?.id ?? "default");
        }
    }, [activeTheme, activeThemeSegmentId]);

    const columnLabel = useCallback((id: string) => {
        const labels: Record<string, string> = {
            ticker: t("screener.ticker", language),
            company: t("screener.company", language),
            exchange: t("screener.exchange", language),
            marketCap: t("screener.marketCap", language),
            avgTradeValue30d: t(isMobile ? "theme.column.avgTradeValue30d.short" : "theme.column.avgTradeValue30d", language),
            themeScore: t("theme.column.themeScore", language),
            dividendYield: t("filter.dividendYield", language),
            dividendYearsPaid3y: t(isMobile ? "theme.column.dividendYearsPaid3y.short" : "theme.column.dividendYearsPaid3y", language),
            cashDividendTtmPerShare: t(isMobile ? "theme.column.cashDividendTtmPerShare.short" : "theme.column.cashDividendTtmPerShare", language),
            roe: t("stats.roe", language),
            roa: t("stats.roa", language),
            pe: t("stats.pe", language),
            pb: t("stats.pb", language),
            valuationPeTtm: t("theme.column.valuationPeTtm", language),
            valuationPb: t("theme.column.valuationPb", language),
            peMedian3y: t("theme.column.peMedian3y", language),
            pbMedian3y: t("theme.column.pbMedian3y", language),
            peObs3y: t("theme.column.peObs3y", language),
            pbObs3y: t("theme.column.pbObs3y", language),
            peDiscount3yPct: t(isMobile ? "theme.column.peDiscount3yPct.short" : "theme.column.peDiscount3yPct", language),
            pbDiscount3yPct: t(isMobile ? "theme.column.pbDiscount3yPct.short" : "theme.column.pbDiscount3yPct", language),
            valuationDiscount3yPct: t(isMobile ? "theme.column.valuationDiscount3yPct.short" : "theme.column.valuationDiscount3yPct", language),
            ps: "P/S",
            eps: "EPS",
            evEbitda: "EV/EBITDA",
            peg: "PEG",
            debtEquity: "D/E",
            grossMargin: t("filter.grossMargin", language),
            netMargin: t("filter.netMargin", language),
            revenueGrowth: t("filter.revenueGrowth", language),
            profitGrowth: t("filter.profitGrowth", language),
            currentRatio: t("filter.currentRatio", language),
            foreignRoom: t("theme.column.foreignRoom", language),
            foreignRoomPct: t("theme.column.foreignRoomPct", language),
            foreignOwnershipPct: t("theme.column.foreignOwnershipPct", language),
            maxForeignPct: t("theme.column.maxForeignPct", language),
            freeFloatRate: t("theme.column.freeFloatRate", language),
        };
        return labels[id] || id;
    }, [language, isMobile]);

    const columns = useMemo<ScreenerColumn[]>(() => {
        if (filterMode === "theme") {
            const seen = new Set<string>();
            const baseIds = isMobile ? ["ticker"] : ["ticker", "company"];
            return [...baseIds, ...(themePlan.requiredColumns || [])]
                .filter((id) => {
                    if (seen.has(id)) return false;
                    seen.add(id);
                    return true;
                })
                .map((id) => ({
                    id,
                    label: columnLabel(id),
                    visible: true,
                    frozen: id === "ticker" || (!isMobile && id === "company"),
                    align: id === "ticker" || id === "company" ? "left" as const : "right" as const,
                }));
        }

        const identityColumns: ScreenerColumn[] = [
            { id: "ticker", label: t("screener.ticker", language), visible: true, frozen: true, align: "left" },
            { id: "company", label: t("screener.company", language), visible: true, frozen: !isMobile, align: "left" },
            { id: "exchange", label: t("screener.exchange", language), visible: true, align: "left" },
        ];
        const activeColumns: ScreenerColumn[] = [];
        const pushColumn = (column: Omit<ScreenerColumn, "visible" | "align"> & { align?: ScreenerColumn["align"] }) => {
            if (!activeColumns.some((item) => item.id === column.id)) {
                activeColumns.push({ visible: true, align: "right", ...column });
            }
        };

        if (filters.marketCapFilter) pushColumn({ id: "marketCap", label: t("screener.marketCap", language) });
        if (filters.volumeFilter) pushColumn({ id: "volume", label: t("screener.volume", language) });
        if (filters.priceChangeFilter?.period === "1d") pushColumn({ id: "change1d", label: t("screener.1day", language) });
        if (filters.freeFloatFilter) pushColumn({ id: "freeFloatPct", label: t("filter.freeFloat", language) });
        if (filters.peFilter) pushColumn({ id: "pe", label: t("stats.pe", language) });
        if (filters.pbFilter) pushColumn({ id: "pb", label: t("stats.pb", language) });
        if (filters.roeFilter) pushColumn({ id: "roe", label: t("stats.roe", language) });
        if (filters.roaFilter) pushColumn({ id: "roa", label: t("stats.roa", language) });
        if (filters.rsiFilter) pushColumn({ id: "rsi14", label: "RSI" });
        if (filters.maFilter) pushColumn({ id: "maValue", label: filters.maFilter.type });
        if (filters.macdFilter) {
            pushColumn({ id: "macdLine", label: "MACD" });
            pushColumn({ id: "macdSignalLine", label: "Signal" });
        }
        if (filters.bbFilter) pushColumn({ id: "bbPosition", label: "BB" });

        return [
            ...identityColumns,
            ...(activeColumns.length
                ? activeColumns
                : [
                    { id: "marketCap", label: t("screener.marketCap", language), visible: true, align: "right" as const },
                    { id: "pe", label: t("stats.pe", language), visible: true, align: "right" as const },
                    { id: "pb", label: t("stats.pb", language), visible: true, align: "right" as const },
                    { id: "roe", label: t("stats.roe", language), visible: true, align: "right" as const },
                ]),
        ];
    }, [
        filters.marketCapFilter,
        filters.volumeFilter,
        filters.priceChangeFilter,
        filters.freeFloatFilter,
        filters.peFilter,
        filters.pbFilter,
        filters.roeFilter,
        filters.roaFilter,
        filters.rsiFilter,
        filters.maFilter,
        filters.macdFilter,
        filters.bbFilter,
        language,
        filterMode,
        isMobile,
        themePlan.requiredColumns,
        columnLabel,
    ]);

    const mobileScreenerColumns = useMemo<StockMobileScannerColumn[]>(() => {
        if (filterMode === "theme") {
            const seen = new Set<string>();
            return (themePlan.requiredColumns || [])
                .filter((id) => id !== "ticker" && id !== "company")
                .filter((id) => {
                    if (seen.has(id)) return false;
                    seen.add(id);
                    return true;
                })
                .map((id) => ({
                    id: id as StockMobileScannerColumn["id"],
                    label: columnLabel(id),
                    width: id === "themeScore" ? 78 : id === "marketCap" || id === "avgTradeValue30d" ? 112 : 92,
                }));
        }

        const activeColumns: StockMobileScannerColumn[] = [];
        const pushColumn = (column: StockMobileScannerColumn) => {
            if (!activeColumns.some((item) => item.id === column.id)) activeColumns.push(column);
        };

        if (filters.marketCapFilter) pushColumn({ id: "marketCap", label: t("screener.marketCap", language), width: 116 });
        if (filters.volumeFilter) pushColumn({ id: "volume", label: t("screener.volume", language), width: 96 });
        if (filters.priceChangeFilter?.period === "1d") pushColumn({ id: "change1d", label: "1D", width: 70 });
        if (filters.freeFloatFilter) pushColumn({ id: "freeFloatPct", label: t("filter.freeFloat", language), width: 94 });
        if (filters.peFilter) pushColumn({ id: "pe", label: "P/E", width: 72 });
        if (filters.pbFilter) pushColumn({ id: "pb", label: "P/B", width: 72 });
        if (filters.roeFilter) pushColumn({ id: "roe", label: "ROE", width: 78 });
        if (filters.roaFilter) pushColumn({ id: "roa", label: "ROA", width: 78 });
        if (filters.rsiFilter) pushColumn({ id: "rsi14", label: "RSI", width: 76 });
        if (filters.maFilter) pushColumn({ id: "maValue", label: filters.maFilter.type, width: 92 });
        if (filters.macdFilter) {
            pushColumn({ id: "macdLine", label: "MACD", width: 84 });
            pushColumn({ id: "macdSignalLine", label: "Signal", width: 84 });
        }
        if (filters.bbFilter) pushColumn({ id: "bbPosition", label: "BB", width: 78 });

        return activeColumns.length
            ? activeColumns
            : [
                { id: "marketCap", label: t("screener.marketCap", language), width: 116 },
                { id: "pe", label: "P/E", width: 72 },
                { id: "pb", label: "P/B", width: 72 },
                { id: "roe", label: "ROE", width: 78 },
            ];
    }, [
        filters.marketCapFilter,
        filters.volumeFilter,
        filters.priceChangeFilter,
        filters.freeFloatFilter,
        filters.peFilter,
        filters.pbFilter,
        filters.roeFilter,
        filters.roaFilter,
        filters.rsiFilter,
        filters.maFilter,
        filters.macdFilter,
        filters.bbFilter,
        language,
        filterMode,
        themePlan.requiredColumns,
        columnLabel,
    ]);

    const queryParams = useMemo(() => {
        const params = buildScreenerQueryParams({
        exchange: selectedExchanges,
        peFilter: filters.peFilter,
        pbFilter: filters.pbFilter,
        roeFilter: filters.roeFilter,
        roaFilter: filters.roaFilter,
        marketCapFilter: filters.marketCapFilter,
        volumeFilter: filters.volumeFilter,
        priceChangeFilter: filters.priceChangeFilter,
        freeFloatFilter: filters.freeFloatFilter,
        rsiFilter: filters.rsiFilter,
        maFilter: filters.maFilter,
        macdFilter: filters.macdFilter,
        bbFilter: filters.bbFilter,
        epsFilter: filters.epsFilter,
        psFilter: filters.psFilter,
        evEbitdaFilter: filters.evEbitdaFilter,
        pegFilter: filters.pegFilter,
        debtEquityFilter: filters.debtEquityFilter,
        grossMarginFilter: filters.grossMarginFilter,
        netMarginFilter: filters.netMarginFilter,
        revenueGrowthFilter: filters.revenueGrowthFilter,
        profitGrowthFilter: filters.profitGrowthFilter,
        currentRatioFilter: filters.currentRatioFilter,
        dividendYieldFilter: filters.dividendYieldFilter,
        icb_level1: filters.icb_level1,
        icb_level2: filters.icb_level2,
        icb_level3: filters.icb_level3,
        icb_level4: filters.icb_level4,
        });
        if (selectedIndex) {
            // Restrict to the index constituents. Use a sentinel while the
            // symbol list is still loading so we don't show the whole market.
            params.ticker__in = indexSymbols.length ? indexSymbols.join(",") : "__PENDING_INDEX__";
        }
        return params;
    }, [
        selectedExchanges,
        filters.peFilter,
        filters.pbFilter,
        filters.roeFilter,
        filters.roaFilter,
        filters.marketCapFilter,
        filters.volumeFilter,
        filters.priceChangeFilter,
        filters.freeFloatFilter,
        filters.rsiFilter,
        filters.maFilter,
        filters.macdFilter,
        filters.bbFilter,
        filters.epsFilter,
        filters.psFilter,
        filters.evEbitdaFilter,
        filters.pegFilter,
        filters.debtEquityFilter,
        filters.grossMarginFilter,
        filters.netMarginFilter,
        filters.revenueGrowthFilter,
        filters.profitGrowthFilter,
        filters.currentRatioFilter,
        filters.dividendYieldFilter,
        filters.icb_level1,
        filters.icb_level2,
        filters.icb_level3,
        filters.icb_level4,
        selectedIndex,
        indexSymbols,
    ]);

    const effectiveQueryParams = useMemo(() => {
        if (filterMode !== "theme") return queryParams;
        if (themeDisabled) return { ticker__in: "__DISABLED_THEME__" };
        return themePlan.params;
    }, [filterMode, queryParams, themeDisabled, themePlan.params]);

    const categoryCounts: Record<FilterCategory, number> = {
        general: [
            filters.marketCapFilter,
            filters.peFilter,
            filters.pbFilter,
            filters.roeFilter,
            filters.roaFilter,
            filters.volumeFilter,
            filters.priceChangeFilter,
            filters.freeFloatFilter,
        ].filter(Boolean).length,
        technical: [filters.rsiFilter, filters.maFilter, filters.macdFilter, filters.bbFilter].filter(Boolean).length,
        ratios: [
            filters.epsFilter,
            filters.psFilter,
            filters.evEbitdaFilter,
            filters.pegFilter,
            filters.dividendYieldFilter,
            filters.grossMarginFilter,
            filters.netMarginFilter,
            filters.revenueGrowthFilter,
            filters.profitGrowthFilter,
            filters.debtEquityFilter,
            filters.currentRatioFilter,
        ].filter(Boolean).length,
    };

    const toggleExchange = (exchange: string) => {
        filters.setExchanges(
            selectedExchanges.includes(exchange)
                ? selectedExchanges.filter((item) => item !== exchange)
                : [...selectedExchanges, exchange],
        );
    };

    // TODO: tạm ẩn chức năng lưu bộ lọc — sẽ hiện lại sau
    // const savePreset = () => {
    //     const name = presetName.trim();
    //     if (!name) {
    //         setPresetError(t("filter.presetEmpty", language));
    //         return;
    //     }
    //     filters.savePreset(name);
    //     setPresetName("");
    //     setPresetError("");
    //     setShowPresetInput(false);
    // };

    const categoryItems = [
        { id: "general" as const, label: t("filter.generalInfo", language), icon: SlidersHorizontal },
        { id: "technical" as const, label: t("filter.technicalIndicators", language), icon: Activity },
        { id: "ratios" as const, label: t("filter.extendedRatios", language), icon: BarChart3 },
    ];

    const periodSelect = (
        <select
            value={filters.priceChangeFilter?.period ?? "1d"}
            onChange={(event) => filters.setPriceChangeFilter({ ...(filters.priceChangeFilter || {}), period: event.target.value as PriceChangePeriod })}
            className="w-full rounded border border-grid-line bg-[#141616] px-2 py-1.5 text-[12px] text-on-surface outline-none focus:border-[#ffb800]"
        >
            {(["1d", "1w", "1m", "6m", "1y", "3y"] as PriceChangePeriod[]).map((period) => (
                <option key={period} value={period}>{t(`filter.period.${period}`, language)}</option>
            ))}
        </select>
    );

    const renderCategoryContent = () => {
        if (activeCategory === "technical") {
            return (
                <div className="divide-y divide-grid-line/70">
                    <WorkbenchRangeRow label="RSI" min={0} max={100} step={1} value={filters.rsiFilter} onChange={filters.setRSIFilter} />
                    <div className="grid min-h-[48px] grid-cols-[24px_minmax(150px,220px)_minmax(120px,180px)_minmax(120px,180px)_1fr] items-center gap-3 px-3 py-2 max-lg:grid-cols-[24px_1fr_1fr]">
                        <input
                            type="checkbox"
                            checked={Boolean(filters.maFilter)}
                            onChange={(event) => filters.setMAFilter(event.target.checked ? { type: "SMA_20", direction: "above" } : undefined)}
                            className="h-4 w-4 accent-[#ffb800]"
                            aria-label="MA"
                        />
                        <div className="text-[12px] font-semibold text-on-surface">{t("filter.maPosition", language)}</div>
                        <select value={filters.maFilter?.type ?? "SMA_20"} onChange={(event) => filters.setMAFilter({ type: event.target.value as MAType, direction: filters.maFilter?.direction ?? "above" })} className="rounded border border-grid-line bg-[#141616] px-2 py-1.5 text-[12px] text-on-surface outline-none focus:border-[#ffb800]">
                            <option value="SMA_20">SMA 20</option>
                            <option value="SMA_50">SMA 50</option>
                            <option value="EMA_20">EMA 20</option>
                        </select>
                        <select value={filters.maFilter?.direction ?? "above"} onChange={(event) => filters.setMAFilter({ type: filters.maFilter?.type ?? "SMA_20", direction: event.target.value as MADirection })} className="rounded border border-grid-line bg-[#141616] px-2 py-1.5 text-[12px] text-on-surface outline-none focus:border-[#ffb800]">
                            <option value="above">{t("filter.maAbove", language)}</option>
                            <option value="below">{t("filter.maBelow", language)}</option>
                        </select>
                    </div>
                    <div className="grid min-h-[48px] grid-cols-[24px_minmax(150px,220px)_240px_1fr] items-center gap-3 px-3 py-2 max-lg:grid-cols-[24px_1fr]">
                        <input
                            type="checkbox"
                            checked={Boolean(filters.macdFilter)}
                            onChange={(event) => filters.setMACDFilter(event.target.checked ? { signal: "bullish" } : undefined)}
                            className="h-4 w-4 accent-[#ffb800]"
                            aria-label="MACD"
                        />
                        <div className="text-[12px] font-semibold text-on-surface">{t("filter.macdSignal", language)}</div>
                        <div className="grid grid-cols-2 gap-2">
                            {(["bullish", "bearish"] as MACDSignal[]).map((signal) => (
                                <button key={signal} type="button" onClick={() => filters.setMACDFilter({ signal })} className={`rounded border px-2 py-1.5 text-[12px] font-semibold transition-colors ${filters.macdFilter?.signal === signal ? "border-[#ffb800] bg-[#ffb800]/10 text-[#ffb800]" : "border-grid-line bg-[#141616] text-on-surface-variant hover:border-[#ffb800]/50 hover:text-on-surface"}`}>
                                    {t(`filter.macd.${signal}`, language)}
                                </button>
                            ))}
                        </div>
                    </div>
                    <div className="grid min-h-[48px] grid-cols-[24px_minmax(150px,220px)_240px_1fr] items-center gap-3 px-3 py-2 max-lg:grid-cols-[24px_1fr]">
                        <input
                            type="checkbox"
                            checked={Boolean(filters.bbFilter)}
                            onChange={(event) => filters.setBBFilter(event.target.checked ? { position: "between" } : undefined)}
                            className="h-4 w-4 accent-[#ffb800]"
                            aria-label="Bollinger"
                        />
                        <div className="text-[12px] font-semibold text-on-surface">{t("filter.bollingerBands", language)}</div>
                        <select value={filters.bbFilter?.position ?? "between"} onChange={(event) => filters.setBBFilter({ position: event.target.value as BBPosition })} className="rounded border border-grid-line bg-[#141616] px-2 py-1.5 text-[12px] text-on-surface outline-none focus:border-[#ffb800]">
                            <option value="above_upper">{t("filter.bb.aboveUpper", language)}</option>
                            <option value="between">{t("filter.bb.between", language)}</option>
                            <option value="below_lower">{t("filter.bb.belowLower", language)}</option>
                        </select>
                    </div>
                </div>
            );
        }

        if (activeCategory === "ratios") {
            return (
                <div className="divide-y divide-grid-line/70">
                    <WorkbenchRangeRow label="EPS" min={-10000} max={100000} step={100} value={filters.epsFilter} onChange={filters.setEPSFilter} format={formatNumber} parse={parseNumber} />
                    <WorkbenchRangeRow label="P/S" min={0} max={100} step={0.5} value={filters.psFilter} onChange={filters.setPSFilter} />
                    <WorkbenchRangeRow label="EV/EBITDA" min={0} max={100} step={0.5} value={filters.evEbitdaFilter} onChange={filters.setEVEbitdaFilter} />
                    <WorkbenchRangeRow label="PEG" min={0} max={10} step={0.1} value={filters.pegFilter} onChange={filters.setPEGFilter} />
                    <WorkbenchRangeRow label={t("filter.dividendYield", language)} unit="%" min={0} max={30} step={0.5} value={filters.dividendYieldFilter} onChange={filters.setDividendYieldFilter} />
                    <WorkbenchRangeRow label={t("filter.grossMargin", language)} unit="%" min={-100} max={100} step={1} value={filters.grossMarginFilter} onChange={filters.setGrossMarginFilter} />
                    <WorkbenchRangeRow label={t("filter.netMargin", language)} unit="%" min={-100} max={100} step={1} value={filters.netMarginFilter} onChange={filters.setNetMarginFilter} />
                    <WorkbenchRangeRow label={t("filter.revenueGrowth", language)} unit="%" min={-100} max={500} step={1} value={filters.revenueGrowthFilter} onChange={filters.setRevenueGrowthFilter} />
                    <WorkbenchRangeRow label={t("filter.profitGrowth", language)} unit="%" min={-100} max={500} step={1} value={filters.profitGrowthFilter} onChange={filters.setProfitGrowthFilter} />
                    <WorkbenchRangeRow label={t("filter.debtEquity", language)} min={0} max={10} step={0.1} value={filters.debtEquityFilter} onChange={filters.setDebtEquityFilter} />
                    <WorkbenchRangeRow label={t("filter.currentRatio", language)} min={0} max={10} step={0.1} value={filters.currentRatioFilter} onChange={filters.setCurrentRatioFilter} />
                </div>
            );
        }

        return (
            <div className="divide-y divide-grid-line/70">
                    <WorkbenchRangeRow
                        label={`${t("filter.marketCap", language)} (${t("filter.billionVnd", language)})`}
                        min={0}
                        max={getMarketCapMaxDisplay(language)}
                        step={getMarketCapStep(language)}
                        value={toMarketCapDisplayRange(filters.marketCapFilter, language)}
                        onChange={(value) => filters.setMarketCapFilter(toMarketCapStoredRange(value, language))}
                        format={formatNumber}
                        parse={parseNumber}
                    />
                <WorkbenchRangeRow label="P/E" min={0} max={100} step={1} value={filters.peFilter} onChange={filters.setPEFilter} />
                <WorkbenchRangeRow label="P/B" min={0} max={20} step={0.5} value={filters.pbFilter} onChange={filters.setPBFilter} />
                <WorkbenchRangeRow label="ROE" unit="%" min={0} max={50} step={1} value={filters.roeFilter} onChange={filters.setROEFilter} />
                <WorkbenchRangeRow label="ROA" unit="%" min={0} max={30} step={1} value={filters.roaFilter} onChange={filters.setROAFilter} />
                <WorkbenchRangeRow label={t("filter.volume30d", language)} min={0} max={200000000} step={100000} value={filters.volumeFilter} onChange={filters.setVolumeFilter} format={formatNumber} parse={parseNumber} />
                <WorkbenchRangeRow
                    label={t("filter.priceChange", language)}
                    unit="%"
                    min={-15}
                    max={15}
                    step={0.5}
                    value={filters.priceChangeFilter}
                    onChange={(value) => filters.setPriceChangeFilter(value ? { period: filters.priceChangeFilter?.period ?? "1d", ...value } : undefined)}
                    extra={periodSelect}
                />
                <WorkbenchRangeRow label={t("filter.freeFloat", language)} unit="%" min={0} max={100} step={1} value={filters.freeFloatFilter} onChange={filters.setFreeFloatFilter} />
            </div>
        );
    };

    const filterWorkbench = (
        <WorkbenchShell>
            <div className="flex items-center justify-between gap-3 border-b border-grid-line px-3 py-2">
                <button
                    type="button"
                    onClick={() => setFilterPanelOpen((open) => !open)}
                    className="inline-flex items-center gap-1.5 text-[16px] font-bold text-on-surface"
                    aria-expanded={filterPanelOpen}
                >
                    {t("filter.stockFilters", language)}
                    <ChevronDown size={16} className={`transition-transform ${filterPanelOpen ? "rotate-180" : ""}`} />
                </button>
                <div className="flex min-w-0 flex-wrap items-center justify-end gap-2">
                    <span className="font-mono text-[11px] text-[#ffb800]">{resultLabel}</span>
                    {/* TODO: tạm ẩn nút tạo mới bộ lọc — sẽ hiện lại sau
                    <button
                        type="button"
                        onClick={() => setShowPresetInput(true)}
                        className="rounded border border-[#ffb800]/40 px-2.5 py-1.5 text-[11px] font-semibold uppercase text-[#ffb800] hover:bg-[#ffb800]/10"
                    >
                        {t("filter.presetCreate", language)}
                    </button>
                    */}
                    {filterMode === "manual" && (
                        <>
                    <div className="relative" ref={indexRef}>
                        <button
                            type="button"
                            onClick={() => setIsIndexOpen((open) => !open)}
                            className={`inline-flex h-[30px] min-w-[96px] items-center justify-between gap-1.5 rounded px-2.5 text-[11px] font-semibold transition-colors ${
                                selectedIndex
                                    ? "border border-[#ffb800] bg-[#ffb800]/10 text-[#ffb800]"
                                    : "border border-grid-line bg-[#141616] text-on-surface-variant hover:border-[#ffb800]/50 hover:text-on-surface"
                            }`}
                        >
                            <span>{selectedIndex || "Index"}</span>
                            <ChevronDown size={13} className={`transition-transform ${isIndexOpen ? "rotate-180" : ""}`} />
                        </button>
                        {isIndexOpen && (
                            <div className="absolute right-0 top-full z-[9999] mt-1 grid w-[280px] grid-cols-2 border border-grid-line bg-surface-dim p-1 shadow-xl">
                                {INDEX_GROUPS.map((indexCode) => (
                                    <button
                                        key={indexCode}
                                        type="button"
                                        onClick={() => {
                                            setSelectedIndex(indexCode);
                                            setIsIndexOpen(false);
                                        }}
                                        className={`h-8 px-2 text-left text-xs font-semibold transition-colors ${
                                            selectedIndex === indexCode
                                                ? "bg-[#ffb800]/15 text-[#ffb800]"
                                                : "text-on-surface-variant hover:bg-[#222222] hover:text-on-surface"
                                        }`}
                                    >
                                        {indexCode}
                                    </button>
                                ))}
                                {selectedIndex && (
                                    <button
                                        type="button"
                                        onClick={() => {
                                            setSelectedIndex(null);
                                            setIsIndexOpen(false);
                                        }}
                                        className="col-span-2 mt-1 flex h-8 items-center justify-center gap-1 border-t border-grid-line text-xs text-on-surface-variant hover:text-on-surface"
                                    >
                                        <X size={13} />
                                        {t("screener.ui.clearFilters", language) || "Clear"}
                                    </button>
                                )}
                            </div>
                        )}
                    </div>
                    <div className="flex items-center gap-1">
                        <span className="text-[11px] font-semibold text-on-surface-variant">{t("filter.exchange", language)}</span>
                        {["HOSE", "HNX", "UPCOM"].map((exchange) => (
                            <button
                                key={exchange}
                                type="button"
                                onClick={() => toggleExchange(exchange)}
                                className={`rounded px-2 py-1 text-[11px] font-semibold transition-colors ${
                                    selectedExchanges.includes(exchange)
                                        ? "bg-[#ffb800] text-[#412d00]"
                                        : "border border-grid-line bg-[#141616] text-on-surface-variant hover:border-[#ffb800]/50 hover:text-on-surface"
                                }`}
                            >
                                {exchange}
                            </button>
                        ))}
                    </div>
                    <ICBFilterDropdown
                        onApplyFilter={(icb) => {
                            filters.setICBLevel1(icb.icb_level1 || null);
                            filters.setICBLevel2(icb.icb_level2 || null);
                            filters.setICBLevel3(icb.icb_level3 || null);
                            filters.setICBLevel4(icb.icb_level4 || null);
                        }}
                        onClearFilter={() => {
                            filters.setICBLevel1(null);
                            filters.setICBLevel2(null);
                            filters.setICBLevel3(null);
                            filters.setICBLevel4(null);
                        }}
                        activeICBFilter={{
                            icb_level1: filters.icb_level1,
                            icb_level2: filters.icb_level2,
                            icb_level3: filters.icb_level3,
                            icb_level4: filters.icb_level4,
                        }}
                        triggerClassName="inline-flex min-w-[150px] items-center justify-between gap-2 rounded border border-grid-line bg-[#141616] px-2.5 py-1.5 text-[11px] text-on-surface-variant hover:border-[#ffb800]/50 hover:text-on-surface"
                        panelClassName="fixed mt-1 bg-surface-dim border border-grid-line rounded-lg shadow-xl z-[9999] min-w-[200px] max-h-[320px] overflow-auto"
                    />
                    {hasActiveFilters && (
                        <button type="button" onClick={() => filters.reset()} className="inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] text-on-surface-variant transition-colors hover:text-[#ff4444]">
                            <X size={12} />
                            {t("screener.ui.clearFilters", language)}
                        </button>
                    )}
                        </>
                    )}
                </div>
            </div>

            <div className="border-b border-grid-line bg-[#101111] px-3 py-2">
                <div className="flex flex-wrap items-center gap-2">
                    {(["theme", "manual"] as ThemePresetMode[]).map((mode) => {
                        const active = filterMode === mode;
                        return (
                            <button
                                key={mode}
                                type="button"
                                onClick={() => setFilterMode(mode)}
                                className={`inline-flex h-8 items-center gap-1.5 rounded border px-3 text-[12px] font-bold transition-colors ${
                                    active
                                        ? "border-[#ffb800] bg-[#ffb800] text-[#412d00]"
                                        : "border-grid-line bg-[#181a1a] text-on-surface-variant hover:border-[#ffb800]/60 hover:text-on-surface"
                                }`}
                            >
                                {mode === "theme" && <Sparkles size={14} />}
                                {t(mode === "theme" ? "theme.mode.theme" : "theme.mode.manual", language)}
                            </button>
                        );
                    })}
                    {filterMode === "theme" && (
                        <span className="text-[11px] text-on-surface-variant">
                            {t("theme.mode.hint", language)}
                        </span>
                    )}
                </div>

                {filterMode === "theme" && (
                    <div className="mt-3 grid gap-3">
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
                            {THEME_PRESETS.map((preset) => {
                                const disabled = preset.segments.every((segment) =>
                                    (segment.requiredCapabilities ?? []).some((capability) => !availableThemeCapabilities.has(capability)),
                                );
                                const selected = activeTheme?.id === preset.id;
                                return (
                                    <button
                                        key={preset.id}
                                        type="button"
                                        disabled={disabled}
                                        onClick={() => {
                                            setActiveThemeId(preset.id);
                                            setActiveThemeSegmentId(preset.segments[0]?.id ?? "default");
                                        }}
                                        className={`min-h-[76px] rounded border p-3 text-left transition-colors ${
                                            selected
                                                ? "border-[#ffb800] bg-[#ffb800]/10"
                                                : "border-grid-line bg-[#171717] hover:border-[#ffb800]/60"
                                        } ${disabled ? "cursor-not-allowed opacity-50" : ""}`}
                                    >
                                        <div className="text-[13px] font-bold text-on-surface">{t(preset.labelKey, language)}</div>
                                        <div className="mt-1 line-clamp-2 text-[11px] leading-4 text-on-surface-variant">
                                            {t(preset.descriptionKey, language)}
                                        </div>
                                        {disabled && <div className="mt-2 text-[10px] font-semibold uppercase text-[#ffb800]">{t("theme.disabled.badge", language)}</div>}
                                    </button>
                                );
                            })}
                        </div>
                        {activeTheme && activeTheme.segments.length > 1 && (
                            <div className="flex flex-wrap gap-2">
                                {activeTheme.segments.map((segment) => (
                                    <button
                                        key={segment.id}
                                        type="button"
                                        onClick={() => setActiveThemeSegmentId(segment.id)}
                                        className={`rounded border px-3 py-1.5 text-[11px] font-semibold transition-colors ${
                                            activeThemeSegment?.id === segment.id
                                                ? "border-[#ffb800] bg-[#ffb800] text-[#412d00]"
                                                : "border-grid-line bg-[#181a1a] text-on-surface-variant hover:border-[#ffb800]/60 hover:text-on-surface"
                                        }`}
                                    >
                                        {t(segment.labelKey, language)}
                                    </button>
                                ))}
                            </div>
                        )}
                        {themeDisabled && (
                            <div className="rounded border border-[#ffb800]/40 bg-[#ffb800]/10 px-3 py-2 text-[12px] text-[#ffcf5c]">
                                {t("theme.disabled.message", language)}
                            </div>
                        )}
                    </div>
                )}
            </div>

            {/* TODO: tạm ẩn ô lưu tên bộ lọc & danh sách preset — sẽ hiện lại sau
            {showPresetInput && (
                <div className="flex items-center gap-2 border-b border-grid-line px-3 py-2">
                    <input
                        value={presetName}
                        onChange={(event) => setPresetName(event.target.value)}
                        className="min-w-0 rounded border border-grid-line bg-[#141616] px-2 py-1.5 text-[12px] text-on-surface outline-none focus:border-[#ffb800]"
                        placeholder={t("filter.presetName", language)}
                    />
                    <button type="button" onClick={savePreset} className="rounded bg-[#ffb800] px-3 py-1.5 text-[11px] font-bold text-[#412d00]">
                        {t("filter.presetSave", language)}
                    </button>
                    {presetError && <span className="text-[11px] text-[#ff4444]">{presetError}</span>}
                    {filters.presets.map((preset) => (
                        <button
                            key={preset.id}
                            type="button"
                            onClick={() => filters.loadPreset(preset.id)}
                            className="inline-flex items-center gap-1 rounded border border-grid-line bg-[#141616] px-2 py-1 text-[11px] text-on-surface-variant hover:border-[#ffb800]/50 hover:text-on-surface"
                        >
                            {preset.name}
                            <span
                                role="button"
                                tabIndex={0}
                                onClick={(event) => {
                                    event.stopPropagation();
                                    filters.deletePreset(preset.id);
                                }}
                                className="rounded-full p-0.5 hover:bg-[#ff4444]/20 hover:text-[#ff4444]"
                                aria-label={t("filter.presetDelete", language)}
                            >
                                <X size={10} />
                            </span>
                        </button>
                    ))}
                </div>
            )}
            */}

            {filterPanelOpen && filterMode === "manual" && (
                <div className="grid min-h-[300px] grid-cols-[250px_1fr] max-lg:grid-cols-1">
                    <aside className="border-r border-grid-line bg-[#171717] p-3 max-lg:border-r-0 max-lg:border-b">
                        <div className="grid gap-2">
                            {categoryItems.map((item) => {
                                const Icon = item.icon;
                                const selected = activeCategory === item.id;
                                return (
                                    <button
                                        key={item.id}
                                        type="button"
                                        onClick={() => setActiveCategory(item.id)}
                                        className={`flex items-center justify-between rounded border px-3 py-3 text-left transition-colors ${
                                            selected
                                                ? "border-[#00c853]/40 bg-[#00c853]/15 text-[#00c853]"
                                                : "border-grid-line bg-[#202020] text-on-surface hover:border-[#ffb800]/50"
                                        }`}
                                    >
                                        <span className="inline-flex min-w-0 items-center gap-2">
                                            <Icon size={18} />
                                            <span className="truncate text-[13px] font-semibold">{item.label}</span>
                                        </span>
                                        <span className={selected ? "font-mono text-[12px] text-[#00c853]" : "font-mono text-[12px] text-on-surface-variant"}>
                                            {categoryCounts[item.id]}
                                        </span>
                                    </button>
                                );
                            })}
                        </div>
                        <div className="mt-3 text-[11px] font-semibold text-on-surface">
                            {formatTranslation("filter.selectionBudget", language, { count: activeFilterCount })}
                        </div>
                    </aside>
                    <section className="min-w-0 bg-[#1a1a1a]">
                        {renderCategoryContent()}
                    </section>
                </div>
            )}
        </WorkbenchShell>
    );

    const handleCountChange = useCallback((count: number) => setResultCount(count), []);

    // Fill TerminalLayout main (desktop shell is overflow-hidden).
    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-surface">
            <div className="flex items-center gap-2 border-b border-grid-line bg-surface-dim px-3 py-1.5 md:hidden">
                <button
                    type="button"
                    onClick={() => setMobileFiltersOpen(true)}
                    aria-label={t("aria.openFilters", language)}
                    className="mobile-touch-target inline-flex items-center gap-1.5 border border-grid-line bg-[#141616] px-3 text-xs font-semibold text-on-surface-variant transition-colors active:bg-surface active:text-on-surface"
                >
                    <SlidersHorizontal size={14} />
                    {filterMode === "theme" ? t("theme.mode.mobileButton", language) : t("filter.mobileButton", language)}
                    {visibleFilterCount > 0 && (
                        <span className="ml-0.5 rounded-full bg-[#ffb800] px-1.5 py-0.5 text-[10px] font-bold text-[#0a0a0a]">
                            {visibleFilterCount}
                        </span>
                    )}
                </button>
                <span className="font-mono text-[11px] text-[#ffb800]">{resultLabel}</span>
            </div>

            <div className="hidden md:block" data-filter-workbench>
                {filterWorkbench}
            </div>

            {filterMode === "manual" ? (
                <MobileFilterSheet open={mobileFiltersOpen} onOpenChange={setMobileFiltersOpen} />
            ) : (
                <MobileSheet
                    open={mobileFiltersOpen}
                    onOpenChange={setMobileFiltersOpen}
                    title={t("theme.mode.mobileButton", language)}
                    snapPoints={["85%"]}
                    snapMode="height"
                >
                    {filterWorkbench}
                </MobileSheet>
            )}

            <main className="relative min-h-0 flex-1 overflow-auto bg-row-dark">
                {isMobile ? (
                    <ScreenerMobileResults
                        queryParams={effectiveQueryParams}
                        onCountChange={handleCountChange}
                        columns={mobileScreenerColumns}
                        themePresetId={filterMode === "theme" && !themeDisabled ? activeTheme?.id : undefined}
                        themeSegmentId={filterMode === "theme" && !themeDisabled ? activeThemeSegment?.id : undefined}
                    />
                ) : (
                    <div className="h-full min-h-0" data-desktop-screener-table>
                        <StockTable
                            visibleColumns={columns}
                            density="compact"
                            activeFilters={{}}
                            queryParams={effectiveQueryParams}
                            useStoreFilters={false}
                            onCountChange={handleCountChange}
                            themePresetId={filterMode === "theme" && !themeDisabled ? activeTheme?.id : undefined}
                            themeSegmentId={filterMode === "theme" && !themeDisabled ? activeThemeSegment?.id : undefined}
                        />
                    </div>
                )}
            </main>
        </div>
    );
}

function ScreenerMobileResults({
    queryParams,
    onCountChange,
    columns,
    themePresetId,
    themeSegmentId,
}: {
    queryParams: FilterParams;
    onCountChange: (count: number) => void;
    columns: StockMobileScannerColumn[];
    themePresetId?: string;
    themeSegmentId?: string;
}) {
    const stockModel = useStockDataset({
        activeFilters: {},
        queryParams,
        useStoreFilters: false,
        onCountChange,
        themePresetId,
        themeSegmentId,
    });

    return (
        <StockMobileScannerTable
            rows={stockModel.rows}
            isLoading={stockModel.isLoading}
            isError={stockModel.isError}
            errorMessage={stockModel.errorMessage}
            onSortChange={(ordering) => {
                stockModel.clearClientSort();
                stockModel.setOrdering(ordering);
            }}
            onClientSort={stockModel.setClientSort}
            sortColumn={stockModel.clientSortColumn || stockModel.sortColumn}
            sortDirection={stockModel.clientSortColumn ? stockModel.clientSortDirection : stockModel.sortDirection}
            variant="screener"
            columns={columns}
        />
    );
}
