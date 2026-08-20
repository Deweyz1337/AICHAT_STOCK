import { useInfiniteQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { buildApiUrl } from '../api/base';

export interface DailyCandle {
    id: number;
    ticker: string;
    date: string;
    open: number;
    high: number;
    low: number;
    close: number;
    volume: number;
    price_type?: 'adjusted' | 'unadjusted';
    price_unit?: string;
    adjustment_factor?: number | null;
    adjustment_policy?: string | null;
    adjustment_quality?: string | null;
    adjustment_version?: string | null;
}

interface UseDailyCandlesOptions {
    ticker: string;
    batchSize?: number;
    fromDate?: string;
    toDate?: string;
    priceMode?: 'adjusted' | 'unadjusted';
    includeAdjustmentMeta?: boolean;
    allowPartial?: boolean;
}

interface UseDailyCandlesResult {
    candles: DailyCandle[];
    isLoading: boolean;
    isLoadingMore: boolean;
    hasMore: boolean;
    error: string | null;
    refetch: () => void;
    loadMore: () => void;
}

async function fetchCandles(
    ticker: string,
    params: {
        batchSize: number;
        toDate?: string;
        fromDate?: string;
        priceMode: string;
        includeAdjustmentMeta: boolean;
        allowPartial: boolean;
    }
): Promise<DailyCandle[]> {
    const searchParams = new URLSearchParams();
    searchParams.append('limit', String(params.batchSize));
    if (params.fromDate) searchParams.append('from_date', params.fromDate);
    if (params.toDate) searchParams.append('to_date', params.toDate);
    if (params.priceMode !== 'adjusted') searchParams.append('price', params.priceMode);
    if (params.includeAdjustmentMeta) searchParams.append('include_adjustment_meta', '1');
    if (params.allowPartial) searchParams.append('allow_partial', '1');

    const res = await fetch(`${buildApiUrl(`/companies/${ticker}/daily-candles/`)}?${searchParams}`);
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    const data = await res.json();
    return Array.isArray(data) ? data : [];
}

export function useDailyCandles(options: UseDailyCandlesOptions): UseDailyCandlesResult {
    const {
        ticker,
        batchSize = 300,
        fromDate,
        toDate,
        priceMode = 'adjusted',
        includeAdjustmentMeta = false,
        allowPartial = false,
    } = options;

    const {
        data,
        isLoading,
        isFetchingNextPage,
        hasNextPage,
        error,
        refetch,
        fetchNextPage,
    } = useInfiniteQuery({
        queryKey: ['daily-candles', ticker, { batchSize, fromDate, toDate, priceMode, includeAdjustmentMeta, allowPartial }],
        queryFn: async ({ pageParam }) => {
            return fetchCandles(ticker, {
                batchSize,
                fromDate,
                toDate: pageParam || toDate,
                priceMode,
                includeAdjustmentMeta,
                allowPartial,
            });
        },
        initialPageParam: toDate as string | undefined,
        getNextPageParam: (lastPage) => {
            if (lastPage.length < batchSize) return undefined;
            const oldest = lastPage[lastPage.length - 1]?.date;
            if (!oldest) return undefined;
            const d = new Date(oldest);
            d.setDate(d.getDate() - 1);
            return d.toISOString().split('T')[0];
        },
        enabled: !!ticker,
        staleTime: 4 * 60 * 60 * 1000, // 4 hours — EOD data
    });

    // Flatten pages and reverse to chronological order (oldest→newest)
    const candles = useMemo(
        () => (data?.pages ?? []).flatMap(page => page).reverse(),
        [data?.pages],
    );

    return {
        candles,
        isLoading,
        isLoadingMore: isFetchingNextPage,
        hasMore: !!hasNextPage,
        error: error ? (error instanceof Error ? error.message : 'Unknown error') : null,
        refetch: () => { refetch(); },
        loadMore: () => { fetchNextPage(); },
    };
}
