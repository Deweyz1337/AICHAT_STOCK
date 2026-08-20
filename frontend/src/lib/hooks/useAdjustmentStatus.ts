import { useEffect, useState } from 'react';
import { buildApiUrl } from '../api/base';

export interface AdjustmentStatus {
    ticker: string;
    formula_version: string;
    available: boolean;
    quality: string | null;
    price_rows_total: number;
    price_rows_materialized: number;
    factor_count: number;
    factor_review_count: number;
    parse_issues: number;
    earliest_price_date: string | null;
    latest_price_date: string | null;
}

interface UseAdjustmentStatusResult {
    status: AdjustmentStatus | null;
    isLoading: boolean;
    error: string | null;
}

export function useAdjustmentStatus(ticker: string): UseAdjustmentStatusResult {
    const [status, setStatus] = useState<AdjustmentStatus | null>(null);
    const [isLoading, setIsLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (!ticker) return;
        let cancelled = false;
        setIsLoading(true);
        setError(null);

        fetch(buildApiUrl(`/companies/${ticker}/adjustments/status/`))
            .then((res) => {
                if (!res.ok) throw new Error(`API error: ${res.status}`);
                return res.json();
            })
            .then((data) => {
                if (!cancelled) setStatus(data);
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
    }, [ticker]);

    return { status, isLoading, error };
}
