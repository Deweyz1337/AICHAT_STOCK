import { useEffect, useMemo, useState } from 'react';
import { X } from 'lucide-react';
import { formatIndicatorLabel, sanitizeParams } from '../../../lib/indicators/manager';
import { INDICATOR_REGISTRY } from '../../../lib/indicators/registry';
import type { IndicatorConfig } from '../../../lib/indicators/types';
import { useLanguageStore, t } from '../../../lib/store/languageStore';

interface IndicatorSettingsDialogProps {
    config: IndicatorConfig | null;
    onClose: () => void;
    onSave: (config: IndicatorConfig) => void;
}

export function IndicatorSettingsDialog({ config, onClose, onSave }: IndicatorSettingsDialogProps) {
    const [params, setParams] = useState<Record<string, number>>({});
    const [color, setColor] = useState('#facc15');
    const language = useLanguageStore((state) => state.language);

    useEffect(() => {
        if (!config) return;
        setParams(config.params);
        setColor(config.color || '#facc15');
    }, [config]);

    const fields = useMemo(() => {
        if (!config) return [];
        return Object.keys(INDICATOR_REGISTRY[config.code].defaultParams);
    }, [config]);

    if (!config) return null;

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 px-4">
            <div className="w-full max-w-md border border-[#2a2a2a] bg-[#111111] p-4 shadow-xl">
                <div className="mb-4 flex items-center justify-between">
                    <div>
                        <div className="text-sm font-bold text-foreground">{t('chart.indicator.settingsTitle', language)}</div>
                        <div className="mt-1 text-xs text-muted-foreground">{formatIndicatorLabel(config)}</div>
                    </div>
                    <button
                        type="button"
                        onClick={onClose}
                        className="grid h-8 w-8 place-items-center text-muted-foreground hover:text-foreground"
                        title={t('chart.indicator.close', language)}
                    >
                        <X className="h-4 w-4" />
                    </button>
                </div>

                <div className="space-y-3">
                    {fields.map((field) => (
                        <label key={field} className="block">
                            <span className="mb-1 block text-xs font-semibold uppercase text-[#d5c4ab]">
                                {t('chart.indicator.param.' + field, language) || field}
                            </span>
                            <input
                                type="number"
                                min="1"
                                step={field === 'stdDev' ? '0.1' : '1'}
                                value={params[field] ?? ''}
                                onChange={(event) => {
                                    const value = Number(event.target.value);
                                    setParams((current) => ({ ...current, [field]: value }));
                                }}
                                className="h-10 w-full border border-[#2a2a2a] bg-[#0a0a0a] px-3 text-sm text-foreground outline-none focus:border-[#ffb800]"
                            />
                        </label>
                    ))}
                    <label className="block">
                        <span className="mb-1 block text-xs font-semibold uppercase text-[#d5c4ab]">{t('chart.indicator.color', language)}</span>
                        <input
                            type="color"
                            value={color}
                            onChange={(event) => setColor(event.target.value)}
                            className="h-10 w-full border border-[#2a2a2a] bg-[#0a0a0a]"
                        />
                    </label>
                </div>

                <div className="mt-5 flex justify-end gap-2">
                    <button
                        type="button"
                        onClick={onClose}
                        className="h-9 border border-[#2a2a2a] px-4 text-xs font-bold text-muted-foreground hover:text-foreground"
                    >
                        {t('chart.indicator.cancel', language)}
                    </button>
                    <button
                        type="button"
                        onClick={() => {
                            onSave({
                                ...config,
                                params: sanitizeParams(config.code, params),
                                color,
                            });
                        }}
                        className="h-9 bg-[#ffb800] px-4 text-xs font-bold text-[#0a0a0a]"
                    >
                        {t('chart.indicator.save', language)}
                    </button>
                </div>
            </div>
        </div>
    );
}
