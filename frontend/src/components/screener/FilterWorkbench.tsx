import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Slider } from "../ui/ui/slider";
import type { RangeFilter } from "../../lib/store/filterStore";
import { useLanguageStore, getLanguageLocale, t } from "../../lib/store/languageStore";

export const formatNumber = (value: number, locale = "vi-VN") =>
    new Intl.NumberFormat(locale).format(value);

export const useFilterLocale = () => {
    const language = useLanguageStore(state => state.language);
    return getLanguageLocale(language);
};

export const parseNumber = (text: string) => {
    const compact = text.trim().replace(/\s+/g, "");
    const numeric = compact.replace(/[^\d.,-]/g, "");
    if (!numeric) return 0;

    const lastComma = numeric.lastIndexOf(",");
    const lastDot = numeric.lastIndexOf(".");
    let normalized = numeric;

    if (lastComma >= 0 && lastDot >= 0) {
        const decimalSeparator = lastComma > lastDot ? "," : ".";
        const thousandsSeparator = decimalSeparator === "," ? "." : ",";
        normalized = numeric
            .replace(new RegExp(`\\${thousandsSeparator}`, "g"), "")
            .replace(decimalSeparator, ".");
    } else if (/^-?\d{1,3}([.,]\d{3})+$/.test(numeric)) {
        normalized = numeric.replace(/[.,]/g, "");
    } else if (lastComma >= 0) {
        normalized = numeric.replace(",", ".");
    }

    const parsed = Number(normalized);
    return Number.isFinite(parsed) ? parsed : 0;
};

export function hasRange(filter?: RangeFilter) {
    return filter?.min !== undefined || filter?.max !== undefined;
}

export function rangeValue(filter: RangeFilter | undefined, min: number, max: number): [number, number] {
    return [filter?.min ?? min, filter?.max ?? max];
}

export function rangeToFilter(value: [number, number], min: number, max: number): RangeFilter | undefined {
    return value[0] === min && value[1] === max
        ? undefined
        : { min: value[0] > min ? value[0] : undefined, max: value[1] < max ? value[1] : undefined };
}

type FilterMode = "between" | "gte" | "lte";
type EditingField = "min" | "max" | "single" | null;

/** Derive mode from a RangeFilter value */
function deriveMode(value?: RangeFilter): FilterMode {
    if (value?.min !== undefined && value?.max !== undefined) return "between";
    if (value?.min !== undefined) return "gte";
    if (value?.max !== undefined) return "lte";
    return "between";
}

interface RangeRowProps {
    label: string;
    min: number;
    max: number;
    step: number;
    value?: RangeFilter;
    onChange: (value: RangeFilter | undefined) => void;
    format?: (value: number) => string;
    parse?: (value: string) => number;
    unit?: string;
    extra?: ReactNode;
}

export function WorkbenchRangeRow({
    label,
    min,
    max,
    step,
    value,
    onChange,
    format = (input) => String(input),
    parse = Number,
    unit,
    extra,
}: RangeRowProps) {
    const language = useLanguageStore(state => state.language);
    const checked = hasRange(value);
    const current = rangeValue(value, min, max);
    const [currentMin, currentMax] = current;
    const [draftValue, setDraftValue] = useState<[number, number]>(current);
    const [mode, setMode] = useState<FilterMode>(() => deriveMode(value));
    const [editingField, setEditingField] = useState<EditingField>(null);
    const [editingText, setEditingText] = useState("");

    useEffect(() => {
        setDraftValue([currentMin, currentMax]);
    }, [currentMin, currentMax]);

    // Sync mode when external value changes
    useEffect(() => {
        setMode(deriveMode(value));
    }, [value]);

    const commitRange = (next: [number, number]) => onChange(rangeToFilter(next, min, max));

    const showInputValue = (field: Exclude<EditingField, null>, input: number) =>
        editingField === field ? editingText : format(input);

    const startEditing = (field: Exclude<EditingField, null>, text: string) => {
        setEditingField(field);
        setEditingText(text);
    };

    const stopEditing = () => {
        setEditingField(null);
        setEditingText("");
    };

    const commitSingle = useCallback((singleMode: "gte" | "lte", text: string) => {
        const parsed = parse(text);
        if (!Number.isFinite(parsed)) return;
        const clamped = Math.min(max, Math.max(min, parsed));
        if (singleMode === "gte") {
            setDraftValue([clamped, draftValue[1]]);
            onChange(clamped > min ? { min: clamped } : undefined);
        } else {
            setDraftValue([draftValue[0], clamped]);
            onChange(clamped < max ? { max: clamped } : undefined);
        }
    }, [parse, min, max, draftValue, onChange]);

    const setSide = (side: "min" | "max", text: string) => {
        const parsed = parse(text);
        if (!Number.isFinite(parsed)) return;
        const clamped = Math.min(max, Math.max(min, parsed));
        const next: [number, number] = side === "min"
            ? [clamped, Math.max(clamped, draftValue[1])]
            : [draftValue[0], Math.max(clamped, draftValue[0])];
        setDraftValue(next);
        commitRange(next);
    };

    const handleModeChange = (newMode: FilterMode) => {
        stopEditing();
        setMode(newMode);
        if (!checked) return;
        // Re-emit the filter value in the new mode shape
        if (newMode === "gte") {
            const v = value?.min ?? draftValue[0];
            onChange(v > min ? { min: v } : { min });
        } else if (newMode === "lte") {
            const v = value?.max ?? draftValue[1];
            onChange(v < max ? { max: v } : { max });
        } else {
            // "between" — restore both sides
            onChange({
                min: draftValue[0] > min ? draftValue[0] : undefined,
                max: draftValue[1] < max ? draftValue[1] : undefined,
            } as RangeFilter | undefined);
        }
    };


    const modeSelect = (
        <select
            value={mode}
            onChange={(e) => handleModeChange(e.target.value as FilterMode)}
            disabled={!checked}
            className="w-full rounded border border-grid-line bg-[#141616] px-2 py-1.5 text-[12px] text-on-surface outline-none disabled:opacity-45 focus:border-[#ffb800]"
            aria-label={`${label} filter mode`}
        >
            <option value="between">{t("filter.mode.between", language) || "Khoảng"}</option>
            <option value="gte">{t("filter.mode.gte", language) || "≥ Hơn"}</option>
            <option value="lte">{t("filter.mode.lte", language) || "≤ Dưới"}</option>
        </select>
    );

    // ── "between" mode: dual slider + two inputs ─────────────────────
    if (mode === "between") {
        return (
            <div className="grid min-h-[48px] grid-cols-[24px_minmax(130px,180px)_72px_minmax(0,100px)_88px_minmax(180px,1fr)_88px] items-center gap-3 border-b border-grid-line/70 px-3 py-2 last:border-b-0 max-lg:grid-cols-[24px_minmax(100px,1fr)_72px_88px_88px] max-lg:gap-2">
                <input
                    type="checkbox"
                    checked={checked}
                    onChange={(event) => {
                        stopEditing();
                        const next: [number, number] = event.target.checked ? [min, max] : rangeValue(undefined, min, max);
                        setDraftValue(next);
                        onChange(event.target.checked ? { min, max } : undefined);
                    }}
                    className="h-4 w-4 accent-[#ffb800]"
                    aria-label={label}
                />
                <div className="min-w-0">
                    <div className="truncate text-[12px] font-semibold text-on-surface">{label}</div>
                    {unit && <div className="text-[10px] text-on-surface-variant">{unit}</div>}
                </div>
                {modeSelect}
                <div className="max-lg:col-span-2 max-lg:col-start-2">{extra}</div>
                <input
                    value={showInputValue("min", draftValue[0])}
                    onFocus={(event) => startEditing("min", event.currentTarget.value)}
                    onBlur={stopEditing}
                    onChange={(event) => {
                        startEditing("min", event.target.value);
                        setSide("min", event.target.value);
                    }}
                    disabled={!checked}
                    className="rounded border border-grid-line bg-[#111313] px-2 py-1.5 text-right text-[12px] font-mono text-on-surface outline-none disabled:opacity-45 focus:border-[#ffb800]"
                />
                <Slider
                    min={min}
                    max={max}
                    step={step}
                    value={draftValue}
                    disabled={!checked}
                    onValueChange={(next) => {
                        if (next.length >= 2) setDraftValue([next[0], next[1]]);
                    }}
                    onValueCommit={(next) => {
                        if (next.length >= 2) commitRange([next[0], next[1]]);
                    }}
                    className="max-lg:col-span-2 max-lg:col-start-4 [&_[data-slot=slider-track]]:h-1 [&_[data-slot=slider-track]]:bg-[#5d5d5d] [&_[data-slot=slider-range]]:bg-[#ffb800] [&_[data-slot=slider-thumb]]:h-3.5 [&_[data-slot=slider-thumb]]:w-3.5 [&_[data-slot=slider-thumb]]:border-[#f4f4f4] [&_[data-slot=slider-thumb]]:bg-[#f4f4f4]"
                />
                <input
                    value={showInputValue("max", draftValue[1])}
                    onFocus={(event) => startEditing("max", event.currentTarget.value)}
                    onBlur={stopEditing}
                    onChange={(event) => {
                        startEditing("max", event.target.value);
                        setSide("max", event.target.value);
                    }}
                    disabled={!checked}
                    className="rounded border border-grid-line bg-[#111313] px-2 py-1.5 text-right text-[12px] font-mono text-on-surface outline-none disabled:opacity-45 focus:border-[#ffb800]"
                />
            </div>
        );
    }

    // ── "gte" or "lte" mode: single input, no slider ─────────────────
    const singleValue = mode === "gte" ? draftValue[0] : draftValue[1];
    const singleLabel = mode === "gte"
        ? `≥ ${t("filter.value", language) || "Giá trị"}`
        : `≤ ${t("filter.value", language) || "Giá trị"}`;

    return (
        <div className="grid min-h-[48px] grid-cols-[24px_minmax(130px,180px)_72px_minmax(0,100px)_1fr] items-center gap-3 border-b border-grid-line/70 px-3 py-2 last:border-b-0 max-lg:grid-cols-[24px_minmax(100px,1fr)_72px_1fr] max-lg:gap-2">
            <input
                type="checkbox"
                checked={checked}
                onChange={(event) => {
                    stopEditing();
                    if (event.target.checked) {
                        if (mode === "gte") {
                            onChange({ min });
                        } else {
                            onChange({ max });
                        }
                    } else {
                        setDraftValue(rangeValue(undefined, min, max));
                        onChange(undefined);
                    }
                }}
                className="h-4 w-4 accent-[#ffb800]"
                aria-label={label}
            />
            <div className="min-w-0">
                <div className="truncate text-[12px] font-semibold text-on-surface">{label}</div>
                {unit && <div className="text-[10px] text-on-surface-variant">{unit}</div>}
            </div>
            {modeSelect}
            <div className="max-lg:col-span-1 max-lg:col-start-2">{extra}</div>
            <div className="flex items-center gap-2">
                <span className="shrink-0 text-[11px] font-semibold text-[#ffb800]">
                    {mode === "gte" ? "≥" : "≤"}
                </span>
                <input
                    value={showInputValue("single", singleValue)}
                    onFocus={(event) => startEditing("single", event.currentTarget.value)}
                    onBlur={stopEditing}
                    onChange={(event) => {
                        startEditing("single", event.target.value);
                        commitSingle(mode as "gte" | "lte", event.target.value);
                    }}
                    disabled={!checked}
                    placeholder={singleLabel}
                    className="w-full max-w-[180px] rounded border border-grid-line bg-[#111313] px-2 py-1.5 text-right text-[12px] font-mono text-on-surface outline-none disabled:opacity-45 focus:border-[#ffb800]"
                />
            </div>
        </div>
    );
}

interface NumberPairProps {
    label: string;
    value?: RangeFilter;
    onChange: (value: RangeFilter | undefined) => void;
    suffix?: string;
}

export function CompactNumberPair({ label, value, onChange, suffix }: NumberPairProps) {
    const update = (key: "min" | "max", text: string) => {
        if (text.trim() === "") {
            const next = { ...value, [key]: undefined };
            onChange(next.min === undefined && next.max === undefined ? undefined : next);
            return;
        }
        const parsed = Number(text);
        if (!Number.isFinite(parsed)) return;
        onChange({ ...value, [key]: parsed });
    };

    return (
        <label className="block rounded border border-grid-line/80 bg-[#111313] p-2">
            <span className="block truncate text-[11px] font-semibold text-[#d5c4ab]">{label}</span>
            <div className={`mt-1 grid items-center gap-1.5 ${suffix ? "grid-cols-[1fr_auto_1fr_auto]" : "grid-cols-[1fr_auto_1fr]"}`}>
                <input
                    value={value?.min ?? ""}
                    onChange={(event) => update("min", event.target.value)}
                    className="min-w-0 rounded border border-grid-line bg-[#070909] px-2 py-1 text-[11px] font-mono text-on-surface outline-none focus:border-[#ffb800]"
                    inputMode="decimal"
                    aria-label={`${label} min`}
                />
                <span className="text-[10px] text-on-surface-variant">-</span>
                <input
                    value={value?.max ?? ""}
                    onChange={(event) => update("max", event.target.value)}
                    className="min-w-0 rounded border border-grid-line bg-[#070909] px-2 py-1 text-[11px] font-mono text-on-surface outline-none focus:border-[#ffb800]"
                    inputMode="decimal"
                    aria-label={`${label} max`}
                />
                {suffix && <span className="text-[10px] text-on-surface-variant">{suffix}</span>}
            </div>
        </label>
    );
}

export function WorkbenchShell({ children }: { children: ReactNode }) {
    return (
        <div className="border-b border-grid-line bg-[#111111] p-3">
            <div className="overflow-hidden rounded border border-grid-line bg-[#0b0d0d]">
                {children}
            </div>
        </div>
    );
}
