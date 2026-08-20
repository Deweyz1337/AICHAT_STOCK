#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_smoke/backend
../.venv/bin/python manage.py runserver 127.0.0.1:18000 --noreload > /home/ubuntu/tradingweb_smoke/runserver.log 2>&1 &
pid=$!
cleanup() {
  kill "$pid" >/dev/null 2>&1 || true
}
trap cleanup EXIT

for _ in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS --max-time 2 http://127.0.0.1:18000/api/v1/core/health/ >/dev/null; then
    break
  fi
  sleep 1
done

urls=(
  "http://127.0.0.1:18000/api/v1/companies/SSI/daily-candles/?limit=5"
  "http://127.0.0.1:18000/api/v1/companies/SSI/daily-candles/?limit=5&price=unadjusted&include_adjustment_meta=1&allow_partial=1"
  "http://127.0.0.1:18000/api/v1/companies/SSI/events/?limit=5"
  "http://127.0.0.1:18000/api/v1/companies/SSI/dividends/?limit=5"
  "http://127.0.0.1:18000/api/v1/companies/SSI/adjustments/status/"
)

for url in "${urls[@]}"; do
  echo "## ${url}"
  curl -fsS --max-time 15 "$url"
  echo
done
