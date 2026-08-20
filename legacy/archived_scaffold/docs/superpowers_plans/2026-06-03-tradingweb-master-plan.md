# TRADINGWEB Master Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a deploy-ready Vietnam market analytics website using VNEngine as a scaffold, while treating the CLAW PostgreSQL database on the VPS as the canonical data source.

**Architecture:** VNEngine is an implementation accelerator, not a product constraint. The backend should expose clean CLAW-native read APIs through focused Django modules, with schema-aware financial statements, hard query limits, typed response contracts, and deployment settings for a direct PostgreSQL VPS. The frontend should keep the existing React/Vite structure where useful, but route and render around the target product tabs: Market, Company, Screener, Statistics, Macro, and Policy. Cross-cutting behavior should be designed into query services, typed API clients, and deploy configuration; middleware should be minimal and not used as a substitute for clean contracts.

**Tech Stack:** Django REST Framework, PostgreSQL 14 direct install on VPS, React, TypeScript, Vite, Tailwind-style existing UI, systemd, Nginx, Gunicorn, read-only DB role for production reads, production domain `trading.panstock.com`.

---

## Scope Decision

VNEngine is a sample framework. Keep only what helps:

- Keep: Django project structure, DRF routing, React app shell, existing reusable table/chart components, i18n store patterns, build tooling.
- Replace: VNEngine financial `norm_*` concepts, old financial models as canonical source, health scoring SQL dependency, Docker-only assumptions, any API contract that conflicts with CLAW DB.
- Do not force: VNEngine migrations or table schemas onto the CLAW canonical DB.
- Avoid: middleware-heavy behavior patches. Middleware may handle narrow transport concerns only; data correctness, field filtering, currency handling, language handling, permissions, and performance limits should live in explicit services, query builders, API contracts, frontend stores, or deploy configuration.
- Preserve as concepts: flat list APIs, field projection, list/detail response separation, hard query limits, whitelist filters/orderings, index-aware access patterns, frontend table virtualization, and short-lived client cache.

CLAW DB is the source of truth:

- `equity_core.stock_profile`
- `equity_core.icb_industry`
- `equity_core.stock_statements`
- `equity_core.fiintrade_field_catalog`
- `equity_ratios.stock_ratios`
- `market_daily.price_history`
- `market_daily.equity_trading_stats`
- `market_daily.valuation_snapshot`
- `public.intraday_feature_daily`
- `core_macro.*`
- policy/article source selected through `docs/POLICY_CONTENT_SOURCE_PLAN.md`

## Decision Lock

These decisions are locked for implementation. Do not reopen them during task execution unless the user explicitly changes scope.

| Area | Decision |
|---|---|
| MVP boundary | Phase 1 active scope is Market, Company, Screener basic, schema-aware Financial Reports, local/VPS deploy, language/currency framework. Statistics, Macro, Policy, Health score, Dividends, and deep Ownership remain explicit placeholders until their canonical field audits are complete. |
| Currency source | Use VNEngine's existing currency framework: `backend/core/models.py::ExchangeRate`, `backend/core/management/commands/fetch_rates.py`, `backend/core/views.py::ExchangeRateListView`, `frontend/src/lib/store/currencyStore.ts`, and `frontend/src/lib/hooks/useCurrencyFormatter.ts`. Product label may say CNY/RMB; code keeps VNEngine currency code `RMB` mapped to API currency `CNY`. |
| Language code | Follow VNEngine's existing language approach where current data payloads may expose `vn`, `en`, `cn`, `tw`. Product-facing frontend may expose Vietnamese as `vi`, but adapters must map `vi <-> vn` explicitly. Do not mix `vi` and `vn` ad hoc inside components. |
| PostgreSQL index strategy | Inspect indexes on VPS/local canonical tables before adding new ones. If query plans require indexes, create a reviewed SQL ops script using `CREATE INDEX CONCURRENTLY` where possible. User will provide elevated DB permission when needed. Runtime app reads remain read-only. |
| Performance strategy | Use every clean VNEngine-style optimization that applies: flat payloads, field projection, list/detail separation, whitelist filters/orderings, hard limits, DB indexes, React Query cache, table virtualization, memoized table calculations, Nginx static caching, and optional measured backend response caching only after endpoint budgets show need. |
| API safety | Use the clean approach: query contracts, typed errors, parameterized SQL, hard limits, Nginx deploy controls. Middleware must not correct data, rewrite contracts, perform currency/language conversion, or act as the main performance mechanism. |
| Stock overview columns | Start from VNEngine-style stock overview columns: ticker, exchange, multilingual company names, ICB level 1/5 ids and names, 1D/1W/1M/6M/1Y/3Y changes, volume, average 30D volume, market cap, PE, PB, ROE, ROA, and last updated. Map these to CLAW canonical tables only. |
| Reusable VNEngine frontend | Preserve concept/code patterns from `StockTable.tsx`, `useStocks.ts`, `filterStore.ts`, `TopNavBar.tsx`, `currencyStore.ts`, and `useCurrencyFormatter.ts` where they remain clean with CLAW contracts. |
| Rejected VNEngine backend dependencies | Do not reuse VNEngine `norm_*`, old financial tables as canonical source, health scoring SQL dependency, or Docker-only deployment assumptions. |
| Production domain | Use `trading.panstock.com` in deploy docs, Nginx config, allowed hosts, and smoke commands. |
| VNEngine role | VNEngine is legacy scaffold. Keep: Django structure, DRF routing, React shell, UI components, Zustand stores, i18n/currency patterns, build tooling, performance patterns. Replace: VNEngine ORM models as data source, Docker-only deploy. All new code reads from CLAW canonical DB. |
| Health scoring | CLAW-native pipeline. Reads from `stock_ratios`, `stock_statements`, `stock_profile`. 5 pillars, 4 industry schemas, percentile ranking. Score 0.5–5.0. Implemented in `backend/clawdata/health_scoring.py`. |
| Policy content source | Static HTML articles stored in the repository. Metadata: title, language, summary, published_at, policy_area, market_impact_tags, source_links. |
| DB connection (local dev) | SSH tunnel `127.0.0.1:15432` → VPS `127.0.0.1:5432`, DB `openclaw`, user `claw_readonly`. No Docker Compose DB. |
| Test strategy | Only `clawdata` tests (SimpleTestCase, no DB needed). VNEngine ORM tests (`companies`, `financials`, `market`) are legacy — do not run. |

## Product Map

```mermaid
flowchart TB
  root["Trang web phân tích chuyên sâu"]
  root --> market["Thị trường"]
  root --> company["Doanh nghiệp"]
  root --> screener["Bộ lọc"]
  root --> stats["Thống kê"]
  root --> macro["Vĩ mô"]
  root --> policy["Chính sách"]
  root --> integration["Những tích hợp"]

  market --> market_data["Ngành nghề, khung thời gian, chỉ số tài chính ngày"]
  company --> company_data["Hồ sơ, cổ đông, BCTC, sức khỏe, cổ tức"]
  screener --> screener_data["Sàn, ngành, giá, volume, vốn hóa, chỉ số, kỹ thuật"]
  stats --> stats_data["Intraday microstructure, turnover, OBF"]
  macro --> macro_data["Heatmap chỉ số vĩ mô"]
  policy --> policy_data["Bài viết chính sách và tác động thị trường"]
```

## File Structure

Backend:

- `backend/clawdata/queries.py`: canonical SQL read layer and response adapters.
- `backend/clawdata/views.py`: DRF endpoints for CLAW data.
- `backend/clawdata/tests.py`: contract tests for canonical API behavior.
- `backend/clawdata/verified_field_registry.json`: verified field labels from `FIELD_MAPPING_VERIFIED.md`.
- `backend/companies/urls.py`: company/stock endpoints routed to CLAW read layer first.
- `backend/financials/urls.py`: financial endpoints routed to CLAW read layer first.
- `backend/config/settings.py`: direct deploy env vars, DB connection, explicit API safety settings.
- `docs/CLAWDATA_API.md`: API contract reference.
- `docs/CLAW_FINANCIAL_FIELD_AUDIT.md`: financial field mapping audit.
- `docs/CLAW_PERFORMANCE_CONTRACT.md`: endpoint performance contract, index audit, payload-size rules, and frontend rendering rules.
- `docs/DIRECT_VPS_DEPLOY.md`: direct VPS deployment guide.
- `deploy/direct/*.service`, `deploy/direct/*.conf`: systemd and Nginx templates.

Frontend:

- `frontend/src/lib/hooks/useFinancialReports.ts`: canonical financial report types and fetch hook.
- `frontend/src/lib/hooks/useDailyCandles.ts`: canonical price history hook.
- `frontend/src/components/company/FinancialReportTable.tsx`: schema-aware financial table.
- `frontend/src/pages/CompanyDetail.tsx`: Company tab implementation.
- `frontend/src/pages/*`: add or refactor page-level tab routes for Market, Screener, Statistics, Macro, Policy.
- `frontend/src/lib/store/languageStore.ts`: maintain Vietnamese, English, Simplified Chinese, Traditional Chinese translations.
- `frontend/src/lib/store/currencyStore.ts`: maintain selected display currency and available currency metadata using VNEngine's current `VND | RMB | TWD | USD` code set.
- `frontend/src/lib/hooks/useCurrencyFormatter.ts`: format VND source values into VND, USD, RMB/CNY, and TWD.

## Execution Principles

- TDD for behavior changes.
- Backend API contracts must be tested before frontend is adapted.
- Any field mapping must be auditable to source docs or DB metadata.
- DB-heavy endpoints must have hard limits, whitelisted ordering, parameterized SQL, and scoped filters.
- Large table endpoints must use flat payloads and field projection. Do not route Market/Screener list responses through nested serializers or detail serializers.
- List and detail APIs must stay separate. List APIs optimize scan/filter/sort/render; detail APIs may fetch deeper profile, financial, ownership, and chart data.
- Every DB-heavy endpoint must document its expected index path and measured smoke performance in `docs/CLAW_PERFORMANCE_CONTRACT.md`.
- Frontend large tables must use virtualization or bounded row counts, memoized column/row calculations, React Query cache windows around 10 seconds for market lists, and around 5 minutes for reference data.
- Missing product areas should be explicit placeholders with stable routes, not hidden or half-wired.
- Production reads should use a read-only DB role.
- Language support is a product requirement: Vietnamese, English, Simplified Chinese, and Traditional Chinese.
- Currency support is a product requirement: VND, USD, CNY/RMB, and TWD. Code uses VNEngine's existing `RMB` currency key for Chinese yuan, while UI labels may display CNY or RMB consistently by language.
- Currency conversion should happen in a dedicated frontend currency store/formatter using explicit rates and units, not scattered inside table components.
- Currency rates should use VNEngine's existing `ExchangeRate` model, `/api/v1/core/exchange-rates/` endpoint, and `fetch_rates` management command unless that code conflicts with direct PostgreSQL deploy.

---

### Task 1: Baseline and Working-Tree Freeze

**Files:**
- Read: `C:\Users\WE\Projects\TRADINGWEB\git status`
- Read: `C:\Users\WE\Projects\TRADINGWEB\docs\CLAWDATA_API.md`
- Read: `C:\Users\WE\Projects\TRADINGWEB\docs\CLAW_FINANCIAL_FIELD_AUDIT.md`

- [x] **Step 1: Capture current diff**

Run:

```powershell
git status --short
git diff --stat
```

Expected: changes include `backend/clawdata/`, direct deploy files, frontend financial contract files, and docs.

- [x] **Step 2: Run current verification**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py test clawdata --verbosity 2
..\.venv\Scripts\python manage.py check
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run lint
npm run build
```

Expected: backend tests pass, Django check passes, frontend lint passes, build passes with only existing chunk-size warning.

- [x] **Step 3: Create a checkpoint commit when user approves**

Run only after explicit approval:

```powershell
git add .env.vps.example backend/clawdata backend/companies/urls.py backend/config/settings.py backend/financials/urls.py backend/financials/migrations/0008_alter_financialreportvalue_value_decimal.py deploy docs frontend/src/components/company/FinancialReportTable.tsx frontend/src/lib/api/client.ts frontend/src/lib/hooks/useFinancialReports.ts frontend/src/pages/CompanyDetail.tsx scripts/deploy_direct.sh
git commit -m "feat: add claw canonical read layer"
```

Expected: clean checkpoint for the current CLAW canonical read work.

### Task 2: Canonical DB Inventory and Source-of-Truth Register

**Files:**
- Create: `docs/CLAW_CANONICAL_DB_REGISTER.md`
- Modify: `docs/CLAWDATA_API.md`
- Test: `backend/clawdata/tests.py`

- [x] **Step 1: Write DB inventory script command**

Run:

```powershell
$env:PYTHONIOENCODING='utf-8'
@'
import psycopg
conn = psycopg.connect("host=127.0.0.1 port=15432 dbname=openclaw user=claw_readonly password=openclaw")
for schema in ["equity_core", "equity_ratios", "market_daily", "public", "core_macro"]:
    print(f"\n## {schema}")
    for row in conn.execute("""
        select table_name
        from information_schema.tables
        where table_schema=%s
        order by table_name
    """, (schema,)):
        print(row[0])
'@ | ..\.venv\Scripts\python -
```

Expected: table list for canonical schemas without requiring Docker.

- [x] **Step 2: Write source register**

Create `docs/CLAW_CANONICAL_DB_REGISTER.md` with these sections:

```markdown
# CLAW Canonical DB Register

## Principle

TRADINGWEB reads directly from CLAW canonical PostgreSQL tables. VNEngine models are not the source of truth for market, company, financial, intraday, or macro data.

## Current Tables

| Product area | Canonical tables | Status |
|---|---|---|
| Market overview | `equity_core.stock_profile`, `equity_core.icb_industry`, `equity_ratios.stock_ratios`, `market_daily.equity_trading_stats`, `market_daily.valuation_snapshot`, `market_daily.price_history` | active |
| Company profile | `equity_core.stock_profile`, `equity_core.icb_industry` | active |
| Financial reports | `equity_core.stock_statements`, `equity_core.fiintrade_field_catalog`, `equity_ratios.stock_ratios` | active |
| Intraday statistics | `public.intraday_feature_daily` and related public intraday tables | planned |
| Macro | `core_macro.*` | planned |
| Policy | article source not selected | placeholder |
```

- [x] **Step 3: Add a test that financial API does not expose VNEngine norm keys**

In `backend/clawdata/tests.py`, ensure this existing assertion remains:

```python
self.assertNotIn("report_norm_id", item)
for key in item:
    self.assertFalse(key.startswith("norm_"), key)
```

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py test clawdata --verbosity 2
```

Expected: tests pass.

### Task 3: Financial Statement Schema Completion

**Files:**
- Modify: `backend/clawdata/queries.py`
- Modify: `backend/clawdata/tests.py`
- Modify: `backend/clawdata/verified_field_registry.json`
- Modify: `docs/CLAW_FINANCIAL_FIELD_AUDIT.md`
- Modify: `frontend/src/lib/hooks/useFinancialReports.ts`
- Modify: `frontend/src/components/company/FinancialReportTable.tsx`

- [x] **Step 1: Preserve four-schema detection tests**

Keep or add this test in `backend/clawdata/tests.py`:

```python
def test_detects_financial_schema_from_icb_codes(self):
    self.assertEqual(detect_financial_schema("8355", "8350"), "banking")
    self.assertEqual(detect_financial_schema("8777", "8770"), "securities")
    self.assertEqual(detect_financial_schema("8575", "8570"), "insurance")
    self.assertEqual(detect_financial_schema("1353", "1350"), "corporate")
```

- [x] **Step 2: Preserve schema-specific field filtering**

Keep or add this test:

```python
def test_statement_report_filters_fields_by_financial_schema(self):
    rows = [
        {"year": 2026, "period": 1, "field_code": "isa1", "value": Decimal("1"), "label": "Universal"},
        {"year": 2026, "period": 1, "field_code": "isb25", "value": Decimal("2"), "label": "Banking"},
        {"year": 2026, "period": 1, "field_code": "isi51", "value": Decimal("3"), "label": "Insurance"},
        {"year": 2026, "period": 1, "field_code": "iss42", "value": Decimal("4"), "label": "Securities"},
    ]
    banking = build_financial_report_response("BID", "KQKD", rows, term_type=2, financial_schema="banking")
    securities = build_financial_report_response("SSI", "KQKD", rows, term_type=2, financial_schema="securities")
    insurance = build_financial_report_response("BVH", "KQKD", rows, term_type=2, financial_schema="insurance")
    corporate = build_financial_report_response("FPT", "KQKD", rows, term_type=2, financial_schema="corporate")
    self.assertEqual([item["field_code"] for item in banking[0]["values"]], ["isa1", "isb25"])
    self.assertEqual([item["field_code"] for item in securities[0]["values"]], ["isa1", "iss42"])
    self.assertEqual([item["field_code"] for item in insurance[0]["values"]], ["isa1", "isi51"])
    self.assertEqual([item["field_code"] for item in corporate[0]["values"]], ["isa1"])
```

- [x] **Step 3: Verify representative tickers**

Run:

```powershell
$env:PYTHONIOENCODING='utf-8'
$env:SECRET_KEY='dev-secret'
$env:ALLOWED_HOSTS='localhost,127.0.0.1,testserver'
$env:POSTGRES_DB='openclaw'
$env:POSTGRES_USER='claw_readonly'
$env:POSTGRES_PASSWORD='openclaw'
$env:POSTGRES_HOST='127.0.0.1'
$env:POSTGRES_PORT='15432'
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py shell -c "from django.test import Client; c=Client(); tickers=['BID','SSI','BVH','FPT']; 
for ticker in tickers:
    r=c.get(f'/api/v1/financials/reports/?ticker={ticker}&type=BCTT&limit=1&term_type=2')
    data=r.json()
    print(ticker, data[0]['reports']['KQKD']['financial_schema'])"
```

Expected:

```text
BID banking
SSI securities
BVH insurance
FPT corporate
```

- [x] **Step 4: Keep frontend schema badge**

In `frontend/src/components/company/FinancialReportTable.tsx`, keep schema labels:

```typescript
const getFinancialSchemaLabel = (schema: string | undefined, language: 'vi' | 'en' | 'cn' | 'tw'): string => {
    const labels: Record<string, Record<'vi' | 'en' | 'cn' | 'tw', string>> = {
        banking: { vi: 'Ngân hàng', en: 'Banking', cn: '银行', tw: '銀行' },
        securities: { vi: 'Chứng khoán', en: 'Securities', cn: '证券', tw: '證券' },
        insurance: { vi: 'Bảo hiểm', en: 'Insurance', cn: '保险', tw: '保險' },
        corporate: { vi: 'Công ty chung', en: 'Corporate', cn: '一般企业', tw: '一般企業' },
    };
    return labels[schema || '']?.[language] || schema || '';
};
```

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run lint
npm run build
```

Expected: lint and build pass.

### Task 4: Local Backend Deploy-Ready Configuration

**Files:**
- Modify: `.env.vps.example`
- Modify: `backend/config/settings.py`
- Modify: `docs/DIRECT_VPS_DEPLOY.md`
- Modify: `deploy/direct/tradingweb-backend.service`
- Modify: `deploy/direct/nginx.tradingweb.conf`

- [x] **Step 1: Define required production environment variables**

Ensure `.env.vps.example` includes:

```env
SECRET_KEY=change-me
DEBUG=False
ALLOWED_HOSTS=trading.panstock.com,127.0.0.1,localhost
POSTGRES_DB=openclaw
POSTGRES_USER=claw_readonly
POSTGRES_PASSWORD=change-me
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
API_RATE_LIMIT_PER_MINUTE=120
API_MAX_STOCK_OVERVIEW_LIMIT=100
API_MAX_DAILY_CANDLE_LIMIT=500
API_MAX_FINANCIAL_PERIOD_LIMIT=12
EXCHANGERATE_API_KEY=change-me-if-fetch-rates-is-used
```

- [x] **Step 2: Verify local DB env compatibility**

Run:

```powershell
$env:POSTGRES_DB='openclaw'
$env:POSTGRES_USER='claw_readonly'
$env:POSTGRES_PASSWORD='openclaw'
$env:POSTGRES_HOST='127.0.0.1'
$env:POSTGRES_PORT='15432'
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py check
```

Expected: no settings error.

- [x] **Step 3: Smoke test current active endpoints**

Run:

```powershell
$env:PYTHONIOENCODING='utf-8'
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py shell -c "from django.test import Client; c=Client(); paths=['/api/v1/stocks/overview/?limit=2','/api/v1/companies/AAA/','/api/v1/companies/AAA/daily-candles/?limit=3','/api/v1/financials/reports/?ticker=AAA&type=BCTT&limit=1&term_type=2']; 
for path in paths:
    r=c.get(path)
    print(path, r.status_code)"
```

Expected: all active endpoints return `200`.

### Task 4A: CLAW Read Performance Contract

**Files:**
- Create: `docs/CLAW_PERFORMANCE_CONTRACT.md`
- Modify: `backend/clawdata/queries.py`
- Modify: `backend/clawdata/tests.py`
- Modify: `frontend/src/lib/hooks/useStocks.ts`
- Modify: `frontend/src/components/screener/StockTable.tsx`

- [x] **Step 1: Document VNEngine performance concepts to preserve**

Create `docs/CLAW_PERFORMANCE_CONTRACT.md` with:

```markdown
# CLAW Performance Contract

## Preserved VNEngine Concepts

- Flat list APIs for Market and Screener.
- Field projection: select only columns required by the response contract.
- List/detail separation: list responses must not embed financial statements, chart series, ownership trees, or policy content.
- Hard limits: public list endpoints must reject bulk-dump limits.
- Whitelist filters and ordering fields.
- Index-aware access paths for ticker, exchange, industry, report period, and date filters.
- Frontend virtualization for large tables.
- Short-lived client cache for market data and longer cache for reference data.
- Existing VNEngine currency-rate flow through `ExchangeRate`, `fetch_rates`, and `/api/v1/core/exchange-rates/`.
- Nginx static asset caching and optional measured backend response caching after endpoint budgets are recorded.

## Rejected VNEngine Dependencies

- No `norm_*` financial schema dependency.
- No old VNEngine financial tables as source of truth.
- No health scoring SQL dependency until a CLAW-native scoring model exists.
- No middleware-based data correction or performance patching.
```

- [x] **Step 2: Add endpoint budget table**

Append:

```markdown
## Endpoint Budgets

| Endpoint | Max rows | Payload shape | Required access pattern |
|---|---:|---|---|
| `/api/v1/stocks/overview/` | 100 | flat rows | exchange/industry filters, whitelist ordering |
| `/api/v1/companies/{ticker}/daily-candles/` | 500 | flat OHLCV rows | ticker + descending date |
| `/api/v1/financials/reports/` | 12 periods | schema-aware statement groups | ticker + report type + term + period |
| `/api/v1/statistics/intraday/` | 100 | flat verified rows | date + ticker or ranked metric |
| `/api/v1/macro/*` | endpoint-specific | compact heatmap rows | indicator + date |
```

- [x] **Step 3: Lock initial stock overview column contract**

Append:

```markdown
## Stock Overview Initial Columns

Start from VNEngine's stock overview concept, mapped to CLAW canonical tables:

| Field group | Fields |
|---|---|
| Identity | `ticker`, `exchange` |
| Company names | Vietnamese/current DB name, English, Simplified Chinese, Traditional Chinese |
| Industry | ICB level 1 id/name/i18n names, ICB level 5 id/name/i18n names |
| Timeframe performance | `change_1d`, `change_1w`, `change_1m`, `change_6m`, `change_1y`, `change_3y` |
| Liquidity | `volume`, `avg_volume_30d` |
| Valuation and ratios | `market_cap`, `pe_ratio`, `pb_ratio`, `roe`, `roa` |
| Metadata | `last_updated` |

Do not add financial statement rows, ownership trees, article content, or chart series to this list response.
```

- [x] **Step 4: Inspect canonical DB indexes before adding any index**

Run locally first, then repeat on VPS before deploy:

```powershell
$env:PYTHONIOENCODING='utf-8'
cd C:\Users\WE\Projects\TRADINGWEB\backend
@'
import psycopg
conn = psycopg.connect("host=127.0.0.1 port=15432 dbname=openclaw user=claw_readonly password=openclaw")
for schema in ["equity_core", "equity_ratios", "market_daily", "public", "core_macro"]:
    print(f"\n## {schema}")
    for row in conn.execute("""
        select schemaname, tablename, indexname, indexdef
        from pg_indexes
        where schemaname=%s
        order by tablename, indexname
    """, (schema,)):
        print(" | ".join(row))
'@ | ..\.venv\Scripts\python -
```

Record index findings in `docs/CLAW_PERFORMANCE_CONTRACT.md`.

If endpoint smoke performance or `EXPLAIN` shows missing index paths, create a reviewed ops script under:

```text
deploy/direct/sql/001_claw_read_indexes.sql
```

Use `CREATE INDEX CONCURRENTLY` where PostgreSQL allows it. Do not require the runtime read-only app role to create indexes.

- [x] **Step 5: Define cache policy**

Append:

```markdown
## Cache Policy

| Layer | Policy |
|---|---|
| React Query market data | short stale time, starting from VNEngine's 10 second stock-list cache |
| React Query reference data | longer stale time, starting from VNEngine's 5 minute sector/reference cache |
| Currency rates | load through existing VNEngine `/api/v1/core/exchange-rates/`, persist selected currency, refresh rates by `fetch_rates` command |
| Backend API response cache | disabled by default until endpoint timings show need; if enabled, document key, TTL, invalidation, and affected endpoint |
| Nginx cache | cache frontend static assets; do not cache personalized or future authenticated API responses |
```

- [x] **Step 6: Add backend contract tests for projection and limits**

In `backend/clawdata/tests.py`, keep or add tests that assert:

```python
def test_stock_overview_limit_rejects_bulk_dump(self):
    with self.assertRaisesMessage(ValueError, "limit must be between 1 and 100"):
        StockOverviewParams.from_query({"limit": "1000"})

def test_stock_overview_rejects_unknown_ordering(self):
    with self.assertRaisesMessage(ValueError, "unsupported ordering"):
        StockOverviewParams.from_query({"ordering": "updated_at"})
```

- [x] **Step 7: Verify query code uses flat projection**

In `backend/clawdata/queries.py`, Market/Screener read functions must construct rows from explicit column lists, not broad model serializers. The response should contain only fields listed in `docs/CLAWDATA_API.md`.

- [x] **Step 8: Verify frontend table rendering contract**

Market/Screener table components must keep:

```text
virtualized rows or bounded visible rows
memoized column width calculations
memoized row props
centralized currency formatting
React Query cache for fetched lists
```

- [x] **Step 9: Run verification**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py test clawdata --verbosity 2
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run lint
npm run build
```

Expected: backend tests pass, frontend lint/build pass.

### Task 5: Frontend Route Shell and Navigation

**Files:**
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/screener/TopNavBar.tsx`
- Create or modify: `frontend/src/pages/MarketPage.tsx`
- Create or modify: `frontend/src/pages/ScreenerPage.tsx`
- Create or modify: `frontend/src/pages/StatisticsPage.tsx`
- Create or modify: `frontend/src/pages/MacroPage.tsx`
- Create or modify: `frontend/src/pages/PolicyPage.tsx`
- Existing: `frontend/src/pages/CompanyDetail.tsx`
- Modify: `frontend/src/lib/store/languageStore.ts`

- [x] **Step 1: Define route list**

Routes:

```text
/market
/companies/:ticker
/screener
/statistics
/macro
/policy
```

- [x] **Step 2: Add i18n keys for top-level tabs**

Add keys to `languageStore.ts`:

```typescript
'nav.market': { vi: 'Thị trường', en: 'Market', cn: '市场', tw: '市場' }
'nav.company': { vi: 'Doanh nghiệp', en: 'Company', cn: '企业', tw: '企業' }
'nav.screener': { vi: 'Bộ lọc', en: 'Screener', cn: '筛选器', tw: '篩選器' }
'nav.statistics': { vi: 'Thống kê', en: 'Statistics', cn: '统计', tw: '統計' }
'nav.macro': { vi: 'Vĩ mô', en: 'Macro', cn: '宏观', tw: '宏觀' }
'nav.policy': { vi: 'Chính sách', en: 'Policy', cn: '政策', tw: '政策' }
```

- [x] **Step 3: Add explicit `vi <-> vn` adapter boundary**

If existing VNEngine data objects expose Vietnamese text under `vn`, keep that payload shape at the data boundary and map it explicitly:

```typescript
type ProductLanguage = 'vi' | 'en' | 'cn' | 'tw';
type PayloadLanguage = 'vn' | 'en' | 'cn' | 'tw';

export function toPayloadLanguage(language: ProductLanguage): PayloadLanguage {
  return language === 'vi' ? 'vn' : language;
}
```

Components should call this adapter instead of checking both `vi` and `vn` locally.

- [x] **Step 4: Build placeholder pages with clear data status**

Each placeholder page should render a working page shell and a compact status line:

```typescript
export default function MacroPage() {
  return (
    <main className="min-h-screen bg-background text-foreground">
      <TopNavBar />
      <section className="mx-auto max-w-7xl px-4 py-6">
        <h1 className="text-xl font-semibold">Vĩ mô</h1>
        <p className="mt-2 text-sm text-muted-foreground">Đang chuẩn hóa dữ liệu macro từ CLAW canonical DB.</p>
      </section>
    </main>
  );
}
```

Use translated text where `languageStore.ts` already supports it.

- [x] **Step 5: Verify route build**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run lint
npm run build
```

Expected: all routes compile.

### Task 6: Market Page Active Data

**Files:**
- Modify: `backend/clawdata/queries.py`
- Modify: `backend/clawdata/views.py`
- Modify: `backend/companies/urls.py`
- Modify: `frontend/src/pages/MarketPage.tsx`
- Modify: `frontend/src/lib/hooks/*`
- Modify: `docs/CLAW_PERFORMANCE_CONTRACT.md`

- [x] **Step 1: Keep current market overview endpoint**

Current endpoint:

```text
GET /api/v1/stocks/overview/
```

Supported filters:

```text
limit, offset, exchange, sector__code, industry__code,
pe_ratio_min/max, pb_ratio_min/max, market_cap_min/max,
roe_min/max, roa_min/max, ordering
```

- [x] **Step 2: Add focused tests for market overview response**

In `backend/clawdata/tests.py`, keep tests for:

```python
def test_rejects_bulk_dump_limit(self):
    with self.assertRaisesMessage(ValueError, "limit must be between 1 and 100"):
        StockOverviewParams.from_query({"limit": "1000"})
```

and:

```python
def test_maps_frontend_exchange_to_canonical_code(self):
    params = StockOverviewParams.from_query({"exchange": "HOSE"})
    self.assertEqual(params.exchange, "VNINDEX")
```

- [x] **Step 3: Implement frontend market page using overview endpoint**

Market page should include:

```text
Industry/sector stock table
Exchange filter
Ordering by market cap, volume, change, PE, PB, ROE, ROA
Placeholder area for timeframe performance until return-series API is finalized
```

- [x] **Step 4: Enforce list endpoint performance shape**

Market overview must follow:

```text
flat rows
no nested financial statements
no ownership trees
no unbounded exports
limit <= 100
ordering only from documented allowlist
```

Update `docs/CLAW_PERFORMANCE_CONTRACT.md` with the exact selected columns and the DB filters used by this endpoint.

- [x] **Step 5: Smoke test**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py shell -c "from django.test import Client; c=Client(); r=c.get('/api/v1/stocks/overview/?limit=2&exchange=HOSE'); print(r.status_code, r.json()['count'])"
```

Expected: `200` and a positive count.

### Task 7: Company Page Active Data

**Files:**
- Modify: `backend/clawdata/queries.py`
- Modify: `backend/clawdata/views.py`
- Modify: `backend/companies/urls.py`
- Modify: `frontend/src/pages/CompanyDetail.tsx`
- Modify: `frontend/src/components/company/FinancialReportTable.tsx`

- [x] **Step 1: Active company data**

Keep these active endpoints:

```text
GET /api/v1/companies/{ticker}/
GET /api/v1/companies/{ticker}/daily-candles/
GET /api/v1/financials/reports/?ticker={ticker}&type=BCTT
```

- [x] **Step 2: Mark incomplete company subareas as intentional placeholders**

Completed subareas:

```text
Financial health score -> CLAW-native implemented (health_scoring.py, 5 pillars, radar chart)
Dividends -> placeholder (canonical mapping pending)
Deep ownership structure -> placeholder (canonical mapping pending)
```

- [x] **Step 3: Financial reports must stay schema-aware**

Verify four tickers:

```text
BID -> banking
SSI -> securities
BVH -> insurance
FPT -> corporate
```

Use the smoke command from Task 3.

- [x] **Step 4: Frontend build verification**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run lint
npm run build
```

Expected: pass.

### Task 8: Screener API and Page

**Files:**
- Modify: `backend/clawdata/queries.py`
- Modify: `backend/clawdata/views.py`
- Modify: `backend/companies/urls.py`
- Create or modify: `frontend/src/pages/ScreenerPage.tsx`
- Create or modify: `frontend/src/lib/hooks/useStockScreener.ts`
- Modify: `frontend/src/components/screener/StockTable.tsx`
- Modify: `docs/CLAW_PERFORMANCE_CONTRACT.md`

- [x] **Step 1: Reuse stock overview as initial screener backend**

Initial screener should call:

```text
GET /api/v1/stocks/overview/
```

and expose filters for:

```text
exchange
sector/industry code
market cap min/max
PE min/max
PB min/max
ROE min/max
ROA min/max
ordering
```

- [x] **Step 2: Keep unavailable filters disabled**

Unavailable filters:

```text
Technical analysis
Advanced intraday conditions
Dividend filters
```

These should be visible only as disabled controls or omitted until the canonical data source is mapped.

- [x] **Step 3: Test query guard**

Backend test:

```python
def test_rejects_unknown_ordering(self):
    with self.assertRaisesMessage(ValueError, "unsupported ordering"):
        StockOverviewParams.from_query({"ordering": "updated_at"})
```

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py test clawdata --verbosity 2
```

Expected: pass.

- [x] **Step 4: Preserve large-table frontend performance**

Screener table must keep these rendering constraints:

```text
virtualized rows or bounded rows
memoized visible columns
memoized frozen column offsets
memoized row props
centralized currency formatting
no per-cell API calls
```

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run lint
npm run build
```

Expected: pass.

### Task 9: Statistics Page and Intraday Data

**Files:**
- Create: `backend/clawdata/intraday_queries.py`
- Modify: `backend/clawdata/views.py`
- Modify: `backend/companies/urls.py`
- Create or modify: `frontend/src/pages/StatisticsPage.tsx`
- Create or modify: `frontend/src/lib/hooks/useIntradayStatistics.ts`
- Create: `docs/CLAW_INTRADAY_FIELD_AUDIT.md`

- [x] **Step 1: Inventory intraday tables**

Run:

```powershell
$env:PYTHONIOENCODING='utf-8'
cd C:\Users\WE\Projects\TRADINGWEB\backend
@'
import psycopg
conn = psycopg.connect("host=127.0.0.1 port=15432 dbname=openclaw user=claw_readonly password=openclaw")
for row in conn.execute("""
    select table_schema, table_name
    from information_schema.tables
    where table_schema='public' and table_name ilike '%intraday%'
    order by table_name
"""):
    print(row)
'@ | ..\.venv\Scripts\python -
```

- [x] **Step 2: Define minimal intraday statistics endpoint**

Endpoint:

```text
GET /api/v1/statistics/intraday/?date=YYYY-MM-DD&limit=100
```

Response should expose only verified columns from `public.intraday_feature_daily`.

- [x] **Step 3: Add placeholder if mapping is incomplete**

If column mapping is not verified, Statistics page should render:

```text
Intraday microstructure data source detected. Field mapping audit is required before public display.
```

### Task 10: Macro Page

**Files:**
- Create: `backend/clawdata/macro_queries.py`
- Modify: `backend/clawdata/views.py`
- Modify: `backend/companies/urls.py`
- Create or modify: `frontend/src/pages/MacroPage.tsx`
- Create: `docs/CLAW_MACRO_FIELD_AUDIT.md`

- [x] **Step 1: Inventory macro tables**

Run:

```powershell
$env:PYTHONIOENCODING='utf-8'
cd C:\Users\WE\Projects\TRADINGWEB\backend
@'
import psycopg
conn = psycopg.connect("host=127.0.0.1 port=15432 dbname=openclaw user=claw_readonly password=openclaw")
for row in conn.execute("""
    select table_name
    from information_schema.tables
    where table_schema='core_macro'
    order by table_name
"""):
    print(row[0])
'@ | ..\.venv\Scripts\python -
```

- [x] **Step 2: Define macro heatmap contract**

Initial response:

```json
{
  "groups": [
    {
      "name": "Inflation",
      "items": [
        {"code": "cpi", "label": "CPI", "value": 3.2, "unit": "%", "period": "2026-05"}
      ]
    }
  ]
}
```

- [x] **Step 3: Keep page placeholder until field audit is complete**

Macro page should display a heatmap frame with a data audit status panel.

### Task 11: Policy Page

**Files:**
- Create or modify: `frontend/src/pages/PolicyPage.tsx`
- Create: `docs/POLICY_CONTENT_SOURCE_PLAN.md`

- [x] **Step 1: Define content source decision**

Write `docs/POLICY_CONTENT_SOURCE_PLAN.md` with:

```markdown
# Policy Content Source Plan

## Initial state

Policy page is a placeholder. No unsourced policy claims should be published.

## Acceptable future sources

- Curated Markdown/MDX files in repo
- Admin-managed CMS
- Database-backed article table

## Required article metadata

- title
- language
- summary
- published_at
- policy_area
- market_impact_tags
- source_links
```

- [x] **Step 2: Build placeholder page**

Policy page renders HTML article listing with sample articles, metadata display, and 4-language support.

### Task 12: Multilingual Coverage

**Files:**
- Modify: `frontend/src/lib/store/languageStore.ts`
- Modify: all new page files under `frontend/src/pages/`

- [x] **Step 1: Add translation keys for every top-level tab**

Required keys:

```text
nav.market
nav.company
nav.screener
nav.statistics
nav.macro
nav.policy
```

- [x] **Step 2: Add translation keys for placeholder statuses**

Required keys:

```text
status.mappingInProgress
status.auditRequired
status.policySourcePending
```

- [x] **Step 3: Verify four-language coverage on main nav**

Run app locally and inspect nav in:

```text
vi
en
cn
tw
```

Expected: top-level navigation displays translated labels in Vietnamese, English, Simplified Chinese, and Traditional Chinese. English is a first-class language, not a fallback-only state.

### Task 13: Currency Display and Conversion

**Files:**
- Modify: `frontend/src/lib/store/currencyStore.ts`
- Modify: `frontend/src/lib/hooks/useCurrencyFormatter.ts`
- Modify: `backend/core/models.py`
- Modify: `backend/core/views.py`
- Modify: `backend/core/management/commands/fetch_rates.py`
- Modify: `frontend/src/pages/CompanyDetail.tsx`
- Modify: financial report and market table components that display monetary values
- Modify: `docs/CLAWDATA_API.md`

- [x] **Step 1: Define canonical source currency**

Document and enforce:

```text
CLAW DB monetary values remain canonical in source units, normally VND or raw DB units.
Backend endpoints return value, unit, and source_unit without silently converting.
Frontend display conversion is explicit and reversible.
```

- [x] **Step 2: Define supported display currencies**

Required display currencies:

```text
VND
USD
RMB (UI label: CNY/RMB)
TWD
```

Currency metadata must include code, localized label, symbol, decimal policy, and rate source. Keep VNEngine's current API/store code `RMB`; `fetch_rates.py` maps stored `RMB` to API currency `CNY`.

- [x] **Step 3: Centralize conversion**

All currency conversion must go through `currencyStore` and `useCurrencyFormatter`.

Do not convert monetary values inside individual table cells, page components, or ad hoc helper functions. Components pass `{ value, sourceUnit, magnitude }` to the formatter and render the returned display string.

- [x] **Step 4: Make exchange rates auditable**

Use VNEngine's existing `ExchangeRate` model and `/api/v1/core/exchange-rates/` endpoint. Rates are updated through `fetch_rates.py` using `EXCHANGERATE_API_KEY`; if the key is unavailable in local development, document a temporary seed command or fixture in `docs/CLAWDATA_API.md`. No implicit conversion constants in components.

- [x] **Step 5: Verify display behavior**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run lint
npm run build
```

Expected: changing display currency updates market/company/financial monetary values without changing raw API payload semantics.

### Task 14: Clean API Safety and Transport Controls

**Files:**
- Modify: `backend/config/settings.py`
- Modify: `backend/clawdata/queries.py`
- Modify: `backend/clawdata/views.py`
- Modify: `frontend/src/lib/api/client.ts`
- Modify: `deploy/direct/nginx.tradingweb.conf`
- Modify: `docs/CLAWDATA_API.md`
- Modify: `docs/CLAW_PERFORMANCE_CONTRACT.md`

- [x] **Step 1: Keep safety in explicit contracts**

Safety controls must be implemented as explicit contracts:

```text
parameter allowlists
hard endpoint limits
typed response/error envelopes
parameterized SQL
direct deploy rate limits
documented endpoint budgets
```

Middleware is allowed only for narrow transport concerns. It must not be used to patch data correctness, language handling, currency handling, permissions, field filtering, or query performance.

- [x] **Step 2: Keep hard endpoint limits**

Limits:

```text
stocks overview <= 100
daily candles <= 500
financial report periods <= 12
```

- [x] **Step 3: Keep frontend client typed and predictable**

Frontend API client must handle typed backend errors:

```json
{"error": {"code": "invalid_parameter", "message": "..."}}
```

No component should implement API retry, throttling, or response normalization locally.

- [x] **Step 4: Configure deploy-level crawl friction**

Use Nginx and deploy configuration for broad transport controls:

```text
rate limiting
request body size limits
cache headers for static assets
noindex during staging
access logs suitable for abuse review
```

This is not a security boundary for financial data correctness. Correctness remains in query services and typed contracts.

- [x] **Step 5: Verify performance contract before deploy**

Run DB/API smoke calls for the high-volume endpoints and record the measured result in `docs/CLAW_PERFORMANCE_CONTRACT.md`:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py shell -c "from django.test import Client; c=Client(); import time; paths=['/api/v1/stocks/overview/?limit=100','/api/v1/companies/FPT/daily-candles/?limit=500','/api/v1/financials/reports/?ticker=FPT&type=BCTT&limit=12&term_type=2']; 
for path in paths:
    t=time.perf_counter()
    r=c.get(path)
    print(path, r.status_code, round((time.perf_counter()-t)*1000, 2), 'ms')"
```

Expected: all return `200`; any endpoint slower than the documented budget must be investigated before public deploy.

### Task 15: Direct VPS Deployment

**Files:**
- Modify: `docs/DIRECT_VPS_DEPLOY.md`
- Modify: `deploy/direct/tradingweb-backend.service`
- Modify: `deploy/direct/nginx.tradingweb.conf`
- Modify: `scripts/deploy_direct.sh`

- [x] **Step 1: Production DB assumption**

Document:

```text
PostgreSQL is installed directly on VPS, not through Docker.
TRADINGWEB connects through POSTGRES_HOST/POSTGRES_PORT using read-only role for canonical reads.
```

- [x] **Step 2: Backend systemd service**

Service should run Gunicorn from:

```text
/opt/tradingweb
```

with env file:

```text
/etc/tradingweb/backend.env
```

- [x] **Step 3: Nginx routing**

Nginx should serve:

```text
server_name trading.panstock.com;
/api/ -> backend Gunicorn
/ -> frontend dist from /opt/tradingweb/frontend/dist
```

- [ ] **Step 4: Deploy smoke commands** *(pending: VPS deploy execution)*

On VPS:

```bash
curl -sS https://trading.panstock.com/api/v1/core/health/
curl -sS "https://trading.panstock.com/api/v1/stocks/overview/?limit=1"
curl -sS "https://trading.panstock.com/api/v1/financials/reports/?ticker=FPT&type=BCTT&limit=1&term_type=2"
```

Expected: health OK, stock overview JSON, financial reports JSON.

### Task 16: Final Readiness Gate

**Files:**
- Read: all docs listed above
- Run: backend and frontend verification

- [ ] **Step 1: Run backend verification** *(pending: VPS deploy)*

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py test clawdata --verbosity 2
..\.venv\Scripts\python manage.py check
```

- [ ] **Step 2: Run frontend verification** *(pending: VPS deploy)*

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm run lint
npm run build
```

- [ ] **Step 3: Run DB smoke** *(pending: VPS deploy)*

```powershell
$env:PYTHONIOENCODING='utf-8'
cd C:\Users\WE\Projects\TRADINGWEB\backend
..\.venv\Scripts\python manage.py shell -c "from django.test import Client; c=Client(); paths=['/api/v1/stocks/overview/?limit=2','/api/v1/companies/FPT/','/api/v1/companies/FPT/daily-candles/?limit=5','/api/v1/financials/reports/?ticker=FPT&type=BCTT&limit=1&term_type=2']; 
for path in paths:
    r=c.get(path)
    print(path, r.status_code)"
```

Expected: all return `200`.

- [ ] **Step 4: Human review** *(pending: VPS deploy)*

Review these documents before deploy:

```text
docs/CLAW_CANONICAL_DB_REGISTER.md
docs/CLAWDATA_API.md
docs/CLAW_PERFORMANCE_CONTRACT.md
docs/CLAW_FINANCIAL_FIELD_AUDIT.md
docs/DIRECT_VPS_DEPLOY.md
docs/POLICY_CONTENT_SOURCE_PLAN.md
```

## Current Known Gaps

| Area | Status | Treatment |
|---|---|---|
| Financial reports | active, schema-aware, verified-file gated | continue improving labels/units |
| Market overview | active | expand timeframe performance after return-series API contract is defined |
| Company profile | active with CLAW-native health scoring | dividends/deep ownership need canonical mapping |
| Health score | **CLAW-native implemented** (`health_scoring.py`) | 5 pillars, 4 industry schemas, percentile ranking, radar chart |
| Screener | active, reuses stock overview | advanced technical filters require a canonical technical-signal source |
| Statistics | **active frontend** with sortable table, date selector | intraday field semantics audit status displayed; no rankings/colors in Phase 1 |
| Macro | **active frontend** with grouped indicator cards | no heatmap colors/direction scoring until macro audit approved |
| Policy | **active frontend** with HTML article system | content is sample articles; real policy content needs editorial workflow |
| Currency display | implemented | centralized VND/USD/RMB(CNY)/TWD formatting and auditable rates |
| Performance contract | documented | flat APIs, projection, limits, index audit, cache, and virtualization |
| Dividends | placeholder | canonical mapping from CLAW DB not yet done |
| Deep ownership | placeholder | canonical mapping from CLAW DB not yet done |
| VPS deploy | config ready | pending: actual deploy to `trading.panstock.com` |
| VNEngine ORM cleanup | legacy | models exist in code but are not source of truth; cleanup is optional |

## Progress Snapshot - 2026-06-03 (Post-Teamwork)

- CLAW canonical read layer is active for all product areas: stock overview, company detail, daily candles, schema-aware financial reports, intraday statistics, macro heatmap, and health scoring.
- VNEngine is confirmed legacy scaffold. All new data reads go through `backend/clawdata/` module with raw SQL against CLAW canonical tables.
- Statistics page built with sortable data table, date selector, and audit status indicator. No rankings/colors in Phase 1 per `CLAW_INTRADAY_FIELD_AUDIT.md`.
- Macro page built with grouped indicator cards. No heatmap colors/direction scoring per `CLAW_MACRO_FIELD_AUDIT.md`.
- Policy page built with static HTML article system and sample content.
- CLAW-native health scoring pipeline implemented: reads from `stock_ratios`/`stock_statements`/`stock_profile`, 5 pillars, 4 industry schemas, percentile ranking, score 0.5–5.0.
- Test gap fixes implemented as `SimpleTestCase` in `clawdata/tests.py` (75/75 pass, 0.008s, no DB needed).
- Deploy configuration ready for `trading.panstock.com`: Nginx, systemd, deploy script, env template, step-by-step guide.
- Four product languages wired: Vietnamese, English, Simplified Chinese, and Traditional Chinese.
- Currency display framework supports VND, USD, RMB/CNY, and TWD through the existing VNEngine exchange-rate flow.
- Local development uses SSH tunnel to CLAW DB (`127.0.0.1:15432` → VPS `5432`, DB `openclaw`).
- Verification: `npm run build` (2,530 modules, zero errors), `clawdata` tests (75/75 pass).

### Remaining for production:

1. Commit and push all teamwork changes.
2. Deploy to `trading.panstock.com` VPS following `docs/DIRECT_VPS_DEPLOY.md`.
3. Run smoke tests on VPS (Task 16).
4. SSL setup via Certbot.
5. Optional: audit intraday/macro fields for Phase 2 color/direction display.

## Self-Review

- Scope coverage: covers VNEngine-as-legacy-scaffold, CLAW DB as sole canonical source, all 6 product tabs active, CLAW-native health scoring, local/VPS deploy readiness, four languages, four display currencies, clean API contracts, and DB performance priority.
- Placeholder scan: only dividends and deep ownership remain as intentional product placeholders with source-audit conditions.
- Type consistency: uses `financial_schema`, `field_code`, `label`, `unit`, `verified_status`, and canonical endpoint names consistently.
- Performance consistency: preserves VNEngine performance concepts without preserving VNEngine financial schema dependencies.
- Architecture clarity: VNEngine is scaffold only; CLAW is canonical; no VNEngine ORM tests run.
