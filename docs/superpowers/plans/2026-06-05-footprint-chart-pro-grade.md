# Footprint Chart Pro-Grade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a dedicated Statistics sub-tab named `Footprint` that renders a pro-grade trade footprint workspace for Vietnam equity symbols using matched trade data.

**Architecture:** De-risk Lightweight Charts v5 custom rendering first with mock data, then add a robust backend aggregation endpoint from `public.intraday_raw_ledata`, then connect real data into the tab. The footprint renderer owns cells, POC highlights, imbalance markers, and delta footer in one custom series so all vertical and horizontal geometry stays synchronized.

**Tech Stack:** Django REST Framework, PostgreSQL raw SQL, React 19, TypeScript, React Query, Lightweight Charts v5 custom series, canvas via `fancy-canvas`.

---

## Decisions Locked In

- Add a fourth Statistics tab: `Footprint`.
- Use Lightweight Charts v5 `addCustomSeries`, not ECharts.
- Use raw `match_price` from `public.intraday_raw_ledata` for Phase 1 aggregation.
- Return `price_step` from the backend for frontend cell-height and grouping logic.
- Render delta inside `FootprintRenderer.draw()`, not as a separate `HistogramSeries`.
- Do not call the feature `Order Book Chart`; the data is matched trades, so use `Trade Footprint`.
- Do not add a separate `1D` footprint mode label. Use:
  - `15m` mode for true time x price footprint.
  - `session` mode for a single full-session footprint bar with buy/sell volume by price.
- Do not use Playwright screenshot comparison for canvas correctness. Use build checks, backend tests, data transform tests, manual visual QA, and optional canvas smoke checks.
- Keep chart code in two core files until the renderer grows too large:
  - `frontend/src/lib/charts/footprint/footprintTypes.ts`
  - `frontend/src/lib/charts/footprint/FootprintSeries.ts`

## File Map

### Backend

- Create `backend/clawdata/footprint_queries.py`
  - Param validation.
  - Latest date lookup.
  - Timezone-safe footprint aggregation.
  - OHLC per bucket.
  - POC and VAH/VAL calculation.
  - `15m` and `session` modes.
- Modify `backend/clawdata/views.py`
  - Add `FootprintView`.
- Modify `backend/clawdata/urls.py`
  - Add `statistics/footprint/`.
- Modify `backend/clawdata/tests.py`
  - Add unit tests for params, value area, response-empty behavior, and helper calculations.

### Frontend

- Create `frontend/src/lib/charts/footprint/footprintTypes.ts`
  - Shared API/chart types.
- Create `frontend/src/lib/charts/footprint/FootprintSeries.ts`
  - Lightweight Charts custom pane view and renderer.
- Create `frontend/src/lib/api/statisticsFootprint.ts`
  - API client.
- Create `frontend/src/lib/hooks/useFootprint.ts`
  - React Query hook.
- Create `frontend/src/components/statistics/FootprintTab.tsx`
  - Dedicated tab workspace.
- Create `frontend/src/components/statistics/FootprintToolbar.tsx`
  - Symbol/date/mode/interval/display controls.
- Create `frontend/src/components/statistics/FootprintProfilePanel.tsx`
  - Session POC/VAH/VAL/profile/stats panel.
- Modify `frontend/src/pages/StatisticsPage.tsx`
  - Add lazy-loaded `Footprint` tab.

---

## Backend Response Contract

Endpoint:

```text
GET /api/v1/statistics/footprint/?symbol=FPT&date=2026-06-05&mode=15m&interval=15
GET /api/v1/statistics/footprint/?symbol=FPT&date=2026-06-05&mode=session
```

Response when data exists:

```json
{
  "symbol": "FPT",
  "date": "2026-06-05",
  "mode": "15m",
  "interval_minutes": 15,
  "price_step": 100,
  "bars": [
    {
      "time": "2026-06-05T09:15:00+07:00",
      "open": 75500,
      "high": 75900,
      "low": 75000,
      "close": 75300,
      "buy_volume": 820000,
      "sell_volume": 910000,
      "total_volume": 1730000,
      "delta": -90000,
      "poc_price": 75300,
      "cells": [
        {
          "price": 75300,
          "buy": 71300,
          "sell": 108000,
          "total": 179300,
          "delta": -36700,
          "imbalance": "sell"
        }
      ]
    }
  ],
  "session_profile": {
    "poc_price": 75300,
    "vah": 75600,
    "val": 75100,
    "buy_volume": 1200000,
    "sell_volume": 1400000,
    "total_volume": 2600000,
    "delta": -200000,
    "profile": [
      {
        "price": 75300,
        "buy": 71300,
        "sell": 108000,
        "total": 179300,
        "delta": -36700,
        "imbalance": "sell"
      }
    ]
  }
}
```

Response when no data exists:

```json
{
  "symbol": "XYZ",
  "date": "2026-06-05",
  "mode": "15m",
  "interval_minutes": 15,
  "price_step": null,
  "bars": [],
  "session_profile": null
}
```

---

## Task 1: LWC Custom Series Spike With Mock Data

**Purpose:** De-risk the hardest part first: Lightweight Charts v5 custom series geometry, text rendering, autoscale, and zoom behavior.

**Files:**
- Create: `frontend/src/lib/charts/footprint/footprintTypes.ts`
- Create: `frontend/src/lib/charts/footprint/FootprintSeries.ts`
- Create: `frontend/src/components/statistics/FootprintTab.tsx`
- Modify: `frontend/src/pages/StatisticsPage.tsx`

- [ ] **Step 1: Create shared footprint types**

Create `frontend/src/lib/charts/footprint/footprintTypes.ts`:

```ts
import type { Time } from 'lightweight-charts'

export type FootprintMode = '15m' | 'session'
export type FootprintImbalance = 'buy' | 'sell' | 'neutral'

export interface FootprintCell {
    price: number
    buy: number
    sell: number
    total: number
    delta: number
    imbalance: FootprintImbalance
}

export interface FootprintBar {
    time: string
    open: number
    high: number
    low: number
    close: number
    buy_volume: number
    sell_volume: number
    total_volume: number
    delta: number
    poc_price: number | null
    cells: FootprintCell[]
}

export interface FootprintProfile {
    poc_price: number | null
    vah: number | null
    val: number | null
    buy_volume: number
    sell_volume: number
    total_volume: number
    delta: number
    profile: FootprintCell[]
}

export interface FootprintResponse {
    symbol: string
    date: string | null
    mode: FootprintMode
    interval_minutes: number
    price_step: number | null
    bars: FootprintBar[]
    session_profile: FootprintProfile | null
}

export interface FootprintSeriesData {
    time: Time
    open: number
    high: number
    low: number
    close: number
    buyVolume: number
    sellVolume: number
    totalVolume: number
    delta: number
    pocPrice: number | null
    priceStep: number
    cells: FootprintCell[]
}

export interface FootprintSeriesOptions {
    cellBuyColor: string
    cellSellColor: string
    cellNeutralColor: string
    buyTextColor: string
    sellTextColor: string
    pocFillColor: string
    deltaPositiveColor: string
    deltaNegativeColor: string
    gridColor: string
    textColor: string
    fontFamily: string
    minTextCellWidth: number
    minTextCellHeight: number
    imbalanceRatio: number
    showCellText: boolean
    showDeltaFooter: boolean
    showImbalance: boolean
}
```

- [ ] **Step 2: Implement a compilable custom series skeleton**

Create `frontend/src/lib/charts/footprint/FootprintSeries.ts`:

```ts
import type {
    CustomData,
    CustomSeriesOptions,
    ICustomSeriesPaneRenderer,
    ICustomSeriesPaneView,
    PaneRendererCustomData,
    Time,
} from 'lightweight-charts'
import type { CanvasRenderingTarget2D } from 'fancy-canvas'
import type { FootprintSeriesData, FootprintSeriesOptions } from './footprintTypes'

type FootprintCustomData = CustomData<Time> & FootprintSeriesData
type FootprintCustomOptions = CustomSeriesOptions & FootprintSeriesOptions

export const defaultFootprintOptions: FootprintCustomOptions = {
    cellBuyColor: 'rgba(0, 200, 83, 0.26)',
    cellSellColor: 'rgba(255, 59, 48, 0.26)',
    cellNeutralColor: 'rgba(80, 80, 80, 0.24)',
    buyTextColor: '#b7f7cd',
    sellTextColor: '#ffb3ad',
    pocFillColor: 'rgba(255, 184, 0, 0.32)',
    deltaPositiveColor: '#00c853',
    deltaNegativeColor: '#ff3b30',
    gridColor: 'rgba(148, 163, 184, 0.22)',
    textColor: '#e2e2e2',
    fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
    minTextCellWidth: 42,
    minTextCellHeight: 12,
    imbalanceRatio: 2.5,
    showCellText: true,
    showDeltaFooter: true,
    showImbalance: true,
    title: '',
    visible: true,
    lastValueVisible: false,
    priceLineVisible: false,
    priceLineSource: 0,
    priceLineWidth: 1,
    priceLineColor: '',
    priceLineStyle: 2,
    baseLineVisible: false,
    baseLineWidth: 1,
    baseLineColor: '#2a2a2a',
    baseLineStyle: 0,
    priceFormat: {
        type: 'price',
        precision: 0,
        minMove: 1,
    },
}

export class FootprintPaneView implements ICustomSeriesPaneView<Time, FootprintCustomData, FootprintCustomOptions> {
    private rendererInstance = new FootprintRenderer()

    renderer(): ICustomSeriesPaneRenderer {
        return this.rendererInstance
    }

    update(data: PaneRendererCustomData<Time, FootprintCustomData>, seriesOptions: FootprintCustomOptions): void {
        this.rendererInstance.update(data, seriesOptions)
    }

    priceValueBuilder(plotRow: FootprintCustomData): number[] {
        return [plotRow.low, plotRow.high, plotRow.close]
    }

    isWhitespace(data: FootprintCustomData | { time: Time }): data is { time: Time } {
        return !('cells' in data)
    }

    defaultOptions(): FootprintCustomOptions {
        return defaultFootprintOptions
    }
}

class FootprintRenderer implements ICustomSeriesPaneRenderer {
    private data: PaneRendererCustomData<Time, FootprintCustomData> | null = null
    private options: FootprintCustomOptions = defaultFootprintOptions

    update(data: PaneRendererCustomData<Time, FootprintCustomData>, options: FootprintCustomOptions): void {
        this.data = data
        this.options = options
    }

    draw(target: CanvasRenderingTarget2D, priceToCoordinate: (price: number) => number | null): void {
        const data = this.data
        if (!data || !data.visibleRange) return

        target.useBitmapCoordinateSpace((scope) => {
            const ctx = scope.context
            const hRatio = scope.horizontalPixelRatio
            const vRatio = scope.verticalPixelRatio
            const from = Math.max(0, data.visibleRange!.from)
            const to = Math.min(data.bars.length, data.visibleRange!.to)
            const effectiveBarSpacing = data.barSpacing * data.conflationFactor
            const columnWidth = Math.max(4, effectiveBarSpacing * 0.86)

            ctx.font = `${Math.max(9, Math.floor(10 * vRatio))}px ${this.options.fontFamily}`
            ctx.textBaseline = 'middle'

            for (let i = from; i < to; i += 1) {
                const item = data.bars[i]
                const bar = item.originalData
                const xCenter = item.x * hRatio
                const xLeft = Math.round(xCenter - columnWidth * hRatio / 2)
                const width = Math.max(2, Math.round(columnWidth * hRatio))

                this.drawCells(ctx, bar, xLeft, width, vRatio, priceToCoordinate)
                if (this.options.showDeltaFooter) {
                    this.drawDeltaFooter(ctx, bar, xLeft, width, vRatio, priceToCoordinate)
                }
            }
        })
    }

    private drawCells(
        ctx: CanvasRenderingContext2D,
        bar: FootprintCustomData,
        xLeft: number,
        width: number,
        vRatio: number,
        priceToCoordinate: (price: number) => number | null
    ): void {
        const maxTotal = Math.max(1, ...bar.cells.map((cell) => cell.total))
        for (const cell of bar.cells) {
            const yTopRaw = priceToCoordinate(cell.price + bar.priceStep / 2)
            const yBottomRaw = priceToCoordinate(cell.price - bar.priceStep / 2)
            if (yTopRaw === null || yBottomRaw === null) continue

            const yTop = Math.round(Math.min(yTopRaw, yBottomRaw) * vRatio)
            const yBottom = Math.round(Math.max(yTopRaw, yBottomRaw) * vRatio)
            const height = Math.max(1, yBottom - yTop)
            const alpha = Math.max(0.18, Math.min(0.9, cell.total / maxTotal))

            ctx.fillStyle = this.cellColor(cell, alpha)
            ctx.fillRect(xLeft, yTop, width, height)

            if (bar.pocPrice === cell.price) {
                ctx.fillStyle = this.options.pocFillColor
                ctx.fillRect(xLeft, yTop, width, height)
            }

            ctx.strokeStyle = this.options.gridColor
            ctx.strokeRect(xLeft, yTop, width, height)

            if (this.options.showCellText && width >= this.options.minTextCellWidth && height >= this.options.minTextCellHeight * vRatio) {
                this.drawCellText(ctx, cell, xLeft, yTop, width, height)
            }
        }
    }

    private drawCellText(ctx: CanvasRenderingContext2D, cell: FootprintCustomData['cells'][number], xLeft: number, yTop: number, width: number, height: number): void {
        const midY = yTop + height / 2
        ctx.fillStyle = this.options.sellTextColor
        ctx.textAlign = 'left'
        ctx.fillText(compactVolume(cell.sell), xLeft + 3, midY, width / 2 - 4)
        ctx.fillStyle = this.options.buyTextColor
        ctx.textAlign = 'right'
        ctx.fillText(compactVolume(cell.buy), xLeft + width - 3, midY, width / 2 - 4)
    }

    private drawDeltaFooter(
        ctx: CanvasRenderingContext2D,
        bar: FootprintCustomData,
        xLeft: number,
        width: number,
        vRatio: number,
        priceToCoordinate: (price: number) => number | null
    ): void {
        const yRaw = priceToCoordinate(bar.low)
        if (yRaw === null) return
        const y = Math.round(yRaw * vRatio + 8 * vRatio)
        ctx.fillStyle = bar.delta >= 0 ? this.options.deltaPositiveColor : this.options.deltaNegativeColor
        ctx.fillRect(xLeft, y, width, Math.max(3, Math.round(4 * vRatio)))
    }

    private cellColor(cell: FootprintCustomData['cells'][number], alpha: number): string {
        if (cell.delta > 0) return `rgba(0, 200, 83, ${alpha})`
        if (cell.delta < 0) return `rgba(255, 59, 48, ${alpha})`
        return this.options.cellNeutralColor
    }
}

function compactVolume(value: number): string {
    if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
    if (Math.abs(value) >= 1_000) return `${Math.round(value / 1_000)}K`
    return String(Math.round(value))
}
```

- [ ] **Step 3: Create mock Footprint tab using the custom series**

Create `frontend/src/components/statistics/FootprintTab.tsx` with this initial mock-data shell. Later tasks replace mock data with `useFootprint`.

```tsx
import { useEffect, useMemo, useRef } from 'react'
import { CandlestickSeries, ColorType, createChart, type IChartApi, type ISeriesApi, type UTCTimestamp } from 'lightweight-charts'
import { FootprintPaneView } from '../../lib/charts/footprint/FootprintSeries'
import type { FootprintSeriesData } from '../../lib/charts/footprint/footprintTypes'

function mockFootprintData(): FootprintSeriesData[] {
    const base = Math.floor(new Date('2026-06-05T09:15:00+07:00').getTime() / 1000) as UTCTimestamp
    return [0, 1, 2].map((index) => {
        const low = 75000 + index * 100
        const cells = [0, 1, 2, 3, 4].map((offset) => {
            const price = low + offset * 100
            const buy = 12_000 + index * 4_000 + offset * 2_000
            const sell = 18_000 + index * 2_000 + (4 - offset) * 3_000
            return {
                price,
                buy,
                sell,
                total: buy + sell,
                delta: buy - sell,
                imbalance: buy > sell * 2.5 ? 'buy' as const : sell > buy * 2.5 ? 'sell' as const : 'neutral' as const,
            }
        })
        const high = low + 400
        return {
            time: (base + index * 15 * 60) as UTCTimestamp,
            open: low + 100,
            high,
            low,
            close: low + 300,
            buyVolume: cells.reduce((sum, cell) => sum + cell.buy, 0),
            sellVolume: cells.reduce((sum, cell) => sum + cell.sell, 0),
            totalVolume: cells.reduce((sum, cell) => sum + cell.total, 0),
            delta: cells.reduce((sum, cell) => sum + cell.delta, 0),
            pocPrice: cells.reduce((best, cell) => cell.total > best.total ? cell : best, cells[0]).price,
            priceStep: 100,
            cells,
        }
    })
}

export default function FootprintTab() {
    const containerRef = useRef<HTMLDivElement | null>(null)
    const chartRef = useRef<IChartApi | null>(null)
    const footprintSeriesRef = useRef<ISeriesApi<'Custom'> | null>(null)
    const mockData = useMemo(() => mockFootprintData(), [])

    useEffect(() => {
        const container = containerRef.current
        if (!container) return

        const chart = createChart(container, {
            height: container.clientHeight || 560,
            layout: {
                background: { type: ColorType.Solid, color: '#0a0a0a' },
                textColor: '#d5c4ab',
            },
            grid: {
                vertLines: { color: 'rgba(148, 163, 184, 0.16)' },
                horzLines: { color: 'rgba(148, 163, 184, 0.16)' },
            },
            rightPriceScale: {
                borderColor: '#2a2a2a',
                minimumWidth: 58,
            },
            timeScale: {
                borderColor: '#2a2a2a',
                timeVisible: true,
                secondsVisible: false,
            },
        })

        const candleSeries = chart.addSeries(CandlestickSeries, {
            upColor: 'rgba(0, 200, 83, 0.34)',
            downColor: 'rgba(255, 59, 48, 0.34)',
            wickUpColor: 'rgba(0, 200, 83, 0.55)',
            wickDownColor: 'rgba(255, 59, 48, 0.55)',
            borderVisible: false,
        })
        candleSeries.setData(mockData.map((bar) => ({
            time: bar.time,
            open: bar.open,
            high: bar.high,
            low: bar.low,
            close: bar.close,
        })))

        const footprintSeries = chart.addCustomSeries(new FootprintPaneView())
        footprintSeries.setData(mockData)
        footprintSeriesRef.current = footprintSeries
        chartRef.current = chart

        const resize = () => chart.applyOptions({ width: container.clientWidth, height: container.clientHeight || 560 })
        resize()
        const observer = new ResizeObserver(resize)
        observer.observe(container)
        chart.timeScale().fitContent()

        return () => {
            observer.disconnect()
            chart.remove()
            chartRef.current = null
            footprintSeriesRef.current = null
        }
    }, [mockData])

    return (
        <div className="flex h-full min-h-0 flex-col bg-[#0a0a0a]">
            <div className="flex h-[38px] shrink-0 items-center border-b border-[#2a2a2a] bg-[#111111] px-3 text-xs text-[#d5c4ab]">
                Trade Footprint spike - mock data
            </div>
            <div ref={containerRef} className="min-h-0 flex-1" />
        </div>
    )
}
```

- [ ] **Step 4: Add Footprint as a fourth Statistics tab**

Modify `frontend/src/pages/StatisticsPage.tsx`:

```tsx
import { Activity, AlertTriangle, BarChart3, CandlestickChart, Grid3X3 } from 'lucide-react'
import { lazy, Suspense, useState } from 'react'

const FootprintTab = lazy(() => import('../components/statistics/FootprintTab'))

type StatisticsSubTab = 'microstructure' | 'moneyflow' | 'derivatives' | 'footprint'

const tabs = [
    { key: 'microstructure' as const, icon: Activity },
    { key: 'moneyflow' as const, icon: BarChart3 },
    { key: 'derivatives' as const, icon: CandlestickChart },
    { key: 'footprint' as const, icon: Grid3X3 },
]
```

Add labels for `footprint` in the existing local label object:

```ts
footprint: 'Footprint'
```

Render:

```tsx
{activeTab === 'footprint' && (
    <Suspense fallback={<div className="p-4 text-xs text-[#d5c4ab]">Loading footprint...</div>}>
        <FootprintTab />
    </Suspense>
)}
```

- [ ] **Step 5: Verify spike**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected:

```text
tsc -b && vite build
✓ built
```

Manual verification:

- Open `/statistics`.
- Switch to `Footprint`.
- Confirm mock cells render.
- Zoom in: text visible.
- Zoom out: text remains clipped, no runtime error.
- Price autoscale includes all footprint cells.

---

## Task 2: Backend Footprint Query and Pure Tests

**Purpose:** Build deterministic server-side aggregation with timezone-safe buckets and testable helper functions.

**Files:**
- Create: `backend/clawdata/footprint_queries.py`
- Modify: `backend/clawdata/tests.py`

- [ ] **Step 1: Add tests for params and value area**

Modify `backend/clawdata/tests.py` and add:

```python
from clawdata.footprint_queries import (
    FootprintParams,
    calculate_value_area,
    detect_price_step,
)


class FootprintParamsTests(SimpleTestCase):
    def test_requires_symbol(self):
        with self.assertRaises(ValueError):
            FootprintParams.from_query({})

    def test_defaults_to_15m(self):
        params = FootprintParams.from_query({'symbol': 'fpt'})
        self.assertEqual(params.symbol, 'FPT')
        self.assertEqual(params.mode, '15m')
        self.assertEqual(params.interval_minutes, 15)

    def test_accepts_session_mode(self):
        params = FootprintParams.from_query({'symbol': 'FPT', 'mode': 'session'})
        self.assertEqual(params.mode, 'session')

    def test_rejects_invalid_interval(self):
        with self.assertRaises(ValueError):
            FootprintParams.from_query({'symbol': 'FPT', 'interval': '7'})


class FootprintMathTests(SimpleTestCase):
    def test_detect_price_step_prefers_smallest_common_difference(self):
        self.assertEqual(detect_price_step([23900, 23950, 24000, 24050]), 50)
        self.assertEqual(detect_price_step([75500, 75600, 75700]), 100)

    def test_calculate_value_area_returns_poc_vah_val(self):
        profile = [
            {'price': 100, 'total': 10},
            {'price': 101, 'total': 50},
            {'price': 102, 'total': 30},
            {'price': 103, 'total': 10},
        ]
        result = calculate_value_area(profile, coverage=0.7)
        self.assertEqual(result['poc_price'], 101)
        self.assertEqual(result['val'], 101)
        self.assertEqual(result['vah'], 102)
```

- [ ] **Step 2: Run tests to confirm missing module failure**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.tests.FootprintParamsTests clawdata.tests.FootprintMathTests -v2
```

Expected: FAIL because `clawdata.footprint_queries` does not exist.

- [ ] **Step 3: Implement param parsing and pure helpers**

Create `backend/clawdata/footprint_queries.py`:

```python
from dataclasses import dataclass
from math import gcd
from typing import Any, Literal

from django.db import connection

FootprintMode = Literal['15m', 'session']
VALID_INTERVALS = frozenset({5, 10, 15, 30})


@dataclass(frozen=True)
class FootprintParams:
    symbol: str
    date: str | None = None
    mode: FootprintMode = '15m'
    interval_minutes: int = 15

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'FootprintParams':
        symbol = _blank_to_none(query.get('symbol'))
        if not symbol:
            raise ValueError('symbol is required')

        mode = (_blank_to_none(query.get('mode')) or '15m').lower()
        if mode not in {'15m', 'session'}:
            raise ValueError('mode must be one of: 15m, session')

        interval_raw = _blank_to_none(query.get('interval')) or '15'
        try:
            interval = int(interval_raw)
        except ValueError as exc:
            raise ValueError('interval must be an integer') from exc
        if interval not in VALID_INTERVALS:
            raise ValueError('interval must be one of: 5, 10, 15, 30')

        return cls(
            symbol=symbol.upper(),
            date=_blank_to_none(query.get('date')),
            mode=mode,  # type: ignore[arg-type]
            interval_minutes=interval,
        )


def detect_price_step(prices: list[int | float]) -> int | None:
    normalized = sorted({int(round(float(price))) for price in prices if price is not None})
    diffs = [b - a for a, b in zip(normalized, normalized[1:]) if b > a]
    if not diffs:
        return None
    step = diffs[0]
    for diff in diffs[1:]:
        step = gcd(step, diff)
    return max(step, 1)


def calculate_value_area(profile: list[dict[str, Any]], coverage: float = 0.7) -> dict[str, int | float | None]:
    rows = sorted(profile, key=lambda row: row['price'])
    if not rows:
        return {'poc_price': None, 'vah': None, 'val': None}

    total = sum(float(row.get('total') or 0) for row in rows)
    if total <= 0:
        poc = rows[0]['price']
        return {'poc_price': poc, 'vah': poc, 'val': poc}

    poc_index = max(range(len(rows)), key=lambda idx: float(rows[idx].get('total') or 0))
    included = {poc_index}
    running = float(rows[poc_index].get('total') or 0)
    left = poc_index - 1
    right = poc_index + 1
    target = total * coverage

    while running < target and (left >= 0 or right < len(rows)):
        left_vol = float(rows[left].get('total') or 0) if left >= 0 else -1
        right_vol = float(rows[right].get('total') or 0) if right < len(rows) else -1
        if right_vol >= left_vol:
            included.add(right)
            running += max(right_vol, 0)
            right += 1
        else:
            included.add(left)
            running += max(left_vol, 0)
            left -= 1

    prices = [rows[idx]['price'] for idx in included]
    return {
        'poc_price': rows[poc_index]['price'],
        'vah': max(prices),
        'val': min(prices),
    }


def _blank_to_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
```

- [ ] **Step 4: Run tests**

Run the same test command.

Expected: PASS.

---

## Task 3: Backend Aggregation Endpoint

**Purpose:** Add real data aggregation from `intraday_raw_ledata` for both `15m` and `session`.

**Files:**
- Modify: `backend/clawdata/footprint_queries.py`
- Modify: `backend/clawdata/views.py`
- Modify: `backend/clawdata/urls.py`
- Modify: `backend/clawdata/tests.py`

- [ ] **Step 1: Add fetch function to `footprint_queries.py`**

Append functions:

```python
def fetch_footprint(params: FootprintParams) -> dict[str, Any]:
    session_date = params.date or _fetch_latest_date(params.symbol)
    if session_date is None:
        return _empty_response(params, None, None)

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        if params.mode == 'session':
            bars, all_prices = _fetch_session_bar(cursor, params.symbol, session_date)
        else:
            bars, all_prices = _fetch_interval_bars(cursor, params.symbol, session_date, params.interval_minutes)

    price_step = detect_price_step(all_prices)
    profile = _build_session_profile(bars)

    return {
        'symbol': params.symbol,
        'date': _date_to_string(session_date),
        'mode': params.mode,
        'interval_minutes': params.interval_minutes,
        'price_step': price_step,
        'bars': bars,
        'session_profile': profile,
    }


def _fetch_latest_date(symbol: str) -> Any:
    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT max(session_date) FROM public.intraday_raw_ledata WHERE symbol = %s',
            [symbol],
        )
        row = cursor.fetchone()
    return row[0] if row else None


def _fetch_interval_bars(cursor, symbol: str, session_date: Any, interval_minutes: int) -> tuple[list[dict], list[float]]:
    cursor.execute(
        """
        WITH ticks AS (
            SELECT
                symbol,
                session_date,
                trunc_time,
                match_price::numeric AS match_price,
                match_vol::numeric AS match_vol,
                match_type,
                (
                    date_trunc('minute', trunc_time AT TIME ZONE 'Asia/Ho_Chi_Minh')
                    - ((EXTRACT(MINUTE FROM trunc_time AT TIME ZONE 'Asia/Ho_Chi_Minh')::int %% %s) * INTERVAL '1 minute')
                ) AS local_bar_time
            FROM public.intraday_raw_ledata
            WHERE symbol = %s
              AND session_date = %s
              AND match_price IS NOT NULL
              AND match_vol IS NOT NULL
        ),
        ohlc AS (
            SELECT DISTINCT local_bar_time,
                FIRST_VALUE(match_price) OVER (PARTITION BY local_bar_time ORDER BY trunc_time ASC) AS open,
                MAX(match_price) OVER (PARTITION BY local_bar_time) AS high,
                MIN(match_price) OVER (PARTITION BY local_bar_time) AS low,
                FIRST_VALUE(match_price) OVER (PARTITION BY local_bar_time ORDER BY trunc_time DESC) AS close
            FROM ticks
        ),
        cells AS (
            SELECT
                local_bar_time,
                match_price AS price,
                SUM(CASE WHEN match_type = 'b' THEN match_vol ELSE 0 END) AS buy,
                SUM(CASE WHEN match_type = 's' THEN match_vol ELSE 0 END) AS sell,
                SUM(match_vol) AS total
            FROM ticks
            GROUP BY local_bar_time, match_price
        )
        SELECT
            o.local_bar_time,
            o.open, o.high, o.low, o.close,
            c.price, c.buy, c.sell, c.total
        FROM ohlc o
        JOIN cells c ON c.local_bar_time = o.local_bar_time
        ORDER BY o.local_bar_time, c.price
        """,
        [interval_minutes, symbol, session_date],
    )
    return _rows_to_bars(cursor.fetchall())


def _fetch_session_bar(cursor, symbol: str, session_date: Any) -> tuple[list[dict], list[float]]:
    cursor.execute(
        """
        WITH ticks AS (
            SELECT
                trunc_time,
                match_price::numeric AS match_price,
                match_vol::numeric AS match_vol,
                match_type,
                min(trunc_time AT TIME ZONE 'Asia/Ho_Chi_Minh') OVER () AS local_bar_time
            FROM public.intraday_raw_ledata
            WHERE symbol = %s
              AND session_date = %s
              AND match_price IS NOT NULL
              AND match_vol IS NOT NULL
        ),
        ohlc AS (
            SELECT DISTINCT local_bar_time,
                FIRST_VALUE(match_price) OVER (ORDER BY trunc_time ASC) AS open,
                MAX(match_price) OVER () AS high,
                MIN(match_price) OVER () AS low,
                FIRST_VALUE(match_price) OVER (ORDER BY trunc_time DESC) AS close
            FROM ticks
        ),
        cells AS (
            SELECT
                local_bar_time,
                match_price AS price,
                SUM(CASE WHEN match_type = 'b' THEN match_vol ELSE 0 END) AS buy,
                SUM(CASE WHEN match_type = 's' THEN match_vol ELSE 0 END) AS sell,
                SUM(match_vol) AS total
            FROM ticks
            GROUP BY local_bar_time, match_price
        )
        SELECT
            o.local_bar_time,
            o.open, o.high, o.low, o.close,
            c.price, c.buy, c.sell, c.total
        FROM ohlc o
        JOIN cells c ON c.local_bar_time = o.local_bar_time
        ORDER BY c.price
        """,
        [symbol, session_date],
    )
    return _rows_to_bars(cursor.fetchall())
```

Add these helper functions in the same file:

```python
def _rows_to_bars(rows: list[tuple]) -> tuple[list[dict], list[float]]:
    by_time: dict[Any, dict[str, Any]] = {}
    all_prices: list[float] = []
    for local_bar_time, open_price, high, low, close, price, buy, sell, total in rows:
        key = local_bar_time
        bar = by_time.setdefault(key, {
            'time': _date_to_string(local_bar_time),
            'open': _number_to_float(open_price),
            'high': _number_to_float(high),
            'low': _number_to_float(low),
            'close': _number_to_float(close),
            'buy_volume': 0.0,
            'sell_volume': 0.0,
            'total_volume': 0.0,
            'delta': 0.0,
            'poc_price': None,
            'cells': [],
        })
        cell = _cell_payload(price, buy, sell, total)
        bar['cells'].append(cell)
        bar['buy_volume'] += cell['buy']
        bar['sell_volume'] += cell['sell']
        bar['total_volume'] += cell['total']
        bar['delta'] += cell['delta']
        all_prices.append(cell['price'])

    bars = list(by_time.values())
    for bar in bars:
        if bar['cells']:
            poc_cell = max(bar['cells'], key=lambda item: item['total'])
            bar['poc_price'] = poc_cell['price']
            bar['cells'].sort(key=lambda item: item['price'])
    return bars, all_prices


def _build_session_profile(bars: list[dict]) -> dict[str, Any] | None:
    if not bars:
        return None
    by_price: dict[float, dict[str, Any]] = {}
    for bar in bars:
        for cell in bar['cells']:
            price = cell['price']
            target = by_price.setdefault(price, {
                'price': price,
                'buy': 0.0,
                'sell': 0.0,
                'total': 0.0,
                'delta': 0.0,
                'imbalance': 'neutral',
            })
            target['buy'] += cell['buy']
            target['sell'] += cell['sell']
            target['total'] += cell['total']
            target['delta'] += cell['delta']

    profile = sorted(by_price.values(), key=lambda item: item['price'])
    for cell in profile:
        cell['imbalance'] = _imbalance(cell['buy'], cell['sell'])
    value_area = calculate_value_area(profile)
    buy_volume = sum(cell['buy'] for cell in profile)
    sell_volume = sum(cell['sell'] for cell in profile)
    return {
        'poc_price': value_area['poc_price'],
        'vah': value_area['vah'],
        'val': value_area['val'],
        'buy_volume': buy_volume,
        'sell_volume': sell_volume,
        'total_volume': buy_volume + sell_volume,
        'delta': buy_volume - sell_volume,
        'profile': profile,
    }


def _cell_payload(price: Any, buy: Any, sell: Any, total: Any) -> dict[str, Any]:
    buy_value = _number_to_float(buy) or 0.0
    sell_value = _number_to_float(sell) or 0.0
    total_value = _number_to_float(total) or buy_value + sell_value
    return {
        'price': _number_to_float(price),
        'buy': buy_value,
        'sell': sell_value,
        'total': total_value,
        'delta': buy_value - sell_value,
        'imbalance': _imbalance(buy_value, sell_value),
    }


def _imbalance(buy: float, sell: float, ratio: float = 2.5) -> str:
    if sell > 0 and buy / sell >= ratio:
        return 'buy'
    if buy > 0 and sell / buy >= ratio:
        return 'sell'
    return 'neutral'


def _empty_response(params: FootprintParams, session_date: Any, price_step: int | None) -> dict[str, Any]:
    return {
        'symbol': params.symbol,
        'date': _date_to_string(session_date),
        'mode': params.mode,
        'interval_minutes': params.interval_minutes,
        'price_step': price_step,
        'bars': [],
        'session_profile': None,
    }


def _date_to_string(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, 'isoformat') else str(value)


def _number_to_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)
```

- [ ] **Step 2: Add view**

Modify `backend/clawdata/views.py` imports:

```python
from .footprint_queries import FootprintParams, fetch_footprint
```

Add:

```python
class FootprintView(APIView):
    permission_classes = []

    def get(self, request):
        try:
            params = FootprintParams.from_query(request.query_params)
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=400)

        return Response(fetch_footprint(params))
```

- [ ] **Step 3: Add URL**

Modify `backend/clawdata/urls.py` imports and urlpatterns:

```python
from clawdata.views import FootprintView

path('statistics/footprint/', FootprintView.as_view(), name='statistics-footprint'),
```

- [ ] **Step 4: Verify backend**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py test clawdata.tests.FootprintParamsTests clawdata.tests.FootprintMathTests -v2
```

Expected: PASS.

Manual API check with local backend running:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/statistics/footprint/?symbol=FPT&mode=15m&interval=15" | ConvertTo-Json -Depth 6
```

Expected:

- `bars.length > 0` for FPT on available data.
- `time` values are local Vietnam session times.
- `session_profile.poc_price` is not null.

---

## Task 4: Frontend API Client and Hook

**Files:**
- Create: `frontend/src/lib/api/statisticsFootprint.ts`
- Create: `frontend/src/lib/hooks/useFootprint.ts`

- [ ] **Step 1: Create API client**

Create `frontend/src/lib/api/statisticsFootprint.ts`:

```ts
import { apiClient } from './client'
import type { FootprintMode, FootprintResponse } from '../charts/footprint/footprintTypes'

export interface FootprintParams {
    symbol: string
    date?: string
    mode?: FootprintMode
    interval?: number
}

export async function fetchFootprint(params: FootprintParams): Promise<FootprintResponse> {
    const response = await apiClient.get<FootprintResponse>('/statistics/footprint/', {
        params: {
            symbol: params.symbol,
            ...(params.date ? { date: params.date } : {}),
            ...(params.mode ? { mode: params.mode } : {}),
            ...(params.interval ? { interval: params.interval } : {}),
        },
    })
    return response.data
}
```

- [ ] **Step 2: Create hook**

Create `frontend/src/lib/hooks/useFootprint.ts`:

```ts
import { useQuery } from '@tanstack/react-query'
import { fetchFootprint } from '../api/statisticsFootprint'
import type { FootprintMode } from '../charts/footprint/footprintTypes'

export function useFootprint(symbol: string | null, date?: string, mode: FootprintMode = '15m', interval = 15) {
    return useQuery({
        queryKey: ['statistics-footprint', symbol, date, mode, interval],
        queryFn: () => fetchFootprint({ symbol: symbol!, date, mode, interval }),
        enabled: !!symbol,
        staleTime: 60_000,
    })
}
```

- [ ] **Step 3: Verify frontend build**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected: PASS.

---

## Task 5: Connect Real Data to Footprint Tab

**Files:**
- Modify: `frontend/src/components/statistics/FootprintTab.tsx`
- Create: `frontend/src/components/statistics/FootprintToolbar.tsx`
- Create: `frontend/src/components/statistics/FootprintProfilePanel.tsx`

- [ ] **Step 1: Add toolbar component**

Create `frontend/src/components/statistics/FootprintToolbar.tsx`:

```tsx
import type { FootprintMode } from '../../lib/charts/footprint/footprintTypes'

export function FootprintToolbar({
    symbol,
    date,
    mode,
    interval,
    showText,
    onSymbolChange,
    onDateChange,
    onModeChange,
    onIntervalChange,
    onShowTextChange,
}: {
    symbol: string
    date: string
    mode: FootprintMode
    interval: number
    showText: boolean
    onSymbolChange: (value: string) => void
    onDateChange: (value: string) => void
    onModeChange: (value: FootprintMode) => void
    onIntervalChange: (value: number) => void
    onShowTextChange: (value: boolean) => void
}) {
    return (
        <div className="flex h-[38px] shrink-0 items-center gap-2 border-b border-[#2a2a2a] bg-[#111111] px-3 text-xs">
            <input
                value={symbol}
                onChange={(event) => onSymbolChange(event.target.value.toUpperCase())}
                className="h-[24px] w-[92px] border border-[#2a2a2a] bg-[#0a0a0a] px-2 font-mono text-[#e2e2e2] outline-none"
                placeholder="Symbol"
            />
            <input
                type="date"
                value={date}
                onChange={(event) => onDateChange(event.target.value)}
                className="h-[24px] border border-[#2a2a2a] bg-[#0a0a0a] px-2 text-[#e2e2e2] outline-none"
            />
            <select value={mode} onChange={(event) => onModeChange(event.target.value as FootprintMode)} className="h-[24px] border border-[#2a2a2a] bg-[#0a0a0a] px-2 text-[#e2e2e2] outline-none">
                <option value="15m">Time footprint</option>
                <option value="session">Session footprint</option>
            </select>
            <select value={interval} onChange={(event) => onIntervalChange(Number(event.target.value))} disabled={mode === 'session'} className="h-[24px] border border-[#2a2a2a] bg-[#0a0a0a] px-2 text-[#e2e2e2] outline-none disabled:opacity-40">
                <option value={5}>5m</option>
                <option value={10}>10m</option>
                <option value={15}>15m</option>
                <option value={30}>30m</option>
            </select>
            <label className="ml-auto flex items-center gap-1 text-[#d5c4ab]">
                <input type="checkbox" checked={showText} onChange={(event) => onShowTextChange(event.target.checked)} />
                Cell text
            </label>
        </div>
    )
}
```

- [ ] **Step 2: Add profile panel**

Create `frontend/src/components/statistics/FootprintProfilePanel.tsx`:

```tsx
import type { FootprintProfile } from '../../lib/charts/footprint/footprintTypes'

function compact(value: number | null | undefined): string {
    if (value === null || value === undefined) return '-'
    if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
    if (Math.abs(value) >= 1_000) return `${Math.round(value / 1_000)}K`
    return String(Math.round(value))
}

export function FootprintProfilePanel({ profile }: { profile: FootprintProfile | null }) {
    if (!profile) {
        return (
            <aside className="w-[260px] shrink-0 border-l border-[#2a2a2a] bg-[#0d0d0d] p-3 text-xs text-[#888]">
                No session profile.
            </aside>
        )
    }

    const maxTotal = Math.max(1, ...profile.profile.map((row) => row.total))

    return (
        <aside className="w-[260px] shrink-0 border-l border-[#2a2a2a] bg-[#0d0d0d]">
            <div className="border-b border-[#2a2a2a] px-3 py-2 text-xs font-semibold text-[#ffb800]">Session profile</div>
            <div className="grid grid-cols-2 gap-2 p-3 text-[11px]">
                <Metric label="POC" value={profile.poc_price?.toLocaleString() || '-'} tone="accent" />
                <Metric label="VAH / VAL" value={`${profile.vah?.toLocaleString() || '-'} / ${profile.val?.toLocaleString() || '-'}`} />
                <Metric label="Buy" value={compact(profile.buy_volume)} tone="positive" />
                <Metric label="Sell" value={compact(profile.sell_volume)} tone="negative" />
                <Metric label="Delta" value={compact(profile.delta)} tone={profile.delta >= 0 ? 'positive' : 'negative'} />
                <Metric label="Volume" value={compact(profile.total_volume)} />
            </div>
            <div className="max-h-[calc(100vh-300px)] overflow-auto border-t border-[#2a2a2a] p-2">
                {profile.profile.slice().reverse().map((row) => (
                    <div key={row.price} className="grid grid-cols-[58px_1fr_52px] items-center gap-2 py-0.5 text-[10px]">
                        <span className={row.price === profile.poc_price ? 'font-bold text-[#ffb800]' : 'text-[#d5c4ab]'}>
                            {row.price.toLocaleString()}
                        </span>
                        <div className="h-[7px] bg-[#222]">
                            <div
                                className={row.delta >= 0 ? 'h-full bg-[#00c853]' : 'h-full bg-[#ff3b30]'}
                                style={{ width: `${Math.max(4, row.total / maxTotal * 100)}%` }}
                            />
                        </div>
                        <span className="text-right font-mono text-[#e2e2e2]">{compact(row.total)}</span>
                    </div>
                ))}
            </div>
        </aside>
    )
}

function Metric({ label, value, tone = 'neutral' }: { label: string; value: string; tone?: 'positive' | 'negative' | 'neutral' | 'accent' }) {
    return (
        <div className="border border-[#2a2a2a] bg-[#0a0a0a] px-2 py-1.5">
            <div className="text-[10px] text-[#888]">{label}</div>
            <div className={`mt-0.5 font-mono font-bold ${
                tone === 'positive' ? 'text-[#00c853]' :
                tone === 'negative' ? 'text-[#ff3b30]' :
                tone === 'accent' ? 'text-[#ffb800]' : 'text-[#e2e2e2]'
            }`}>
                {value}
            </div>
        </div>
    )
}
```

- [ ] **Step 3: Convert API response to custom series data**

Inside `FootprintTab.tsx`, add:

```ts
function toSeriesData(response: FootprintResponse): FootprintSeriesData[] {
    const priceStep = response.price_step || 1
    return response.bars.map((bar) => ({
        time: Math.floor(new Date(bar.time).getTime() / 1000) as UTCTimestamp,
        open: bar.open,
        high: bar.high,
        low: bar.low,
        close: bar.close,
        buyVolume: bar.buy_volume,
        sellVolume: bar.sell_volume,
        totalVolume: bar.total_volume,
        delta: bar.delta,
        pocPrice: bar.poc_price,
        priceStep,
        cells: bar.cells,
    }))
}
```

- [ ] **Step 4: Wire hook to chart**

Use `useFootprint(symbol, date || undefined, mode, interval)` and call `footprintSeriesRef.current.setData(toSeriesData(data))` when data changes.

- [ ] **Step 5: Empty state**

If `data?.bars.length === 0`, render:

```tsx
<div className="flex h-full items-center justify-center text-xs text-[#888]">
    No matched-trade footprint data for this symbol/date.
</div>
```

- [ ] **Step 6: Verify**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected: PASS.

Manual:

- `FPT` renders real data.
- `mode=session` shows one footprint column with the full-session ladder.
- `mode=15m` shows multiple columns.

---

## Task 6: Renderer Quality and Performance Pass

**Files:**
- Modify: `frontend/src/lib/charts/footprint/FootprintSeries.ts`

- [ ] **Step 1: Add culling and text LOD**

Ensure renderer:

- Uses `data.visibleRange.from/to`.
- Skips text when `width < minTextCellWidth`.
- Skips text when `height < minTextCellHeight`.
- Draws cell backgrounds even when text is hidden.
- Draws delta footer in the same renderer.

- [ ] **Step 2: Add imbalance marker**

In `drawCells`, after cell rect:

```ts
if (this.options.showImbalance) {
    const buyDominant = cell.sell > 0 && cell.buy / cell.sell >= this.options.imbalanceRatio
    const sellDominant = cell.buy > 0 && cell.sell / cell.buy >= this.options.imbalanceRatio
    if (buyDominant || sellDominant) {
        ctx.fillStyle = buyDominant ? this.options.deltaPositiveColor : this.options.deltaNegativeColor
        const markerWidth = Math.max(2, Math.floor(width * 0.08))
        ctx.fillRect(buyDominant ? xLeft + width - markerWidth : xLeft, yTop, markerWidth, height)
    }
}
```

- [ ] **Step 3: Add volume-intensity scaling**

Use per-bar `maxTotal` for cell alpha and keep alpha within `0.18..0.9`.

- [ ] **Step 4: Verify performance manually**

Manual cases:

- FPT latest date, `15m`.
- HPG or MBB latest date, `15m`.
- Symbol with many price levels.
- Toggle cell text off and confirm pan/zoom is smoother.

Acceptance:

- No visible freeze on pan/zoom.
- Text disappears when zoomed out.
- POC and delta footer remain visible.

---

## Task 7: Backend and Frontend Verification

**Files:**
- No new files.

- [ ] **Step 1: Backend checks**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py test clawdata -v2
```

Expected: PASS.

- [ ] **Step 2: Frontend build**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected: PASS. Existing Vite chunk-size warning is acceptable.

- [ ] **Step 3: API smoke checks**

With local backend running:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/statistics/footprint/?symbol=FPT&mode=15m&interval=15" | Select-Object symbol,date,mode,interval_minutes,price_step
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/statistics/footprint/?symbol=FPT&mode=session" | Select-Object symbol,date,mode,price_step
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/statistics/footprint/?symbol=NO_SUCH_SYMBOL&mode=15m" | ConvertTo-Json -Depth 4
```

Expected:

- FPT returns non-empty bars.
- `NO_SUCH_SYMBOL` returns `200` with `bars: []`.

- [ ] **Step 4: Manual visual QA**

Open local web:

```text
http://127.0.0.1:5173/statistics
```

Verify:

- Tab `Footprint` is present.
- Default symbol loads.
- Symbol input updates chart.
- Date picker updates chart.
- `Time footprint` mode shows many columns.
- `Session footprint` mode shows one full-session column.
- Interval selector is disabled in `session` mode.
- POC row is amber.
- Positive/negative delta footer is visible.
- Price scale and time scale pan/zoom feel like the existing LWC chart.

---

## Scope Deliberately Excluded From This Plan

- Order-book depth footprint.
- Bid/ask queue reconstruction.
- Passive absorption detection.
- Merging big-order VWAP prices into footprint cells.
- Whale overlay markers.
- Multi-day session footprint comparison.
- Playwright screenshot diff for canvas pixels.

These should be added after the base Footprint workspace is stable.

## Self-Review

- The plan adds a dedicated Footprint tab as requested.
- The plan accepts the critique: LWC spike first, two chart files, delta in renderer, no screenshot-diff QA, no misleading `1D` label.
- The backend contract has empty `200` responses for normal no-data cases.
- Time bucketing is explicitly timezone-safe.
- Tests cover param validation and value-area math before endpoint wiring.
- No ECharts dependency is introduced.
