#!/usr/bin/env bash
set -euo pipefail

source /opt/claw/vietcap/intraday/.env

psql "$POSTGRES_DSN" -v ON_ERROR_STOP=1 <<'SQL'
\pset format aligned
\pset pager off

\echo '## equity_core.stock_profile columns'
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'equity_core'
  AND table_name = 'stock_profile'
ORDER BY ordinal_position;

\echo '## stock_profile market-like counts'
SELECT
  COALESCE(NULLIF(com_group_code, ''), '<blank>') AS com_group_code,
  COUNT(*) AS rows
FROM equity_core.stock_profile
GROUP BY 1
ORDER BY rows DESC, com_group_code
LIMIT 30;

\echo '## intraday universe market counts latest'
WITH latest AS (
  SELECT max(session_date) AS session_date
  FROM public.intraday_universe_snapshot
)
SELECT u.session_date, u.market, COUNT(*) AS rows
FROM public.intraday_universe_snapshot u
JOIN latest USING (session_date)
GROUP BY u.session_date, u.market
ORDER BY u.market;

\echo '## profile sample'
SELECT symbol, organ_code, com_group_code, exchange, status
FROM equity_core.stock_profile
ORDER BY symbol
LIMIT 20;
SQL
