import { useState, useRef, useEffect, useCallback } from "react";
import { ChevronDown, X, Check } from "lucide-react";
import { useLanguageStore, t } from "../../lib/store/languageStore";

type FilterMode = "between" | "gte" | "lte";

type RangeOption = {
    key: string;
    label: string;
    min?: number;
    max?: number;
};

interface RangeFilterProps {
    label: string;
    labelKey?: string;
    min?: number;
    max?: number;
    onApply: (min: number | null, max: number | null, isCustom?: boolean) => void;
    onClear: () => void;
    suffix?: string;
    step?: number;
    options?: RangeOption[];
    showZerosHelpers?: boolean;
    /** Optional formatter for displaying values on the filter button badge */
    formatValue?: (value: number) => string;
}

export function RangeFilterDropdown({
    label,
    labelKey,
    min: activeMin,
    max: activeMax,
    onApply,
    onClear,
    suffix = "",
    step = 1,
    options,
    showZerosHelpers = false,
    formatValue,
}: RangeFilterProps) {
    const [isOpen, setIsOpen] = useState(false);
    const [minValue, setMinValue] = useState<string>("");
    const [maxValue, setMaxValue] = useState<string>("");
    const dropdownRef = useRef<HTMLDivElement>(null);
    const language = useLanguageStore(state => state.language);

    // Derive mode from current active filter values
    const deriveMode = useCallback((): FilterMode => {
        if (activeMin !== undefined && activeMax !== undefined) return "between";
        if (activeMin !== undefined) return "gte";
        if (activeMax !== undefined) return "lte";
        return "between"; // default
    }, [activeMin, activeMax]);

    const [mode, setMode] = useState<FilterMode>(deriveMode);

    const clearLabel = t("action.clear", language) || "Clear";
    const applyLabel = t("action.apply", language) || "Apply";
    const fromLabel = t("filter.from", language) || "From";
    const toLabel = t("filter.to", language) || "To";
    const valueLabel = t("filter.value", language) || "Value";

    // Sync with active values
    useEffect(() => {
        setMinValue(activeMin !== undefined && activeMin !== null ? String(activeMin) : "");
        setMaxValue(activeMax !== undefined && activeMax !== null ? String(activeMax) : "");
        setMode(deriveMode());
    }, [activeMin, activeMax, deriveMode]);

    // Close on outside click
    useEffect(() => {
        const handleClickOutside = (event: MouseEvent) => {
            if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
                setIsOpen(false);
            }
        };
        document.addEventListener("mousedown", handleClickOutside);
        return () => document.removeEventListener("mousedown", handleClickOutside);
    }, []);

    // Close on Escape
    useEffect(() => {
        if (!isOpen) return;
        const handleKeyDown = (e: KeyboardEvent) => {
            if (e.key === "Escape") setIsOpen(false);
        };
        document.addEventListener("keydown", handleKeyDown);
        return () => document.removeEventListener("keydown", handleKeyDown);
    }, [isOpen]);

    const hasActiveFilter = activeMin !== undefined || activeMax !== undefined;
    const activeOption =
        options?.find((option) => option.min === activeMin && option.max === activeMax) || null;

    const fmtVal = (v: number): string => {
        if (formatValue) return formatValue(v);
        return `${v}${suffix}`;
    };

    const getDisplayLabel = () => {
        const displayLabel = labelKey ? t(labelKey, language) || label : label;

        if (activeOption) {
            return `${displayLabel}: ${activeOption.label}`;
        }
        if (activeMin !== undefined && activeMax !== undefined) {
            return `${displayLabel}: ${fmtVal(activeMin)} – ${fmtVal(activeMax)}`;
        }
        if (activeMin !== undefined) {
            return `${displayLabel}: ≥ ${fmtVal(activeMin)}`;
        }
        if (activeMax !== undefined) {
            return `${displayLabel}: ≤ ${fmtVal(activeMax)}`;
        }
        return displayLabel;
    };

    const handleApply = () => {
        if (mode === "between") {
            const min = minValue !== "" ? parseFloat(minValue) : null;
            const max = maxValue !== "" ? parseFloat(maxValue) : null;
            onApply(min, max, true);
        } else if (mode === "gte") {
            const min = minValue !== "" ? parseFloat(minValue) : null;
            onApply(min, null, true);
        } else {
            const max = maxValue !== "" ? parseFloat(maxValue) : null;
            onApply(null, max, true);
        }
        setIsOpen(false);
    };

    const handleClear = () => {
        setMinValue("");
        setMaxValue("");
        setMode("between");
        onClear();
    };

    const handleModeChange = (newMode: FilterMode) => {
        setMode(newMode);
        // Reset fields when switching mode for clean UX
        if (newMode === "gte") {
            setMaxValue("");
        } else if (newMode === "lte") {
            setMinValue("");
        }
    };

    const appendZeros = (setter: React.Dispatch<React.SetStateAction<string>>, currentVal: string, zeros: string) => {
        if (!currentVal) return;
        setter(prev => prev + zeros);
    };

    const modeButtons: { key: FilterMode; labelKey: string }[] = [
        { key: "between", labelKey: "filter.mode.between" },
        { key: "gte", labelKey: "filter.mode.gte" },
        { key: "lte", labelKey: "filter.mode.lte" },
    ];

    const zerosRow = (setter: React.Dispatch<React.SetStateAction<string>>, currentVal: string) =>
        showZerosHelpers && (
            <div className="flex items-center gap-1 mt-1.5">
                {['0', '00', '000'].map(z => (
                    <button
                        key={z}
                        onClick={() => appendZeros(setter, currentVal, z)}
                        className="flex-1 px-1 py-0.5 text-[10px] bg-secondary text-secondary-foreground hover:bg-secondary/80 rounded transition-colors"
                    >
                        +{z}
                    </button>
                ))}
            </div>
        );

    return (
        <div className="relative" ref={dropdownRef}>
            {/* Trigger Button */}
            <div
                onClick={() => setIsOpen(!isOpen)}
                className={`inline-flex items-center gap-1.5 sm:gap-2 px-2 sm:px-3 py-1.5 sm:py-2 rounded-lg text-xs sm:text-sm transition-colors cursor-pointer ${hasActiveFilter
                    ? 'bg-primary/10 text-primary border border-primary/30'
                    : 'bg-secondary text-secondary-foreground hover:bg-secondary/80'
                    }`}
            >
                <span className="truncate max-w-[100px] sm:max-w-[140px]">{getDisplayLabel()}</span>
                {hasActiveFilter && (
                    <span
                        onClick={(e) => {
                            e.stopPropagation();
                            handleClear();
                        }}
                        className="p-0.5 hover:bg-primary/20 rounded cursor-pointer"
                    >
                        <X className="w-3 h-3" />
                    </span>
                )}
                <ChevronDown className={`w-3 h-3 sm:w-3.5 sm:h-3.5 transition-transform flex-shrink-0 ${isOpen ? 'rotate-180' : ''}`} />
            </div>

            {/* Dropdown Panel */}
            {isOpen && (
                <>
                    {/* Mobile backdrop */}
                    <div
                        className="fixed inset-0 bg-black/40 z-40 sm:hidden"
                        onClick={() => setIsOpen(false)}
                    />

                    <div className={`
                        fixed inset-x-0 bottom-0 z-50 bg-popover border-t border-border rounded-t-2xl shadow-2xl p-4 pb-[max(1rem,env(safe-area-inset-bottom))] max-h-[80vh] overflow-y-auto
                        sm:absolute sm:inset-auto sm:top-full sm:left-0 sm:mt-2 sm:w-64 sm:border sm:rounded-lg sm:p-3 sm:pb-3 sm:max-h-none sm:overflow-visible
                    `}>
                        {/* Mobile drag handle */}
                        <div className="flex justify-center mb-3 sm:hidden">
                            <div className="w-10 h-1 rounded-full bg-[#555]" />
                        </div>

                        <div className="space-y-3">
                            {/* Predefined Options List */}
                            {options && options.length > 0 && (
                                <div className="max-h-48 sm:max-h-64 overflow-y-auto mb-2 space-y-1">
                                    {options.map((option) => {
                                        const isSelected =
                                            option.min === activeMin && option.max === activeMax;
                                        return (
                                            <button
                                                key={option.key}
                                                onClick={() => {
                                                    onApply(option.min ?? null, option.max ?? null);
                                                    setIsOpen(false);
                                                }}
                                                className={`w-full flex items-center justify-between px-2.5 py-2.5 sm:py-2 text-sm rounded transition-colors ${isSelected
                                                    ? 'bg-primary/10 text-primary font-medium'
                                                    : 'text-foreground hover:bg-accent/50'
                                                    }`}
                                            >
                                                <span className="truncate">{option.label}</span>
                                                {isSelected ? (
                                                    <Check className="w-3.5 h-3.5 text-primary flex-shrink-0" />
                                                ) : null}
                                            </button>
                                        );
                                    })}
                                </div>
                            )}

                            {options && options.length > 0 && (
                                <div className="border-t border-border/50" />
                            )}

                            {/* Mode Selector */}
                            <div className="grid grid-cols-3 gap-1 bg-secondary/50 rounded-lg p-0.5">
                                {modeButtons.map((mb) => (
                                    <button
                                        key={mb.key}
                                        onClick={() => handleModeChange(mb.key)}
                                        className={`px-1 py-1.5 text-[11px] sm:text-xs font-medium rounded-md transition-all whitespace-nowrap ${mode === mb.key
                                            ? 'bg-primary text-primary-foreground shadow-sm'
                                            : 'text-muted-foreground hover:text-foreground'
                                            }`}
                                    >
                                        {t(mb.labelKey, language) || mb.key}
                                    </button>
                                ))}
                            </div>

                            {/* Custom Input Block */}
                            {mode === "between" ? (
                                <div className="flex items-start gap-2">
                                    <div className="flex-1">
                                        <label className="text-xs text-muted-foreground mb-1 block">
                                            {fromLabel} {suffix && <span className="opacity-70">({suffix.trim()})</span>}
                                        </label>
                                        <input
                                            type="number"
                                            value={minValue}
                                            onChange={(e) => setMinValue(e.target.value)}
                                            step={step}
                                            inputMode="decimal"
                                            className="w-full px-2 py-2 sm:py-1.5 text-sm bg-background border border-border rounded focus:outline-none focus:ring-1 focus:ring-primary"
                                            placeholder={fromLabel}
                                        />
                                        {zerosRow(setMinValue, minValue)}
                                    </div>
                                    <span className="text-muted-foreground pt-6 self-start text-xs">—</span>
                                    <div className="flex-1">
                                        <label className="text-xs text-muted-foreground mb-1 block">
                                            {toLabel} {suffix && <span className="opacity-70">({suffix.trim()})</span>}
                                        </label>
                                        <input
                                            type="number"
                                            value={maxValue}
                                            onChange={(e) => setMaxValue(e.target.value)}
                                            step={step}
                                            inputMode="decimal"
                                            className="w-full px-2 py-2 sm:py-1.5 text-sm bg-background border border-border rounded focus:outline-none focus:ring-1 focus:ring-primary"
                                            placeholder={toLabel}
                                        />
                                        {zerosRow(setMaxValue, maxValue)}
                                    </div>
                                </div>
                            ) : (
                                <div>
                                    <label className="text-xs text-muted-foreground mb-1 block">
                                        {mode === "gte" ? `≥ ${valueLabel}` : `≤ ${valueLabel}`}
                                        {suffix && <span className="opacity-70 ml-1">({suffix.trim()})</span>}
                                    </label>
                                    <input
                                        type="number"
                                        value={mode === "gte" ? minValue : maxValue}
                                        onChange={(e) => mode === "gte" ? setMinValue(e.target.value) : setMaxValue(e.target.value)}
                                        step={step}
                                        inputMode="decimal"
                                        className="w-full px-2 py-2 sm:py-1.5 text-sm bg-background border border-border rounded focus:outline-none focus:ring-1 focus:ring-primary"
                                        placeholder={valueLabel}
                                        autoFocus
                                    />
                                    {zerosRow(
                                        mode === "gte" ? setMinValue : setMaxValue,
                                        mode === "gte" ? minValue : maxValue
                                    )}
                                </div>
                            )}

                            {/* Action Buttons */}
                            <div className="flex items-center justify-between pt-2 border-t border-border/50">
                                <button
                                    onClick={handleClear}
                                    className="px-3 py-1.5 sm:py-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
                                >
                                    {clearLabel}
                                </button>
                                <button
                                    onClick={handleApply}
                                    className="px-4 py-1.5 sm:py-1 text-xs font-medium bg-primary text-primary-foreground rounded hover:bg-primary/90 transition-colors"
                                >
                                    {applyLabel}
                                </button>
                            </div>
                        </div>
                    </div>
                </>
            )}
        </div>
    );
}
