# TRADINGWEB OHLCV, Corporate Actions, And Price Adjustment Implementation Plan

Date: 2026-06-06
Review status: implementation-ready after code/runtime review

## Executive Decision

Implement this as an additive TRADINGWEB-owned extension on top of the existing CLAW daily price table.

Operational clarification after VPS smoke:

- This is a one-time historical backfill and adjustment-materialization project.
- Do not create a new daily OHLCV scheduler for TRADINGWEB. The VPS already has the CLAW `market-daily-eod.timer` job for ongoing daily OHLCV.
- After the one-time crawl, ongoing work should be adjustment-focused: ingest/normalize corporate actions, compute factors when price-adjusting actions exist, and update only the new adjustment columns on `market_daily.price_history`.
- Manual or one-shot VPS runners are acceptable. Recurring `tradingweb-ssi-*` OHLCV timers are explicitly out of scope.

Locked decisions:

- Keep `market_daily.price_history` as the canonical daily OHLCV table.
- Do not rename, retype, rescale, or reinterpret existing `open_price`, `high_price`, `low_price`, `close_price`, and `volume` columns.
- Existing price columns stay in SSI chart units: thousand VND. Frontend currently displays them by multiplying by `1000`.
- Treat existing OHLC prices as SSI source-adjusted prices until the audit suite proves otherwise.
- Add nullable reconstructed unadjusted price columns to `market_daily.price_history`, also in thousand VND.
- Store raw SSI payloads, parsed corporate actions, grouped actions, factors, dividends, timelines, crawl tasks, and parse issues in a new `tradingweb_events` schema.
- Corporate-action storage must be provider-neutral. SSI is the first adapter, not the database contract.
- Keep runtime TRADINGWEB API on read-only `claw_readonly`; schema migration/backfill must use a separate privileged migrator/writer role.
- Extend the existing endpoint `/api/v1/companies/{ticker}/daily-candles/` instead of creating a parallel `/stocks/{ticker}/chart/` endpoint.
- Add company events and dividend endpoints under `/api/v1/companies/{ticker}/...`.
- Do not expose unadjusted chart mode in the UI until symbol-level verification says the materialized series is complete enough.

## Review Findings To Carry Into Implementation

### Runtime DB Truth

Live Django connection on 2026-06-06:

```text
database:       openclaw
user:           claw_readonly
server addr:    127.0.0.1
server port:    5432
search_path:    market_daily, market_derivatives, equity_ratios, equity_core, core_macro, public
```

The older audit path in the first draft used:

```text
host=127.0.0.1 port=15432 dbname=openclaw user=claw_readonly
ssh ubuntu@23.142.84.61 -> sudo -u postgres psql -d openclaw
```

Both paths are useful, but they are not the same operational statement. Every implementation run must print and confirm the actual DSN before reading or writing.

Current `market_daily.price_history` state observed on 2026-06-06:

```text
rows:             3,699
distinct symbols: 404
date range:       2026-05-22 -> 2026-06-05
source/status:    ssi_charts_history / success
```

Current columns:

```text
symbol
instrument_type
organ_code
trading_date
open_price
high_price
low_price
close_price
volume
com_group_code
source
observed_at
crawl_run_id
data_status
confirm_run_id
confirmed_at
confirm_diff_json
updated_at
```

Current privileges for `claw_readonly`:

```text
market_daily.price_history SELECT: true
market_daily.price_history INSERT: false
market_daily.price_history UPDATE: false
public CREATE: false
market_daily CREATE: false
tradingweb_ref USAGE: true
```

Currently visible TRADINGWEB schemas:

```text
tradingweb_ref
```

No `tradingweb_events` schema exists yet.

### Existing TRADINGWEB API And UI Contract

Current backend endpoint:

```text
GET /api/v1/companies/{ticker}/daily-candles/
```

Current query params:

```text
limit      1..500, default 300
from_date  YYYY-MM-DD
to_date    YYYY-MM-DD
```

Current response shape:

```json
[
  {
    "id": 1,
    "ticker": "SSI",
    "date": "2026-06-05",
    "open": 23.4,
    "high": 24.1,
    "low": 23.2,
    "close": 23.8,
    "volume": 12345600
  }
]
```

Important compatibility details:

- Backend returns newest rows first.
- `frontend/src/lib/hooks/useDailyCandles.ts` reverses the response before charting.
- `frontend/src/pages/CompanyDetail.tsx` formats trading prices by multiplying chart values by `1000`.
- `frontend/src/lib/utils/candleAggregator.ts` aggregates client-side from ascending daily rows.
- `docs/CLAW_PERFORMANCE_CONTRACT.md` budgets this endpoint at max 500 rows, flat OHLCV shape, ticker plus descending date access.

Therefore, do not change the default endpoint sort, row cap, unit, or field names.

### CLAW SSI Implementation Constraint

The current CLAW EOD parser:

```text
C:\Users\phant\PycharmProjects\CLAW\VPS_CRAW_TOTAL\market_daily\parsers.py
```

Function:

```text
parse_ssi_history(symbol, payload, instrument_type, expected_date, ...)
```

It only emits rows whose parsed date equals `expected_date`. That is correct for one-day EOD jobs but wrong for historical windows. A historical backfill must use a new full-window parser, not reuse this function unchanged.

The current CLAW upsert path:

```text
C:\Users\phant\PycharmProjects\CLAW\VPS_CRAW_TOTAL\market_daily\db\postgres.py
MarketDailyStore.upsert_price_history
```

It uses generic `_upsert`, which inserts/updates only columns present in the row payload and always sets `updated_at = now()`. Adding nullable columns to `market_daily.price_history` should not break the EOD job because current EOD rows do not include the new columns.

### SSI API Recheck

Live SSI checks on 2026-06-06:

```text
GET https://iboard-api.ssi.com.vn/statistics/charts/history
symbol=SSI resolution=1D from=2024-09-19 to=2024-09-25
status=200
arrays: t/o/h/l/c/v all length 5
close values: [23.3, 23.3, 23.63, 23.63, 24.38]
```

```text
GET https://iboard-api.ssi.com.vn/statistics/company/ssmi/corporate-actions
fromDate=23/09/2024 toDate=23/09/2024 symbol=SSI pageSize=100
status=200
rows=3
DIV cash 1,000 VND/share
ISS bonus 20%
ISS rights 100:10 at 15,000 VND/share
```

The corporate-actions endpoint supports `symbol=SSI`. Params `ticker`, `code`, and `organCode` did not filter to one symbol in the same test.

## Scope

### In Scope

- One-time historical SSI OHLCV backfill for listed equities, only if existing `market_daily.price_history` coverage requires it.
- Corporate-action crawl from SSI.
- Raw payload preservation.
- Normalized action parsing.
- Same-date corporate-action grouping.
- Factor computation and audit.
- Reconstructed unadjusted prices.
- Cash dividend yield based on previous unadjusted close before ex-right date.
- API support for adjusted and verified unadjusted price mode.
- Chart event markers for dividends, stock/bonus issues, rights issues, treasury-share events, ESOP-like events, AGM/EGM, board resolutions, and financial-report events.
- Verification commands and rollout gates.

### Out Of Scope For First Release

- Changing existing CLAW EOD systemd jobs.
- Creating duplicate daily OHLCV schedules. Existing CLAW EOD systemd jobs remain the source of new daily OHLCV rows.
- Changing existing `price_history` primary key.
- Writing corporate-action raw data into `market_daily`.
- Recomputing valuation, market cap, EPS, BVPS, or shares outstanding.
- Using treasury shares, ESOP, additional listing, AGM, EGM, board meeting, insider transaction, or financial-report events in price adjustment formulas before separate share-count rules are audited.
- Publicly labeling reconstructed unadjusted series as production-grade before sample cases pass.

## Provider Portability Design

Corporate actions must be designed as a provider-neutral pipeline:

```text
provider adapter -> provider-neutral raw event envelope -> normalized corporate action -> grouped action -> factor/yield/timeline
```

Rules:

- Provider-specific fields belong only in `raw_payload`, `provider_*` columns, or adapter code.
- `corporate_action_normalized`, `corporate_action_group`, `price_adjustment_factor`, `cash_dividend_yield`, and `company_event_timeline` must not depend on SSI-only names such as `eventListCode`.
- Every provider adapter must emit the same normalized action fields: `symbol`, `action_type`, dates, `cash_amount_vnd`, `stock_ratio`, `rights_ratio`, `rights_issue_price_vnd`, `share_quantity`, `parse_status`, `parse_confidence`, and `is_price_adjusting`.
- Keep a stable `canonical_event_key` for deduplication across providers.
- Multiple providers may describe the same event. Do not duplicate factor rows just because the event came from two sources.
- Source priority decides which provider supplies display text and formula inputs when duplicate provider events conflict.
- Provider conflicts should create `parse_issue` rows instead of being silently resolved.

Initial source priority:

```text
ssi:      100, first provider and formula pilot source
vietcap:   80, future candidate
fiintrade: 70, future candidate
manual:   200, analyst-reviewed override
```

Canonical event key:

```text
symbol | action_type | exright_date | record_date | payment_or_issue_date | normalized economic terms
```

Examples of normalized economic terms:

```text
cash dividend: cash_amount_vnd
bonus issue:   stock_ratio
rights issue:  rights_ratio + rights_issue_price_vnd
timeline only: event_code + provider_event_id fallback
```

If a provider lacks one of these fields, create a lower-confidence normalized row and mark it `needs_review` when it could affect price adjustment.

## Data Semantics

### Price Units

`market_daily.price_history.open_price/high_price/low_price/close_price` are in thousand VND, matching SSI chart history and the existing frontend.

New columns must use the same unit:

```text
unadjusted_open_price       thousand VND
unadjusted_high_price       thousand VND
unadjusted_low_price        thousand VND
unadjusted_close_price      thousand VND
adjustment_factor           dimensionless
```

Factor/audit tables should store formula inputs in absolute VND when the column name ends in `_vnd`:

```text
cash_amount_vnd
rights_issue_price_vnd
prev_adjusted_close_vnd
prev_unadjusted_close_vnd
```

This avoids mixing SSI chart units with dividend/rights issue values.

### Factor Direction

Use this convention:

```text
source_adjusted_price = reconstructed_unadjusted_price * cumulative_factor
reconstructed_unadjusted_price = source_adjusted_price / cumulative_factor
```

For a price row on `trading_date`, `cumulative_factor` is the product of all verified price-adjusting corporate-action factors whose `exright_date > trading_date`.

On and after the latest verified ex-right date, `cumulative_factor` is normally `1.0`.

### Grouped Event Formula

For a same-date action group:

```text
adjusted_reference_price =
    (P_prev_unadjusted - cash_dividend + rights_issue_price * rights_ratio)
    / (1 + stock_ratio + rights_ratio)

single_event_factor = adjusted_reference_price / P_prev_unadjusted
```

Special cases:

```text
bonus or stock dividend only:
single_event_factor = 1 / (1 + stock_ratio)

cash dividend only:
single_event_factor = (P_prev_unadjusted - cash_dividend) / P_prev_unadjusted

rights issue only:
single_event_factor =
    (P_prev_unadjusted + rights_issue_price * rights_ratio)
    / (P_prev_unadjusted * (1 + rights_ratio))
```

### Backward Factor Algorithm For Already-Adjusted SSI Series

Because SSI chart history appears already adjusted, compute factors newest to oldest:

1. Sort verified action groups by `exright_date DESC`.
2. Start `future_cumulative_factor = 1.0`.
3. For each group, find `prev_trading_date`, the nearest price date before `exright_date`.
4. Read `prev_adjusted_close_vnd = close_price * 1000` from `market_daily.price_history`.
5. Remove only later adjustments to get the current event's adjusted reference:

```text
prev_adjusted_reference_vnd =
    prev_adjusted_close_vnd / future_cumulative_factor
```

6. Solve for raw previous close:

```text
prev_unadjusted_close_vnd =
    prev_adjusted_reference_vnd
    * (1 + stock_ratio + rights_ratio)
    + cash_amount_vnd
    - rights_issue_price_vnd * rights_ratio
```

7. Compute:

```text
single_event_factor =
    prev_adjusted_reference_vnd / prev_unadjusted_close_vnd
```

8. Store the factor row and update:

```text
future_cumulative_factor = future_cumulative_factor * single_event_factor
```

9. Materialize each price row with:

```text
adjustment_factor =
    product(single_event_factor for groups where group.exright_date > trading_date)

unadjusted_*_price =
    adjusted_*_price / adjustment_factor
```

Use rounding only at API display time. Store floating point values as computed.

## Database Migration

Use direct SQL under `deploy/direct/sql/`, matching the existing `tradingweb_ref` pattern. Do not use Django model migrations for external CLAW canonical schemas.

Create:

```text
deploy/direct/sql/020_tradingweb_events_corporate_actions.sql
```

### Price Table Additive Columns

```sql
ALTER TABLE market_daily.price_history
ADD COLUMN IF NOT EXISTS unadjusted_open_price double precision,
ADD COLUMN IF NOT EXISTS unadjusted_high_price double precision,
ADD COLUMN IF NOT EXISTS unadjusted_low_price double precision,
ADD COLUMN IF NOT EXISTS unadjusted_close_price double precision,
ADD COLUMN IF NOT EXISTS adjustment_factor double precision,
ADD COLUMN IF NOT EXISTS adjustment_factor_source varchar(64),
ADD COLUMN IF NOT EXISTS adjustment_policy varchar(64),
ADD COLUMN IF NOT EXISTS adjustment_quality varchar(32),
ADD COLUMN IF NOT EXISTS adjustment_computed_at timestamptz,
ADD COLUMN IF NOT EXISTS adjustment_version varchar(32);
```

Allowed `adjustment_quality` values should be enforced in code first:

```text
not_materialized
inferred
sample_verified
verified
parse_issue
```

Do not add a table constraint until backfill quality statuses are stable.

### Event Schema DDL

Minimum implementation DDL:

```sql
BEGIN;

CREATE SCHEMA IF NOT EXISTS tradingweb_events;

CREATE TABLE IF NOT EXISTS tradingweb_events.crawl_batch (
    batch_id text PRIMARY KEY,
    source text NOT NULL,
    purpose text NOT NULL,
    symbol_scope text NOT NULL,
    date_from date,
    date_to date,
    status text NOT NULL DEFAULT 'running',
    started_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    created_by text NOT NULL DEFAULT current_user,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    CHECK (status IN ('running', 'completed', 'failed', 'cancelled'))
);

CREATE TABLE IF NOT EXISTS tradingweb_events.crawl_task (
    task_id bigserial PRIMARY KEY,
    batch_id text NOT NULL REFERENCES tradingweb_events.crawl_batch(batch_id),
    symbol text NOT NULL,
    endpoint text NOT NULL,
    window_start date,
    window_end date,
    page integer,
    status text NOT NULL DEFAULT 'pending',
    rows_written integer NOT NULL DEFAULT 0,
    error_kind text,
    error_message text,
    retry_count integer NOT NULL DEFAULT 0,
    started_at timestamptz,
    completed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (batch_id, symbol, endpoint, window_start, window_end, page),
    CHECK (status IN ('pending', 'running', 'completed', 'failed', 'skipped'))
);

CREATE TABLE IF NOT EXISTS tradingweb_events.ssi_ohlcv_raw_audit (
    raw_id bigserial PRIMARY KEY,
    batch_id text REFERENCES tradingweb_events.crawl_batch(batch_id),
    symbol text NOT NULL,
    window_start date NOT NULL,
    window_end date NOT NULL,
    status_code integer,
    payload_hash text NOT NULL,
    raw_payload jsonb NOT NULL,
    fetched_at timestamptz NOT NULL DEFAULT now(),
    row_count integer NOT NULL DEFAULT 0,
    UNIQUE (symbol, window_start, window_end, payload_hash)
);

CREATE TABLE IF NOT EXISTS tradingweb_events.event_source (
    source text PRIMARY KEY,
    display_name text NOT NULL,
    source_priority integer NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    notes text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO tradingweb_events.event_source (source, display_name, source_priority, notes)
VALUES
    ('ssi', 'SSI iBoard', 100, 'Initial provider for corporate actions and chart history'),
    ('manual', 'Manual analyst override', 200, 'Highest-priority reviewed correction source')
ON CONFLICT (source) DO UPDATE SET
    display_name = EXCLUDED.display_name,
    source_priority = EXCLUDED.source_priority,
    notes = EXCLUDED.notes;

CREATE TABLE IF NOT EXISTS tradingweb_events.corporate_action_raw (
    raw_id bigserial PRIMARY KEY,
    batch_id text REFERENCES tradingweb_events.crawl_batch(batch_id),
    source text NOT NULL REFERENCES tradingweb_events.event_source(source),
    provider_event_id text,
    provider_symbol text,
    symbol text NOT NULL,
    exchange text,
    provider_event_code text,
    event_list_code text,
    event_name text,
    event_title text,
    public_date date,
    issue_date date,
    exright_date date,
    record_date date,
    value_text text,
    ratio_text text,
    raw_event_description text,
    raw_payload jsonb NOT NULL,
    payload_hash text NOT NULL,
    adapter_version text NOT NULL,
    fetched_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source, symbol, payload_hash),
    UNIQUE (source, symbol, provider_event_id)
);

CREATE TABLE IF NOT EXISTS tradingweb_events.corporate_action_normalized (
    action_id bigserial PRIMARY KEY,
    raw_id bigint NOT NULL REFERENCES tradingweb_events.corporate_action_raw(raw_id),
    canonical_event_key text NOT NULL,
    symbol text NOT NULL,
    action_type text NOT NULL,
    event_code text,
    event_name text,
    event_title text,
    exright_date date,
    record_date date,
    payment_or_issue_date date,
    public_date date,
    cash_amount_vnd numeric(20, 4),
    stock_ratio numeric(20, 10),
    rights_ratio numeric(20, 10),
    rights_issue_price_vnd numeric(20, 4),
    share_quantity numeric(24, 4),
    is_price_adjusting boolean NOT NULL DEFAULT false,
    is_timeline_event boolean NOT NULL DEFAULT true,
    source text NOT NULL REFERENCES tradingweb_events.event_source(source),
    source_priority integer NOT NULL DEFAULT 0,
    parser_version text NOT NULL,
    parse_confidence numeric(6, 4),
    parse_status text NOT NULL DEFAULT 'parsed',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source, raw_id, parser_version),
    CHECK (parse_status IN ('parsed', 'needs_review', 'failed', 'ignored', 'superseded')),
    CHECK (action_type IN (
        'cash_dividend',
        'stock_dividend',
        'bonus_issue',
        'rights_issue',
        'treasury_buy_registered',
        'treasury_buy_completed',
        'treasury_cancelled',
        'treasury_reduced',
        'additional_listing',
        'delisting',
        'esop_policy',
        'esop_buyback_registered',
        'esop_buyback_completed',
        'agm',
        'egm',
        'board_resolution',
        'financial_report',
        'insider_transaction',
        'other'
    ))
);

CREATE TABLE IF NOT EXISTS tradingweb_events.corporate_action_group (
    group_id bigserial PRIMARY KEY,
    symbol text NOT NULL,
    exright_date date NOT NULL,
    formula_event_key text NOT NULL,
    cash_amount_vnd_total numeric(20, 4) NOT NULL DEFAULT 0,
    stock_ratio_total numeric(20, 10) NOT NULL DEFAULT 0,
    rights_ratio_total numeric(20, 10) NOT NULL DEFAULT 0,
    rights_issue_price_vnd_weighted numeric(20, 4),
    event_count integer NOT NULL,
    action_ids bigint[] NOT NULL,
    source_summary jsonb NOT NULL DEFAULT '{}'::jsonb,
    group_parse_status text NOT NULL DEFAULT 'parsed',
    parser_version text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (symbol, exright_date, formula_event_key),
    CHECK (group_parse_status IN ('parsed', 'needs_review', 'failed'))
);

CREATE TABLE IF NOT EXISTS tradingweb_events.price_adjustment_factor (
    factor_id bigserial PRIMARY KEY,
    group_id bigint NOT NULL REFERENCES tradingweb_events.corporate_action_group(group_id),
    symbol text NOT NULL,
    exright_date date NOT NULL,
    prev_trading_date date NOT NULL,
    prev_adjusted_close_vnd numeric(20, 4) NOT NULL,
    future_cumulative_factor double precision NOT NULL,
    prev_adjusted_reference_vnd numeric(20, 4) NOT NULL,
    prev_unadjusted_close_vnd numeric(20, 4) NOT NULL,
    cash_amount_vnd numeric(20, 4) NOT NULL DEFAULT 0,
    stock_ratio numeric(20, 10) NOT NULL DEFAULT 0,
    rights_ratio numeric(20, 10) NOT NULL DEFAULT 0,
    rights_issue_price_vnd numeric(20, 4),
    single_event_factor double precision NOT NULL,
    cumulative_factor_after_event double precision NOT NULL,
    formula_version text NOT NULL,
    computed_at timestamptz NOT NULL DEFAULT now(),
    audit_status text NOT NULL DEFAULT 'inferred',
    audit_notes text,
    UNIQUE (group_id, formula_version),
    CHECK (single_event_factor > 0),
    CHECK (cumulative_factor_after_event > 0),
    CHECK (audit_status IN ('inferred', 'sample_verified', 'verified', 'needs_review', 'failed'))
);

CREATE TABLE IF NOT EXISTS tradingweb_events.cash_dividend_yield (
    dividend_yield_id bigserial PRIMARY KEY,
    action_id bigint REFERENCES tradingweb_events.corporate_action_normalized(action_id),
    symbol text NOT NULL,
    exright_date date NOT NULL,
    prev_trading_date date NOT NULL,
    cash_amount_vnd numeric(20, 4) NOT NULL,
    prev_unadjusted_close_vnd numeric(20, 4) NOT NULL,
    yield_pct numeric(12, 6) NOT NULL,
    computed_at timestamptz NOT NULL DEFAULT now(),
    audit_status text NOT NULL DEFAULT 'inferred',
    UNIQUE (symbol, exright_date, action_id)
);

CREATE TABLE IF NOT EXISTS tradingweb_events.company_event_timeline (
    timeline_id bigserial PRIMARY KEY,
    action_id bigint REFERENCES tradingweb_events.corporate_action_normalized(action_id),
    symbol text NOT NULL,
    event_date date NOT NULL,
    event_type text NOT NULL,
    event_code text,
    event_title text,
    marker_label text,
    marker_color text,
    marker_priority integer NOT NULL DEFAULT 50,
    tooltip_payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    source text NOT NULL DEFAULT 'ssi',
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tradingweb_events.parse_issue (
    issue_id bigserial PRIMARY KEY,
    raw_id bigint REFERENCES tradingweb_events.corporate_action_raw(raw_id),
    action_id bigint REFERENCES tradingweb_events.corporate_action_normalized(action_id),
    symbol text,
    issue_type text NOT NULL,
    severity text NOT NULL,
    message text NOT NULL,
    sample_payload jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (severity IN ('info', 'warning', 'error', 'blocker'))
);

CREATE INDEX IF NOT EXISTS idx_crawl_task_batch_status
    ON tradingweb_events.crawl_task (batch_id, status);

CREATE INDEX IF NOT EXISTS idx_corp_raw_source_symbol_exright
    ON tradingweb_events.corporate_action_raw (source, symbol, exright_date);

CREATE INDEX IF NOT EXISTS idx_action_normalized_symbol_exright
    ON tradingweb_events.corporate_action_normalized (symbol, exright_date);

CREATE INDEX IF NOT EXISTS idx_action_normalized_canonical_key
    ON tradingweb_events.corporate_action_normalized (canonical_event_key);

CREATE INDEX IF NOT EXISTS idx_action_group_symbol_exright
    ON tradingweb_events.corporate_action_group (symbol, exright_date);

CREATE INDEX IF NOT EXISTS idx_factor_symbol_exright
    ON tradingweb_events.price_adjustment_factor (symbol, exright_date);

CREATE INDEX IF NOT EXISTS idx_timeline_symbol_event_date
    ON tradingweb_events.company_event_timeline (symbol, event_date);

GRANT USAGE ON SCHEMA tradingweb_events TO claw_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA tradingweb_events TO claw_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA tradingweb_events
    GRANT SELECT ON TABLES TO claw_readonly;

COMMIT;
```

Use a second migration only if runtime measurements show an index is needed. If adding indexes to existing non-empty CLAW tables, use a separate file with `CREATE INDEX CONCURRENTLY` outside a transaction.

## Role And DSN Policy

Runtime API:

```text
POSTGRES_DB=openclaw
POSTGRES_USER=claw_readonly
```

Migration and backfill must not use the runtime `.env` role.

Preferred roles:

```text
openclaw or postgres superuser: schema migration only
tradingweb_writer: backfill writes to tradingweb_events and new price_history adjustment columns
claw_readonly: API reads only
```

Backfill commands must require one of:

```text
TRADINGWEB_BACKFILL_DSN
TRADINGWEB_BACKFILL_POSTGRES_HOST
TRADINGWEB_BACKFILL_POSTGRES_PORT
TRADINGWEB_BACKFILL_POSTGRES_DB
TRADINGWEB_BACKFILL_POSTGRES_USER
TRADINGWEB_BACKFILL_POSTGRES_PASSWORD
```

Each write command must fail before mutation if:

```sql
SELECT current_user;
SELECT has_table_privilege(current_user, 'market_daily.price_history', 'UPDATE');
SELECT has_table_privilege(current_user, 'tradingweb_events.corporate_action_raw', 'INSERT');
```

returns a read-only or insufficient role.

## Implementation Layout

Add implementation under `backend/clawdata/` because this is the active TRADINGWEB canonical read layer.

Recommended files:

```text
backend/clawdata/ssi_backfill/__init__.py
backend/clawdata/ssi_backfill/client.py
backend/clawdata/ssi_backfill/models.py
backend/clawdata/ssi_backfill/parsers.py
backend/clawdata/ssi_backfill/repository.py
backend/clawdata/ssi_backfill/adjustments.py
backend/clawdata/ssi_backfill/tasks.py
backend/clawdata/ssi_backfill/verification.py

backend/clawdata/management/commands/crawl_ssi_ohlcv.py
backend/clawdata/management/commands/crawl_ssi_corporate_actions.py
backend/clawdata/management/commands/normalize_corporate_actions.py
backend/clawdata/management/commands/compute_adjustment_factors.py
backend/clawdata/management/commands/materialize_price_adjustments.py
backend/clawdata/management/commands/verify_ssi_history_backfill.py
```

Do not mix this into archived scaffold apps.

## Crawler Requirements

### SSI Client

Use `aiohttp` for the new backfill, not the single-request CLAW `requests` client, because full history requires many windows.

Required headers:

```text
Accept: application/json
Origin: https://iboard.ssi.com.vn
Referer: https://iboard.ssi.com.vn/
User-Agent: browser-like TRADINGWEB identifier
```

Use endpoint constants:

```text
https://iboard-api.ssi.com.vn/statistics/charts/history
https://iboard-api.ssi.com.vn/statistics/company/ssmi/corporate-actions
```

Corporate-action symbol filter:

```text
symbol=<ticker>
```

Do not use `ticker`, `code`, or `organCode` as the primary filter unless reverified.

### DNS Resolver And Transport Policy

This crawler must be explicit about `aiohttp` DNS behavior because Windows and Linux can fail differently.

Default resolver:

```python
resolver = aiohttp.resolver.ThreadedResolver()
connector = aiohttp.TCPConnector(
    resolver=resolver,
    limit=concurrency,
    limit_per_host=concurrency,
    ttl_dns_cache=300,
    use_dns_cache=True,
)
```

Rules:

- Use `ThreadedResolver` on both Windows local dry-runs and Ubuntu VPS runs.
- Do not add or depend on `aiodns` for this crawler unless a separate benchmark proves it is stable on the target host.
- If `aiodns` is installed transitively, still pass `ThreadedResolver()` explicitly so `aiohttp` cannot silently choose a different resolver.
- Treat DNS resolution failures as retryable `dns_error` first, then failed after max retries.
- Log DNS failures separately from HTTP `403/429/5xx`; they imply infrastructure/resolver trouble, not provider rejection.
- Keep DNS cache TTL modest, around 300 seconds, so repeated requests do not resolve every task but long runs can recover from provider-side DNS changes.

Recommended timeout profile:

```text
connect timeout:       10s
socket read timeout:   20s for OHLCV, 30s for corporate actions
total timeout:         45s
max retries:           4
retry jitter:          yes
```

If Windows local dry-run still sees resolver errors with `ThreadedResolver`, immediately reduce concurrency to `1`, rerun a 5-symbol pilot, and do not proceed until errors are reproducible and classified.

### VPS Concurrency And Writer Policy

Use async I/O for HTTP and one bounded DB writer. Do not write to Postgres from many fetch tasks directly.

Default concurrency profile:

```text
Windows/local dry-run:
  OHLCV concurrency:              3-5
  corporate-actions concurrency:  2-3
  DB writes:                      disabled unless explicitly requested

VPS pilot:
  OHLCV concurrency:              5
  corporate-actions concurrency:  3
  DB writer connections:          1
  max pending writer batches:     128

VPS full backfill initial:
  OHLCV concurrency:              8
  corporate-actions concurrency:  4
  DB writer connections:          1
  max pending writer batches:     256

VPS full backfill ceiling:
  OHLCV concurrency:              12
  corporate-actions concurrency:  6
  hard cap without manual approval: 20 total SSI requests in flight
```

The limiting factor is provider manners and database write smoothness, not Python's ability to create tasks. The crawler should stream tasks in waves instead of creating all symbol/window coroutines at once.

Writer rules:

- Use a single writer queue and a single Postgres writer connection for mutation.
- Batch upserts in chunks of roughly `500-2,000` rows or one task window, whichever is smaller.
- Commit after each batch so resume state is durable.
- Persist task status after each task, including zero-row `no_data` tasks.
- Keep at most `2 * concurrency` active fetch tasks plus the bounded writer queue.
- If writer queue remains above 75% full for more than 60 seconds, pause launching new fetch tasks until it drains below 50%.

Dynamic throttling:

```text
if rolling 100 requests has 403/429 rate >= 1%:
    halve concurrency, minimum 1, cooldown 5 minutes

if rolling 100 requests has timeout/dns_error rate >= 3%:
    reduce concurrency by 25%, minimum 1, cooldown 5 minutes

if rolling 500 requests has 0 provider errors and p95 latency < 2s:
    increase concurrency by 1, up to the configured ceiling
```

VPS run mode:

- Run full backfill as a manual one-time runner in `tmux` or an equivalent supervised shell on the VPS, close to the database.
- Use separate batch IDs for OHLCV and corporate actions.
- Print memory, active tasks, writer queue size, request rate, p95 latency, and error counts every 30 seconds.
- Do not run optional one-time OHLCV catch-up and full corporate-action crawl at the same time against SSI. Prefer corporate actions first, optional OHLCV catch-up only for missing coverage, then factor/materialization.
- Do not install recurring systemd timers for TRADINGWEB SSI crawlers; daily OHLCV remains owned by CLAW `market-daily-eod.timer`.
- Keep Django API runtime on `claw_readonly`; do not reuse the backfill writer role in the web service environment.

### Task Model

Every crawl unit must be represented in `tradingweb_events.crawl_task`.

Endpoints:

```text
ssi_ohlcv_history
ssi_corporate_actions
normalize_corporate_actions
compute_adjustment_factor
materialize_unadjusted_prices
verify_backfill
```

Task identity:

```text
batch_id
symbol
endpoint
window_start
window_end
page
```

Failure kinds:

```text
http_403
http_429
http_5xx
timeout
client_error
dns_error
parse_error
no_data
db_error
provider_shape_changed
insufficient_privilege
```

### Windowing

OHLCV:

```text
symbol=SSI endpoint=ssi_ohlcv_history window=2000-01-01..2000-12-31
symbol=SSI endpoint=ssi_ohlcv_history window=2001-01-01..2001-12-31
```

Corporate actions:

```text
symbol=SSI endpoint=ssi_corporate_actions window=2000-01-01..2026-06-06 page=1
symbol=SSI endpoint=ssi_corporate_actions window=2000-01-01..2026-06-06 page=2
```

Default `pageSize=100`.

### Historical OHLCV Parser

Implement a new parser that emits every row returned by the requested window:

```text
parse_ssi_history_window(symbol, payload, instrument_type, organ_code, com_group_code)
```

Rules:

- Accept `data.t/o/h/l/c/v` arrays.
- Treat `t` as Unix seconds.
- Return no rows if arrays are missing or inconsistent enough to be unsafe.
- Allow missing `o/h/l` only when `c` exists, but mark `data_status='partial'`.
- Uppercase symbols.
- Preserve `instrument_type='equity'` for listed stocks.
- Store prices in thousand VND exactly as SSI returns them.
- Store volume as raw share count.
- Upsert base rows into the existing `market_daily.price_history` columns only.

Do not call the current CLAW `parse_ssi_history` for multi-day windows because it filters by `expected_date`.

### Corporate Action Provider Adapter Contract

Every corporate-action provider needs an adapter that maps provider-specific payloads into the shared normalized action contract. The first adapter is SSI, where `eventListCode`, `eventName`, `eventTitle`, `value`, `ratio`, and `eventDescription` are the main input fields.

All adapters normalize provider events into:

```text
cash_dividend
stock_dividend
bonus_issue
rights_issue
treasury_buy_registered
treasury_buy_completed
treasury_cancelled
treasury_reduced
additional_listing
delisting
esop_policy
esop_buyback_registered
esop_buyback_completed
agm
egm
board_resolution
financial_report
insider_transaction
other
```

Initial price-adjusting actions:

```text
cash_dividend
stock_dividend
bonus_issue
rights_issue
```

Initial timeline-only events:

```text
treasury_*
additional_listing
delisting
esop_*
agm
egm
board_resolution
financial_report
insider_transaction
other
```

Provider-neutral adapter requirements:

- Emit a provider-neutral raw row into `tradingweb_events.corporate_action_raw`.
- Set `source`, `provider_event_id`, `provider_symbol`, `provider_event_code`, `payload_hash`, and `adapter_version`.
- Set `provider_event_id` to `NULL`, not an empty string, when the provider has no stable event id.
- Preserve the full provider payload in `raw_payload`.
- Parse provider dates into canonical `date` columns.
- Convert provider cash fields into VND per share.
- Convert provider ratio fields into decimal ratios.
- Parse rights issue price from all available text fields when the provider does not expose a clean numeric field.
- Store provider-specific original strings in raw columns, not normalized formula columns.
- Store unparseable but price-adjusting-looking events with `parse_status='needs_review'` and a `parse_issue`.
- Never silently set a missing rights issue price to zero.
- Generate `canonical_event_key` deterministically from normalized economics, not from provider event id alone.

SSI adapter requirements:

- Parse Vietnamese dates `DD/MM/YYYY`.
- Parse `value` as cash VND per share only for cash dividends unless event text proves otherwise.
- Parse `ratio` as decimal ratio where SSI provides it.
- For rights issue price, parse from `eventTitle` and `eventDescription`, for example `giá 15.000 đồng/cp`.
- For rights ratio text such as `100 : 10`, store `rights_ratio=0.1`.
- For bonus or stock dividend text such as `tỷ lệ 20%`, store `stock_ratio=0.2`.

Future provider adapter acceptance tests:

- The provider can fill `corporate_action_raw` without altering downstream table schemas.
- The provider can produce `corporate_action_normalized` rows using the same `action_type` enum.
- Duplicate events between SSI and the new provider collapse into the same `corporate_action_group`.
- Conflicting economic terms create `parse_issue` rows and do not overwrite verified higher-priority rows silently.
- Factor computation can run from grouped normalized events without provider-specific branching.

## Management Commands

### Local Dry-Run Pilot

```powershell
python backend\manage.py crawl_ssi_ohlcv --symbols TCB,SSI,MWG,FPT,HPG --from 2018-01-01 --to 2026-06-06 --dry-run-jsonl --concurrency 5
python backend\manage.py crawl_ssi_corporate_actions --symbols TCB,SSI,MWG,FPT,HPG --from 2018-01-01 --to 2026-06-06 --dry-run-jsonl --concurrency 3
python backend\manage.py normalize_corporate_actions --input output\ssi_corporate_actions.jsonl --dry-run
python backend\manage.py compute_adjustment_factors --symbols TCB,SSI,MWG,FPT,HPG --dry-run
python backend\manage.py verify_ssi_history_backfill --symbols TCB,SSI,MWG,FPT,HPG --local-jsonl output
```

Dry-run must not mutate VPS tables.

Provider-specific crawl commands are acceptable, for example `crawl_ssi_corporate_actions` or a future `crawl_vietcap_corporate_actions`, but all of them must write the same provider-neutral raw envelope and feed the same `normalize_corporate_actions` command.

### VPS One-Time Writes

Run these manually on the VPS, not as recurring timers:

```bash
cd /home/ubuntu/tradingweb_backfill

# Corporate actions, provider-neutral raw + normalized rows.
FROM_DATE=2000-01-01 TO_DATE=2026-06-06 CONCURRENCY=3 \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_corporate_actions_once.sh

# Optional historical OHLCV one-time catch-up only when price_history coverage requires it.
FROM_DATE=2000-01-01 TO_DATE=2026-06-06 CONCURRENCY=5 \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_ohlcv_once.sh

# Factor/yield/timeline computation from normalized corporate actions.
FROM_DATE=2000-01-01 TO_DATE=2026-06-06 \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_factors_once.sh

# Materialize unadjusted_* and adjustment_* columns only.
FROM_DATE=2000-01-01 TO_DATE=2026-06-06 \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_apply_adjustments_once.sh
```

Resume behavior:

- Skip completed tasks with the same `(batch_id, symbol, endpoint, window_start, window_end, page)`.
- Retry failed transient tasks.
- Do not retry `parse_error` or `provider_shape_changed` without `--retry-non-transient`.
- Use the same batch id for idempotent re-runs of one-time crawl scripts.
- Do not install or enable `tradingweb-ssi-*` systemd timers. Ongoing daily OHLCV remains with CLAW `market-daily-eod.timer`.

## Backfill Write Order

Use this order:

1. Upsert raw SSI corporate-action payloads into provider-neutral `tradingweb_events.corporate_action_raw` with `source='ssi'`.
2. Normalize corporate actions into `tradingweb_events.corporate_action_normalized`.
3. Optional: run one-time historical OHLCV catch-up only for missing price coverage.
4. Group same-date actions into `tradingweb_events.corporate_action_group`.
5. Compute factors into `tradingweb_events.price_adjustment_factor`.
6. Compute cash dividend yields into `tradingweb_events.cash_dividend_yield`.
7. Build timeline rows into `tradingweb_events.company_event_timeline`.
8. Update only the new adjustment columns on `market_daily.price_history`.

This keeps existing EOD jobs and existing TRADINGWEB adjusted chart reads operational during the one-time backfill.

## Historical Manual Evidence Repair

After the SSI one-time crawl, remaining historical issues should be repaired with an evidence-first manual override workflow rather than broad heuristics.

Manual repair source priority:

1. VSD/VSDC event page or official issuer disclosure.
2. Vietcap event API for structured event matching and cash/ratio terms.
3. ABS event API as a fallback or second-source confirmation.
4. Analyst manual policy only when the evidence proves event type/date/ratio but a provider omits one formula field.

Rules:

- Do not globally default rights issue price to `10,000` VND.
- Use `10,000` only when the event text, VSD/VSDC page, issuer disclosure, or an analyst-reviewed override explicitly supports it.
- Cash dividend percentages can be converted from par value when the event is clearly a cash dividend, but prefer provider `valuePerShare` or VSD/VSDC amount.
- Same-day events must be represented as separate manual events when sources split them, for example two cash dividend payments on the same ex-right date.
- Manual overrides must include `evidence_url`, `evidence_snippet`, `reviewer_note`, and confidence.
- Lower-priority provider rows should be marked `needs_review` only when the manual row truly supersedes them; do not hide unresolved rights events just because a same-day cash event was repaired.
- Recompute factors after every manual override import and keep failed/outlier groups quarantined unless a formula policy is explicitly approved.

Implemented one-time manual repair runner:

```bash
/opt/claw/.venv/bin/python backend/scripts/run_ssi_backfill.py manual-overrides \
  --input output/manual_overrides_vietcap_vsd_wave1_20260607.csv \
  --batch-id 20260607-manual-overrides-wave1 \
  --confirm-production-write
```

Then rerun scoped repair:

```bash
SYMBOLS=BWS,GLT,IPA,MNB,PGV,SAV,KDH,TDM,HWS,LPB \
BATCH_ID=20260607-repair-manual-wave1 \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_repair_adjustments_once.sh
```

## API Plan

### Daily Candles

Keep:

```text
GET /api/v1/companies/{ticker}/daily-candles/
```

Add optional query params:

```text
price                   adjusted|unadjusted, default adjusted
include_adjustment_meta 0|1, default 0
allow_partial           0|1, default 0
```

Behavior:

- `price=adjusted` preserves the current response exactly unless `include_adjustment_meta=1`.
- `price=unadjusted` selects `unadjusted_*_price`.
- If `price=unadjusted` and materialized data is missing for any returned row, return `400 invalid_query` unless `allow_partial=1`.
- With `allow_partial=1`, return rows using available unadjusted values and include metadata fields so the UI can label gaps.
- Do not silently fallback to adjusted prices for an unadjusted request without metadata.

Optional metadata fields:

```json
{
  "price_type": "unadjusted",
  "price_unit": "thousand_vnd",
  "adjustment_factor": 0.782123,
  "adjustment_policy": "ssi_inferred_v1",
  "adjustment_quality": "sample_verified",
  "adjustment_version": "ssi_inferred_v1"
}
```

### Events

Add:

```text
GET /api/v1/companies/{ticker}/events/
GET /api/v1/companies/{ticker}/dividends/
GET /api/v1/companies/{ticker}/adjustments/status/
```

Events query params:

```text
from_date       YYYY-MM-DD
to_date         YYYY-MM-DD
types           comma-separated action_type/event_type
price_adjusting 0|1 optional
limit           1..500, default 200
```

Dividend response fields:

```text
symbol
exright_date
record_date
payment_date
cash_amount_vnd
prev_trading_date
prev_unadjusted_close_vnd
yield_pct
audit_status
source
```

Adjustment status response:

```json
{
  "ticker": "SSI",
  "formula_version": "ssi_inferred_v1",
  "available": true,
  "quality": "sample_verified",
  "price_rows_total": 4200,
  "price_rows_materialized": 4200,
  "factor_count": 24,
  "parse_issues": 0,
  "earliest_price_date": "2007-01-01",
  "latest_price_date": "2026-06-06"
}
```

## UI Plan

Current company tab id is `trading`. Keep the route and internal tab id, but change visible label to `Biểu đồ` in Vietnamese if product wants that rename.

Add to `frontend/src/pages/CompanyDetail.tsx`:

- Price mode segmented control: `Điều chỉnh` and `Chưa điều chỉnh`.
- Disable `Chưa điều chỉnh` until `/adjustments/status/` returns `available=true`.
- Keep existing timeframe controls `1D/1W/1M/3M/1Y`.
- Add event type filter menu for markers.
- Preserve mini OHLCV table behavior for whichever price mode is active.
- Show dividend yield in tooltip for cash dividend markers.
- Do not change the default adjusted chart on first load.

Add to `frontend/src/components/company/CandleVolumeChart.tsx`:

- Optional `events` prop.
- Map timeline events to lightweight-charts markers.
- Use compact symbols/colors, not text-heavy overlays.
- Keep chart dimensions stable and preserve infinite scroll.
- Verify the correct marker API for `lightweight-charts@^5.0.4` before coding.

Add hooks:

```text
frontend/src/lib/hooks/useCorporateEvents.ts
frontend/src/lib/hooks/useDividendHistory.ts
frontend/src/lib/hooks/useAdjustmentStatus.ts
```

Extend `useDailyCandles` options:

```text
priceMode?: 'adjusted' | 'unadjusted'
includeAdjustmentMeta?: boolean
allowPartial?: boolean
```

## Verification Gates

### Preflight Gate

Before any write:

```powershell
python backend\manage.py verify_ssi_history_backfill --preflight-only
```

Must print:

```text
current_database
current_user
server_addr
server_port
search_path
price_history column list
tradingweb_events existence
write privilege checks
SSI endpoint checks
```

Fail if:

- DB user is `claw_readonly` for a write command.
- `market_daily.price_history` lacks expected existing columns.
- `tradingweb_events` tables are missing for write steps after migration.
- SSI history or corporate-actions endpoint returns non-200 or unexpected JSON shape.

### Data Verification

Required checks:

- No duplicate `(symbol, trading_date, instrument_type)` rows after backfill.
- OHLCV coverage by symbol from requested start to latest trading date.
- Raw corporate-action row count is greater than or equal to normalized row count, except ignored events with logged reason.
- Every price-adjusting raw event is parsed, marked `needs_review`, or explicitly ignored with a parse issue.
- Same-date grouped SSI 2024-09-23 case contains cash dividend, bonus issue, and rights issue.
- Rights issue price parser extracts `15,000 VND` for SSI 2024-09-23.
- `single_event_factor` for SSI 2024-09-23 is plausible and less than `1`.
- Materialized `unadjusted_close_price` for SSI 2024-09-20 is materially above adjusted `23.30`.
- Cash dividend yield uses previous unadjusted close, not adjusted close.
- Timeline-only event types do not create factor rows.

Pilot symbols:

```text
SSI
TCB
MWG
FPT
HPG
ACB
VNM
VIC
VHM
MSN
```

Pilot cases:

```text
SSI 2024-09-23 grouped DIV + bonus ISS + rights ISS
TCB cash dividend yield
MWG treasury share and ESOP-like timeline-only events
FPT clean historical coverage and UI smoke
HPG/VNM older corporate-action history
```

### API Verification

Use Django test client or curl:

```powershell
python backend\manage.py test clawdata
curl.exe -fsSL "http://127.0.0.1:8000/api/v1/companies/SSI/daily-candles/?limit=5"
curl.exe -fsSL "http://127.0.0.1:8000/api/v1/companies/SSI/daily-candles/?limit=5&price=unadjusted&include_adjustment_meta=1"
curl.exe -fsSL "http://127.0.0.1:8000/api/v1/companies/SSI/events/?from_date=2024-09-20&to_date=2024-09-24"
curl.exe -fsSL "http://127.0.0.1:8000/api/v1/companies/SSI/dividends/"
curl.exe -fsSL "http://127.0.0.1:8000/api/v1/companies/SSI/adjustments/status/"
```

Daily candles must stay within the existing endpoint budget:

```text
limit <= 500
flat rows
ticker + descending date access
```

### Frontend Verification

Required after UI implementation:

```powershell
cd frontend
npm run build
```

Then browser smoke:

- Company detail page loads with adjusted chart unchanged.
- Price mode switch appears only when status endpoint allows it.
- Unadjusted mode changes the plotted price scale for historical pre-action dates.
- Event markers render without covering candles.
- Tooltip shows cash dividend amount and yield.
- Infinite scroll still prepends older rows without losing viewport.
- Mobile chart and controls do not overlap.

## Rollout Sequence

### Phase 0: Final Preflight

- Run DB preflight against the exact target environment.
- Recheck SSI endpoint shape.
- Confirm writer/migrator role.
- Confirm backup/snapshot exists before schema migration.

### Phase 1: Migration

- Apply `020_tradingweb_events_corporate_actions.sql` with privileged role.
- Confirm grants to `claw_readonly`.
- Confirm existing EOD jobs can still upsert current `price_history` rows.
- Do not start full backfill until the migration check passes.

### Phase 2: Local Parser And Formula Pilot

- Implement client/parser/adjustment modules.
- Run dry-run JSONL for pilot symbols.
- Commit parser tests and factor tests.
- Verify SSI grouped 2024-09-23 sample.

### Phase 3: Staging/VPS Pilot Writes

- Write pilot symbols to `tradingweb_events`.
- Upsert pilot OHLCV history.
- Compute and materialize pilot adjustment columns.
- Verify API and chart for pilot symbols.
- Keep UI unadjusted toggle disabled for non-verified symbols.

### Phase 4: One-Time Backfill

- Run full corporate-action crawl once.
- Optionally run historical OHLCV catch-up once if `price_history` coverage is incomplete.
- Normalize, group, compute factors, materialize adjustment columns.
- Export parse issues to a review file.
- Rerun verification for all symbols.
- Do not add new daily OHLCV timers; ongoing daily OHLCV is already handled by CLAW `market-daily-eod.timer`.

### Phase 5: API And UI Release

- Add API params/endpoints.
- Add UI controls and markers.
- Run backend tests, frontend build, and browser smoke.
- Update `docs/CLAWDATA_API.md`, `docs/CLAW_PERFORMANCE_CONTRACT.md`, and `docs/DIRECT_VPS_DEPLOY.md`.

## No-Go Conditions

Do not run full backfill if any of these are true:

- Writer role is not confirmed.
- SSI endpoint preflight fails or response shape changes.
- Historical parser still uses `expected_date` filtering.
- Price unit handling is unclear.
- Grouped SSI 2024-09-23 case fails.
- Rights issue parser cannot extract issue price for known cases.
- Dry-run parse issue rate for price-adjusting actions is too high to inspect manually.
- API `price=adjusted` response changes shape by default.
- Existing daily-candles endpoint exceeds performance budget after changes.

## Answers To Earlier Open Questions

1. Does a privileged migrator role already exist for `openclaw`?

Unknown from `claw_readonly`; treat as a Phase 0 preflight. Do not assume. The implementation must support a separate migration DSN.

2. Should historical backfill run as role `openclaw`, or should a narrower `tradingweb_writer` role be created?

Prefer a narrower `tradingweb_writer` role. Use `openclaw` or superuser only for schema migration if needed.

3. Should reconstructed unadjusted values be physical columns or a materialized view?

Use physical nullable columns on `market_daily.price_history` for chart-ready reads, plus `tradingweb_events.price_adjustment_factor` for auditability and rebuilds.

4. Should raw SSI payloads live in `tradingweb_events` or a broader `tradingweb_raw` schema?

Use `tradingweb_events` for this release, but the raw corporate-action table is provider-neutral: `tradingweb_events.corporate_action_raw`. SSI is stored with `source='ssi'`; future providers should add rows to the same table rather than creating provider-specific downstream schemas.

5. Do we need multiple adjustment policies side by side?

Yes at the audit-table level through `formula_version`, `adjustment_policy`, and `adjustment_version`. Expose only one active policy in the API initially: `ssi_inferred_v1`.

## Current Execution Status - 2026-06-07

One-time historical OHLCV backfill completed on VPS:

- OHLCV tasks: `42,228/42,228`.
- OHLCV rows written: `3,105,254`.
- Full repair batch `20260607-ssi-repair-full-v1` completed.

Manual corporate-action repair completed in two waves:

- Wave 1 added manual evidence-backed overrides for BWS, GLT, IPA, MNB, PGV, SAV, KDH, and TDM.
- Wave 2 added manual evidence-backed rights-issue overrides for CNN, FMC, HVN, KDH, LHG, MGG, TDM, TPS, and VRC.
- Manual overrides are provider-neutral rows in `tradingweb_events.corporate_action_raw` / `corporate_action_normalized` with `source='manual'`, evidence URL/snippet, and `supersede_action_ids`.

Factor policy updates applied:

- Rights issue with issue price above the adjusted/reference price is treated as non-adjusting for the rights component.
- Pure cash-dividend events may pass a narrower low-factor bound down to `0.001`, because SSI adjusted series can become extremely small after repeated large cash dividends.
- Global factor guardrails remain stricter for stock, rights, and mixed events.

Latest audit artifact:

```text
output/ssi_backfill/audit_after_vnx_stockbiz_patch_v1
```

Latest audit result:

- Original SSI parse rows still needing review: `15`.
- Manual-covered parse rows: `15`.
- Uncovered parse symbols: none.
- Remaining factor issues: `2`, all `VNX`, classified as `source_zero_adjusted_price_limit`.

VNX Stockbiz patch:

- Crawled 1,957 VNX Stockbiz historical rows for `2010-01-01` through `2018-04-16`.
- Patched 113 VNX rows where SSI adjusted `close_price = 0` by filling only `unadjusted_open/high/low/close` from Stockbiz.
- Did not overwrite SSI adjusted OHLCV columns.
- Marked patched rows with `adjustment_factor_source = 'stockbiz_manual_vnx_zero_adjusted_patch'` and `adjustment_quality = 'verified'`.
- Verified `2018-04-17` VNX factor from Stockbiz: previous unadjusted close `4,200 VND`, cash dividend `3,500 VND`, single-event factor `0.1666666667`, yield `83.3333%`.

Remaining `VNX` factor issues are not corporate-action parse issues. They are zero-adjusted-price / impossible-positive-factor source limitations:

- `2017-04-17`: cash dividend 2,500 VND/share, previous adjusted close `0`.
- `2016-04-21`: cash dividend 1,900 VND/share, previous adjusted close `0`.

`VNX` price probe confirms DB source `ssi_charts_history` has adjusted prices rounded to zero in the old window. Stockbiz shows historical unadjusted prices exist while adjusted close can be `0.00` for VNX. Do not fabricate factors from zero adjusted prices. The current implementation keeps the final two events quarantined under `source_zero_adjusted_price_limit`, because Stockbiz unadjusted close around the previous date is `1,600 VND`, lower than the cash dividends of `2,500 VND` and `1,900 VND`.

## Daily Automation Status - 2026-06-07

CLAW now owns daily crawl/adjustment automation. TRADINGWEB remains the backend/frontend read layer.

Implemented in `C:\Users\phant\PycharmProjects\CLAW\VPS_CRAW_TOTAL` and synced to VPS:

- `market_daily` EOD OHLCV now resolves full-market equity universe from `equity_core.stock_profile.com_group_code`:
  - `VNINDEX` for HOSE.
  - `HNXIndex` for HNX.
  - `UpcomIndex` for UPCOM.
  - `ALL` includes all three groups.
- `/etc/systemd/system/market-daily-eod.service` now runs:

```text
/opt/claw/.venv/bin/python -m claw_crawl.pipelines.market_daily.jobs.crawl_eod_snapshot --phase primary --market ALL --require-market-gate
```

- Daily OHLCV base columns remain explicitly adjusted:
  - `open_price/high_price/low_price/close_price` = adjusted canonical price from SSI `charts_history`.
  - `unadjusted_*` and `adjustment_*` are derived/materialized fields.
- `apply_adjustments_to_price_history` now materializes identity rows when cumulative factor is `1.0`, using:
  - `adjustment_factor = 1`
  - `adjustment_factor_source = 'identity_adjustment'`
  - `adjustment_quality = 'verified'`
  - `adjustment_version = 'ssi_inferred_v1'`

New CLAW corporate-action adjustment lane:

```text
claw_crawl.pipelines.corporate_actions.jobs.update_daily_adjustments
```

Daily flow:

1. Crawl SSI corporate actions on a rolling window.
2. Resolve affected symbols from `tradingweb_events.corporate_action_normalized`.
3. Recompute factors and apply full-history adjustments only for affected symbols.
4. Apply identity adjustments for the current daily OHLCV rows.
5. Write run/items into `ingestion.runs` and `ingestion.run_items`.

Systemd automation installed:

- `corporate-actions-adjustment.timer`
- Scheduled at `10:25 UTC` (`17:25 Asia/Ho_Chi_Minh`), after `market-daily-eod.timer` at `10:00 UTC`.
- `Persistent=false` by design to avoid immediate catch-up execution when editing/reloading/restarting timers.
- Timer is active and waiting for Monday `2026-06-08 10:25 UTC`.
- Service was not started during installation; small manual smoke used `SSI,FPT` only.

Smoke result:

- `update_daily_adjustments --session-date 2026-06-05 --symbols SSI,FPT --crawl-window-days 30 --require-market-gate`
- Status: `success`.
- Affected symbols: `FPT`.
- Commands succeeded:
  - corporate-action crawl.
  - FPT factor recompute.
  - FPT full-history adjustment apply.
  - SSI/FPT identity apply for `2026-06-05`.
- DB sample confirmed:
  - `FPT 2026-06-05`: `adjustment_factor = 1`, `adjustment_factor_source = identity_adjustment`.
  - `SSI 2026-06-05`: `adjustment_factor = 1`, `adjustment_factor_source = identity_adjustment`.

## Final Recommendation

Proceed with the architecture above.

The plan is ready to implement when Phase 0 confirms the writer/migrator role and target DSN. The first code task should be the local dry-run parser/factor pilot, not the migration, because the parser and grouped-event formula are the highest-risk parts of the work.
