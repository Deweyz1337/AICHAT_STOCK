import type {
    CompanyEventApiItem,
    CompanyTimelineDetail,
    CompanyTimelinePoint,
    CompanyTimelineYearGroup,
    DividendApiItem,
    DividendSummary,
} from './types';
import type { Language } from '../i18n/translations';

function parseYear(date: string): number {
    const year = Number(date.slice(0, 4));
    return Number.isFinite(year) ? year : 0;
}

function formatInteger(value: number): string {
    return Math.round(value).toLocaleString('vi-VN');
}

function formatPercent(value: number): string {
    return `${(value * 100).toFixed(2)}%`;
}

function detail(labelKey: string, value: unknown, valueKey?: string): CompanyTimelineDetail | null {
    if (value === null || value === undefined || value === '') return null;
    return { labelKey, value: String(value), valueKey };
}

function compactDetails(items: Array<CompanyTimelineDetail | null>): CompanyTimelineDetail[] {
    return items.filter((item): item is CompanyTimelineDetail => Boolean(item));
}

export function buildDividendSummary(rows: DividendApiItem[]): DividendSummary {
    const sorted = [...rows].sort((a, b) => b.exright_date.localeCompare(a.exright_date));
    const totalCashVnd = sorted.reduce((sum, row) => sum + (row.cash_amount_vnd || 0), 0);
    const yields = sorted
        .map((row) => row.yield_pct)
        .filter((value): value is number => typeof value === 'number' && Number.isFinite(value));
    return {
        count: sorted.length,
        totalCashVnd,
        latestCashVnd: sorted[0]?.cash_amount_vnd ?? null,
        latestYieldPct: sorted[0]?.yield_pct ?? null,
        latestExrightDate: sorted[0]?.exright_date ?? null,
        averageYieldPct: yields.length > 0 ? yields.reduce((sum, value) => sum + value, 0) / yields.length : null,
    };
}

export function dividendRowsToTimelinePoints(rows: DividendApiItem[]): CompanyTimelinePoint[] {
    return [...rows]
        .sort((a, b) => b.exright_date.localeCompare(a.exright_date))
        .map((row, index) => ({
            id: `dividend-${row.symbol}-${row.exright_date}-${index}`,
            symbol: row.symbol,
            date: row.exright_date,
            year: parseYear(row.exright_date),
            kind: 'cash_dividend',
            eventType: 'cash_dividend',
            title: `${row.symbol} - cash_dividend`,
            titleKey: 'company.timeline.cashDividendTitle',
            titleValues: { symbol: row.symbol },
            color: '#16a34a',
            priority: 100,
            source: row.source,
            isPriceAdjusting: true,
            amountLabel: row.cash_amount_vnd !== null ? `${formatInteger(row.cash_amount_vnd)} đ/cp` : null,
            yieldLabel: row.yield_pct !== null ? formatPercent(row.yield_pct) : null,
            details: compactDetails([
                detail('company.timeline.exrightDate', row.exright_date),
                detail('company.timeline.recordDate', row.record_date),
                detail('company.timeline.paymentDate', row.payment_date),
                detail('company.timeline.cashPerShare', row.cash_amount_vnd !== null ? `${formatInteger(row.cash_amount_vnd)} đ` : null),
                detail('company.timeline.previousPrice', row.prev_unadjusted_close_vnd !== null ? `${formatInteger(row.prev_unadjusted_close_vnd)} đ` : null),
                detail('company.timeline.actualYield', row.yield_pct !== null ? formatPercent(row.yield_pct) : null),
            ]),
        }));
}

function localizedEventTitle(row: CompanyEventApiItem, language: Language): string {
    const title = row.event_title_i18n?.[language] || row.event_title;
    return title || `${row.symbol} - ${row.event_type}`;
}

export function eventRowsToTimelinePoints(rows: CompanyEventApiItem[], language: Language = 'vi'): CompanyTimelinePoint[] {
    return [...rows]
        .sort((a, b) => {
            const dateOrder = b.event_date.localeCompare(a.event_date);
            if (dateOrder !== 0) return dateOrder;
            return (b.marker_priority || 0) - (a.marker_priority || 0);
        })
        .map((row, index) => {
            const tooltip = row.tooltip || {};
            const isPriceAdjusting = tooltip.is_price_adjusting === true || tooltip.is_price_adjusting === 'true';
            return {
                id: `event-${row.symbol}-${row.event_date}-${row.event_type}-${index}`,
                symbol: row.symbol,
                date: row.event_date,
                year: parseYear(row.event_date),
                kind: 'corporate_event',
                eventType: row.event_type,
                title: localizedEventTitle(row, language),
                color: row.marker_color || '#ffb800',
                priority: row.marker_priority || 0,
                source: row.source,
                isPriceAdjusting,
                amountLabel: null,
                yieldLabel: null,
                details: compactDetails([
                    detail('company.timeline.eventDate', row.event_date),
                    detail('company.timeline.eventType', row.event_type),
                    detail('company.timeline.eventCode', row.event_code),
                    detail('company.timeline.publicDate', tooltip.public_date),
                    detail('company.timeline.recordDate', tooltip.record_date),
                    detail('company.timeline.paymentOrIssueDate', tooltip.payment_or_issue_date),
                    detail('company.timeline.cashPerShare', tooltip.cash_amount_vnd),
                    detail('company.timeline.stockRatio', tooltip.stock_ratio),
                    detail('company.timeline.rightsRatio', tooltip.rights_ratio),
                    detail('company.timeline.rightsIssuePrice', tooltip.rights_issue_price_vnd),
                    detail(
                        'company.timeline.priceAdjusting',
                        isPriceAdjusting ? 'yes' : 'no',
                        isPriceAdjusting ? 'company.timeline.yes' : 'company.timeline.no'
                    ),
                ]),
            };
        });
}

export function groupTimelinePointsByYear(points: CompanyTimelinePoint[]): CompanyTimelineYearGroup[] {
    const grouped = new Map<number, CompanyTimelinePoint[]>();
    for (const point of points) {
        const current = grouped.get(point.year) || [];
        current.push(point);
        grouped.set(point.year, current);
    }
    return [...grouped.entries()]
        .sort(([a], [b]) => b - a)
        .map(([year, yearPoints]) => ({
            year,
            points: yearPoints.sort((a, b) => {
                const dateOrder = b.date.localeCompare(a.date);
                if (dateOrder !== 0) return dateOrder;
                return b.priority - a.priority;
            }),
        }));
}
