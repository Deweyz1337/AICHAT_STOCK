import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, X } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { ICBFilterDropdown } from "../components/screener/ICBFilterDropdown";
import { StockMobileScannerTable } from "../components/screener/StockMobileScannerTable";
import StockTable from "../components/screener/StockTable";
import { ColumnPickerDropdown } from "../components/screener/ColumnPickerDropdown";
import { useStockDataset } from "../components/screener/useStockDataset";
import { useIsMobile } from "../lib/hooks/useIsMobile";
import { buildApiUrl } from "../lib/api/base";
import { getMarketViewFromSearch } from "../lib/navigation/mobileRoutes";
import { formatTranslation, t, useLanguageStore } from "../lib/store/languageStore";
import type { FilterParams } from "../types/stock";

const EXCHANGES = ["HOSE", "HNX", "UPCOM"] as const;
const MOBILE_INDEX_GROUPS = ["VN30", "VN100"] as const;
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

interface ICBFilter {
    icb_level1?: string;
    icb_level2?: string;
    icb_level3?: string;
    icb_level4?: string;
}

type ColumnDef = {
    id: string;
    labelKey: string;
    tooltipKey: string;
    align: "left" | "right" | "center";
    frozen?: boolean;
    defaultVisible: { desktop: boolean; mobile: boolean };
};

const COLUMN_REGISTRY: ColumnDef[] = [
    { id: "index",             labelKey: "screener.index",             tooltipKey: "screener.index.tip",             align: "center", frozen: true, defaultVisible: { desktop: true,  mobile: true  } },
    { id: "ticker",            labelKey: "screener.ticker",            tooltipKey: "screener.ticker.tip",            align: "center", frozen: true, defaultVisible: { desktop: true,  mobile: true  } },
    { id: "company",           labelKey: "screener.company",           tooltipKey: "screener.company.tip",           align: "left",   frozen: true, defaultVisible: { desktop: true,  mobile: true  } },
    { id: "exchange",          labelKey: "screener.exchange",          tooltipKey: "screener.exchange.tip",          align: "center",                defaultVisible: { desktop: true,  mobile: false } },
    { id: "sector",            labelKey: "screener.sector",            tooltipKey: "screener.sector.tip",            align: "left",                  defaultVisible: { desktop: true,  mobile: false } },
    { id: "change1d",          labelKey: "screener.1day",              tooltipKey: "screener.1day.tip",              align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "change5d",          labelKey: "screener.5day",              tooltipKey: "screener.5day.tip",              align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "amplitude",         labelKey: "screener.amplitude",         tooltipKey: "screener.amplitude.tip",         align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "volume",            labelKey: "screener.volume",            tooltipKey: "screener.volume.tip",            align: "right",                 defaultVisible: { desktop: true,  mobile: false } },
    { id: "tradeValue",        labelKey: "screener.tradeValue",        tooltipKey: "screener.tradeValue.tip",        align: "right",                 defaultVisible: { desktop: true,  mobile: false } },
    { id: "dealValue",         labelKey: "screener.dealValue",         tooltipKey: "screener.dealValue.tip",         align: "right",                 defaultVisible: { desktop: false, mobile: false } },
    { id: "turnoverRate",      labelKey: "screener.turnoverRate",      tooltipKey: "screener.turnoverRate.tip",      align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "freeFloatTurnover", labelKey: "screener.freeFloatTurnover", tooltipKey: "screener.freeFloatTurnover.tip", align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "marketCap",         labelKey: "screener.marketCap",         tooltipKey: "screener.marketCap.tip",         align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "pe",                labelKey: "stats.pe",                   tooltipKey: "stats.pe.tip",                   align: "right",                 defaultVisible: { desktop: false, mobile: false } },
    { id: "pb",                labelKey: "stats.pb",                   tooltipKey: "stats.pb.tip",                   align: "right",                 defaultVisible: { desktop: false, mobile: false } },
    { id: "roe",               labelKey: "stats.roe",                  tooltipKey: "stats.roe.tip",                  align: "right",                 defaultVisible: { desktop: false, mobile: false } },
    { id: "roa",               labelKey: "stats.roa",                  tooltipKey: "stats.roa.tip",                  align: "right",                 defaultVisible: { desktop: false, mobile: false } },
];

const STORAGE_KEY_DESKTOP = "tradingweb-market-columns";
const STORAGE_KEY_MOBILE = "tradingweb-market-columns-mobile";

function defaultVisibleIds(isMobile: boolean): string[] {
    return COLUMN_REGISTRY
        .filter((c) => (isMobile ? c.defaultVisible.mobile : c.defaultVisible.desktop))
        .map((c) => c.id);
}

function loadVisibleIds(storageKey: string, fallback: string[]): string[] {
    try {
        const raw = localStorage.getItem(storageKey);
        if (!raw) return fallback;
        const parsed = JSON.parse(raw);
        if (!Array.isArray(parsed) || !parsed.every((x) => typeof x === "string")) return fallback;
        const valid = parsed.filter((id) => COLUMN_REGISTRY.some((c) => c.id === id));
        const withFrozen = Array.from(new Set([
            ...COLUMN_REGISTRY.filter((c) => c.frozen).map((c) => c.id),
            ...valid,
        ]));
        return withFrozen.length ? withFrozen : fallback;
    } catch {
        return fallback;
    }
}

function saveVisibleIds(storageKey: string, ids: string[]): void {
    try {
        localStorage.setItem(storageKey, JSON.stringify(ids));
    } catch {
        // Quota / disabled — preference simply won't persist this session.
    }
}

export default function MarketPage() {
    const language = useLanguageStore(state => state.language);
    const isMobile = useIsMobile();
    const [searchParams, setSearchParams] = useSearchParams();
    const explicitView = getMarketViewFromSearch(`?${searchParams.toString()}`);
    const [selectedExchanges, setSelectedExchanges] = useState<string[]>([]);
    const [selectedIndex, setSelectedIndex] = useState<string | null>("VN30");
    const [indexSymbols, setIndexSymbols] = useState<string[]>([]);
    const [isIndexOpen, setIsIndexOpen] = useState(false);
    const [icbFilter, setIcbFilter] = useState<ICBFilter>({});
    const indexRef = useRef<HTMLDivElement>(null);

    const storageKey = isMobile ? STORAGE_KEY_MOBILE : STORAGE_KEY_DESKTOP;
    const [visibleIds, setVisibleIds] = useState<string[]>(() =>
        loadVisibleIds(storageKey, defaultVisibleIds(isMobile))
    );

    // Re-load when viewport flips (storageKey changes)
    useEffect(() => {
        setVisibleIds(loadVisibleIds(storageKey, defaultVisibleIds(isMobile)));
    }, [storageKey, isMobile]);

    // Persist on change
    useEffect(() => {
        saveVisibleIds(storageKey, visibleIds);
    }, [storageKey, visibleIds]);

    const toggleColumn = useCallback((id: string) => {
        const def = COLUMN_REGISTRY.find((c) => c.id === id);
        if (def?.frozen) return;
        setVisibleIds((curr) => (curr.includes(id) ? curr.filter((x) => x !== id) : [...curr, id]));
    }, []);

    const resetColumns = useCallback(() => {
        setVisibleIds(defaultVisibleIds(isMobile));
    }, [isMobile]);

    const columns = useMemo(() => {
        return COLUMN_REGISTRY
            .filter((c) => visibleIds.includes(c.id))
            .map((c) => ({
                id: c.id,
                label: t(c.labelKey, language),
                visible: true,
                frozen: c.frozen,
                align: c.align,
                tooltip: t(c.tooltipKey, language),
            }));
    }, [visibleIds, language]);

    const pickerColumns = useMemo(() => {
        return COLUMN_REGISTRY.map((c) => ({
            id: c.id,
            label: t(c.labelKey, language),
            visible: visibleIds.includes(c.id),
            frozen: c.frozen,
        }));
    }, [visibleIds, language]);

    useEffect(() => {
        const handleOutside = (event: MouseEvent | TouchEvent) => {
            if (indexRef.current && !indexRef.current.contains(event.target as Node)) {
                setIsIndexOpen(false);
            }
        };
        document.addEventListener("mousedown", handleOutside);
        document.addEventListener("touchstart", handleOutside, { passive: true });
        return () => {
            document.removeEventListener("mousedown", handleOutside);
            document.removeEventListener("touchstart", handleOutside);
        };
    }, []);

    useEffect(() => {
        if (!selectedIndex) {
            setIndexSymbols([]);
            return;
        }

        let cancelled = false;
        fetch(buildApiUrl(`/index-groups/${selectedIndex}/`))
            .then(res => res.ok ? res.json() : Promise.reject(res.status))
            .then(data => {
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

    useEffect(() => {
        if (!isMobile) return;
        if (!explicitView) {
            setSearchParams({ view: "market" }, { replace: true });
        }
        setSelectedIndex(current => current || "VN30");
    }, [explicitView, isMobile, setSearchParams]);

    const queryParams = useMemo<FilterParams>(() => {
        const params: FilterParams = { limit: 2000 };
        if (selectedExchanges.length > 1) params.exchange__in = selectedExchanges.join(",");
        if (selectedExchanges.length === 1) params.exchange = selectedExchanges[0];
        if (selectedIndex) {
            params.ticker__in = indexSymbols.length ? indexSymbols.join(",") : "__PENDING_INDEX__";
        }
        if (icbFilter.icb_level1) params.icb_level1 = icbFilter.icb_level1;
        if (icbFilter.icb_level2) params.icb_level2 = icbFilter.icb_level2;
        if (icbFilter.icb_level3) params.icb_level3 = icbFilter.icb_level3;
        if (icbFilter.icb_level4) params.icb_level4 = icbFilter.icb_level4;
        return params;
    }, [icbFilter, indexSymbols, selectedExchanges, selectedIndex]);

    const activeFilters = useMemo<Record<string, string[]>>(() => {
        const filters: Record<string, string[]> = {};
        if (selectedExchanges.length) {
            filters.exchange = selectedExchanges;
        }
        return filters;
    }, [selectedExchanges]);

    const sectorDisplayLevel = useMemo<1 | 2 | 3 | 4>(() => {
        if (icbFilter.icb_level4) return 4;
        if (icbFilter.icb_level3) return 3;
        if (icbFilter.icb_level2) return 2;
        if (icbFilter.icb_level1) return 1;
        return 3;
    }, [icbFilter]);

    const stockModel = useStockDataset({
        activeFilters,
        queryParams,
        useStoreFilters: false,
        sectorDisplayLevel,
    });

    const toggleExchange = (exchange: string) => {
        setSelectedExchanges(current =>
            current.includes(exchange)
                ? current.filter(item => item !== exchange)
                : [...current, exchange],
        );
    };

    const selectMobileExchange = (exchange: string) => {
        setSelectedIndex(null);
        setSelectedExchanges([exchange]);
        setSearchParams({ view: "market" });
    };

    const selectMobileIndex = (indexCode: string) => {
        setSelectedIndex(indexCode);
        setSelectedExchanges([]);
        setIsIndexOpen(false);
        setSearchParams({ view: "market" });
    };

    return (
        <main className="flex min-h-0 flex-1 flex-col overflow-hidden bg-background text-foreground">
            <section className="mx-auto flex min-h-0 w-full max-w-[1664px] flex-1 flex-col px-8 py-4 sm:py-6 lg:px-6">
                <div className="mb-4 flex flex-none flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
                    <div>
                        <h1 className="text-xl font-bold">{t("market.title", language) || "Market"}</h1>
                    </div>
                    {isMobile ? (
                        <div className="space-y-2" data-mobile-market-universe>
                            <div className="flex items-center justify-between gap-2">
                                <ICBFilterDropdown
                                    activeICBFilter={icbFilter}
                                    onApplyFilter={setIcbFilter}
                                    onClearFilter={() => setIcbFilter({})}
                                    triggerClassName={`h-7 max-w-[210px] shrink-0 px-2 text-[11px] font-semibold transition-colors inline-flex items-center gap-2 ${
                                        icbFilter.icb_level1 || icbFilter.icb_level2 || icbFilter.icb_level3 || icbFilter.icb_level4
                                            ? "bg-[#ffb800] text-[#0a0a0a]"
                                            : "bg-[#111111] text-[#ffb800]"
                                    }`}
                                    panelClassName="fixed z-50 border border-[#2a2a2a] bg-[#141414] shadow-xl"
                                />
                                <span className="font-mono text-[11px] text-[#d5c4ab]">
                                    {formatTranslation("market.symbolCount", language, {
                                        count: stockModel.resultCount.toLocaleString("vi-VN"),
                                    })}
                                </span>
                            </div>
                            <div className="flex gap-1 overflow-x-auto border border-[#2a2a2a] bg-[#0c0f0f] p-1">
                                {MOBILE_INDEX_GROUPS.map(indexCode => {
                                    const selected = selectedIndex === indexCode;
                                    return (
                                        <button
                                            key={indexCode}
                                            type="button"
                                            onClick={() => selectMobileIndex(indexCode)}
                                            className={`h-9 shrink-0 px-3 text-xs font-semibold transition-colors ${
                                                selected
                                                    ? "bg-[#ffb800] text-[#0a0a0a]"
                                                    : "bg-[#111111] text-[#d5c4ab] active:text-[#e2e2e2]"
                                            }`}
                                        >
                                            {indexCode}
                                        </button>
                                    );
                                })}
                                {EXCHANGES.map(exchange => {
                                    const selected = selectedExchanges.includes(exchange);
                                    return (
                                        <button
                                            key={exchange}
                                            type="button"
                                            onClick={() => selectMobileExchange(exchange)}
                                            className={`h-9 shrink-0 px-3 text-xs font-semibold transition-colors ${
                                                selected
                                                    ? "bg-[#ffb800] text-[#0a0a0a]"
                                                    : "bg-[#111111] text-[#d5c4ab] active:text-[#e2e2e2]"
                                            }`}
                                        >
                                            {exchange}
                                        </button>
                                    );
                                })}
                                <div className="relative shrink-0" ref={indexRef}>
                                    <button
                                        type="button"
                                        onClick={() => setIsIndexOpen(current => !current)}
                                        className={`h-9 px-3 text-xs font-semibold transition-colors inline-flex items-center gap-2 ${
                                            selectedIndex && !MOBILE_INDEX_GROUPS.includes(selectedIndex as typeof MOBILE_INDEX_GROUPS[number])
                                                ? "bg-[#ffb800] text-[#0a0a0a]"
                                                : "bg-[#111111] text-[#d5c4ab] active:text-[#e2e2e2]"
                                        }`}
                                    >
                                        <span>{selectedIndex && !MOBILE_INDEX_GROUPS.includes(selectedIndex as typeof MOBILE_INDEX_GROUPS[number]) ? selectedIndex : "Index"}</span>
                                        <ChevronDown className={`h-3.5 w-3.5 transition-transform ${isIndexOpen ? "rotate-180" : ""}`} />
                                    </button>
                                    {isIndexOpen && (
                                        <div className="absolute right-0 top-full z-50 mt-1 grid max-h-[50vh] w-[min(100vw-2rem,280px)] grid-cols-2 gap-1 overflow-auto border border-[#2a2a2a] bg-[#141414] p-1 shadow-xl">
                                            {INDEX_GROUPS.map(indexCode => (
                                                <button
                                                    key={indexCode}
                                                    type="button"
                                                    onClick={() => selectMobileIndex(indexCode)}
                                                    className={`h-9 px-2 text-left text-xs font-semibold transition-colors ${
                                                        selectedIndex === indexCode
                                                            ? "bg-[#ffb800] text-[#0a0a0a]"
                                                            : "text-[#d5c4ab] active:bg-[#222222] active:text-[#f4ead3]"
                                                    }`}
                                                >
                                                    {indexCode}
                                                </button>
                                            ))}
                                        </div>
                                    )}
                                </div>
                            </div>
                        </div>
                    ) : (
                    <div className="flex flex-wrap items-center gap-1.5 p-1 rounded-none">
                        <div className="relative" ref={indexRef}>
                            <button
                                type="button"
                                onClick={() => setIsIndexOpen(current => !current)}
                                className={`h-7 min-w-[118px] px-3 text-xs font-semibold rounded-none border transition-colors inline-flex items-center justify-between gap-2 ${
                                    selectedIndex
                                        ? "bg-[#111111] text-[#ffb800] border-[#ffb800]"
                                        : "bg-[#111111] text-[#a0a0a0] border-[#2a2a2a] hover:bg-[#1a1c1c] hover:text-foreground"
                                }`}
                            >
                                <span>{selectedIndex || "Index"}</span>
                                <ChevronDown className={`h-3.5 w-3.5 transition-transform ${isIndexOpen ? "rotate-180" : ""}`} />
                            </button>
                            {isIndexOpen && (
                                <div className="absolute right-0 top-full z-50 mt-1 grid w-[280px] grid-cols-2 border border-[#2a2a2a] bg-[#141414] p-1 shadow-xl">
                                    {INDEX_GROUPS.map(indexCode => (
                                        <button
                                            key={indexCode}
                                            type="button"
                                            onClick={() => {
                                                setSelectedIndex(indexCode);
                                                setIsIndexOpen(false);
                                            }}
                                            className={`h-8 px-2 text-left text-xs font-semibold transition-colors ${
                                                selectedIndex === indexCode
                                                    ? "bg-[#4a465f] text-[#f4ead3]"
                                                    : "text-[#a8a8a8] hover:bg-[#222222] hover:text-[#f4ead3]"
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
                                            className="col-span-2 mt-1 flex h-8 items-center justify-center gap-1 border-t border-[#2a2a2a] text-xs text-[#a8a8a8] hover:text-[#f4ead3]"
                                        >
                                            <X className="h-3.5 w-3.5" />
                                            Clear
                                        </button>
                                    )}
                                </div>
                            )}
                        </div>

                        <ICBFilterDropdown
                            activeICBFilter={icbFilter}
                            onApplyFilter={setIcbFilter}
                            onClearFilter={() => setIcbFilter({})}
                            triggerClassName={`h-7 min-w-[136px] px-3 text-xs font-semibold rounded-none border transition-colors inline-flex items-center justify-between gap-2 ${
                                icbFilter.icb_level1 || icbFilter.icb_level2 || icbFilter.icb_level3 || icbFilter.icb_level4
                                    ? "bg-[#111111] text-[#ffb800] border-[#ffb800]"
                                    : "bg-[#111111] text-[#a0a0a0] border-[#2a2a2a] hover:bg-[#1a1c1c] hover:text-foreground"
                            }`}
                            panelClassName="absolute right-0 top-full z-50 mt-1 bg-[#141414] border border-[#2a2a2a] shadow-xl"
                        />

                        {EXCHANGES.map(exchange => {
                            const selected = selectedExchanges.includes(exchange);
                            return (
                                <button
                                    key={exchange}
                                    type="button"
                                    onClick={() => toggleExchange(exchange)}
                                    className={`h-7 px-4 text-xs font-semibold rounded-none border transition-colors ${
                                        selected
                                            ? "bg-[#111111] text-[#ffb800] border-[#ffb800]"
                                            : "bg-[#111111] text-[#a0a0a0] border-[#2a2a2a] hover:bg-[#1a1c1c] hover:text-foreground"
                                    }`}
                                >
                                    {exchange}
                                </button>
                            );
                        })}

                        <ColumnPickerDropdown
                            columns={pickerColumns}
                            onToggle={toggleColumn}
                            onResetDefault={resetColumns}
                        />
                    </div>
                    )}
                </div>
                <div className="flex min-h-0 flex-1 flex-col">
                    {isMobile ? (
                        <div className="min-h-0 flex-1 overflow-auto">
                            <StockMobileScannerTable
                                rows={stockModel.rows}
                                isLoading={stockModel.isLoading}
                                isError={stockModel.isError}
                                errorMessage={stockModel.errorMessage}
                                sortColumn={stockModel.sortColumn}
                                sortDirection={stockModel.sortDirection}
                                onSortChange={stockModel.setOrdering}
                            />
                        </div>
                    ) : (
                        <div className="min-h-0 flex-1" data-desktop-stock-table>
                            <StockTable
                                visibleColumns={columns}
                                density="compact"
                                activeFilters={activeFilters}
                                queryParams={queryParams}
                                useStoreFilters={false}
                                sectorDisplayLevel={sectorDisplayLevel}
                            />
                        </div>
                    )}
                </div>
            </section>
        </main>
    );
}
