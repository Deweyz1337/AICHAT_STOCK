import { useNavigate } from 'react-router-dom';
import {
    Dialog,
    DialogContent,
    DialogHeader,
    DialogTitle,
} from '../ui/ui/dialog';
import { useLanguageStore, getCompanyDisplayName, t, type Language } from '../../lib/store/languageStore';
import { useHealthScoreRanking, type IndustryRankingEntry } from '../../lib/hooks/useHealthScore';

interface IndustryRankingDialogProps {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    ticker: string;
    periodType?: 'quarterly' | 'yearly';
    year?: number | null;
    period?: string | null;
}

function localizedIndustry(
    industry: { name: string | null; name_en?: string | null; name_cn?: string | null; name_tw?: string | null } | undefined,
    language: Language,
): string {
    if (!industry) return '';
    if (language === 'en') return industry.name_en || industry.name || '';
    if (language === 'cn') return industry.name_cn || industry.name || '';
    if (language === 'tw') return industry.name_tw || industry.name || '';
    return industry.name || '';
}

export function IndustryRankingDialog({
    open,
    onOpenChange,
    ticker,
    periodType = 'quarterly',
    year = null,
    period = null,
}: IndustryRankingDialogProps) {
    const language = useLanguageStore((state) => state.language);
    const navigate = useNavigate();

    const { data, isLoading } = useHealthScoreRanking({
        ticker,
        periodType,
        year,
        period,
        enabled: open,
    });

    const handleRowClick = (entry: IndustryRankingEntry) => {
        if (entry.is_current) return;
        onOpenChange(false);
        navigate(`/stocks/${entry.ticker}`);
    };

    const industryName = localizedIndustry(data?.industry, language);
    const periodLabel = data?.period
        ? (data.period.period === 'Y' ? `${data.period.year}` : `${data.period.period}/${data.period.year}`)
        : '';

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="max-w-2xl bg-[#0a0a0a] border-[#2a2a2a] text-foreground">
                <DialogHeader>
                    <DialogTitle className="flex items-center gap-2 text-lg font-bold">
                        <span>{t('health.rankingTitle', language)}</span>
                        {industryName && (
                            <span className="rounded border border-border px-1.5 py-0.5 text-xs font-medium text-muted-foreground">
                                {industryName}
                            </span>
                        )}
                        {periodLabel && (
                            <span className="text-xs text-muted-foreground">{periodLabel}</span>
                        )}
                    </DialogTitle>
                </DialogHeader>

                {isLoading ? (
                    <div className="flex items-center justify-center py-12">
                        <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary border-t-transparent" />
                    </div>
                ) : !data || data.ranking.length === 0 ? (
                    <div className="py-8 text-center text-sm text-muted-foreground">
                        {t('health.rankingEmpty', language)}
                    </div>
                ) : (
                    <div className="max-h-[60vh] overflow-y-auto">
                        <table className="w-full text-sm border-collapse">
                            <thead className="sticky top-0 bg-[#111111]">
                                <tr className="border-b border-[#2a2a2a] text-xs text-muted-foreground">
                                    <th className="px-3 py-2 text-left font-semibold w-12">{t('health.rankingRank', language)}</th>
                                    <th className="px-3 py-2 text-left font-semibold w-20">{t('health.rankingTicker', language)}</th>
                                    <th className="px-3 py-2 text-left font-semibold">{t('health.rankingCompany', language)}</th>
                                    <th className="px-3 py-2 text-right font-semibold w-20">{t('health.rankingScore', language)}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {data.ranking.map((entry) => {
                                    const displayName = getCompanyDisplayName(
                                        { name: entry.name, names: entry.names },
                                        language,
                                        entry.ticker,
                                    );
                                    return (
                                        <tr
                                            key={entry.ticker}
                                            onClick={() => handleRowClick(entry)}
                                            className={`border-b border-[#1d1d1d] transition-colors ${
                                                entry.is_current
                                                    ? 'bg-primary/10 font-semibold'
                                                    : 'cursor-pointer hover:bg-[#1a1c1c]'
                                            }`}
                                        >
                                            <td className="px-3 py-2 font-mono tabular-nums">{entry.rank}</td>
                                            <td className="px-3 py-2 font-mono font-semibold text-[#ffb800]">{entry.ticker}</td>
                                            <td className="px-3 py-2 truncate max-w-[280px]">{displayName}</td>
                                            <td className="px-3 py-2 text-right font-mono tabular-nums">
                                                {entry.health_score != null ? entry.health_score.toFixed(2) : '-'}
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                )}
            </DialogContent>
        </Dialog>
    );
}
