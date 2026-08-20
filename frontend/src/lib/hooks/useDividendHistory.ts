import { useEffect, useState } from 'react';
import { buildApiUrl } from '../api/base';
import type { DividendApiItem } from '../companyTimeline/types';

export type DividendHistoryItem = DividendApiItem;

export interface DividendHistoryOptions {
    enabled?: boolean;
    limit?: number;
    fromDate?: string;
    toDate?: string;
}

function dividendQueryString(options: DividendHistoryOptions): string {
    const params = new URLSearchParams();
    params.set('limit', String(options.limit || 200));
    if (options.fromDate) params.set('from_date', options.fromDate);
    if (options.toDate) params.set('to_date', options.toDate);
    return params.toString();
}

export function useDividendHistory(ticker: string, enabledOrOptions: boolean | DividendHistoryOptions = true) {
    const isBooleanForm = typeof enabledOrOptions === 'boolean';
    const enabled = isBooleanForm
        ? (enabledOrOptions as boolean)
        : (enabledOrOptions as DividendHistoryOptions).enabled !== false;
    const limit = isBooleanForm ? 200 : (enabledOrOptions as DividendHistoryOptions).limit ?? 200;
    const fromDate = isBooleanForm ? undefined : (enabledOrOptions as DividendHistoryOptions).fromDate;
    const toDate = isBooleanForm ? undefined : (enabledOrOptions as DividendHistoryOptions).toDate;

    const [dividends, setDividends] = useState<DividendHistoryItem[]>([]);
    const [isLoading, setIsLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (!ticker || !enabled) {
            setDividends([]);
            return;
        }
        let cancelled = false;
        setIsLoading(true);
        setError(null);

        const queryString = dividendQueryString({ enabled, limit, fromDate, toDate });
        fetch(buildApiUrl(`/companies/${ticker}/dividends/?${queryString}`))
            .then((res) => {
                if (!res.ok) throw new Error(`API error: ${res.status}`);
                return res.json();
            })
            .then((data) => {
                if (!cancelled) setDividends(Array.isArray(data) ? data : []);
            })
            .catch((err) => {
                if (!cancelled) setError(err instanceof Error ? err.message : 'Unknown error');
            })
            .finally(() => {
                if (!cancelled) setIsLoading(false);
            });

        return () => {
            cancelled = true;
        };
    }, [enabled, fromDate, limit, toDate, ticker]);

    return { dividends, isLoading, error };
}
