import { ChevronDown, Eye, EyeOff, Settings, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { formatIndicatorLabel } from '../../../lib/indicators/manager';
import type { IndicatorConfig } from '../../../lib/indicators/types';
import { useLanguageStore, t } from '../../../lib/store/languageStore';

interface IndicatorLegendProps {
    configs: IndicatorConfig[];
    onToggle: (id: string) => void;
    onEdit: (config: IndicatorConfig) => void;
    onRemove: (id: string) => void;
    variant?: 'chips' | 'text-overlay';
}

export function IndicatorLegend({ configs, onToggle, onEdit, onRemove, variant = 'chips' }: IndicatorLegendProps) {
    const [expanded, setExpanded] = useState(false);
    const language = useLanguageStore((state) => state.language);

    if (configs.length === 0) return null;

    if (variant === 'text-overlay') {
        const visibleConfigs = expanded ? configs : [];
        return (
            <div className="absolute left-3 top-3 z-20 max-w-[260px] select-none text-xs text-[#d8d8d8]">
                <button
                    type="button"
                    onClick={() => setExpanded((current) => !current)}
                    className="mb-1 flex items-center gap-1 text-left font-semibold text-[#f1f1f1] hover:text-[#ffb800]"
                    title={expanded ? t('chart.indicator.collapse', language) : t('chart.indicator.openManager', language)}
                >
                    <ChevronDown className={`h-3.5 w-3.5 transition-transform ${expanded ? 'rotate-180' : ''}`} />
                    <span>{t('chart.indicator.title', language)} ({configs.length})</span>
                </button>
                <div className="space-y-0.5">
                    {visibleConfigs.map((config) => (
                        <div key={config.id} className="flex items-center gap-1.5 leading-5">
                            <span className="h-2 w-2 rounded-full" style={{ backgroundColor: config.color }} />
                            <span className={config.enabled ? 'text-[#d8d8d8]' : 'text-[#737373] line-through'}>
                                {formatIndicatorLabel(config)}
                            </span>
                            {expanded && (
                                <>
                                    <button type="button" onClick={() => onToggle(config.id)} className="text-[#8f8f8f] hover:text-[#f1f1f1]" title={config.enabled ? t('chart.indicator.hide', language) : t('chart.indicator.show', language)}>
                                        {config.enabled ? <Eye className="h-3 w-3" /> : <EyeOff className="h-3 w-3" />}
                                    </button>
                                    <button type="button" onClick={() => onEdit(config)} className="text-[#8f8f8f] hover:text-[#f1f1f1]" title={t('chart.indicator.settings', language)}>
                                        <Settings className="h-3 w-3" />
                                    </button>
                                    <button type="button" onClick={() => onRemove(config.id)} className="text-[#8f8f8f] hover:text-red-400" title={t('chart.indicator.remove', language)}>
                                        <Trash2 className="h-3 w-3" />
                                    </button>
                                </>
                            )}
                        </div>
                    ))}
                </div>
            </div>
        );
    }

    return (
        <div className="flex flex-wrap items-center gap-2">
            {configs.map((config) => (
                <div
                    key={config.id}
                    className="inline-flex h-8 items-center gap-1 border border-[#2a2a2a] bg-[#141414] px-2 text-xs text-[#d5c4ab]"
                >
                    <span className="h-2.5 w-2.5" style={{ backgroundColor: config.color }} />
                    <span className={config.enabled ? 'text-foreground' : 'text-muted-foreground line-through'}>
                        {formatIndicatorLabel(config)}
                    </span>
                    <button
                        type="button"
                        onClick={() => onToggle(config.id)}
                        className="grid h-6 w-6 place-items-center text-muted-foreground hover:text-foreground"
                        title={config.enabled ? t('chart.indicator.hide', language) : t('chart.indicator.show', language)}
                    >
                        {config.enabled ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
                    </button>
                    <button
                        type="button"
                        onClick={() => onEdit(config)}
                        className="grid h-6 w-6 place-items-center text-muted-foreground hover:text-foreground"
                        title={t('chart.indicator.settings', language)}
                    >
                        <Settings className="h-3.5 w-3.5" />
                    </button>
                    <button
                        type="button"
                        onClick={() => onRemove(config.id)}
                        className="grid h-6 w-6 place-items-center text-muted-foreground hover:text-red-400"
                        title={t('chart.indicator.remove', language)}
                    >
                        <Trash2 className="h-3.5 w-3.5" />
                    </button>
                </div>
            ))}
        </div>
    );
}
