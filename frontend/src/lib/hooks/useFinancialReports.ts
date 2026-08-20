import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { buildApiUrl } from '../api/base';

export interface FinancialReportValue {
    field_code: string;
    label: string | null;
    label_en: string | null;
    label_cn?: string | null;
    label_tw?: string | null;
    unit?: string | null;
    source_table: 'stock_statements' | 'stock_ratios' | string;
    section: string;
    display_order: number;
    verified_status: 'verified' | 'catalog' | 'unmapped' | string;
    style?: string | null;
    bold?: number | null;
    level?: number | null;
    component?: string | null;
    value_decimals?: number | null;
    value: number | null;
    value1: number | null;
    value2: number | null;
    value3: number | null;
    value4: number | null;
    is_derived?: boolean;
}

export interface FinancialReport {
    id: number;
    ticker: string;
    report_type: string;
    financial_schema: 'banking' | 'securities' | 'insurance' | 'corporate' | string;
    business_type: number;
    year: number;
    period: string;
    term_type: number | null;
    united: string | null;
    audited_status: string | null;
    period_begin: string | null;
    period_end: string | null;
    report_date: string | null;
    unit: number;
    values: FinancialReportValue[];
}

export interface BCTTSummary {
    year: number;
    period: string;
    ticker: string;
    reports: {
        KQKD?: FinancialReport;
        CDKT?: FinancialReport;
        CSTC?: FinancialReport;
    };
}

export type ReportType = 'BCTT' | 'KQKD' | 'CDKT' | 'LCTT' | 'CSTC' | 'CTKH';

interface UseFinancialReportsOptions {
    ticker: string;
    type: ReportType;
    year?: number;
    period?: string;
    limit?: number;
    termType?: 'quarterly' | 'yearly';
}

interface UseFinancialReportsResult {
    reports: FinancialReport[];
    bcttSummary: BCTTSummary[];
    bcttGroups: {
        KQKD: FinancialReport[];
        CDKT: FinancialReport[];
        CSTC: FinancialReport[];
    };
    isLoading: boolean;
    error: string | null;
    refetch: () => void;
}

async function fetchReportsAPI(
    ticker: string,
    type: string,
    year?: number,
    period?: string,
    limit?: number,
    termType?: string,
): Promise<any> {
    const params = new URLSearchParams();
    params.append('ticker', ticker);
    params.append('type', type);
    if (year) params.append('year', year.toString());
    if (period) params.append('period', period);
    if (limit) params.append('limit', limit.toString());
    if (termType) params.append('term_type', termType === 'yearly' ? '1' : '2');

    const res = await fetch(`${buildApiUrl('/financials/reports/')}?${params}`);
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
}

export function useFinancialReports(options: UseFinancialReportsOptions): UseFinancialReportsResult {
    const { ticker, type, year, period, limit, termType } = options;

    const { data, isLoading, error, refetch } = useQuery({
        queryKey: ['financial-reports', ticker, type, year, period, limit, termType],
        queryFn: () => fetchReportsAPI(ticker, type, year, period, limit, termType),
        enabled: !!ticker,
        staleTime: 6 * 60 * 60 * 1000, // 6 hours — financial data is quarterly
    });

    const { reports, bcttSummary, bcttGroups } = useMemo(() => {
        if (!data) return { reports: [], bcttSummary: [], bcttGroups: { KQKD: [], CDKT: [], CSTC: [] } };

        if (type === 'BCTT') {
            const summary = data as BCTTSummary[];
            const groups = { KQKD: [] as FinancialReport[], CDKT: [] as FinancialReport[], CSTC: [] as FinancialReport[] };
            summary.forEach((s) => {
                if (s.reports.KQKD) groups.KQKD.push(s.reports.KQKD);
                if (s.reports.CDKT) groups.CDKT.push(s.reports.CDKT);
                if (s.reports.CSTC) groups.CSTC.push(s.reports.CSTC);
            });
            return { reports: [], bcttSummary: summary, bcttGroups: groups };
        }

        const results = data.results || data;
        return {
            reports: Array.isArray(results) ? results : [],
            bcttSummary: [],
            bcttGroups: { KQKD: [], CDKT: [], CSTC: [] },
        };
    }, [data, type]);

    return {
        reports,
        bcttSummary,
        bcttGroups,
        isLoading,
        error: error ? (error instanceof Error ? error.message : 'Unknown error') : null,
        refetch: () => { refetch(); },
    };
}
