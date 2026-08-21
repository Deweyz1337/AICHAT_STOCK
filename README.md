# AICHAT_STOCK

Development workspace for a custom Vietnam market analytics application.

## Active Runtime

- Backend: Django REST Framework
- Data access: Django data adapters under `backend/clawdata/`
- Frontend: React, TypeScript, Vite
- Local DB access: development-only PostgreSQL configured through `.env`
- Production target: none; the inherited production setup is archived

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
docs/              Active contracts, audits, and development notes
legacy/archived_production_2026-08-21/  Inactive inherited production setup
legacy/archived_scaffold/  Archived scaffold files for later review
```

## Local Run

Full runbook (tunnel tips, first-time deps, AI optional, troubleshooting):
[`docs/LOCAL_DEV_RUNBOOK.md`](docs/LOCAL_DEV_RUNBOOK.md).

```powershell
# 0) Once: install deps (includes celery — required even for web-only)
#    .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
#    .\.venv\Scripts\python.exe -m pip install -e backend\vendor\tradingagents

# 1) Backend (repo-root .env points to a development-only database)
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000

# 2) Frontend
cd frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

Open: http://127.0.0.1:5173/

There is no active production deployment workflow. The inherited VPS setup is
preserved under
[`legacy/archived_production_2026-08-21/`](legacy/archived_production_2026-08-21/README.md).

## Verification

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
Invoke-WebRequest http://127.0.0.1:8000/api/v1/core/health/ -UseBasicParsing
.\.venv\Scripts\python.exe backend\manage.py test clawdata aiagents --verbosity 2
cd frontend
npm.cmd run build
```

## Legacy Archive

Old scaffold files are archived under `legacy/archived_scaffold/`. The inherited
production deployment is archived under
`legacy/archived_production_2026-08-21/`. Neither archive is part of the active
runtime.
