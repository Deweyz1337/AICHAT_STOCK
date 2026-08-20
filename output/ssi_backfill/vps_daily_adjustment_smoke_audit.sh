#!/usr/bin/env bash
set -euo pipefail

source /opt/claw/vietcap/intraday/.env

psql "$POSTGRES_DSN" -v ON_ERROR_STOP=1 <<'SQL'
\pset format aligned
\pset pager off

\echo '## latest corporate_actions runs'
SELECT
  run_id,
  trading_date,
  lane,
  job_name,
  phase,
  status,
  request_count,
  items_total,
  items_success,
  items_failed,
  stop_reason,
  metadata
FROM ingestion.runs
WHERE lane = 'corporate_actions'
ORDER BY run_id DESC
LIMIT 5;

\echo '## latest corporate_actions items'
SELECT
  item_id,
  run_id,
  trading_date,
  provider,
  endpoint,
  item_key,
  status,
  stop_reason,
  metadata
FROM ingestion.run_items
WHERE lane = 'corporate_actions'
ORDER BY item_id DESC
LIMIT 8;
SQL

psql "dbname=openclaw user=ubuntu" -v ON_ERROR_STOP=1 <<'SQL'
\pset format aligned
\pset pager off
\echo '## smoke price rows'
SELECT
  symbol,
  trading_date,
  close_price,
  unadjusted_close_price,
  adjustment_factor,
  adjustment_factor_source,
  adjustment_quality,
  adjustment_version
FROM market_daily.price_history
WHERE symbol IN ('SSI', 'FPT')
  AND trading_date = DATE '2026-06-05'
ORDER BY symbol;
SQL
