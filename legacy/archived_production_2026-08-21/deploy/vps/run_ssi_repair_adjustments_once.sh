#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_backfill

export TZ=Asia/Ho_Chi_Minh
FROM_DATE="${FROM_DATE:-2000-01-01}"
TO_DATE="${TO_DATE:-$(date +%F)}"
BATCH_ID="${BATCH_ID:-$(date +%Y%m%d)-ssi-repair-adjustments-once}"
SYMBOLS="${SYMBOLS:-all}"
FORMULA_VERSION="${FORMULA_VERSION:-ssi_inferred_v1}"
ADAPTER_VERSION="${ADAPTER_VERSION:-ssi_ca_v1}"

args=(
  backend/scripts/run_ssi_backfill.py repair-adjustments
  --symbols "${SYMBOLS}"
  --from "${FROM_DATE}"
  --to "${TO_DATE}"
  --batch-id "${BATCH_ID}"
  --confirm-production-write
  --adapter-version "${ADAPTER_VERSION}"
  --formula-version "${FORMULA_VERSION}"
)

if [[ -n "${ALL_LIMIT:-}" ]]; then
  args+=(--all-limit "${ALL_LIMIT}")
fi

/opt/claw/.venv/bin/python "${args[@]}"
