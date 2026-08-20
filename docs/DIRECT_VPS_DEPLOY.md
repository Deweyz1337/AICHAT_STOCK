# Direct VPS Deploy — trading.panvnstock.com

This guide deploys TRADINGWEB to a direct VPS (no Docker). PostgreSQL is
installed directly on the VPS and listens on `127.0.0.1:5432`.

> **Domain**: `trading.panvnstock.com`
> **App directory**: `/opt/tradingweb`

Use the GitHub Actions workflow named **Deploy Direct VPS** (`deploy-prod.yml`)
for production deploys. The older **Deprecated Deploy VPS** workflow is kept only
to fail fast with guidance because the VPS app directory is **rsync-managed**,
not a live git checkout — do not expect `git pull` inside `/opt/tradingweb`.

Local development (Windows + SSH tunnel) is documented separately:
[`LOCAL_DEV_RUNBOOK.md`](./LOCAL_DEV_RUNBOOK.md).
Chat release trains, explicit-capability routing and the durable turn lifecycle
are summarized in
[`AI_CHAT_RUNTIME_ARCHITECTURE_AND_RUNBOOK.md`](./AI_TOOLS/refactor/AI_CHAT_RUNTIME_ARCHITECTURE_AND_RUNBOOK.md).

### Prefer Actions; use manual only when needed

| Path | When |
|---|---|
| **Deploy Direct VPS** (Actions) | Default — audited secrets, same rsync + `deploy_direct.sh` as below |
| **Manual rsync + script** | Actions hosted runners down, or emergency hotfix |
| **Deprecated Deploy VPS** | Never — intentionally fails |

If Actions fails with `The job was not acquired by Runner of type hosted` /
`Internal server error` + Correlation ID, that is a **GitHub infrastructure**
issue (job never starts). Re-run later or use the manual path in
[§11b](#11b-manual-deploy-from-your-laptop-actions-down).

---

## Target Layout

```text
/opt/tradingweb
├── backend/           # Django project
├── frontend/          # Vite + React source & dist/
├── deploy/direct/     # nginx conf, systemd service
├── scripts/           # deploy_direct.sh
└── .venv/             # Python virtualenv

/etc/tradingweb/backend.env  # Production environment (from .env.vps.example)
```

Runtime roles observed on the production host (verify before changing env):

| Role | Typical use |
|---|---|
| App DB user in `backend.env` | Often `tradingweb_writer` with `search_path` including `tradingweb_app` |
| CLAW market schemas | `market_daily`, `equity_core`, … (pre-existing, not created by deploy) |
| Django tables | Live under schema `tradingweb_app` when that is on the search path |

---

## 1. Server Packages

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y \
    python3.12 python3.12-venv python3-pip \
    nginx certbot python3-certbot-nginx \
    postgresql-client \
    git curl build-essential \
    redis-server
```

**Redis** is required by either Celery worker. `AI_WORKER_ENABLED=True` enables
the TradingAgents worker; `AI_CHAT_WORKER_ENABLED=True` enables the isolated
Chat v2 worker. When `AI_CHAT_V2_ASYNC_EXECUTION=True`, the chat worker must stay
enabled and Redis must be reachable. The deploy script rejects an async-chat
configuration without that worker and checks `redis-cli ping` before changing
services.

### Node.js 22 (via NodeSource)

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs
node --version   # Should be v22.x
npm --version
```

---

## 2. Project Directory

```bash
sudo mkdir -p /opt/tradingweb
sudo useradd --system --home /opt/tradingweb --shell /usr/sbin/nologin tradingweb || true
sudo chown -R tradingweb:www-data /opt/tradingweb
```

Clone the repository (first time):

```bash
sudo -u tradingweb git clone <TRADINGWEB_REPO_URL> /opt/tradingweb
```

Update an existing checkout:

```bash
cd /opt/tradingweb
sudo -u tradingweb git fetch origin
sudo -u tradingweb git checkout main
sudo -u tradingweb git pull --ff-only origin main
```

---

## 3. PostgreSQL — Connect to Existing CLAW DB

The TRADINGWEB application reads canonical stock data from the existing
CLAW database (`openclaw`). PostgreSQL is installed directly on the VPS
and no new database needs to be created — only connection credentials
need to match.

### Verify connection

```bash
set -a
. /etc/tradingweb/backend.env
set +a
psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
     -c "SELECT current_database(), current_user;"
```

### Create a read-only role (if needed)

Use the existing `claw_readonly` role for application reads. If that role needs
to be recreated or refreshed, grant it read access to the canonical schemas:

```sql
-- Run as the PostgreSQL superuser
CREATE ROLE claw_readonly WITH LOGIN PASSWORD '<strong-password>';
GRANT CONNECT ON DATABASE openclaw TO claw_readonly;
GRANT USAGE ON SCHEMA core_macro, equity_core, equity_ratios, market_daily, market_derivatives, public TO claw_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA core_macro, equity_core, equity_ratios, market_daily, market_derivatives TO claw_readonly;
GRANT SELECT ON public.intraday_feature_daily TO claw_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA core_macro, equity_core, equity_ratios, market_daily, market_derivatives
    GRANT SELECT ON TABLES TO claw_readonly;
```

### Back up before migrations

```bash
pg_dump -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" \
        -d "$POSTGRES_DB" -F c -f "/opt/tradingweb/backup_$(date +%F_%H%M).dump"
```

### Install the `pgvector` extension before R2 migrations

The R2 knowledge schema uses PostgreSQL full-text search and `pgvector`. Its
`0003_embedding_index` migration contains `VectorExtension()`, but the normal
application/migration role should not be given database-wide extension creation
privileges. Install the matching OS package for the server's PostgreSQL major
version, then create the extension once as a database owner or superuser **before**
running Django migrations:

```bash
# Package name may differ for the PostgreSQL version installed on the VPS.
sudo apt install -y postgresql-16-pgvector
sudo -u postgres psql -d openclaw -v ON_ERROR_STOP=1 \
  -c "CREATE EXTENSION IF NOT EXISTS vector;"

sudo -u postgres psql -d openclaw -Atc \
  "SELECT extname || ':' || extversion FROM pg_extension WHERE extname = 'vector';"
```

If the database is hosted elsewhere, ask its owner to run the same `CREATE
EXTENSION` statement. Do not grant `CREATE` or superuser privileges to the
runtime role merely to make the migration pass. CI already uses a pinned
`pgvector/pgvector` PostgreSQL image; production must provide the extension
independently.

### TRADINGWEB reference schema

Financial statement labels are stored in a small TRADINGWEB-owned reference
schema named `tradingweb_ref`. This schema does not duplicate large CLAW market
or statement data. It only stores field labels, language variants, aliases, and
display layout metadata used by the financial report API.

Runtime should keep using a read-only role such as `claw_readonly`. Bootstrap or
refresh of `tradingweb_ref` should be done with a separate database role that
can create the schema and write those reference tables.

Initial bootstrap:

```bash
cd /opt/tradingweb
PGPASSWORD='<migrator-password>' psql -v ON_ERROR_STOP=1 \
    -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" \
    -U '<tradingweb-ref-migrator>' -d "$POSTGRES_DB" \
    -f deploy/direct/sql/010_tradingweb_ref_financial_fields.sql
```

Then sync the seed data:

```bash
cd /opt/tradingweb/backend
POSTGRES_USER='<tradingweb-ref-migrator>' \
POSTGRES_PASSWORD='<migrator-password>' \
    /opt/tradingweb/.venv/bin/python manage.py sync_financial_field_registry

POSTGRES_USER='<tradingweb-ref-migrator>' \
POSTGRES_PASSWORD='<migrator-password>' \
    /opt/tradingweb/.venv/bin/python manage.py sync_company_i18n
```

> When `TRADINGWEB_REF_SYNC_ENABLED=True`, `deploy_direct.sh` runs **both**
> `sync_financial_field_registry` and `sync_company_i18n` using the migrator
> role, so you only need to run them by hand for the very first bootstrap.

The deploy script can also perform these two steps when explicitly enabled in
`/etc/tradingweb/backend.env`:

```text
TRADINGWEB_REF_SCHEMA_ENABLED=True
TRADINGWEB_REF_SYNC_ENABLED=True
TRADINGWEB_REF_MIGRATOR_USER=<tradingweb-ref-migrator>
TRADINGWEB_REF_MIGRATOR_PASSWORD=<migrator-password>
```

Keep both flags disabled for normal deploys unless the reference schema or seed
has intentionally changed.

### TRADINGWEB events schema (corporate actions + adjusted prices)

The company events endpoint and the adjusted/unadjusted price columns are served
from a TRADINGWEB-owned schema named `tradingweb_events`. These objects are **not**
created by Django migrations and are **not** handled by the `deploy_direct.sh`
script — they must be applied once by hand with a role that can create schemas,
add columns to `market_daily.price_history`, and create the `tradingweb_writer`
role.

Affected runtime paths:

| Endpoint | Depends on |
|---|---|
| `GET /api/v1/companies/<ticker>/events/` | `tradingweb_events.company_event_timeline`, `corporate_action_normalized`, `parse_issue` |
| `GET /api/v1/companies/<ticker>/daily-candles/` (adjusted prices) | `market_daily.price_history.unadjusted_*` + `adjustment_factor` columns, `tradingweb_events.price_adjustment_factor`, `cash_dividend_yield` |

If this schema is missing, those reads fail rather than degrade. Apply the SQL in
order with a superuser/owner role (the files are idempotent — safe to re-run):

```bash
cd /opt/tradingweb
for f in \
    deploy/direct/sql/020_tradingweb_events_corporate_actions.sql \
    deploy/direct/sql/021_tradingweb_events_writer_role.sql \
    deploy/direct/sql/022_tradingweb_backfill_price_and_timeline.sql \
    deploy/direct/sql/023_tradingweb_parse_issue_unique.sql \
    deploy/direct/sql/024_tradingweb_symbol_lookup_grant.sql ; do
  echo "=== applying $f ==="
  PGPASSWORD='<owner-password>' psql -v ON_ERROR_STOP=1 \
      -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" \
      -U '<schema-owner-role>' -d "$POSTGRES_DB" -f "$f"
done
```

What each file does:

- `020_…corporate_actions.sql` — creates the `tradingweb_events` schema and all
  tables, adds the `unadjusted_*` / `adjustment_*` columns to
  `market_daily.price_history`, and grants `SELECT` to `claw_readonly` (the
  runtime role).
- `021_…writer_role.sql` — creates the `tradingweb_writer` role (used by the SSI
  crawler / backfill commands) and grants it write access.
- `022`–`024` — add unique indexes and the cross-schema grants the writer role
  needs for backfill and symbol lookup.

The runtime role (`claw_readonly`) only needs `SELECT`, which `020` grants. The
`tradingweb_writer` role is only needed if you run the corporate-action crawl and
backfill commands (`crawl_ssi_corporate_actions`, `crawl_ssi_ohlcv`,
`compute_adjustment_factors`, `normalize_corporate_actions`) on this VPS.

---

## 4. Environment File

```bash
cd /opt/tradingweb
sudo mkdir -p /etc/tradingweb
sudo cp .env.vps.example /etc/tradingweb/backend.env
sudo nano /etc/tradingweb/backend.env      # or vim
```

Set real values for **all** required variables:

| Variable | Example |
|---|---|
Variables marked **(required)** are enforced by `deploy_direct.sh` — the script
aborts if they are missing or still hold a `replace-*` placeholder.

| Variable | Example |
|---|---|
| `SECRET_KEY` **(required)** | Output of `openssl rand -hex 32` |
| `DEBUG` | `False` |
| `ALLOWED_HOSTS` **(required)** | `trading.panvnstock.com,127.0.0.1,localhost` |
| `CORS_ALLOWED_ORIGINS` **(required)** | `https://trading.panvnstock.com` |
| `CSRF_TRUSTED_ORIGINS` **(required)** | `https://trading.panvnstock.com` |
| `ADMIN_SLUG` **(required)** | A secret slug for Django admin |
| `POSTGRES_DB` **(required)** | `openclaw` |
| `POSTGRES_USER` **(required)** | Runtime app role (e.g. `tradingweb_writer`); **keep the live value**, do not overwrite from example blindly |
| `POSTGRES_PASSWORD` **(required)** | Strong password for DB user |
| `POSTGRES_HOST` **(required)** | `127.0.0.1` |
| `POSTGRES_PORT` **(required)** | `5432` |
| `GUNICORN_WORKERS` **(required)** | `3` (or `2 × CPU + 1`) |
| `VITE_API_BASE_URL` | `/api/v1` |
| **Security** | |
| `SECURE_SSL_REDIRECT` | `True` (set `False` only while testing plain HTTP) |
| `USE_X_FORWARDED_HOST` | `True` |
| `SESSION_COOKIE_SECURE` | `True` |
| `CSRF_COOKIE_SECURE` | `True` |
| `SECURE_HSTS_SECONDS` | `31536000` |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | `True` |
| `SECURE_HSTS_PRELOAD` | `True` |
| `SECURE_CONTENT_TYPE_NOSNIFF` | `True` |
| `X_FRAME_OPTIONS` | `DENY` |
| **API crawl resistance** | |
| `API_SESSION_GATE_ENABLED` | `True` |
| `API_SESSION_COOKIE_AGE` | `3600` |
| `API_RATE_LIMIT_PER_MINUTE` | `120` |
| **`tradingweb_ref` schema sync** | |
| `TRADINGWEB_REF_SCHEMA_ENABLED` | `False` except controlled bootstrap |
| `TRADINGWEB_REF_SQL_PATH` | `deploy/direct/sql/010_tradingweb_ref_financial_fields.sql` |
| `TRADINGWEB_REF_SYNC_ENABLED` | `False` except controlled seed sync |
| `TRADINGWEB_REF_MIGRATOR_USER` | Optional write role for `tradingweb_ref` sync |
| `TRADINGWEB_REF_MIGRATOR_PASSWORD` | Password for the write role above |
| **AI analysis** | |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` |
| `CELERY_BROKER_URL` | `redis://127.0.0.1:6379/0` |
| `CELERY_RESULT_BACKEND` | `redis://127.0.0.1:6379/0` |
| `AI_CELERY_QUEUE` | `aiagents` (must match Celery unit `--queues=`) |
| `AI_CHAT_CELERY_QUEUE` | `ai_chat` (dedicated Chat v2 queue; do not merge with `aiagents`) |
| `AI_CHAT_CELERY_CONCURRENCY` | `2` initially; tune from measured DB/CPU/provider capacity |
| `AI_WORKER_ENABLED` | Enables the separate TradingAgents worker |
| `AI_CHAT_WORKER_ENABLED` | Must be `True` when Chat v2 asynchronous execution is enabled |
| `TRADINGAGENTS_PACKAGE_PATH` | `/opt/tradingweb/backend/vendor/tradingagents` |
| `AI_RESULTS_DIR` | `/var/lib/tradingweb/aiagents` |
| `AI_LLM_PROVIDER` | `openai_compatible` for custom `/v1` servers |
| `AI_LLM_BACKEND_URL` | OpenAI-compatible base URL ending in `/v1`. Project Tailscale example: `https://nick-claw1.tail69eb28.ts.net:8443/v1` (VPS must reach it; use localhost/private URL if proxy is on-box) |
| `OPENAI_COMPATIBLE_API_KEY` | Secret API key when the endpoint requires authentication (`OPENAI_COMPATIBLE_API_KEY` env is what TradingAgents reads for this provider) |
| `AI_FREE_MODEL_*` / `AI_PREMIUM_*` | Model ids/names seeded by `seed_ai_model_profiles` |
| `AI_QUICK_THINK_LLM` | Fallback low-latency model id |
| `AI_DEEP_THINK_LLM` | Fallback higher-quality model id |
| `ANYSEARCH_ENABLED` / `ANYSEARCH_API_KEY` | Optional supplemental news |
| **AI Chat v2** | |
| `AI_CHAT_V2_ENABLED` | Keep `False` until the ASGI, worker, Nginx and cohort gates pass |
| `AI_CHAT_V2_ASYNC_EXECUTION` | `True` in production: `POST` persists/queues; Celery executes; SSE only replays durable events |
| `AI_CHAT_V2_SSE_MAX_SEC` | Maximum duration of one SSE connection; clients reconnect using `Last-Event-ID` |
| `AI_CHAT_R2_ALLOWED_PLANS` | Comma-separated allowlist, normally `premium,enterprise,internal` |
| `UVICORN_CHAT_WORKERS` | Dedicated ASGI process count, initially `2` |
| `UVICORN_CHAT_LIMIT_CONCURRENCY` | Per-process admission ceiling, initially `100` |
| `UVICORN_CHAT_BACKLOG` | Uvicorn socket backlog, initially `256` |
| **Optional integrations** | |
| `EXCHANGERATE_API_KEY` | Key for FX rate fetches (`manage.py fetch_rates`) |
| `RESEND_API_KEY` | Resend key for transactional email |
| `RESEND_FROM_EMAIL` | `noreply@trading.panvnstock.com` |
| `OIDC_GOOGLE_CLIENT_ID` | Google OAuth client id (if Google login is enabled) |
| `OIDC_GOOGLE_CLIENT_SECRET` | Google OAuth client secret |
| `OIDC_GOOGLE_REDIRECT_URI` | `https://trading.panvnstock.com/api/v1/auth/oidc/google/callback/` |

> The full set of optional integration and OIDC variables lives in
> [`.env.vps.example`](../.env.vps.example). Leave the Resend/OIDC blocks at their
> placeholder values if those features are not used in this deployment.
>
> **API keys you must obtain from providers** (not generated by deploy):
> `OPENAI_COMPATIBLE_API_KEY` (or provider-specific OpenAI/Anthropic keys if used),
> `RESEND_API_KEY`, `EXCHANGERATE_API_KEY`, Google OIDC client id/secret,
> optional `ANYSEARCH_API_KEY`. GitHub Actions secrets only need SSH deploy keys
> (`VPS_HOST`, `VPS_PORT`, `VPS_USER`, `VPS_SSH_KEY`, `VPS_KNOWN_HOSTS`) — app
> secrets stay in `/etc/tradingweb/backend.env` on the VPS.


Generate a secret key:

```bash
openssl rand -hex 32
```

---

## 5. Python Virtualenv

```bash
cd /opt/tradingweb
sudo -u tradingweb python3.12 -m venv .venv
sudo -u tradingweb .venv/bin/pip install --upgrade pip
sudo -u tradingweb .venv/bin/pip install -r backend/requirements.txt
```

Verify Django can start:

```bash
cd /opt/tradingweb/backend
sudo -u tradingweb /opt/tradingweb/.venv/bin/python manage.py check
```

---

## 6. Frontend Build

```bash
cd /opt/tradingweb/frontend
sudo -u tradingweb npm ci --no-audit --no-fund
sudo -u tradingweb VITE_API_BASE_URL=/api/v1 npm run build
```

The production build is output to `frontend/dist/`.

---

## 7. Install Systemd Services (main API + Chat v2)

Production uses separate failure and capacity domains:

| Unit | Bind/queue | Responsibility |
|---|---|---|
| `tradingweb-backend` | `127.0.0.1:8000` | Main Django WSGI REST/session API |
| `tradingweb-chat` | `127.0.0.1:8001` | Uvicorn ASGI endpoints and replayable SSE for `/api/v2/ai/chat/` |
| `tradingweb-celery-chat` | queue `ai_chat` | Execute durable Chat v2 turns |
| `tradingweb-celery-ai` | queue `aiagents` | TradingAgents analysis; not part of the Chat v2 serving path |

Nginx routes `^~ /api/v2/ai/chat/` to `:8001` with buffering disabled.
`AI_CHAT_V2_ASYNC_EXECUTION=True` describes how a turn is transported and
executed; it does **not** mean every turn is an R4 deep-research request. R1 and
R2 capabilities can still execute as bounded jobs on the `ai_chat` worker.

Ensure `/etc/tradingweb/backend.env` includes:

```env
GUNICORN_WORKERS=3
UVICORN_CHAT_WORKERS=2
UVICORN_CHAT_LIMIT_CONCURRENCY=100
UVICORN_CHAT_BACKLOG=256

AI_CHAT_CELERY_QUEUE=ai_chat
AI_CHAT_CELERY_CONCURRENCY=2
AI_CHAT_WORKER_ENABLED=True
AI_CHAT_V2_ASYNC_EXECUTION=true

# Keep false until all units, Nginx routing and cohort gates are verified.
AI_CHAT_V2_ENABLED=false
```

Install the units manually only on first bootstrap. Normal deployments do this
through `scripts/deploy_direct.sh`:

```bash
sudo cp /opt/tradingweb/deploy/direct/tradingweb-backend.service \
        /etc/systemd/system/tradingweb-backend.service
sudo cp /opt/tradingweb/deploy/direct/tradingweb-chat.service \
        /etc/systemd/system/tradingweb-chat.service
sudo cp /opt/tradingweb/deploy/direct/tradingweb-celery-chat.service \
        /etc/systemd/system/tradingweb-celery-chat.service
sudo systemctl daemon-reload
sudo systemctl enable --now \
  tradingweb-backend tradingweb-chat tradingweb-celery-chat
sudo systemctl status \
  tradingweb-backend tradingweb-chat tradingweb-celery-chat
```

The deploy script checks the main API at
`http://127.0.0.1:8000/api/v1/core/health/`, the isolated ASGI process at
`http://127.0.0.1:8001/health/`, and the Nginx Chat route. Check each journal
separately:

```bash
journalctl -u tradingweb-backend --no-pager -n 50
journalctl -u tradingweb-chat --no-pager -n 50
journalctl -u tradingweb-celery-chat --no-pager -n 50
```

Enable Chat v2 only after the three processes and non-buffering SSE have passed
staging/dogfood:

```bash
# in /etc/tradingweb/backend.env
AI_CHAT_V2_ENABLED=true
sudo systemctl restart \
  tradingweb-backend tradingweb-chat tradingweb-celery-chat
```

Fast product rollback: set `AI_CHAT_V2_ENABLED=false` and restart the same three
units. Do not delete chat tables or event/usage/evidence ledgers; queued/running
turns must first be drained or reconciled. TradingAgents analysis remains
independent.

---

## 8. Initial Nginx Configuration

```bash
# Install the config
sudo cp /opt/tradingweb/deploy/direct/nginx.tradingweb.conf \
        /etc/nginx/sites-available/tradingweb.conf
sudo ln -sf /etc/nginx/sites-available/tradingweb.conf \
            /etc/nginx/sites-enabled/tradingweb.conf

# Remove default site if present
sudo rm -f /etc/nginx/sites-enabled/default

# Test and reload
sudo nginx -t
sudo systemctl reload nginx
```

This initial config listens on plain HTTP so `nginx -t` can pass before
LetsEncrypt certificate files exist. Certbot will install the HTTPS server block
in the next step.

---

## 9. Temporary DNS for SSL

Before running certbot, `trading.panvnstock.com` must resolve to this VPS.

Recommended first-time sequence:

1. In Nhan Hoa DNS, create a temporary direct record:

```text
Type: A
Host: trading
Value: <VPS_PUBLIC_IP>
TTL: 300
```

2. Wait until DNS resolves:

```bash
dig +short trading.panvnstock.com
```

3. Run certbot in the next step.

After the VPS is serving HTTPS correctly, add `trading.panvnstock.com` as an
EdgeOne acceleration domain with the VPS as HTTPS origin. EdgeOne will issue a
CNAME target. Replace the temporary DNS `A` record with:

```text
Type: CNAME
Host: trading
Value: <EDGEONE_CNAME_TARGET>
TTL: 300
```

Do not keep both `A` and `CNAME` records for `trading`.

---

## 10. SSL Setup with Certbot

Use the **webroot** authenticator, not `--nginx`. The bundled
[`nginx.tradingweb.conf`](../deploy/direct/nginx.tradingweb.conf) already serves
`/.well-known/acme-challenge/` from `/var/www/certbot`. That `location` block
takes precedence over the temporary server block the `--nginx` plugin injects,
so `--nginx` issues the first certificate but every later `certbot renew` fails
with a `404` on the challenge URL. Matching certbot to the existing webroot keeps
issuance and renewal on the same path.

```bash
sudo mkdir -p /var/www/certbot
sudo certbot certonly --webroot -w /var/www/certbot \
    -d trading.panvnstock.com \
    --non-interactive \
    --agree-tos \
    -m admin@panvnstock.com
```

`certonly` obtains the certificate without rewriting the nginx config, so the
HTTPS server block and HTTP→HTTPS redirect must be present in
`nginx.tradingweb.conf` (they already are). After issuing, reload nginx:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

> If a certificate was first issued with `--nginx` (older runbook), fix the
> renewal config so future renewals use webroot: in
> `/etc/letsencrypt/renewal/trading.panvnstock.com.conf` set
> `authenticator = webroot` and add `webroot_path = /var/www/certbot,` plus a
> `[[webroot_map]]` entry mapping the domain to `/var/www/certbot`. Confirm with
> `sudo certbot renew --dry-run`.

If you also want `www.trading.panvnstock.com`, create a separate DNS record for
that host first, then add `-d www.trading.panvnstock.com` to the certbot command
and add the host to `ALLOWED_HOSTS`, CORS, CSRF, and `server_name`.

Verify auto-renewal:

```bash
sudo certbot renew --dry-run
```

---

## 11. Run the Deploy Script

### 11a. GitHub Actions (preferred)

1. Ensure CI is green on `main` (or the commit you deploy).
2. Repo → Actions → **Deploy Direct VPS** → Run workflow.
3. Environment secrets: `VPS_HOST`, `VPS_PORT`, `VPS_USER`, `VPS_SSH_KEY`,
   `VPS_KNOWN_HOSTS`.
4. Workflow rsyncs the checkout to `/tmp/tradingweb-release/` then into
   `/opt/tradingweb/`, then runs `scripts/deploy_direct.sh` as root.

### 11b. Manual deploy from your laptop (Actions down)

Same net effect as Actions. Requires SSH to the VPS and a clean local clone.

**Pre-flight on VPS**

```bash
# Redis is mandatory for each enabled Celery worker.
sudo systemctl enable --now redis-server
redis-cli ping   # PONG

# A web-only deploy may disable both worker flags, but async Chat v2 must also
# be disabled in that mode. Edit backend.env carefully; prefer nano if unsure.
#   AI_WORKER_ENABLED=False
#   AI_CHAT_WORKER_ENABLED=False
#   AI_CHAT_V2_ASYNC_EXECUTION=False

# Optional DB backup before migrate
sudo -u postgres pg_dump -d openclaw -F c -f /tmp/openclaw_$(date +%F_%H%M).dump
```

**From laptop (WSL / Linux with rsync)** — mirror `deploy-prod.yml`:

```bash
# from repo root
rsync -az --delete \
  --exclude '.git/' \
  --exclude '.venv/' \
  --exclude '.worktrees/' \
  --exclude 'backend/media/' \
  --exclude 'backend/staticfiles/' \
  --exclude 'frontend/dist/' \
  --exclude 'frontend/node_modules/' \
  -e "ssh -o IdentitiesOnly=yes" \
  ./ ubuntu@23.142.84.61:/tmp/tradingweb-release/

ssh ubuntu@23.142.84.61 'sudo mkdir -p /opt/tradingweb && \
  sudo rsync -az --delete \
    --exclude ".venv/" \
    --exclude "backend/media/" \
    --exclude "backend/staticfiles/" \
    --exclude "frontend/dist/" \
    --exclude "frontend/node_modules/" \
    /tmp/tradingweb-release/ /opt/tradingweb/ && \
  sudo chown -R ubuntu:www-data /opt/tradingweb && \
  cd /opt/tradingweb && \
  sudo env APP_DIR=/opt/tradingweb ENV_FILE=/etc/tradingweb/backend.env \
    SERVICE_NAME=tradingweb-backend RUN_AS_ROOT=1 \
    bash scripts/deploy_direct.sh'
```

**Windows without rsync:** create a tarball, `scp` to the VPS, extract under
`/tmp/tradingweb-release/`, then the same `sudo rsync` + `deploy_direct.sh`
block as above. See also the checklist in the local runbook for tooling notes.

### 11c. Script already on the VPS (code already synced)

```bash
cd /opt/tradingweb
chmod +x scripts/deploy_direct.sh   # optional; bash works without +x
sudo env APP_DIR=/opt/tradingweb ENV_FILE=/etc/tradingweb/backend.env \
     SERVICE_NAME=tradingweb-backend RUN_AS_ROOT=1 \
     bash scripts/deploy_direct.sh
```

The script performs:

1. Creates / updates Python virtualenv
2. Installs backend dependencies (`pip install -r requirements.txt`)
3. Installs vendored TradingAgents (`pip install -e backend/vendor/tradingagents`)
4. Installs and builds frontend (`npm ci && npm run build`)
5. Runs Django migrations (`manage.py migrate --noinput`) with backup reminder
6. Seeds selectable AI model profiles (`manage.py seed_ai_model_profiles`)
7. Optionally applies and syncs `tradingweb_ref` when explicitly enabled
8. Collects static files (`manage.py collectstatic --noinput`)
9. Ensures `/var/lib/tradingweb/aiagents` exists for AI results
10. Runs `manage.py check --deploy`
11. Installs/restarts `tradingweb-backend` and the dedicated `tradingweb-chat` ASGI unit
12. When enabled, installs/restarts the independent `tradingweb-celery-ai` and `tradingweb-celery-chat` workers
13. Tests/reloads Nginx and checks the main health endpoint, ASGI `/health/`, and the Nginx Chat v2 route

### 11d. Common deploy failures

| Failure | Cause | Mitigation |
|---|---|---|
| `redis-cli is not installed` / Redis not reachable | One or both Celery workers enabled, Redis missing | Install/start `redis-server`; only disable workers when their dependent features are also disabled |
| `AI_CHAT_V2_ASYNC_EXECUTION=True requires AI_CHAT_WORKER_ENABLED=True` | Async transport enabled without its executor | Set `AI_CHAT_WORKER_ENABLED=True`; use synchronous mode only for controlled local/test runs |
| Migration fails at `VectorExtension` / type `vector` missing | `pgvector` package or extension not installed, or migrator lacks privilege | Install the version-matched package and run `CREATE EXTENSION IF NOT EXISTS vector` as DB owner before migrating |
| Turns remain `admitted`/`queued` after broker outage | DB commit succeeded but Celery publication or worker availability failed | Restore Redis/worker, then run the bounded `requeue_chat_turns` recovery command below |
| `Missing or placeholder value for …` | `replace-*` still in `backend.env` | Fill real values |
| `pip install -e …/tradingagents` fails | Incomplete tree / missing build tools | Ensure vendor path in rsync; install `build-essential` |
| Migrations fail on empty DB `market_daily` | Expected only on fresh empty Postgres | Production CLAW DB already has `market_daily`; CI uses stub-safe migration |
| Code/DB skew (migrations applied, `aiagents/` missing on disk) | Partial migrate without full rsync/restart | Full rsync + `deploy_direct.sh` so code matches `django_migrations` |
| Actions: runner not acquired | GitHub hosted runner outage | Wait / re-run; or §11b manual |

### 11e. Recover stranded Chat v2 turns

A Chat turn is committed to PostgreSQL before its Celery message is published.
If the web process or broker fails in that window, the durable row can remain
`admitted` or `queued`. After Redis and `tradingweb-celery-chat` are healthy,
preview the backlog and republish a bounded batch:

```bash
cd /opt/tradingweb/backend
set -a
. /etc/tradingweb/backend.env
set +a

/opt/tradingweb/.venv/bin/python manage.py shell -c \
  "from ai_chat.models import ChatTurn; print(list(ChatTurn.objects.filter(status__in=['admitted','queued']).values_list('id','status','updated_at')[:20]))"

/opt/tradingweb/.venv/bin/python manage.py requeue_chat_turns \
  --age-seconds 30 --limit 100
```

The command republishes only old `admitted`/`queued` turns. Duplicate broker
messages are expected to be safe because the worker claims a turn with an
atomic state transition. Run another bounded batch if the backlog remains;
never rewrite statuses or delete ledger rows by hand. Confirm recovery with:

```bash
sudo systemctl status redis-server tradingweb-celery-chat
journalctl -u tradingweb-celery-chat --since "10 minutes ago" --no-pager
```

---

## 12. Health Scoring

Health scoring (the "Đánh giá sức khỏe" radar on the company page) is computed
**at request time** in [`backend/clawdata/health_scoring.py`](../backend/clawdata/health_scoring.py),
reading directly from the CLAW canonical tables (`equity_ratios.stock_ratios`,
`equity_core.stock_statements`, `tradingweb_events.cash_dividend_yield`). Results
are cached in Django for 6 hours.

There are **no SQL objects, no materialized views, and no `health_*` management
commands** to set up — earlier revisions of this guide referenced
`health_setup_sql` / `health_refresh_scores`, which do not exist. Nothing extra
is required at deploy time; the scoring is live as soon as the backend serves.

Scoring configuration (per-industry pillars, metrics, weights) lives in
[`data/health_calculating/scoring_profiles.json`](../data/health_calculating/scoring_profiles.json).
Changes there take effect after a backend restart (which `deploy_direct.sh`
already performs) or once the 6-hour cache expires.

---

## 13. CLAW Canonical Data

The TRADINGWEB frontend reads stock data from the CLAW canonical database
through the following key endpoints:

| Endpoint | Source Tables |
|---|---|
| `GET /api/v1/stocks/overview/` | `equity_core.stock_profile`, `equity_core.icb_industry`, `equity_ratios.stock_ratios`, `market_daily.*` |
| `GET /api/v1/statistics/intraday/` | `public.intraday_feature_daily` |
| `GET /api/v1/macro/heatmap/` | `core_macro.macro_summary_monthly` |
| `GET /api/v1/companies/<ticker>/` | `equity_core.stock_profile` |
| `GET /api/v1/companies/<ticker>/daily-candles/` | `market_daily.price_history` (incl. `unadjusted_*` / `adjustment_factor` columns), `tradingweb_events.price_adjustment_factor`, `tradingweb_events.cash_dividend_yield` |
| `GET /api/v1/companies/<ticker>/events/` | `tradingweb_events.company_event_timeline`, `corporate_action_normalized`, `parse_issue` |
| `GET /api/v1/financials/reports/?ticker=<T>&type=<T>` | `equity_core.stock_statements`, `equity_core.fiintrade_field_catalog`, `equity_ratios.stock_ratios` |

Financial report labels are resolved from `tradingweb_ref.financial_field_translations`
when that schema is available. If the reference schema is not reachable, the
backend falls back to `backend/clawdata/verified_field_registry.json` and then
to the raw CLAW catalog labels or field codes.

The overview endpoint enforces a hard `limit <= 100` and only accepts a
small ordering whitelist to prevent full-table dumps (anti-crawl posture).

When `API_SESSION_GATE_ENABLED=True`, browser clients must first hit
`GET /api/v1/core/health/` to receive a session cookie. The frontend API
client handles this automatically when it receives `api_session_required`.

---

## 14. Smoke Tests

After deployment, run these checks to verify everything works.

### Backend API (direct to gunicorn)

```bash
# Health check
curl -fsSL -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/api/v1/core/health/

# Dedicated Chat v2 ASGI liveness and database readiness
curl -fsSL -H "X-Forwarded-Proto: https" http://127.0.0.1:8001/health/
curl -fsSL -H "X-Forwarded-Proto: https" http://127.0.0.1:8001/ready/

# Stock overview
curl -fsSL -H "X-Forwarded-Proto: https" "http://127.0.0.1:8000/api/v1/stocks/overview/?limit=5"

# Intraday statistics
curl -fsSL -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/api/v1/statistics/intraday/

# Macro heatmap
curl -fsSL -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/api/v1/macro/heatmap/

# Company daily candles
curl -fsSL -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/api/v1/companies/VNM/daily-candles/

# Company events (requires the tradingweb_events schema — see section 3)
curl -fsSL -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/api/v1/companies/VNM/events/

# Financial reports
curl -fsSL -H "X-Forwarded-Proto: https" "http://127.0.0.1:8000/api/v1/financials/reports/?ticker=VNM&type=CDKT"
```

### Through nginx (HTTPS)

```bash
# Check nginx is serving (HTTP → HTTPS redirect)
curl -I http://trading.panvnstock.com/

# API through nginx
curl -fsSL https://trading.panvnstock.com/api/v1/core/health/
curl -fsSL "https://trading.panvnstock.com/api/v1/stocks/overview/?limit=5"
curl -fsSL https://trading.panvnstock.com/api/v1/statistics/intraday/
curl -fsSL https://trading.panvnstock.com/api/v1/macro/heatmap/
curl -fsSL https://trading.panvnstock.com/api/v1/companies/VNM/daily-candles/
curl -fsSL "https://trading.panvnstock.com/api/v1/financials/reports/?ticker=VNM&type=CDKT"

# Chat route should reach the dedicated ASGI upstream and return the catalog.
curl -fsSL https://trading.panvnstock.com/api/v2/ai/chat/capabilities

# Frontend (should return HTML)
curl -fsSL https://trading.panvnstock.com/ | head -5
```

### Browser checks

Open a browser and verify:

- [ ] Homepage loads at `https://trading.panvnstock.com/`
- [ ] Screener page loads and displays stock data
- [ ] Intraday stats page loads
- [ ] Company detail page loads (e.g., `/companies/VNM`)
- [ ] Login / register pages render
- [ ] Admin panel opens at `https://trading.panvnstock.com/api/v1/<ADMIN_SLUG>/`
- [ ] Chat v2 capability catalog loads and a test turn reaches a terminal state
- [ ] Browser can reconnect to the same turn without duplicate transcript text
- [ ] SSL certificate is valid (padlock icon)

### Service status

```bash
# Backend service
sudo systemctl status tradingweb-backend

# Chat ASGI and execution worker
sudo systemctl status tradingweb-chat tradingweb-celery-chat

# Nginx
sudo systemctl status nginx

# Recent backend logs
journalctl -u tradingweb-backend --no-pager -n 20

# Recent Chat transport/execution logs
journalctl -u tradingweb-chat --no-pager -n 50
journalctl -u tradingweb-celery-chat --no-pager -n 50

# Nginx error log
sudo tail -20 /var/log/nginx/error.log
```

---

## Troubleshooting

### Backend won't start

```bash
# Check service logs
journalctl -u tradingweb-backend --no-pager -n 100

# Try running gunicorn manually
cd /opt/tradingweb/backend
sudo -u tradingweb /opt/tradingweb/.venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:8000
```

### 502 Bad Gateway from nginx

1. Check gunicorn is running: `systemctl status tradingweb-backend`
2. Verify gunicorn is bound to `127.0.0.1:8000`: `ss -tlnp | grep 8000`
3. Check nginx error log: `sudo tail -50 /var/log/nginx/error.log`

For `/api/v2/ai/chat/*` specifically, check `tradingweb-chat`, verify Uvicorn is
bound to `127.0.0.1:8001`, and call `/health/` plus `/ready/` directly. The main
Gunicorn process can be healthy while only the Chat upstream is down.

### Chat turn is queued but never completes

```bash
set -a
. /etc/tradingweb/backend.env
set +a
redis-cli -u "$CELERY_BROKER_URL" ping
sudo systemctl status tradingweb-celery-chat
journalctl -u tradingweb-celery-chat --since "15 minutes ago" --no-pager
```

Verify the worker subscribes to the configured `AI_CHAT_CELERY_QUEUE` (normally
`ai_chat`) and not only to `aiagents`. Once the broker and worker recover, use
the bounded [`requeue_chat_turns`](#11e-recover-stranded-chat-v2-turns) command.
SSE clients should reconnect with their last event id; opening an SSE stream
does not execute a turn when `AI_CHAT_V2_ASYNC_EXECUTION=True`.

### Database connection errors

```bash
# Test with psql
set -a && . /etc/tradingweb/backend.env && set +a
psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT 1;"

# Check pg_hba.conf allows local connections
sudo cat /etc/postgresql/*/main/pg_hba.conf | grep -v '^#'
```

### Static files not loading (404)

```bash
# Re-collect
cd /opt/tradingweb/backend
sudo -u tradingweb /opt/tradingweb/.venv/bin/python manage.py collectstatic --noinput

# Verify directory exists and has content
ls -la /opt/tradingweb/backend/staticfiles/
ls -la /opt/tradingweb/frontend/dist/
```

### SSL certificate issues

```bash
# Check certificate status
sudo certbot certificates

# Force renewal
sudo certbot renew --force-renewal

# Verify nginx config
sudo nginx -t
```
