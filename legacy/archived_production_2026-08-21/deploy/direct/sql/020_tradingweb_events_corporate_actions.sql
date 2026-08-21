BEGIN;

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

CREATE SCHEMA IF NOT EXISTS tradingweb_events;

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
