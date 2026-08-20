# CLAW Performance Contract

## Preserved Runtime Concepts

- Flat list APIs for Market and Screener.
- Field projection: select only columns required by the response contract.
- List/detail separation: list responses must not embed financial statements, chart series, ownership trees, policy content, or other detail-only data.
- Hard limits: public list endpoints reject bulk-dump limits.
- Whitelist filters and ordering fields.
- Index-aware access paths for ticker, exchange, industry, report period, and date filters.
- Frontend virtualization for large tables.
- Short-lived client cache for market data and longer cache for reference data.
- Existing currency-rate flow through `ExchangeRate`, `fetch_rates`, and `/api/v1/core/exchange-rates/`.
- Nginx static asset caching and optional measured backend response caching only after endpoint budgets show need.

## Rejected Legacy Dependencies

- No `norm_*` financial schema dependency.
- No old financial tables as source of truth.
- No health scoring SQL dependency: scoring is computed at request time in `clawdata/health_scoring.py` from CLAW canonical tables (no SQL objects or materialized views).
- No middleware-based data correction or performance patching.

## Endpoint Budgets

| Endpoint | Max rows | Payload shape | Required access pattern |
|---|---:|---|---|
| `/api/v1/stocks/overview/` | 100 | flat rows | latest market/ratio rows, single/multi exchange and industry filters, whitelist ordering |
| `/api/v1/companies/{ticker}/daily-candles/` | 500 | flat OHLCV rows | ticker + descending date |
| `/api/v1/financials/reports/` | 12 periods | schema-aware statement groups | ticker + report type + term + period |
| `/api/v1/statistics/intraday/` | 100 | flat verified rows | date + ticker or ranked metric |
| `/api/v1/macro/*` | endpoint-specific | compact heatmap rows | indicator + date |

## Stock Overview Initial Columns

Start from the active stock overview contract, mapped only to CLAW canonical tables.

| Field group | Fields |
|---|---|
| Identity | `ticker`, `exchange` |
| Company names | Vietnamese/current DB name, English, Simplified Chinese, Traditional Chinese |
| Industry | ICB level 1 id/name/i18n names, ICB level 4 id/name/i18n names |
| Timeframe performance | `change_1d`, `change_1w`, `change_1m`, `change_6m`, `change_1y`, `change_3y` |
| Liquidity | `volume`, `avg_volume_30d` |
| Valuation and ratios | `market_cap`, `pe_ratio`, `pb_ratio`, `roe`, `roa` |
| Metadata | `last_updated` |

Do not add financial statement rows, ownership trees, article content, or chart series to this list response.

Supported high-volume filters are intentionally bounded: `exchange`,
`exchange__in`, `sector__code`, `industry__code`, `industry__code__in`,
`pe_ratio_min/max`, `pb_ratio_min/max`, `market_cap_min/max`, `roe_min/max`,
`roa_min/max`, and whitelist `ordering`. `exchange__in` maps frontend
`HOSE,HNX,UPCOM` to canonical `VNINDEX,HNXIndex,UpcomIndex` before SQL is
compiled.

## Local Index Findings

### equity_core

- `stock_profile`: primary key on `symbol`.
- `icb_industry`: primary key on `icb_code`.
- `stock_statements`: primary key on `(symbol, year, period, frequency, stmt_type, field_code)`.
- `stock_statements`: query indexes on `(symbol, stmt_type, frequency, year desc, period desc, field_code)` and `(symbol, stmt_type, frequency, field_code, year desc, period desc)`.
- `fiintrade_field_catalog`: primary key on `(stmt_type, field_code)`.

### equity_ratios

- `stock_ratios`: primary key on `(symbol, year, period, frequency)`.
- `stock_ratios`: query index on `(symbol, frequency, year desc, period desc)`.
- `icb_ratios`: query index on `(icb_code, frequency, year, period)`.

### market_daily

- `price_history`: primary key on `(symbol, trading_date, instrument_type)`.
- `price_history`: indexes on `trading_date` and `(trading_date, symbol)`.
- `equity_trading_stats`: primary key on `(symbol, trading_date)` and index on `trading_date`.
- `valuation_snapshot`: primary key on `(symbol, trading_date)` and index on `trading_date`.
- Proprietary trading tables have date/symbol indexes suitable for future ranked views.

### public intraday

- `intraday_feature_daily`: primary key on `(symbol, session_date, feature_version)` and index on `(session_date, symbol)`.
- `intraday_feature_bar`: primary key on `(symbol, session_date, bar_start, bar_size, feature_version)` and index on `(session_date, symbol, bar_start)`.
- Raw intraday tables have `(symbol, session_date, trunc_time)` indexes.
- Universe snapshot has primary key on `(session_date, market, symbol)`.

### core_macro

- `macro_observation_fact`: primary key on `(country_code, metric_code, period_start, source_id, vintage_date)` and query index on `(metric_code, period_start)`.
- `macro_series_catalog`: primary key on `metric_code`.
- `macro_summary_monthly`: primary key on `period_start`.
- `macro_summary_provenance`: primary key on `(period_start, metric_code)`.

## Index Policy

Do not add indexes before measuring endpoint performance. If `EXPLAIN` or smoke timings show a missing access path, create a reviewed ops script at `deploy/direct/sql/001_claw_read_indexes.sql`. Use `CREATE INDEX CONCURRENTLY` where PostgreSQL allows it. The runtime application role remains read-only.

## Cache Policy

| Layer | Policy |
|---|---|
| React Query market data | short stale time for stock-list freshness |
| React Query reference data | longer stale time for sector/reference metadata |
| Currency rates | load through `/api/v1/core/exchange-rates/`, persist selected currency, refresh rates by `fetch_rates` command |
| Backend API response cache | disabled by default until endpoint timings show need; if enabled, document key, TTL, invalidation, and affected endpoint |
| Nginx cache | cache frontend static assets; do not cache personalized or future authenticated API responses |

## Measurement Log

Record local and VPS smoke timings here before public deploy.

Local smoke commands must set the CLAW DSN explicitly:

```text
POSTGRES_DB=openclaw
POSTGRES_USER=claw_readonly
POSTGRES_PASSWORD=openclaw
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=15432
```

Django's default development database points to the CLAW local tunnel defaults, but smoke commands should still set the DSN explicitly for reproducibility.

| Date | Environment | Endpoint | Rows | Status | Time ms | Notes |
|---|---|---|---:|---:|---:|---|
| 2026-06-03 | local CLAW DSN | `/api/v1/stocks/overview/?limit=100` | 100 | 200 | 945.95 | Initial smoke via Django test client |
| 2026-06-03 | local CLAW DSN | `/api/v1/stocks/overview/?limit=2` | 2 | 200 | 1093.93 | Direct tunnel to VPS through Django test client; returned count 1564 |
| 2026-06-03 | local CLAW DSN | `/api/v1/stocks/overview/?limit=2&exchange=HOSE` | 2 | 200 | not timed | Returned count 424 |
| 2026-06-03 | local CLAW DSN | `/api/v1/stocks/overview/?limit=2&exchange__in=HOSE,HNX` | 2 | 200 | not timed | Returned count 726; verifies multi-exchange contract |
| 2026-06-03 | local CLAW DSN | `/api/v1/companies/FPT/daily-candles/?limit=500` | 500 | 200 | 80.22 | Initial smoke via Django test client |
| 2026-06-03 | local CLAW DSN | `/api/v1/financials/reports/?ticker=FPT&type=BCTT&limit=12&term_type=2` | 12 periods | 200 | 1128.84 | Initial smoke via Django test client |
| 2026-06-03 | local CLAW DSN | `/api/v1/statistics/intraday/?limit=2` | 2 | 200 | 99.21 | Direct tunnel to VPS through Django test client; returned count 368; `audit_required` |
| 2026-06-03 | local CLAW DSN | `/api/v1/macro/heatmap/` | compact groups | 200 | 12.91 | Direct tunnel to VPS through Django test client; returned period 2025-12; `audit_required` |
| 2026-06-03 | local CLAW default settings | `/api/v1/stocks/overview/?limit=2` | 2 | 200 | 1588.06 | Post-patch smoke using Django default `openclaw` tunnel settings |
| 2026-06-03 | local CLAW default settings | `/api/v1/companies/FPT/` | 1 | 200 | 52.35 | Post-patch smoke |
| 2026-06-03 | local CLAW default settings | `/api/v1/companies/FPT/daily-candles/?limit=5` | 5 | 200 | 39.77 | Post-patch smoke |
| 2026-06-03 | local CLAW default settings | `/api/v1/financials/reports/?ticker=FPT&type=BCTT&limit=1&term_type=2` | 1 period | 200 | 182.48 | Post-patch smoke |
| 2026-06-03 | local CLAW default settings | `/api/v1/statistics/intraday/?limit=2` | 2 | 200 | 81.08 | Post-patch smoke |
| 2026-06-03 | local CLAW default settings | `/api/v1/macro/heatmap/` | compact groups | 200 | 20.81 | Post-patch smoke |
