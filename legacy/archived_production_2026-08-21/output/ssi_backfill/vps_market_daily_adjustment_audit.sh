#!/usr/bin/env bash
set -euo pipefail

source /opt/claw/vietcap/intraday/.env

psql "$POSTGRES_DSN" -v ON_ERROR_STOP=1 <<'SQL'
\pset format aligned
\pset pager off

\echo '## latest market_daily.eod_crawl_log'
SELECT
  trading_date,
  crawl_phase,
  endpoint,
  status,
  symbols_total,
  symbols_success,
  symbols_failed,
  metadata
FROM market_daily.eod_crawl_log
ORDER BY id DESC
LIMIT 8;

\echo '## latest ingestion.runs market_daily'
SELECT
  run_id,
  trading_date,
  lane,
  job_name,
  phase,
  provider,
  endpoint,
  status,
  request_count,
  rows_written,
  stop_reason,
  metadata
FROM ingestion.runs
WHERE lane = 'market_daily'
ORDER BY run_id DESC
LIMIT 5;

\echo '## price_history adjustment columns'
SELECT
  column_name,
  data_type
FROM information_schema.columns
WHERE table_schema = 'market_daily'
  AND table_name = 'price_history'
  AND (
    column_name LIKE 'unadjusted_%'
    OR column_name LIKE 'adjustment_%'
    OR column_name IN ('open_price', 'high_price', 'low_price', 'close_price', 'source')
  )
ORDER BY ordinal_position;

\echo '## latest price rows materialization sample'
SELECT
  symbol,
  trading_date,
  source,
  open_price,
  close_price,
  unadjusted_close_price,
  adjustment_factor,
  adjustment_quality,
  adjustment_version
FROM market_daily.price_history
WHERE symbol IN ('SSI', 'FPT', 'VNX')
ORDER BY trading_date DESC, symbol
LIMIT 12;
SQL
