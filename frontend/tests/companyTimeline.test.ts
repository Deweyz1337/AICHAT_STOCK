import assert from 'node:assert/strict';
import {
    buildDividendSummary,
    dividendRowsToTimelinePoints,
    eventRowsToTimelinePoints,
    groupTimelinePointsByYear,
} from '../src/lib/companyTimeline/adapter';
import type { CompanyEventApiItem, DividendApiItem } from '../src/lib/companyTimeline/types';

const dividends: DividendApiItem[] = [
    {
        symbol: 'FPT',
        exright_date: '2026-05-20',
        record_date: '2026-05-22',
        payment_date: '2026-06-10',
        cash_amount_vnd: 2000,
        prev_trading_date: '2026-05-19',
        prev_unadjusted_close_vnd: 100000,
        yield_pct: 0.02,
        audit_status: 'verified',
        source: 'ssi',
    },
    {
        symbol: 'FPT',
        exright_date: '2025-05-20',
        record_date: '2025-05-22',
        payment_date: '2025-06-10',
        cash_amount_vnd: 1500,
        prev_trading_date: '2025-05-19',
        prev_unadjusted_close_vnd: 75000,
        yield_pct: 0.02,
        audit_status: 'verified',
        source: 'ssi',
    },
];

const events: CompanyEventApiItem[] = [
    {
        symbol: 'FPT',
        event_date: '2026-04-01',
        event_type: 'agm',
        event_code: 'AGME',
        event_title: 'FPT - To chuc DHDCD thuong nien 2026',
        event_title_i18n: {
            vi: 'FPT - To chuc DHDCD thuong nien 2026',
            en: 'FPT - 2026 Annual General Meeting',
            cn: 'FPT - 2026年年度股东大会',
            tw: 'FPT - 2026年年度股東大會',
        },
        marker_label: 'agm',
        marker_color: '#7c3aed',
        marker_priority: 70,
        tooltip: {
            record_date: '2026-04-02',
            is_price_adjusting: false,
        },
        source: 'ssi',
    },
    {
        symbol: 'FPT',
        event_date: '2025-12-05',
        event_type: 'bonus_issue',
        event_code: 'ISS',
        event_title: 'FPT - Phat hanh co phieu thuong ty le 20%',
        marker_label: 'bonus_issue',
        marker_color: '#2563eb',
        marker_priority: 90,
        tooltip: {
            stock_ratio: '0.2000000000',
            is_price_adjusting: true,
        },
        source: 'ssi',
    },
];

const summary = buildDividendSummary(dividends);
assert.equal(summary.totalCashVnd, 3500);
assert.equal(summary.latestCashVnd, 2000);
assert.equal(summary.latestYieldPct, 0.02);
assert.equal(summary.latestExrightDate, '2026-05-20');

const dividendPoints = dividendRowsToTimelinePoints(dividends);
assert.deepEqual(dividendPoints.map((point) => point.id), ['dividend-FPT-2026-05-20-0', 'dividend-FPT-2025-05-20-1']);
assert.equal(dividendPoints[0].kind, 'cash_dividend');
assert.equal(dividendPoints[0].amountLabel, '2.000 đ/cp');
assert.equal(dividendPoints[0].yieldLabel, '2.00%');
assert.equal(dividendPoints[0].titleKey, 'company.timeline.cashDividendTitle');
assert.deepEqual(dividendPoints[0].titleValues, { symbol: 'FPT' });
assert.equal(dividendPoints[0].details[0].labelKey, 'company.timeline.exrightDate');

const eventPoints = eventRowsToTimelinePoints(events);
assert.deepEqual(eventPoints.map((point) => point.eventType), ['agm', 'bonus_issue']);
assert.equal(eventPoints[1].isPriceAdjusting, true);
assert.equal(eventPoints[1].title, 'FPT - Phat hanh co phieu thuong ty le 20%');
assert.equal(eventPoints[1].details.some((item) => item.labelKey === 'company.timeline.priceAdjusting' && item.valueKey === 'company.timeline.yes'), true);

const cnEventPoints = eventRowsToTimelinePoints(events, 'cn');
assert.equal(cnEventPoints[0].title, 'FPT - 2026年年度股东大会');

const grouped = groupTimelinePointsByYear([...dividendPoints, ...eventPoints]);
assert.deepEqual(grouped.map((group) => group.year), [2026, 2025]);
assert.equal(grouped[0].points.length, 2);
assert.equal(grouped[1].points.length, 2);

console.log('company timeline adapter behavior ok');
