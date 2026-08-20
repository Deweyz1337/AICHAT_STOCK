# TRADINGWEB Brand And Legacy Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Migrate the codebase from VNEngine scaffold branding to the new TRADINGWEB / 越股小潘 website, while quarantining unused VNEngine legacy files under `legacy/` for later review.

**Architecture:** Treat `backend/clawdata/` and the React product shell as the active runtime. Product-facing branding, metadata, emails, localStorage keys, deploy docs, and package names move to the new site identity first. Legacy VNEngine ORM/crawlers/docs are moved only after imports and routes are proven not to depend on them.

**Tech Stack:** Django REST Framework, PostgreSQL CLAW canonical DB, React, TypeScript, Vite, Zustand, Nginx/systemd deploy files, PowerShell local workflow.

---

## Migration Principles

- New public product name: `越股小潘`.
- Internal repo/project name: `TRADINGWEB`.
- Active data source: CLAW canonical PostgreSQL via `backend/clawdata/`.
- Do not move a file into `legacy/` until a search proves active runtime imports no longer reference it.
- Do not run or depend on Docker DB for local development.
- Keep existing user worktree changes intact; this repo currently has unrelated modified/deleted files.

## Proposed `legacy/` Layout

```text
legacy/
  vnengine/
    README.md
    backend/
      crawlers/
      legacy_apps/
        companies/
        financials/
        market/
    docs/
      archived_vnengine_docs/
    deploy/
      docker/
    tools/
      translation_seed/
```

Use this folder as quarantine only. Do not import from `legacy/` in production code.

## Files To Rebrand In Active Runtime

- `frontend/index.html`: title, meta description, OpenGraph title/url.
- `frontend/package.json`: package name from `vnengine-frontend` to `tradingweb-frontend`.
- `frontend/package-lock.json`: package name entries.
- `frontend/src/lib/i18n/translations.ts`: auth/status copy containing `VNEngine`.
- `frontend/src/components/StatusPage.tsx`: maintenance/status copy.
- `frontend/src/components/screener/StockTable.tsx`: CSV export filename.
- `frontend/src/lib/store/recentStore.ts`: localStorage key migration.
- `frontend/src/lib/store/uiStore.ts`: localStorage key migration.
- `backend/config/urls.py`: project docstring.
- `backend/config/settings.py`: `SPECTACULAR_SETTINGS["TITLE"]`.
- `backend/accounts/utils.py`: OTP email subject/body brand.
- `backend/accounts/views.py`: comment examples using `vnengine.xyz`.
- `README.md`: product README rewrite.
- `ARCHITECTURE.md`: active architecture rewrite or archive.
- `.env.prod.example`, `.env.vps.example`: allowed hosts, email sender, app naming.
- `deploy/direct/tradingweb-backend.service`: docs URL.
- `deploy/direct/nginx.tradingweb.conf`: production domain.
- `infra/nginx/nginx.prod.conf`: production domain.
- `scripts/deploy_direct.sh`: default domain and service text.
- `scripts/deploy_from_ci.sh`: lock file name.

## Files Likely To Archive Under `legacy/`

Archive only after Task 4 confirms no active imports:

- `docs/AUTH_PLAN.md`
- `docs/CRAWL_GUIDE.md`
- `docs/FINANCIAL_REPORT_CRAWL.md`
- `docs/NEW_DATABASE_SCHEMA.md`
- `docs/PROD_RUNBOOK.md`
- `docs/PROD_SETUP_END_TO_END.md`
- `docker-compose.yml`
- `docker-compose.prod.yml`
- `backend/crawlers/`
- `scripts/analysis/missing_norms_report.py`
- `tools/build_vnengine_translation_seed.py`
- `tools/vnengine_translation_seed.json`
- `tools/build_fiintrade_verified_translation_bridge.py`
- `tools/fiintrade_verified_translation_bridge.json`

Candidate legacy apps requiring extra care:

- `backend/companies/`
- `backend/financials/`
- `backend/market/`

These are not safe to move wholesale until URLs, imports, and Django `INSTALLED_APPS` are replaced with active `clawdata`-first modules.

---

### Task 1: Baseline Audit And Guardrails

**Files:**
- Create: `docs/MIGRATION_AUDIT.md`
- Modify: none

- [ ] **Step 1: Capture current VNEngine references**

Run:

```powershell
rg -n -i "vnengine|vn engine|VNEngine|vnengine\.xyz" . > docs/MIGRATION_AUDIT.md
```

Expected: output file lists all current legacy references.

- [ ] **Step 2: Capture active import graph risk**

Run:

```powershell
rg -n "from (companies|financials|market)|import (companies|financials|market)|include\\('companies|include\\('financials|include\\('market" backend frontend
```

Expected: list every active route/import that prevents moving legacy apps.

- [ ] **Step 3: Record current runtime checks**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:5173/api/v1/core/health/ | Select-Object StatusCode,Content
```

Expected: Django check passes and health returns `200`.

- [ ] **Step 4: Commit audit only**

```powershell
git add docs/MIGRATION_AUDIT.md
git commit -m "chore: audit vnengine migration surface"
```

---

### Task 2: Product-Facing Brand Migration

**Files:**
- Modify: `frontend/index.html`
- Modify: `frontend/src/lib/i18n/translations.ts`
- Modify: `frontend/src/components/StatusPage.tsx`
- Modify: `frontend/src/components/screener/StockTable.tsx`
- Modify: `backend/accounts/utils.py`
- Modify: `backend/config/settings.py`
- Modify: `backend/config/urls.py`

- [ ] **Step 1: Replace browser metadata**

In `frontend/index.html`, replace:

```html
<title>VNEngine</title>
```

with:

```html
<title>越股小潘</title>
```

Replace meta descriptions/titles so they mention `越股小潘` and Vietnamese market analytics, not `VNEngine`.

- [ ] **Step 2: Replace auth and status copy**

In `frontend/src/lib/i18n/translations.ts`, replace any user-facing `VNEngine` text with `越股小潘`.

In `frontend/src/components/StatusPage.tsx`, replace status copy mentioning `VNEngine` with `越股小潘`.

- [ ] **Step 3: Rename CSV export filename**

In `frontend/src/components/screener/StockTable.tsx`, replace:

```ts
`VNEngine_Screener_${new Date().toISOString().slice(0, 10)}.csv`
```

with:

```ts
`YueGuXiaoPan_Screener_${new Date().toISOString().slice(0, 10)}.csv`
```

- [ ] **Step 4: Rebrand OTP email**

In `backend/accounts/utils.py`, replace email heading and subject:

```python
'subject': f'VNEngine — Mã OTP: {code}',
```

with:

```python
'subject': f'越股小潘 — Mã OTP: {code}',
```

Also replace visible HTML brand text from `VNEngine` to `越股小潘`.

- [ ] **Step 5: Rebrand API schema**

In `backend/config/settings.py`, replace:

```python
'TITLE': 'VNEngine API',
```

with:

```python
'TITLE': 'TRADINGWEB API',
```

In `backend/config/urls.py`, replace the `VNEngine` docstring with `TRADINGWEB`.

- [ ] **Step 6: Verify**

Run:

```powershell
npm run build
.\.venv\Scripts\python.exe backend\manage.py check
rg -n -i "VNEngine|vnengine" frontend backend
```

Expected:
- build passes
- Django check passes
- remaining `VNEngine` hits in `frontend`/`backend` are either non-product internal keys scheduled for Task 3 or archived candidates scheduled for Task 5

- [ ] **Step 7: Commit**

```powershell
git add frontend/index.html frontend/src/lib/i18n/translations.ts frontend/src/components/StatusPage.tsx frontend/src/components/screener/StockTable.tsx backend/accounts/utils.py backend/config/settings.py backend/config/urls.py
git commit -m "chore: rebrand product-facing surfaces"
```

---

### Task 3: Package Names And LocalStorage Migration

**Files:**
- Modify: `frontend/package.json`
- Modify: `frontend/package-lock.json`
- Modify: `frontend/src/lib/store/recentStore.ts`
- Modify: `frontend/src/lib/store/uiStore.ts`

- [ ] **Step 1: Rename frontend package**

In `frontend/package.json`, replace:

```json
"name": "vnengine-frontend"
```

with:

```json
"name": "tradingweb-frontend"
```

Run:

```powershell
npm install --package-lock-only
```

Expected: `frontend/package-lock.json` updates package names without changing installed dependencies.

- [ ] **Step 2: Add localStorage key migration**

In `frontend/src/lib/store/recentStore.ts`, change the persisted key from:

```ts
name: 'vnengine-recent-storage'
```

to:

```ts
name: 'tradingweb-recent-storage'
```

Before store creation, add one-time migration:

```ts
const legacyRecentStorage = localStorage.getItem('vnengine-recent-storage')
if (legacyRecentStorage && !localStorage.getItem('tradingweb-recent-storage')) {
  localStorage.setItem('tradingweb-recent-storage', legacyRecentStorage)
}
```

- [ ] **Step 3: Add theme key migration**

In `frontend/src/lib/store/uiStore.ts`, replace `vnengine-theme` with `tradingweb-theme`.

Before reading saved theme, add:

```ts
const legacyTheme = localStorage.getItem('vnengine-theme')
if (legacyTheme && !localStorage.getItem('tradingweb-theme')) {
  localStorage.setItem('tradingweb-theme', legacyTheme)
}
```

- [ ] **Step 4: Verify**

Run:

```powershell
npm run build
rg -n -i "vnengine" frontend/package.json frontend/package-lock.json frontend/src/lib/store
```

Expected: build passes. Remaining `vnengine` hits in store files are only migration reads, not active write keys.

- [ ] **Step 5: Commit**

```powershell
git add frontend/package.json frontend/package-lock.json frontend/src/lib/store/recentStore.ts frontend/src/lib/store/uiStore.ts
git commit -m "chore: rename frontend package and storage keys"
```

---

### Task 4: Active Runtime Decoupling From Legacy Apps

**Files:**
- Modify: `backend/config/settings.py`
- Modify: `backend/config/urls.py`
- Create: `backend/clawdata/urls.py`
- Modify: `backend/companies/urls.py` only if used as temporary routing shim
- Modify: `backend/financials/urls.py` only if used as temporary routing shim

- [ ] **Step 1: Create active `clawdata` URL module**

Create `backend/clawdata/urls.py`:

```python
from django.urls import path

from clawdata.views import (
    ClawCompanyDetailView,
    ClawDailyCandlesView,
    ClawFinancialReportsView,
    ClawHealthScorePeriodsView,
    ClawHealthScoreView,
    ClawIntradayStatisticsView,
    ClawMacroHeatmapView,
    ClawStockOverviewView,
)

urlpatterns = [
    path('stocks/overview/', ClawStockOverviewView.as_view(), name='claw-stock-overview'),
    path('statistics/intraday/', ClawIntradayStatisticsView.as_view(), name='claw-intraday-statistics'),
    path('macro/heatmap/', ClawMacroHeatmapView.as_view(), name='claw-macro-heatmap'),
    path('companies/<str:ticker>/', ClawCompanyDetailView.as_view(), name='claw-company-detail'),
    path('companies/<str:ticker>/daily-candles/', ClawDailyCandlesView.as_view(), name='claw-daily-candles'),
    path('companies/<str:ticker>/health-score/', ClawHealthScoreView.as_view(), name='claw-health-score'),
    path('companies/<str:ticker>/health-score-periods/', ClawHealthScorePeriodsView.as_view(), name='claw-health-score-periods'),
    path('financials/reports/', ClawFinancialReportsView.as_view(), name='claw-financial-reports'),
]
```

- [ ] **Step 2: Route API v1 through `clawdata.urls`**

In `backend/config/urls.py`, include `clawdata.urls` directly before any legacy app URLs.

Expected pattern:

```python
path('api/v1/', include('clawdata.urls')),
```

- [ ] **Step 3: Remove legacy apps from `INSTALLED_APPS` only after checks pass**

In `backend/config/settings.py`, keep active apps:

```python
'core.apps.CoreConfig',
'clawdata.apps.ClawdataConfig',
'accounts.apps.AccountsConfig',
'userdata.apps.UserdataConfig',
```

Remove only after Step 4 proves no active runtime break:

```python
'companies.apps.CompaniesConfig',
'market.apps.MarketConfig',
'financials.apps.FinancialsConfig',
```

- [ ] **Step 4: Verify route and app decoupling**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:5173/api/v1/stocks/overview/?limit=2" | Select-Object StatusCode,Content
Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:5173/api/v1/financials/reports/?ticker=FPT&type=BCTT&limit=1&term_type=2" | Select-Object StatusCode,Content
Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:5173/api/v1/companies/FPT/" | Select-Object StatusCode,Content
```

Expected: all endpoints return `200`.

- [ ] **Step 5: Search for active imports**

Run:

```powershell
rg -n "from (companies|financials|market)|import (companies|financials|market)|include\\('companies|include\\('financials|include\\('market" backend frontend
```

Expected: no active runtime imports remain outside files scheduled for legacy archive.

- [ ] **Step 6: Commit**

```powershell
git add backend/clawdata/urls.py backend/config/urls.py backend/config/settings.py
git commit -m "refactor: route active api through clawdata"
```

---

### Task 5: Move Legacy Files Into `legacy/`

**Files:**
- Create: `legacy/vnengine/README.md`
- Move: selected legacy files/directories

- [ ] **Step 1: Create legacy README**

Create `legacy/vnengine/README.md`:

```markdown
# VNEngine Legacy Archive

This directory contains archived scaffold files from the original VNEngine codebase.

These files are not part of the active TRADINGWEB / 越股小潘 runtime.
Do not import from this directory in production code.

Archived files are kept for later review, reference, or deletion.
```

- [ ] **Step 2: Move safe docs**

Run:

```powershell
New-Item -ItemType Directory -Force legacy\vnengine\docs\archived_vnengine_docs
git mv docs\AUTH_PLAN.md legacy\vnengine\docs\archived_vnengine_docs\AUTH_PLAN.md
git mv docs\CRAWL_GUIDE.md legacy\vnengine\docs\archived_vnengine_docs\CRAWL_GUIDE.md
git mv docs\FINANCIAL_REPORT_CRAWL.md legacy\vnengine\docs\archived_vnengine_docs\FINANCIAL_REPORT_CRAWL.md
git mv docs\NEW_DATABASE_SCHEMA.md legacy\vnengine\docs\archived_vnengine_docs\NEW_DATABASE_SCHEMA.md
git mv docs\PROD_RUNBOOK.md legacy\vnengine\docs\archived_vnengine_docs\PROD_RUNBOOK.md
git mv docs\PROD_SETUP_END_TO_END.md legacy\vnengine\docs\archived_vnengine_docs\PROD_SETUP_END_TO_END.md
```

- [ ] **Step 3: Move Docker legacy deploy files**

Run:

```powershell
New-Item -ItemType Directory -Force legacy\vnengine\deploy\docker
git mv docker-compose.yml legacy\vnengine\deploy\docker\docker-compose.yml
git mv docker-compose.prod.yml legacy\vnengine\deploy\docker\docker-compose.prod.yml
```

- [ ] **Step 4: Move crawler and analysis legacy files**

Run only after Task 4 Step 5 has no active imports:

```powershell
New-Item -ItemType Directory -Force legacy\vnengine\backend
git mv backend\crawlers legacy\vnengine\backend\crawlers
New-Item -ItemType Directory -Force legacy\vnengine\scripts\analysis
git mv scripts\analysis\missing_norms_report.py legacy\vnengine\scripts\analysis\missing_norms_report.py
```

- [ ] **Step 5: Move legacy apps only after Django no longer installs them**

Run only after Task 4 succeeds:

```powershell
New-Item -ItemType Directory -Force legacy\vnengine\backend\legacy_apps
git mv backend\companies legacy\vnengine\backend\legacy_apps\companies
git mv backend\financials legacy\vnengine\backend\legacy_apps\financials
git mv backend\market legacy\vnengine\backend\legacy_apps\market
```

- [ ] **Step 6: Move translation seed tools**

Run:

```powershell
New-Item -ItemType Directory -Force legacy\vnengine\tools\translation_seed
git mv tools\build_vnengine_translation_seed.py legacy\vnengine\tools\translation_seed\build_vnengine_translation_seed.py
git mv tools\vnengine_translation_seed.json legacy\vnengine\tools\translation_seed\vnengine_translation_seed.json
git mv tools\build_fiintrade_verified_translation_bridge.py legacy\vnengine\tools\translation_seed\build_fiintrade_verified_translation_bridge.py
git mv tools\fiintrade_verified_translation_bridge.json legacy\vnengine\tools\translation_seed\fiintrade_verified_translation_bridge.json
```

- [ ] **Step 7: Verify no active imports point to legacy**

Run:

```powershell
rg -n "legacy[\\/]|from legacy|import legacy" backend frontend
rg -n -i "vnengine|vnengine\.xyz" backend frontend README.md ARCHITECTURE.md deploy infra scripts .env.prod.example .env.vps.example
.\.venv\Scripts\python.exe backend\manage.py check
npm run build
```

Expected:
- no active `legacy` imports
- no active product/runtime VNEngine references
- Django check passes
- frontend build passes

- [ ] **Step 8: Commit**

```powershell
git add legacy backend frontend docs deploy infra scripts README.md ARCHITECTURE.md .env.prod.example .env.vps.example
git commit -m "chore: archive vnengine legacy files"
```

---

### Task 6: Rewrite Active Docs And Deploy Identity

**Files:**
- Modify: `README.md`
- Modify: `ARCHITECTURE.md`
- Modify: `docs/DIRECT_VPS_DEPLOY.md`
- Modify: `.env.prod.example`
- Modify: `.env.vps.example`
- Modify: `deploy/direct/nginx.tradingweb.conf`
- Modify: `infra/nginx/nginx.prod.conf`
- Modify: `deploy/direct/tradingweb-backend.service`
- Modify: `scripts/deploy_direct.sh`
- Modify: `scripts/deploy_from_ci.sh`

- [ ] **Step 1: Rewrite README**

Replace `README.md` with active product documentation:

```markdown
# TRADINGWEB / 越股小潘

Vietnam market analytics website backed by the CLAW canonical PostgreSQL database.

## Active Runtime

- Backend: Django REST Framework
- Data source: CLAW canonical DB through `backend/clawdata/`
- Frontend: React, TypeScript, Vite
- Local DB access: SSH tunnel `127.0.0.1:15432 -> VPS 127.0.0.1:5432`

## Local Run

Start backend:

```powershell
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000
```

Start frontend:

```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

Open:

http://127.0.0.1:5173/

## Legacy

Old VNEngine scaffold files are archived under `legacy/vnengine/`.
They are not part of the active runtime.
```
```

- [ ] **Step 2: Rewrite architecture doc**

In `ARCHITECTURE.md`, document:

```markdown
# TRADINGWEB Architecture

TRADINGWEB / 越股小潘 uses Django REST Framework as an API shell and React/Vite as the frontend. The authoritative data source is the CLAW canonical PostgreSQL database. The active read layer is `backend/clawdata/`; archived VNEngine scaffold code lives under `legacy/vnengine/`.
```

Include sections for active backend modules, frontend modules, deploy, and legacy archive policy.

- [ ] **Step 3: Normalize production domain**

Pick one production domain and apply it consistently:

```text
trading.panvnstock.com
```

Update:

- `.env.prod.example`
- `.env.vps.example`
- `deploy/direct/nginx.tradingweb.conf`
- `infra/nginx/nginx.prod.conf`
- `scripts/deploy_direct.sh`
- `docs/DIRECT_VPS_DEPLOY.md`

- [ ] **Step 4: Rename deploy lock**

In `scripts/deploy_from_ci.sh`, replace:

```bash
LOCK_FILE="/tmp/vnengine_deploy.lock"
```

with:

```bash
LOCK_FILE="/tmp/tradingweb_deploy.lock"
```

- [ ] **Step 5: Verify**

Run:

```powershell
rg -n -i "vnengine|vnengine\.xyz" README.md ARCHITECTURE.md docs deploy infra scripts .env.prod.example .env.vps.example
```

Expected: only references inside `legacy/vnengine/` or explicit historical notes remain.

- [ ] **Step 6: Commit**

```powershell
git add README.md ARCHITECTURE.md docs/DIRECT_VPS_DEPLOY.md .env.prod.example .env.vps.example deploy/direct/nginx.tradingweb.conf infra/nginx/nginx.prod.conf deploy/direct/tradingweb-backend.service scripts/deploy_direct.sh scripts/deploy_from_ci.sh
git commit -m "docs: document tradingweb active architecture"
```

---

### Task 7: Final Verification Gate

**Files:**
- Modify: `docs/MIGRATION_AUDIT.md`

- [ ] **Step 1: Run full active reference scan**

Run:

```powershell
rg -n -i "vnengine|vnengine\.xyz|VNEngine" backend frontend README.md ARCHITECTURE.md docs deploy infra scripts .env.prod.example .env.vps.example
```

Expected: no hits outside `legacy/vnengine/` and intentional migration notes.

- [ ] **Step 2: Run backend checks**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
.\.venv\Scripts\python.exe backend\manage.py test clawdata --verbosity 2
```

Expected: Django check passes; `clawdata` tests pass.

- [ ] **Step 3: Run frontend checks**

Run:

```powershell
cd frontend
npm run build
```

Expected: TypeScript and Vite build pass.

- [ ] **Step 4: Run browser smoke**

With local backend/frontend running:

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:5173/api/v1/core/health/ | Select-Object StatusCode,Content
Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:5173/api/v1/stocks/overview/?limit=2" | Select-Object StatusCode,Content
```

Expected:
- health returns `200`
- stock overview returns `200` with CLAW data

- [ ] **Step 5: Update migration audit**

Append to `docs/MIGRATION_AUDIT.md`:

```markdown
## Final Verification

- Product-facing VNEngine references removed.
- Active runtime reads through `backend/clawdata/`.
- VNEngine scaffold files archived under `legacy/vnengine/`.
- No production code imports from `legacy/`.
```

- [ ] **Step 6: Commit**

```powershell
git add docs/MIGRATION_AUDIT.md
git commit -m "chore: verify tradingweb migration"
```

---

## Self-Review

- Spec coverage: covers rebrand, runtime decoupling, legacy archive, docs/deploy identity, package/localStorage migration, and verification.
- Placeholder scan: no `TBD` or open-ended implementation placeholders.
- Risk areas: moving `backend/companies`, `backend/financials`, and `backend/market` must wait until active URLs and `INSTALLED_APPS` are proven decoupled.
- Recommended execution: do not start by moving files. Start with audit, brand, and route decoupling so breakage is easy to isolate.
