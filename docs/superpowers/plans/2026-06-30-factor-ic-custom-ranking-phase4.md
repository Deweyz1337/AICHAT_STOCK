# Factor IC Custom Ranking Phase 4 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add stock ranking by composite, single factor, and user-selected factor combos without materializing every possible combo in the database.

**Architecture:** Persist the reusable daily factor signal layer in long format, then compute composite, single-factor, and custom-combo rankings on demand from that layer plus `factor_ic_summary` quality metrics. Keep the existing `factor_stock_rank` table only as a backward-compatible legacy/default snapshot; do not use it as the source of truth for multi-horizon ranking.

**Tech Stack:** Django management commands, PostgreSQL `tradingweb_ref`, raw SQL query helpers, existing Factor IC pandas pipeline, Django REST API views, React/TypeScript Factor IC tab, TanStack Query.

---

## Scope

Phase 4 builds ranking semantics and API/UI support on top of Phases 1-3.

It includes:

- Composite ranking using the existing IC-weighted score, computed on demand for the requested horizon.
- Single-factor ranking using one factor's z-score and IC-derived direction.
- Custom-combo ranking using caller-provided factor weights.
- A persisted `factor_stock_signal` table for recent daily factor z-scores.
- API and UI controls for `mode=composite | single | custom`.
- A recompute/backfill operation so the DB reflects the new `P0` horizon and removed `P120` horizon.

It does not include:

- User accounts or saved personal portfolios.
- Persisting every custom combo ranking.
- Intraday live factor recalculation.
- Changing CLAW crawling.

## Current Baseline

- `backend/clawdata/factor_ic/ic.py` now defines `LAGS = [0, 1, 2, 3, 5, 10, 20, 60]`.
- `P120` was removed from the IC horizon list.
- `P0` was added and represents same-session close/open return using the IC close proxy.
- `backend/clawdata/management/commands/compute_factor_ic.py` writes:
  - `tradingweb_ref.factor_ic_daily`
  - `tradingweb_ref.factor_ic_summary`
  - `tradingweb_ref.factor_ic_decay_curve`
  - `tradingweb_ref.factor_stock_rank`
- `factor_stock_rank` currently stores only one composite ranking date/horizon shape and uses `PRIMARY KEY (trading_date, symbol)`.
- `factor_stock_rank` cannot safely support several composite horizons because `eval_horizon` is not part of the primary key.
- `backend/clawdata/factor_ic/ranking.py` only exposes `composite_rank()`.
- `backend/clawdata/factor_ic_queries.py::fetch_factor_stock_rank()` only fetches the persisted composite ranking.
- `frontend/src/components/statistics/FactorICTab.tsx` only shows the composite ranking table.

## Preflight Audit On 2026-06-30

Audit evidence from VPS before implementing Phase 4:

```text
tradingweb_ref.factor_ic_daily horizons:   1,2,3,5,10,20,60,120
tradingweb_ref.factor_ic_summary horizons: 1,2,3,5,10,20,60,120
tradingweb_ref.factor_ic_decay_curve lags: 1,2,3,5,10,20,60,120
tradingweb_ref.factor_stock_rank eval_horizon: 20
factor_stock_rank date range: 2026-06-18 to 2026-06-29, 8 distinct dates
```

Production therefore has not yet been rebuilt after Phase 1. `P0` is missing in persisted IC tables and stale `P120` remains. Phase 4 must include a recompute/backfill gate before product validation.

Phase 3 audit evidence:

```text
clawdata.0001_ic_prereference_close: applied
market_daily.price_history ic_prereference_close* columns: present
recent prereference rows: identity_close=2754, next_exdate_ca_preref=26
ic-prereference-close.timer: enabled, runs 10:45 UTC
market-daily-eod.timer: enabled, runs 10:30 UTC
factor-ic-daily.timer: enabled, runs 11:00 UTC
```

The cache decorator includes all query params in the cache key, so adding `mode`, `horizon`, `factor`, and `combo` query params is safe as long as the client sends stable serialized combo JSON.

## File Structure

Create:

- `backend/clawdata/factor_ic/tests/test_factor_ranking_modes.py`
  - Unit tests for single-factor and custom-combo ranking math.
- `backend/clawdata/factor_ic/tests/test_factor_stock_signal_write.py`
  - Unit tests for DB write behavior of `factor_stock_signal`.
- `backend/clawdata/factor_ic/tests/test_factor_ic_ranking_query_modes.py`
  - Query-layer tests with mocked cursors for composite/single/custom modes.

Modify:

- `backend/clawdata/factor_ic/ranking.py`
  - Add reusable ranking helpers for signal direction, quality weighting, single-factor ranking, and custom-combo ranking.
- `backend/clawdata/management/commands/compute_factor_ic.py`
  - Create/write `tradingweb_ref.factor_stock_signal`.
  - Keep writing composite `factor_stock_rank` as legacy/default P20 snapshot.
  - Add a bounded recent signal-history window for ranking date navigation.
  - Rebuild IC tables so `P0` is present and stale `P120` is removed.
- `backend/clawdata/factor_ic_queries.py`
  - Add `fetch_factor_ranking()` that supports `mode`, `horizon`, `factor`, and `combo`.
  - Compute composite, single, and custom modes from `factor_stock_signal`.
  - Keep `fetch_factor_stock_rank()` as a compatibility wrapper.
- `backend/clawdata/views.py`
  - Extend `FactorICRankingView` query parsing.
- `frontend/src/lib/api/statisticsFactorIC.ts`
  - Add request/response types for ranking modes and custom combo legs.
- `frontend/src/lib/hooks/useFactorIC.ts`
  - Include ranking mode params in query keys.
- `frontend/src/components/statistics/FactorICTab.tsx`
  - Add mode selector, horizon selector, single-factor selector, combo builder, and ranking table columns.
- `frontend/src/lib/i18n/translations.ts`
  - Add concise labels for the new controls.
- `docs/superpowers/plans/2026-06-30-factor-ic-custom-ranking-phase4.md`
  - Track implementation and production verification.

---

## Data Model

Add a reusable signal table:

```sql
CREATE TABLE IF NOT EXISTS tradingweb_ref.factor_stock_signal (
    trading_date DATE NOT NULL,
    symbol       VARCHAR NOT NULL,
    factor       VARCHAR NOT NULL,
    z_score      DOUBLE PRECISION,
    raw_value    DOUBLE PRECISION,
    family       VARCHAR,
    computed_at  TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (trading_date, symbol, factor)
);

CREATE INDEX IF NOT EXISTS idx_factor_stock_signal_factor_date
ON tradingweb_ref.factor_stock_signal (factor, trading_date);

CREATE INDEX IF NOT EXISTS idx_factor_stock_signal_date_symbol
ON tradingweb_ref.factor_stock_signal (trading_date, symbol);
```

Use this table as the source for:

- Composite multi-horizon ranking.
- Single-factor ranking.
- Custom-combo ranking.
- Future factor drilldowns.

Do not persist all custom combo results because combinations are effectively unbounded.

Retention rule:

- In `daily` mode, write signals for the latest ranking date and preserve prior signal dates.
- In `backfill` mode, write signals for the last `--rank-signal-history-days` trading dates, default `30`.
- This keeps the table useful for recent navigation without creating a full multi-year factor-value store by default.

## Ranking Math

Direction:

```python
direction = 1 if rank_ic_mean >= 0 else -1
```

Single-factor score:

```python
score = z_score * direction
```

Composite score:

```python
score = sum(z_score_i * direction_i * quality_weight_i)
```

Custom combo score:

```python
score = sum(user_weight_i * z_score_i * direction_i * quality_weight_i)
```

Initial quality weight:

```python
quality_weight = min(abs(ic_ir), 2.0) / 2.0
```

Guardrails:

- If `status` is `CRITICAL_DECAY`, `DIRECTION_FLIP`, or `insufficient_history`, keep the factor available but return a `warnings` list in the API.
- If a custom combo leg has no signal data for the requested date, exclude that leg and return it in `excluded_factors`.
- If all combo legs are excluded, return an empty ranking with a clear `warnings` message.

---

## Task 1: Add Ranking Math Tests

**Files:**

- Create: `backend/clawdata/factor_ic/tests/test_factor_ranking_modes.py`
- Modify: `backend/clawdata/factor_ic/ranking.py`

- [ ] **Step 1: Write failing tests for single-factor ranking**

Create `backend/clawdata/factor_ic/tests/test_factor_ranking_modes.py`:

```python
from __future__ import annotations

import pandas as pd
from django.test import SimpleTestCase

from clawdata.factor_ic.ranking import single_factor_rank


class SingleFactorRankTests(SimpleTestCase):
    def test_positive_ic_ranks_high_zscore_first(self):
        signals = pd.DataFrame(
            {
                "symbol": ["AAA", "BBB", "CCC"],
                "z_score": [1.2, -0.4, 0.6],
            }
        )

        result = single_factor_rank(
            signals=signals,
            factor="CF150",
            rank_ic_mean=0.08,
            ic_ir=0.9,
            status="STABLE",
        )

        self.assertEqual(result.iloc[0]["symbol"], "AAA")
        self.assertEqual(result.iloc[0]["rank"], 1)
        self.assertAlmostEqual(result.iloc[0]["score"], 1.2)

    def test_negative_ic_reverses_direction(self):
        signals = pd.DataFrame(
            {
                "symbol": ["AAA", "BBB", "CCC"],
                "z_score": [1.2, -0.4, 0.6],
            }
        )

        result = single_factor_rank(
            signals=signals,
            factor="GTJA129",
            rank_ic_mean=-0.05,
            ic_ir=-0.7,
            status="STABLE",
        )

        self.assertEqual(result.iloc[0]["symbol"], "BBB")
        self.assertEqual(result.iloc[0]["rank"], 1)
        self.assertAlmostEqual(result.iloc[0]["score"], 0.4)
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.factor_ic.tests.test_factor_ranking_modes
```

Expected:

```text
ImportError: cannot import name 'single_factor_rank'
```

- [ ] **Step 3: Implement `single_factor_rank()`**

In `backend/clawdata/factor_ic/ranking.py`, add:

```python
def _direction(rank_ic_mean: float | None) -> int:
    if rank_ic_mean is None:
        return 1
    if np.isnan(rank_ic_mean):
        return 1
    return 1 if rank_ic_mean >= 0 else -1


def _assign_rank_columns(out: pd.DataFrame, score_col: str = "score") -> pd.DataFrame:
    out = out.dropna(subset=[score_col]).copy()
    if out.empty:
        out["rank"] = pd.Series(dtype=int)
        out["quintile"] = pd.Series(dtype=int)
        return out
    out["rank"] = out[score_col].rank(ascending=False, method="first").astype(int)
    try:
        out["quintile"] = pd.qcut(
            out[score_col].rank(method="first"), 5, labels=False
        ).astype(int) + 1
    except ValueError:
        out["quintile"] = 0
    return out.sort_values("rank")


def single_factor_rank(
    signals: pd.DataFrame,
    factor: str,
    rank_ic_mean: float | None,
    ic_ir: float | None = None,
    status: str | None = None,
) -> pd.DataFrame:
    required = {"symbol", "z_score"}
    missing = required - set(signals.columns)
    if missing:
        raise ValueError(f"signals missing columns: {sorted(missing)}")

    direction = _direction(rank_ic_mean)
    out = signals[["symbol", "z_score"]].copy()
    out["factor"] = factor
    out["direction"] = direction
    out["score"] = out["z_score"] * direction
    out["rank_ic_mean"] = rank_ic_mean
    out["ic_ir"] = ic_ir
    out["status"] = status
    out = _assign_rank_columns(out, "score")
    return out
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.factor_ic.tests.test_factor_ranking_modes
```

Expected:

```text
Ran 2 tests
OK
```

- [ ] **Step 5: Commit**

```powershell
git add backend/clawdata/factor_ic/ranking.py backend/clawdata/factor_ic/tests/test_factor_ranking_modes.py
git commit -m "feat: add single factor ranking math"
```

---

## Task 2: Add Custom Combo Ranking Math

**Files:**

- Modify: `backend/clawdata/factor_ic/tests/test_factor_ranking_modes.py`
- Modify: `backend/clawdata/factor_ic/ranking.py`

- [ ] **Step 1: Add failing tests for custom combo ranking**

Append to `backend/clawdata/factor_ic/tests/test_factor_ranking_modes.py`:

```python
from clawdata.factor_ic.ranking import custom_combo_rank


class CustomComboRankTests(SimpleTestCase):
    def test_custom_combo_applies_user_weights_direction_and_quality(self):
        signals = pd.DataFrame(
            [
                {"symbol": "AAA", "factor": "CF150", "z_score": 1.0},
                {"symbol": "BBB", "factor": "CF150", "z_score": 0.2},
                {"symbol": "AAA", "factor": "GTJA129", "z_score": 0.5},
                {"symbol": "BBB", "factor": "GTJA129", "z_score": -1.0},
            ]
        )
        factor_quality = {
            "CF150": {"rank_ic_mean": 0.08, "ic_ir": 1.0, "status": "STABLE"},
            "GTJA129": {"rank_ic_mean": -0.04, "ic_ir": -0.5, "status": "STABLE"},
        }
        combo = [
            {"factor": "CF150", "weight": 0.7},
            {"factor": "GTJA129", "weight": 0.3},
        ]

        result, meta = custom_combo_rank(signals, factor_quality, combo)

        self.assertEqual(meta["excluded_factors"], [])
        self.assertEqual(result.iloc[0]["symbol"], "BBB")
        self.assertEqual(result.iloc[0]["rank"], 1)

    def test_custom_combo_reports_missing_factor(self):
        signals = pd.DataFrame(
            [{"symbol": "AAA", "factor": "CF150", "z_score": 1.0}]
        )
        factor_quality = {
            "CF150": {"rank_ic_mean": 0.08, "ic_ir": 1.0, "status": "STABLE"},
        }
        combo = [
            {"factor": "CF150", "weight": 1.0},
            {"factor": "MISSING", "weight": 1.0},
        ]

        result, meta = custom_combo_rank(signals, factor_quality, combo)

        self.assertEqual(meta["excluded_factors"], ["MISSING"])
        self.assertEqual(len(result), 1)
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.factor_ic.tests.test_factor_ranking_modes
```

Expected:

```text
ImportError: cannot import name 'custom_combo_rank'
```

- [ ] **Step 3: Implement `custom_combo_rank()`**

Add to `backend/clawdata/factor_ic/ranking.py`:

```python
WEAK_FACTOR_STATUSES = {"CRITICAL_DECAY", "DIRECTION_FLIP", "insufficient_history"}


def _quality_weight(ic_ir: float | None) -> float:
    if ic_ir is None:
        return 1.0
    if np.isnan(ic_ir):
        return 1.0
    return min(abs(float(ic_ir)), 2.0) / 2.0


def custom_combo_rank(
    signals: pd.DataFrame,
    factor_quality: dict[str, dict],
    combo: list[dict],
) -> tuple[pd.DataFrame, dict]:
    required = {"symbol", "factor", "z_score"}
    missing = required - set(signals.columns)
    if missing:
        raise ValueError(f"signals missing columns: {sorted(missing)}")

    score_parts: list[pd.Series] = []
    excluded: list[str] = []
    warnings: list[str] = []
    contribution_frames: list[pd.DataFrame] = []

    for leg in combo:
        factor = str(leg["factor"])
        user_weight = float(leg["weight"])
        factor_signals = signals[signals["factor"] == factor].copy()
        if factor_signals.empty:
            excluded.append(factor)
            continue

        quality = factor_quality.get(factor, {})
        status = quality.get("status")
        if status in WEAK_FACTOR_STATUSES:
            warnings.append(f"{factor}: status={status}")

        direction = _direction(quality.get("rank_ic_mean"))
        quality_weight = _quality_weight(quality.get("ic_ir"))
        factor_signals["contribution"] = (
            factor_signals["z_score"] * user_weight * direction * quality_weight
        )
        contribution_frames.append(
            factor_signals[["symbol", "factor", "contribution"]]
        )
        score_parts.append(factor_signals.set_index("symbol")["contribution"])

    if not score_parts:
        empty = pd.DataFrame(columns=["symbol", "score", "rank", "quintile", "top_factors"])
        return empty, {"excluded_factors": excluded, "warnings": warnings}

    score = pd.concat(score_parts, axis=1).sum(axis=1, min_count=1)
    out = pd.DataFrame({"symbol": score.index, "score": score.values})

    contributions = pd.concat(contribution_frames, ignore_index=True)

    def top_factors(symbol: str) -> str:
        rows = contributions[contributions["symbol"] == symbol].copy()
        rows = rows.reindex(rows["contribution"].abs().sort_values(ascending=False).index)
        return "|".join(
            f"{row.factor}:{row.contribution:+.3f}"
            for row in rows.head(3).itertuples(index=False)
        )

    out["top_factors"] = [top_factors(symbol) for symbol in out["symbol"]]
    out = _assign_rank_columns(out, "score")
    return out, {"excluded_factors": excluded, "warnings": warnings}
```

- [ ] **Step 4: Run tests**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.factor_ic.tests.test_factor_ranking_modes
```

Expected:

```text
Ran 4 tests
OK
```

- [ ] **Step 5: Commit**

```powershell
git add backend/clawdata/factor_ic/ranking.py backend/clawdata/factor_ic/tests/test_factor_ranking_modes.py
git commit -m "feat: add custom combo ranking math"
```

---

## Task 3: Persist Factor Stock Signals

**Files:**

- Modify: `backend/clawdata/management/commands/compute_factor_ic.py`
- Create: `backend/clawdata/factor_ic/tests/test_factor_stock_signal_write.py`

- [ ] **Step 1: Add failing write-mode test**

Create `backend/clawdata/factor_ic/tests/test_factor_stock_signal_write.py`:

```python
from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase

from clawdata.management.commands.compute_factor_ic import Command
from clawdata.factor_ic.tests.test_compute_factor_ic_write_mode import (
    _FakeConnection,
    _FakeCursor,
    _decay_record,
    _ic_daily_record,
    _ic_summary_record,
    _stock_rank_record,
)


class FactorStockSignalWriteTests(SimpleTestCase):
    def test_write_to_db_creates_and_replaces_signal_rows_for_recomputed_dates(self):
        cursor = _FakeCursor()
        command = Command()
        signal_records = [
            {
                "trading_date": date(2026, 6, 29),
                "symbol": "AAA",
                "factor": "CF150",
                "z_score": 1.25,
                "raw_value": None,
                "family": "custom_cf",
            },
            {
                "trading_date": date(2026, 6, 28),
                "symbol": "AAA",
                "factor": "CF150",
                "z_score": 1.00,
                "raw_value": None,
                "family": "custom_cf",
            }
        ]

        with patch("clawdata.management.commands.compute_factor_ic.connection", _FakeConnection(cursor)):
            command._write_to_db(
                [_ic_daily_record(date(2026, 6, 29), horizon=0)],
                [_ic_summary_record(horizon=0)],
                [_decay_record(lag=0)],
                [_stock_rank_record(date(2026, 6, 29))],
                signal_records,
                mode="daily",
            )

        executed_sql = "\n".join(sql for sql, _ in cursor.executed)
        self.assertIn("CREATE TABLE IF NOT EXISTS tradingweb_ref.factor_stock_signal", executed_sql)
        self.assertIn("DELETE FROM tradingweb_ref.factor_stock_signal", executed_sql)

        inserts = [
            (sql, values)
            for sql, values in cursor.executemany_calls
            if "INSERT INTO tradingweb_ref.factor_stock_signal" in sql
        ]
        self.assertEqual(len(inserts), 1)
        self.assertEqual(
            inserts[0][1],
            [
                (date(2026, 6, 29), "AAA", "CF150", 1.25, None, "custom_cf"),
                (date(2026, 6, 28), "AAA", "CF150", 1.00, None, "custom_cf"),
            ],
        )
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.factor_ic.tests.test_factor_stock_signal_write
```

Expected:

```text
TypeError: Command._write_to_db() got multiple values or unexpected argument shape
```

- [ ] **Step 3: Add table SQL**

In `backend/clawdata/management/commands/compute_factor_ic.py`, extend `CREATE_TABLES_SQL`:

```sql
CREATE TABLE IF NOT EXISTS tradingweb_ref.factor_stock_signal (
    trading_date DATE NOT NULL,
    symbol       VARCHAR NOT NULL,
    factor       VARCHAR NOT NULL,
    z_score      DOUBLE PRECISION,
    raw_value    DOUBLE PRECISION,
    family       VARCHAR,
    computed_at  TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (trading_date, symbol, factor)
);

CREATE INDEX IF NOT EXISTS idx_factor_stock_signal_factor_date
ON tradingweb_ref.factor_stock_signal (factor, trading_date);

CREATE INDEX IF NOT EXISTS idx_factor_stock_signal_date_symbol
ON tradingweb_ref.factor_stock_signal (trading_date, symbol);
```

- [ ] **Step 4: Build signal records after z-scoring**

Add a command option in `add_arguments()`:

```python
        parser.add_argument(
            '--rank-signal-history-days', type=int, default=30,
            help='Number of recent trading dates to persist in factor_stock_signal. Default: 30.',
        )
```

After `latest_date = panels['close'].index[-1]`, add:

```python
        signal_history_days = max(int(options.get('rank_signal_history_days') or 30), 1)
        signal_dates = list(panels['close'].index[-signal_history_days:])
        signal_records = []
        for factor_name, z_frame in factor_values.items():
            family = FACTOR_FAMILIES.get(factor_name, 'unknown')
            for signal_date in signal_dates:
                if signal_date not in z_frame.index:
                    continue
                latest_values = z_frame.loc[signal_date].dropna()
                for symbol, z_score in latest_values.items():
                    signal_records.append({
                        'trading_date': signal_date,
                        'symbol': symbol,
                        'factor': factor_name,
                        'z_score': float(z_score),
                        'raw_value': None,
                        'family': family,
                    })
```

Then pass `signal_records` to `_write_to_db()`:

```python
            self._write_to_db(
                ic_daily_records,
                ic_summary_records,
                decay_records,
                stock_rank_records,
                signal_records,
                mode=mode,
            )
```

- [ ] **Step 5: Update `_write_to_db()` signature and write signal rows**

Change the signature:

```python
    def _write_to_db(self, ic_daily, ic_summary, decay, stock_rank, stock_signal=None, mode='backfill'):
```

Add before the `factor_stock_rank` write block:

```python
            # --- Batch write: factor_stock_signal ---
            stock_signal = stock_signal or []
            if stock_signal:
                self.stdout.write(f"  Writing {len(stock_signal)} stock_signal records...")
                dates = [r['trading_date'] for r in stock_signal]
                cursor.execute("""
                    DELETE FROM tradingweb_ref.factor_stock_signal
                    WHERE trading_date BETWEEN %s AND %s
                """, [min(dates), max(dates)])
                values = [
                    (
                        r['trading_date'], r['symbol'], r['factor'],
                        r.get('z_score'), r.get('raw_value'), r.get('family'),
                    )
                    for r in stock_signal
                ]
                cursor.executemany("""
                    INSERT INTO tradingweb_ref.factor_stock_signal
                        (trading_date, symbol, factor, z_score, raw_value, family, computed_at)
                    VALUES (%s, %s, %s, %s, %s, %s, NOW())
                """, values)
                self.stdout.write(f"  stock_signal: {len(stock_signal)} rows written")
```

- [ ] **Step 6: Update existing `_write_to_db()` tests**

In `backend/clawdata/factor_ic/tests/test_compute_factor_ic_write_mode.py`, update calls to `_write_to_db()` by adding an empty list before `mode=...`:

```python
                [],
                mode="daily",
```

- [ ] **Step 7: Run focused tests**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.factor_ic.tests.test_factor_stock_signal_write clawdata.factor_ic.tests.test_compute_factor_ic_write_mode
```

Expected:

```text
OK
```

- [ ] **Step 8: Commit**

```powershell
git add backend/clawdata/management/commands/compute_factor_ic.py backend/clawdata/factor_ic/tests/test_factor_stock_signal_write.py backend/clawdata/factor_ic/tests/test_compute_factor_ic_write_mode.py
git commit -m "feat: persist factor stock signals"
```

---

## Task 4: Add Ranking Query Modes

**Files:**

- Modify: `backend/clawdata/factor_ic_queries.py`
- Create: `backend/clawdata/factor_ic/tests/test_factor_ic_ranking_query_modes.py`

- [ ] **Step 1: Add failing query tests**

Create `backend/clawdata/factor_ic/tests/test_factor_ic_ranking_query_modes.py`:

```python
from __future__ import annotations

from unittest.mock import patch

from django.test import SimpleTestCase

from clawdata.factor_ic_queries import fetch_factor_ranking


class _Cursor:
    def __init__(self, results):
        self.results = list(results)
        self.description = []
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((str(sql), params))
        if self.results:
            self.description, self.current_rows = self.results.pop(0)
        else:
            self.description, self.current_rows = [], []

    def fetchall(self):
        return self.current_rows


class _Connection:
    def __init__(self, cursor):
        self.cursor_obj = cursor

    def cursor(self):
        cursor = self.cursor_obj

        class _Ctx:
            def __enter__(self_inner):
                return cursor

            def __exit__(self_inner, exc_type, exc, tb):
                return False

        return _Ctx()


def _desc(*names):
    return [(name,) for name in names]


class FactorRankingQueryModeTests(SimpleTestCase):
    def test_single_mode_requires_factor(self):
        with self.assertRaises(ValueError):
            fetch_factor_ranking(mode="single", horizon=20, factor=None)

    def test_custom_mode_requires_combo(self):
        with self.assertRaises(ValueError):
            fetch_factor_ranking(mode="custom", horizon=20, combo=[])

    def test_composite_mode_uses_signal_table_for_requested_horizon(self):
        cursor = _Cursor([
            (
                _desc("trading_date", "symbol", "factor", "z_score", "family"),
                [("2026-06-29", "AAA", "CF150", 1.2, "custom_cf")],
            ),
            (
                _desc("factor", "rank_ic_mean", "ic_ir", "status", "family"),
                [("CF150", 0.08, 1.0, "STABLE", "custom_cf")],
            ),
            (_desc("trading_date"), [("2026-06-29",)]),
        ])

        with patch("clawdata.factor_ic_queries.connection", _Connection(cursor)):
            result = fetch_factor_ranking(mode="composite", horizon=20)

        self.assertEqual(result["mode"], "composite")
        self.assertEqual(result["rows"][0]["symbol"], "AAA")
        self.assertIn("FROM tradingweb_ref.factor_stock_signal", cursor.executed[1][0])
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.factor_ic.tests.test_factor_ic_ranking_query_modes
```

Expected:

```text
ImportError: cannot import name 'fetch_factor_ranking'
```

- [ ] **Step 3: Implement `fetch_factor_ranking()` API**

In `backend/clawdata/factor_ic_queries.py`, add a new function:

```python
def fetch_factor_ranking(
    mode: str = "composite",
    trading_date: str | None = None,
    limit: int = 100,
    horizon: int = 20,
    factor: str | None = None,
    combo: list[dict] | None = None,
) -> dict[str, Any]:
    if mode not in {"composite", "single", "custom"}:
        raise ValueError("mode must be composite, single, or custom")
    if mode == "single" and not factor:
        raise ValueError("factor is required for single ranking mode")
    if mode == "custom" and not combo:
        raise ValueError("combo is required for custom ranking mode")

    from clawdata.factor_ic.ranking import custom_combo_rank, single_factor_rank
    import pandas as pd

    requested_factors = [factor] if mode == "single" else [str(leg["factor"]) for leg in combo or []]
    if mode == "composite":
        requested_factors = []

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '15s'")
        if trading_date:
            date_sql = "%s"
            date_params: list[Any] = [trading_date]
        else:
            date_sql = "(SELECT MAX(trading_date) FROM tradingweb_ref.factor_stock_signal)"
            date_params = []

        cursor.execute(f"""
            SELECT trading_date, symbol, factor, z_score, family
            FROM tradingweb_ref.factor_stock_signal
            WHERE trading_date = {date_sql}
              AND (%s = TRUE OR factor = ANY(%s))
              AND z_score IS NOT NULL
            ORDER BY symbol, factor
        """, date_params + [mode == "composite", requested_factors])
        signal_columns = [col[0] for col in cursor.description]
        signal_rows = [dict(zip(signal_columns, row)) for row in cursor.fetchall()]

        cursor.execute("""
            SELECT factor, rank_ic_mean, ic_ir, status, family
            FROM tradingweb_ref.factor_ic_summary
            WHERE horizon = %s
              AND (%s = TRUE OR factor = ANY(%s))
        """, [horizon, mode == "composite", requested_factors])
        quality_columns = [col[0] for col in cursor.description]
        quality_rows = [dict(zip(quality_columns, row)) for row in cursor.fetchall()]

        cursor.execute("""
            SELECT DISTINCT trading_date
            FROM tradingweb_ref.factor_stock_signal
            ORDER BY trading_date DESC
            LIMIT 30
        """)
        available_dates = [_date_to_string(r[0]) for r in cursor.fetchall()]

    signals = pd.DataFrame(signal_rows)
    actual_date = _date_to_string(signal_rows[0]["trading_date"]) if signal_rows else trading_date
    quality = {row["factor"]: row for row in quality_rows}

    if mode == "composite":
        combo_all = [{"factor": row["factor"], "weight": 1.0} for row in quality_rows]
        ranked, meta = custom_combo_rank(signals, quality, combo_all)
    elif mode == "single":
        q = quality.get(factor or "", {})
        ranked = single_factor_rank(
            signals=signals,
            factor=factor or "",
            rank_ic_mean=_number_to_float(q.get("rank_ic_mean")),
            ic_ir=_number_to_float(q.get("ic_ir")),
            status=q.get("status"),
        )
        meta = {"warnings": [], "excluded_factors": []}
    else:
        ranked, meta = custom_combo_rank(signals, quality, combo or [])

    ranked = ranked.head(limit)
    return {
        "mode": mode,
        "horizon": horizon,
        "factor": factor,
        "combo": combo or [],
        "date": actual_date,
        "count": len(ranked),
        "available_dates": available_dates,
        "warnings": meta.get("warnings", []),
        "excluded_factors": meta.get("excluded_factors", []),
        "rows": [
            {
                "symbol": row.symbol,
                "ic_score": _number_to_float(getattr(row, "score", None)),
                "rank": int(row.rank) if getattr(row, "rank", None) == getattr(row, "rank", None) else None,
                "quintile": int(row.quintile) if getattr(row, "quintile", None) == getattr(row, "quintile", None) else None,
                "top_factors": getattr(row, "top_factors", None),
                "eval_horizon": horizon,
                "factor": getattr(row, "factor", factor),
                "z_score": _number_to_float(getattr(row, "z_score", None)),
                "direction": getattr(row, "direction", None),
            }
            for row in ranked.itertuples(index=False)
        ],
    }
```

- [ ] **Step 4: Keep compatibility wrapper**

Keep `fetch_factor_stock_rank()` unchanged for existing callers.

- [ ] **Step 5: Run tests**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.factor_ic.tests.test_factor_ic_ranking_query_modes
```

Expected:

```text
OK
```

- [ ] **Step 6: Commit**

```powershell
git add backend/clawdata/factor_ic_queries.py backend/clawdata/factor_ic/tests/test_factor_ic_ranking_query_modes.py
git commit -m "feat: add factor ranking query modes"
```

---

## Task 5: Extend Ranking API View

**Files:**

- Modify: `backend/clawdata/views.py`
- Modify: `backend/clawdata/urls.py`

- [ ] **Step 1: Update `FactorICRankingView` parsing**

Replace the body of `FactorICRankingView.get()` in `backend/clawdata/views.py` with:

```python
    @cached_view('factor-ic-ranking', TTL_FUNDAMENTAL)
    def get(self, request):
        import json
        from .factor_ic_queries import fetch_factor_ranking

        date = request.query_params.get('date')
        mode = request.query_params.get('mode', 'composite')
        factor = request.query_params.get('factor')
        combo_raw = request.query_params.get('combo')

        try:
            limit = int(request.query_params.get('limit', 100))
        except (TypeError, ValueError):
            limit = 100

        try:
            horizon = int(request.query_params.get('horizon', 20))
        except (TypeError, ValueError):
            return Response(
                {'error': {'code': 'invalid_query', 'message': 'horizon must be integer'}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        combo = None
        if combo_raw:
            try:
                combo = json.loads(combo_raw)
            except json.JSONDecodeError:
                return Response(
                    {'error': {'code': 'invalid_query', 'message': 'combo must be valid JSON'}},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            return Response(fetch_factor_ranking(mode, date, limit, horizon, factor, combo))
        except ValueError as exc:
            return Response(
                {'error': {'code': 'invalid_query', 'message': str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
```

- [ ] **Step 2: Keep the same URL**

Do not add a new URL. Continue using:

```python
path('statistics/factor-ic/ranking/', FactorICRankingView.as_view(), name='statistics-factor-ic-ranking')
```

- [ ] **Step 3: Run backend tests**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.factor_ic.tests
```

Expected:

```text
OK
```

- [ ] **Step 4: Commit**

```powershell
git add backend/clawdata/views.py backend/clawdata/urls.py
git commit -m "feat: expose factor ranking modes API"
```

---

## Task 6: Update Frontend API And Hooks

**Files:**

- Modify: `frontend/src/lib/api/statisticsFactorIC.ts`
- Modify: `frontend/src/lib/hooks/useFactorIC.ts`

- [ ] **Step 1: Add TypeScript types**

In `frontend/src/lib/api/statisticsFactorIC.ts`, add:

```typescript
export type FactorRankingMode = 'composite' | 'single' | 'custom'

export interface FactorComboLeg {
    factor: string
    weight: number
}
```

Extend `FactorStockRankRow`:

```typescript
export interface FactorStockRankRow {
    symbol: string
    ic_score: number | null
    rank: number | null
    quintile: number | null
    top_factors: string | null
    eval_horizon: number | null
    factor?: string | null
    z_score?: number | null
    direction?: number | null
}
```

Extend `FactorStockRankResponse`:

```typescript
export interface FactorStockRankResponse {
    mode?: FactorRankingMode
    horizon?: number
    factor?: string | null
    combo?: FactorComboLeg[]
    date: string | null
    count: number
    available_dates: string[]
    warnings?: string[]
    excluded_factors?: string[]
    rows: FactorStockRankRow[]
}
```

- [ ] **Step 2: Update fetch function**

Replace `fetchFactorStockRanking()` with:

```typescript
export async function fetchFactorStockRanking(
    date?: string,
    limit?: number,
    mode: FactorRankingMode = 'composite',
    horizon = 20,
    factor?: string | null,
    combo?: FactorComboLeg[],
): Promise<FactorStockRankResponse> {
    const params: Record<string, string | number> = { mode, horizon }
    if (date) params.date = date
    if (limit !== undefined) params.limit = limit
    if (factor) params.factor = factor
    if (combo && combo.length) params.combo = JSON.stringify(combo)
    const response = await apiClient.get<FactorStockRankResponse>(
        '/statistics/factor-ic/ranking/',
        { params }
    )
    return response.data
}
```

- [ ] **Step 3: Update hook query key**

In `frontend/src/lib/hooks/useFactorIC.ts`, replace `useFactorStockRanking()`:

```typescript
export function useFactorStockRanking(
    date?: string,
    limit?: number,
    mode: FactorRankingMode = 'composite',
    horizon = 20,
    factor?: string | null,
    combo?: FactorComboLeg[],
) {
    return useQuery({
        queryKey: ['factor-stock-ranking', date, limit, mode, horizon, factor, combo],
        queryFn: () => fetchFactorStockRanking(date, limit, mode, horizon, factor, combo),
        staleTime: 5 * 60 * 1000,
    })
}
```

Also import the new types:

```typescript
import type { FactorComboLeg, FactorRankingMode } from '../api/statisticsFactorIC'
```

- [ ] **Step 4: Run frontend type check or build**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run build
```

Expected:

```text
built in ...
```

- [ ] **Step 5: Commit**

```powershell
git add frontend/src/lib/api/statisticsFactorIC.ts frontend/src/lib/hooks/useFactorIC.ts
git commit -m "feat: add factor ranking API client modes"
```

---

## Task 7: Add UI Controls For Single And Custom Ranking

**Files:**

- Modify: `frontend/src/components/statistics/FactorICTab.tsx`
- Modify: `frontend/src/lib/i18n/translations.ts`

- [ ] **Step 1: Add state**

In `FactorICTab()`, add:

```typescript
const [rankingMode, setRankingMode] = useState<FactorRankingMode>('composite')
const [rankingHorizon, setRankingHorizon] = useState<number>(20)
const [rankingFactor, setRankingFactor] = useState<string | null>(null)
const [comboLegs, setComboLegs] = useState<FactorComboLeg[]>([
    { factor: 'CF150', weight: 0.4 },
    { factor: 'Fund201', weight: 0.3 },
    { factor: 'GTJA172', weight: 0.3 },
])
```

Update the ranking hook call:

```typescript
const { data: rankingData } = useFactorStockRanking(
    rankingDate,
    20,
    rankingMode,
    rankingHorizon,
    rankingFactor,
    comboLegs,
)
```

- [ ] **Step 2: Add mode buttons**

Above the stock ranking `SectionTitle`, add:

```tsx
<div className="flex items-center gap-1.5 border-b border-[#2a2a2a] bg-[#0d0d0d] px-3 py-2">
    {(['composite', 'single', 'custom'] as FactorRankingMode[]).map(mode => (
        <button
            key={mode}
            className={`fic-chip ${rankingMode === mode ? 'fic-chip--active' : ''}`}
            onClick={() => setRankingMode(mode)}
        >
            {t(`fic.rankMode.${mode}`, language)}
        </button>
    ))}
</div>
```

- [ ] **Step 3: Add horizon selector**

Below the mode buttons, add:

```tsx
<div className="flex items-center gap-1.5 border-b border-[#2a2a2a] bg-[#0a0a0a] px-3 py-1.5">
    <span className="text-[10px] font-semibold uppercase text-[#888]">Horizon</span>
    {heatmapData.horizons.map(h => (
        <button
            key={h}
            className={`fic-range-btn ${rankingHorizon === h ? 'fic-range-btn--active' : ''}`}
            onClick={() => setRankingHorizon(h)}
        >
            P{h}
        </button>
    ))}
</div>
```

- [ ] **Step 4: Add single-factor selector**

Show this only when `rankingMode === 'single'`:

```tsx
{rankingMode === 'single' && (
    <div className="flex items-center gap-1.5 overflow-x-auto border-b border-[#2a2a2a] bg-[#0a0a0a] px-3 py-1.5">
        {heatmapData.factors
            .slice()
            .sort((a, b) => a.factor.localeCompare(b.factor))
            .map(f => (
                <button
                    key={f.factor}
                    className={`fic-range-btn ${rankingFactor === f.factor ? 'fic-range-btn--active' : ''}`}
                    onClick={() => setRankingFactor(f.factor)}
                >
                    {f.factor}
                </button>
            ))}
    </div>
)}
```

- [ ] **Step 5: Add compact custom combo builder**

Show this only when `rankingMode === 'custom'`:

```tsx
{rankingMode === 'custom' && (
    <div className="border-b border-[#2a2a2a] bg-[#0a0a0a] px-3 py-2">
        <div className="flex flex-wrap items-center gap-2">
            {comboLegs.map((leg, idx) => (
                <div key={`${leg.factor}-${idx}`} className="flex items-center gap-1">
                    <select
                        className="bg-[#151515] text-xs text-[#ddd] border border-[#333] rounded px-1 py-1"
                        value={leg.factor}
                        onChange={event => {
                            const next = [...comboLegs]
                            next[idx] = { ...leg, factor: event.target.value }
                            setComboLegs(next)
                        }}
                    >
                        {heatmapData.factors.map(f => (
                            <option key={f.factor} value={f.factor}>{f.factor}</option>
                        ))}
                    </select>
                    <input
                        className="w-16 bg-[#151515] text-right text-xs text-[#ddd] border border-[#333] rounded px-1 py-1"
                        type="number"
                        min="0"
                        max="1"
                        step="0.05"
                        value={leg.weight}
                        onChange={event => {
                            const next = [...comboLegs]
                            next[idx] = { ...leg, weight: Number(event.target.value) }
                            setComboLegs(next)
                        }}
                    />
                    <button
                        className="fic-nav-btn"
                        onClick={() => setComboLegs(comboLegs.filter((_, i) => i !== idx))}
                    >
                        x
                    </button>
                </div>
            ))}
            <button
                className="fic-chip"
                onClick={() => setComboLegs([...comboLegs, { factor: heatmapData.factors[0]?.factor ?? 'CF150', weight: 0.1 }])}
            >
                +
            </button>
        </div>
    </div>
)}
```

- [ ] **Step 6: Add warning strip**

Above `StockRankingTable`, add:

```tsx
{rankingData?.warnings?.length ? (
    <div className="border-b border-[#3a2f14] bg-[#171306] px-3 py-1.5 text-[10px] text-[#d5c4ab]">
        {rankingData.warnings.join(' | ')}
    </div>
) : null}
{rankingData?.excluded_factors?.length ? (
    <div className="border-b border-[#3a1414] bg-[#170606] px-3 py-1.5 text-[10px] text-[#e2a0a0]">
        Excluded: {rankingData.excluded_factors.join(', ')}
    </div>
) : null}
```

- [ ] **Step 7: Add translations**

In `frontend/src/lib/i18n/translations.ts`, add:

```typescript
'fic.rankMode.composite': { vi: 'Tổng hợp', en: 'Composite', cn: '综合', tw: '綜合' },
'fic.rankMode.single': { vi: 'Factor đơn', en: 'Single Factor', cn: '单因子', tw: '單因子' },
'fic.rankMode.custom': { vi: 'Combo tự chọn', en: 'Custom Combo', cn: '自定义组合', tw: '自訂組合' },
```

- [ ] **Step 8: Run frontend build**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run build
```

Expected:

```text
built in ...
```

- [ ] **Step 9: Commit**

```powershell
git add frontend/src/components/statistics/FactorICTab.tsx frontend/src/lib/i18n/translations.ts
git commit -m "feat: add factor ranking mode controls"
```

---

## Task 8: Recompute And Production Verification

**Files:**

- Modify only if implementation discoveries require small fixes.

- [ ] **Step 1: Run all backend Factor IC tests locally**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python.exe manage.py test clawdata.factor_ic.tests
```

Expected:

```text
OK
```

- [ ] **Step 2: Run frontend build locally**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run build
```

Expected:

```text
built in ...
```

- [ ] **Step 3: Deploy local TradingWeb changes to VPS**

Use the existing local-first workflow:

```powershell
scp backend/clawdata/factor_ic/ranking.py ubuntu@23.142.84.61:/tmp/tradingweb-phase4/ranking.py
scp backend/clawdata/management/commands/compute_factor_ic.py ubuntu@23.142.84.61:/tmp/tradingweb-phase4/compute_factor_ic.py
scp backend/clawdata/factor_ic_queries.py ubuntu@23.142.84.61:/tmp/tradingweb-phase4/factor_ic_queries.py
scp backend/clawdata/views.py ubuntu@23.142.84.61:/tmp/tradingweb-phase4/views.py
```

Then copy into `/opt/tradingweb/backend` with `sudo`, preserving a timestamped backup under `/opt/tradingweb/backups/phase4-factor-ranking-<timestamp>`.

- [ ] **Step 4: Run remote smoke tests**

Run:

```bash
ssh ubuntu@23.142.84.61 "sudo bash -lc 'cd /opt/tradingweb/backend && set -a && source /etc/tradingweb/backend.env && source /opt/claw/vietcap/intraday/.env && set +a && /opt/tradingweb/.venv/bin/python manage.py test clawdata.factor_ic.tests.test_factor_ranking_modes clawdata.factor_ic.tests.test_factor_stock_signal_write clawdata.factor_ic.tests.test_factor_ic_ranking_query_modes'"
```

Expected:

```text
OK
```

- [ ] **Step 5: Run daily write once after deploy**

This is required to create/populate `factor_stock_signal` and refresh ranking outputs:

```bash
ssh ubuntu@23.142.84.61 "sudo bash -lc 'cd /opt/tradingweb/backend && set -a && source /etc/tradingweb/backend.env && source /opt/claw/vietcap/intraday/.env && set +a && /opt/tradingweb/.venv/bin/python manage.py compute_factor_ic --mode daily --write-db'"
```

Expected:

```text
Writing ... stock_signal records...
Written to DB successfully.
```

- [ ] **Step 6: Clean stale `P120` rows and backfill missing `P0` history**

Because Phase 1 changed horizons from the old set to `[0, 1, 2, 3, 5, 10, 20, 60]`, run one full backfill after Phase 4 deploy:

```bash
ssh ubuntu@23.142.84.61 "sudo bash -lc 'cd /opt/tradingweb/backend && set -a && source /etc/tradingweb/backend.env && source /opt/claw/vietcap/intraday/.env && set +a && /opt/tradingweb/.venv/bin/python manage.py compute_factor_ic --mode backfill --write-db'"
```

Expected:

```text
factor_ic_daily contains horizons 0,1,2,3,5,10,20,60
factor_ic_summary contains horizons 0,1,2,3,5,10,20,60
factor_ic_decay_curve contains lags 0,1,2,3,5,10,20,60
```

- [ ] **Step 7: Verify no `P120` remains**

Run:

```sql
SELECT horizon, COUNT(*)
FROM tradingweb_ref.factor_ic_daily
GROUP BY horizon
ORDER BY horizon;

SELECT horizon, COUNT(*)
FROM tradingweb_ref.factor_ic_summary
GROUP BY horizon
ORDER BY horizon;

SELECT lag, COUNT(*)
FROM tradingweb_ref.factor_ic_decay_curve
GROUP BY lag
ORDER BY lag;
```

Expected horizons/lags:

```text
0, 1, 2, 3, 5, 10, 20, 60
```

- [ ] **Step 8: Verify ranking endpoints**

Run:

```bash
ssh ubuntu@23.142.84.61 "curl -fsS 'http://127.0.0.1:8000/api/statistics/factor-ic/ranking/?mode=composite&horizon=20&limit=5'"
ssh ubuntu@23.142.84.61 "curl -fsS 'http://127.0.0.1:8000/api/statistics/factor-ic/ranking/?mode=single&horizon=20&factor=CF150&limit=5'"
ssh ubuntu@23.142.84.61 "curl -fsS 'http://127.0.0.1:8000/api/statistics/factor-ic/ranking/?mode=custom&horizon=20&combo=%5B%7B%22factor%22%3A%22CF150%22%2C%22weight%22%3A0.5%7D%2C%7B%22factor%22%3A%22Fund201%22%2C%22weight%22%3A0.5%7D%5D&limit=5'"
```

Expected:

```text
Each response has rows[], mode, horizon, date, warnings[], excluded_factors[].
```

- [ ] **Step 9: Commit production notes**

Update this plan with the actual command outputs and commit:

```powershell
git add docs/superpowers/plans/2026-06-30-factor-ic-custom-ranking-phase4.md
git commit -m "docs: record factor ic phase 4 deployment"
```

---

## Recompute Policy For P0 And P120

The old IC tables may still contain stale `P120` rows if a full backfill has not run since Phase 1. The daily mode deletes and rewrites only the recomputed date range and horizons present in the new `LAGS`; it does not automatically delete old `P120` rows outside that range from every table.

Therefore:

- Run `compute_factor_ic --mode daily --write-db` after Phase 4 deployment to populate today's `factor_stock_signal`.
- Run one `compute_factor_ic --mode backfill --write-db` to rebuild historical IC tables with the new horizon set.
- After that, the normal daily systemd job is sufficient.

If a full backfill is too slow during market hours, run it once during an off-hours maintenance window. Until that backfill completes, charts and summaries can mix new `P0` rows with stale historical `P120` rows.

---

## Acceptance Criteria

- Backend tests pass for Factor IC ranking, signal persistence, and existing write mode.
- Frontend build passes.
- Composite ranking API remains backward compatible.
- Single-factor ranking can rank stocks using one selected factor and IC-derived direction.
- Custom-combo ranking can rank stocks using selected factors and user weights.
- API returns warnings for weak factors and excluded factors.
- `factor_stock_signal` is populated for the latest ranking date.
- Production IC tables contain only horizons `0,1,2,3,5,10,20,60` after backfill.

---

## Local Implementation Status

Completed locally on branch `codex/factor-ic-custom-ranking-v4`.

Implemented:

- Ranking math for single-factor and custom-combo modes.
- `factor_stock_signal` table creation and write path in `compute_factor_ic`.
- `fetch_factor_ranking()` for `mode=composite | single | custom`.
- Extended Factor IC ranking API query parsing.
- Frontend API/hook support for ranking mode, horizon, factor, and combo.
- Factor IC UI controls for composite/single/custom ranking.

Local verification on 2026-06-30:

```text
python manage.py test clawdata.factor_ic.tests
Ran 21 tests in 0.050s
OK

npm run build
tsc -b && vite build
built successfully
```

Deferred until after GitHub Action deploy:

- Run `compute_factor_ic --mode daily --write-db` once to create/populate `factor_stock_signal` in production.
- Run `compute_factor_ic --mode backfill --write-db` in a maintenance window to add persisted `P0` and remove stale `P120`.
- Verify production IC tables contain only horizons/lags `0,1,2,3,5,10,20,60`.
- Smoke test ranking endpoint modes on VPS.
