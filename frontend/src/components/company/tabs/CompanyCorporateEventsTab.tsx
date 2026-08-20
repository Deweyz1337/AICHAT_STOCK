import { useMemo, useState } from 'react';
import { eventRowsToTimelinePoints, groupTimelinePointsByYear } from '../../../lib/companyTimeline/adapter';
import { useCompanyEvents } from '../../../lib/hooks/useCompanyEvents';
import { CompanyTimeline } from '../timeline/CompanyTimeline';
import { useLanguageStore, t } from '../../../lib/store/languageStore';

interface CompanyCorporateEventsTabProps {
    ticker: string;
}

const EVENT_FILTERS = [
    { labelKey: 'company.events.filter.all', types: [] as string[], priceAdjusting: null as boolean | null },
    { labelKey: 'company.events.filter.priceAdjusting', types: [] as string[], priceAdjusting: true },
    { labelKey: 'company.events.filter.dividendIssuance', types: ['cash_dividend', 'stock_dividend', 'bonus_issue', 'rights_issue'], priceAdjusting: null },
    { labelKey: 'company.events.filter.meetings', types: ['agm', 'egm'], priceAdjusting: null },
];

export function CompanyCorporateEventsTab({ ticker }: CompanyCorporateEventsTabProps) {
    const [activeFilter, setActiveFilter] = useState(0);
    const filter = EVENT_FILTERS[activeFilter];
    const language = useLanguageStore((state) => state.language);
    const { events, isLoading, error } = useCompanyEvents(ticker, {
        enabled: Boolean(ticker),
        limit: 200,
        types: filter.types,
        priceAdjusting: filter.priceAdjusting,
        language,
    });
    const timelinePoints = useMemo(() => eventRowsToTimelinePoints(events, language), [events, language]);
    const timelineGroups = useMemo(() => groupTimelinePointsByYear(timelinePoints), [timelinePoints]);
    const priceAdjustingCount = timelinePoints.filter((point) => point.isPriceAdjusting).length;

    return (
        <div className="space-y-5">
            <div className="space-y-3 md:flex md:flex-wrap md:items-center md:gap-2 md:space-y-0">
                <div className="-mx-3 flex gap-2 overflow-x-auto px-3 pb-1 md:mx-0 md:flex-wrap md:overflow-visible md:px-0 md:pb-0">
                    {EVENT_FILTERS.map((item, index) => (
                        <button
                            key={item.labelKey}
                            type="button"
                            onClick={() => setActiveFilter(index)}
                            className={`min-h-9 shrink-0 border px-3 py-1.5 text-xs font-bold ${
                                activeFilter === index
                                    ? 'border-[#ffb800] bg-[#ffb800] text-[#0a0a0a]'
                                    : 'border-[#2a2a2a] bg-[#111111] text-[#d8d8d8] hover:bg-[#1a1c1c]'
                            }`}
                        >
                            {t(item.labelKey, language)}
                        </button>
                    ))}
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs md:ml-auto">
                    <div className="border border-[#2a2a2a] bg-[#111111] px-3 py-1.5">
                        <span className="text-[#8f8f8f]">{t('company.events.totalEvents', language)}: </span>
                        <span className="font-mono font-bold text-[#f1f1f1]">{timelinePoints.length}</span>
                    </div>
                    <div className="border border-[#2a2a2a] bg-[#111111] px-3 py-1.5">
                        <span className="text-[#8f8f8f]">{t('company.events.priceAdjustingCount', language)}: </span>
                        <span className="font-mono font-bold text-[#ffb800]">{priceAdjustingCount}</span>
                    </div>
                </div>
            </div>

            <CompanyTimeline
                groups={timelineGroups}
                isLoading={isLoading}
                error={error}
                emptyTitle={t('company.events.emptyTitle', language)}
                emptyDescription={t('company.events.emptyDescription', language)}
            />
        </div>
    );
}
