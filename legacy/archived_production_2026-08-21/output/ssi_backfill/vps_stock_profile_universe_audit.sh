#!/usr/bin/env bash
set -euo pipefail

source /opt/claw/vietcap/intraday/.env

psql "$POSTGRES_DSN" -v ON_ERROR_STOP=1 <<'SQL'
\pset format aligned
\pset pager off

\echo '## stock_profile grouped by market/com_type/organ_type'
SELECT
  com_group_code,
  COALESCE(NULLIF(com_type, ''), '<blank>') AS com_type,
  COALESCE(NULLIF(organ_type_code, ''), '<blank>') AS organ_type_code,
  COUNT(*) AS rows
FROM equity_core.stock_profile
WHERE com_group_code IN ('VNINDEX', 'HNXIndex', 'UpcomIndex')
GROUP BY 1, 2, 3
ORDER BY 1, rows DESC;

\echo '## sample by market'
SELECT symbol, organ_code, com_group_code, com_type, organ_type_code, control_status
FROM equity_core.stock_profile
WHERE com_group_code IN ('VNINDEX', 'HNXIndex', 'UpcomIndex')
ORDER BY com_group_code, symbol
LIMIT 60;
SQL
