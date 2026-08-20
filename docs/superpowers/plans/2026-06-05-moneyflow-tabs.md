# Moneyflow Tabs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the current Money Flow scanner with three focused views: sector flow, foreign top 10, and proprietary top 10, all switchable by trading date.

**Architecture:** Add focused backend query functions and API views under `backend/clawdata`, then wire typed frontend API hooks into `MoneyFlowTab.tsx`. Sector data aggregates HOSE equity daily flow by ICB L3; foreign uses full per-symbol foreign fields; proprietary uses daily totals plus source top-list data.

**Tech Stack:** Django REST Framework, PostgreSQL SQL queries, React, TanStack Query, Tailwind.

---

### Task 1: Backend Data Contract

**Files:**
- Modify: `backend/clawdata/moneyflow_queries.py`
- Modify: `backend/clawdata/views.py`
- Modify: `backend/clawdata/urls.py`
- Test: `backend/clawdata/tests.py`

- [ ] Add query functions:
  - `fetch_moneyflow_dates(limit=30)`
  - `fetch_sector_moneyflow(date=None)`
  - `fetch_sector_moneyflow_detail(date, icb_code)`
  - `fetch_foreign_moneyflow(date=None)`
  - `fetch_proprietary_moneyflow(date=None)`
- [ ] Add DRF views and URL routes under `/api/v1/statistics/moneyflow/`.
- [ ] Keep all responses explicit about `market_scope: "HOSE"` and proprietary top-list limitation.

### Task 2: Frontend API Layer

**Files:**
- Modify: `frontend/src/lib/api/statisticsMoneyflow.ts`
- Modify: `frontend/src/lib/hooks/useMoneyflow.ts`

- [ ] Add TypeScript types for date list, sector rows, stock rows, top-flow rows, and proprietary/foreign responses.
- [ ] Add fetchers and hooks for the five new endpoints.

### Task 3: MoneyFlow UI

**Files:**
- Replace: `frontend/src/components/statistics/MoneyFlowTab.tsx`

- [ ] Add header date picker, Latest button, and HOSE-only note.
- [ ] Add three internal tabs: `Ngành`, `Nước ngoài`, `Tự doanh`.
- [ ] Sector tab shows aggregate rows and click-to-detail stock rows.
- [ ] Foreign tab shows total buy/sell/net plus top 10 net buy and top 10 net sell.
- [ ] Proprietary tab shows total buy/sell/net plus source top 10 buy and sell lists, with a top-list limitation note.

### Task 4: Verification

- [ ] Run `..\.venv\Scripts\python.exe manage.py check`.
- [ ] Run focused backend tests if added.
- [ ] Run `npm.cmd run build` from `frontend`.
- [ ] Smoke-test local API endpoints for latest date.
