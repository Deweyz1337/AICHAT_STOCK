import { useEffect, useRef, useState } from "react";
import { Columns3, RotateCcw, X } from "lucide-react";
import { formatTranslation, t, useLanguageStore } from "../../lib/store/languageStore";
import { useIsMobile } from "../../lib/hooks/useIsMobile";

interface PickerColumn {
    id: string;
    label: string;
    visible: boolean;
    frozen?: boolean;
}

interface ColumnPickerDropdownProps {
    columns: PickerColumn[];
    onToggle: (columnId: string) => void;
    onResetDefault: () => void;
    triggerClassName?: string;
}

export function ColumnPickerDropdown({
    columns,
    onToggle,
    onResetDefault,
    triggerClassName,
}: ColumnPickerDropdownProps) {
    const language = useLanguageStore((state) => state.language);
    const isMobile = useIsMobile();
    const [isOpen, setIsOpen] = useState(false);
    const containerRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (!isOpen) return;
        const handleClickOutside = (event: MouseEvent) => {
            if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
                setIsOpen(false);
            }
        };
        const handleKey = (event: KeyboardEvent) => {
            if (event.key === "Escape") setIsOpen(false);
        };
        document.addEventListener("mousedown", handleClickOutside);
        document.addEventListener("keydown", handleKey);
        return () => {
            document.removeEventListener("mousedown", handleClickOutside);
            document.removeEventListener("keydown", handleKey);
        };
    }, [isOpen]);

    const triggerLabel = t("screener.ui.columnsBtn", language);
    const triggerAria = t("screener.ui.columnsBtn.aria", language);
    const titleLabel = t("screener.ui.columnsTitle", language);
    const hintLabel = t("screener.ui.columnsHint", language);
    const resetLabel = t("screener.ui.columnsReset", language);
    const resetAria = t("screener.ui.columnsReset.aria", language);
    const closeAria = t("screener.ui.columnsClose.aria", language);
    const frozenLabel = t("screener.ui.frozen", language);
    const frozenAria = t("screener.ui.frozen.aria", language);

    const visibleCount = columns.filter((c) => c.visible).length;
    const totalCount = columns.length;
    const hasModified = visibleCount !== columns.filter((c) => c.frozen || c.visible).length
        ? false
        : visibleCount !== totalCount;

    const triggerStateClass = hasModified
        ? "bg-[#111111] text-[#ffb800] border-[#ffb800]"
        : "bg-[#111111] text-[#a0a0a0] border-[#2a2a2a] hover:bg-[#1a1c1c] hover:text-foreground";

    const defaultTriggerClass = `h-7 min-w-[88px] px-3 text-xs font-semibold rounded-none border transition-colors inline-flex items-center justify-between gap-2 ${triggerStateClass}`;

    const list = (
        <div className="space-y-0.5 overflow-y-auto" role="menu">
            {columns.map((col) => {
                const itemAria = formatTranslation("screener.ui.columnToggle.aria", language, {
                    column: col.label,
                });
                return (
                    <label
                        key={col.id}
                        className={`flex items-center gap-2 px-2 ${
                            isMobile ? "py-2.5" : "py-1.5"
                        } rounded-none ${
                            col.frozen
                                ? "opacity-60 cursor-not-allowed"
                                : "cursor-pointer hover:bg-[#222222]"
                        }`}
                        role="menuitemcheckbox"
                        aria-checked={col.visible}
                        aria-label={itemAria}
                    >
                        <input
                            type="checkbox"
                            checked={col.visible}
                            disabled={col.frozen}
                            onChange={() => {
                                if (!col.frozen) onToggle(col.id);
                            }}
                            className="w-4 h-4 accent-[#ffb800]"
                        />
                        <span className="text-xs text-[#e2e2e2] flex-1 truncate">{col.label}</span>
                        {col.frozen && (
                            <span
                                className="text-[10px] text-[#a8a8a8] whitespace-nowrap"
                                aria-label={frozenAria}
                            >
                                {frozenLabel}
                            </span>
                        )}
                    </label>
                );
            })}
        </div>
    );

    return (
        <div className="relative" ref={containerRef}>
            <button
                type="button"
                onClick={() => setIsOpen((curr) => !curr)}
                className={triggerClassName ?? defaultTriggerClass}
                aria-label={triggerAria}
                aria-expanded={isOpen}
                aria-haspopup="menu"
                title={triggerLabel}
            >
                <Columns3 className="h-3.5 w-3.5" />
                <span className={isMobile ? "sr-only" : "inline"}>{triggerLabel}</span>
                {!isMobile && (
                    <span className="text-[10px] text-[#a8a8a8] tabular-nums">
                        {visibleCount}/{totalCount}
                    </span>
                )}
            </button>

            {isOpen && isMobile && (
                <>
                    <div
                        className="fixed inset-0 bg-black/60 z-40"
                        onClick={() => setIsOpen(false)}
                        aria-hidden="true"
                    />
                    <div
                        className="fixed inset-x-0 bottom-0 z-50 bg-[#141414] border-t border-[#2a2a2a] shadow-xl p-4 max-h-[70vh] flex flex-col"
                        role="dialog"
                        aria-label={titleLabel}
                    >
                        <div className="w-12 h-1 bg-[#2a2a2a] rounded-full mx-auto mb-3" />
                        <div className="flex items-center justify-between mb-2">
                            <div>
                                <div className="text-sm font-semibold text-[#e2e2e2]">{titleLabel}</div>
                                <div className="text-[11px] text-[#a8a8a8] mt-0.5">{hintLabel}</div>
                            </div>
                            <button
                                type="button"
                                onClick={() => setIsOpen(false)}
                                className="p-1 text-[#a8a8a8] hover:text-[#e2e2e2]"
                                aria-label={closeAria}
                            >
                                <X className="h-4 w-4" />
                            </button>
                        </div>
                        <div className="flex-1 overflow-y-auto -mx-1 px-1">{list}</div>
                        <button
                            type="button"
                            onClick={() => {
                                onResetDefault();
                                setIsOpen(false);
                            }}
                            className="mt-3 inline-flex items-center justify-center gap-1.5 h-9 text-xs text-[#a8a8a8] hover:text-[#f4ead3] border-t border-[#2a2a2a] pt-3"
                            aria-label={resetAria}
                        >
                            <RotateCcw className="h-3.5 w-3.5" />
                            {resetLabel}
                        </button>
                    </div>
                </>
            )}

            {isOpen && !isMobile && (
                <div
                    className="absolute right-0 top-full mt-1 w-[260px] z-50 bg-[#141414] border border-[#2a2a2a] shadow-xl p-2 max-h-[420px] flex flex-col"
                    role="dialog"
                    aria-label={titleLabel}
                >
                    <div className="px-2 pt-1 pb-2 border-b border-[#2a2a2a]">
                        <div className="text-xs font-semibold text-[#e2e2e2]">{titleLabel}</div>
                        <div className="text-[10px] text-[#a8a8a8] mt-0.5">{hintLabel}</div>
                    </div>
                    <div className="flex-1 overflow-y-auto py-1">{list}</div>
                    <button
                        type="button"
                        onClick={() => {
                            onResetDefault();
                            setIsOpen(false);
                        }}
                        className="mt-1 inline-flex items-center justify-center gap-1.5 h-7 text-[11px] text-[#a8a8a8] hover:text-[#f4ead3] border-t border-[#2a2a2a]"
                        aria-label={resetAria}
                    >
                        <RotateCcw className="h-3 w-3" />
                        {resetLabel}
                    </button>
                </div>
            )}
        </div>
    );
}
