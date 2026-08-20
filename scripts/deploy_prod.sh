#!/usr/bin/env bash
set -euo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env.prod}"

if [[ ! -f "$ENV_FILE" ]]; then
    echo "Missing $ENV_FILE. Copy from .env.prod.example and fill secrets first."
    exit 1
fi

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

required_vars=(
    SECRET_KEY
    ALLOWED_HOSTS
    CORS_ALLOWED_ORIGINS
    CSRF_TRUSTED_ORIGINS
    ADMIN_SLUG
    POSTGRES_DB
    POSTGRES_USER
    POSTGRES_PASSWORD
)

for var_name in "${required_vars[@]}"; do
    if ! var_value="$(read_env_var "$var_name")"; then
        echo "Missing value for $var_name in $ENV_FILE"
        exit 1
    fi

    if [[ -z "$var_value" || "$var_value" == replace-* ]]; then
        echo "Missing or placeholder value for $var_name in $ENV_FILE"
        exit 1
    fi
done

echo "[1/5] Build and start services"
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --build

echo "[2/5] Run database migrations"
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec backend python manage.py migrate --noinput

echo "[3/5] Validate Django deployment config"
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec backend python manage.py check --deploy

echo "[4/5] Show service status"
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps

echo "[5/5] Health checks"
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec backend \
    curl -fsSL "http://127.0.0.1:8000/api/v1/core/health/" >/dev/null && echo "API health check passed"
