#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_backfill

/opt/claw/.venv/bin/python backend/scripts/run_ssi_backfill.py factors \
  --symbols SSI \
  --from 2024-09-23 \
  --to 2024-09-23 \
  --confirm-production-write \
  --formula-version ssi_inferred_v1
