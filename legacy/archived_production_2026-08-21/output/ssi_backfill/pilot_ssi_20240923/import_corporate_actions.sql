BEGIN;

CREATE TEMP TABLE tmp_corporate_action_raw_jsonl (
    payload jsonb NOT NULL
);

CREATE TEMP TABLE tmp_corporate_action_normalized_jsonl (
    payload jsonb NOT NULL
);

CREATE TEMP TABLE tmp_corporate_action_raw_lines (
    payload text NOT NULL
);

CREATE TEMP TABLE tmp_corporate_action_normalized_lines (
    payload text NOT NULL
);

\copy tmp_corporate_action_raw_lines(payload) FROM '/tmp/tradingweb_corporate_action_raw.jsonl' WITH (FORMAT csv, DELIMITER E'\x1f', QUOTE E'\x1e', ESCAPE E'\x1e')
\copy tmp_corporate_action_normalized_lines(payload) FROM '/tmp/tradingweb_corporate_action_normalized.jsonl' WITH (FORMAT csv, DELIMITER E'\x1f', QUOTE E'\x1e', ESCAPE E'\x1e')

INSERT INTO tmp_corporate_action_raw_jsonl(payload)
SELECT rtrim(payload, E'\r')::jsonb
FROM tmp_corporate_action_raw_lines;

INSERT INTO tmp_corporate_action_normalized_jsonl(payload)
SELECT rtrim(payload, E'\r')::jsonb
FROM tmp_corporate_action_normalized_lines;

INSERT INTO tradingweb_events.corporate_action_raw (
    source,
    provider_event_id,
    provider_symbol,
    symbol,
    exchange,
    provider_event_code,
    event_list_code,
    event_name,
    event_title,
    public_date,
    issue_date,
    exright_date,
    record_date,
    value_text,
    ratio_text,
    raw_event_description,
    raw_payload,
    payload_hash,
    adapter_version
)
SELECT
    payload->>'source',
    NULLIF(payload->>'provider_event_id', ''),
    NULLIF(payload->>'provider_symbol', ''),
    payload->>'symbol',
    NULLIF(payload->>'exchange', ''),
    NULLIF(payload->>'provider_event_code', ''),
    NULLIF(payload->>'event_list_code', ''),
    NULLIF(payload->>'event_name', ''),
    NULLIF(payload->>'event_title', ''),
    NULLIF(payload->>'public_date', '')::date,
    NULLIF(payload->>'issue_date', '')::date,
    NULLIF(payload->>'exright_date', '')::date,
    NULLIF(payload->>'record_date', '')::date,
    NULLIF(payload->>'value_text', ''),
    NULLIF(payload->>'ratio_text', ''),
    NULLIF(payload->>'raw_event_description', ''),
    payload->'raw_payload',
    payload->>'payload_hash',
    payload->>'adapter_version'
FROM tmp_corporate_action_raw_jsonl
ON CONFLICT (source, symbol, payload_hash) DO UPDATE SET
    provider_event_id = EXCLUDED.provider_event_id,
    provider_symbol = EXCLUDED.provider_symbol,
    exchange = EXCLUDED.exchange,
    provider_event_code = EXCLUDED.provider_event_code,
    event_list_code = EXCLUDED.event_list_code,
    event_name = EXCLUDED.event_name,
    event_title = EXCLUDED.event_title,
    public_date = EXCLUDED.public_date,
    issue_date = EXCLUDED.issue_date,
    exright_date = EXCLUDED.exright_date,
    record_date = EXCLUDED.record_date,
    value_text = EXCLUDED.value_text,
    ratio_text = EXCLUDED.ratio_text,
    raw_event_description = EXCLUDED.raw_event_description,
    raw_payload = EXCLUDED.raw_payload,
    adapter_version = EXCLUDED.adapter_version;

INSERT INTO tradingweb_events.corporate_action_normalized (
    raw_id,
    canonical_event_key,
    symbol,
    action_type,
    event_code,
    event_name,
    event_title,
    exright_date,
    record_date,
    payment_or_issue_date,
    public_date,
    cash_amount_vnd,
    stock_ratio,
    rights_ratio,
    rights_issue_price_vnd,
    share_quantity,
    is_price_adjusting,
    is_timeline_event,
    source,
    source_priority,
    parser_version,
    parse_confidence,
    parse_status
)
SELECT
    raw.raw_id,
    norm.payload->>'canonical_event_key',
    norm.payload->>'symbol',
    norm.payload->>'action_type',
    NULLIF(norm.payload->>'event_code', ''),
    NULLIF(norm.payload->>'event_name', ''),
    NULLIF(norm.payload->>'event_title', ''),
    NULLIF(norm.payload->>'exright_date', '')::date,
    NULLIF(norm.payload->>'record_date', '')::date,
    NULLIF(norm.payload->>'payment_or_issue_date', '')::date,
    NULLIF(norm.payload->>'public_date', '')::date,
    NULLIF(norm.payload->>'cash_amount_vnd', '')::numeric,
    NULLIF(norm.payload->>'stock_ratio', '')::numeric,
    NULLIF(norm.payload->>'rights_ratio', '')::numeric,
    NULLIF(norm.payload->>'rights_issue_price_vnd', '')::numeric,
    NULLIF(norm.payload->>'share_quantity', '')::numeric,
    (norm.payload->>'is_price_adjusting')::boolean,
    (norm.payload->>'is_timeline_event')::boolean,
    norm.payload->>'source',
    (norm.payload->>'source_priority')::integer,
    norm.payload->>'parser_version',
    NULLIF(norm.payload->>'parse_confidence', '')::numeric,
    norm.payload->>'parse_status'
FROM tmp_corporate_action_normalized_jsonl norm
JOIN tradingweb_events.corporate_action_raw raw
  ON raw.source = norm.payload->>'source'
 AND raw.symbol = norm.payload->>'symbol'
 AND raw.payload_hash = norm.payload->>'raw_payload_hash'
ON CONFLICT (source, raw_id, parser_version) DO UPDATE SET
    canonical_event_key = EXCLUDED.canonical_event_key,
    symbol = EXCLUDED.symbol,
    action_type = EXCLUDED.action_type,
    event_code = EXCLUDED.event_code,
    event_name = EXCLUDED.event_name,
    event_title = EXCLUDED.event_title,
    exright_date = EXCLUDED.exright_date,
    record_date = EXCLUDED.record_date,
    payment_or_issue_date = EXCLUDED.payment_or_issue_date,
    public_date = EXCLUDED.public_date,
    cash_amount_vnd = EXCLUDED.cash_amount_vnd,
    stock_ratio = EXCLUDED.stock_ratio,
    rights_ratio = EXCLUDED.rights_ratio,
    rights_issue_price_vnd = EXCLUDED.rights_issue_price_vnd,
    share_quantity = EXCLUDED.share_quantity,
    is_price_adjusting = EXCLUDED.is_price_adjusting,
    is_timeline_event = EXCLUDED.is_timeline_event,
    source_priority = EXCLUDED.source_priority,
    parse_confidence = EXCLUDED.parse_confidence,
    parse_status = EXCLUDED.parse_status,
    updated_at = now();

COMMIT;
