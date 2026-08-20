#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_backfill

export TZ=Asia/Ho_Chi_Minh

FROM_DATE="${FROM_DATE:-2000-01-01}"
TO_DATE="${TO_DATE:-$(date +%F)}"
SYMBOLS="${SYMBOLS:-all}"
CA_CONCURRENCY="${CA_CONCURRENCY:-3}"
OHLCV_CONCURRENCY="${OHLCV_CONCURRENCY:-5}"
RUN_ID="${RUN_ID:-$(date +%Y%m%d_%H%M%S)}"
BATCH_PREFIX="${BATCH_PREFIX:-${RUN_ID}-full-market}"
OUTPUT_DIR="${OUTPUT_DIR:-/home/ubuntu/tradingweb_backfill/output}"
LOG_FILE="${LOG_FILE:-${OUTPUT_DIR}/ssi_full_market_once_${RUN_ID}.log}"

mkdir -p "${OUTPUT_DIR}"
exec > >(tee -a "${LOG_FILE}") 2>&1

echo "[$(date -Is)] SSI full-market one-time backfill started"
echo "run_id=${RUN_ID}"
echo "from=${FROM_DATE}"
echo "to=${TO_DATE}"
echo "symbols=${SYMBOLS}"
echo "ca_concurrency=${CA_CONCURRENCY}"
echo "ohlcv_concurrency=${OHLCV_CONCURRENCY}"
echo "batch_prefix=${BATCH_PREFIX}"
echo "log_file=${LOG_FILE}"

extra_env=()
if [[ -n "${ALL_LIMIT:-}" ]]; then
  extra_env+=(ALL_LIMIT="${ALL_LIMIT}")
fi

run_step() {
  local name="$1"
  shift
  echo
  echo "[$(date -Is)] START ${name}"
  "$@"
  echo "[$(date -Is)] DONE ${name}"
}

run_step "corporate-actions" env \
  FROM_DATE="${FROM_DATE}" \
  TO_DATE="${TO_DATE}" \
  SYMBOLS="${SYMBOLS}" \
  CONCURRENCY="${CA_CONCURRENCY}" \
  BATCH_ID="${BATCH_PREFIX}-ca" \
  "${extra_env[@]}" \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_corporate_actions_once.sh

run_step "ohlcv-history" env \
  FROM_DATE="${FROM_DATE}" \
  TO_DATE="${TO_DATE}" \
  SYMBOLS="${SYMBOLS}" \
  CONCURRENCY="${OHLCV_CONCURRENCY}" \
  BATCH_ID="${BATCH_PREFIX}-ohlcv" \
  "${extra_env[@]}" \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_ohlcv_once.sh

run_step "compute-adjustment-factors" env \
  FROM_DATE="${FROM_DATE}" \
  TO_DATE="${TO_DATE}" \
  SYMBOLS="${SYMBOLS}" \
  "${extra_env[@]}" \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_factors_once.sh

run_step "apply-adjustments" env \
  FROM_DATE="${FROM_DATE}" \
  TO_DATE="${TO_DATE}" \
  SYMBOLS="${SYMBOLS}" \
  "${extra_env[@]}" \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_apply_adjustments_once.sh

echo
echo "[$(date -Is)] SSI full-market one-time backfill finished"
