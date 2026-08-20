#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_backfill

export TZ=Asia/Ho_Chi_Minh
FROM_DATE="${FROM_DATE:-2000-01-01}"
TO_DATE="${TO_DATE:-$(date +%F)}"
SYMBOLS="${SYMBOLS:-all}"

args=(
  backend/scripts/run_ssi_backfill.py apply-adjustments
  --symbols "${SYMBOLS}"
  --from "${FROM_DATE}"
  --to "${TO_DATE}"
  --confirm-production-write
  --formula-version ssi_inferred_v1
)

if [[ -n "${ALL_LIMIT:-}" ]]; then
  args+=(--all-limit "${ALL_LIMIT}")
fi

/opt/claw/.venv/bin/python "${args[@]}"
