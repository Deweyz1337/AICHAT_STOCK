#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/tradingweb_smoke/backend
port="${PORT:-18001}"
../.venv/bin/python manage.py runserver "127.0.0.1:${port}" --noreload > /home/ubuntu/tradingweb_smoke/runserver_status_smoke.log 2>&1 &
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

for symbol in SSI VNX KDH TDM FPT AAA; do
  echo "## ${symbol}"
  curl -fsS --max-time 15 "http://127.0.0.1:${port}/api/v1/companies/${symbol}/adjustments/status/"
  echo
done
