import { useQuery } from '@tanstack/react-query';
import { buildApiUrl } from '../api/base';

export interface MetricSeries {
  company: (number | null)[];
  industry: (number | null)[] | null;
  latest: number | null;
  cagr: number | null;
}

export interface FundamentalResponse {
  ticker: string;
  frequency: 'annual' | 'quarter';
  schema: 'corporate' | 'banking';
  industry: {
    l3_code: string;
    l3_name: string | null;
    l3_name_en?: string | null;
    l3_name_cn?: string | null;
    l3_name_tw?: string | null;
  } | null;
  years: number[];
  metrics: Record<string, MetricSeries>;
}

async function fetchFundamental(ticker: string, freq: string): Promise<FundamentalResponse> {
  const res = await fetch(buildApiUrl(`/companies/${ticker}/fundamental/?freq=${freq}`));
  if (!res.ok) throw new Error(`API error: ${res.status}`);
  return res.json();
}

interface Options {
  ticker: string;
  freq?: 'annual' | 'quarter';
  enabled?: boolean;
}

export function useFundamentalAnalysis({ ticker, freq = 'annual', enabled = true }: Options) {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['fundamental', ticker, freq],
    queryFn: () => fetchFundamental(ticker, freq),
    enabled: enabled && !!ticker,
    staleTime: 6 * 60 * 60 * 1000, // 6 hours
  });

  return {
    data: data ?? null,
    isLoading,
    error: error ? (error instanceof Error ? error.message : 'Unknown error') : null,
    refetch: () => { refetch(); },
  };
}
