# TradingWeb Company Dividends And Corporate Events Tabs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add two separate top-level company tabs, `Co tuc` and `Su kien doanh nghiep`, with visual timeline views backed by existing dividend yield and corporate-event APIs.

**Architecture:** Keep the backend unchanged for the first release because the required read endpoints already exist: `/api/v1/companies/:ticker/dividends/` and `/api/v1/companies/:ticker/events/`. Add frontend-only data adapters that normalize dividends and corporate events into a shared timeline model, then render two dedicated company tabs using reusable timeline components. The tabs must be siblings of `Xem bieu do`, `Bao cao tai chinh`, `Danh gia suc khoe`, and `Ho so doanh nghiep`, not profile sub-tabs.

**Tech Stack:** React 19, TypeScript, Vite, Tailwind utility classes, existing `buildApiUrl`, existing Django API, `tsx` one-file tests with Node `assert`.

---

## Current Data Contract

### Existing Endpoints

```text
GET /api/v1/companies/:ticker/dividends/?limit=200
GET /api/v1/companies/:ticker/events/?limit=200
GET /api/v1/companies/:ticker/events/?types=agm,bonus_issue&price_adjusting=true&limit=200
```

### Dividend Response Shape

Source files:

- `backend/clawdata/queries.py`
- `frontend/src/lib/hooks/useDividendHistory.ts`

```ts
export interface DividendHistoryItem {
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
```

Notes:

- `yield_pct` is the actual cash dividend yield produced from `cash_amount_vnd / prev_unadjusted_close_vnd`.
- Some symbols, including `VIC` in local smoke, can return an empty dividend array. Empty state is required.

### Corporate Event Response Shape

Source files:

- `backend/clawdata/queries.py`
- `backend/clawdata/urls.py`

```ts
export interface CompanyEventItem {
    symbol: string;
    event_date: string;
    event_type: string;
    event_code: string | null;
    event_title: string | null;
    marker_label: string | null;
    marker_color: string | null;
    marker_priority: number | null;
    tooltip: Record<string, unknown> | null;
    source: string | null;
}
```

Observed local `VIC` event examples include:

```text
agm
bonus_issue
```

---

## File Structure

- Create: `frontend/src/lib/companyTimeline/types.ts`
  - Shared frontend timeline item and summary types.
- Create: `frontend/src/lib/companyTimeline/adapter.ts`
  - Pure functions converting dividend and corporate-event API rows into visual timeline points and yearly groups.
- Create: `frontend/tests/companyTimeline.test.ts`
  - Node `assert` tests for summaries, timeline ordering, grouping, and event labels.
- Create: `frontend/src/lib/hooks/useCompanyEvents.ts`
  - Fetch hook for `/companies/:ticker/events/`.
- Modify: `frontend/src/lib/hooks/useDividendHistory.ts`
  - Add typed query options while preserving current call signature.
- Create: `frontend/src/components/company/timeline/CompanyTimeline.tsx`
  - Reusable visual timeline component used by both tabs.
- Create: `frontend/src/components/company/tabs/CompanyDividendsTab.tsx`
  - Dedicated top-level company tab for cash dividends and actual yield.
- Create: `frontend/src/components/company/tabs/CompanyCorporateEventsTab.tsx`
  - Dedicated top-level company tab for all corporate events.
- Modify: `frontend/src/pages/CompanyDetail.tsx`
  - Add `dividends` and `events` to `CompanyTab`, add top-level tab buttons, and render the two new tab components.
- Modify: `frontend/src/lib/i18n/translations.ts`
  - Add labels for the two top-level tabs and table/timeline UI copy.

---

### Task 1: Add Pure Timeline Types And Adapter Tests

**Files:**

- Create: `frontend/src/lib/companyTimeline/types.ts`
- Create: `frontend/src/lib/companyTimeline/adapter.ts`
- Create: `frontend/tests/companyTimeline.test.ts`

- [ ] **Step 1: Write the failing test**

Create `frontend/tests/companyTimeline.test.ts`:

```ts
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
        yield_pct: 2,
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
        yield_pct: 2,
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
assert.equal(summary.latestYieldPct, 2);
assert.equal(summary.latestExrightDate, '2026-05-20');

const dividendPoints = dividendRowsToTimelinePoints(dividends);
assert.deepEqual(dividendPoints.map((point) => point.id), ['dividend-FPT-2026-05-20-0', 'dividend-FPT-2025-05-20-1']);
assert.equal(dividendPoints[0].kind, 'cash_dividend');
assert.equal(dividendPoints[0].amountLabel, '2,000 d/cp');
assert.equal(dividendPoints[0].yieldLabel, '2.00%');

const eventPoints = eventRowsToTimelinePoints(events);
assert.deepEqual(eventPoints.map((point) => point.eventType), ['agm', 'bonus_issue']);
assert.equal(eventPoints[1].isPriceAdjusting, true);
assert.equal(eventPoints[1].title, 'FPT - Phat hanh co phieu thuong ty le 20%');

const grouped = groupTimelinePointsByYear([...dividendPoints, ...eventPoints]);
assert.deepEqual(grouped.map((group) => group.year), [2026, 2025]);
assert.equal(grouped[0].points.length, 2);
assert.equal(grouped[1].points.length, 2);

console.log('company timeline adapter behavior ok');
```

- [ ] **Step 2: Run the test to verify it fails**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npx.cmd -y tsx tests/companyTimeline.test.ts
```

Expected:

```text
Cannot find module '../src/lib/companyTimeline/adapter'
```

- [ ] **Step 3: Add shared types**

Create `frontend/src/lib/companyTimeline/types.ts`:

```ts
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
    marker_label: string | null;
    marker_color: string | null;
    marker_priority: number | null;
    tooltip: Record<string, unknown> | null;
    source: string | null;
}

export interface CompanyTimelinePoint {
    id: string;
    symbol: string;
    date: string;
    year: number;
    kind: 'cash_dividend' | 'corporate_event';
    eventType: string;
    title: string;
    color: string;
    priority: number;
    source: string | null;
    isPriceAdjusting: boolean;
    amountLabel: string | null;
    yieldLabel: string | null;
    details: Array<{ label: string; value: string }>;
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
```

- [ ] **Step 4: Add pure adapter implementation**

Create `frontend/src/lib/companyTimeline/adapter.ts`:

```ts
import type {
    CompanyEventApiItem,
    CompanyTimelinePoint,
    CompanyTimelineYearGroup,
    DividendApiItem,
    DividendSummary,
} from './types';

function parseYear(date: string): number {
    const year = Number(date.slice(0, 4));
    return Number.isFinite(year) ? year : 0;
}

function formatInteger(value: number): string {
    return Math.round(value).toLocaleString('vi-VN');
}

function formatPercent(value: number): string {
    return `${value.toFixed(2)}%`;
}

function detail(label: string, value: unknown): { label: string; value: string } | null {
    if (value === null || value === undefined || value === '') return null;
    return { label, value: String(value) };
}

function compactDetails(items: Array<{ label: string; value: string } | null>): Array<{ label: string; value: string }> {
    return items.filter((item): item is { label: string; value: string } => Boolean(item));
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
            title: `${row.symbol} - Co tuc tien mat`,
            color: '#16a34a',
            priority: 100,
            source: row.source,
            isPriceAdjusting: true,
            amountLabel: row.cash_amount_vnd !== null ? `${formatInteger(row.cash_amount_vnd)} d/cp` : null,
            yieldLabel: row.yield_pct !== null ? formatPercent(row.yield_pct) : null,
            details: compactDetails([
                detail('Ngay GDKHQ', row.exright_date),
                detail('Ngay dang ky', row.record_date),
                detail('Ngay thanh toan', row.payment_date),
                detail('Tien mat/cp', row.cash_amount_vnd !== null ? `${formatInteger(row.cash_amount_vnd)} d` : null),
                detail('Gia truoc GDKHQ', row.prev_unadjusted_close_vnd !== null ? `${formatInteger(row.prev_unadjusted_close_vnd)} d` : null),
                detail('Yield thuc te', row.yield_pct !== null ? formatPercent(row.yield_pct) : null),
                detail('Audit', row.audit_status),
                detail('Nguon', row.source),
            ]),
        }));
}

export function eventRowsToTimelinePoints(rows: CompanyEventApiItem[]): CompanyTimelinePoint[] {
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
                title: row.event_title || `${row.symbol} - ${row.event_type}`,
                color: row.marker_color || '#ffb800',
                priority: row.marker_priority || 0,
                source: row.source,
                isPriceAdjusting,
                amountLabel: null,
                yieldLabel: null,
                details: compactDetails([
                    detail('Ngay su kien', row.event_date),
                    detail('Loai', row.event_type),
                    detail('Ma su kien', row.event_code),
                    detail('Ngay cong bo', tooltip.public_date),
                    detail('Ngay dang ky', tooltip.record_date),
                    detail('Ngay thanh toan/phat hanh', tooltip.payment_or_issue_date),
                    detail('Tien mat/cp', tooltip.cash_amount_vnd),
                    detail('Ty le co phieu', tooltip.stock_ratio),
                    detail('Ty le quyen mua', tooltip.rights_ratio),
                    detail('Gia phat hanh', tooltip.rights_issue_price_vnd),
                    detail('Dieu chinh gia', isPriceAdjusting ? 'Co' : 'Khong'),
                    detail('Nguon', row.source),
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
```

- [ ] **Step 5: Run the test to verify it passes**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npx.cmd -y tsx tests/companyTimeline.test.ts
```

Expected:

```text
company timeline adapter behavior ok
```

- [ ] **Step 6: Commit task 1**

```powershell
git add frontend/src/lib/companyTimeline/types.ts frontend/src/lib/companyTimeline/adapter.ts frontend/tests/companyTimeline.test.ts
git commit -m "feat: add company timeline adapters"
```

---

### Task 2: Add Company Events Hook And Extend Dividend Hook Query Options

**Files:**

- Create: `frontend/src/lib/hooks/useCompanyEvents.ts`
- Modify: `frontend/src/lib/hooks/useDividendHistory.ts`
- Test: `frontend/tests/companyTimeline.test.ts`

- [ ] **Step 1: Extend dividend hook signature without breaking existing callers**

Modify `frontend/src/lib/hooks/useDividendHistory.ts` so it imports the shared type and accepts query options:

```ts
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
    const options: DividendHistoryOptions = typeof enabledOrOptions === 'boolean'
        ? { enabled: enabledOrOptions, limit: 200 }
        : { enabled: true, limit: 200, ...enabledOrOptions };
    const enabled = options.enabled !== false;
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

        fetch(buildApiUrl(`/companies/${ticker}/dividends/?${dividendQueryString(options)}`))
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
    }, [enabled, options.fromDate, options.limit, options.toDate, ticker]);

    return { dividends, isLoading, error };
}
```

- [ ] **Step 2: Add company events hook**

Create `frontend/src/lib/hooks/useCompanyEvents.ts`:

```ts
import { useEffect, useMemo, useState } from 'react';
import { buildApiUrl } from '../api/base';
import type { CompanyEventApiItem } from '../companyTimeline/types';

export interface CompanyEventsOptions {
    enabled?: boolean;
    limit?: number;
    fromDate?: string;
    toDate?: string;
    types?: string[];
    priceAdjusting?: boolean | null;
}

function companyEventsQueryString(options: CompanyEventsOptions): string {
    const params = new URLSearchParams();
    params.set('limit', String(options.limit || 200));
    if (options.fromDate) params.set('from_date', options.fromDate);
    if (options.toDate) params.set('to_date', options.toDate);
    if (options.types && options.types.length > 0) params.set('types', options.types.join(','));
    if (options.priceAdjusting !== null && options.priceAdjusting !== undefined) {
        params.set('price_adjusting', String(options.priceAdjusting));
    }
    return params.toString();
}

export function useCompanyEvents(ticker: string, options: CompanyEventsOptions = {}) {
    const enabled = options.enabled !== false;
    const queryString = useMemo(() => companyEventsQueryString(options), [
        options.fromDate,
        options.limit,
        options.priceAdjusting,
        options.toDate,
        options.types?.join(','),
    ]);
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
```

- [ ] **Step 3: Run TypeScript build**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected:

```text
✓ built
```

- [ ] **Step 4: Commit task 2**

```powershell
git add frontend/src/lib/hooks/useDividendHistory.ts frontend/src/lib/hooks/useCompanyEvents.ts
git commit -m "feat: add company event hooks"
```

---

### Task 3: Build Reusable Visual Timeline Component

**Files:**

- Create: `frontend/src/components/company/timeline/CompanyTimeline.tsx`

- [ ] **Step 1: Create reusable timeline component**

Create `frontend/src/components/company/timeline/CompanyTimeline.tsx`:

```tsx
import type { CompanyTimelinePoint, CompanyTimelineYearGroup } from '../../../lib/companyTimeline/types';

interface CompanyTimelineProps {
    groups: CompanyTimelineYearGroup[];
    isLoading: boolean;
    error: string | null;
    emptyTitle: string;
    emptyDescription: string;
}

function TimelinePointCard({ point }: { point: CompanyTimelinePoint }) {
    return (
        <article className="grid grid-cols-[112px_minmax(0,1fr)] gap-3 border-b border-[#2a2a2a] py-3 last:border-b-0">
            <div className="font-mono text-xs font-bold text-[#d5c4ab]">{point.date}</div>
            <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                    <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: point.color }}
                    />
                    <span className="truncate text-sm font-bold text-[#f1f1f1]">{point.title}</span>
                    <span className="border border-[#333] px-1.5 py-0.5 text-[10px] uppercase text-[#c9c9c9]">
                        {point.eventType}
                    </span>
                    {point.isPriceAdjusting && (
                        <span className="border border-[#7c2d12] bg-[#2a1608] px-1.5 py-0.5 text-[10px] font-bold text-[#ffb800]">
                            Dieu chinh gia
                        </span>
                    )}
                    {point.amountLabel && <span className="font-mono text-xs text-[#e2e2e2]">{point.amountLabel}</span>}
                    {point.yieldLabel && <span className="font-mono text-xs font-bold text-[#00c087]">{point.yieldLabel}</span>}
                </div>
                {point.details.length > 0 && (
                    <dl className="mt-2 grid grid-cols-1 gap-x-4 gap-y-1 text-xs sm:grid-cols-2">
                        {point.details.map((item) => (
                            <div key={`${point.id}-${item.label}`} className="flex justify-between gap-3 border-b border-[#202020] py-1">
                                <dt className="text-[#8f8f8f]">{item.label}</dt>
                                <dd className="max-w-[220px] truncate text-right font-mono text-[#d8d8d8]" title={item.value}>
                                    {item.value}
                                </dd>
                            </div>
                        ))}
                    </dl>
                )}
            </div>
        </article>
    );
}

function TimelineYearGroup({ group }: { group: CompanyTimelineYearGroup }) {
    return (
        <section className="grid grid-cols-[72px_minmax(0,1fr)] gap-4">
            <div className="pt-3 font-mono text-lg font-bold text-[#ffb800]">{group.year}</div>
            <div className="relative border-l border-[#3a3a3a] pl-4">
                <div className="absolute left-[-5px] top-4 h-2.5 w-2.5 rounded-full bg-[#ffb800]" />
                <div className="border border-[#2a2a2a] bg-[#111111] px-3">
                    {group.points.map((point) => (
                        <TimelinePointCard key={point.id} point={point} />
                    ))}
                </div>
            </div>
        </section>
    );
}

export function CompanyTimeline({ groups, isLoading, error, emptyTitle, emptyDescription }: CompanyTimelineProps) {
    if (isLoading) {
        return (
            <div className="flex min-h-[280px] items-center justify-center text-sm text-[#d5c4ab]">
                Dang tai du lieu dong thoi gian...
            </div>
        );
    }

    if (error) {
        return (
            <div className="border border-[#4a1f1f] bg-[#1a0d0d] p-4 text-sm text-[#ff6b6b]">
                Khong the tai du lieu: {error}
            </div>
        );
    }

    if (groups.length === 0) {
        return (
            <div className="border border-[#2a2a2a] bg-[#111111] p-8 text-center">
                <div className="text-base font-bold text-[#f1f1f1]">{emptyTitle}</div>
                <p className="mt-2 text-sm text-[#8f8f8f]">{emptyDescription}</p>
            </div>
        );
    }

    return (
        <div className="space-y-6">
            {groups.map((group) => (
                <TimelineYearGroup key={group.year} group={group} />
            ))}
        </div>
    );
}
```

- [ ] **Step 2: Run TypeScript build**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected:

```text
✓ built
```

- [ ] **Step 3: Commit task 3**

```powershell
git add frontend/src/components/company/timeline/CompanyTimeline.tsx
git commit -m "feat: add company timeline component"
```

---

### Task 4: Build Dedicated Dividends Tab

**Files:**

- Create: `frontend/src/components/company/tabs/CompanyDividendsTab.tsx`

- [ ] **Step 1: Create dividend tab component**

Create `frontend/src/components/company/tabs/CompanyDividendsTab.tsx`:

```tsx
import { useMemo } from 'react';
import { buildDividendSummary, dividendRowsToTimelinePoints, groupTimelinePointsByYear } from '../../../lib/companyTimeline/adapter';
import { useDividendHistory } from '../../../lib/hooks/useDividendHistory';
import { CompanyTimeline } from '../timeline/CompanyTimeline';

interface CompanyDividendsTabProps {
    ticker: string;
    locale: string;
}

function formatVnd(value: number | null, locale: string) {
    if (value === null || !Number.isFinite(value)) return '-';
    return `${value.toLocaleString(locale, { maximumFractionDigits: 0 })} d`;
}

function formatPercent(value: number | null) {
    if (value === null || !Number.isFinite(value)) return '-';
    return `${value.toFixed(2)}%`;
}

export function CompanyDividendsTab({ ticker, locale }: CompanyDividendsTabProps) {
    const { dividends, isLoading, error } = useDividendHistory(ticker, { enabled: Boolean(ticker), limit: 200 });
    const summary = useMemo(() => buildDividendSummary(dividends), [dividends]);
    const timelineGroups = useMemo(() => {
        return groupTimelinePointsByYear(dividendRowsToTimelinePoints(dividends));
    }, [dividends]);

    return (
        <div className="space-y-5">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <div className="border border-[#2a2a2a] bg-[#111111] p-4">
                    <div className="text-xs font-bold uppercase text-[#8f8f8f]">Tong tien mat</div>
                    <div className="mt-2 font-mono text-lg font-bold text-[#f1f1f1]">{formatVnd(summary.totalCashVnd, locale)}</div>
                </div>
                <div className="border border-[#2a2a2a] bg-[#111111] p-4">
                    <div className="text-xs font-bold uppercase text-[#8f8f8f]">Yield gan nhat</div>
                    <div className="mt-2 font-mono text-lg font-bold text-[#00c087]">{formatPercent(summary.latestYieldPct)}</div>
                </div>
                <div className="border border-[#2a2a2a] bg-[#111111] p-4">
                    <div className="text-xs font-bold uppercase text-[#8f8f8f]">Co tuc gan nhat</div>
                    <div className="mt-2 font-mono text-lg font-bold text-[#f1f1f1]">{formatVnd(summary.latestCashVnd, locale)}</div>
                </div>
                <div className="border border-[#2a2a2a] bg-[#111111] p-4">
                    <div className="text-xs font-bold uppercase text-[#8f8f8f]">Ngay GDKHQ gan nhat</div>
                    <div className="mt-2 font-mono text-lg font-bold text-[#f1f1f1]">{summary.latestExrightDate || '-'}</div>
                </div>
            </div>

            <CompanyTimeline
                groups={timelineGroups}
                isLoading={isLoading}
                error={error}
                emptyTitle="Chua co du lieu co tuc tien mat"
                emptyDescription="He thong chi hien thi co tuc khi co dong du lieu cash_dividend_yield cho ma nay."
            />
        </div>
    );
}
```

- [ ] **Step 2: Run TypeScript build**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected:

```text
✓ built
```

- [ ] **Step 3: Commit task 4**

```powershell
git add frontend/src/components/company/tabs/CompanyDividendsTab.tsx
git commit -m "feat: add company dividends tab"
```

---

### Task 5: Build Dedicated Corporate Events Tab

**Files:**

- Create: `frontend/src/components/company/tabs/CompanyCorporateEventsTab.tsx`

- [ ] **Step 1: Create corporate events tab component**

Create `frontend/src/components/company/tabs/CompanyCorporateEventsTab.tsx`:

```tsx
import { useMemo, useState } from 'react';
import { eventRowsToTimelinePoints, groupTimelinePointsByYear } from '../../../lib/companyTimeline/adapter';
import { useCompanyEvents } from '../../../lib/hooks/useCompanyEvents';
import { CompanyTimeline } from '../timeline/CompanyTimeline';

interface CompanyCorporateEventsTabProps {
    ticker: string;
}

const EVENT_FILTERS = [
    { label: 'Tat ca', types: [] as string[], priceAdjusting: null as boolean | null },
    { label: 'Dieu chinh gia', types: [] as string[], priceAdjusting: true },
    { label: 'Co tuc / phat hanh', types: ['cash_dividend', 'stock_dividend', 'bonus_issue', 'rights_issue'], priceAdjusting: null },
    { label: 'DHDCD', types: ['agm', 'egm'], priceAdjusting: null },
];

export function CompanyCorporateEventsTab({ ticker }: CompanyCorporateEventsTabProps) {
    const [activeFilter, setActiveFilter] = useState(0);
    const filter = EVENT_FILTERS[activeFilter];
    const { events, isLoading, error } = useCompanyEvents(ticker, {
        enabled: Boolean(ticker),
        limit: 200,
        types: filter.types,
        priceAdjusting: filter.priceAdjusting,
    });
    const timelinePoints = useMemo(() => eventRowsToTimelinePoints(events), [events]);
    const timelineGroups = useMemo(() => groupTimelinePointsByYear(timelinePoints), [timelinePoints]);
    const priceAdjustingCount = timelinePoints.filter((point) => point.isPriceAdjusting).length;

    return (
        <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-2">
                {EVENT_FILTERS.map((item, index) => (
                    <button
                        key={item.label}
                        type="button"
                        onClick={() => setActiveFilter(index)}
                        className={`border px-3 py-1.5 text-xs font-bold ${
                            activeFilter === index
                                ? 'border-[#ffb800] bg-[#ffb800] text-[#0a0a0a]'
                                : 'border-[#2a2a2a] bg-[#111111] text-[#d8d8d8] hover:bg-[#1a1c1c]'
                        }`}
                    >
                        {item.label}
                    </button>
                ))}
                <div className="ml-auto grid grid-cols-2 gap-2 text-xs">
                    <div className="border border-[#2a2a2a] bg-[#111111] px-3 py-1.5">
                        <span className="text-[#8f8f8f]">Tong su kien: </span>
                        <span className="font-mono font-bold text-[#f1f1f1]">{timelinePoints.length}</span>
                    </div>
                    <div className="border border-[#2a2a2a] bg-[#111111] px-3 py-1.5">
                        <span className="text-[#8f8f8f]">Dieu chinh gia: </span>
                        <span className="font-mono font-bold text-[#ffb800]">{priceAdjustingCount}</span>
                    </div>
                </div>
            </div>

            <CompanyTimeline
                groups={timelineGroups}
                isLoading={isLoading}
                error={error}
                emptyTitle="Chua co su kien doanh nghiep"
                emptyDescription="Khong co dong company_event_timeline phu hop voi bo loc hien tai."
            />
        </div>
    );
}
```

- [ ] **Step 2: Run TypeScript build**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected:

```text
✓ built
```

- [ ] **Step 3: Commit task 5**

```powershell
git add frontend/src/components/company/tabs/CompanyCorporateEventsTab.tsx
git commit -m "feat: add company corporate events tab"
```

---

### Task 6: Wire New Tabs Into Company Detail As Top-Level Tabs

**Files:**

- Modify: `frontend/src/pages/CompanyDetail.tsx`
- Modify: `frontend/src/lib/i18n/translations.ts`

- [ ] **Step 1: Import new tab components**

In `frontend/src/pages/CompanyDetail.tsx`, add imports near other company component imports:

```ts
import { CompanyDividendsTab } from '../components/company/tabs/CompanyDividendsTab';
import { CompanyCorporateEventsTab } from '../components/company/tabs/CompanyCorporateEventsTab';
```

- [ ] **Step 2: Extend top-level company tab type**

Change:

```ts
type CompanyTab = 'chart' | 'financials' | 'health' | 'profile';
```

To:

```ts
type CompanyTab = 'chart' | 'financials' | 'health' | 'dividends' | 'events' | 'profile';
```

- [ ] **Step 3: Add top-level tab entries**

In the `tabs` array, place the new tabs before `profile`:

```tsx
const tabs = [
    { id: 'chart', labelFull: t('company.chartView', language) || 'Xem bieu do', labelMobile: language === 'vi' ? <span>Xem<br />bieu do</span> : t('company.chartView', language) || 'Chart' },
    { id: 'financials', labelFull: t('company.financials', language) || 'Financials', labelMobile: language === 'vi' ? <span>Bao cao<br />tai chinh</span> : t('company.financials', language) || 'Financials' },
    { id: 'health', labelFull: healthTabLabel, labelMobile: language === 'vi' ? <span>Danh gia<br />suc khoe</span> : healthTabLabel },
    { id: 'dividends', labelFull: t('company.dividends', language) || 'Co tuc', labelMobile: t('company.dividends', language) || 'Co tuc' },
    { id: 'events', labelFull: t('company.corporateEvents', language) || 'Su kien doanh nghiep', labelMobile: language === 'vi' ? <span>Su kien<br />DN</span> : t('company.corporateEvents', language) || 'Events' },
    { id: 'profile', labelFull: t('company.profile', language) || 'Profile', labelMobile: language === 'vi' ? <span>Ho so<br />doanh nghiep</span> : t('company.profile', language) || 'Profile' },
];
```

Preserve existing localized labels if the file already contains readable Vietnamese strings. The important behavior is that `dividends` and `events` are in the page-level `tabs` array, not inside `profileSubTab`.

- [ ] **Step 4: Render dividends tab**

Add this block after the health block and before the profile block:

```tsx
{!chartOnly && activeTab === 'dividends' && (
    <CompanyDividendsTab ticker={ticker} locale={locale} />
)}
```

- [ ] **Step 5: Render corporate events tab**

Add this block after dividends and before profile:

```tsx
{!chartOnly && activeTab === 'events' && (
    <CompanyCorporateEventsTab ticker={ticker} />
)}
```

- [ ] **Step 6: Add translation keys**

In `frontend/src/lib/i18n/translations.ts`, add keys to the company/product translation block:

```ts
'company.dividends': { vi: 'Co tuc', en: 'Dividends', cn: '股息', tw: '股息' },
'company.corporateEvents': { vi: 'Su kien doanh nghiep', en: 'Corporate Events', cn: '公司事件', tw: '公司事件' },
```

- [ ] **Step 7: Run TypeScript build**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected:

```text
✓ built
```

- [ ] **Step 8: Commit task 6**

```powershell
git add frontend/src/pages/CompanyDetail.tsx frontend/src/lib/i18n/translations.ts
git commit -m "feat: add dividend and event company tabs"
```

---

### Task 7: Runtime Smoke And Visual Verification

**Files:**

- Verify only: no planned source edits.

- [ ] **Step 1: Verify backend endpoints for a symbol with known event data**

Run:

```powershell
Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8000/api/v1/companies/VIC/events/?limit=3" | Select-Object -ExpandProperty Content
```

Expected:

```text
JSON array containing event_type values such as agm or bonus_issue
```

- [ ] **Step 2: Verify dividend endpoint empty state input**

Run:

```powershell
Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8000/api/v1/companies/VIC/dividends/?limit=3" | Select-Object -ExpandProperty Content
```

Expected:

```text
[]
```

This confirms the dividends tab must render its empty state for `VIC`.

- [ ] **Step 3: Capture company page screenshot**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB
npx.cmd -y playwright screenshot "http://127.0.0.1:5173/stocks/VIC" ".playwright-cli/company-events-tabs-check.png" --viewport-size=1440,900 --wait-for-timeout=5000
```

Expected:

```text
Capturing screenshot into .playwright-cli\company-events-tabs-check.png
```

Open the screenshot and verify:

- The top-level company tab row contains `Co tuc`.
- The top-level company tab row contains `Su kien doanh nghiep`.
- `Giao dich` is absent from the top-level company tab row.
- `Ho so doanh nghiep` does not contain `Co tuc` or `Su kien doanh nghiep` as sub-tabs.

- [ ] **Step 4: Remove screenshot artifact after review**

Run:

```powershell
Remove-Item -LiteralPath ".playwright-cli\company-events-tabs-check.png" -ErrorAction SilentlyContinue
```

- [ ] **Step 5: Final verification**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npx.cmd -y tsx tests/companyTimeline.test.ts
npx.cmd -y tsx tests/drawingHistory.test.ts
npm.cmd run build
```

Expected:

```text
company timeline adapter behavior ok
drawingHistory behavior ok
✓ built
```

- [ ] **Step 6: Commit runtime verification notes if source changed during smoke**

If smoke reveals a source issue and a source fix is made, commit the fixed files:

```powershell
git add frontend/src
git commit -m "fix: polish company timeline tabs"
```

If no source issue is found, do not create a commit for runtime artifacts.

---

## Self-Review

Spec coverage:

- Separate top-level tabs are covered by Task 6.
- No profile sub-tab use is enforced by Task 6 Step 3 and Task 7 Step 3.
- Dividend actual yield uses `yield_pct` from `/dividends/` in Tasks 1 and 4.
- Corporate event timeline uses `/events/` in Tasks 2 and 5.
- Visual timeline by year is covered by Tasks 1, 3, 4, and 5.
- Empty dividend data for `VIC` is covered by Task 4 and Task 7.

Placeholder scan:

- The plan contains no placeholder tokens or unspecified implementation steps.

Type consistency:

- `DividendApiItem`, `CompanyEventApiItem`, `CompanyTimelinePoint`, and `CompanyTimelineYearGroup` are defined in Task 1 and used consistently by later tasks.
- `CompanyDividendsTab` receives `ticker` and `locale`.
- `CompanyCorporateEventsTab` receives `ticker`.
