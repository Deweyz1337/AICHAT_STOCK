import { useEffect, useMemo, useState } from 'react';
import { buildApiUrl } from '../api/base';
import type { CompanyEventApiItem } from '../companyTimeline/types';
import type { Language } from '../i18n/translations';

export interface CompanyEventsOptions {
    enabled?: boolean;
    limit?: number;
    fromDate?: string;
    toDate?: string;
    types?: string[];
    priceAdjusting?: boolean | null;
    language?: Language;
}

export function companyEventsQueryString(options: CompanyEventsOptions): string {
    const params = new URLSearchParams();
    params.set('limit', String(options.limit || 200));
    params.set('lang', options.language || 'vi');
    if (options.fromDate) params.set('from_date', options.fromDate);
    if (options.toDate) params.set('to_date', options.toDate);
    if (options.types && options.types.length > 0) params.set('types', options.types.join(','));
    if (options.priceAdjusting !== null && options.priceAdjusting !== undefined) {
        params.set('price_adjusting', String(options.priceAdjusting));
    }
    return params.toString();
}

export function useCompanyEvents(ticker: string, options: CompanyEventsOptions = {}) {
    const { enabled: enabledOpt, fromDate, language, limit, priceAdjusting, toDate, types } = options;
    const enabled = enabledOpt !== false;
    const typesKey = types?.join(',');
    const queryString = useMemo(
        () => companyEventsQueryString({
            fromDate,
            language,
            limit,
            priceAdjusting,
            toDate,
            types: typesKey ? typesKey.split(',') : undefined,
        }),
        [fromDate, language, limit, priceAdjusting, toDate, typesKey]
    );
    const [events, setEvents] = useState<CompanyEventApiItem[]>([]);
    const [isLoading, setIsLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (!ticker || !enabled) {
            setEvents([]);
            return;
        }
        let cancelled = false;
        setIsLoading(true);
        setError(null);

        fetch(buildApiUrl(`/companies/${ticker}/events/?${queryString}`))
            .then((res) => {
                if (!res.ok) throw new Error(`API error: ${res.status}`);
                return res.json();
            })
            .then((data) => {
                if (!cancelled) setEvents(Array.isArray(data) ? data : []);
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
    }, [enabled, queryString, ticker]);

    return { events, isLoading, error };
}
