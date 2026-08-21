# Local Dev Runbook

This repository currently has no active production deployment target. The
production/VPS setup inherited with the original codebase was archived on
2026-08-21 under `legacy/archived_production_2026-08-21/`.

## Local configuration

1. Copy `.env.example` to `.env`.
2. Point the `POSTGRES_*` values at a development-only PostgreSQL database.
3. Install backend and frontend dependencies.
4. Start Django and Vite locally.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m pip install -e backend\vendor\tradingagents
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000

cd frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173/`.

## Safety boundary

- Use a disposable or development-only database account.
- Do not reuse the archived VPS host, production database tunnel, deployment
  keys, production domains, or production environment files.
- Review migrations against the development database before designing a new
  deployment environment.
- A future production target should receive new workflows, secrets, domains,
  service definitions, and an explicit release runbook.
