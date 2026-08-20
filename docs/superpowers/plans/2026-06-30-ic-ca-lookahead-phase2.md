# IC Corporate Action Lookahead Phase 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the daily corporate-action pipeline ingest upcoming ex-dates into `tradingweb_events.corporate_action_normalized`, so the later IC prereference engine has future CA data available after EOD.

**Architecture:** This phase changes only CA discovery/readiness, not IC price computation. The CLAW daily CA orchestration job will crawl SSI corporate actions through a lookahead date, while factor recomputation and `price_history` adjustment remain capped at the current trading date to avoid applying future corporate actions before the market data needed for the formula exists. Verification is done with read-only SQL checks that prove future ex-dates are present and historical adjustments still stop at the current session.

**Tech Stack:** CLAW Python orchestration job, TradingWeb backfill CLI (`backend/scripts/run_ssi_backfill.py`), PostgreSQL `tradingweb_events` schema, systemd timer/service on VPS, Django shell for production verification.

---

## Verified Production Context

Checked on VPS `ubuntu@23.142.84.61` on 2026-06-30:

- `corporate-actions-adjustment.service` runs:

```text
/opt/claw/.venv/bin/python -m claw_crawl.pipelines.corporate_actions.jobs.update_daily_adjustments --require-market-gate
```

- The orchestration file is:

```text
/opt/claw/claw_crawl/pipelines/corporate_actions/jobs/update_daily_adjustments.py
```

- Current production behavior uses the same `trading_date` as the upper bound for crawl, factor recompute, affected apply, and identity apply.
- Current `tradingweb_events.corporate_action_normalized` had `MAX(exright_date) = 2026-06-29` and zero future rows when checked on 2026-06-30.
- CA job currently runs at 10:25 UTC, before `market-daily-eod.service` at 10:30 UTC. This means Phase 2 must not compute/apply adjustment factors for future ex-dates that may need same-day close prices.

## Phase Boundary

This plan does:

- Add a CA crawl lookahead window.
- Store future CA raw/normalized rows.
- Keep factor recompute and `price_history` adjustment bounded to `trading_date`.
- Add dry-run and SQL verification.
- Prepare the DB for Phase 3 `ic_prereference_close`.

This plan does not:

- Add `ic_prereference_close`.
- Add `ic_open_price` or `ic_close_price`.
- Compute prereference prices.
- Change Factor IC formulas.
- Change ranking API/UI.

## Source-Of-Truth And Deployment Rule

The CLAW codebase must be edited locally first, then synced/deployed to the VPS. Do not hot-edit `/opt/claw` on the VPS except for read-only inspection or emergency rollback.

- Local source-of-truth: `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL`
- VPS deployed runtime: `/opt/claw`
- Implementation steps below refer to local files under `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL`.
- Production verification steps still run on `ubuntu@23.142.84.61` after local changes have been synced.

## File Structure

- Modify `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\jobs\update_daily_adjustments.py`
  - Add `--crawl-lookahead-days`.
  - Compute `crawl_to = trading_date + timedelta(days=args.crawl_lookahead_days)`.
  - Pass `crawl_to` only to the corporate-actions crawl command.
  - Keep `_resolve_recompute_symbols()`, factor recompute, affected apply, and identity apply capped at `trading_date`.
  - Include lookahead metadata in dry-run and ingestion run metadata.

- Create `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\__init__.py`
  - Makes the test folder importable.

- Create `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\test_update_daily_adjustments_lookahead.py`
  - Pure tests for command planning and recompute bounds.

- Update systemd only if the chosen default is not enough.
  - If `--crawl-lookahead-days` defaults to 14 in code, no service file change is required.
  - If operations wants explicit runtime config, add `--crawl-lookahead-days 14` to `/etc/systemd/system/corporate-actions-adjustment.service`.

---

### Task 1: Add Lookahead Command Planning Tests

**Files:**
- Create: `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\__init__.py`
- Create: `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\test_update_daily_adjustments_lookahead.py`
- Modify later: `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\jobs\update_daily_adjustments.py`

- [ ] **Step 1: Create the test package**

On the local CLAW worktree, create `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\__init__.py`:

```python
"""Tests for corporate-action orchestration."""
```

- [ ] **Step 2: Create failing tests for lookahead planning**

Create `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\test_update_daily_adjustments_lookahead.py`:

```python
from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

from claw_crawl.pipelines.corporate_actions.jobs import update_daily_adjustments as job


def _args(**overrides):
    values = {
        "python": "/venv/bin/python",
        "symbols": "all",
        "all_limit": None,
        "phase": "daily",
        "concurrency": 3,
        "page_size": 100,
        "max_pages": 100,
        "formula_version": "ssi_inferred_v1",
        "full_from": date(2000, 1, 1),
        "skip_crawl": False,
        "skip_affected_recompute": False,
        "skip_identity_apply": False,
        "crawl_lookahead_days": 14,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _value_after(argv: list[str], option: str) -> str:
    return argv[argv.index(option) + 1]


def test_corporate_actions_command_uses_crawl_to_lookahead(monkeypatch):
    monkeypatch.setattr(job, "_adjustment_dsn", lambda: "dbname=openclaw user=test")
    args = _args()
    trading_date = date(2026, 6, 30)
    crawl_from = date(2025, 1, 6)
    crawl_to = date(2026, 7, 14)

    argv = job._corporate_actions_command(
        args,
        trading_date=trading_date,
        crawl_from=crawl_from,
        crawl_to=crawl_to,
        symbols_arg="all",
        script=Path("/tmp/run_ssi_backfill.py"),
    )

    assert _value_after(argv, "--from") == "2025-01-06"
    assert _value_after(argv, "--to") == "2026-07-14"
    assert _value_after(argv, "--batch-id") == "20260630-ssi-ca-daily"


def test_planned_commands_keep_recompute_and_apply_capped_at_trading_date(monkeypatch):
    monkeypatch.setattr(job, "_adjustment_dsn", lambda: "dbname=openclaw user=test")
    args = _args()
    trading_date = date(2026, 6, 30)
    crawl_from = date(2025, 1, 6)
    crawl_to = date(2026, 7, 14)

    commands = job._planned_commands(
        args,
        trading_date=trading_date,
        crawl_from=crawl_from,
        crawl_to=crawl_to,
        symbols_arg="all",
        script=Path("/tmp/run_ssi_backfill.py"),
        affected_symbols=["AAA", "BBB"],
    )

    crawl_command, factor_command, affected_apply_command, identity_apply_command = commands
    assert _value_after(crawl_command, "--to") == "2026-07-14"
    assert _value_after(factor_command, "--to") == "2026-06-30"
    assert _value_after(affected_apply_command, "--to") == "2026-06-30"
    assert _value_after(identity_apply_command, "--from") == "2026-06-30"
    assert _value_after(identity_apply_command, "--to") == "2026-06-30"
```

- [ ] **Step 3: Run tests and verify failure**

Run on the local CLAW worktree:

```bash
cd /c/Users/WE/PyCharmMiscProject/CLAW/VPS_CRAW_TOTAL
python -m pytest claw_crawl/pipelines/corporate_actions/tests/test_update_daily_adjustments_lookahead.py -q
```

Expected: FAIL because `_corporate_actions_command()` and `_planned_commands()` do not yet accept `crawl_to`.

- [ ] **Step 4: Commit the failing tests**

Run in the local CLAW git worktree:

```bash
cd C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL
git add claw_crawl/pipelines/corporate_actions/tests/__init__.py claw_crawl/pipelines/corporate_actions/tests/test_update_daily_adjustments_lookahead.py
git commit -m "test: cover corporate action lookahead planning"
```

---

### Task 2: Add Lookahead Bounds To CA Orchestration

**Files:**
- Modify: `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\jobs\update_daily_adjustments.py`
- Test: `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\test_update_daily_adjustments_lookahead.py`

- [ ] **Step 1: Add the CLI argument**

In `main()`, after the existing `--crawl-window-days` argument, add:

```python
    parser.add_argument(
        "--crawl-lookahead-days",
        type=int,
        default=14,
        help="Number of calendar days after session date to crawl corporate actions for future ex-dates.",
    )
```

- [ ] **Step 2: Compute `crawl_to`**

Replace:

```python
    crawl_from = trading_date - timedelta(days=max(args.crawl_window_days, 1))
```

with:

```python
    crawl_from = trading_date - timedelta(days=max(args.crawl_window_days, 1))
    crawl_to = trading_date + timedelta(days=max(args.crawl_lookahead_days, 0))
```

- [ ] **Step 3: Include `crawl_to` in dry-run planning**

Replace the dry-run command planning call:

```python
    commands = _planned_commands(args, trading_date, crawl_from, symbols_arg, tradingweb_script, affected_symbols=[])
```

with:

```python
    commands = _planned_commands(args, trading_date, crawl_from, crawl_to, symbols_arg, tradingweb_script, affected_symbols=[])
```

In the dry-run JSON payload, add these keys:

```python
            "crawl_to": crawl_to,
            "crawl_lookahead_days": args.crawl_lookahead_days,
```

- [ ] **Step 4: Include lookahead metadata in ingestion runs**

Inside `ingest.start_run(... metadata={...})`, add:

```python
                "crawl_to": crawl_to,
                "crawl_lookahead_days": args.crawl_lookahead_days,
```

- [ ] **Step 5: Use `crawl_to` only for the crawl command**

Replace:

```python
                _corporate_actions_command(args, trading_date, crawl_from, symbols_arg, tradingweb_script),
```

with:

```python
                _corporate_actions_command(args, trading_date, crawl_from, crawl_to, symbols_arg, tradingweb_script),
```

- [ ] **Step 6: Keep recompute bounded to current trading date**

Leave this line unchanged:

```python
        affected_symbols = _resolve_recompute_symbols(adjustment_dsn, args, crawl_from, trading_date)
```

Reason: the 10:25 UTC CA job runs before 10:30 UTC EOD, so future ex-date factors may require prices that are not available yet.

- [ ] **Step 7: Update function signatures and command construction**

Replace `_planned_commands()` with:

```python
def _planned_commands(
    args,
    trading_date: date,
    crawl_from: date,
    crawl_to: date,
    symbols_arg: str,
    script: Path,
    affected_symbols: list[str],
) -> list[list[str]]:
    commands: list[list[str]] = []
    if not args.skip_crawl:
        commands.append(_corporate_actions_command(args, trading_date, crawl_from, crawl_to, symbols_arg, script))
    if not args.skip_affected_recompute and affected_symbols:
        affected_arg = ",".join(affected_symbols)
        commands.append(_factors_command(args, args.full_from, trading_date, affected_arg, script))
        commands.append(_apply_command(args, args.full_from, trading_date, affected_arg, script))
    if not args.skip_identity_apply:
        commands.append(_apply_command(args, trading_date, trading_date, symbols_arg, script))
    return commands
```

Replace `_corporate_actions_command()` with:

```python
def _corporate_actions_command(
    args,
    trading_date: date,
    crawl_from: date,
    crawl_to: date,
    symbols_arg: str,
    script: Path,
) -> list[str]:
    command = [
        args.python,
        str(script),
        "--dsn",
        _adjustment_dsn(),
        "corporate-actions",
        "--symbols",
        symbols_arg,
        "--from",
        crawl_from.isoformat(),
        "--to",
        crawl_to.isoformat(),
        "--batch-id",
        daily_batch_id(trading_date, args.phase),
        "--confirm-production-write",
        "--concurrency",
        str(args.concurrency),
        "--page-size",
        str(args.page_size),
        "--max-pages",
        str(args.max_pages),
    ]
    return _with_all_limit(command, args.all_limit)
```

- [ ] **Step 8: Update final status JSON**

In the final `print(dumps_json({...}))`, add:

```python
        "crawl_to": crawl_to,
        "crawl_lookahead_days": args.crawl_lookahead_days,
```

- [ ] **Step 9: Run the focused tests**

Run:

```bash
cd C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL
python -m pytest claw_crawl/pipelines/corporate_actions/tests/test_update_daily_adjustments_lookahead.py -q
```

Expected: PASS with 2 tests.

- [ ] **Step 10: Run a dry-run command**

Run:

```bash
cd C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL
python -m claw_crawl.pipelines.corporate_actions.jobs.update_daily_adjustments --session-date 2026-06-30 --dry-run --crawl-lookahead-days 14 --symbols all --all-limit 3
```

Expected JSON includes:

```json
"crawl_to": "2026-07-14"
```

Expected corporate-actions command includes:

```text
corporate-actions --symbols all --from 2025-01-06 --to 2026-07-14
```

Expected factor/apply commands are absent in dry-run because `affected_symbols=[]` is passed for planning.

- [ ] **Step 11: Commit the implementation**

Run:

```bash
cd C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL
git add claw_crawl/pipelines/corporate_actions/jobs/update_daily_adjustments.py
git commit -m "feat: crawl corporate actions with lookahead window"
```

---

### Task 3: Verify Recompute Symbol Resolution Ignores Future Ex-Dates

**Files:**
- Modify: `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\test_update_daily_adjustments_lookahead.py`
- Test: `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\test_update_daily_adjustments_lookahead.py`

- [ ] **Step 1: Add a database-boundary test with mocked psycopg**

Append this test to `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\test_update_daily_adjustments_lookahead.py`:

```python
def test_resolve_recompute_symbols_queries_only_through_trading_date(monkeypatch):
    calls = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, sql, params):
            calls.append((" ".join(sql.split()), params))
            return self

        def fetchall(self):
            return [("AAA",), ("BBB",)]

    class FakePsycopg:
        @staticmethod
        def connect(dsn):
            return FakeConnection()

    monkeypatch.setitem(__import__("sys").modules, "psycopg", FakePsycopg)

    symbols = job._resolve_recompute_symbols(
        "dbname=openclaw user=test",
        _args(),
        crawl_from=date(2025, 1, 6),
        trading_date=date(2026, 6, 30),
    )

    assert symbols == ["AAA", "BBB"]
    assert calls[0][1] == [date(2025, 1, 6), date(2026, 6, 30)]
    assert "exright_date BETWEEN %s AND %s" in calls[0][0]
```

- [ ] **Step 2: Run tests**

Run:

```bash
cd C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL
python -m pytest claw_crawl/pipelines/corporate_actions/tests/test_update_daily_adjustments_lookahead.py -q
```

Expected: PASS with 3 tests.

- [ ] **Step 3: Commit the boundary test**

Run:

```bash
cd C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL
git add claw_crawl/pipelines/corporate_actions/tests/test_update_daily_adjustments_lookahead.py
git commit -m "test: keep adjustment recompute bounded to session date"
```

---

### Task 4: Sync Local CLAW Changes To VPS

**Files:**
- Source: `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\jobs\update_daily_adjustments.py`
- Source: `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\test_update_daily_adjustments_lookahead.py`
- Destination: `/opt/claw/claw_crawl/pipelines/corporate_actions/jobs/update_daily_adjustments.py`
- Destination: `/opt/claw/claw_crawl/pipelines/corporate_actions/tests/test_update_daily_adjustments_lookahead.py`

- [ ] **Step 1: Confirm local changes are committed**

Run locally:

```bash
cd C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL
git status --short
git log --oneline -3
```

Expected: only intentional changes are present; the latest commits include the Phase 2 test and implementation commits.

- [ ] **Step 2: Sync local code to VPS**

Use the project's established sync/deploy path for CLAW. If no wrapper is available, sync only the changed files:

```bash
scp C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\jobs\update_daily_adjustments.py ubuntu@23.142.84.61:/tmp/update_daily_adjustments.py
ssh ubuntu@23.142.84.61 "sudo install -o ubuntu -g ubuntu -m 0644 /tmp/update_daily_adjustments.py /opt/claw/claw_crawl/pipelines/corporate_actions/jobs/update_daily_adjustments.py"
```

If test files are also deployed to `/opt/claw`, sync them too:

```bash
ssh ubuntu@23.142.84.61 "mkdir -p /tmp/ca_tests"
scp C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\__init__.py ubuntu@23.142.84.61:/tmp/ca_tests/__init__.py
scp C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL\claw_crawl\pipelines\corporate_actions\tests\test_update_daily_adjustments_lookahead.py ubuntu@23.142.84.61:/tmp/ca_tests/test_update_daily_adjustments_lookahead.py
ssh ubuntu@23.142.84.61 "sudo mkdir -p /opt/claw/claw_crawl/pipelines/corporate_actions/tests && sudo install -o ubuntu -g ubuntu -m 0644 /tmp/ca_tests/__init__.py /opt/claw/claw_crawl/pipelines/corporate_actions/tests/__init__.py && sudo install -o ubuntu -g ubuntu -m 0644 /tmp/ca_tests/test_update_daily_adjustments_lookahead.py /opt/claw/claw_crawl/pipelines/corporate_actions/tests/test_update_daily_adjustments_lookahead.py"
```

Expected: VPS file content matches the local committed file.

- [ ] **Step 3: Verify deployed code on VPS**

Run:

```bash
ssh ubuntu@23.142.84.61 "grep -n 'crawl-lookahead-days\\|crawl_to' /opt/claw/claw_crawl/pipelines/corporate_actions/jobs/update_daily_adjustments.py"
```

Expected: output shows the new CLI argument and `crawl_to` usage.

---

### Task 5: Production Dry Run And Service Configuration

**Files:**
- Optional modify: `/etc/systemd/system/corporate-actions-adjustment.service`

- [ ] **Step 1: Confirm deployed CLI exposes the new flag**

Run on VPS:

```bash
ssh ubuntu@23.142.84.61 "cd /opt/claw && /opt/claw/.venv/bin/python -m claw_crawl.pipelines.corporate_actions.jobs.update_daily_adjustments --help | grep -F -- '--crawl-lookahead-days'"
```

Expected:

```text
--crawl-lookahead-days
```

- [ ] **Step 2: Run a production dry-run with a small symbol limit**

Run on VPS:

```bash
ssh ubuntu@23.142.84.61 "cd /opt/claw && /opt/claw/.venv/bin/python -m claw_crawl.pipelines.corporate_actions.jobs.update_daily_adjustments --session-date 2026-06-30 --symbols all --all-limit 5 --crawl-lookahead-days 14 --dry-run"
```

Expected:

- JSON status is `"planned"`.
- `crawl_to` is `2026-07-14`.
- The planned `corporate-actions` command has `--to 2026-07-14`.

- [ ] **Step 3: Decide whether to edit systemd**

If code default is accepted, leave `/etc/systemd/system/corporate-actions-adjustment.service` unchanged because default `14` is already active.

If operations wants explicit config, update only `ExecStart` to:

```ini
ExecStart=/opt/claw/.venv/bin/python -m claw_crawl.pipelines.corporate_actions.jobs.update_daily_adjustments --require-market-gate --crawl-lookahead-days 14
```

Then run:

```bash
ssh ubuntu@23.142.84.61 "sudo systemctl daemon-reload && systemctl cat corporate-actions-adjustment.service | grep -F -- '--crawl-lookahead-days 14'"
```

Expected: the `ExecStart` line contains `--crawl-lookahead-days 14`.

---

### Task 6: Production Execution And Readiness Verification

**Files:**
- No repo file changes expected.

- [ ] **Step 1: Run the CA job manually after deployment**

Run on VPS during a safe window:

```bash
ssh ubuntu@23.142.84.61 "sudo systemctl start corporate-actions-adjustment.service && systemctl status corporate-actions-adjustment.service --no-pager -l"
```

Expected:

- Service exits successfully or skips due to market gate.
- If it runs, logs show `corporate-actions --to` with a future date.

- [ ] **Step 2: Inspect service logs**

Run:

```bash
ssh ubuntu@23.142.84.61 "journalctl -u corporate-actions-adjustment.service --since 'today' --no-pager -n 120"
```

Expected log line includes:

```text
corporate-actions --symbols all --from
```

and the same line includes a `--to` value later than the session date.

- [ ] **Step 3: Verify future CA rows exist or provider returned none**

Run this read-only production query:

```bash
ssh ubuntu@23.142.84.61 "sudo bash -lc 'cd /opt/tradingweb/backend && set -a && source /etc/tradingweb/backend.env && source /opt/claw/vietcap/intraday/.env && set +a && /opt/tradingweb/.venv/bin/python manage.py shell -c \"'\"'from django.db import connection
with connection.cursor() as cur:
    cur.execute(\"\"\"
        SELECT
          COUNT(*) AS future_rows,
          COUNT(*) FILTER (WHERE is_price_adjusting AND parse_status='parsed') AS future_price_adjusting,
          MIN(exright_date) AS min_future_ex,
          MAX(exright_date) AS max_future_ex
        FROM tradingweb_events.corporate_action_normalized
        WHERE exright_date > CURRENT_DATE
    \"\"\")
    print(cur.fetchone())
'\"'\"'"
```

Expected:

- `future_rows > 0` if SSI returns announced future events in the lookahead window.
- If `future_rows = 0`, inspect the raw crawl task row counts in Step 4 before treating it as a code failure.

- [ ] **Step 4: Verify crawl tasks used the future window**

Run:

```bash
ssh ubuntu@23.142.84.61 "sudo bash -lc 'cd /opt/tradingweb/backend && set -a && source /etc/tradingweb/backend.env && source /opt/claw/vietcap/intraday/.env && set +a && /opt/tradingweb/.venv/bin/python manage.py shell -c \"'\"'from django.db import connection
with connection.cursor() as cur:
    cur.execute(\"\"\"
        SELECT batch_id, MIN(window_start), MAX(window_end), SUM(rows_written)
        FROM tradingweb_events.crawl_task
        WHERE endpoint = 'ssi_corporate_actions'
          AND created_at >= NOW() - INTERVAL '1 day'
        GROUP BY batch_id
        ORDER BY batch_id DESC
        LIMIT 5
    \"\"\")
    print(cur.fetchall())
'\"'\"'"
```

Expected:

- `MAX(window_end)` is later than the session date.
- `SUM(rows_written)` reflects provider output for that run.

- [ ] **Step 5: Verify no future price adjustments were applied**

Run:

```bash
ssh ubuntu@23.142.84.61 "sudo bash -lc 'cd /opt/tradingweb/backend && set -a && source /etc/tradingweb/backend.env && source /opt/claw/vietcap/intraday/.env && set +a && /opt/tradingweb/.venv/bin/python manage.py shell -c \"'\"'from django.db import connection
with connection.cursor() as cur:
    cur.execute(\"\"\"
        SELECT COUNT(*)
        FROM market_daily.price_history
        WHERE trading_date > CURRENT_DATE
          AND adjustment_computed_at IS NOT NULL
    \"\"\")
    print(cur.fetchone())
'\"'\"'"
```

Expected:

```text
(0,)
```

Reason: Phase 2 stores future CA events only. It must not create future `price_history` rows or apply future adjustments.

---

## Handoff To Phase 3

After Phase 2 is complete, Phase 3 can add the `ic_prereference_close` price layer:

- Add `ic_prereference_close` and metadata columns to `market_daily.price_history`.
- Add a post-EOD job around 10:45 UTC.
- Query `corporate_action_normalized` for `exright_date = next_trading_day(latest_price_date)`.
- Compute prereference factors using `close_price` for `latest_price_date`.
- Update only `ic_prereference_close` fields, not canonical `open_price`/`close_price`.
- Update Factor IC loading to use `COALESCE(ic_prereference_close, close_price)`.

## Self-Review

- Spec coverage:
  - Future CA ingestion: Task 2 and Task 5.
  - No future adjustment application: Task 2 Step 6 and Task 5 Step 5.
  - Production verification: Task 4 and Task 5.
  - Phase 3 boundary documented: Handoff section.

- Placeholder scan:
  - No placeholder markers, no unspecified edge-case instruction, no test instruction without concrete code.

- Type consistency:
  - `crawl_to` is passed consistently through `_planned_commands()` and `_corporate_actions_command()`.
  - Factor recompute and apply continue to use `trading_date` as their upper bound.
