# TradingWeb Chart Indicators Tech Stack Research

> **For agentic workers:** This is a research premise and architecture note, not an execution checklist yet. Convert it into an implementation plan only after confirming the desired first release scope for the `Xem bieu do` tab.

**Goal:** Define the best practical tech stack for technical indicators and chart tooling in TradingWeb while avoiding persisted indicator tables in the database.

**Current Context:** TradingWeb already uses React, TypeScript, and `lightweight-charts` v5 for company candles. Historical OHLCV now has an adjusted/unadjusted distinction. Indicators must be computed against the selected price basis and must not mix adjusted and raw data.

**Core Decision:** Do not persist technical indicator values in the database for the first chart-indicator release. Keep the database focused on OHLCV, corporate events, adjustment factors, and metadata. Treat indicators as derived views computed on demand in the frontend, backend, or short-lived cache.

---

## Research Sources

- TradingView Lightweight Charts plugins and primitives:
  - https://tradingview.github.io/lightweight-charts/docs/5.1/plugins/intro
  - https://github.com/tradingview/lightweight-charts
- TradingView Advanced Charts / Charting Library datafeed:
  - https://www.tradingview.com/charting-library-docs/latest/connecting_data/datafeed-api/
- Highcharts Stock technical indicators:
  - https://www.highcharts.com/docs/stock/technical-indicator-series
- KLineChart indicators and overlays:
  - https://klinecharts.com/en-US/guide/indicator.html
- React Financial Charts:
  - https://github.com/react-financial/react-financial-charts
- JavaScript indicator libraries:
  - https://github.com/anandanand84/technicalindicators
  - https://github.com/ixjb94/indicators-js
- Python indicator / compute libraries:
  - https://github.com/bukosabino/ta
  - https://ta-lib.org/
  - https://pypi.org/project/polars/
- Web Worker support:
  - https://developer.mozilla.org/en-US/docs/Web/API/Web_Workers_API
  - https://github.com/GoogleChromeLabs/comlink
- Local reference:
  - `C:\Users\phant\PycharmProjects\NEWENGINE\apps\static\indicators.js`
  - `C:\Users\phant\PycharmProjects\NEWENGINE\apps\static\drawing-tools.js`
  - `C:\Users\phant\PycharmProjects\NEWENGINE\apps\static\drawing\*.min.js`

---

## Local Reference Findings

`NEWENGINE\apps\static\indicators.js` is the most relevant local reference. It already uses the right shape for TradingWeb:

- Pure calculation functions for SMA, EMA, WMA, Bollinger Bands, RSI, MACD, ATR, Stochastic, and a custom RSI variant.
- `INDICATOR_REGISTRY` metadata with defaults, panel placement, colors, and series cost.
- `IndicatorManager` as the chart-integration layer.
- Separate overlay indicators from sub-pane indicators.
- Converts warm-up `NaN` values into Lightweight Charts whitespace points.
- Enforces practical UI/performance budgets:
  - `MAX_SERIES = 8`
  - `MAX_PANES = 3`
  - dependency depth limited to 1
- Supports incremental updates.
- Syncs sub-chart time scales with the main chart.

`NEWENGINE\apps\static\drawing-tools.js` is useful as a drawing-tool reference. It wraps Lightweight Charts line-tools plugins and supports trendlines, horizontal/vertical lines, rectangles, Fibonacci retracement, long/short position, rays, arrows, measurement tools, delete/clear, and localStorage persistence.

Recommendation: port the architecture to TypeScript/React. Do not copy global JavaScript directly into TradingWeb.

---

## Recommended Architecture

Use a hybrid runtime architecture without database persistence:

```text
Database
  OHLCV adjusted/unadjusted
  corporate events
  adjustment factors
  metadata

Backend
  candle API
  optional stateless indicator compute API
  optional memory/Redis TTL cache

Frontend
  Lightweight Charts renderer
  TypeScript indicator engine
  indicator registry
  indicator manager
  optional Web Worker for heavier calculations
  chart layout/config persistence
```

Indicators should be keyed by:

```text
symbol + timeframe + price_basis + from + to + indicator_code + params_hash + latest_ohlcv_date + adjustment_version
```

The `price_basis` key is mandatory. A chart using adjusted prices must use indicators computed on adjusted candles. A chart using unadjusted prices must use indicators computed on raw/unadjusted candles.

---

## Option 1: Frontend-First Indicator Engine

**Stack:**

- React
- TypeScript
- `lightweight-charts` v5
- TradingWeb-owned indicator registry and calculations
- Optional Web Worker / Comlink
- React Query cache for candles and derived indicator payloads

**How it works:**

The chart API returns candles only. The frontend computes indicators from the loaded candle series. Indicator calculations are pure functions. Rendering and pane lifecycle are owned by an `IndicatorManager`.

**Pros:**

- Best UX for interactive charts.
- Changing indicator params is instant or near-instant.
- No indicator schema migrations.
- No database bloat.
- Works naturally with custom indicators.
- Keeps backend simple.
- Easy to keep adjusted/unadjusted behavior explicit at the chart state level.

**Cons:**

- Browser CPU can become a bottleneck on weak devices.
- Full-history plus many indicators can cause UI jank unless moved into a worker.
- Not suitable for market-wide screening such as "all symbols with RSI < 30".
- If backend later needs the same formulas, formulas must be shared or duplicated.

**Best use:** Company chart tab, interactive indicator toggling, parameter changes, custom overlays.

---

## Option 2: Backend Stateless Indicator Compute

**Stack:**

- Existing backend API layer
- `pandas`/`numpy`, `polars`, `ta`, or `TA-Lib`
- Optional in-memory LRU cache
- Optional Redis TTL cache

**How it works:**

The frontend requests indicator payloads by symbol, price basis, date range, and config. Backend fetches candles, computes indicators, and returns them. Results are not persisted in the database.

Example:

```text
GET /api/v1/chart/indicators/?symbol=FPT&basis=adjusted&codes=rsi(14),macd(12,26,9)
```

**Pros:**

- Browser remains lighter.
- Formula correctness is centralized.
- Can use mature Python/C libraries.
- Better for heavier or custom indicators.
- Easier to audit and version formulas server-side.

**Cons:**

- Parameter changes add API latency.
- VPS CPU can be hit repeatedly without cache.
- Needs careful cache invalidation.
- Stateless compute can still be expensive for full-history requests.
- Less responsive than frontend compute for interactive tuning.

**Best use:** Expensive indicators, long date ranges, shared computations, or future custom indicator execution with strict server-side validation.

---

## Option 3: Hybrid Runtime With Short-Lived Cache

**Stack:**

- Frontend indicator engine for standard/light indicators.
- Backend stateless compute for heavy/custom indicators.
- Browser memory cache and React Query.
- Optional Redis TTL cache on the backend.
- No persisted indicator tables.

**How it works:**

```text
Chart opens
  -> load candles
  -> render chart immediately
  -> frontend computes common indicators
  -> backend computes heavy/custom indicators only when needed
  -> cache results temporarily by indicator key
```

**Pros:**

- Keeps database clean.
- Keeps common chart interactions fast.
- Avoids recomputing expensive indicators too often.
- Allows backend-side formula control where needed.
- Scales better than pure frontend or pure backend.
- Preserves provider independence because indicators depend on normalized OHLCV, not provider-specific payloads.

**Cons:**

- More moving pieces than frontend-only.
- Cache invalidation must include adjusted/unadjusted and adjustment version.
- Cache disappears after restart unless Redis is used.
- Still not ideal for full-market scans without a separate screening engine.

**Best use:** Recommended default architecture for TradingWeb.

---

## Option 4: Replace Chart Engine With KLineChart

**Stack:**

- KLineChart
- Built-in indicators and overlays
- Custom indicators

**Pros:**

- More financial-chart functionality out of the box.
- Built-in indicator framework.
- Built-in overlays/drawing patterns.

**Cons:**

- Requires migration away from current Lightweight Charts code.
- Existing infinite scroll, tooltip, marker, theme, and API wiring need rework.
- Less continuity with existing chart code.
- More migration risk than porting the NEWENGINE pattern.

**Best use:** Only consider if TradingWeb decides Lightweight Charts is too limited for the desired charting product.

---

## Option 5: Highcharts Stock

**Stack:**

- Highcharts Stock
- Built-in technical indicators
- Multiple axes/panes

**Pros:**

- Fastest route to a polished stock-chart feature set.
- Good built-in indicator coverage.
- Mature charting ecosystem.

**Cons:**

- Commercial licensing concerns for production use.
- Heavier and less TradingView-like than Lightweight Charts.
- Less control over low-level interaction.
- Would require replacing the current chart implementation.

**Best use:** Commercial dashboard where licensing is acceptable and speed of delivery matters more than full control.

---

## Option 6: TradingView Advanced Charts / Charting Library

**Stack:**

- TradingView Charting Library
- Custom datafeed API
- TradingView-native indicators and drawing UX

**Pros:**

- Best charting UX if access/licensing is acceptable.
- Very strong drawing and indicator tooling.
- Familiar to users who already know TradingView.

**Cons:**

- Private library access and redistribution constraints.
- More black-box than the current stack.
- Requires a proper datafeed integration.
- Larger integration effort.
- Less aligned with a lightweight, fully controlled frontend.

**Best use:** Future premium terminal-grade charting product, not the first TradingWeb implementation.

---

## Library Notes

### JavaScript Indicator Libraries

`technicalindicators` and `indicators-js` can accelerate early implementation, but formula behavior must be audited. Important audit points:

- EMA seed behavior.
- RSI smoothing method.
- MACD signal calculation.
- Bollinger standard deviation convention.
- Warm-up output handling.
- Missing candle behavior.
- Adjusted vs unadjusted data source.

Recommended use: reference or helper library, not an unchecked source of truth.

### Python Indicator Libraries

`ta` is convenient and Pandas-based. `TA-Lib` is fast and mature but has native install friction on Windows and some VPS environments. `Polars` is a strong fit for fast batch/vectorized computation but may require custom indicator implementations.

Recommended use:

- Use frontend TypeScript formulas for chart interactions.
- Use `polars` or `pandas` for backend stateless compute.
- Consider `TA-Lib` only if deployment friction is acceptable.

### Web Worker

A Web Worker boundary should be introduced once indicator calculation becomes visibly heavy. It is especially useful for:

- Full-history calculations.
- Multiple indicators at once.
- Custom formulas.
- Mobile/low-power browsers.

Recommended use: design the indicator engine so pure calculations can run either on the main thread or inside a worker.

---

## Proposed TradingWeb Module Layout

```text
frontend/src/lib/indicators/
  calculations.ts
  registry.ts
  types.ts
  manager.ts
  worker.ts
  workerClient.ts

frontend/src/components/company/chart/
  TechnicalChart.tsx
  IndicatorToolbar.tsx
  IndicatorSettingsModal.tsx
  PriceBasisToggle.tsx

backend/clawdata/
  chart_indicator_compute.py        # optional stateless compute
  chart_indicator_cache.py          # optional memory/Redis cache
```

---

## First Release Scope

Recommended first release:

- Keep Lightweight Charts.
- Add `Xem bieu do` chart workspace.
- Add adjusted/unadjusted toggle.
- Add frontend indicator engine.
- Implement:
  - SMA
  - EMA
  - RSI
  - MACD
  - Bollinger Bands
  - ATR
- Support overlay indicators and up to 2 sub-panes.
- Persist chart layout/config in localStorage.
- Add explicit indicator budget:
  - max series
  - max panes
  - max visible configured indicators
- Do not add backend indicator API yet unless frontend performance proves insufficient.

Recommended second release:

- Add Web Worker calculation path.
- Add backend stateless compute for heavy/custom indicators.
- Add TTL cache.
- Add drawing tools after reviewing third-party drawing plugin license and compatibility.

---

## Key Risks

- Mixing adjusted and unadjusted basis in the same indicator cache.
- UI jank when computing too many indicators on the main thread.
- Formula drift between frontend and backend if both calculate the same indicator.
- Indicator library differences from expected formulas.
- Drawing-tool third-party code licensing or compatibility issues.
- Sub-pane time-scale sync bugs.
- Infinite scroll invalidating indicator data without triggering recalculation.

---

## Recommended Final Direction

Use **Option 3: Hybrid Runtime With Short-Lived Cache**, implemented incrementally:

1. Start frontend-first using a TypeScript port of the NEWENGINE indicator architecture.
2. Keep indicators out of the database.
3. Use adjusted/unadjusted price basis as a first-class key everywhere.
4. Add Web Worker only when calculation cost becomes visible.
5. Add backend stateless compute and TTL cache for heavy/custom indicators.
6. Consider KLineChart, Highcharts Stock, or TradingView Advanced Charts only if the product direction changes from "integrated TradingWeb chart tab" to "full terminal-grade charting platform".

