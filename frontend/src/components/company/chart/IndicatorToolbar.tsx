import { ChevronDown, Plus } from 'lucide-react';
import { useState } from 'react';
import { INDICATOR_CODES, INDICATOR_REGISTRY } from '../../../lib/indicators/registry';
import type { IndicatorCode } from '../../../lib/indicators/types';
import { useLanguageStore, t, formatTranslation } from '../../../lib/store/languageStore';

interface IndicatorToolbarProps {
    getDisabledReason?: (code: IndicatorCode) => string | undefined;
    onAdd: (code: IndicatorCode) => void;
}

export function IndicatorToolbar({ getDisabledReason, onAdd }: IndicatorToolbarProps) {
    const [open, setOpen] = useState(false);
    const language = useLanguageStore((state) => state.language);
    const getIndicatorName = (code: IndicatorCode) => t(INDICATOR_REGISTRY[code].labelKey, language) || INDICATOR_REGISTRY[code].label;

    const firstDisabledReason = INDICATOR_CODES
        .map((code) => getDisabledReason?.(code))
        .find((reason): reason is string => Boolean(reason));

    return (
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div className="relative">
                <button
                    type="button"
                    onClick={() => setOpen((current) => !current)}
                    className="inline-flex h-9 items-center gap-2 border border-[#2a2a2a] bg-[#141414] px-3 text-xs font-semibold text-[#d5c4ab] hover:bg-[#1a1c1c] hover:text-[#f1f1f1]"
                    aria-expanded={open}
                >
                    <Plus className="h-4 w-4" />
                    {t('chart.indicator.button', language)}
                    <ChevronDown className={`h-3.5 w-3.5 transition-transform ${open ? 'rotate-180' : ''}`} />
                </button>

                {open && (
                    <div className="absolute left-0 top-10 z-50 min-w-[240px] border border-[#2a2a2a] bg-[#1f1f1f] py-1 shadow-xl">
                        {INDICATOR_CODES.map((code) => {
                            const disabledReason = getDisabledReason?.(code);
                            const name = getIndicatorName(code);
                            return (
                                <button
                                    key={code}
                                    type="button"
                                    onClick={() => {
                                        if (disabledReason) return;
                                        onAdd(code);
                                        setOpen(false);
                                    }}
                                    disabled={Boolean(disabledReason)}
                                    className="flex h-8 w-full items-center justify-between gap-3 px-3 text-left text-xs text-[#f1f1f1] hover:bg-[#2a2a2a] disabled:cursor-not-allowed disabled:text-[#737373]"
                                    title={disabledReason || formatTranslation('chart.indicator.addTitle', language, { name })}
                                >
                                    <span className="font-mono font-bold">{code}</span>
                                    <span className="truncate text-[#bdbdbd]">{name}</span>
                                </button>
                            );
                        })}
                    </div>
                )}
            </div>

            {firstDisabledReason && (
                <div className="text-xs text-amber-300">
                    {firstDisabledReason}
                </div>
            )}
        </div>
    );
}
