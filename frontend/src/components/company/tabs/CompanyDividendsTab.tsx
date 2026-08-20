import { useMemo } from 'react';
import { buildDividendSummary, dividendRowsToTimelinePoints, groupTimelinePointsByYear } from '../../../lib/companyTimeline/adapter';
import { useDividendHistory } from '../../../lib/hooks/useDividendHistory';
import { CompanyTimeline } from '../timeline/CompanyTimeline';
import { useLanguageStore, t } from '../../../lib/store/languageStore';

interface CompanyDividendsTabProps {
    ticker: string;
    locale: string;
}

function formatVnd(value: number | null, locale: string) {
    if (value === null || !Number.isFinite(value)) return '-';
    return `${value.toLocaleString(locale, { maximumFractionDigits: 0 })} đ`;
}

function formatPercent(value: number | null) {
    if (value === null || !Number.isFinite(value)) return '-';
    return `${(value * 100).toFixed(2)}%`;
}

export function CompanyDividendsTab({ ticker, locale }: CompanyDividendsTabProps) {
    const { dividends, isLoading, error } = useDividendHistory(ticker, { enabled: Boolean(ticker), limit: 200 });
    const summary = useMemo(() => buildDividendSummary(dividends), [dividends]);
    const timelineGroups = useMemo(() => {
        return groupTimelinePointsByYear(dividendRowsToTimelinePoints(dividends));
    }, [dividends]);
    const language = useLanguageStore((state) => state.language);

    return (
        <div className="space-y-5">
            <div className="grid grid-cols-2 gap-2 sm:gap-3 xl:grid-cols-4">
                <div className="border border-[#2a2a2a] bg-[#111111] p-3 sm:p-4">
                    <div className="text-xs font-bold uppercase text-[#8f8f8f]">{t('company.dividends.totalCash', language)}</div>
                    <div className="mt-2 font-mono text-sm font-bold text-[#f1f1f1] sm:text-lg">{formatVnd(summary.totalCashVnd, locale)}</div>
                </div>
                <div className="border border-[#2a2a2a] bg-[#111111] p-3 sm:p-4">
                    <div className="text-xs font-bold uppercase text-[#8f8f8f]">{t('company.dividends.latestYield', language)}</div>
                    <div className="mt-2 font-mono text-sm font-bold text-[#00c087] sm:text-lg">{formatPercent(summary.latestYieldPct)}</div>
                </div>
                <div className="border border-[#2a2a2a] bg-[#111111] p-3 sm:p-4">
                    <div className="text-xs font-bold uppercase text-[#8f8f8f]">{t('company.dividends.latestDividend', language)}</div>
                    <div className="mt-2 font-mono text-sm font-bold text-[#f1f1f1] sm:text-lg">{formatVnd(summary.latestCashVnd, locale)}</div>
                </div>
                <div className="border border-[#2a2a2a] bg-[#111111] p-3 sm:p-4">
                    <div className="text-xs font-bold uppercase text-[#8f8f8f]">{t('company.dividends.latestExrightDate', language)}</div>
                    <div className="mt-2 font-mono text-sm font-bold text-[#f1f1f1] sm:text-lg">{summary.latestExrightDate || '-'}</div>
                </div>
            </div>

            <CompanyTimeline
                groups={timelineGroups}
                isLoading={isLoading}
                error={error}
                emptyTitle={t('company.dividends.emptyTitle', language)}
                emptyDescription={t('company.dividends.emptyDescription', language)}
            />
        </div>
    );
}
