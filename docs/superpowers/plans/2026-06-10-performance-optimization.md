# Performance Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Giảm initial page load time (bundle splitting) và API response latency (Redis caching) mà không thay đổi tính năng.

**Architecture:** Frontend code splitting + React Query optimization + Backend Redis caching layer

**Tech Stack:** React.lazy/Suspense, Vite manualChunks, React Query defaults, Django Redis cache, redis-py

---

## File Structure

| Action | File | Responsibility |
|--------|------|----------------|
| Modify | `frontend/vite.config.ts` | Manual chunks + build optimization |
| Modify | `frontend/src/App.tsx` | Route-level lazy loading |
| Modify | `frontend/src/lib/hooks/useDailyCandles.ts` | Migrate to React Query |
| Modify | `frontend/src/lib/hooks/useHealthScore.ts` | Migrate to React Query |
| Modify | `frontend/src/lib/hooks/useFinancialReports.ts` | Migrate to React Query |
| Create | `backend/clawdata/cache.py` | Cache decorator + utilities |
| Modify | `backend/config/settings.py` | Redis cache config |
| Modify | `backend/requirements.txt` | Add django-redis |
| Modify | `backend/clawdata/views.py` | Apply cache decorators |

---

### Task 1: Frontend Route-Level Code Splitting

**Files:**
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: Add lazy imports and Suspense**

Replace all static page imports with `React.lazy()` and wrap Routes with `Suspense`:

```tsx
import { lazy, Suspense, useEffect } from 'react'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useAuthStore } from './lib/store/authStore'
import { useWatchlistStore } from './lib/store/watchlistStore'
import TerminalLayout from './components/layout/TerminalLayout'
import './index.css'

const Screener = lazy(() => import('./pages/Screener'))
const CompanyDetail = lazy(() => import('./pages/CompanyDetail'))
const MarketPage = lazy(() => import('./pages/MarketPage'))
const StatisticsPage = lazy(() => import('./pages/StatisticsPage'))
const MacroPage = lazy(() => import('./pages/MacroPage'))
const PolicyPage = lazy(() => import('./pages/PolicyPage'))
const Login = lazy(() => import('./pages/Login'))
const Register = lazy(() => import('./pages/Register'))
const Profile = lazy(() => import('./pages/Profile'))
const ForgotPassword = lazy(() => import('./pages/ForgotPassword'))
const ChangePassword = lazy(() => import('./pages/ChangePassword'))
```

In the `App` component, wrap `<Routes>` with `<Suspense>`:

```tsx
<TerminalLayout>
  <Suspense fallback={
    <div className="flex items-center justify-center h-full">
      <div className="animate-spin h-6 w-6 border-2 border-primary border-t-transparent rounded-full" />
    </div>
  }>
    <Routes>
      {/* all routes unchanged */}
    </Routes>
  </Suspense>
</TerminalLayout>
```

- [ ] **Step 2: Verify build**

Run: `cd frontend && npm run build`
Expected: Multiple JS chunks in output instead of single 1.3MB file. No TypeScript errors.

- [ ] **Step 3: Verify dev server works**

Run: `cd frontend && npm run dev -- --host 127.0.0.1 --port 5173`
Open http://127.0.0.1:5173/ — page loads with brief loading spinner, then content appears.
Navigate between pages — each triggers a new chunk load.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/App.tsx
git commit -m "perf: add route-level code splitting with React.lazy"
```

---

### Task 2: Vite Manual Chunks Configuration

**Files:**
- Modify: `frontend/vite.config.ts`

- [ ] **Step 1: Add build.rollupOptions with manualChunks**

```ts
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          'vendor-react': ['react', 'react-dom', 'react-router-dom'],
          'vendor-charts': ['lightweight-charts', 'recharts'],
          'vendor-radix': [
            '@radix-ui/react-accordion',
            '@radix-ui/react-alert-dialog',
            '@radix-ui/react-checkbox',
            '@radix-ui/react-collapsible',
            '@radix-ui/react-dialog',
            '@radix-ui/react-dropdown-menu',
            '@radix-ui/react-hover-card',
            '@radix-ui/react-label',
            '@radix-ui/react-menubar',
            '@radix-ui/react-navigation-menu',
            '@radix-ui/react-popover',
            '@radix-ui/react-progress',
            '@radix-ui/react-radio-group',
            '@radix-ui/react-scroll-area',
            '@radix-ui/react-select',
            '@radix-ui/react-separator',
            '@radix-ui/react-slider',
            '@radix-ui/react-slot',
            '@radix-ui/react-switch',
            '@radix-ui/react-tabs',
            '@radix-ui/react-toggle',
            '@radix-ui/react-toggle-group',
            '@radix-ui/react-tooltip',
          ],
          'vendor-data': ['@tanstack/react-query', '@tanstack/react-table', 'zustand', 'axios'],
        },
      },
    },
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/media': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
```

- [ ] **Step 2: Run build and verify chunk sizes**

Run: `cd frontend && npm run build`

Expected output should show multiple chunks:
- `vendor-react-*.js` — ~150 kB
- `vendor-charts-*.js` — ~400 kB (loaded only on chart pages)
- `vendor-radix-*.js` — ~100 kB
- `vendor-data-*.js` — ~50 kB
- Page chunks — 20-80 kB each
- No single chunk > 500 kB warning

- [ ] **Step 3: Verify no runtime errors**

Run dev server, open browser, navigate all pages:
- `/` (Screener)
- `/market`
- `/stocks/VNM` (CompanyDetail)
- `/statistics`
- `/macro`
- `/policy`

All pages render correctly with no console errors.

- [ ] **Step 4: Commit**

```bash
git add frontend/vite.config.ts
git commit -m "perf: configure Vite manual chunks for vendor splitting"
```

---

### Task 3: React Query Global Defaults

**Files:**
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: Configure QueryClient with optimized defaults**

Replace the bare `new QueryClient()` with:

```tsx
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5 * 60 * 1000,      // 5 minutes — most data is EOD
      gcTime: 30 * 60 * 1000,         // keep unused data 30 min before GC
      refetchOnWindowFocus: false,     // don't refetch on alt-tab
      refetchOnReconnect: false,       // don't refetch on network reconnect
      retry: 1,                        // single retry on failure
    },
  },
})
```

- [ ] **Step 2: Verify no behavior change**

Run dev server, open Screener page. Switch tabs, come back — data should NOT refetch.
Navigate to CompanyDetail, go back to Screener — data loads instantly from cache.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/App.tsx
git commit -m "perf: set React Query global defaults (5min stale, no refetchOnFocus)"
```

---

### Task 4: Migrate useDailyCandles to React Query

**Files:**
- Modify: `frontend/src/lib/hooks/useDailyCandles.ts`

- [ ] **Step 1: Rewrite hook using useQuery + useInfiniteQuery pattern**

Replace the entire file with:

```ts
import { useQuery, useInfiniteQuery } from '@tanstack/react-query';
import { buildApiUrl } from '../api/base';

export interface DailyCandle {
    id: number;
    ticker: string;
    date: string;
    open: number;
    high: number;
    low: number;
    close: number;
    volume: number;
    price_type?: 'adjusted' | 'unadjusted';
    price_unit?: string;
    adjustment_factor?: number | null;
    adjustment_policy?: string | null;
    adjustment_quality?: string | null;
    adjustment_version?: string | null;
}

interface UseDailyCandlesOptions {
    ticker: string;
    batchSize?: number;
    fromDate?: string;
    toDate?: string;
    priceMode?: 'adjusted' | 'unadjusted';
    includeAdjustmentMeta?: boolean;
    allowPartial?: boolean;
}

interface UseDailyCandlesResult {
    candles: DailyCandle[];
    isLoading: boolean;
    isLoadingMore: boolean;
    hasMore: boolean;
    error: string | null;
    refetch: () => void;
    loadMore: () => void;
}

async function fetchCandles(
    ticker: string,
    params: {
        batchSize: number;
        toDate?: string;
        fromDate?: string;
        priceMode: string;
        includeAdjustmentMeta: boolean;
        allowPartial: boolean;
    }
): Promise<DailyCandle[]> {
    const searchParams = new URLSearchParams();
    searchParams.append('limit', String(params.batchSize));
    if (params.fromDate) searchParams.append('from_date', params.fromDate);
    if (params.toDate) searchParams.append('to_date', params.toDate);
    if (params.priceMode !== 'adjusted') searchParams.append('price', params.priceMode);
    if (params.includeAdjustmentMeta) searchParams.append('include_adjustment_meta', '1');
    if (params.allowPartial) searchParams.append('allow_partial', '1');

    const res = await fetch(`${buildApiUrl(`/companies/${ticker}/daily-candles/`)}?${searchParams}`);
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    const data = await res.json();
    return Array.isArray(data) ? data : [];
}

export function useDailyCandles(options: UseDailyCandlesOptions): UseDailyCandlesResult {
    const {
        ticker,
        batchSize = 300,
        fromDate,
        toDate,
        priceMode = 'adjusted',
        includeAdjustmentMeta = false,
        allowPartial = false,
    } = options;

    const {
        data,
        isLoading,
        isFetchingNextPage,
        hasNextPage,
        error,
        refetch,
        fetchNextPage,
    } = useInfiniteQuery({
        queryKey: ['daily-candles', ticker, { batchSize, fromDate, toDate, priceMode, includeAdjustmentMeta, allowPartial }],
        queryFn: async ({ pageParam }) => {
            return fetchCandles(ticker, {
                batchSize,
                fromDate,
                toDate: pageParam || toDate,
                priceMode,
                includeAdjustmentMeta,
                allowPartial,
            });
        },
        initialPageParam: toDate as string | undefined,
        getNextPageParam: (lastPage) => {
            if (lastPage.length < batchSize) return undefined;
            const oldest = lastPage[lastPage.length - 1]?.date;
            if (!oldest) return undefined;
            const d = new Date(oldest);
            d.setDate(d.getDate() - 1);
            return d.toISOString().split('T')[0];
        },
        enabled: !!ticker,
        staleTime: 4 * 60 * 60 * 1000, // 4 hours — EOD data
    });

    // Flatten pages and reverse to chronological order
    const candles = (data?.pages ?? []).flatMap(page => page).reverse();

    return {
        candles,
        isLoading,
        isLoadingMore: isFetchingNextPage,
        hasMore: !!hasNextPage,
        error: error ? (error instanceof Error ? error.message : 'Unknown error') : null,
        refetch: () => { refetch(); },
        loadMore: () => { fetchNextPage(); },
    };
}
```

- [ ] **Step 2: Verify CompanyDetail chart still works**

Open http://127.0.0.1:5173/stocks/VNM — chart should render with candle data.
Click "Load More" if visible — older data should append.
Navigate away and back — data loads instantly from cache.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/lib/hooks/useDailyCandles.ts
git commit -m "perf: migrate useDailyCandles to React Query useInfiniteQuery"
```

---

### Task 5: Migrate useHealthScore to React Query

**Files:**
- Modify: `frontend/src/lib/hooks/useHealthScore.ts`

- [ ] **Step 1: Rewrite hook using useQuery**

Replace the entire file with:

```ts
import { useQuery } from '@tanstack/react-query';
import { buildApiUrl } from '../api/base';
import type { HealthScoreData } from '../../components/company/HealthScoreCard';

interface UseHealthScoreOptions {
    ticker: string;
    periodType?: 'quarterly' | 'yearly';
    year?: number | null;
    period?: string | null;
    enabled?: boolean;
}

interface AvailablePeriod {
    year: number;
    period: string;
}

interface UseHealthScoreResult {
    data: HealthScoreData | null;
    isLoading: boolean;
    error: string | null;
    availablePeriods: AvailablePeriod[];
    periodsLoading: boolean;
    refetch: () => void;
}

async function fetchHealthScore(
    ticker: string,
    periodType: string,
    year: number | null,
    period: string | null,
): Promise<HealthScoreData | null> {
    const params = new URLSearchParams({ period_type: periodType });
    if (year) params.set('year', String(year));
    if (period && periodType === 'quarterly') params.set('period', period);

    const res = await fetch(buildApiUrl(`/companies/${ticker}/health-score/?${params.toString()}`));
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
}

async function fetchPeriods(ticker: string, periodType: string): Promise<AvailablePeriod[]> {
    const params = new URLSearchParams({ period_type: periodType });
    const res = await fetch(buildApiUrl(`/companies/${ticker}/health-score-periods/?${params.toString()}`));
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
}

export function useHealthScore(options: UseHealthScoreOptions): UseHealthScoreResult {
    const {
        ticker,
        periodType = 'quarterly',
        year = null,
        period = null,
        enabled = true,
    } = options;

    const periodsQuery = useQuery({
        queryKey: ['health-score-periods', ticker, periodType],
        queryFn: () => fetchPeriods(ticker, periodType),
        enabled: !!ticker && enabled,
        staleTime: 6 * 60 * 60 * 1000, // 6 hours — quarterly data
    });

    const scoreQuery = useQuery({
        queryKey: ['health-score', ticker, periodType, year, period],
        queryFn: () => fetchHealthScore(ticker, periodType, year, period),
        enabled: !!ticker && enabled,
        staleTime: 6 * 60 * 60 * 1000, // 6 hours
    });

    return {
        data: scoreQuery.data ?? null,
        isLoading: scoreQuery.isLoading,
        error: scoreQuery.error ? (scoreQuery.error instanceof Error ? scoreQuery.error.message : 'Unknown error') : null,
        availablePeriods: periodsQuery.data ?? [],
        periodsLoading: periodsQuery.isLoading,
        refetch: () => { scoreQuery.refetch(); },
    };
}
```

- [ ] **Step 2: Verify HealthScore card renders on CompanyDetail**

Open http://127.0.0.1:5173/stocks/VNM — health score radar card should display.
Switch period dropdown — data updates.
Navigate away and back — instant from cache.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/lib/hooks/useHealthScore.ts
git commit -m "perf: migrate useHealthScore to React Query"
```

---

### Task 6: Migrate useFinancialReports to React Query

**Files:**
- Modify: `frontend/src/lib/hooks/useFinancialReports.ts`

- [ ] **Step 1: Rewrite hook using useQuery**

Replace the entire file with:

```ts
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
```

- [ ] **Step 2: Verify financial reports render on CompanyDetail**

Open http://127.0.0.1:5173/stocks/VNM — switch to financial tab, data should load.
Switch between BCTT/KQKD/CDKT/LCTT tabs — all render correctly.
Navigate away and back — instant from cache.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/lib/hooks/useFinancialReports.ts
git commit -m "perf: migrate useFinancialReports to React Query"
```

---

### Task 7: Optimize Screener useStocks staleTime

**Files:**
- Modify: `frontend/src/lib/hooks/useStocks.ts`

- [ ] **Step 1: Increase staleTime from 10s to 5 minutes**

Data is EOD — refetching every 10s is wasteful. Change `staleTime` in `useStocks`:

```ts
    return useQuery({
        queryKey: ['stocks', params],
        queryFn: () => fetchStocks(params),
        staleTime: 5 * 60 * 1000, // 5 minutes — data updates EOD or per session
    })
```

Also in `useSectors`, increase from 5min to 30min (ICB data rarely changes):

```ts
export function useSectors() {
    return useQuery({
        queryKey: ['sectors'],
        queryFn: fetchSectors,
        staleTime: 30 * 60 * 1000, // 30 minutes — sectors rarely change
    })
}
```

- [ ] **Step 2: Verify Screener behavior**

Open http://127.0.0.1:5173/ — Screener loads normally.
Apply filters (exchange, P/E range, etc.) — data refetches correctly.
Navigate to CompanyDetail and back — Screener data loads instantly from cache.
Wait 5 minutes and switch tabs — data refetches (stale).

- [ ] **Step 3: Commit**

```bash
git add frontend/src/lib/hooks/useStocks.ts
git commit -m "perf: increase Screener staleTime to 5min (data is EOD)"
```

---

### Task 8: Backend Redis Cache Configuration

**Files:**
- Modify: `backend/requirements.txt`
- Modify: `backend/config/settings.py`
- Modify: `backend/.env.example` (add REDIS_URL)

- [ ] **Step 1: Add django-redis to requirements.txt**

Append to `backend/requirements.txt`:

```
django-redis>=5.4.0
```

- [ ] **Step 2: Install the dependency**

Run: `cd C:\Users\phant\PycharmProjects\TRADINGWEB && .\.venv\Scripts\pip.exe install django-redis`

Expected: Successfully installed django-redis-5.x.x

- [ ] **Step 3: Add CACHES config to settings.py**

Add after `DATABASES['default']['CONN_MAX_AGE'] = 600` line in `backend/config/settings.py`:

```python
# Redis Cache
REDIS_URL = os.getenv('REDIS_URL', 'redis://127.0.0.1:6379/0')

CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': REDIS_URL,
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            'IGNORE_EXCEPTIONS': True,  # Graceful fallback if Redis unavailable
            'SOCKET_CONNECT_TIMEOUT': 2,
            'SOCKET_TIMEOUT': 2,
        },
        'KEY_PREFIX': 'tw',
        'TIMEOUT': 300,  # 5 min default TTL
    }
}
```

- [ ] **Step 4: Add REDIS_URL to .env.example**

Append to `.env.example`:

```
# Redis Cache
REDIS_URL=redis://127.0.0.1:6379/0
```

- [ ] **Step 5: Verify Django starts without Redis (graceful fallback)**

Stop Redis if running. Run:
`cd C:\Users\phant\PycharmProjects\TRADINGWEB && .\.venv\Scripts\python.exe backend\manage.py check`

Expected: `System check identified no issues (0 silenced).`
API calls should still work (just uncached).

- [ ] **Step 6: Commit**

```bash
git add backend/requirements.txt backend/config/settings.py .env.example
git commit -m "perf: add Redis cache configuration with graceful fallback"
```

---

### Task 9: Create Cache Utility Module

**Files:**
- Create: `backend/clawdata/cache.py`

- [ ] **Step 1: Create the cache decorator module**

Create `backend/clawdata/cache.py`:

```python
"""
Cache utilities for clawdata API views.

Provides a decorator to cache DRF Response.data at the view level.
Cache keys are built from a prefix + a hash of the relevant request parameters.
"""

import hashlib
import json
import logging
from functools import wraps
from typing import Any, Callable

from django.core.cache import cache

logger = logging.getLogger(__name__)

# TTL constants (seconds)
TTL_ICB = 24 * 60 * 60          # 24 hours — rarely changes
TTL_STOCK_OVERVIEW = 30 * 60    # 30 minutes — updates per session
TTL_COMPANY_DETAIL = 4 * 60 * 60  # 4 hours
TTL_DAILY_CANDLES = 4 * 60 * 60   # 4 hours — EOD data
TTL_HEALTH_SCORE = 6 * 60 * 60    # 6 hours — quarterly data
TTL_FINANCIALS = 6 * 60 * 60      # 6 hours — quarterly data
TTL_INTRADAY = 30 * 60            # 30 minutes
TTL_MACRO = 4 * 60 * 60           # 4 hours — monthly data


def _make_hash(params: dict[str, Any]) -> str:
    """Create a short hash from query parameters for cache key."""
    raw = json.dumps(params, sort_keys=True, default=str)
    return hashlib.md5(raw.encode()).hexdigest()[:12]


def cached_view(prefix: str, ttl: int, key_args: list[str] | None = None):
    """
    Decorator for DRF APIView GET methods.

    Caches Response.data (the serialized payload before DRF renders it).

    Args:
        prefix: Cache key prefix (e.g. 'icb', 'stocks', 'candles')
        ttl: Time-to-live in seconds
        key_args: List of kwargs to include in cache key (e.g. ['ticker']).
                  Query params are always included via hash.

    Usage:
        class MyView(APIView):
            @cached_view('icb', TTL_ICB)
            def get(self, request, ...):
                return Response(data)
    """
    def decorator(view_method: Callable) -> Callable:
        @wraps(view_method)
        def wrapper(self, request, *args, **kwargs):
            # Build cache key
            parts = [prefix]

            # Add URL kwargs (like ticker)
            if key_args:
                for k in key_args:
                    val = kwargs.get(k, '')
                    if val:
                        parts.append(str(val).upper())

            # Add query params hash
            query_dict = dict(request.query_params)
            if query_dict:
                parts.append(_make_hash(query_dict))

            cache_key = f"tw:{':'.join(parts)}"

            # Try cache hit
            cached_data = cache.get(cache_key)
            if cached_data is not None:
                logger.debug('Cache HIT: %s', cache_key)
                from rest_framework.response import Response
                return Response(cached_data)

            # Cache miss — execute view
            logger.debug('Cache MISS: %s', cache_key)
            response = view_method(self, request, *args, **kwargs)

            # Only cache successful responses
            if response.status_code == 200:
                cache.set(cache_key, response.data, ttl)

            return response
        return wrapper
    return decorator
```

- [ ] **Step 2: Verify module imports correctly**

Run: `cd C:\Users\phant\PycharmProjects\TRADINGWEB && .\.venv\Scripts\python.exe -c "from clawdata.cache import cached_view, TTL_ICB; print('OK')"`

Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add backend/clawdata/cache.py
git commit -m "perf: create cache decorator module for clawdata views"
```

---

### Task 10: Apply Cache Decorators to Views

**Files:**
- Modify: `backend/clawdata/views.py`

- [ ] **Step 1: Import cache utilities at top of views.py**

Add after existing imports:

```python
from .cache import (
    cached_view,
    TTL_ICB,
    TTL_STOCK_OVERVIEW,
    TTL_COMPANY_DETAIL,
    TTL_DAILY_CANDLES,
    TTL_HEALTH_SCORE,
    TTL_FINANCIALS,
    TTL_INTRADAY,
    TTL_MACRO,
)
```

- [ ] **Step 2: Add @cached_view to ICB views**

Find the ICB level view (the one serving `/api/v1/icb-level1/` etc.) and decorate its `get` method:

```python
class ClawICBLevelView(APIView):
    permission_classes = []

    @cached_view('icb', TTL_ICB)
    def get(self, request, level):
        ...
```

- [ ] **Step 3: Add @cached_view to ClawStockOverviewView**

```python
class ClawStockOverviewView(APIView):
    permission_classes = []

    @cached_view('stocks', TTL_STOCK_OVERVIEW)
    def get(self, request):
        ...
```

- [ ] **Step 4: Add @cached_view to ClawCompanyDetailView**

```python
class ClawCompanyDetailView(APIView):
    permission_classes = []

    @cached_view('company', TTL_COMPANY_DETAIL, key_args=['ticker'])
    def get(self, request, ticker):
        ...
```

- [ ] **Step 5: Add @cached_view to ClawDailyCandlesView**

```python
class ClawDailyCandlesView(APIView):
    permission_classes = []

    @cached_view('candles', TTL_DAILY_CANDLES, key_args=['ticker'])
    def get(self, request, ticker):
        ...
```

- [ ] **Step 6: Add @cached_view to health score views**

```python
class ClawHealthScoreView(APIView):
    permission_classes = []

    @cached_view('health', TTL_HEALTH_SCORE, key_args=['ticker'])
    def get(self, request, ticker):
        ...

class ClawHealthScorePeriodsView(APIView):
    permission_classes = []

    @cached_view('health-periods', TTL_HEALTH_SCORE, key_args=['ticker'])
    def get(self, request, ticker):
        ...
```

- [ ] **Step 7: Add @cached_view to financial reports view**

```python
class ClawFinancialReportsView(APIView):
    permission_classes = []

    @cached_view('financials', TTL_FINANCIALS)
    def get(self, request):
        ...
```

- [ ] **Step 8: Add @cached_view to intraday and macro views**

```python
class ClawIntradayStatisticsView(APIView):
    permission_classes = []

    @cached_view('intraday', TTL_INTRADAY)
    def get(self, request):
        ...

class ClawMacroHeatmapView(APIView):
    permission_classes = []

    @cached_view('macro', TTL_MACRO)
    def get(self, request):
        ...
```

- [ ] **Step 9: Verify Django starts and API still works**

Run:
```powershell
.\.venv\Scripts\python.exe backend\manage.py check
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000 --noreload
```

Test API:
```powershell
Invoke-WebRequest -Uri http://127.0.0.1:8000/api/v1/icb-level1/ -UseBasicParsing
```

Expected: 200 OK. First call hits DB, second call (within TTL) served from cache.

- [ ] **Step 10: Commit**

```bash
git add backend/clawdata/views.py
git commit -m "perf: apply Redis cache decorators to all clawdata views"
```

---

### Task 11: VPS Redis Installation & Deployment

**Files:**
- Modify: `deploy/direct/` (if systemd service file needs REDIS_URL env)

- [ ] **Step 1: Install Redis on VPS**

SSH into VPS and run:
```bash
sudo apt update && sudo apt install redis-server -y
sudo systemctl enable redis-server
sudo systemctl start redis-server
```

- [ ] **Step 2: Configure Redis for production**

Edit `/etc/redis/redis.conf`:
```
bind 127.0.0.1
maxmemory 256mb
maxmemory-policy allkeys-lru
```

Restart: `sudo systemctl restart redis-server`

- [ ] **Step 3: Verify Redis is running**

```bash
redis-cli ping
```
Expected: `PONG`

- [ ] **Step 4: Add REDIS_URL to production .env on VPS**

```
REDIS_URL=redis://127.0.0.1:6379/0
```

- [ ] **Step 5: Deploy updated backend and restart**

```bash
pip install django-redis
sudo systemctl restart tradingweb-backend
```

- [ ] **Step 6: Verify cache works in production**

```bash
redis-cli keys "tw:*" | head -20
```

Expected: Cache keys appear after first API requests.

- [ ] **Step 7: Commit deploy notes if needed**

```bash
git add deploy/
git commit -m "docs: add Redis setup notes for VPS deployment"
```

---

## Summary

| Task | Impact | Effort |
|------|--------|--------|
| T1: Route-level code splitting | 🔴 High — reduces initial load ~60% | Low |
| T2: Vite manual chunks | 🔴 High — vendor long-term cache | Low |
| T3: React Query global defaults | 🟡 Medium — fewer redundant fetches | Trivial |
| T4: useDailyCandles migration | 🟡 Medium — cache + dedup for charts | Medium |
| T5: useHealthScore migration | 🟡 Medium — cache + dedup | Low |
| T6: useFinancialReports migration | 🟡 Medium — cache + dedup | Low |
| T7: Screener staleTime | 🟡 Medium — eliminate 10s refetch spam | Trivial |
| T8: Redis config | 🟢 Setup — enables T9-T10 | Low |
| T9: Cache decorator module | 🟢 Setup — reusable utility | Low |
| T10: Apply cache to views | 🔴 High — <5ms response for cached | Medium |
| T11: VPS Redis deployment | 🔴 High — production impact | Low |
