#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_backfill

export TZ=Asia/Ho_Chi_Minh

FROM_DATE="${FROM_DATE:-2000-01-01}"
TO_DATE="${TO_DATE:-2026-06-06}"
SYMBOLS="${SYMBOLS:-all}"
OHLCV_CONCURRENCY="${OHLCV_CONCURRENCY:-2}"
OHLCV_WAVE_DELAY="${OHLCV_WAVE_DELAY:-1.0}"
OHLCV_ERROR_COOLDOWN="${OHLCV_ERROR_COOLDOWN:-90}"
OHLCV_BATCH_ID="${OHLCV_BATCH_ID:-20260606_204955-full-market-ohlcv}"
RUN_ID="${RUN_ID:-$(date +%Y%m%d_%H%M%S)}"
OUTPUT_DIR="${OUTPUT_DIR:-/home/ubuntu/tradingweb_backfill/output}"
LOG_FILE="${LOG_FILE:-${OUTPUT_DIR}/ssi_full_market_remaining_streaming_${RUN_ID}.log}"

mkdir -p "${OUTPUT_DIR}"
exec > >(tee -a "${LOG_FILE}") 2>&1

echo "[$(date -Is)] SSI full-market remaining streaming started"
echo "run_id=${RUN_ID}"
echo "from=${FROM_DATE}"
echo "to=${TO_DATE}"
echo "symbols=${SYMBOLS}"
echo "ohlcv_batch_id=${OHLCV_BATCH_ID}"
echo "ohlcv_concurrency=${OHLCV_CONCURRENCY}"
echo "ohlcv_wave_delay=${OHLCV_WAVE_DELAY}"
echo "ohlcv_error_cooldown=${OHLCV_ERROR_COOLDOWN}"
echo "log_file=${LOG_FILE}"

echo
echo "[$(date -Is)] START ohlcv-history streaming"
env \
  FROM_DATE="${FROM_DATE}" \
  TO_DATE="${TO_DATE}" \
  SYMBOLS="${SYMBOLS}" \
  CONCURRENCY="${OHLCV_CONCURRENCY}" \
  WAVE_DELAY="${OHLCV_WAVE_DELAY}" \
  ERROR_COOLDOWN="${OHLCV_ERROR_COOLDOWN}" \
  BATCH_ID="${OHLCV_BATCH_ID}" \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_ohlcv_once.sh
echo "[$(date -Is)] DONE ohlcv-history streaming"

echo
echo "[$(date -Is)] START compute-adjustment-factors"
env \
  FROM_DATE="${FROM_DATE}" \
  TO_DATE="${TO_DATE}" \
  SYMBOLS="${SYMBOLS}" \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_factors_once.sh
echo "[$(date -Is)] DONE compute-adjustment-factors"

echo
echo "[$(date -Is)] START apply-adjustments"
env \
  FROM_DATE="${FROM_DATE}" \
  TO_DATE="${TO_DATE}" \
  SYMBOLS="${SYMBOLS}" \
  /home/ubuntu/tradingweb_backfill/bin/run_ssi_apply_adjustments_once.sh
echo "[$(date -Is)] DONE apply-adjustments"

echo
echo "[$(date -Is)] SSI full-market remaining streaming finished"
