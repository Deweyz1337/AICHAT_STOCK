# TRADINGWEB / 越股小潘

Vietnam market analytics website backed by the CLAW canonical PostgreSQL database.

## Active Runtime

- Backend: Django REST Framework
- Data source: CLAW canonical DB through `backend/clawdata/`
- Frontend: React, TypeScript, Vite
- Local DB access: SSH tunnel `127.0.0.1:15432 -> VPS 127.0.0.1:5432`
- Production domain: `trading.panvnstock.com`

## Repository Layout

```text
backend/
  accounts/        Authentication and profile APIs
  clawdata/        Active CLAW canonical read API
  companies/       Minimal legacy model dependency for userdata
  config/          Django settings and root URLs
  core/            Health, exchange rates, pagination, exceptions
  userdata/        Watchlist/history/saved-filter APIs
frontend/          React/Vite application
deploy/direct/     Direct VPS systemd and Nginx files
docs/              Active contracts, audits, and deployment notes
legacy/archived_scaffold/  Archived scaffold files for later review
```

## Local Run

Full runbook (tunnel tips, first-time deps, AI optional, troubleshooting):
[`docs/LOCAL_DEV_RUNBOOK.md`](docs/LOCAL_DEV_RUNBOOK.md).

```powershell
# 0) Once: install deps (includes celery — required even for web-only)
#    .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
#    .\.venv\Scripts\python.exe -m pip install -e backend\vendor\tradingagents

# 1) SSH tunnel to VPS Postgres (keep open; bind IPv4)
ssh -N -L 127.0.0.1:15432:127.0.0.1:5432 -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 nick-claw1

# 2) Backend (repo-root .env, POSTGRES_PORT=15432)
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000

# 3) Frontend
cd frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

Open: http://127.0.0.1:5173/

Production deploy: GitHub Actions **Deploy Direct VPS** (`deploy-prod.yml`).
See [`docs/DIRECT_VPS_DEPLOY.md`](docs/DIRECT_VPS_DEPLOY.md) (includes manual
rsync fallback when Actions is unavailable).

## Verification

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
Invoke-WebRequest http://127.0.0.1:8000/api/v1/core/health/ -UseBasicParsing
.\.venv\Scripts\python.exe backend\manage.py test clawdata aiagents --verbosity 2
cd frontend
npm.cmd run build
```

## Legacy Archive

Old scaffold files are archived under `legacy/archived_scaffold/`. They are not part of the active runtime and must not be imported by production code.
