import { useQuery } from '@tanstack/react-query';
import { buildApiUrl } from '../api/base';
import type { HealthScoreData } from '../../components/company/HealthScoreCard';

interface UseHealthScoreOptions {
    ticker: string;
    periodType?: 'quarterly' | 'yearly';
    year?: number | null;
    period?: string | null;
    enabled?: boolean;
}

interface AvailablePeriod {
    year: number;
    period: string;
}

interface UseHealthScoreResult {
    data: HealthScoreData | null;
    isLoading: boolean;
    error: string | null;
    availablePeriods: AvailablePeriod[];
    periodsLoading: boolean;
    refetch: () => void;
}

async function fetchHealthScore(
    ticker: string,
    periodType: string,
    year: number | null,
    period: string | null,
): Promise<HealthScoreData | null> {
    const params = new URLSearchParams({ period_type: periodType });
    if (year) params.set('year', String(year));
    if (period && periodType === 'quarterly') params.set('period', period);

    const res = await fetch(buildApiUrl(`/companies/${ticker}/health-score/?${params.toString()}`));
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
}

async function fetchPeriods(ticker: string, periodType: string): Promise<AvailablePeriod[]> {
    const params = new URLSearchParams({ period_type: periodType });
    const res = await fetch(buildApiUrl(`/companies/${ticker}/health-score-periods/?${params.toString()}`));
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
}

export function useHealthScore(options: UseHealthScoreOptions): UseHealthScoreResult {
    const {
        ticker,
        periodType = 'quarterly',
        year = null,
        period = null,
        enabled = true,
    } = options;

    const periodsQuery = useQuery({
        queryKey: ['health-score-periods', ticker, periodType],
        queryFn: () => fetchPeriods(ticker, periodType),
        enabled: !!ticker && enabled,
        staleTime: 6 * 60 * 60 * 1000, // 6 hours — quarterly data
    });

    const scoreQuery = useQuery({
        queryKey: ['health-score', ticker, periodType, year, period],
        queryFn: () => fetchHealthScore(ticker, periodType, year, period),
        enabled: !!ticker && enabled,
        staleTime: 6 * 60 * 60 * 1000, // 6 hours
    });

    return {
        data: scoreQuery.data ?? null,
        isLoading: scoreQuery.isLoading,
        error: scoreQuery.error ? (scoreQuery.error instanceof Error ? scoreQuery.error.message : 'Unknown error') : null,
        availablePeriods: periodsQuery.data ?? [],
        periodsLoading: periodsQuery.isLoading,
        refetch: () => { scoreQuery.refetch(); },
    };
}

// ============================================
// Industry ranking (health-score leaderboard)
// ============================================

export interface IndustryRankingEntry {
    rank: number;
    ticker: string;
    name: string;
    names: { vn?: string | null; en?: string | null; cn?: string | null; tw?: string | null };
    health_score: number | null;
    is_current: boolean;
}

export interface IndustryRankingData {
    industry: {
        id: string | null;
        name: string | null;
        name_en?: string | null;
        name_cn?: string | null;
        name_tw?: string | null;
    };
    period: { year: number; period: string };
    ranking: IndustryRankingEntry[];
}

async function fetchHealthScoreRanking(
    ticker: string,
    periodType: string,
    year: number | null,
    period: string | null,
): Promise<IndustryRankingData> {
    const params = new URLSearchParams({ period_type: periodType });
    if (year) params.set('year', String(year));
    if (period && periodType === 'quarterly') params.set('period', period);

    const res = await fetch(buildApiUrl(`/companies/${ticker}/health-score-ranking/?${params.toString()}`));
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
}

export function useHealthScoreRanking(options: {
    ticker: string;
    periodType?: 'quarterly' | 'yearly';
    year?: number | null;
    period?: string | null;
    enabled?: boolean;
}) {
    const {
        ticker,
        periodType = 'quarterly',
        year = null,
        period = null,
        enabled = true,
    } = options;

    return useQuery({
        queryKey: ['health-score-ranking', ticker, periodType, year, period],
        queryFn: () => fetchHealthScoreRanking(ticker, periodType, year, period),
        enabled: !!ticker && enabled,
        staleTime: 6 * 60 * 60 * 1000, // 6 hours
    });
}
