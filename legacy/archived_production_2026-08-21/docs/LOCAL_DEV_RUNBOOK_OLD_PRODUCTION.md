# Local Dev Runbook

Run TRADINGWEB on Windows against the VPS `openclaw` database through an SSH
tunnel. Prefer this for day-to-day UI/API work; use production deploy only when
code is green and intentional.

**Related docs**

- Production deploy: [`DIRECT_VPS_DEPLOY.md`](./DIRECT_VPS_DEPLOY.md)
- Env templates: [`.env.example`](../.env.example) (local), [`.env.vps.example`](../.env.vps.example) (VPS)

---

## Architecture (local)

```text
Browser  →  Vite :5173  ──proxy /api,/media──►  Django :8000
                                                    │
                                         SSH tunnel :15432
                                                    │
                                         VPS Postgres :5432 (openclaw)
```

- Frontend Vite proxies `/api` and `/media` to `http://127.0.0.1:8000`
  (see `frontend/vite.config.ts`).
- Django loads env from **repo-root** `.env` via `python-dotenv`
  (`backend/config/settings.py` → `BASE_DIR.parent / '.env'`).
- Default local DB port in settings is **`15432`** when unset; keep `.env` in sync.

---

## Prerequisites

| Tool | Notes |
|---|---|
| Python 3.12+ | Use project `.venv` at repo root |
| Node.js 22+ / npm | Frontend |
| OpenSSH client | Windows OpenSSH is fine |
| SSH access to VPS | Host alias `nick-claw1` (or equivalent) |
| Repo-root `.env` | Copy from `.env.example` and fill real values |

### SSH config (`~/.ssh/config`)

```sshconfig
Host nick-claw1
    HostName 23.142.84.61
    User ubuntu
    IdentityFile ~/.ssh/id_ed25519
```

Test:

```powershell
ssh -o BatchMode=yes nick-claw1 "echo ok"
```

### First-time / after pulling AI deps

`backend/config/__init__.py` imports Celery at process start. **Even if you only
run the web app**, the venv must include Celery and the rest of requirements:

```powershell
cd <path-to-TRADINGWEB>

# create venv once
py -3.12 -m venv .venv

.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m pip install -e backend\vendor\tradingagents

cd frontend
npm.cmd ci
cd ..
```

If Django fails with `ModuleNotFoundError: No module named 'celery'`, re-run the
`pip install -r backend\requirements.txt` step.

---

## Local `.env` (minimum for web)

Copy `.env.example` → `.env` at **repo root**. Typical values for tunnel access:

```env
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1,testserver
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
CSRF_TRUSTED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
SECURE_SSL_REDIRECT=False

POSTGRES_DB=openclaw
POSTGRES_USER=claw_readonly
POSTGRES_PASSWORD=<real-password>
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=15432

REDIS_URL=redis://127.0.0.1:6379/0
```

Notes:

- Local usually uses **`claw_readonly`** for market reads. Writes/migrations that
  need app tables may require a write role (e.g. `tradingweb_writer`) and
  appropriate `search_path` — do that deliberately; do not point local at
  production write credentials casually.
- Redis is **optional** for market UI. Cache has `IGNORE_EXCEPTIONS=True`.
  Redis **is** required to run Celery AI workers locally.
- Keep `TRADINGAGENTS_PACKAGE_PATH` / `AI_RESULTS_DIR` as absolute paths under
  **this** machine’s clone if you enable AI.

---

## Quick Start (web only — 3 terminals)

Open three PowerShell terminals from the repo root.

### Terminal 1 — database tunnel

Bind explicitly to IPv4 (more reliable on Windows than bare `15432:...`):

```powershell
ssh -N -L 127.0.0.1:15432:127.0.0.1:5432 -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 nick-claw1
```

Leave this window open. If it exits, Django will hang or fail on DB connect.

Quick tunnel check:

```powershell
Test-NetConnection 127.0.0.1 -Port 15432
```

### Terminal 2 — Django

```powershell
cd <path-to-TRADINGWEB>
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000
```

#### Optional: dual process for AI chat (mirrors prod Option A)

Production isolates chat SSE on a second gunicorn bind (`127.0.0.1:8001`,
`tradingweb-chat.service`) so long streams do not starve main API workers.
Locally you usually keep **one** `runserver` on `:8000` (Option B) with
`AI_CHAT_ENABLED=true` in repo-root `.env`.

To exercise path-split locally without nginx, see **AI Chat dual-process
dogfood** below.

**Do not** set `AI_CHAT_ENABLED=true` in prod/staging env until dual gunicorn +
nginx non-buffering are deployed (see `deploy/direct/tradingweb-chat.service`).

### Terminal 3 — Vite

```powershell
cd <path-to-TRADINGWEB>\frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

Open:

```text
http://127.0.0.1:5173/
```

---

## AI Chat dual-process dogfood

Local path-split that mirrors production Option A (main API + dedicated chat
process) **without nginx**. Windows-friendly: two `runserver` processes + Vite
proxy rewrite.

### Enable chat (local only)

In **repo-root** `.env` (copy from `.env.example`; do not commit secrets):

```env
AI_CHAT_ENABLED=true
# REDIS_URL=redis://127.0.0.1:6379/0   # default; required for chat inflight

# Manager+specialists Agents SDK runtime (optional local dogfood).
# Default remains legacy until multi-agent canary gates pass.
# AI_CHAT_ORCHESTRATOR_MODE=legacy   # legacy | agents | canary
# AI_CHAT_AGENT_CANARY_PERCENT=0
# AI_CHAT_AGENT_FALLBACK_LEGACY=false
# AI_CHAT_AGENT_PARALLEL_SPECIALISTS=true
# See docs/AI_CHAT_MULTI_AGENT_ROLLOUT.md
```

Settings default remains **`AI_CHAT_ENABLED=false`** when the env var is unset.
Orchestrator default remains **`AI_CHAT_ORCHESTRATOR_MODE=legacy`**.
Never force-enable in production env templates for dogfood.

Redis: start the same Redis used for analysis (see Terminal 4 below) before
streaming chat turns; inflight/quota keys use the `chat:*` namespace.

Disclaimer: first chat turn requires the existing AI disclaimer accept flow
(same version gate as analysis). Accept once in the UI before streaming.

### Processes

| Process | Bind | Role |
|---------|------|------|
| A — main | `127.0.0.1:8000` | Non-chat `/api`, `/media` |
| B — chat | `127.0.0.1:8001` | All of `/api/v1/ai/chat/` (REST + SSE) |
| Vite | `127.0.0.1:5173` | Browser; proxies with path split when enabled |

```powershell
# Terminal A — main API
cd <path-to-TRADINGWEB>
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000

# Terminal B — chat (or: .\scripts\run_chat_local.ps1)
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8001
# alternate helper:
# .\scripts\run_chat_local.ps1
```

### Vite proxy split (`VITE_CHAT_PROXY`)

By default Vite still sends **all** `/api` → `:8000` (fine for single-process
dogfood).

For true dual-process path split, start Vite with:

```powershell
cd <path-to-TRADINGWEB>\frontend
$env:VITE_CHAT_PROXY = "1"
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

`frontend/vite.config.ts` then proxies:

- `/api/v1/ai/chat` → `http://127.0.0.1:8001`
- other `/api` and `/media` → `http://127.0.0.1:8000`

Unset `VITE_CHAT_PROXY` (or leave it unset) to fall back to single-process
`:8000` for everything.

Optional local nginx with `proxy_buffering off` on the chat location remains
valid for closer-to-prod checks; Vite split is enough for Windows dogfood.

### Smoke checks

1. Open `http://127.0.0.1:5173/ai` (or `/ai/:ticker`).
2. Accept disclaimer if prompted; send a short message.
3. Confirm stream hits chat process (Terminal B request log) while non-chat
   API stays on Terminal A.
4. Django admin → **Chat usages**: list shows tenant/profile/tokens/cost only
   (no prompts); action **Show totals for selected rows** for selection sums.

Rollback: set `AI_CHAT_ENABLED=false` in `.env` and restart processes (tables
remain).

---

## Optional: AI analysis (2 more terminals)

### Terminal 4 — Redis

```powershell
# Start Docker Desktop first if the engine is not running.
Start-Process "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe" -WindowStyle Hidden

docker run --name tradingweb-redis -p 6379:6379 -d redis:7-alpine
# or if already created:
docker start tradingweb-redis

# broker smoke
docker exec tradingweb-redis redis-cli ping
```

### Terminal 5 — Celery worker

```powershell
cd <path-to-TRADINGWEB>\backend
..\.venv\Scripts\celery.exe -A config worker --loglevel=INFO --queues=aiagents --pool=solo
```

### AI LLM endpoint (`.env`)

The AI worker reads secrets and LLM settings from the **repo-root** `.env` file.
Use `openai_compatible` for custom OpenAI-compatible `/v1` servers (OpenRouter
proxy, vLLM, LM Studio, etc.).

**Project default (Tailscale gateway on nick-claw1):**

```env
AI_LLM_PROVIDER=openai_compatible
AI_LLM_BACKEND_URL=https://nick-claw1.tail69eb28.ts.net:8443/v1
OPENAI_COMPATIBLE_API_KEY=<your-api-key>
AI_QUICK_THINK_LLM=<model-id-from-/v1/models>
AI_DEEP_THINK_LLM=<model-id-from-/v1/models>
```

| Variable | Role |
|---|---|
| `AI_LLM_PROVIDER` | `openai_compatible` (custom base URL) or `openai` (api.openai.com) |
| `AI_LLM_BACKEND_URL` | Base URL ending in `/v1` — Django/`aiagents` pass this into TradingAgents as `backend_url` |
| `OPENAI_COMPATIBLE_API_KEY` | Bearer key for that gateway (TradingAgents env for provider `openai_compatible`) |
| `AI_QUICK_THINK_LLM` / `AI_DEEP_THINK_LLM` | Fallback model ids when DB profiles are empty |
| `AI_FREE_MODEL_*` / `AI_PREMIUM_*` | Optional; `seed_ai_model_profiles` writes selectable profiles |

Do not commit the real API key. The machine running Celery/Django must reach the
URL (join Tailscale if using `*.ts.net`).

Discover model ids exposed by the endpoint:

```powershell
$env:OPENAI_COMPATIBLE_API_KEY="<your-api-key>"
Invoke-RestMethod `
  -Uri "https://nick-claw1.tail69eb28.ts.net:8443/v1/models" `
  -Headers @{ Authorization = "Bearer $env:OPENAI_COMPATIBLE_API_KEY" }
```

If you point at another gateway, replace both `AI_LLM_BACKEND_URL` and the
`-Uri` host above with the same base (`…/v1` and `…/v1/models`).

After changing model env values or after a fresh migration, re-seed profiles:

```powershell
.\.venv\Scripts\python.exe backend\manage.py seed_ai_model_profiles
```

Current profile policy:

```env
# The seed command keeps exactly one active free profile.
AI_FREE_MODEL_1=oc/deepseek-v4-flash-free
AI_FREE_MODEL_1_NAME=DeepSeek V4 Flash

AI_PREMIUM_GROK_LLM=xai/grok-4.5
AI_PREMIUM_GROK_NAME=Grok 4.5
AI_PREMIUM_GPT_LLM=cx/gpt-5.5
AI_PREMIUM_GPT_NAME=GPT-5.5
AI_PREMIUM_DEBATE_ROUNDS=2
AI_PREMIUM_RISK_ROUNDS=2
```

The seed command deactivates obsolete `free-2`/`free-3` profiles. Verify the
gateway exposes all configured ids through `/v1/models` before starting a full
run.

### AnySearch (`.env`)

AnySearch uses the official `POST https://api.anysearch.com/v1/search`
endpoint. Keep the real key in the untracked local `.env` or
`/etc/tradingweb/backend.env`, never in an example file.

```env
ANYSEARCH_API_KEY=<secret>
ANYSEARCH_ENABLED=true
ANYSEARCH_BASE_URL=https://api.anysearch.com/v1/
ANYSEARCH_FREE_QUERY_LIMIT=1
ANYSEARCH_PREMIUM_QUERY_LIMIT=12
ANYSEARCH_RESULTS_PER_QUERY=8
ANYSEARCH_MAX_ROWS_FREE=8
ANYSEARCH_MAX_ROWS_PREMIUM=48
```

Premium queries are symbol-aware and cover company results/strategy, industry
cycle and regulation, peers/market share, products and value chain, capital,
governance/legal risks, valuation, and negative evidence. Sector-specific
themes are added for securities/finance, banks, real estate, technology, and
steel. Results are merged round-robin across queries so the first news query
cannot crowd out industry and competitive evidence. Search remains fail-open
and never overrides CLAW prices or financial statements.

More detail on free-tier models and this backend:
[`FREE_TIER_LLM_BACKEND_ANALYSIS.md`](./FREE_TIER_LLM_BACKEND_ANALYSIS.md),
[`TRADINGAGENTS_INTEGRATION_CONTEXT.md`](../TRADINGAGENTS_INTEGRATION_CONTEXT.md).

---

## Verify

### Config

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
```

### DB through tunnel

```powershell
.\.venv\Scripts\python.exe backend\manage.py shell -c "from django.db import connection; c=connection.cursor(); c.execute('select current_database(), current_user'); print(c.fetchone())"
```

Expected shape:

```text
('openclaw', 'claw_readonly')
```

Optional `tradingweb_ref` check (if schema exists for that role):

```powershell
.\.venv\Scripts\python.exe backend\manage.py shell -c "from django.db import connection; c=connection.cursor(); c.execute('select count(*) from tradingweb_ref.icb_i18n'); print(c.fetchone())"
```

### HTTP

```powershell
# Backend direct
Invoke-WebRequest -Uri http://127.0.0.1:8000/api/v1/core/health/ -UseBasicParsing
Invoke-WebRequest -Uri http://127.0.0.1:8000/api/v1/icb-level1/ -UseBasicParsing

# Frontend + proxy
Invoke-WebRequest -Uri http://127.0.0.1:5173/ -UseBasicParsing
Invoke-WebRequest -Uri http://127.0.0.1:5173/api/v1/core/health/ -UseBasicParsing
```

Healthy backend response shape:

```json
{"status":"healthy","database":"connected","version":"1.0.0"}
```

### Tests (local)

Most `clawdata` tests are `SimpleTestCase` (no DB). `aiagents` uses `TestCase`
and needs a migratable Postgres. Empty CI Postgres needs the
`clawdata.0001_ic_prereference_close` migration that creates a stub
`market_daily` schema when missing — production already has real CLAW tables.

```powershell
# Fast unit-style clawdata suite (usually no migrate if only SimpleTestCase)
.\.venv\Scripts\python.exe backend\manage.py test clawdata --verbosity 2

# Includes DB setup for aiagents
.\.venv\Scripts\python.exe backend\manage.py test clawdata aiagents --verbosity 2
```

Frontend:

```powershell
cd frontend
npm.cmd run lint
npm.cmd run build
```

---

## One-shot background start (PowerShell)

Use when you want services without keeping three windows focused. Logs go under
`.local-run/` (gitignored patterns may vary — keep secrets out of logs).

```powershell
$RepoRoot = "C:\Users\phant\PycharmProjects\TRADINGWEB"   # adjust
$LogDir = Join-Path $RepoRoot ".local-run"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

# 1) Tunnel — bind IPv4 only
Start-Process -FilePath "ssh" `
  -ArgumentList @(
    "-N",
    "-L", "127.0.0.1:15432:127.0.0.1:5432",
    "-o", "ExitOnForwardFailure=yes",
    "-o", "ServerAliveInterval=30",
    "-o", "BatchMode=yes",
    "nick-claw1"
  ) -WindowStyle Hidden

Start-Sleep -Seconds 2

# 2) Backend
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
Start-Process -FilePath $Python `
  -ArgumentList @("backend\manage.py", "runserver", "127.0.0.1:8000") `
  -WorkingDirectory $RepoRoot `
  -RedirectStandardOutput (Join-Path $LogDir "backend.out.log") `
  -RedirectStandardError (Join-Path $LogDir "backend.err.log") `
  -WindowStyle Hidden

# 3) Frontend
Start-Process -FilePath "npm.cmd" `
  -ArgumentList @("run", "dev", "--", "--host", "127.0.0.1", "--port", "5173") `
  -WorkingDirectory (Join-Path $RepoRoot "frontend") `
  -RedirectStandardOutput (Join-Path $LogDir "frontend.out.log") `
  -RedirectStandardError (Join-Path $LogDir "frontend.err.log") `
  -WindowStyle Hidden
```

If `Start-Process` fails with a duplicate `PATH`/`Path` environment error:

```powershell
[Environment]::SetEnvironmentVariable('PATH', $null, 'Process')
```

**Prefer dedicated terminals for long sessions.** Background `Start-Process`
with redirected stdio can die if the parent session ends or logs fill up; the
tunnel dying first is the most common root cause of “backend hung / no port
8000”.

---

## Stop local services

```powershell
Get-NetTCPConnection -LocalPort 15432,8000,5173 -ErrorAction SilentlyContinue |
  Select-Object LocalAddress,LocalPort,State,OwningProcess

# stop by PID
Stop-Process -Id <PID> -Force
```

Inspect carefully before killing broad process names:

```powershell
Get-Process ssh,python,node -ErrorAction SilentlyContinue |
  Select-Object Id,ProcessName,Path
```

---

## Common issues

| Symptom | Likely cause | Fix |
|---|---|---|
| `ModuleNotFoundError: No module named 'celery'` | Venv missing AI deps | `pip install -r backend/requirements.txt` |
| Backend starts StatReloader then never listens on `:8000` | Tunnel down / DB hang | Restart SSH tunnel; verify `Test-NetConnection 127.0.0.1 -Port 15432` |
| `connection timeout expired` (psycopg) | Tunnel not forwarding or dead | Restart `ssh -N -L 127.0.0.1:15432:127.0.0.1:5432 ...`; confirm VPS Postgres `ss -ltnp \| grep 5432` |
| `password authentication failed` | Wrong `.env` password/user | Match VPS role; test with same user on VPS via `psql` |
| `Unable to connect to the remote server` on API | Backend not running or wrong port | Check `:8000`; start runserver |
| Vite proxy 502 / connection refused | Backend down while FE up | Start Django; keep both running |
| PowerShell blocks `npm` scripts | Execution policy | Use `npm.cmd run dev ...` |
| Port already in use | Old process | Free port via `Get-NetTCPConnection` + `Stop-Process` |
| AI jobs stuck `queued` | No Redis / no Celery worker | Start Redis + worker (terminals 4–5) |
| LLM auth errors | Missing `OPENAI_COMPATIBLE_API_KEY` / wrong URL | Fix `.env`; re-seed profiles if model ids changed |
| LLM connection / timeout to `*.ts.net` | Not on Tailscale or gateway down | Connect Tailscale; curl `AI_LLM_BACKEND_URL/models` with Bearer key |
| Wrong models / empty profile list | Env model ids not seeded | `seed_ai_model_profiles`; set `AI_FREE_MODEL_*` / premium env |

### Tunnel tips (Windows)

1. Prefer **`127.0.0.1:15432:127.0.0.1:5432`** over `15432:127.0.0.1:5432` so SSH does not only bind `::1` while clients use IPv4.
2. Use `-o ExitOnForwardFailure=yes` so a failed bind fails loudly instead of a “half open” session.
3. Use `-o ServerAliveInterval=30` so idle tunnels drop less often on flaky networks.
4. If TCP to `:15432` works but Postgres times out, check SSH verbose log for
   `direct-tcpip` channels opening/closing and verify Postgres listens on VPS
   `127.0.0.1:5432`.

---

## Scope and safety

| Action | Local default |
|---|---|
| Read market / screener / company APIs | Yes (`claw_readonly` + tunnel) |
| Edit React / Django code | Yes |
| Run unit tests (`SimpleTestCase`) | Yes |
| `migrate` / write AI tables on prod DB | Avoid unless intentional write role |
| Production deploy | Prefer GitHub Actions **Deploy Direct VPS**; see [`DIRECT_VPS_DEPLOY.md`](./DIRECT_VPS_DEPLOY.md) |

When GitHub Actions hosted runners are down (`job was not acquired by Runner of
type hosted`), continue local work; deploy later when Actions recover rather than
rushing an unreviewed production rsync unless you accept that risk.

---

## Checklist (start of day)

1. [ ] `ssh nick-claw1 "echo ok"`
2. [ ] Tunnel on `127.0.0.1:15432`
3. [ ] `manage.py check`
4. [ ] Health `http://127.0.0.1:8000/api/v1/core/health/` → `database":"connected"`
5. [ ] Vite `http://127.0.0.1:5173/`
6. [ ] Proxy health via `:5173/api/v1/core/health/`
