import { useState, useEffect, useLayoutEffect, useRef, useCallback } from "react";
import ReactDOM from "react-dom";
import { ChevronDown, ChevronRight, Check, X } from "lucide-react";
import { useLanguageStore, t } from "../../lib/store/languageStore";
import { buildApiUrl } from "../../lib/api/base";

interface ICBLevel {
    id: number | string;
    name: string;
    name_en?: string;
    name_cn?: string;
    name_tw?: string;
    names?: { vn?: string | null; en?: string | null; cn?: string | null; tw?: string | null } | null;
}

interface ICBFilterDropdownProps {
    onApplyFilter: (filters: {
        icb_level1?: string;
        icb_level2?: string;
        icb_level3?: string;
        icb_level4?: string;
    }) => void;
    onClearFilter: () => void;
    activeICBFilter?: {
        icb_level1?: string;
        icb_level2?: string;
        icb_level3?: string;
        icb_level4?: string;
    };
    onOpenChange?: (isOpen: boolean) => void;
    triggerClassName?: string;
    panelClassName?: string;
}

export function ICBFilterDropdown({ onApplyFilter, onClearFilter, activeICBFilter, onOpenChange, triggerClassName, panelClassName }: ICBFilterDropdownProps) {
    const [isOpen, setIsOpen] = useState(false);
    const [icbLevel1List, setIcbLevel1List] = useState<ICBLevel[]>([]);
    const [icbLevel2List, setIcbLevel2List] = useState<ICBLevel[]>([]);
    const [icbLevel3List, setIcbLevel3List] = useState<ICBLevel[]>([]);
    const [icbLevel4List, setIcbLevel4List] = useState<ICBLevel[]>([]);

    const [selectedL1, setSelectedL1] = useState<string | null>(null);
    const [selectedL2, setSelectedL2] = useState<string | null>(null);
    const [selectedL3, setSelectedL3] = useState<string | null>(null);
    const [selectedL4, setSelectedL4] = useState<string | null>(null);
    const [expandedL1, setExpandedL1] = useState<string | null>(null);
    const [expandedL2, setExpandedL2] = useState<string | null>(null);
    const [expandedL3, setExpandedL3] = useState<string | null>(null);

    const [isLoading, setIsLoading] = useState(false);
    const [panelPosition, setPanelPosition] = useState<{ top: number; left: number } | null>(null);
    const dropdownRef = useRef<HTMLDivElement>(null);
    const triggerRef = useRef<HTMLDivElement>(null);
    const panelRef = useRef<HTMLDivElement>(null);
    const language = useLanguageStore(state => state.language);

    const updatePanelPosition = useCallback(() => {
        if (!triggerRef.current) return;
        const rect = triggerRef.current.getBoundingClientRect();
        const margin = 8;
        const viewportWidth = window.innerWidth;
        const viewportHeight = window.innerHeight;

        // Use the panel's measured width if it has rendered, otherwise estimate.
        const panelWidth = panelRef.current?.offsetWidth || 200;

        // Prefer aligning to the trigger's left edge, but clamp so the panel
        // (including any cascade columns) never overflows the viewport.
        let left = rect.left;
        if (left + panelWidth + margin > viewportWidth) {
            // Try right-aligning the panel to the trigger first.
            left = rect.right - panelWidth;
        }
        left = Math.min(left, viewportWidth - panelWidth - margin);
        left = Math.max(margin, left);

        const top = Math.min(rect.bottom + 4, viewportHeight - margin);

        setPanelPosition({ top, left });
    }, []);

    // Get localized name
    const getLocalizedName = (item: ICBLevel): string => {
        if (language === 'en') return item.names?.en || item.name_en || item.name;
        switch (language) {
            case 'cn': return item.names?.cn || item.name_cn || item.name;
            case 'tw': return item.names?.tw || item.name_tw || item.name;
            default: return item.name;
        }
    };

    // Click outside to close
    useEffect(() => {
        const handleClickOutside = (event: MouseEvent) => {
            const target = event.target as Node;
            if (
                dropdownRef.current &&
                !dropdownRef.current.contains(target) &&
                !panelRef.current?.contains(target)
            ) {
                setIsOpen(false);
            }
        };
        document.addEventListener("mousedown", handleClickOutside);
        return () => document.removeEventListener("mousedown", handleClickOutside);
    }, []);

    useEffect(() => {
        if (!isOpen) return;

        updatePanelPosition();

        const scrollParents: (Element | Window)[] = [window];
        let parent = triggerRef.current?.parentElement;
        while (parent) {
            const style = window.getComputedStyle(parent);
            const overflow = `${style.overflow}${style.overflowY}${style.overflowX}`;
            if (/(auto|scroll|overlay)/.test(overflow)) {
                scrollParents.push(parent);
            }
            parent = parent.parentElement;
        }

        scrollParents.forEach((node) => node.addEventListener("scroll", updatePanelPosition, { passive: true }));
        window.addEventListener("resize", updatePanelPosition);

        return () => {
            scrollParents.forEach((node) => node.removeEventListener("scroll", updatePanelPosition));
            window.removeEventListener("resize", updatePanelPosition);
        };
    }, [isOpen, updatePanelPosition]);

    // Re-clamp position after cascade columns open/close (panel width changes).
    useLayoutEffect(() => {
        if (!isOpen) return;
        updatePanelPosition();
    }, [isOpen, expandedL1, expandedL2, expandedL3, icbLevel2List, icbLevel3List, icbLevel4List, updatePanelPosition]);

    // Fetch ICB Level 1 on mount
    useEffect(() => {
        const fetchL1 = async () => {
            try {
                const res = await fetch(buildApiUrl('/icb-level1/'));
                if (!res.ok) {
                    console.error('ICB Level 1 API error:', res.status);
                    setIcbLevel1List([]);
                    return;
                }
                const data = await res.json();
                // Handle paginated response
                setIcbLevel1List(Array.isArray(data) ? data : (data.results || []));
            } catch (err) {
                console.error('Error fetching ICB Level 1:', err);
                setIcbLevel1List([]);
            }
        };
        fetchL1();
    }, []);

    // Fetch Level 2 when L1 selected
    useEffect(() => {
        if (!expandedL1) {
            setIcbLevel2List([]);
            return;
        }
        const parent = expandedL1;
        let cancelled = false;
        setIsLoading(true);
        fetch(`${buildApiUrl('/icb-level2/')}?icb_level1=${parent}`)
            .then(res => res.ok ? res.json() : Promise.reject(res.status))
            .then(data => {
                if (!cancelled && expandedL1 === parent) {
                    setIcbLevel2List(Array.isArray(data) ? data : (data.results || []));
                }
            })
            .catch(err => {
                console.error('Error fetching ICB Level 2:', err);
                if (!cancelled) setIcbLevel2List([]);
            })
            .finally(() => {
                if (!cancelled) setIsLoading(false);
            });
        return () => {
            cancelled = true;
        };
    }, [expandedL1]);

    // Fetch Level 3 when L2 selected
    useEffect(() => {
        if (!expandedL2) {
            setIcbLevel3List([]);
            return;
        }
        const parent = expandedL2;
        let cancelled = false;
        setIsLoading(true);
        fetch(`${buildApiUrl('/icb-level3/')}?icb_level2=${parent}`)
            .then(res => res.ok ? res.json() : Promise.reject(res.status))
            .then(data => {
                if (!cancelled && expandedL2 === parent) {
                    setIcbLevel3List(Array.isArray(data) ? data : (data.results || []));
                }
            })
            .catch(err => {
                console.error('Error fetching ICB Level 3:', err);
                if (!cancelled) setIcbLevel3List([]);
            })
            .finally(() => {
                if (!cancelled) setIsLoading(false);
            });
        return () => {
            cancelled = true;
        };
    }, [expandedL2]);

    // Fetch Level 4 when L3 selected
    useEffect(() => {
        if (!expandedL3) {
            setIcbLevel4List([]);
            return;
        }
        const parent = expandedL3;
        let cancelled = false;
        setIsLoading(true);
        fetch(`${buildApiUrl('/icb-level4/')}?icb_level3=${parent}`)
            .then(res => res.ok ? res.json() : Promise.reject(res.status))
            .then(data => {
                if (!cancelled && expandedL3 === parent) {
                    setIcbLevel4List(Array.isArray(data) ? data : (data.results || []));
                }
            })
            .catch(err => {
                console.error('Error fetching ICB Level 4:', err);
                if (!cancelled) setIcbLevel4List([]);
            })
            .finally(() => {
                if (!cancelled) setIsLoading(false);
            });
        return () => {
            cancelled = true;
        };
    }, [expandedL3]);

    // Initialize from activeICBFilter
    useEffect(() => {
        if (!activeICBFilter) return;

        const nextL1 = activeICBFilter.icb_level1 || null;
        const nextL2 = activeICBFilter.icb_level2 || null;
        const nextL3 = activeICBFilter.icb_level3 || null;
        const nextL4 = activeICBFilter.icb_level4 || null;

        const isSame =
            nextL1 === selectedL1 &&
            nextL2 === selectedL2 &&
            nextL3 === selectedL3 &&
            nextL4 === selectedL4;

        if (isSame) return;

        setSelectedL1(nextL1);
        setSelectedL2(nextL2);
        setSelectedL3(nextL3);
        setSelectedL4(nextL4);
        setExpandedL1(nextL1);
        setExpandedL2(nextL2);
        setExpandedL3(nextL3);
    }, [activeICBFilter, selectedL1, selectedL2, selectedL3, selectedL4]);

    const applySelection = (next: {
        l1: string | null;
        l2: string | null;
        l3: string | null;
        l4: string | null;
    }) => {
        setSelectedL1(next.l1);
        setSelectedL2(next.l2);
        setSelectedL3(next.l3);
        setSelectedL4(next.l4);
        setExpandedL1(next.l1);
        setExpandedL2(next.l2);
        setExpandedL3(next.l3);

        onApplyFilter({
            icb_level1: next.l1 || undefined,
            icb_level2: next.l2 || undefined,
            icb_level3: next.l3 || undefined,
            icb_level4: next.l4 || undefined,
        });
    };

    const handleSelectL1 = (id: number | string) => {
        const next = String(id);
        if (activeICBFilter?.icb_level1 === next && !activeICBFilter?.icb_level2 && !activeICBFilter?.icb_level3 && !activeICBFilter?.icb_level4) {
            applySelection({ l1: null, l2: null, l3: null, l4: null });
            return;
        }
        applySelection({ l1: next, l2: null, l3: null, l4: null });
    };

    const handleSelectL2 = (id: number | string) => {
        const next = String(id);
        if (activeICBFilter?.icb_level2 === next && !activeICBFilter?.icb_level3 && !activeICBFilter?.icb_level4) {
            applySelection({ l1: expandedL1, l2: null, l3: null, l4: null });
            return;
        }
        applySelection({ l1: expandedL1, l2: next, l3: null, l4: null });
    };

    const handleSelectL3 = (id: number | string) => {
        const next = String(id);
        if (activeICBFilter?.icb_level3 === next && !activeICBFilter?.icb_level4) {
            applySelection({ l1: expandedL1, l2: expandedL2, l3: null, l4: null });
            return;
        }
        applySelection({ l1: expandedL1, l2: expandedL2, l3: next, l4: null });
    };

    const handleSelectL4 = (id: number | string) => {
        const next = String(id);
        if (activeICBFilter?.icb_level4 === next) {
            applySelection({ l1: expandedL1, l2: expandedL2, l3: expandedL3, l4: null });
            return;
        }
        applySelection({ l1: expandedL1, l2: expandedL2, l3: expandedL3, l4: next });
    };

    const handleClear = () => {
        setSelectedL1(null);
        setSelectedL2(null);
        setSelectedL3(null);
        setSelectedL4(null);
        setExpandedL1(null);
        setExpandedL2(null);
        setExpandedL3(null);
        onClearFilter();
    };

    // Get display label for button
    const getButtonLabel = () => {
        if (selectedL4) {
            const item = icbLevel4List.find(i => String(i.id) === selectedL4);
            return item ? getLocalizedName(item) : 'L4';
        }
        if (selectedL3) {
            const item = icbLevel3List.find(i => String(i.id) === selectedL3);
            return item ? getLocalizedName(item) : 'L3';
        }
        if (selectedL2) {
            const item = icbLevel2List.find(i => String(i.id) === selectedL2);
            return item ? getLocalizedName(item) : 'L2';
        }
        if (selectedL1) {
            const item = icbLevel1List.find(i => String(i.id) === selectedL1);
            return item ? getLocalizedName(item) : 'L1';
        }
        return t('filter.icb', language) || 'Phân ngành ICB';
    };

    const hasActiveFilter = selectedL1 || selectedL2 || selectedL3 || selectedL4;

    const renderLevelColumn = (
        level: number,
        items: ICBLevel[],
        selected: string | null,
        onSelect: (id: number | string) => void,
        nextLevelItems: ICBLevel[]
    ) => {
        if (items.length === 0) return null;

        return (
            <div className="min-w-[180px] max-w-[220px] border-r border-border/30 last:border-r-0">
                <div className="px-3 py-2 bg-muted/30 border-b border-border/30">
                    <span className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        Level {level}
                    </span>
                </div>
                <div className="max-h-[280px] overflow-y-auto">
                    {items.map(item => (
                        <button
                            key={item.id}
                            onClick={() => onSelect(item.id)}
                            className={`w-full flex items-center justify-between px-3 py-2 text-sm transition-colors ${selected === String(item.id)
                                ? 'bg-primary/10 text-primary font-medium'
                                : 'text-foreground hover:bg-accent/50'
                                }`}
                        >
                            <span className="truncate pr-2">{getLocalizedName(item)}</span>
                            {nextLevelItems.length > 0 ? (
                                <ChevronRight className="w-4 h-4 flex-shrink-0" />
                            ) : selected === String(item.id) ? (
                                <Check className="w-4 h-4 flex-shrink-0" />
                            ) : null}
                        </button>
                    ))}
                </div>
            </div>
        );
    };

    return (
        <div className="relative" ref={dropdownRef}>
            {/* Trigger */}
            <div
                ref={triggerRef}
                onClick={() => {
                    const newOpen = !isOpen;
                    if (newOpen && triggerRef.current) {
                        updatePanelPosition();
                    }
                    setIsOpen(newOpen);
                    onOpenChange?.(newOpen);
                }}
                className={triggerClassName || `inline-flex items-center gap-2 px-3 py-2 rounded-lg text-sm transition-colors cursor-pointer ${hasActiveFilter
                    ? 'bg-primary/10 text-primary border border-primary/30'
                    : 'bg-secondary text-secondary-foreground hover:bg-secondary/80'
                    }`}
            >
                <span className="max-w-[150px] truncate">{getButtonLabel()}</span>
                {hasActiveFilter && (
                    <span
                        onClick={(e) => {
                            e.stopPropagation();
                            handleClear();
                        }}
                        className="ml-1 p-0.5 hover:bg-primary/20 rounded cursor-pointer"
                    >
                        <X className="w-3.5 h-3.5" />
                    </span>
                )}
                <ChevronDown className={`w-4 h-4 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
            </div>

            {/* Dropdown Panel - Portal for fixed positioning */}
            {isOpen && (() => {
                const usePortal = panelClassName?.includes("fixed") && panelPosition;
                const panelContent = (
                    <div
                        ref={panelRef}
                        className={panelClassName || "absolute top-full left-0 mt-2 bg-popover border border-border rounded-lg shadow-xl z-50 min-w-[200px]"}
                        style={usePortal ? { top: panelPosition!.top, left: panelPosition!.left, maxHeight: '70vh', maxWidth: 'calc(100vw - 16px)', overflowY: 'auto', overflowX: 'auto' } : undefined}
                    >
                    {/* Cascading Columns */}
                    <div className="flex">
                        {/* Level 1 */}
                        {renderLevelColumn(1, icbLevel1List, expandedL1, handleSelectL1, icbLevel2List)}

                        {/* Level 2 */}
                        {expandedL1 && renderLevelColumn(2, icbLevel2List, expandedL2, handleSelectL2, icbLevel3List)}

                        {/* Level 3 */}
                        {expandedL2 && renderLevelColumn(3, icbLevel3List, expandedL3, handleSelectL3, icbLevel4List)}

                        {/* Level 4 */}
                        {expandedL3 && renderLevelColumn(4, icbLevel4List, selectedL4, handleSelectL4, [])}
                    </div>

                    {/* Loading indicator */}
                    {isLoading && (
                        <div className="px-3 py-2 text-xs text-muted-foreground border-t border-border/30">
                            {t('action.loading', language) || 'Đang tải...'}
                        </div>
                    )}

                    {/* Footer with clear button */}
                    <div className="flex items-center justify-end gap-2 px-3 py-2 border-t border-border/30 bg-muted/20">
                        <button
                            onClick={handleClear}
                            className="px-3 py-1.5 text-sm text-muted-foreground hover:text-foreground transition-colors"
                        >
                            {t('filter.icb.clear', language) || 'Xóa bộ lọc'}
                        </button>
                    </div>
                </div>
                );
                return usePortal ? ReactDOM.createPortal(panelContent, document.body) : panelContent;
            })()}
        </div>
    );
}
