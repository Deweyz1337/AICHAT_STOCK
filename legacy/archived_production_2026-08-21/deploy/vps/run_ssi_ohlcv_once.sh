#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_backfill

export TZ=Asia/Ho_Chi_Minh
FROM_DATE="${FROM_DATE:-2000-01-01}"
TO_DATE="${TO_DATE:-$(date +%F)}"
BATCH_ID="${BATCH_ID:-$(date +%Y%m%d)-ssi-ohlcv-once}"
SYMBOLS="${SYMBOLS:-all}"
CONCURRENCY="${CONCURRENCY:-5}"
WAVE_DELAY="${WAVE_DELAY:-0.5}"
ERROR_COOLDOWN="${ERROR_COOLDOWN:-60}"

args=(
  backend/scripts/run_ssi_backfill.py ohlcv
  --symbols "${SYMBOLS}"
  --from "${FROM_DATE}"
  --to "${TO_DATE}"
  --batch-id "${BATCH_ID}"
  --confirm-production-write
  --concurrency "${CONCURRENCY}"
  --wave-delay "${WAVE_DELAY}"
  --error-cooldown "${ERROR_COOLDOWN}"
)

if [[ -n "${ALL_LIMIT:-}" ]]; then
  args+=(--all-limit "${ALL_LIMIT}")
fi

/opt/claw/.venv/bin/python "${args[@]}"
