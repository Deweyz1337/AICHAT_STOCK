# IC Next-Open Proxy Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move Factor IC from delayed VN T+2 open-to-open returns to a fresher next-open proxy return, add `P0`, remove `P120`, and preserve full historical IC rows when the daily job runs.

**Architecture:** Keep Phase 1 deliberately narrow. Use existing adjusted `market_daily.price_history.open_price` and `close_price`. `P0` uses `close/open`. `P1+` uses adjusted `close_price` as the temporary next-open proxy. Do not add `ic_prereference_close` yet; Phase 3 will add that column and update the loader to prefer it.

**Tech Stack:** Django management command, PostgreSQL materialized/ref tables in `tradingweb_ref`, pandas/numpy, Django unittest discovery through `python manage.py test`.

---

## Verified Production Context

Checked on VPS `ubuntu@23.142.84.61` on 2026-06-30:

- `market_daily.price_history`: latest `trading_date = 2026-06-29`, about 3.16M rows, 1,573 symbols.
- Existing price columns are adjusted `open_price`, `close_price` plus `unadjusted_*` and adjustment metadata.
- No `ic_prereference_*` or `ic_*` price columns exist.
- Current Factor IC code uses `open_panel.shift(-(lag + 2)) / open_panel.shift(-1) - 1.0`.
- `tradingweb_ref.factor_ic_summary` currently has horizons `[1, 2, 3, 5, 10, 20, 60, 120]`; no `P0`.
- `factor_stock_rank` only has `eval_horizon = 20` and primary key `(trading_date, symbol)`.
- Daily IC mode must not truncate the full historical IC result set.

## Terminology

Use "next-open proxy", not "close-to-close".

The Phase 1 formula for `P1+` is computationally close-based:

```python
proxy_return[lag] = close_panel.shift(-lag) / close_panel - 1.0
```

But the intended meaning is:

```python
proxy_return[lag] = next_open_proxy[T + lag] / next_open_proxy[T] - 1.0
```

In Phase 1, `next_open_proxy` is simply adjusted `close_price`. In Phase 3, it becomes `COALESCE(ic_prereference_close, close_price)`.

## File Structure

- Modify `backend/clawdata/factor_ic/ic.py`
  - Change `LAGS` to `[0, 1, 2, 3, 5, 10, 20, 60]`.
  - Change `forward_returns()` to accept both `open_panel` and `proxy_close_panel`.
  - Use `P0 = close / open - 1`.
  - Use next-open proxy returns for `P1+`.

- Modify `backend/clawdata/management/commands/compute_factor_ic.py`
  - Pass both `panels["open"]` and `panels["close"]` into `forward_returns()`.
  - Update command output labels from `T+2 VN` to `next-open proxy`.
  - Preserve `factor_ic_daily` history in daily mode by deleting/replacing only recomputed date-range rows.
  - Keep backfill mode as a full refresh.

- Create `backend/clawdata/factor_ic/tests/__init__.py`
  - Makes test package importable by Django test runner.

- Create `backend/clawdata/factor_ic/tests/test_ic_forward_returns.py`
  - Pure unit tests for horizons and return formulas.

- Create `backend/clawdata/tests/test_compute_factor_ic_write_mode.py`
  - Unit tests around SQL write behavior in backfill vs daily mode.

---

### Task 1: Add Forward Return Tests

- [x] Create `backend/clawdata/factor_ic/tests/__init__.py`.
- [x] Create `backend/clawdata/factor_ic/tests/test_ic_forward_returns.py`.
- [x] Assert `LAGS == [0, 1, 2, 3, 5, 10, 20, 60]`.
- [x] Assert `P0 = close / open - 1`.
- [x] Assert `P1 = close.shift(-1) / close - 1`.
- [x] Assert `P2 = close.shift(-2) / close - 1`.
- [x] Assert no `P120` horizon is produced.
- [x] Assert missing prices remain `NaN` instead of being filled.

Example test shape:

```python
from __future__ import annotations

import math

import pandas as pd
from django.test import SimpleTestCase

from clawdata.factor_ic.ic import LAGS, forward_returns


class ForwardReturnsNextOpenProxyTests(SimpleTestCase):
    def test_lags_include_p0_and_exclude_p120(self):
        self.assertEqual(LAGS, [0, 1, 2, 3, 5, 10, 20, 60])

    def test_p0_is_intraday_close_over_open(self):
        dates = pd.date_range("2026-01-01", periods=3)
        open_panel = pd.DataFrame({"AAA": [100.0, 110.0, 120.0]}, index=dates)
        close_proxy = pd.DataFrame({"AAA": [105.0, 121.0, 132.0]}, index=dates)

        result = forward_returns(open_panel, close_proxy)

        self.assertAlmostEqual(result[0].loc[dates[0], "AAA"], 0.05)

    def test_p1_uses_next_open_proxy_over_current_proxy(self):
        dates = pd.date_range("2026-01-01", periods=3)
        open_panel = pd.DataFrame({"AAA": [100.0, 110.0, 120.0]}, index=dates)
        close_proxy = pd.DataFrame({"AAA": [105.0, 115.5, 138.6]}, index=dates)

        result = forward_returns(open_panel, close_proxy)

        self.assertAlmostEqual(result[1].loc[dates[0], "AAA"], 0.10)
        self.assertTrue(math.isnan(result[1].loc[dates[-1], "AAA"]))
```

Run the focused test and confirm it fails before implementation:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
python manage.py test clawdata.factor_ic.tests.test_ic_forward_returns
```

### Task 2: Implement Next-Open Proxy Forward Returns

- [x] Modify `backend/clawdata/factor_ic/ic.py`.
- [x] Set:

```python
LAGS = [0, 1, 2, 3, 5, 10, 20, 60]
```

- [x] Implement:

```python
def forward_returns(open_panel: pd.DataFrame, close_proxy_panel: pd.DataFrame) -> dict[int, pd.DataFrame]:
    returns: dict[int, pd.DataFrame] = {}
    returns[0] = close_proxy_panel / open_panel - 1.0
    for lag in LAGS:
        if lag == 0:
            continue
        returns[lag] = close_proxy_panel.shift(-lag) / close_proxy_panel - 1.0
    return returns
```

- [x] Keep the public function name `forward_returns()` to avoid broad caller churn.
- [x] Add a docstring explaining that `close_proxy_panel` is a next-open proxy and will become `COALESCE(ic_prereference_close, close_price)` in Phase 3.
- [x] Run the focused forward-return tests again.

### Task 3: Update Factor IC Command Wiring

- [x] Modify `backend/clawdata/management/commands/compute_factor_ic.py`.
- [x] Change the call from:

```python
fwd = forward_returns(panels["open"])
```

to:

```python
fwd = forward_returns(panels["open"], panels["close"])
```

- [x] Update CLI/log labels to say `next-open proxy + P0`.
- [x] Ensure all result persistence loops handle `P0`.
- [x] Ensure no loop assumes all horizons are positive.

### Task 4: Preserve Daily IC History

- [x] Inspect the current daily write path in `compute_factor_ic.py`.
- [x] Keep full truncation only for backfill/full refresh mode.
- [x] In daily mode, determine the min/max `trading_date` present in the recomputed `daily` frame.
- [x] Delete only rows in that bounded range before inserting the recomputed rows.
- [x] Apply the same bounded replacement to summary/rank tables only where those rows are recomputed.

Recommended SQL pattern:

```sql
DELETE FROM tradingweb_ref.factor_ic_daily
WHERE trading_date BETWEEN %s AND %s;
```

Use table-specific horizon/date filters where the table shape requires them.

### Task 5: Add Write-Mode Tests

- [x] Create `backend/clawdata/factor_ic/tests/test_compute_factor_ic_write_mode.py`.
- [x] Test that backfill mode still uses full refresh semantics.
- [x] Test that daily mode emits bounded delete SQL instead of full truncate.
- [x] Test that bounded replacement uses the recomputed date range.
- [x] Mock DB cursors/connections; do not require a live PostgreSQL database for unit tests.

### Task 6: Verification

- [x] Run focused tests:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
python manage.py test clawdata.factor_ic.tests.test_ic_forward_returns clawdata.factor_ic.tests.test_compute_factor_ic_write_mode
```

- [x] Run dry-run IC command locally until DB connection boundary; full command requires VPS/DB environment:

```powershell
python manage.py compute_factor_ic --mode daily
```

- [ ] If local DB is available, run write mode on a narrow fixture/date range first.
- [ ] On VPS after deployment, verify:

```sql
SELECT DISTINCT horizon
FROM tradingweb_ref.factor_ic_summary
ORDER BY horizon;
```

Expected:

```text
0, 1, 2, 3, 5, 10, 20, 60
```

### Task 7: Production Rollout Notes

- [ ] Deploy after market close, not during active writes.
- [ ] Run one full backfill after code deployment so all historical IC rows use the same horizon semantics.
- [ ] Then enable daily mode.
- [ ] Compare latest IC date before/after:

```sql
SELECT horizon, MAX(trading_date)
FROM tradingweb_ref.factor_ic_daily
GROUP BY horizon
ORDER BY horizon;
```

Expected:

- `P0` should reach the latest EOD date.
- `P1` should reach latest EOD minus one trading day.
- Longer horizons should be delayed only by their horizon, not by the old `+2` open offset.

---

## Phase Boundary

Phase 1 does not:

- Add `ic_prereference_close`.
- Change corporate-action crawling.
- Change adjusted OHLC computation.
- Change ranking schema.
- Add multiple ranking horizons.

Phase 1 prepares the IC code for Phase 3 by making the forward-return engine consume a proxy close panel.
