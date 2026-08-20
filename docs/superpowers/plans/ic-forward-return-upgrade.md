# IC Forward Return Upgrade - Next-Open Proxy + Prereference Close

> **Status**: Revised design  
> **Date**: 2026-06-30  
> **Impact**: Factor IC freshness, stock ranking timeliness, CA readiness, database schema

---

## 1. Decision Summary

The Factor IC upgrade should move away from the current delayed T+2 open-to-open return and use a **next-open proxy** return series.

This is not standard close-to-close. The computation can initially use adjusted `close_price`, but the intended semantics are:

```python
P0  = close[T] / open[T] - 1
P1+ = ic_prereference_close[T + lag] / ic_prereference_close[T] - 1
```

Where:

- `ic_prereference_close[T]` represents the best available proxy for `open[T + 1]`.
- On normal days, `ic_prereference_close[T] = close_price[T]`.
- If the next trading day is an ex-date, `ic_prereference_close[T] = close_price[T] * CA_factor`.

The practical goal is to approximate open-to-open IC without waiting for the next session's open data, while reducing corporate-action edge-case error.

---

## 2. Current Production Behavior

Current code path:

- `backend/clawdata/factor_ic/ic.py`
- `backend/clawdata/management/commands/compute_factor_ic.py`

Current formula:

```python
fwd_ret(lag) = open[T + lag + 2] / open[T + 1] - 1
```

Current horizons:

```python
LAGS = [1, 2, 3, 5, 10, 20, 60, 120]
```

Current problems:

- IC freshness is delayed because P1 needs future opens beyond the newest EOD data.
- `P0` is missing.
- `P120` is expensive and less useful for the near-term ranking workflow.
- Daily IC write mode currently risks replacing too much history if not bounded.
- The DB has no `ic_prereference_close` column yet.

Production audit on VPS `ubuntu@23.142.84.61` on 2026-06-30:

- `market_daily.price_history`: latest `trading_date = 2026-06-29`.
- `price_history`: about 3.16M rows, 1,573 symbols.
- `price_history` has adjusted `open_price`, `close_price`, unadjusted OHLC, and adjustment metadata.
- No `ic_prereference_*` or `ic_*` price columns exist.
- `tradingweb_events.corporate_action_normalized`: max `exright_date = 2026-06-29`; future rows were 0 before Phase 2.
- `tradingweb_ref.factor_ic_summary` currently has horizons `[1, 2, 3, 5, 10, 20, 60, 120]`.

---

## 3. Empirical Check

On the current production DB, the proxy is acceptable for VN100/liquid names and should be deployed with monitoring.

Adjusted `close[T]` vs adjusted `open[T+1]`, VN100 sample from 2025 onward:

| Case | Mean abs diff | Median abs diff | P90 | P95 | P99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Normal next day | 0.675% | 0.362% | 1.516% | 2.303% | 6.811% |
| Next day is ex-date | 1.559% | 1.068% | 3.268% | 4.551% | 7.018% |

Forward-return proxy vs actual next-open return on VN100:

| Horizon | Mean abs diff | Median abs diff | P95 | Correlation |
| --- | ---: | ---: | ---: | ---: |
| P1 | 0.915% | 0.534% | 2.955% | 0.787 |
| P2 | 0.967% | 0.556% | 3.261% | 0.880 |
| P5 | 0.989% | 0.560% | 3.505% | 0.950 |
| P20 | 1.074% | 0.605% | 4.061% | 0.988 |

Recommendation:

- Use this design for VN100/liquid universe first.
- Do not extrapolate the measured error to all 1,500+ symbols without a separate liquidity filter.
- Track proxy error after deployment: `abs(ic_prereference_close[T] - open[T+1]) / open[T+1]`.

---

## 4. Target Design

### 4.1 Horizon Set

Use:

```python
LAGS = [0, 1, 2, 3, 5, 10, 20, 60]
```

Meaning:

- `P0`: same-day intraday return, `close[T] / open[T] - 1`.
- `P1+`: next-open proxy return.
- Remove `P120`.

### 4.2 Price Preference

The future-proof price preference should be:

```sql
COALESCE(ic_prereference_close, close_price)
```

Phase 1 can use `close_price` directly because the column does not exist yet.

Phase 3 adds `ic_prereference_close` and changes the IC loader to prefer it.

### 4.3 Corporate Action Edge Case

Normal day:

```text
ic_prereference_close[T] = close_price[T]
```

If the next trading day is an ex-date:

```text
ic_prereference_close[T] = close_price[T] * single_event_factor
```

This corrects the most important edge case: the market's next open is already ex-right/ex-dividend, while the previous close must be projected into the same reference frame.

---

## 5. Phase Plan

### Phase 1 - Base Next-Open Proxy IC

Implement in the TradingWeb codebase:

```text
C:\Users\WE\Projects\TRADINGWEB
```

Scope:

- Change Factor IC horizons to `[0, 1, 2, 3, 5, 10, 20, 60]`.
- Compute `P0 = close / open - 1`.
- Compute `P1+ = close.shift(-lag) / close - 1` as the base next-open proxy.
- Preserve daily IC history by replacing only the recomputed date range in daily mode.
- Keep backfill mode as a full refresh.
- Do not add DB columns yet.

Deliverable plan:

- `docs/superpowers/plans/2026-06-30-ic-next-open-proxy-phase1.md`

### Phase 2 - CA Lookahead

Implement in the CLAW codebase:

```text
C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL
```

Runtime on VPS:

```text
/opt/claw
```

Rule:

- Edit locally first.
- Sync/deploy to VPS afterward.
- Do not hot-edit `/opt/claw` except read-only inspection or emergency rollback.

Scope:

- Crawl and store future corporate actions into `tradingweb_events.corporate_action_normalized`.
- Keep factor recomputation and `price_history` adjustment capped at the current trading date.
- Do not compute `ic_prereference_close` yet.

Deliverable plan:

- `docs/superpowers/plans/2026-06-30-ic-ca-lookahead-phase2.md`

### Phase 3 - Prereference Close Engine

Implement in the TradingWeb codebase.

Scope:

- Add `ic_prereference_close` and metadata columns to `market_daily.price_history`.
- Add a post-EOD command that resets latest rows to identity and applies next-session CA factors where needed.
- Change Factor IC loader to use `COALESCE(ic_prereference_close, close_price)`.
- Add verification queries and monitoring for proxy error.

Deliverable plan:

- `docs/superpowers/plans/2026-06-30-ic-prereference-close-phase3.md`

### Later Phase - Ranking Multi-Horizon

Only after IC semantics stabilize:

- Decide whether `factor_stock_rank` should remain one horizon per `(trading_date, symbol)` or support multiple horizons.
- Consider primary key change or a sibling rank table.
- Add UI/API support for horizon selection.

---

## 6. Non-Goals

Do not do these in the current IC freshness plan:

- Do not add many return columns to `price_history`.
- Do not add separate `ic_open_price` / `ic_close_price` columns.
- Do not apply future CA factors to adjusted OHLC before the corresponding market data exists.
- Do not rebuild ranking schema until the IC return semantics are verified.

---

## 7. Recommended Implementation Order

1. Implement Phase 1 and backfill IC using the base next-open proxy.
2. Implement Phase 2 so future CA rows exist before the next trading session.
3. Implement Phase 3 to populate `ic_prereference_close` after EOD.
4. Compare IC summaries before/after Phase 3 on VN100.
5. Decide whether ranking should use P5, P10, P20, or multiple horizons.

This order minimizes schema churn while still reaching the original objective: fresher IC with a targeted corporate-action correction.
