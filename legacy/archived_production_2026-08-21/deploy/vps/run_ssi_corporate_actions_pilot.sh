#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_backfill

/opt/claw/.venv/bin/python backend/scripts/run_ssi_backfill.py corporate-actions \
  --symbols SSI \
  --from 2024-09-23 \
  --to 2024-09-23 \
  --batch-id 20260606-ssi-ca-pilot \
  --confirm-production-write \
  --concurrency 1
