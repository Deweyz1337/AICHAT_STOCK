# TRADINGWEB Architecture

TRADINGWEB / 越股小潘 uses Django REST Framework as an API shell and React/Vite as the frontend. The authoritative data source is the CLAW canonical PostgreSQL database. The active read layer is `backend/clawdata/`; archived scaffold code lives under `legacy/archived_scaffold/`.

## Active Backend

```text
backend/
  clawdata/
    urls.py              Active public market/company/financial/statistics/macro routes
    views.py             DRF API views
    queries.py           CLAW SQL read layer for stock/company/financial endpoints
    intraday_queries.py  CLAW intraday statistics reads
    macro_queries.py     CLAW macro heatmap reads
    health_scoring.py    CLAW-native health score pipeline
  accounts/              Authentication, OTP, OIDC, profile APIs
  core/                  Health check, exchange rates, pagination, error handling
  userdata/              Watchlist, view history, saved filters
  companies/             Minimal model dependency retained for userdata foreign keys
```

`backend/financials`, `backend/market`, crawler scripts, and most old `companies` route/view code are archived under `legacy/archived_scaffold/`.

## Active API Routes

All product data routes are mounted through `backend/clawdata/urls.py`:

```text
GET /api/v1/stocks/overview/
GET /api/v1/companies/<ticker>/
GET /api/v1/companies/<ticker>/daily-candles/
GET /api/v1/companies/<ticker>/health-score/
GET /api/v1/companies/<ticker>/health-score-periods/
GET /api/v1/financials/reports/
GET /api/v1/statistics/intraday/
GET /api/v1/macro/heatmap/
GET /api/v1/icb-level1/ ... /api/v1/icb-level4/
GET /api/v1/sectors/
```

Authentication and user routes remain under:

```text
POST /api/v1/auth/login/
POST /api/v1/auth/refresh/
GET  /api/v1/auth/me/
GET  /api/v1/user/watchlist/
```

## Frontend

```text
frontend/src/
  App.tsx
  pages/
    Screener.tsx
    CompanyDetail.tsx
    MarketPage.tsx
    StatisticsPage.tsx
    MacroPage.tsx
    PolicyPage.tsx
  components/
    layout/
    screener/
    company/
  lib/
    api/
    hooks/
    store/
    i18n/
```

The frontend calls `/api/v1` through the Vite proxy in local development. Currency and language state are stored with `tradingweb-*` localStorage keys, with one-time migration from old keys.

## Data Source

The CLAW canonical PostgreSQL database is the source of truth. Local development uses:

```text
127.0.0.1:15432 -> VPS 127.0.0.1:5432
database: openclaw
role: claw_readonly
```

Do not add product reads through archived ORM models. Add new product data in `backend/clawdata/` and document the contract in `docs/CLAWDATA_API.md`.

## Legacy Policy

Files under `legacy/archived_scaffold/` are retained only for later review or deletion. Production code must not import from `legacy/`.
