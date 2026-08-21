#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_backfill

export TZ=Asia/Ho_Chi_Minh
FROM_DATE="${FROM_DATE:-2000-01-01}"
TO_DATE="${TO_DATE:-$(date +%F)}"
BATCH_ID="${BATCH_ID:-$(date +%Y%m%d)-ssi-ca-once}"
SYMBOLS="${SYMBOLS:-all}"
CONCURRENCY="${CONCURRENCY:-3}"

args=(
  backend/scripts/run_ssi_backfill.py corporate-actions
  --symbols "${SYMBOLS}"
  --from "${FROM_DATE}"
  --to "${TO_DATE}"
  --batch-id "${BATCH_ID}"
  --confirm-production-write
  --concurrency "${CONCURRENCY}"
)

if [[ -n "${ALL_LIMIT:-}" ]]; then
  args+=(--all-limit "${ALL_LIMIT}")
fi

/opt/claw/.venv/bin/python "${args[@]}"
