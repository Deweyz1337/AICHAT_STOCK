#!/usr/bin/env bash
# deploy_direct.sh — Deploy TRADINGWEB on a direct VPS (no Docker).
# Usage:
#   sudo -E APP_DIR=/opt/tradingweb ENV_FILE=/etc/tradingweb/backend.env \
#          RUN_AS_ROOT=1 scripts/deploy_direct.sh
set -euo pipefail

# --------------- Configuration ---------------
APP_DIR="${APP_DIR:-/opt/tradingweb}"
ENV_FILE="${ENV_FILE:-/etc/tradingweb/backend.env}"
SERVICE_NAME="${SERVICE_NAME:-tradingweb-backend}"
# Dedicated ASGI chat serving process on 127.0.0.1:8001.
CHAT_SERVICE_NAME="${CHAT_SERVICE_NAME:-tradingweb-chat}"
AI_WORKER_ENABLED="${AI_WORKER_ENABLED:-1}"
AI_WORKER_SERVICE_NAME="${AI_WORKER_SERVICE_NAME:-tradingweb-celery-ai}"
AI_CHAT_WORKER_ENABLED="${AI_CHAT_WORKER_ENABLED:-1}"
AI_CHAT_WORKER_SERVICE_NAME="${AI_CHAT_WORKER_SERVICE_NAME:-tradingweb-celery-chat}"
SERVICE_USER="${SERVICE_USER:-tradingweb}"
SERVICE_GROUP="${SERVICE_GROUP:-www-data}"
PYTHON_BIN="${PYTHON_BIN:-python3.12}"
RUN_AS_ROOT="${RUN_AS_ROOT:-0}"
DOMAIN="${DOMAIN:-trading.panvnstock.com}"

cd "$APP_DIR"

# --------------- Pre-flight: env file ---------------
if [[ ! -f "$ENV_FILE" ]]; then
    echo "ERROR: Missing $ENV_FILE. Copy .env.vps.example to /etc/tradingweb/backend.env and fill real values."
    exit 1
fi

# --------------- Helper: read a variable from .env ---------------
read_env_var() {
    local key="$1"
    local line value

    line=$(grep -E "^[[:space:]]*(export[[:space:]]+)?${key}[[:space:]]*=" "$ENV_FILE" | tail -n 1 || true)
    if [[ -z "$line" ]]; then
        return 1
    fi

    value="${line#*=}"
    value="${value%$'\r'}"
    value="$(printf '%s' "$value" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')"

    if [[ ${#value} -ge 2 && "${value:0:1}" == '"' && "${value: -1}" == '"' ]]; then
        value="${value:1:${#value}-2}"
    elif [[ ${#value} -ge 2 && "${value:0:1}" == "'" && "${value: -1}" == "'" ]]; then
        value="${value:1:${#value}-2}"
    fi

    printf '%s' "$value"
}

is_true() {
    case "${1:-}" in
        1|true|True|TRUE|yes|Yes|YES|on|On|ON) return 0 ;;
        *) return 1 ;;
    esac
}

# --------------- Pre-flight: required variables ---------------
required_vars=(
    SECRET_KEY
    ALLOWED_HOSTS
    CORS_ALLOWED_ORIGINS
    CSRF_TRUSTED_ORIGINS
    ADMIN_SLUG
    POSTGRES_DB
    POSTGRES_USER
    POSTGRES_PASSWORD
    POSTGRES_HOST
    POSTGRES_PORT
    GUNICORN_WORKERS
    UVICORN_CHAT_WORKERS
    UVICORN_CHAT_LIMIT_CONCURRENCY
    UVICORN_CHAT_BACKLOG
    AI_CHAT_CELERY_QUEUE
    AI_CHAT_CELERY_CONCURRENCY
)

for var_name in "${required_vars[@]}"; do
    if ! var_value="$(read_env_var "$var_name")"; then
        # Soft-default new chat runtime settings once for older env files.
        case "$var_name" in
            UVICORN_CHAT_WORKERS) default_value=2 ;;
            UVICORN_CHAT_LIMIT_CONCURRENCY) default_value=100 ;;
            UVICORN_CHAT_BACKLOG) default_value=256 ;;
            AI_CHAT_CELERY_QUEUE) default_value=ai_chat ;;
            AI_CHAT_CELERY_CONCURRENCY) default_value=2 ;;
            *) default_value="" ;;
        esac
        if [[ -n "$default_value" ]]; then
            echo "$var_name=$default_value" >> "$ENV_FILE"
            echo "  → Appended $var_name=$default_value to $ENV_FILE (was missing)"
            continue
        fi
        echo "Missing value for $var_name in $ENV_FILE"
        exit 1
    fi

    if [[ -z "$var_value" || "$var_value" == replace-* ]]; then
        echo "Missing or placeholder value for $var_name in $ENV_FILE"
        exit 1
    fi
done

set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a

if is_true "${AI_CHAT_V2_ENABLED:-false}" && is_true "${AI_CHAT_V2_ASYNC_EXECUTION:-true}" && ! is_true "$AI_CHAT_WORKER_ENABLED"; then
    echo "ERROR: AI_CHAT_V2_ASYNC_EXECUTION=True requires AI_CHAT_WORKER_ENABLED=True."
    exit 1
fi

if is_true "$AI_WORKER_ENABLED" || is_true "$AI_CHAT_WORKER_ENABLED"; then
    if ! command -v redis-cli >/dev/null 2>&1; then
        echo "ERROR: A Celery worker is enabled but redis-cli is not installed. Install redis-server before deploying AI workloads."
        exit 1
    fi
    if ! redis-cli -u "${CELERY_BROKER_URL:-$REDIS_URL}" ping >/dev/null 2>&1; then
        echo "ERROR: A Celery worker is enabled but Redis is not reachable at ${CELERY_BROKER_URL:-$REDIS_URL}."
        echo "       Install/start redis-server or disable both AI_WORKER_ENABLED and AI_CHAT_WORKER_ENABLED."
        exit 1
    fi
    if is_true "$AI_CHAT_WORKER_ENABLED" && ! redis-cli -u "${AI_CHAT_REDIS_URL:-$REDIS_URL}" ping >/dev/null 2>&1; then
        echo "ERROR: Chat admission Redis is not reachable at ${AI_CHAT_REDIS_URL:-$REDIS_URL}."
        echo "       Configure AI_CHAT_REDIS_URL (recommended Redis DB 2) or restore that Redis database."
        exit 1
    fi
    if [[ "${AI_LLM_PROVIDER:-}" == "openai_compatible" && -n "${AI_LLM_BACKEND_URL:-}" && -z "${OPENAI_COMPATIBLE_API_KEY:-}" ]]; then
        echo "WARNING: AI_LLM_PROVIDER=openai_compatible and AI_LLM_BACKEND_URL is set, but OPENAI_COMPATIBLE_API_KEY is empty."
        echo "         This is OK only if the endpoint does not require authentication."
    fi
fi

echo "============================================="
echo " TRADINGWEB Direct VPS Deploy"
echo " Domain : $DOMAIN"
echo " App Dir: $APP_DIR"
echo "============================================="

# --------------- Step 1: Python virtualenv ---------------
echo ""
echo "[1/9] Create / update Python virtualenv"
if [[ ! -x "$APP_DIR/.venv/bin/python" ]]; then
    "$PYTHON_BIN" -m venv "$APP_DIR/.venv"
    echo "  → Created new venv at $APP_DIR/.venv"
else
    echo "  → Existing venv found"
fi

# --------------- Step 2: Backend dependencies ---------------
echo ""
echo "[2/9] Install backend dependencies"
"$APP_DIR/.venv/bin/python" -m pip install --upgrade pip --quiet
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/backend/requirements.txt" --quiet
"$APP_DIR/.venv/bin/pip" install -e "$APP_DIR/backend/vendor/tradingagents" --quiet
echo "  → Backend dependencies installed"
echo "  -> Vendored TradingAgents installed"

# --------------- Step 3: Frontend build ---------------
echo ""
echo "[3/9] Install and build frontend"
cd "$APP_DIR/frontend"
npm ci --no-audit --no-fund
VITE_API_BASE_URL="$(read_env_var VITE_API_BASE_URL || printf '/api/v1')" npm run build
echo "  → Frontend build complete"

# --------------- Step 4: Django migrations ---------------
echo ""
echo "[4/9] Run backend migrations"
echo "  ⚠  REMINDER: Back up the database before running migrations in production!"
echo "     pg_dump -h \$POSTGRES_HOST -p \$POSTGRES_PORT -U \$POSTGRES_USER -d \$POSTGRES_DB -F c -f backup_\$(date +%F_%H%M).dump"
cd "$APP_DIR/backend"
"$APP_DIR/.venv/bin/python" manage.py migrate --noinput
"$APP_DIR/.venv/bin/python" manage.py seed_ai_model_profiles
echo "  -> AI model profiles seeded"
echo "  → Migrations applied"

schema_enabled="$(read_env_var TRADINGWEB_REF_SCHEMA_ENABLED || printf 'False')"
sync_enabled="$(read_env_var TRADINGWEB_REF_SYNC_ENABLED || printf 'False')"
if [[ "$schema_enabled" == "True" || "$schema_enabled" == "true" || "$sync_enabled" == "True" || "$sync_enabled" == "true" ]]; then
    ref_user="$(read_env_var TRADINGWEB_REF_MIGRATOR_USER || true)"
    ref_password="$(read_env_var TRADINGWEB_REF_MIGRATOR_PASSWORD || true)"
    original_postgres_user="${POSTGRES_USER:-}"
    original_postgres_password="${POSTGRES_PASSWORD:-}"

    if [[ -n "$ref_user" ]]; then
        export POSTGRES_USER="$ref_user"
    fi
    if [[ -n "$ref_password" ]]; then
        export POSTGRES_PASSWORD="$ref_password"
    fi
fi

if [[ "$schema_enabled" == "True" || "$schema_enabled" == "true" ]]; then
    echo "  → Apply tradingweb_ref schema"
    schema_sql_path="$(read_env_var TRADINGWEB_REF_SQL_PATH || printf 'deploy/direct/sql/010_tradingweb_ref_financial_fields.sql')"
    schema_sql_file="$APP_DIR/$schema_sql_path"
    if [[ ! -f "$schema_sql_file" ]]; then
        echo "ERROR: Missing tradingweb_ref SQL file: $schema_sql_file"
        exit 1
    fi
    PGPASSWORD="$(read_env_var TRADINGWEB_REF_MIGRATOR_PASSWORD || read_env_var POSTGRES_PASSWORD)" \
        psql -v ON_ERROR_STOP=1 \
        -h "$(read_env_var POSTGRES_HOST)" \
        -p "$(read_env_var POSTGRES_PORT)" \
        -U "$(read_env_var TRADINGWEB_REF_MIGRATOR_USER || read_env_var POSTGRES_USER)" \
        -d "$(read_env_var POSTGRES_DB)" \
        -f "$schema_sql_file"
fi

if [[ "$sync_enabled" == "True" || "$sync_enabled" == "true" ]]; then
    echo "  → Sync financial field registry"
    "$APP_DIR/.venv/bin/python" manage.py sync_financial_field_registry
    echo "  → Sync company i18n"
    "$APP_DIR/.venv/bin/python" manage.py sync_company_i18n
fi

if [[ "$schema_enabled" == "True" || "$schema_enabled" == "true" || "$sync_enabled" == "True" || "$sync_enabled" == "true" ]]; then
    if [[ -n "$original_postgres_user" ]]; then
        export POSTGRES_USER="$original_postgres_user"
    else
        unset POSTGRES_USER
    fi
    if [[ -n "$original_postgres_password" ]]; then
        export POSTGRES_PASSWORD="$original_postgres_password"
    else
        unset POSTGRES_PASSWORD
    fi
fi

# --------------- Step 5: Collect static files ---------------
echo ""
echo "[5/9] Collect static files"
"$APP_DIR/.venv/bin/python" manage.py collectstatic --noinput
mkdir -p "$APP_DIR/backend/media" "$APP_DIR/backend/staticfiles"
if [[ "$RUN_AS_ROOT" == "1" ]]; then
    chown -R "$SERVICE_USER:$SERVICE_GROUP" "$APP_DIR/backend/media" "$APP_DIR/backend/staticfiles"
    install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" /var/lib/tradingweb/aiagents
else
    sudo install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" /var/lib/tradingweb/aiagents
fi
echo "  → Static files collected"

# --------------- Step 6: Django deployment check ---------------
echo ""
echo "[6/9] Validate Django deployment config"
"$APP_DIR/.venv/bin/python" manage.py check --deploy
echo "  → Django deployment checks passed"

# --------------- Step 7: Restart backend + chat services ---------------
echo ""
echo "[7/9] Restart backend and chat services"
if [[ "$RUN_AS_ROOT" == "1" ]]; then
    # Main API workers (:8000)
    cp "$APP_DIR/deploy/direct/tradingweb-backend.service" "/etc/systemd/system/$SERVICE_NAME.service"
    # Chat SSE isolation (:8001) — Option A dual gunicorn (always install/restart)
    cp "$APP_DIR/deploy/direct/tradingweb-chat.service" "/etc/systemd/system/$CHAT_SERVICE_NAME.service"
    systemctl daemon-reload
    systemctl restart "$SERVICE_NAME"
    systemctl enable "$SERVICE_NAME"
    systemctl restart "$CHAT_SERVICE_NAME"
    systemctl enable "$CHAT_SERVICE_NAME"
else
    sudo cp "$APP_DIR/deploy/direct/tradingweb-backend.service" "/etc/systemd/system/$SERVICE_NAME.service"
    sudo cp "$APP_DIR/deploy/direct/tradingweb-chat.service" "/etc/systemd/system/$CHAT_SERVICE_NAME.service"
    sudo systemctl daemon-reload
    sudo systemctl restart "$SERVICE_NAME"
    sudo systemctl enable "$SERVICE_NAME"
    sudo systemctl restart "$CHAT_SERVICE_NAME"
    sudo systemctl enable "$CHAT_SERVICE_NAME"
fi
echo "  → $SERVICE_NAME restarted and enabled (127.0.0.1:8000)"
echo "  → $CHAT_SERVICE_NAME restarted and enabled (127.0.0.1:8001)"

if is_true "$AI_WORKER_ENABLED"; then
    echo "  -> Installing and restarting $AI_WORKER_SERVICE_NAME"
    if [[ "$RUN_AS_ROOT" == "1" ]]; then
        cp "$APP_DIR/deploy/direct/tradingweb-celery-ai.service" "/etc/systemd/system/$AI_WORKER_SERVICE_NAME.service"
        systemctl daemon-reload
        systemctl restart "$AI_WORKER_SERVICE_NAME"
        systemctl enable "$AI_WORKER_SERVICE_NAME"
    else
        sudo cp "$APP_DIR/deploy/direct/tradingweb-celery-ai.service" "/etc/systemd/system/$AI_WORKER_SERVICE_NAME.service"
        sudo systemctl daemon-reload
        sudo systemctl restart "$AI_WORKER_SERVICE_NAME"
        sudo systemctl enable "$AI_WORKER_SERVICE_NAME"
    fi
fi

if is_true "$AI_CHAT_WORKER_ENABLED"; then
    echo "  -> Installing and restarting $AI_CHAT_WORKER_SERVICE_NAME"
    if [[ "$RUN_AS_ROOT" == "1" ]]; then
        cp "$APP_DIR/deploy/direct/tradingweb-celery-chat.service" "/etc/systemd/system/$AI_CHAT_WORKER_SERVICE_NAME.service"
        systemctl daemon-reload
        systemctl restart "$AI_CHAT_WORKER_SERVICE_NAME"
        systemctl enable "$AI_CHAT_WORKER_SERVICE_NAME"
    else
        sudo cp "$APP_DIR/deploy/direct/tradingweb-celery-chat.service" "/etc/systemd/system/$AI_CHAT_WORKER_SERVICE_NAME.service"
        sudo systemctl daemon-reload
        sudo systemctl restart "$AI_CHAT_WORKER_SERVICE_NAME"
        sudo systemctl enable "$AI_CHAT_WORKER_SERVICE_NAME"
    fi
else
    # A disabled worker flag is an explicit kill switch.  Do not leave an old
    # unit consuming the queue after a web-only or rollback deploy.
    if [[ "$RUN_AS_ROOT" == "1" ]]; then
        systemctl stop "$AI_CHAT_WORKER_SERVICE_NAME" 2>/dev/null || true
        systemctl disable "$AI_CHAT_WORKER_SERVICE_NAME" 2>/dev/null || true
    else
        sudo systemctl stop "$AI_CHAT_WORKER_SERVICE_NAME" 2>/dev/null || true
        sudo systemctl disable "$AI_CHAT_WORKER_SERVICE_NAME" 2>/dev/null || true
    fi
    echo "  -> $AI_CHAT_WORKER_SERVICE_NAME stopped/disabled (AI_CHAT_WORKER_ENABLED is false)"
fi

# --------------- Step 8: Test and reload nginx ---------------
echo ""
echo "[8/9] Test and reload nginx"
if [[ "$RUN_AS_ROOT" == "1" ]]; then
    nginx -t
    systemctl reload nginx
else
    sudo nginx -t
    sudo systemctl reload nginx
fi
echo "  → Nginx config valid and reloaded"

# --------------- Step 9: Health check ---------------
echo ""
echo "[9/9] Health check"

# Wait a moment for gunicorn to be ready
sleep 2

HEALTH_URL="http://127.0.0.1:8000/api/v1/core/health/"
if curl -fsSL --max-time 10 -H "X-Forwarded-Proto: https" "$HEALTH_URL" > /dev/null 2>&1; then
    echo "  ✓ Backend health check passed ($HEALTH_URL)"
else
    echo "  ✗ Backend health check FAILED ($HEALTH_URL)"
    echo "    Check: journalctl -u $SERVICE_NAME --no-pager -n 50"
    exit 1
fi

# Chat workers (same Django app on :8001). Health proves bind is live for nginx chat upstream.
CHAT_HEALTH_URL="http://127.0.0.1:8001/health/"
if curl -fsSL --max-time 10 -H "X-Forwarded-Proto: https" "$CHAT_HEALTH_URL" > /dev/null 2>&1; then
    echo "  ✓ Chat workers health check passed ($CHAT_HEALTH_URL)"
else
    echo "  ✗ Chat workers health check FAILED ($CHAT_HEALTH_URL)"
    echo "    Check: journalctl -u $CHAT_SERVICE_NAME --no-pager -n 50"
    echo "    Ensure UVICORN_CHAT_WORKERS is set in $ENV_FILE and nginx routes /api/v2/ai/chat/ → :8001"
    exit 1
fi

# Readiness is dependency-aware (PostgreSQL, isolated Chat Redis and Celery
# broker). Keep liveness above for bind diagnostics, but fail the deploy on a
# non-ready Chat runtime whenever its endpoint is expected to serve traffic.
CHAT_READY_URL="http://127.0.0.1:8001/ready/"
if curl -fsSL --max-time 10 -H "X-Forwarded-Proto: https" "$CHAT_READY_URL" > /dev/null 2>&1; then
    echo "  ✓ Chat workers readiness check passed ($CHAT_READY_URL)"
else
    echo "  ✗ Chat workers readiness check FAILED ($CHAT_READY_URL)"
    echo "    Check PostgreSQL, AI_CHAT_REDIS_URL, CELERY_BROKER_URL and Chat worker logs."
    exit 1
fi

if is_true "${AI_CHAT_V2_ENABLED:-false}" && is_true "${AI_CHAT_V2_ASYNC_EXECUTION:-true}" && is_true "$AI_CHAT_WORKER_ENABLED"; then
    echo "  -> Verifying a responsive Chat Celery worker"
    if ! (cd "$APP_DIR/backend" && DJANGO_SETTINGS_MODULE=config.settings_chat \
        "$APP_DIR/.venv/bin/python" manage.py check_chat_runtime --require-worker >/dev/null); then
        echo "  ✗ Chat Celery worker probe failed"
        echo "    Ensure $AI_CHAT_WORKER_SERVICE_NAME is active and subscribed to $AI_CHAT_CELERY_QUEUE."
        exit 1
    fi
    echo "  ✓ Chat Celery worker probe passed"
fi

# Optional: chat path through local nginx (may 403 CHAT_DISABLED — still proves routing)
CHAT_PATH_CODE="$(curl -sS -o /dev/null -w "%{http_code}" --max-time 10 \
    -H "X-Forwarded-Proto: https" \
    "http://127.0.0.1/api/v2/ai/chat/capabilities" || true)"
if [[ "$CHAT_PATH_CODE" =~ ^(200|401|403)$ ]]; then
    echo "  ✓ Nginx chat path reachable (HTTP $CHAT_PATH_CODE on /api/v2/ai/chat/capabilities)"
else
    echo "  ⚠ Nginx chat path check inconclusive (HTTP ${CHAT_PATH_CODE:-none}) — verify location ^~ /api/v2/ai/chat/"
fi

# Optional: check nginx is serving the frontend
NGINX_URL="http://127.0.0.1/"
if curl -fsSL --max-time 10 -o /dev/null -w "%{http_code}" "$NGINX_URL" | grep -qE "^(200|301|302)$"; then
    echo "  ✓ Nginx serving frontend"
else
    echo "  ⚠ Nginx frontend check inconclusive (may need SSL setup)"
fi

echo ""
echo "============================================="
echo " Deploy complete!"
echo " Next steps:"
echo "   1. First deploy only: set up SSL with sudo certbot --nginx -d $DOMAIN"
echo "   2. Run smoke tests (see docs/DIRECT_VPS_DEPLOY.md)"
echo "   3. AI chat: keep AI_CHAT_V2_ENABLED=false until dogfood is approved;"
echo "      then set true in $ENV_FILE and restart $SERVICE_NAME + $CHAT_SERVICE_NAME + $AI_CHAT_WORKER_SERVICE_NAME"
echo "============================================="
