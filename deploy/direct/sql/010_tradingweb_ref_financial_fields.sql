BEGIN;

CREATE SCHEMA IF NOT EXISTS tradingweb_ref;

CREATE TABLE IF NOT EXISTS tradingweb_ref.translation_batches (
    id bigserial PRIMARY KEY,
    source_name text NOT NULL,
    source_hash text NOT NULL,
    field_count integer NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by text NOT NULL DEFAULT current_user,
    notes text NOT NULL DEFAULT '',
    UNIQUE (source_name, source_hash)
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.financial_field_translations (
    stmt_type text NOT NULL,
    field_code text NOT NULL,
    normalized_field_code text GENERATED ALWAYS AS (lower(btrim(field_code))) STORED,
    label_vi text NOT NULL,
    label_en text,
    label_zh_cn text,
    label_zh_tw text,
    verification_status text NOT NULL DEFAULT 'verified',
    source_batch_id bigint REFERENCES tradingweb_ref.translation_batches(id),
    is_active boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by text NOT NULL DEFAULT current_user,
    PRIMARY KEY (stmt_type, normalized_field_code),
    CHECK (stmt_type IN ('balance_sheet', 'income_statement', 'cash_flow', 'ratios')),
    CHECK (verification_status IN ('draft', 'verified', 'review_required', 'deprecated')),
    CHECK (btrim(label_vi) <> '')
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.financial_statement_layouts (
    stmt_type text NOT NULL,
    financial_schema text NOT NULL,
    field_code text NOT NULL,
    normalized_field_code text GENERATED ALWAYS AS (lower(btrim(field_code))) STORED,
    section text NOT NULL DEFAULT 'universal',
    display_order integer NOT NULL DEFAULT 9999,
    indent_level integer NOT NULL DEFAULT 0,
    is_total_row boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by text NOT NULL DEFAULT current_user,
    PRIMARY KEY (stmt_type, financial_schema, normalized_field_code),
    CHECK (stmt_type IN ('balance_sheet', 'income_statement', 'cash_flow', 'ratios')),
    CHECK (financial_schema IN ('corporate', 'banking', 'securities', 'insurance', 'all')),
    CHECK (indent_level >= 0)
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.financial_field_aliases (
    alias_code text PRIMARY KEY,
    target_field_code text NOT NULL,
    normalized_alias_code text GENERATED ALWAYS AS (lower(btrim(alias_code))) STORED,
    normalized_target_field_code text GENERATED ALWAYS AS (lower(btrim(target_field_code))) STORED,
    source_batch_id bigint REFERENCES tradingweb_ref.translation_batches(id),
    is_active boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by text NOT NULL DEFAULT current_user
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.company_i18n (
    ticker text PRIMARY KEY,
    name_vi text NOT NULL,
    name_en text,
    name_zh_cn text,
    name_zh_tw text,
    source_name text NOT NULL DEFAULT 'companies_i18n.csv',
    source_hash text,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (btrim(ticker) <> ''),
    CHECK (btrim(name_vi) <> '')
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.exchange_rates (
    base_currency text NOT NULL DEFAULT 'VND',
    currency text NOT NULL,
    provider_currency text NOT NULL,
    rate numeric(24, 12) NOT NULL,
    provider text NOT NULL DEFAULT 'exchangerate-api',
    observed_at timestamptz,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by text NOT NULL DEFAULT current_user,
    PRIMARY KEY (base_currency, currency),
    CHECK (btrim(base_currency) <> ''),
    CHECK (btrim(currency) <> ''),
    CHECK (btrim(provider_currency) <> ''),
    CHECK (rate > 0)
);

CREATE INDEX IF NOT EXISTS idx_financial_field_translations_active
    ON tradingweb_ref.financial_field_translations (normalized_field_code)
    WHERE is_active;

CREATE INDEX IF NOT EXISTS idx_financial_statement_layouts_active
    ON tradingweb_ref.financial_statement_layouts (normalized_field_code, financial_schema)
    WHERE is_active;

CREATE INDEX IF NOT EXISTS idx_company_i18n_active
    ON tradingweb_ref.company_i18n (ticker)
    WHERE is_active;

CREATE INDEX IF NOT EXISTS idx_exchange_rates_active
    ON tradingweb_ref.exchange_rates (base_currency, currency)
    WHERE is_active;

CREATE OR REPLACE VIEW tradingweb_ref.financial_field_catalog_enriched AS
SELECT
    c.stmt_type,
    c.field_code,
    lower(btrim(c.field_code)) AS normalized_field_code,
    c.label AS catalog_label,
    c.label_status AS catalog_label_status,
    c.scope,
    c.prefix,
    c.inferred_stmt_type,
    c.is_key_field,
    c.row_count,
    c.symbol_count,
    c.period_count,
    c.year_min,
    c.year_max,
    c.latest_year,
    c.latest_period,
    c.latest_frequency,
    c.frequency_scope,
    c.sample_symbol,
    c.unit_note,
    c.source,
    c.updated_at AS catalog_updated_at,
    t.label_vi,
    t.label_en,
    t.label_zh_cn,
    t.label_zh_tw,
    t.verification_status,
    t.source_batch_id,
    t.updated_at AS translation_updated_at
FROM equity_core.fiintrade_field_catalog c
LEFT JOIN tradingweb_ref.financial_field_translations t
  ON t.stmt_type = c.stmt_type
 AND t.normalized_field_code = lower(btrim(c.field_code))
 AND t.is_active = true;

GRANT USAGE ON SCHEMA tradingweb_ref TO claw_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA tradingweb_ref TO claw_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA tradingweb_ref
    GRANT SELECT ON TABLES TO claw_readonly;

COMMIT;
