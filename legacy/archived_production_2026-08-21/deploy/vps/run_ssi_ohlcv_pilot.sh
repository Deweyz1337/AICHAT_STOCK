#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_backfill

/opt/claw/.venv/bin/python backend/scripts/run_ssi_backfill.py ohlcv \
  --symbols SSI \
  --from 2024-09-19 \
  --to 2024-09-25 \
  --batch-id 20260606-ssi-ohlcv-pilot \
  --confirm-production-write \
  --concurrency 1
