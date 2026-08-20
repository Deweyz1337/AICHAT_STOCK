export interface DividendApiItem {
    symbol: string;
    exright_date: string;
    record_date: string | null;
    payment_date: string | null;
    cash_amount_vnd: number | null;
    prev_trading_date: string | null;
    prev_unadjusted_close_vnd: number | null;
    yield_pct: number | null;
    audit_status: string;
    source: string | null;
}

export interface CompanyEventApiItem {
    symbol: string;
    event_date: string;
    event_type: string;
    event_code: string | null;
    event_title: string | null;
    event_title_i18n?: {
        vi: string | null;
        en: string | null;
        cn: string | null;
        tw: string | null;
    };
    marker_label: string | null;
    marker_color: string | null;
    marker_priority: number | null;
    tooltip: Record<string, unknown> | null;
    source: string | null;
}

export interface CompanyTimelineDetail {
    labelKey: string;
    value: string;
    valueKey?: string;
}

export interface CompanyTimelinePoint {
    id: string;
    symbol: string;
    date: string;
    year: number;
    kind: 'cash_dividend' | 'corporate_event';
    eventType: string;
    title: string;
    titleKey?: string;
    titleValues?: Record<string, string | number>;
    color: string;
    priority: number;
    source: string | null;
    isPriceAdjusting: boolean;
    amountLabel: string | null;
    yieldLabel: string | null;
    details: CompanyTimelineDetail[];
}

export interface CompanyTimelineYearGroup {
    year: number;
    points: CompanyTimelinePoint[];
}

export interface DividendSummary {
    count: number;
    totalCashVnd: number;
    latestCashVnd: number | null;
    latestYieldPct: number | null;
    latestExrightDate: string | null;
    averageYieldPct: number | null;
}
