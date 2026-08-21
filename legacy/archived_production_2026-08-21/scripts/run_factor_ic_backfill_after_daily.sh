#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR="${APP_DIR:-/opt/tradingweb/backend}"
VENV_PY="${VENV_PY:-/opt/tradingweb/.venv/bin/python}"
BACKEND_ENV="${BACKEND_ENV:-/etc/tradingweb/backend.env}"
CLAW_ENV="${CLAW_ENV:-/opt/claw/vietcap/intraday/.env}"
LOG_DIR="${LOG_DIR:-/opt/tradingweb/logs}"
LOCK_FILE="${LOCK_FILE:-/tmp/factor_ic_backfill_after_daily.lock}"

WAIT_UNTIL_UTC="${WAIT_UNTIL_UTC:-11:10}"
POLL_SECONDS="${POLL_SECONDS:-120}"
TIMEOUT_HOURS="${TIMEOUT_HOURS:-8}"
MAX_FAILURES="${MAX_FAILURES:-1}"

START_NOHUP=0
DRY_RUN=0
NO_WAIT=0

usage() {
  cat <<'USAGE'
Usage:
  run_factor_ic_backfill_after_daily.sh [options]

Options:
  --start-nohup              Start this script in background with nohup.
  --wait-until-utc HH:MM     Earliest UTC time to start checks/backfill. Default: 11:10.
  --poll-seconds N           Poll interval while waiting. Default: 120.
  --timeout-hours N          Maximum wait time before aborting. Default: 8.
  --max-failures N           Allowed failed prerequisite services. Default: 1.
  --no-wait                  Skip waiting for time/process gates.
  --dry-run                  Run compute_factor_ic without --write-db.
  -h, --help                 Show this help.

Environment overrides:
  APP_DIR, VENV_PY, BACKEND_ENV, CLAW_ENV, LOG_DIR, LOCK_FILE
USAGE
}

log() {
  printf '[%s] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*"
}

die() {
  log "ERROR: $*"
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --start-nohup)
      START_NOHUP=1
      shift
      ;;
    --wait-until-utc)
      WAIT_UNTIL_UTC="${2:?missing HH:MM for --wait-until-utc}"
      shift 2
      ;;
    --poll-seconds)
      POLL_SECONDS="${2:?missing seconds for --poll-seconds}"
      shift 2
      ;;
    --timeout-hours)
      TIMEOUT_HOURS="${2:?missing hours for --timeout-hours}"
      shift 2
      ;;
    --max-failures)
      MAX_FAILURES="${2:?missing count for --max-failures}"
      shift 2
      ;;
    --no-wait)
      NO_WAIT=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "Unknown option: $1"
      ;;
  esac
done

mkdir -p "$LOG_DIR"

if [[ "$START_NOHUP" -eq 1 ]]; then
  nohup_log="$LOG_DIR/factor_ic_backfill_waiter_$(date -u '+%Y%m%d_%H%M%S').log"
  args=()
  [[ "$DRY_RUN" -eq 1 ]] && args+=(--dry-run)
  [[ "$NO_WAIT" -eq 1 ]] && args+=(--no-wait)
  args+=(--wait-until-utc "$WAIT_UNTIL_UTC")
  args+=(--poll-seconds "$POLL_SECONDS")
  args+=(--timeout-hours "$TIMEOUT_HOURS")
  args+=(--max-failures "$MAX_FAILURES")
  nohup "$0" "${args[@]}" > "$nohup_log" 2>&1 &
  pid=$!
  log "Started background waiter pid=$pid log=$nohup_log"
  exit 0
fi

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  die "Another factor IC backfill waiter is already running ($LOCK_FILE)"
fi

deadline_epoch=$(( $(date -u +%s) + TIMEOUT_HOURS * 3600 ))

wait_until_utc_time() {
  [[ "$NO_WAIT" -eq 1 ]] && return 0
  [[ "$WAIT_UNTIL_UTC" =~ ^[0-2][0-9]:[0-5][0-9]$ ]] || die "Invalid --wait-until-utc: $WAIT_UNTIL_UTC"

  local today target_epoch now_epoch
  today="$(date -u '+%Y-%m-%d')"
  target_epoch="$(date -u -d "$today $WAIT_UNTIL_UTC:00" +%s)"
  now_epoch="$(date -u +%s)"

  if (( now_epoch < target_epoch )); then
    log "Sleeping until $today ${WAIT_UNTIL_UTC}:00 UTC before prerequisite checks"
    while (( $(date -u +%s) < target_epoch )); do
      if (( $(date -u +%s) > deadline_epoch )); then
        die "Timed out while waiting for UTC start time"
      fi
      sleep "$POLL_SECONDS"
    done
  else
    log "UTC start time already passed: $today ${WAIT_UNTIL_UTC}:00"
  fi
}

service_state() {
  local service="$1"
  systemctl show "$service" -p ActiveState -p SubState -p Result --value 2>/dev/null | paste -sd ' ' -
}

failed_prereq_count() {
  local failures=0 service state result
  for service in \
    corporate-actions-adjustment.service \
    market-daily-eod.service \
    ic-prereference-close.service \
    factor-ic-daily.service
  do
    state="$(systemctl show "$service" -p ActiveState --value 2>/dev/null || true)"
    result="$(systemctl show "$service" -p Result --value 2>/dev/null || true)"
    if [[ "$state" == "failed" || "$result" == "failed" ]]; then
      log "Prerequisite service failed: $service state=$(service_state "$service")"
      failures=$((failures + 1))
    fi
  done
  printf '%s\n' "$failures"
}

has_running_prereq_processes() {
  pgrep -af 'run_intraday_cycle|market_daily|corporate-actions|run_ssi_backfill.py corporate-actions|update_ic_prereference_close|compute_factor_ic.*--mode daily|compute_factor_ic.*--mode backfill' \
    | grep -v -F "$$" \
    | grep -v -F "run_factor_ic_backfill_after_daily.sh" \
    || true
}

wait_for_prerequisites() {
  [[ "$NO_WAIT" -eq 1 ]] && return 0

  while true; do
    local failures running
    failures="$(failed_prereq_count)"
    if (( failures > MAX_FAILURES )); then
      die "Too many failed prerequisite services: $failures > $MAX_FAILURES"
    fi

    running="$(has_running_prereq_processes)"
    if [[ -z "$running" ]]; then
      log "No prerequisite crawl/CA/IC processes are running"
      return 0
    fi

    log "Waiting for prerequisite processes to finish:"
    printf '%s\n' "$running"

    if (( $(date -u +%s) > deadline_epoch )); then
      die "Timed out while waiting for prerequisite processes"
    fi
    sleep "$POLL_SECONDS"
  done
}

run_backfill() {
  [[ -d "$APP_DIR" ]] || die "APP_DIR does not exist: $APP_DIR"
  [[ -x "$VENV_PY" ]] || die "Python not executable: $VENV_PY"
  [[ -r "$BACKEND_ENV" ]] || die "Cannot read backend env: $BACKEND_ENV"
  [[ -r "$CLAW_ENV" ]] || die "Cannot read CLAW env: $CLAW_ENV"

  cd "$APP_DIR"
  set -a
  # shellcheck disable=SC1090
  source "$BACKEND_ENV"
  # shellcheck disable=SC1090
  source "$CLAW_ENV"
  set +a

  local run_log mode_args
  run_log="$LOG_DIR/factor_ic_backfill_$(date -u '+%Y%m%d_%H%M%S').log"
  mode_args=(manage.py compute_factor_ic --mode backfill)
  if [[ "$DRY_RUN" -eq 0 ]]; then
    mode_args+=(--write-db)
  fi

  log "Starting factor IC backfill; log=$run_log"
  log "Command: $VENV_PY ${mode_args[*]}"
  nohup "$VENV_PY" "${mode_args[@]}" > "$run_log" 2>&1 &
  local pid=$!
  log "Backfill started pid=$pid log=$run_log"
  log "Follow with: tail -f $run_log"
}

log "Factor IC backfill waiter started"
wait_until_utc_time
wait_for_prerequisites
run_backfill
