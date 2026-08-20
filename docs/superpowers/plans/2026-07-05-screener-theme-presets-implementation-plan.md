# Screener Theme Presets Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the Screener/Bộ lọc tab into two primary modes: **Lọc chủ đề** and **Lọc thủ công**. Lọc thủ công keeps the existing metric-composition workflow. Lọc chủ đề introduces curated investment themes whose results are generated from configured universes, hard filters, and scoring rules.

**Important product decision:** The earlier ideas "Ngân hàng hưởng lợi nâng hạng" and "Chứng khoán hưởng lợi thanh khoản" are not standalone top-level themes. They are segments inside the parent theme **Nâng hạng thị trường FTSE Russell**.

**Architecture:** Do not hardcode final results. Hardcode curated universes/baskets only where the theme requires sector knowledge or externally maintained watch lists. Then apply quantitative hard filters and score/rank the result set. V1 can compute score/explanations in a shared frontend module after fetching a bounded candidate set from backend hard filters; move scoring backend-side only when server pagination or very large candidate sets require it.

**Tech Stack:** Django backend, React 19, TypeScript, Vite, Zustand, TanStack Query, Playwright, Node `tsx` tests.

---

## Result Display And Data Availability Audit

Current result flow:

1. `ClawStockOverviewView` parses query params with `StockOverviewParams`.
2. `fetch_stock_overview()` builds SQL in `backend/clawdata/queries.py`.
3. `_adapt_stock_row()` converts DB rows to the `/stocks/overview/` response shape.
4. `frontend/src/types/stock.ts` defines the TypeScript contract.
5. `StockTable.tsx` maps the API payload into table rows and exposes sortable columns.

Important finding: current manual filters already support more metrics than the table can show. For any filter or theme, the result table must display the metrics that caused a stock to pass. Otherwise users see a correct result set but cannot verify why each row appears.

### Already Returned By Stock Overview And Displayable Today

These fields are already adapted into the stock overview payload and can be used directly in both desktop and mobile result tables:

- Identity and grouping: `ticker`, localized names, `exchange`, ICB level 1-4 payloads.
- Valuation and size: `market_cap`, `pe_ratio`, `pb_ratio`.
- Profitability: `roe`, `roa`.
- Trading: `change_1d`, `change_5d`, `volume`, `avg_volume_30d`, `trade_value`, `deal_value`.
- Float/liquidity derived fields: `free_float`, `outstanding_shares`, `free_float_shares`, `turnover_rate`, `free_float_turnover_rate`.
- Volatility-style field: `amplitude`.

### Filterable In Backend But Not Yet Returned/Displayed

These metrics already exist in the stock overview SQL path as joins, selected CTE inputs, or range filters, but are not fully exposed through `_adapt_stock_row()`, `Stock`, `StockTable`, and sortable column mapping:

- `dividend_yield`: SQL already computes TTM cash dividend yield from `tradingweb_events.cash_dividend_yield`; `_adapt_stock_row()` must return it and the table must support a column.
- Extended ratios from `equity_ratios.stock_ratios`: `eps`, `ps`, `ev_ebitda`, `peg`, `debt_equity`, `gross_margin`, `net_margin`, `revenue_growth`, `profit_growth`, `current_ratio`.
- Technical values: RSI, MA value, MACD line/signal, Bollinger position are currently calculated only as conditional filter CTEs. They should be returned when the corresponding technical filter is active, or computed in a shared latest-technical CTE when a theme/result table needs to show them.

Implementation rule: when a manual filter is active, append its metric columns to the result table on both desktop and mobile. When a theme is active, show that theme's `requiredColumns` plus the base identity/liquidity columns.

### Present In Nearby Backend APIs Or DB, But Not In Stock Overview

These fields are available elsewhere in backend code or schema reports and should be pulled into stock overview when a theme needs them:

- Foreign room / ownership: `market_daily.valuation_snapshot` has `foreign_room`, `total_foreign_room`, `foreign_pct`, `max_foreign_pct`; company detail already uses `foreign_room` and `foreign_pct`. Add to overview for the FTSE theme.
- Current valuation snapshot fields: `market_daily.valuation_snapshot` has `pe_ttm`, `pb`, `ps`, `book_value_per_share`, `market_cap`, `outstanding_shares`, `free_float`, `free_float_rate`.
- Dividend history: `tradingweb_events.corporate_action_normalized` can aggregate annual `dividend_per_share`; `tradingweb_events.cash_dividend_yield` can aggregate TTM yield. Add latest/TTM DPS and recent-year count for the dividend theme.
- Industry comparison: `equity_ratios.icb_ratios` is already used in fundamental analysis. It can support industry-relative valuation later, but the stock overview API does not currently include industry median/comparison fields.

### Requires New Aggregation Or Materialized Feature

These should not be hardcoded because they are quantitative and drift over time:

- `avg_trade_value_30d`: current overview has `avg_volume_30d` and latest `trade_value`, but theme liquidity thresholds should use average matched trading value. Add an `avg_trade_value_30d` CTE from `market_daily.equity_trading_stats.total_match_value`.
- `dividend_consistency`: aggregate cash dividend years/counts from corporate actions, e.g. paid cash dividend in at least 2 of last 3 years.
- `payout_ratio`: derive as `TTM_cash_dividend_per_share * shares_out / net_income`, or use fundamental-analysis logic per year where available. Use as an optional V1 column if reliable coverage is sufficient.
- Valuation discount to 3-year average/median: compute per symbol from historical `market_daily.valuation_snapshot` (`pe_ttm`, `pb`) and compare latest to 3-year median. This is required for the "Định giá thấp hơn trung bình 3 năm" theme.
- Theme score and explanation payload: V1 should compute deterministic score fields in shared frontend code after the full candidate set is fetched. If a later version moves scoring backend-side, desktop/mobile must keep the same score contract.

### Should Be Hardcoded In V1

Hardcode only stable product metadata and curated universe definitions, not final stock results:

- Theme ids, labels, descriptions, source notes, and UI order.
- Curated baskets/watchlists for themes whose definition depends on external research or product judgement:
  - FTSE eligible/watchlist baskets.
  - Public investment/infrastructure baskets.
  - FDI/industrial park/logistics baskets.
  - Domestic consumption baskets.
  - Energy/electrical equipment baskets.
- Segment definitions inside a parent theme, e.g. FTSE direct inclusion, banks, securities.
- Default scoring weights and required columns for each theme.

Every hardcoded basket must include `source`, `asOf`, `updatePolicy`, and a duplicate-ticker test. Baskets are universe constraints only; the final result still comes from DB metrics plus hard filters.

### Live DB Verification Result

Live DB verification was run through the canonical tunnel `127.0.0.1:15432 -> VPS 127.0.0.1:5432` using database `openclaw` and role `claw_readonly`.

Freshness as of 2026-07-05 probe:

- `market_daily.equity_trading_stats`: 266,648 rows, 1,553 symbols, latest `2026-07-03`.
- `market_daily.price_history`: 3,169,056 rows, 1,574 symbols, latest `2026-07-03`.
- `market_daily.valuation_snapshot`: 284,967 rows, 1,554 symbols, latest `2026-07-03`.
- `equity_ratios.stock_ratios` quarterly: 84,097 rows, 1,342 symbols, latest year marker `2026`.
- `tradingweb_events.cash_dividend_yield`: 9,489 rows, 1,166 symbols, latest `2026-07-03`.
- `tradingweb_events.corporate_action_normalized` cash dividends: 10,091 rows, 1,192 symbols, latest `2026-07-17`.

Overview-level metric coverage from live DB:

- Broad coverage: `market_cap` 1,551/1,564, `foreign_room` 1,551/1,564, `foreign_pct` 1,551/1,564, `free_float_rate` 1,551/1,564, `avg_trade_value_30d` 1,553/1,564.
- Fundamental/ratio coverage: `pe` 1,092, `pb` 1,075, `roe` 1,089, `roa` 1,089, `eps` 1,115, `ps` 1,058, `ev_ebitda` 1,037, `peg` 1,018, `debt_equity` 1,088, `gross_margin` 1,071, `net_margin` 1,071, `revenue_growth` 1,067, `profit_growth` 1,111, `current_ratio` 1,088.
- Dividend coverage: TTM cash dividend yield exists for 701/1,564 overview symbols; cash dividend history in the last 3 years exists for 891 symbols, with 732 paying in at least 2 of the last 3 years and 559 paying in all 3 years.
- 3-year valuation-history coverage is strong for about 100 symbols with at least 250 PE/PB observations, matching the VN100-style backfill universe. The "Định giá thấp hơn trung bình 3 năm" theme should either use this coverage-limited universe in V1 or clearly display "insufficient history" exclusions.

Theme basket DB coverage:

- FTSE direct + extended basket: 32/32 in `stock_profile`, all have market cap, 30d trading value, ROE, PE, PB, and foreign room.
- Banks basket: 14/14 fully present for core fields.
- Securities basket: 10/10 fully present for core fields.
- Public investment / infrastructure / materials basket: 17/17 fully present for core fields.
- FDI / industrial parks / logistics basket: 17/17 fully present for core fields.
- Domestic consumption basket: 13/13 fully present for core fields.
- Energy / electrical basket: initial audit found 15/16 present; `CAV` is missing from `equity_core.stock_profile` and has been removed from the V1 basket until the DB universe includes it.

Remaining live checks before coding scoring thresholds:

- Query latency for added CTEs, especially 3-year valuation median and technical values.
- Whether `stock_ratios` latest quarterly rows should be chosen by fiscal year/period only or also by statement release availability/status.
- Whether TTM dividend yield should use ex-right date only or payment date when explaining cash-income themes.

Implementation decision from this audit:

- `ticker__in` already exists in backend and should be preserved with tests.
- Use `avg_trade_value_30d` as the canonical API field name, not `avg_trading_value_30d`.
- Use `foreign_room_pct` and `foreign_ownership_pct` as API/display fields derived from valuation snapshot inputs.
- Treat 3-year valuation as implementable in V1, but coverage-limited. Require minimum observation counts and show exclusions when a symbol lacks enough history.

---

## Backend Impact, Performance, Cache, And Catch Policy

### Current Backend Behavior To Preserve

- `/api/v1/stocks/overview/` is already cached by `@cached_view('stocks', TTL_STOCK_OVERVIEW)`.
- `TTL_STOCK_OVERVIEW` is 30 minutes.
- The cache key is `stocks:<query-param-hash>` plus Django Redis `KEY_PREFIX='tw'`.
- Only HTTP 200 responses are cached.
- Redis is configured with `IGNORE_EXCEPTIONS=True`, `SOCKET_CONNECT_TIMEOUT=2`, and `SOCKET_TIMEOUT=2`, so Redis outages should gracefully fall back to live DB queries instead of breaking the API.
- The frontend `useStocks()` also has TanStack Query `staleTime` of 5 minutes.
- Stock overview DB query currently uses `SET statement_timeout TO '60s'`.

### Expected Backend Impact

The theme preset work should not require a new write path and should not mutate canonical CLAW schemas. Backend impact should be limited to read-only additions in `backend/clawdata/queries.py`, response serialization, and tests.

Expected additional read load:

- Low impact:
  - Returning extra already-joined ratio fields from `latest_ratios`.
  - Returning valuation fields already present in `latest_valuation`.
  - Aggregating dividend history from roughly 10k corporate-action rows.
- Medium impact:
  - Adding `avg_trade_value_30d` from `market_daily.equity_trading_stats`.
  - Fetching `limit=2000` for theme candidate sets so frontend can score the complete bounded result set.
- Higher impact:
  - Computing 3-year PE/PB medians from `market_daily.valuation_snapshot`.
  - Computing latest technical indicator values for display rather than only filter joins.

Implementation rule: do not make high-impact computations unconditional in the normal stock overview query. Gate them behind explicit query params or capability-specific code paths, e.g. only compute 3-year valuation fields when a discount filter/theme requires them.

### Performance Budget

- Existing manual/default screener should remain roughly as fast as before.
- Adding non-heavy fields to the default overview payload is acceptable.
- `avg_trade_value_30d` is acceptable for default payload if measured latency stays reasonable with `limit=100` and `limit=2000`.
- 3-year valuation medians must be conditional or pre-aggregated/materialized if latency is too high.
- Technical display values must remain conditional because RSI/MA/MACD/BB CTEs are heavier and only relevant when active.
- Do not raise the stock overview `statement_timeout` above 60 seconds for this feature. Optimize or conditionalize instead.
- Do not add random, timestamp, or UI-only params to backend requests because they destroy cache reuse.

### Cache Policy

- Keep the existing `cached_view('stocks', TTL_STOCK_OVERVIEW)` on stock overview.
- Let deterministic query params drive cache keys:
  - filter params
  - `ticker__in`
  - `ordering`
  - future optional field/capability params such as `include_valuation_3y=1`
- Do not include frontend-only labels such as theme title in API params unless they change backend output.
- If theme mode uses the same hard filters as manual mode, reuse the same backend params so both modes share cache entries.
- Frontend theme scoring should be memoized by query result + preset/segment id, not by triggering additional backend requests.
- Cache invalidation can stay TTL-based for V1 because source data updates per trading session/EOD. Add explicit invalidation only if later intraday-refresh requirements appear.

### Catch / Error Handling Policy

- Invalid params should continue returning structured HTTP 400 from `ClawStockOverviewView`; do not silently weaken invalid filters.
- Redis/cache errors should be caught by Django Redis configuration and fall back to DB query.
- DB timeouts should surface as API errors; the UI should show a non-empty error state with a retry action, not empty successful results.
- Missing optional metric fields should not crash scoring. They should produce neutral score components or a row-level explanation note, depending on whether the metric is critical to the active theme.
- Missing critical metric fields should exclude a stock from that theme or show `Chưa đủ dữ liệu`; do not fake values.
- If 3-year valuation coverage is insufficient, exclude the row from the valuation theme and expose the reason as `không đủ lịch sử định giá`.
- If a curated basket ticker is missing from `stock_profile`, exclude it from results and surface a development/test warning; do not show a dead row.

### Extra Verification Required

- Measure stock overview latency before/after Phase 3 for:
  - default `limit=100`
  - theme candidate `limit=2000`
  - dividend theme
  - FTSE direct basket
  - valuation-discount theme after Phase 8
- Verify cache hit behavior:
  - first identical query is a miss
  - second identical query is a hit
  - adding a deterministic capability param creates a separate cache key
  - Redis down/failing does not crash the endpoint

---

## Additional Cross-Cutting Impact Areas

These are non-obvious impact areas that can break the feature even if the backend query and UI components are individually correct.

### API Contract And Backward Compatibility

- Existing consumers of `/api/v1/stocks/overview/` must keep working when new fields are added.
- Additive nullable fields are allowed; renaming existing fields is not allowed.
- Existing field units must stay stable:
  - `market_cap` in VND.
  - `trade_value` and `avg_trade_value_30d` in VND.
  - `roe`, `roa`, margins, growth, dividend yield as percentage values in display/API convention documented by the current endpoint.
- If field names differ between backend and frontend display labels, add one mapping layer. Do not duplicate ad hoc mappings in both desktop and mobile tables.
- New params must be ignored/rejected consistently. Unsupported params should not silently change semantics.

### URL Length, Query Param Cardinality, And Cache Cardinality

- `ticker__in` baskets are safe for current V1 basket sizes, but avoid putting very large ticker lists into shareable URLs later.
- If a future theme needs hundreds/thousands of tickers, use a backend preset id or server-side basket registry instead of a huge `ticker__in`.
- Query params should be canonicalized:
  - sort ticker lists.
  - remove empty/default params.
  - use stable ordering for array params.
- Canonicalization protects:
  - browser URL length.
  - reverse proxy request-line limits.
  - cache hit rate.
  - TanStack Query key reuse.
- Watch for cache cardinality explosion if theme UI emits many semantically equivalent query shapes.

### Pagination And Full Candidate Set Semantics

- Frontend-side `theme_score` requires the complete bounded candidate set. Do not score only the first backend page.
- For V1, theme queries should request a bounded full candidate set, usually `limit=2000`, then score/sort locally.
- If a theme could exceed 2000 eligible rows, the UI must disclose truncation or backend scoring/pagination must be implemented first.
- Count labels should distinguish:
  - backend candidates returned.
  - candidates excluded by post-filters.
  - final displayed matches.

### Data Freshness, Alignment, And Look-Ahead Bias

- Different sources update at different cadences:
  - trading and valuation are daily/session based.
  - financial ratios are quarterly.
  - corporate actions can include future announced dates.
- Every theme result should expose or internally track the source date for major metric families where practical.
- Dividend history used for current filtering must cap event dates at the latest valid trading/reference date unless the UI explicitly marks future announced dividends.
- Do not let future ex-right/payment dates leak into trailing dividend-yield or consistency calculations unless the theme explicitly says "announced upcoming dividends".
- Latest ratios must not be treated as same-day market data; explanations should avoid implying that quarterly fundamentals updated on the same trading date.
- If source tables have mismatched latest dates, prefer conservative filtering and show missing/stale-data notes for critical theme fields.

### Frontend State, LocalStorage, And URL Sync

- Theme mode must not corrupt existing manual filter state.
- Saved manual presets must remain separate from built-in theme presets.
- URL hydration must handle unknown/deleted theme ids gracefully by falling back to manual mode or showing a clear unavailable state.
- LocalStorage migration must be additive. Do not rewrite old saved filter objects unless a migration function is explicit and tested.
- React StrictMode may duplicate fetch/bootstrap behavior in development; avoid interpreting duplicate dev requests as production regressions.

### I18n, Currency, And Unit Display

- Theme labels, criteria chips, required column headers, explanations, disabled reasons, and empty states need i18n keys.
- Backend values should stay in canonical VND/ratio units; currency conversion belongs to existing frontend currency formatting.
- Do not convert thresholds twice. Market cap and trading value filter thresholds sent to backend must remain VND.
- Percent fields must have one convention:
  - if API returns `18.5`, display `18.5%`;
  - if API returns `0.185`, convert once in the adapter.
- Mobile and desktop must use the same field formatters for theme result columns.

### Frontend Performance And Rendering

- Adding many dynamic columns can make mobile tables heavy.
- Keep the frozen-symbol table layout stable:
  - fixed/min column widths.
  - horizontal scroll for overflow.
  - no layout shift when score/explanation fields load.
- Memoize computed theme scores and explanations by result payload + selected preset/segment.
- Avoid recomputing scores on every hover, scroll, or unrelated store update.
- Keep row explanation rendering lazy, especially on mobile sheets.

### Observability And Debuggability

- Add development-only warnings for:
  - basket tickers missing from backend results.
  - fields required by a theme but missing from payload.
  - theme score computed from too many neutral/missing inputs.
- Backend should log slow stock overview queries with enough context to identify expensive params, without logging huge ticker lists in full.
- Add a small debug payload or dev helper only if needed; do not expose internal SQL or sensitive env data in production responses.

### Rollback And Feature Flagging

- Keep manual filter mode as the default until theme mode is stable.
- Theme mode should be removable or hideable without affecting existing manual screener workflows.
- If backend fields are deployed after frontend or vice versa, the UI must degrade gracefully:
  - missing optional fields hide optional columns.
  - missing critical fields disable affected presets.
- Do not require a database migration for V1 unless a measured performance issue forces materialization.

### Security And Access Control

- This feature should remain read-only.
- Do not expose non-public user data, watchlists, or auth-gated profile data through theme presets.
- Built-in baskets are public product metadata; user-created presets, when reintroduced, must remain user-owned state.
- Avoid adding endpoints that accept arbitrary SQL-like field names or ordering keys beyond a whitelist.

### Testing Environment Risk

- The local `claw_readonly` role cannot create full Django test databases. Prefer targeted pure/unit tests or use `--keepdb` where applicable.
- Do not treat full-suite DB creation failure under `claw_readonly` as a product regression.
- Add pure tests for preset config, query planning, score calculation, and formatter behavior so most feature coverage does not depend on live DB.

---

## Source Research Summary

The theme list is based on current 2026 market/sector research from Vietnamese brokerages and FTSE-related sources:

- SSI Strategy Report: 2026 themes include banking, consumption recovery, construction materials, SOE restructuring, IT rebound.
- ACBS Strategy Report 2026: priority sectors include banking, retail, residential real estate, and public investment; valuation ex-Vingroup remains more attractive than headline VN-Index P/E.
- MBS Vietnam Dynamics 2026: emphasizes true growth stories, interest-rate risk, net-cash resilience, and sector reports for banking, retail, construction/steel, power, oil & gas, and FDI.
- Vietcap Securities Sector: institutional-focused brokers such as SSI, HCM, and VCI are positioned to benefit from market upgrade and foreign participation.
- MASVN FY26 Outlook: public infrastructure investment and domestic consumption recovery are key engines; electricity investment and grid/power themes remain structurally relevant.
- FTSE Russell FAQ: final Vietnamese securities eligible for September 2026 review are scheduled for publication on 2026-08-21; therefore FTSE baskets must be configurable and updateable.

Reference links:

- https://www.ssi.com.vn/en/organization-customer/strategy-report
- https://acbs.com.vn/acbsmedia/2026/01/ACBS_Strategy-Report-2026.pdf
- https://www.mbs.com.vn/files/uploads/2026/01/VN-Dynamics_2026_Inthesearchoftruegrowthstories.pdf
- https://www.vietcap.com.vn/api/cms-api/uploads/file/202410/BrokerageSectorUpdate-20241011.pdf
- https://masvn.com/api/attachment/file/1765161341002-MASVN_RS_FY26_outlook_EN1.pdf
- https://www.lseg.com/content/dam/ftse-russell/en_us/documents/policy-documents/ftse-faq-document-vietnam-reclassification.pdf
- https://vneconomy.vn/ftse-russell-cap-nhat-danh-sach-23-co-phieu-moi-vao-ftse-geis.htm
- https://theinvestor.vn/ftse-russell-names-32-vietnamese-stocks-eligible-for-emerging-market-index-inclusion-d18800.html

---

## Target UX

### Desktop

- Screener page exposes a mode switch near the existing filter heading:
  - `Lọc chủ đề`
  - `Lọc thủ công`
- `Lọc thủ công` shows the existing manual filter workbench.
- `Lọc chủ đề` shows theme cards/rows with:
  - Theme title.
  - Short description.
  - Segment chips when a parent theme has segments.
  - Key criteria chips, e.g. `Thanh khoản cao`, `ROE dương`, `P/B hợp lý`.
  - Estimated result count after applying the theme.
  - Apply/View button.
- Applying a theme should update the result table immediately and show:
  - Active theme name.
  - Segment name if relevant.
  - "Vì sao mã này xuất hiện" explanation per row or in a row detail/context menu.
- Users can still sort result columns after applying a theme.
- Users can switch from a theme to manual filters; manual filter state should not be destroyed unless the user applies a theme over it.

### Mobile

- Screener bottom tab remains the entry.
- Top-level segmented control:
  - `Chủ đề`
  - `Thủ công`
- `Chủ đề` uses compact vertical cards.
- Parent theme `Nâng hạng FTSE Russell` exposes child chips:
  - `Trực tiếp vào rổ`
  - `Ngân hàng`
  - `Chứng khoán`
- Result table remains the frozen-symbol table from the mobile refactor.
- Active theme summary should be visible above results without consuming too much height.

---

## Preset Model

Create a shared model that can be used by backend and frontend. Frontend may own presentation metadata, but scoring/filtering should live in one deterministic implementation path.

### Core Types

```ts
export type ThemePresetMode = "theme" | "manual";

export type ThemeUniverseMode =
  | "all"
  | "basket"
  | "icb"
  | "basket_or_icb";

export interface ThemeBasket {
  id: string;
  label: string;
  tickers: string[];
  source: string;
  asOf: string;
  updatePolicy: string;
}

export interface ThemeHardFilters {
  minMarketCapVnd?: number;
  minAvgTradeValue30dVnd?: number;
  requirePositiveProfit?: boolean;
  minRoePct?: number;
  maxPb?: number;
  maxPe?: number;
  maxDebtEquity?: number;
  minRevenueGrowthPct?: number;
  minProfitGrowthPct?: number;
  minDividendYieldPct?: number;
  minDividendYearsPaid3y?: number;
  maxPayoutRatioPct?: number;
  maxValuationDiscountTo3yMedianPct?: number;
  minValuationObservationDays3y?: number;
  minForeignRoomPct?: number;
  exchangeIn?: string[];
}

export interface ThemeScoreWeights {
  marketCap?: number;
  liquidity?: number;
  foreignRoom?: number;
  dividendYield?: number;
  dividendConsistency?: number;
  roe?: number;
  roa?: number;
  earningsGrowth?: number;
  revenueGrowth?: number;
  marginQuality?: number;
  valuationDiscount?: number;
  balanceSheetQuality?: number;
  momentum?: number;
  basketPriority?: number;
}

export interface ThemePresetSegment {
  id: string;
  labelKey: string;
  descriptionKey: string;
  universe: {
    mode: ThemeUniverseMode;
    basketIds?: string[];
    icbLevel1Ids?: string[];
    icbLevel2Ids?: string[];
    icbLevel3Ids?: string[];
    icbLevel4Ids?: string[];
  };
  hardFilters: ThemeHardFilters;
  scoreWeights: ThemeScoreWeights;
  defaultOrdering: "theme_score" | "-market_cap" | "-avg_trade_value_30d" | string;
  requiredColumns: string[];
  explanationKeys: string[];
  requiredCapabilities?: string[];
}

export interface ThemePreset {
  id: string;
  labelKey: string;
  descriptionKey: string;
  sourceNoteKey: string;
  segments: ThemePresetSegment[];
}
```

### Basket Rule

- Baskets are allowed for theme universe definition.
- Baskets must not be treated as final results.
- Every basket result must still pass hard filters unless the segment explicitly marks the filter as optional.
- Every basket must have:
  - `source`
  - `asOf`
  - `updatePolicy`
  - test coverage proving ticker list is non-empty and has no duplicates.

---

## V1 Theme Presets

### 1. Cổ Tức Tiền Mặt Cao

Purpose: Find stocks with attractive cash dividend yield while avoiding value traps with weak earnings or illiquidity.

Universe:

- `mode: all`

Hard filters:

- `minDividendYieldPct: 5`
- `minDividendYearsPaid3y: 2`
- `requirePositiveProfit: true`
- `minRoePct: 8`
- `minAvgTradeValue30dVnd: 3_000_000_000`
- Optional when backend supports it: `maxPayoutRatioPct: 90`

Score weights:

- `dividendYield: 0.40`
- `dividendConsistency: 0.25`
- `roe: 0.20`
- `liquidity: 0.15`

Required columns:

- `ticker`
- `dividend_yield`
- `dividend_years_paid_3y`
- `cash_dividend_ttm_per_share`
- `payout_ratio` if reliable
- `roe`
- `market_cap`
- `avg_trade_value_30d`

Backend gap:

- Live DB already supports TTM `dividend_yield`. Add `dividend_years_paid_3y` and `cash_dividend_ttm_per_share` from corporate actions for explanation. Keep `payout_ratio` optional until net-income/share alignment is verified.

### 2. Nâng Hạng Thị Trường FTSE Russell

Parent theme with three segments.

#### 2.1 Trực Tiếp Vào Rổ FTSE

Purpose: Track stocks most likely to be directly relevant for FTSE GEIS inclusion.

Universe:

- `mode: basket`
- basket: `ftse_eligible_2026_watchlist`

Initial basket:

```ts
[
  "VIC", "HPG", "VHM", "FPT", "MSN", "SSI", "VNM", "STB", "VCB", "VJC",
  "VRE", "VIX", "NVL", "VCI", "SHB", "GEX", "VND", "KBC", "KDH", "BID",
  "DGC", "BSR", "GEE"
]
```

Extended watchlist basket:

```ts
[
  "SAB", "DPM", "HUT", "DIG", "EIB", "DXG", "PDR", "FRT", "KDC"
]
```

Hard filters:

- `minMarketCapVnd: 10_000_000_000_000`
- `minAvgTradeValue30dVnd: 20_000_000_000`
- `exchangeIn: ["HOSE", "HNX", "UPCOM"]` for V1, but mark HOSE/HNX eligibility separately if backend can.

Score weights:

- `marketCap: 0.35`
- `liquidity: 0.30`
- `foreignRoom: 0.20`
- `momentum: 0.15`

Required columns:

- `ticker`
- `market_cap`
- `avg_trade_value_30d`
- `foreign_room_pct`
- `foreign_ownership_pct`
- `free_float`
- `price_change_1m`
- `theme_score`

Important update rule:

- Replace or version this basket after FTSE publishes the final September 2026 review list on 2026-08-21.
- Store basket id with an `asOf` suffix if needed, e.g. `ftse_eligible_2026_watchlist_2026_04`.

#### 2.2 Ngân Hàng Hưởng Lợi Nâng Hạng

Purpose: Capture financial-sector rerating and large-cap liquidity benefits, not only direct FTSE constituents.

Universe:

- `mode: basket_or_icb`
- basket: `vietnam_listed_banks_liquid`

Initial basket:

```ts
[
  "VCB", "BID", "CTG", "TCB", "MBB", "ACB", "VPB", "HDB",
  "STB", "TPB", "VIB", "SHB", "SSB", "LPB"
]
```

Hard filters:

- `minMarketCapVnd: 15_000_000_000_000`
- `minAvgTradeValue30dVnd: 10_000_000_000`
- `minRoePct: 10`

Score weights:

- `marketCap: 0.20`
- `liquidity: 0.20`
- `roe: 0.25`
- `earningsGrowth: 0.20`
- `valuationDiscount: 0.15`

Required columns:

- `ticker`
- `market_cap`
- `avg_trade_value_30d`
- `roe`
- `pb`
- `profit_growth`
- `theme_score`

#### 2.3 Chứng Khoán Hưởng Lợi Thanh Khoản

Purpose: Capture brokers benefiting from higher ADTV, margin, market upgrade, and institutional participation.

Universe:

- `mode: basket_or_icb`
- basket: `vietnam_securities_liquid`

Initial basket:

```ts
[
  "SSI", "VND", "VCI", "HCM", "SHS", "MBS", "FTS", "BSI", "CTS", "VIX"
]
```

Hard filters:

- `minAvgTradeValue30dVnd: 5_000_000_000`
- `requirePositiveProfit: true`
- `minRoePct: 5`

Score weights:

- `liquidity: 0.35`
- `earningsGrowth: 0.25`
- `roe: 0.20`
- `valuationDiscount: 0.10`
- `momentum: 0.10`

Required columns:

- `ticker`
- `avg_trade_value_30d`
- `roe`
- `pb`
- `profit_growth`
- `price_change_1m`
- `theme_score`

### 3. Đầu Tư Công Và Vật Liệu Hạ Tầng

This combines the earlier public investment and infrastructure theme with construction materials. It should expose two V1 segments.

Segments:

- `Hạ tầng trực tiếp`
- `Vật liệu xây dựng`

Universe:

- `mode: basket_or_icb`
- baskets:
  - `public_investment_contractors`
  - `construction_materials`

Initial baskets:

```ts
public_investment_contractors = [
  "VCG", "HHV", "CII", "LCG", "FCN", "C4G", "HUT", "CTI"
]

construction_materials = [
  "HPG", "HSG", "NKG", "HT1", "BCC", "BMP", "DHA", "KSB", "VLB"
]
```

Hard filters:

- `minAvgTradeValue30dVnd: 3_000_000_000`
- `requirePositiveProfit: true`
- Optional: `maxDebtEquity: 2.5` for non-bank/non-securities companies.

Score weights:

- `earningsGrowth: 0.25`
- `revenueGrowth: 0.20`
- `valuationDiscount: 0.20`
- `roe: 0.15`
- `liquidity: 0.10`
- `momentum: 0.10`

Required columns:

- `ticker`
- `market_cap`
- `avg_trade_value_30d`
- `revenue_growth`
- `profit_growth`
- `roe`
- `debt_equity`
- `theme_score`

### 4. FDI Thế Hệ Mới, Khu Công Nghiệp Và Logistics

Purpose: Capture industrial park developers, logistics/ports, and supporting infrastructure linked to FDI and manufacturing relocation.

Segments:

- `Khu công nghiệp`
- `Cảng và logistics`
- `Hạ tầng phụ trợ KCN`

Universe:

- `mode: basket_or_icb`

Initial baskets:

```ts
industrial_parks = [
  "KBC", "BCM", "IDC", "SZC", "SIP", "VGC", "LHG", "NTC", "TIP", "PHR"
]

ports_logistics = [
  "GMD", "HAH", "VSC", "SCS", "DVP", "PVT", "VTP"
]

industrial_support = [
  "REE", "POW", "NT2", "PC1", "TV2", "BWE", "TDM"
]
```

Hard filters:

- `minAvgTradeValue30dVnd: 3_000_000_000`
- `requirePositiveProfit: true`
- `minRoePct: 5`

Score weights:

- `basketPriority: 0.20`
- `earningsGrowth: 0.25`
- `valuationDiscount: 0.20`
- `roe: 0.15`
- `liquidity: 0.10`
- `momentum: 0.10`

Required columns:

- `ticker`
- `market_cap`
- `avg_trade_value_30d`
- `roe`
- `profit_growth`
- `pb`
- `theme_score`

### 5. Tiêu Dùng Nội Địa Phục Hồi Có Chọn Lọc

Purpose: Capture retail and domestic consumption recovery while avoiding weak discretionary demand traps.

Universe:

- `mode: basket_or_icb`

Initial basket:

```ts
domestic_consumption = [
  "MWG", "FRT", "PNJ", "MSN", "VNM", "SAB", "KDC", "MCH", "QNS", "DGW", "PET", "IMP", "DHG"
]
```

Hard filters:

- `minAvgTradeValue30dVnd: 3_000_000_000`
- `requirePositiveProfit: true`
- `minRoePct: 8`
- Optional: `minRevenueGrowthPct: 0`

Score weights:

- `revenueGrowth: 0.25`
- `earningsGrowth: 0.25`
- `marginQuality: 0.20`
- `roe: 0.15`
- `valuationDiscount: 0.15`

Required columns:

- `ticker`
- `revenue_growth`
- `profit_growth`
- `gross_margin`
- `net_margin`
- `roe`
- `pe`
- `theme_score`

### 6. Điện, Năng Lượng Và Thiết Bị Điện

Purpose: Capture power-sector investment, grid expansion, and selective power generation opportunities.

Segments:

- `Thiết bị điện và xây lắp điện`
- `Nhà máy điện ổn định`
- `Năng lượng tái tạo có chọn lọc`

Initial baskets:

```ts
electrical_equipment_grid = [
  "GEE", "PC1", "TV2", "REE", "SAM"
]

stable_power = [
  "POW", "NT2", "QTP", "PPC", "VSH", "SBA"
]

selective_renewables = [
  "GEG", "HDG", "BCG", "TTA"
]
```

Hard filters:

- `requirePositiveProfit: true`
- `minRoePct: 5`
- `minAvgTradeValue30dVnd: 2_000_000_000`
- Optional: `maxDebtEquity: 2.5`

Score weights:

- `earningsGrowth: 0.25`
- `roe: 0.20`
- `balanceSheetQuality: 0.20`
- `valuationDiscount: 0.15`
- `liquidity: 0.10`
- `momentum: 0.10`

Required columns:

- `ticker`
- `profit_growth`
- `roe`
- `debt_equity`
- `pb`
- `avg_trade_value_30d`
- `theme_score`

### 7. Định Giá Thấp Hơn Trung Bình 3 Năm

Purpose: Pure quantitative valuation preset.

Universe:

- `mode: all`
- V1 must require sufficient 3-year valuation observations, so the practical universe is coverage-limited, roughly VN100-style symbols with enough historical `valuation_snapshot` rows.

Hard filters:

- `maxValuationDiscountTo3yMedianPct: -20`
- `minValuationObservationDays3y: 250`
- `requirePositiveProfit: true`
- `minRoePct: 8`
- `minAvgTradeValue30dVnd: 3_000_000_000`

Backend-required fields:

- `pe_current`
- `pe_median_3y`
- `pb_current`
- `pb_median_3y`
- `pe_discount_to_3y_median_pct`
- `pb_discount_to_3y_median_pct`
- `pe_observation_days_3y`
- `pb_observation_days_3y`

V1 fallback if 3-year valuation fields are not implemented yet:

- Hide this preset behind `disabledReasonKey`.
- Do not fake it with current P/E/P/B only. Once fields exist, enable the preset but display "không đủ lịch sử định giá" for excluded symbols where appropriate.

Score weights:

- `valuationDiscount: 0.40`
- `roe: 0.25`
- `earningsGrowth: 0.20`
- `liquidity: 0.15`

Required columns:

- `ticker`
- `pe`
- `pe_median_3y`
- `pb`
- `pb_median_3y`
- `pe_discount_to_3y_median_pct`
- `pb_discount_to_3y_median_pct`
- `roe`
- `profit_growth`
- `theme_score`

---

## Phase 0 - Current Capability Audit

- [x] Inventory existing screener filters and backend API params:
  - `frontend/src/lib/store/filterStore.ts`
  - `frontend/src/lib/screener/buildScreenerQueryParams.ts`
  - `frontend/src/lib/hooks/useStocks.ts`
  - `frontend/src/types/stock.ts`
  - `backend/clawdata/views.py`
  - `backend/clawdata/queries.py`
- [x] Identify which metrics already exist in stock overview payload:
  - market cap
  - average volume, latest trade value, and newly required `avg_trade_value_30d`
  - P/E, P/B
  - ROE, ROA
  - revenue growth
  - profit growth
  - dividend yield
  - debt/equity
  - free float / foreign ownership
  - technical momentum fields
- [x] Document unavailable or not-yet-exposed V1 fields:
  - payout ratio, optional until net-income/share alignment is verified
  - dividend consistency, available by corporate-action aggregation but not yet in overview payload
  - 3-year P/E/P/B median, available from `valuation_snapshot` but not yet in overview payload
  - foreign room display fields, available in DB but not yet in overview payload
  - net cash / CFO
- [x] Decide whether unavailable fields are hidden, approximated, or deferred:
  - do not approximate quantitative fields silently
  - expose DB-backed fields in Phase 3
  - keep payout ratio optional
  - enable 3-year valuation only after Phase 8 fields exist
- [x] Add an implementation note to this plan before Phase 1 if field names differ from the planned names.

Verification gate:

- [ ] `cd frontend && npm test`
- [ ] `uv run python manage.py test clawdata.tests --keepdb` or a targeted clawdata test suite if full suite is blocked by DB role.

---

## Phase 1 - Theme Preset Domain Model

Create a deterministic shared frontend model first. Backend integration comes later.

Files to add:

- [ ] `frontend/src/lib/screener/themePresets/types.ts`
- [ ] `frontend/src/lib/screener/themePresets/baskets.ts`
- [ ] `frontend/src/lib/screener/themePresets/presets.ts`
- [ ] `frontend/src/lib/screener/themePresets/scoring.ts`
- [ ] `frontend/src/lib/screener/themePresets/explanations.ts`

Tasks:

- [ ] Define `ThemePreset`, `ThemePresetSegment`, `ThemeBasket`, `ThemeHardFilters`, `ThemeScoreWeights`.
- [ ] Add all V1 baskets listed in this plan.
- [ ] Add source metadata to every basket.
- [ ] Add V1 preset configs:
  - `high_cash_dividend`
  - `ftse_upgrade` with segments:
    - `ftse_direct`
    - `ftse_banks`
    - `ftse_securities`
  - `public_investment_infrastructure`
  - `fdi_industrial_logistics`
  - `domestic_consumption_selective`
  - `power_energy_equipment`
  - `valuation_below_3y_average`
- [ ] Add helper `getThemePreset(id)` and `getThemeSegment(presetId, segmentId)`.
- [ ] Add helper `getThemeRequiredColumns(presetId, segmentId)`.
- [ ] Add helper `isThemeDisabled(preset, availableCapabilities)`.

Tests:

- [ ] Add `frontend/tests/themePresets.test.ts`.
- [ ] Assert every preset has at least one segment.
- [ ] Assert every basket has no duplicated tickers.
- [ ] Assert every segment references existing basket ids.
- [ ] Assert score weights per segment sum to 1.0, allowing a tiny float tolerance.
- [ ] Assert `ftse_upgrade` has exactly the three required V1 segments and no standalone bank/securities top-level theme.

Verification gate:

- [ ] `cd frontend && npm test`
- [ ] `cd frontend && npm run lint`

---

## Phase 2 - Theme Query Planning

Purpose: convert a selected theme segment into query params, local post-filters, scoring needs, and UI columns.

Files to add:

- [ ] `frontend/src/lib/screener/themePresets/buildThemeQuery.ts`
- [ ] `frontend/src/lib/screener/themePresets/applyThemePostFilters.ts`
- [ ] `frontend/src/lib/screener/themePresets/themeColumns.ts`

Tasks:

- [ ] Add `ThemeQueryPlan`:

```ts
interface ThemeQueryPlan {
  params: FilterParams;
  tickers?: string[];
  postFilters: ThemeHardFilters;
  requiredColumns: string[];
  defaultOrdering: string;
  disabledReason?: string;
}
```

- [ ] Map basket universe to backend params using existing `ticker__in`.
- [ ] Preserve existing backend `ticker__in` behavior and add regression coverage in Phase 3.
- [ ] Map hard filters to existing `FilterParams` where possible:
  - market cap
  - average trading value / volume
  - ROE
  - P/E, P/B
  - debt/equity
  - revenue/profit growth
  - dividend yield
- [ ] Keep unsupported hard filters in `postFilters` and clearly label them in UI as inactive/deferred if they cannot be applied.
- [ ] Theme query must not mutate manual filter state until the user applies the theme.
- [ ] Add a helper that converts a theme segment into the same filter snapshot shape used by manual filters when possible.

Tests:

- [ ] `buildThemeQuery(ftse_upgrade, ftse_direct)` returns the FTSE basket tickers plus market cap/liquidity params.
- [ ] `buildThemeQuery(ftse_upgrade, ftse_banks)` references bank basket and does not produce a standalone top-level preset.
- [ ] `buildThemeQuery(high_cash_dividend)` emits dividend yield and positive-quality constraints.
- [ ] `valuation_below_3y_average` returns disabled until Phase 8 fields are present; after that it is enabled with a minimum-observation coverage filter.

Verification gate:

- [ ] `cd frontend && npm test`
- [ ] `cd frontend && npm run lint`

---

## Phase 3 - Backend API Support

Backend must support the query params needed by theme presets and return enough fields for scoring/explanations.

Files to inspect/modify:

- [ ] `backend/clawdata/views.py`
- [ ] `backend/clawdata/queries.py`
- [ ] `backend/clawdata/tests.py`
- [ ] `frontend/src/types/stock.ts`
- [ ] `frontend/src/lib/api/stocks.ts`

Required backend additions:

- [ ] Verify and preserve existing `ticker__in` comma-separated ticker list support.
- [ ] Ensure all numeric filters used by `buildScreenerQueryParams` and `buildThemeQuery` work consistently.
- [ ] Preserve existing `@cached_view('stocks', TTL_STOCK_OVERVIEW)` behavior and do not introduce non-deterministic query params.
- [ ] Keep default overview query lightweight:
  - add simple selected fields from existing CTEs/joins directly
  - add `avg_trade_value_30d` only after checking latency
  - keep technical display values conditional
  - keep 3-year valuation median conditional until Phase 8
- [ ] Add or verify response fields:
  - `avg_trade_value_30d`
  - `dividend_yield`
  - `cash_dividend_ttm_per_share`
  - `dividend_years_paid_3y`
  - `payout_ratio` if available
  - `revenue_growth`
  - `profit_growth`
  - `debt_equity`
  - `free_float`
  - `foreign_room`
  - `foreign_room_pct`
  - `foreign_ownership_pct`
  - `max_foreign_pct`
  - `free_float_rate`
  - `pe_median_3y`, `pb_median_3y`, and observation counts after Phase 8
- [ ] If a field cannot be computed reliably, do not add a fake field. Mark the related preset capability as unavailable.
- [ ] Add backend ordering support for `theme_score` only if scoring is moved backend-side. V1 can score frontend-side after fetching a bounded result set.

Backend tests:

- [ ] `ticker__in=VCB,BID,SSI` returns only those tickers.
- [ ] Existing filters still work with `ticker__in`.
- [ ] Dividend yield filter works with non-null values.
- [ ] Market cap and trading value filters use VND units consistently.
- [ ] Response includes all fields claimed in frontend `Stock` type.
- [ ] Cache key changes when meaningful query params change and stays stable for identical params.
- [ ] Redis/cache failure does not crash stock overview, if practical to simulate with Django cache override.
- [ ] Heavy optional fields are not present in SQL unless their trigger param/filter is active.

Verification gate:

- [ ] `uv run python manage.py test clawdata.tests.StockOverviewParamsTests clawdata.tests.StockOverviewResponseTests --keepdb`
- [ ] If test names differ, run the targeted clawdata API tests and record the exact command.
- [ ] Record rough latency for `/api/v1/stocks/overview/?limit=100`.
- [ ] Record rough latency for a theme candidate query with `limit=2000`.

---

## Phase 4 - Theme Scoring And Explanations

Purpose: after fetching candidates, compute a deterministic `theme_score` and human-readable explanation. V1 scoring is frontend-side and must fetch a full bounded candidate set, usually `limit=2000`, so score sorting is not accidentally applied to only the first page.

Files to add/modify:

- [ ] `frontend/src/lib/screener/themePresets/scoring.ts`
- [ ] `frontend/src/lib/screener/themePresets/explanations.ts`
- [ ] `frontend/src/components/screener/stockDisplayModel.ts` if present in the active branch/worktree.
- [ ] `frontend/src/components/screener/StockDesktopTable.tsx` or current desktop table equivalent.
- [ ] `frontend/src/components/screener/StockMobileScannerTable.tsx` if present in the active branch/worktree.

Scoring rules:

- [ ] Normalize all metrics to 0..100 before applying weights.
- [ ] Higher-is-better metrics:
  - market cap
  - liquidity
  - ROE
  - earnings growth
  - revenue growth
  - dividend yield, capped to avoid extreme outliers
  - momentum, capped
- [ ] Lower-is-better metrics:
  - P/E when positive
  - P/B
  - debt/equity
- [ ] Valuation discount:
  - More negative discount is better until a floor, e.g. -50%.
  - Penalize if current earnings are negative.
- [ ] Basket priority:
  - Use a small bonus for direct FTSE basket or curated high-conviction baskets.
  - Do not allow basket priority alone to overcome failed hard filters.
- [ ] Missing metric handling:
  - Missing non-critical metric contributes neutral 50 only if theme can still be meaningful.
  - Missing critical metric disables that score component and records an explanation note.
- [ ] Theme result sorting:
  - Sort `theme_score` client-side in V1 after scoring all fetched candidates.
  - Keep normal backend sorting for ordinary stock columns.
  - Do not request `ordering=theme_score` from backend unless backend-side scoring is implemented later.

Explanation examples:

- `Dividend yield 7.2%, ROE 18.4%, liquidity passes threshold.`
- `Part of FTSE 2026 indicative basket; large market cap and high 30-day trading value.`
- `Brokerage segment; liquidity and earnings growth support market-upgrade sensitivity.`
- `Industrial park basket; positive profit and acceptable valuation.`

Tests:

- [ ] Score is deterministic for the same stock input.
- [ ] Failed hard filters exclude a stock even when basket priority is high.
- [ ] Missing non-critical metrics do not crash scoring.
- [ ] Explanation includes at least two concrete reasons when data is available.
- [ ] `theme_score` client-side sorting works ascending/descending over the full fetched candidate set.

Verification gate:

- [ ] `cd frontend && npm test`
- [ ] `cd frontend && npm run lint`

---

## Phase 5 - Store, URL, And State Integration

Purpose: make theme mode shareable and reversible without breaking manual filters.

Files to inspect/modify:

- [ ] `frontend/src/lib/store/filterStore.ts`
- [ ] `frontend/src/lib/hooks/useFilterUrlSync.ts`
- [ ] `frontend/src/pages/Screener.tsx`
- [ ] `frontend/src/lib/screener/buildScreenerQueryParams.ts`

State additions:

```ts
activeFilterMode: "theme" | "manual";
activeThemePresetId?: string;
activeThemeSegmentId?: string;
manualFilterDraft?: ScreenerFilterSnapshot;
```

Actions:

- [ ] `setFilterMode(mode)`
- [ ] `applyThemePreset(presetId, segmentId)`
- [ ] `clearThemePreset()`
- [ ] `restoreManualFilters()`
- [ ] `getActiveThemeSelection()`

URL params:

- [ ] `mode=theme`
- [ ] `theme=ftse_upgrade`
- [ ] `segment=ftse_direct`
- [ ] `mode=manual`
- [ ] Manual filters keep existing URL behavior.

Rules:

- [ ] Switching to theme mode stores current manual filters in `manualFilterDraft`.
- [ ] Applying a theme clears manual filters from the active query but keeps `manualFilterDraft`.
- [ ] Switching back to manual mode restores `manualFilterDraft` unless the user explicitly resets filters.
- [ ] Saved user presets remain separate from built-in theme presets.
- [ ] Existing `presets` localStorage format must not be broken.
- [ ] Unknown/deleted theme ids in URL fall back gracefully.
- [ ] URL params are canonicalized:
  - sort `ticker__in` values.
  - omit empty/default params.
  - keep array params stable.
- [ ] Do not put very large future baskets directly into share URLs; use backend preset ids if basket sizes grow materially.

Tests:

- [ ] Applying theme sets active mode and theme ids.
- [ ] Returning to manual restores prior manual filter snapshot.
- [ ] URL hydration opens the correct theme and segment.
- [ ] URL hydration handles unknown theme/segment ids gracefully.
- [ ] Equivalent theme query plans produce identical canonical params.
- [ ] Existing saved filter tests still pass.

Verification gate:

- [ ] `cd frontend && npm test`
- [ ] `cd frontend && npm run lint`

---

## Phase 6 - Desktop UI

Files to inspect/modify:

- [ ] `frontend/src/pages/Screener.tsx`
- [ ] `frontend/src/components/screener/FilterWorkbench.tsx`
- [ ] `frontend/src/components/screener/StockTable.tsx` or current desktop results table.
- [ ] New `frontend/src/components/screener/themes/ThemePresetPanel.tsx`
- [ ] New `frontend/src/components/screener/themes/ThemePresetCard.tsx`
- [ ] New `frontend/src/components/screener/themes/ThemeSegmentChips.tsx`
- [ ] New `frontend/src/components/screener/themes/ActiveThemeSummary.tsx`

Tasks:

- [ ] Add desktop segmented control for `Lọc chủ đề` / `Lọc thủ công`.
- [ ] Add theme panel with cards grouped by parent theme.
- [ ] Render `Nâng hạng FTSE Russell` as one parent card with three child chips:
  - `Trực tiếp vào rổ`
  - `Ngân hàng`
  - `Chứng khoán`
- [ ] Ensure there are no top-level cards named standalone `Ngân hàng hưởng lợi nâng hạng` or `Chứng khoán hưởng lợi thanh khoản`.
- [ ] Show active theme summary above results.
- [ ] Add theme score column where relevant.
- [ ] Add explanation access:
  - desktop row hover/context panel, or
  - small `Lý do` button in row actions.
- [ ] Required columns from the active theme should be displayed by default, while preserving user column picker behavior if present.
- [ ] Existing manual filter UI remains intact.

Desktop QA:

- [ ] Apply each V1 preset and verify a result query is made.
- [ ] Sort results by a normal column after theme apply.
- [ ] Switch from theme to manual and back.
- [ ] Confirm saved user filter presets still work.

Verification gate:

- [ ] `cd frontend && npm test`
- [ ] `cd frontend && npm run lint`
- [ ] `cd frontend && npm run build`
- [ ] `cd frontend && npm run test:smoke:desktop` if script exists.

---

## Phase 7 - Mobile UI

Files to inspect/modify:

- [ ] `frontend/src/pages/Screener.tsx`
- [ ] `frontend/src/components/screener/MobileFilterSheet.tsx`
- [ ] `frontend/src/components/screener/StockMobileScannerTable.tsx` if present.
- [ ] New `frontend/src/components/screener/themes/MobileThemePresetPanel.tsx`
- [ ] New `frontend/src/components/screener/themes/MobileThemePresetSheet.tsx` only if cards become too dense inline.

Tasks:

- [ ] Add mobile segmented control:
  - `Chủ đề`
  - `Thủ công`
- [ ] In `Chủ đề`, show compact vertical cards.
- [ ] Parent card `Nâng hạng FTSE Russell` expands/collapses child chips.
- [ ] Child segment chips must be touch targets >= 40px high.
- [ ] Active theme summary must fit in one compact strip above the result table.
- [ ] Result table keeps frozen first column and sortable headers.
- [ ] `Lý do` can open a mobile sheet for the selected row.
- [ ] Avoid nested cards; use unframed list sections where possible.
- [ ] Text must not overflow buttons/cards at 360px width.

Mobile QA:

- [ ] 390x844: apply `Cổ tức tiền mặt cao`, verify no horizontal page overflow.
- [ ] 390x844: apply `Nâng hạng FTSE > Chứng khoán`, verify child segment is visible and result table appears.
- [ ] 360x740: active theme summary does not cover result rows.
- [ ] Switch to manual mode, open manual filter sheet, apply a range filter.

Verification gate:

- [ ] `cd frontend && npm run test:smoke:mobile` if script exists.
- [ ] If no script exists, use Playwright against `/screener` at 390x844 and save screenshots under `frontend/output/playwright/mobile/`.
- [ ] `cd frontend && npm run build`
- [ ] `cd frontend && npm run lint`

---

## Phase 8 - Backend Capability Upgrade For 3-Year Valuation

This phase can ship after the first theme UI, but the live DB audit already confirmed the data source. The remaining work is API/query implementation, latency control, and coverage handling.

Goal:

- Enable `Định giá thấp hơn trung bình 3 năm`.

Backend tasks:

- [x] Identify historical valuation source:
  - use `market_daily.valuation_snapshot.pe_ttm` and `market_daily.valuation_snapshot.pb`
  - require enough observations over the trailing 3 years
- [ ] Keep 3-year valuation computation conditional:
  - enabled by valuation theme/filter request only, or
  - moved to a pre-aggregated/materialized table if inline median is slow.
- [ ] Compute median P/E and P/B over trailing 3 years.
- [ ] Exclude invalid values:
  - P/E <= 0
  - P/B <= 0
  - extreme outliers if caused by bad data.
- [ ] Add observation counts:
  - `pe_observation_days_3y`
  - `pb_observation_days_3y`
- [ ] Add fields to stock overview:
  - `pe_median_3y`
  - `pb_median_3y`
  - `pe_discount_to_3y_median_pct`
  - `pb_discount_to_3y_median_pct`
  - `pe_observation_days_3y`
  - `pb_observation_days_3y`
- [ ] Add filters:
  - `pe_discount_3y_max`
  - `pb_discount_3y_max`
  - `valuation_observation_days_3y_min`
- [ ] Add tests for valid, missing, and outlier cases.

Frontend tasks:

- [ ] Enable `valuation_below_3y_average` preset when backend capability is present.
- [ ] Show coverage/exclusion copy for symbols without enough 3-year observations.
- [ ] Add columns to desktop and mobile result table.
- [ ] Add explanation text for valuation discount.

Verification gate:

- [ ] Backend targeted tests pass.
- [ ] Frontend theme preset tests pass.
- [ ] Manual screener filters still pass.
- [ ] Latency of default stock overview without valuation fields is unchanged within an acceptable margin.
- [ ] Latency of valuation theme query is recorded and stays below the existing 60s statement timeout with headroom.

---

## Phase 9 - Documentation And Maintenance Workflow

Files to create/modify:

- [ ] `docs/superpowers/specs/2026-07-05-screener-theme-presets-design.md`
- [ ] `docs/superpowers/plans/2026-07-05-screener-theme-presets-implementation-plan.md` update with final field names after implementation.
- [ ] Optional: `frontend/src/lib/screener/themePresets/README.md`

Documentation tasks:

- [ ] Document every basket:
  - source
  - as-of date
  - update cadence
  - owner/manual update rule
- [ ] Document why banks and securities are segments under FTSE upgrade, not top-level themes.
- [ ] Document disabled/deferred theme behavior.
- [ ] Add a maintenance checklist for FTSE basket update after 2026-08-21.

---

## Data Quality And Guardrails

- Theme presets are product discovery tools, not investment advice.
- UI copy must say "phù hợp tiêu chí" or "được chọn theo bộ lọc", not "nên mua".
- If a theme relies on unavailable data, show `Chưa đủ dữ liệu` instead of silently weakening the filter.
- If a curated basket includes delisted/unknown tickers, exclude them and show a maintenance warning in dev/test.
- Cap trailing dividend calculations at the latest valid trading/reference date unless the UI explicitly marks future announced dividends.
- Do not mix future announced corporate actions into trailing yield/consistency metrics.
- When metric source dates differ, avoid copy that implies all values are same-day data.
- Keep backend API values in canonical VND/ratio units and perform currency/language formatting in frontend only.
- Keep new ordering/filter params whitelisted; do not accept arbitrary field names.
- If a basket result count is zero after hard filters, show:
  - active criteria,
  - which criteria removed candidates,
  - option to relax filters if we decide to support that later.
- Hard filters must always beat score.

---

## Global Verification Commands

Run from repository root unless noted.

```bash
cd frontend && npm test
cd frontend && npm run lint
cd frontend && npm run build
uv run python manage.py test clawdata.tests.StockOverviewParamsTests clawdata.tests.StockOverviewResponseTests --keepdb
```

If smoke scripts exist:

```bash
cd frontend && npm run test:smoke:desktop
cd frontend && npm run test:smoke:mobile
```

Expected:

- Build exits 0.
- Unit tests exit 0.
- Lint exits 0.
- Backend targeted tests exit 0.
- Desktop and mobile screener smoke tests verify both theme and manual modes.

---

## Rollout Checklist

- [x] Phase 0 audit completed and unavailable metrics listed.
- [ ] Theme model and baskets merged with tests.
- [ ] Query planning merged with tests.
- [ ] Backend `ticker__in` and required payload fields verified.
- [ ] API contract remains backward compatible and additive.
- [ ] Query params are canonicalized to protect URL length and cache reuse.
- [ ] Cache behavior and Redis fallback verified.
- [ ] Latency measured for default, `limit=2000`, and valuation-theme queries.
- [ ] Data freshness/look-ahead rules verified for dividend and valuation themes.
- [ ] i18n and currency/unit display verified on desktop and mobile.
- [ ] Theme mode can be hidden/rolled back without breaking manual mode.
- [ ] Missing backend fields disable affected presets rather than breaking UI.
- [ ] Desktop UI merged and smoke-tested.
- [ ] Mobile UI merged and smoke-tested.
- [ ] `Định giá thấp hơn trung bình 3 năm` either enabled with backend data or visibly disabled.
- [ ] FTSE basket update reminder created for 2026-08-21.
- [ ] Final screenshots saved:
  - desktop theme list
  - desktop active theme results
  - mobile theme list
  - mobile active theme results
