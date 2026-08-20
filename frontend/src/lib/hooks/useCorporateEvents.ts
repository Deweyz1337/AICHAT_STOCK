import { useEffect, useState } from 'react';
import { buildApiUrl } from '../api/base';

export interface CorporateEvent {
    symbol: string;
    event_date: string;
    event_type: string;
    event_code: string | null;
    event_title: string;
    marker_label: string | null;
    marker_color: string | null;
    marker_priority: number | null;
    tooltip: Record<string, unknown>;
    source: string;
}

export function useCorporateEvents(ticker: string, enabled = true) {
    const [events, setEvents] = useState<CorporateEvent[]>([]);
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

        fetch(buildApiUrl(`/companies/${ticker}/events/?limit=500`))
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
    }, [enabled, ticker]);

    return { events, isLoading, error };
}
