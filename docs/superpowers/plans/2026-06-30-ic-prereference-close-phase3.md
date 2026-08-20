# IC Prereference Close Phase 3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a minimal prereference price layer so Factor IC can use `COALESCE(ic_prereference_close, close_price)` as the next-open proxy, correcting known ex-date edge cases without adding a large return table or many IC-specific price columns.

**Architecture:** Phase 3 belongs to the TradingWeb codebase at `C:\Users\WE\Projects\TRADINGWEB`. It adds one preferred proxy price column plus metadata to `market_daily.price_history`, creates a post-EOD management command that populates latest-day prereference values, and updates Factor IC loading to prefer `ic_prereference_close`. Corporate-action discovery remains owned by CLAW Phase 2 at `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL`.

**Tech Stack:** Django migrations/management commands, PostgreSQL, existing `tradingweb_events.corporate_action_normalized`, existing CA adjustment helper logic in `clawdata.ssi_backfill.adjustments`, pandas/numpy Factor IC pipeline, systemd on VPS.

---

## Dependencies

Phase 3 assumes:

- Phase 1 has moved IC to `[0, 1, 2, 3, 5, 10, 20, 60]` and next-open proxy semantics.
- Phase 2 has made future corporate-action rows available in `tradingweb_events.corporate_action_normalized`.
- Production still writes EOD prices into `market_daily.price_history` before Factor IC runs.

Do not implement this phase in the CLAW local codebase. CLAW is only the source of future CA rows.

---

## Target Semantics

For every latest EOD row:

```text
normal day:
  ic_prereference_close = close_price

next trading day is ex-date:
  ic_prereference_close = close_price * single_event_factor
```

Factor IC then uses:

```sql
COALESCE(ic_prereference_close, close_price)
```

This keeps Phase 3 narrow. It does not mutate adjusted `open_price` or `close_price`; it only creates an IC preference price.

---

## Schema

Add columns to `market_daily.price_history`:

```sql
ALTER TABLE market_daily.price_history
  ADD COLUMN IF NOT EXISTS ic_prereference_close double precision,
  ADD COLUMN IF NOT EXISTS ic_prereference_close_source varchar(64),
  ADD COLUMN IF NOT EXISTS ic_prereference_close_factor double precision,
  ADD COLUMN IF NOT EXISTS ic_prereference_close_exright_date date,
  ADD COLUMN IF NOT EXISTS ic_prereference_close_computed_at timestamptz;
```

Recommended source values:

- `identity_close`: no next-session price-adjusting CA was found.
- `next_exdate_ca_preref`: next session has a price-adjusting CA and a computed factor was applied.
- `needs_review`: CA exists, but the factor could not be computed safely.

Do not add:

- `ic_prereference_open`
- `ic_open_price`
- `ic_close_price`
- per-horizon return columns

---

## File Structure

- Create migration under the app that owns `market_daily.price_history`.
  - Add the five `ic_prereference_close*` columns.
  - If `price_history` is unmanaged, create a SQL migration with `RunSQL`.

- Create `backend/clawdata/management/commands/update_ic_prereference_close.py`
  - Runs after EOD price import.
  - Resets latest rows to identity.
  - Applies next-session CA factors only where future CA rows exist.

- Modify the price panel loader used by `backend/clawdata/management/commands/compute_factor_ic.py`
  - Use `COALESCE(ic_prereference_close, close_price)` for the close/proxy panel.
  - Keep `open_price` as the open panel for `P0`.

- Add tests:
  - `backend/clawdata/tests/test_update_ic_prereference_close.py`
  - `backend/clawdata/factor_ic/tests/test_price_loader_prereference.py`

---

### Task 1: Add Migration Tests Or SQL Review

- [x] Locate the model/migration owner for `market_daily.price_history`.
- [x] If the table is unmanaged, create a migration using `migrations.RunSQL`.
- [x] Add the five columns listed above.
- [x] Add reverse SQL that drops only those five columns.
- [x] Verify migration SQL locally: attempted; local DB is unavailable, so final SQL verification is deferred to VPS migration.

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
python manage.py sqlmigrate <app_name> <migration_id>
```

- [x] Confirm no existing adjusted OHLC columns are changed.

### Task 2: Add Prereference Command Tests

- [x] Create `backend/clawdata/factor_ic/tests/test_update_ic_prereference_close.py`.
- [x] Test identity behavior:
  - Given latest `price_history` rows and no future CA rows.
  - Command sets `ic_prereference_close = close_price`.
  - Source is `identity_close`.
  - Factor is `1.0`.

- [x] Test next-exdate behavior:
  - Given a future price-adjusting CA for symbol `AAA`.
  - Given latest close `100.0`.
  - Given computed single-event factor `0.95`.
  - Command sets `ic_prereference_close = 95.0`.
  - Source is `next_exdate_ca_preref`.
  - `ic_prereference_close_exright_date` equals the CA ex-date.

- [x] Test safe failure behavior:
  - If CA terms cannot produce a valid factor, do not overwrite with a bogus price.
  - Mark source `needs_review`.
  - Keep `ic_prereference_close = close_price` or `NULL` according to the chosen implementation, but document the choice in the command help.

- [x] Mock DB access where possible; use a real test DB only if existing project patterns require it.

### Task 3: Implement The Management Command

- [x] Create `backend/clawdata/management/commands/update_ic_prereference_close.py`.
- [x] Add options:

```text
--date YYYY-MM-DD       Optional latest price date override.
--lookahead-days N      Default 7 calendar days.
--dry-run               Print counts without writing.
--write-db              Required for writes.
```

- [x] Resolve `latest_price_date`:

```sql
SELECT MAX(trading_date)
FROM market_daily.price_history
WHERE close_price IS NOT NULL;
```

- [x] In write mode, reset latest rows to identity first:

```sql
UPDATE market_daily.price_history
SET ic_prereference_close = close_price,
    ic_prereference_close_source = 'identity_close',
    ic_prereference_close_factor = 1.0,
    ic_prereference_close_exright_date = NULL,
    ic_prereference_close_computed_at = NOW()
WHERE trading_date = %(latest_price_date)s
  AND close_price IS NOT NULL;
```

- [x] Find future price-adjusting CA rows:

```sql
SELECT symbol, exright_date
FROM tradingweb_events.corporate_action_normalized
WHERE exright_date > %(latest_price_date)s
  AND exright_date <= %(latest_price_date)s + (%(lookahead_days)s || ' days')::interval
  AND is_price_adjusting = TRUE
  AND parse_status = 'parsed';
```

- [x] Group rows by `(symbol, exright_date)`.
- [x] For each group, compute price-adjusting terms with existing helper logic:

```python
from clawdata.ssi_backfill.adjustments import aggregate_price_adjusting_terms, compute_group_adjustment
```

- [x] Use `future_cumulative_factor = 1` for next-session prereference computation.
- [x] Use latest adjusted close as `prev_adjusted_close_vnd`.
- [x] Apply the returned `single_event_factor`.
- [x] Update only the latest `price_history` row for that symbol.

Important guardrail:

- If multiple future ex-dates exist in the lookahead window, only apply the nearest ex-date that represents the next session for that symbol.
- Do not multiply several future events into today's prereference value unless they share the same nearest ex-date.

### Task 4: Update Factor IC Price Loading

- [x] Find the SQL/panel builder that currently aliases `close_price` into `panels["close"]`.
- [x] Change only the close/proxy expression:

```sql
COALESCE(ic_prereference_close, close_price) AS close_price
```

- [x] Keep `open_price` unchanged for `P0`.
- [x] Add a unit test proving that when `ic_prereference_close` exists, the IC close/proxy panel uses it.
- [x] Add a fallback test proving that `NULL ic_prereference_close` falls back to `close_price`.

### Task 5: Add Operational Ordering

- [x] Add or update systemd scheduling so the job runs after EOD market import and before Factor IC.
- [x] Recommended order:

```text
10:25 UTC  corporate-actions-adjustment.service
10:30 UTC  market-daily-eod.service
10:45 UTC  prereference-close.service
11:00 UTC  factor-ic-daily.service
```

- [x] Use a TradingWeb service, not CLAW:

```text
WorkingDirectory=/opt/tradingweb/backend
ExecStart=/opt/tradingweb/.venv/bin/python manage.py update_ic_prereference_close --write-db
```

- [x] Ensure environment loading matches `factor-ic-daily.service`.

Production status on 2026-06-30:

- Added `/etc/systemd/system/ic-prereference-close.service`.
- Added and enabled `/etc/systemd/system/ic-prereference-close.timer`.
- Timer runs `Mon..Fri *-*-* 10:45:00` UTC, between `market-daily-eod.timer` at 10:30 UTC and `factor-ic-daily.timer` at 11:00 UTC.
- Service uses `WorkingDirectory=/opt/tradingweb/backend`, `/etc/tradingweb/backend.env`, and `/opt/claw/vietcap/intraday/.env`.

### Task 6: Production Verification

After deployment, run:

```bash
ssh ubuntu@23.142.84.61 "sudo bash -lc 'cd /opt/tradingweb/backend && set -a && source /etc/tradingweb/backend.env && source /opt/claw/vietcap/intraday/.env && set +a && /opt/tradingweb/.venv/bin/python manage.py update_ic_prereference_close --dry-run'"
```

Then, in write mode:

```bash
ssh ubuntu@23.142.84.61 "sudo bash -lc 'cd /opt/tradingweb/backend && set -a && source /etc/tradingweb/backend.env && source /opt/claw/vietcap/intraday/.env && set +a && /opt/tradingweb/.venv/bin/python manage.py update_ic_prereference_close --write-db'"
```

Production run on 2026-06-30:

```text
ic_prereference_close dry-run: dates=3 identity=2780 updates=26 needs_review=0
ic_prereference_close write: dates=3 identity=2780 updates=26 needs_review=0
```

The latest price date was `2026-06-29`; that date had only `identity_close` rows. The 26 `next_exdate_ca_preref` rows were applied to `2026-06-25` and `2026-06-26`, where the nearest future ex-date was close enough to be the next-session prereference event.

Verify row counts:

```sql
SELECT ic_prereference_close_source, COUNT(*)
FROM market_daily.price_history
WHERE trading_date = (SELECT MAX(trading_date) FROM market_daily.price_history)
GROUP BY ic_prereference_close_source
ORDER BY ic_prereference_close_source;
```

Verify no canonical prices changed:

```sql
SELECT COUNT(*)
FROM market_daily.price_history
WHERE trading_date = (SELECT MAX(trading_date) FROM market_daily.price_history)
  AND close_price IS NULL
  AND ic_prereference_close IS NOT NULL;
```

Expected:

```text
0
```

Verify IC loader freshness after `compute_factor_ic --mode daily --write-db`:

```sql
SELECT horizon, MAX(trading_date)
FROM tradingweb_ref.factor_ic_daily
GROUP BY horizon
ORDER BY horizon;
```

Expected:

- `P0` reaches latest EOD date.
- `P1` reaches latest EOD minus one trading day.
- Horizons are no longer delayed by the old `+2` open offset.

### Task 7: Monitoring Query

After the next trading day's open is available, measure proxy error:

```sql
WITH latest AS (
  SELECT MAX(trading_date) AS d
  FROM market_daily.price_history
),
pairs AS (
  SELECT
    p.symbol,
    p.trading_date AS prev_date,
    n.trading_date AS next_date,
    p.ic_prereference_close,
    n.open_price AS next_open_price,
    ABS(p.ic_prereference_close / NULLIF(n.open_price, 0) - 1.0) AS abs_error
  FROM market_daily.price_history p
  JOIN LATERAL (
    SELECT trading_date, open_price
    FROM market_daily.price_history n
    WHERE n.symbol = p.symbol
      AND n.trading_date > p.trading_date
      AND n.open_price IS NOT NULL
    ORDER BY n.trading_date
    LIMIT 1
  ) n ON TRUE
  WHERE p.trading_date = (SELECT d FROM latest)
    AND p.ic_prereference_close IS NOT NULL
)
SELECT
  COUNT(*) AS n,
  AVG(abs_error) AS mean_abs_error,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY abs_error) AS median_abs_error,
  percentile_cont(0.95) WITHIN GROUP (ORDER BY abs_error) AS p95_abs_error
FROM pairs;
```

Use this to decide whether to expand beyond liquid/VN100 coverage or add stronger liquidity filters.

---

## Phase Boundary

Phase 3 does not:

- Change CLAW crawling.
- Recompute canonical adjusted OHLC for future ex-dates.
- Add multi-horizon ranking.
- Change the rank table primary key.
- Store precomputed per-horizon returns.

Phase 3 finishes the IC price-preference layer. The next logical phase is ranking semantics and UI/API support for multiple horizons, if the product needs it.
