#!/usr/bin/env bash
set -euo pipefail

source /opt/claw/vietcap/intraday/.env

psql "$POSTGRES_DSN" -v ON_ERROR_STOP=1 <<'SQL'
UPDATE ingestion.runs
SET status = 'failed',
    completed_at = now(),
    stop_reason = 'pre_fix_smoke_permission_failure',
    error_summary = 'Smoke run crashed before DSN split fix; superseded by successful run_id=70.',
    metadata = metadata || '{"superseded_by_run_id": 70}'::jsonb
WHERE run_id = 69
  AND status = 'running'
  AND lane = 'corporate_actions';
SQL
