import type { CompanyTimelinePoint, CompanyTimelineYearGroup } from '../../../lib/companyTimeline/types';
import { formatTranslation, t, useLanguageStore } from '../../../lib/store/languageStore';

interface CompanyTimelineProps {
    groups: CompanyTimelineYearGroup[];
    isLoading: boolean;
    error: string | null;
    emptyTitle: string;
    emptyDescription: string;
}

function TimelinePointCard({ point }: { point: CompanyTimelinePoint }) {
    const language = useLanguageStore((state) => state.language);
    const title = point.titleKey
        ? formatTranslation(point.titleKey, language, point.titleValues || {})
        : point.title;

    return (
        <article
            data-company-timeline-card
            className="border border-[#2a2a2a] bg-[#111111] p-3 md:grid md:grid-cols-[112px_minmax(0,1fr)] md:gap-3 md:border-0 md:border-b md:bg-transparent md:px-0 md:py-3 md:last:border-b-0"
        >
            <div className="mb-2 font-mono text-xs font-bold text-[#d5c4ab] md:mb-0">{point.date}</div>
            <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                    <span
                        className="h-2.5 w-2.5 shrink-0 rounded-full"
                        style={{ backgroundColor: point.color }}
                    />
                    <span className="min-w-0 flex-1 basis-[calc(100%-1.5rem)] text-sm font-bold leading-snug text-[#f1f1f1] md:basis-auto md:truncate">
                        {title}
                    </span>
                    <span className="border border-[#333] px-1.5 py-0.5 font-mono text-[10px] uppercase text-[#c9c9c9]">
                        {point.eventType}
                    </span>
                    {point.isPriceAdjusting && (
                        <span className="border border-[#7c2d12] bg-[#2a1608] px-1.5 py-0.5 text-[10px] font-bold text-[#ffb800]">
                            {t('company.timeline.priceAdjusting', language)}
                        </span>
                    )}
                    {point.amountLabel && <span className="font-mono text-xs text-[#e2e2e2]">{point.amountLabel}</span>}
                    {point.yieldLabel && <span className="font-mono text-xs font-bold text-[#00c087]">{point.yieldLabel}</span>}
                </div>
                {point.details.length > 0 && (
                    <dl className="mt-3 grid grid-cols-1 gap-1.5 text-xs sm:grid-cols-2 md:mt-2 md:gap-x-4 md:gap-y-1">
                        {point.details.map((item) => {
                            const value = item.valueKey ? t(item.valueKey, language) : item.value;
                            return (
                                <div
                                    key={`${point.id}-${item.labelKey}`}
                                    className="grid grid-cols-[minmax(88px,0.9fr)_minmax(0,1fr)] gap-3 border-b border-[#202020] py-1.5 md:flex md:justify-between md:py-1"
                                >
                                    <dt className="text-[#8f8f8f]">{t(item.labelKey, language)}</dt>
                                    <dd className="min-w-0 text-right font-mono text-[#d8d8d8] break-words md:max-w-[220px] md:truncate" title={value}>
                                        {value}
                                    </dd>
                                </div>
                            );
                        })}
                    </dl>
                )}
            </div>
        </article>
    );
}

function TimelineYearGroup({ group }: { group: CompanyTimelineYearGroup }) {
    return (
        <section className="space-y-2 md:grid md:grid-cols-[72px_minmax(0,1fr)] md:gap-4 md:space-y-0">
            <div className="font-mono text-lg font-bold text-[#ffb800] md:pt-3">{group.year}</div>
            <div className="relative md:border-l md:border-[#3a3a3a] md:pl-4">
                <div className="absolute left-[-5px] top-4 hidden h-2.5 w-2.5 rounded-full bg-[#ffb800] md:block" />
                <div className="grid gap-2 md:block md:border md:border-[#2a2a2a] md:bg-[#111111] md:px-3">
                    {group.points.map((point) => (
                        <TimelinePointCard key={point.id} point={point} />
                    ))}
                </div>
            </div>
        </section>
    );
}

export function CompanyTimeline({ groups, isLoading, error, emptyTitle, emptyDescription }: CompanyTimelineProps) {
    const language = useLanguageStore((state) => state.language);

    if (isLoading) {
        return (
            <div className="flex min-h-[280px] items-center justify-center text-sm text-[#d5c4ab]">
                {t('company.timeline.loading', language)}
            </div>
        );
    }

    if (error) {
        return (
            <div className="border border-[#4a1f1f] bg-[#1a0d0d] p-4 text-sm text-[#ff6b6b]">
                {t('company.timeline.errorPrefix', language)}: {error}
            </div>
        );
    }

    if (groups.length === 0) {
        return (
            <div className="border border-[#2a2a2a] bg-[#111111] p-8 text-center">
                <div className="text-base font-bold text-[#f1f1f1]">{emptyTitle}</div>
                <p className="mt-2 text-sm text-[#8f8f8f]">{emptyDescription}</p>
            </div>
        );
    }

    return (
        <div data-company-timeline className="space-y-6">
            {groups.map((group) => (
                <TimelineYearGroup key={group.year} group={group} />
            ))}
        </div>
    );
}
