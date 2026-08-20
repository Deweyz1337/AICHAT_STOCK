# CLAW Intraday Field Audit

## Phase 1 Decision

Statistics remains a placeholder page until intraday field semantics are audited. The backend may expose a bounded, flat, source-visible endpoint for internal verification, but the frontend must not publish explanations, rankings, color scales, investment labels, or trading conclusions from intraday features in Phase 1.

## Initial Source

Use `public.intraday_feature_daily` first.

Local DB snapshot observed:

- Row count: 3,783
- Date range: `2026-05-13` to `2026-06-02`

## Existing Columns

```text
symbol
session_date
as_of
is_final
feature_version
data_phase
buy_vol
sell_vol
ofi
buy_sell_ratio
vwap
trade_count
trade_intensity
large_order_share
whale_pressure
vpin
kyle_lambda
amihud
realized_vol
efficiency_ratio
morning_buy_vol
morning_sell_vol
morning_ofi
afternoon_buy_vol
afternoon_sell_vol
afternoon_ofi
last_30m_ofi
atc_ofi
liquidity_regime
coverage_ratio
warnings
updated_at
```

## Initial Endpoint Contract

```text
GET /api/v1/statistics/intraday/?date=YYYY-MM-DD&limit=100&offset=0
```

Initial query shape:

```sql
select ...
from public.intraday_feature_daily
where session_date = %s
order by symbol asc
limit %s offset %s;
```

Initial response fields:

```text
symbol
session_date
as_of
is_final
feature_version
data_phase
buy_vol
sell_vol
ofi
vwap
trade_count
morning_ofi
afternoon_ofi
last_30m_ofi
atc_ofi
coverage_ratio
warnings
updated_at
```

If `date` is omitted later, default resolution must first select `max(session_date)` and then query by that date. Do not scan raw intraday tables for public API responses.

## Required Source Visibility

Whenever intraday features are shown, include:

```text
coverage_ratio
is_final
data_phase
feature_version
as_of
```

## Fields Held Back Until Audited

Do not publish explanations, rankings, filters, heat colors, or trading labels for:

```text
buy_sell_ratio
trade_intensity
large_order_share
whale_pressure
vpin
kyle_lambda
amihud
realized_vol
efficiency_ratio
liquidity_regime
warnings
agent highlights
risk flags
```

Keep these out of Phase 1 public display:

```text
raw tick rows
raw big-order rows
15m bar drilldowns
agent summaries
foreign-flow intraday interpretation
proprietary/self-trading claims
```

## Related Tables Not Public Phase 1 Sources

```text
public.intraday_feature_bar
public.intraday_agent_summary_daily
public.intraday_raw_ledata
public.intraday_raw_bigorder
public.intraday_universe_snapshot
market_daily.equity_trading_stats_intraday_snapshot
```

## Index Notes

Existing indexes are adequate for the initial date-bounded endpoint:

```text
public.intraday_feature_daily primary key:
(symbol, session_date, feature_version)

public.intraday_feature_daily date index:
(session_date, symbol)
```

No new index is required for Phase 1 unless the endpoint adds cross-date filters, `is_final` filters across many dates, or heavy feature-version selection logic.

## Implementation Files

```text
backend/clawdata/intraday_queries.py
backend/clawdata/views.py
backend/companies/urls.py
frontend/src/pages/StatisticsPage.tsx
frontend/src/lib/hooks/useIntradayStatistics.ts
docs/CLAWDATA_API.md
docs/CLAW_PERFORMANCE_CONTRACT.md
```
