#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_backfill

/opt/claw/.venv/bin/python backend/scripts/run_ssi_backfill.py corporate-actions \
  --symbols SSI,TCB,MWG,FPT,HPG \
  --from 2018-01-01 \
  --to 2026-06-06 \
  --batch-id 20260606-ssi-ca-sample5 \
  --confirm-production-write \
  --concurrency 2
