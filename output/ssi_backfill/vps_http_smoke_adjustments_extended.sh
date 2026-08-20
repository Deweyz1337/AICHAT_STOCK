#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_smoke/backend

port="${PORT:-18000}"
log_file="/home/ubuntu/tradingweb_smoke/runserver_adjustment_smoke.log"
../.venv/bin/python manage.py runserver "127.0.0.1:${port}" --noreload > "${log_file}" 2>&1 &
pid=$!
cleanup() {
  kill "$pid" >/dev/null 2>&1 || true
}
trap cleanup EXIT

for _ in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS --max-time 2 "http://127.0.0.1:${port}/api/v1/core/health/" >/dev/null; then
    break
  fi
  sleep 1
done

symbols=(SSI VNX KDH TDM FPT AAA)

for symbol in "${symbols[@]}"; do
  echo "## ${symbol} default candles"
  curl -fsS --max-time 15 "http://127.0.0.1:${port}/api/v1/companies/${symbol}/daily-candles/?limit=5"
  echo

  echo "## ${symbol} unadjusted candles"
  curl -fsS --max-time 15 "http://127.0.0.1:${port}/api/v1/companies/${symbol}/daily-candles/?limit=5&price=unadjusted&include_adjustment_meta=1&allow_partial=1"
  echo

  echo "## ${symbol} events"
  curl -fsS --max-time 15 "http://127.0.0.1:${port}/api/v1/companies/${symbol}/events/?limit=5"
  echo

  echo "## ${symbol} dividends"
  curl -fsS --max-time 15 "http://127.0.0.1:${port}/api/v1/companies/${symbol}/dividends/?limit=5"
  echo

  echo "## ${symbol} adjustment status"
  curl -fsS --max-time 15 "http://127.0.0.1:${port}/api/v1/companies/${symbol}/adjustments/status/"
  echo
done
