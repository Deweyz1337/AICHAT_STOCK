# TradingWeb TradingAgents VN AI Analysis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a full-scope VN-equities-only AI analysis workflow in TradingWeb that runs TradingAgents in Celery, reads market/news/financial/rules data from VN sources, and computes LLM usage/cost from TradingWeb PostgreSQL tables.

**Architecture:** TradingWeb owns authentication, API contracts, persistence, quota, cost accounting, history comparison, memory resolution, VN news ingestion/cache, and the React UI. TradingWeb vendors the integration-specific TradingAgents package under `backend/vendor/tradingagents`, so GitHub Actions deploys one repository to the VPS. Celery workers run the vendored TradingAgents package outside web requests with a fresh per-run config and PostgreSQL-backed usage callback; TradingAgents receives a `claw` data vendor plus prefetched TradingWeb news rows for report assembly.

**Tech Stack:** Django 6.0.1, DRF 3.16.1, PostgreSQL via psycopg 3.3, Redis, Celery 5, React 19.2, Vite 7.2, TanStack Query 5.90, TradingAgents 0.3.1, LangChain callbacks, pandas, stockstats, feedparser.

## Implementation Status - 2026-07-08

Current repository state:

- Merged locally into `main`.
- Main commits:
  - `e860f5c feat: integrate TradingAgents VN AI analysis`
  - `73dcd55 test: include TradingAgents VN adapter coverage`
- `main` is ahead of `origin/main` by 2 commits.
- The plan document itself is currently a local planning artifact and was not part of those feature commits.

Task status:

- [x] Task 0: Vendor TradingAgents into TradingWeb.
- [x] Task 1: Backend `aiagents` app and persistence.
- [x] Task 2: Backend API contract and authorization.
- [x] Task 3: Celery bootstrap and idempotent task shell.
- [x] Task 4: Internal LLM usage and cost ledger.
- [x] Task 4A: CLAW AI service boundary.
- [x] Task 5: TradingAgents config isolation and CLAW adapter.
- [x] Task 5A: Full VN data enrichment adapter.
- [x] Task 5B: TradingWeb VN news sources, cache, and prefetch.
- [x] Task 6: Vendor-aware snapshot, identity, returns, and memory hooks.
- [x] Task 7: TradingWeb runtime bridge to real TradingAgents.
- [x] Task 8: Frontend API hooks and polling.
- [x] Task 9: Company AI Analysis tab UI.
- [x] Task 9A: History comparison and memory resolution.
- [ ] Task 10: Admin, deployment, runbooks, and acceptance verification is PARTIAL.

Task 10 completed points:

- [x] Admin models registered in `backend/aiagents/admin.py`.
- [x] AI Celery worker systemd unit created at `deploy/direct/tradingweb-celery-ai.service`.
- [x] `.env.vps.example`, `.env.example`, and `.env.prod.example` include AI/Celery/TradingAgents settings.
- [x] `scripts/deploy_direct.sh` installs vendored TradingAgents and restarts the AI worker when enabled.
- [x] GitHub Actions deploy workflow added at `.github/workflows/deploy-vps.yml`.
- [x] CI updated to install vendored TradingAgents and include `aiagents` tests.

Task 10 not completed / not verified:

- [ ] `docs/LOCAL_DEV_RUNBOOK.md` was not updated with AI worker local commands.
- [ ] `docs/DIRECT_VPS_DEPLOY.md` was not updated with AI worker production notes.
- [ ] Default local `python manage.py test aiagents -v 2` was not verified against the configured local PostgreSQL because local PostgreSQL was not reachable; verification used an isolated SQLite runner with `clawdata` migrations disabled.
- [ ] Manual end-to-end flow was not verified: Redis + Django + Celery worker + authenticated browser + real CLAW data + real LLM run.
- [ ] VPS/systemd runtime was not verified.
- [ ] No push to `origin/main` has been performed.

Verification completed after merge to `main`:

- [x] `python manage.py check` from `backend` passed.
- [x] `aiagents.tests` passed: 21 tests via isolated SQLite runner.
- [x] Vendored TradingAgents tests passed: 15 tests.
- [x] `npm run build` from `frontend` passed.

Known follow-up before customer use:

- [ ] Run actual local smoke test with Redis and Celery queue `aiagents`.
- [ ] Seed at least one `ai_llm_model_prices` row for the configured provider/model.
- [ ] Confirm production DB role can write Django app tables and read CLAW schemas.
- [ ] Push `main` to GitHub only after choosing the deployment timing.

## Global Constraints

- Scope is Vietnam-listed equities only; every customer API run uses `market = "VN"` and `asset_type = "stock"`.
- Development happens locally; production deploy goes through GitHub Actions over SSH to the direct VPS `ubuntu@23.142.84.61`.
- Production PostgreSQL is on the VPS and remains the source of truth. Local commands must not apply schema migrations to the VPS database except through the controlled deploy path.
- Production secrets and DB credentials stay in `/etc/tradingweb/backend.env` on the VPS; GitHub Actions stores SSH deploy secrets only.
- The production app/worker role must write TradingWeb-owned app tables and read CLAW canonical schemas. A pure `claw_readonly` role cannot run this feature because analysis runs, usage, news cache, and memory rows are written by the application.
- TradingAgents code used by production lives in `backend/vendor/tradingagents` inside the TradingWeb repository. Do not deploy a separate `/opt/tradingagents` checkout.
- Do not add paid tracing products or paid trace environment variables; usage and cost are calculated from PostgreSQL records.
- Do not fall back to yfinance, FRED, Polymarket, or international vendors for customer-facing VN runs.
- TradingWeb `backend/clawdata` is the active read layer for market, company, fundamental, financial statement, event, dividend, money-flow, foreign-room, and benchmark data.
- VN news is required and must combine CLAW corporate events, CLAW news-like data when available, and adapted Vietnamese RSS source code from `C:\Users\WE\PyCharmMiscProject\news_bot\` ported into `backend/aiagents/news_sources.py` with source URL, source name, publish date, language/region filtering, cache, and stale-date guard. `news_bot` is a source-code donor only; do not run it as a separate service or import its `.env`, Telegram, Firestore, Flask, YouTube, Gemini scoring, or digest modules into customer analysis.
- News must be split by responsibility: `news_sources.py` fetches raw attributed rows, `news_normalization.py` cleans/scores/dedupes, and `news_cache.py` persists the exact rows used by the run.
- Vendored TradingAgents must call TradingWeb through stable boundaries only: `clawdata.ai_services` for CLAW data and `vn_news.prefetched_rows` for news. It must not read a separate `.env`, fetch RSS/news, or write customer results under `backend/vendor/tradingagents`.
- Multi-user config isolation and VN no-international-fallback must be tested, not just documented.
- VN financial enrichment is required and must render KQKD, CDKT, LCTT, CSTC, VND unit/scale, fiscal period, schema, field codes, and CLAW ratio methodology.
- VN technical indicators are required and must be calculated from CLAW OHLCV with the same indicator names used by TradingAgents `get_indicators`.
- VN market rules are required in prompt context and report caveats: T+2 settlement, HOSE/HNX/UPCOM price limits, ATO/ATC, VND currency, trading sessions, and foreign-room constraints.
- User-facing output language must follow `accounts.User.preferred_language` via an explicit mapping from `vi/en/cn/tw` to TradingAgents language names.
- Every completed result must persist structured report sections and support same-ticker history comparison.
- Every completed result must create pending memory; a scheduled job must resolve realized returns after the configured holding period.
- AI endpoints must require `IsAuthenticated`; the existing global `AllowAny` default must not apply to this app.
- No automatic order execution, broker integration, portfolio mutation, or personalized investment promise is in scope.
- A disclaimer acceptance is required before the first run for the current disclaimer version.
- Polling is the initial frontend transport; SSE/WebSocket delivery is not part of this plan.
- Each Celery task must reset TradingAgents global config before creating `TradingAgentsGraph`.
- Store secrets only in environment variables; never persist API keys, DB URLs, or provider credentials in `config_snapshot`, API responses, task errors, or customer-visible logs.
- Use ASCII for new files unless editing an existing file that already contains non-ASCII text.

---

## Existing Codebase Facts

- TradingWeb backend root: `C:\Users\WE\Projects\TRADINGWEB\backend`.
- TradingWeb frontend root: `C:\Users\WE\Projects\TRADINGWEB\frontend`.
- Vendored TradingAgents target root: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents`.
- Current local TradingAgents source donor: `C:\Users\WE\PyCharmMiscProject\TradingAgents\TradingAgents`; copy the audited integration version into `backend/vendor/tradingagents` before implementation.
- News source donor: `C:\Users\WE\PyCharmMiscProject\news_bot`; port only source/feed/filter ideas into TradingWeb `backend/aiagents/news_sources.py`.
- Production TradingWeb root is `/opt/tradingweb` on the VPS; production env file is `/etc/tradingweb/backend.env`.
- Existing deploy convention is direct VPS deploy via `scripts/deploy_direct.sh`; `.github/workflows/ci.yml` currently runs CI only and does not deploy production.
- Production database is VPS PostgreSQL on `127.0.0.1:5432` from the server perspective. Local development may use a tunnel for read checks, but production migrations are a deploy concern.
- Django apps are registered in `backend/config/settings.py`; add `aiagents.apps.AiagentsConfig` after `policies.apps.PoliciesConfig`.
- API v1 routes are included in `backend/config/urls.py`; add `path('ai/', include('aiagents.urls'))`.
- Redis is already configured as `REDIS_URL`; reuse it for the Celery broker.
- There is no tenant model in `accounts`; initial tenant isolation uses `tenant_key = f"user:{user.pk}"`.
- Company detail is a tabbed workspace in `frontend/src/pages/CompanyDetail.tsx`.
- Company tabs are defined in `frontend/src/pages/company/companyTabsModel.ts` and labels in `frontend/src/pages/company/CompanyOverviewHeader.tsx`.
- Frontend API calls use `frontend/src/lib/api/client.ts`.
- The vendored TradingAgents package already has a vendor router in `tradingagents/dataflows/interface.py`.
- The vendored TradingAgents package still has direct yfinance paths in `tradingagents/graph/trading_graph.py`, `tradingagents/dataflows/market_data_validator.py`, and identity helpers.

## File Structure

### TradingWeb Backend

- Create `backend/aiagents/__init__.py`: Django app package marker.
- Create `backend/aiagents/apps.py`: app config.
- Create `backend/aiagents/models.py`: analysis run, event, result, usage, model price, disclaimer acceptance, and memory tables.
- Create `backend/aiagents/serializers.py`: request and response serializers for AI endpoints.
- Create `backend/aiagents/costing.py`: model price lookup and cost calculation.
- Create `backend/aiagents/callbacks.py`: LangChain callback that writes `AnalysisUsage`.
- Create `backend/aiagents/language.py`: map TradingWeb language codes to TradingAgents language names.
- Create `backend/aiagents/reporting.py`: assemble structured report sections and markdown.
- Create `backend/aiagents/news_sources.py`: TradingWeb-owned VN RSS source registry, fetchers, ticker relevance, stale-date filtering, and deduplication ported from `news_bot`.
- Create `backend/aiagents/news_normalization.py`: clean titles/summaries, parse dates, score relevance, set source quality, stale flags, and deduplicate normalized rows.
- Create `backend/aiagents/news_cache.py`: cache and normalize VN news items for analysis runs.
- Create `backend/aiagents/services.py`: create/list/read runs, dispatch tasks, serialize final reports, tenant helpers.
- Create `backend/aiagents/runtime.py`: TradingAgents import/config bridge.
- Create `backend/aiagents/tasks.py`: Celery task state machine.
- Create `backend/aiagents/urls.py`: app URL routes.
- Create `backend/aiagents/views.py`: DRF views.
- Create `backend/aiagents/admin.py`: Django admin registration for run/usage/price inspection.
- Create `backend/aiagents/tests.py`: Django unit/API/Celery shell tests.
- Create `backend/aiagents/management/commands/seed_llm_prices.py`: load provider/model prices from JSON into PostgreSQL.
- Create `backend/clawdata/ai_services.py`: stable AI-facing service boundary over existing CLAW query helpers.
- Modify `backend/clawdata/tests.py`: tests for `clawdata.ai_services` wrappers used by TradingAgents.
- Create `backend/aiagents/management/commands/resolve_ai_memory.py`: resolve pending realized returns after holding period.
- Create `backend/config/celery.py`: Celery app bootstrap.
- Modify `backend/config/__init__.py`: expose Celery app.
- Modify `backend/config/settings.py`: add app, Celery settings, AI settings, logging category.
- Modify `backend/config/urls.py`: mount `/api/v1/ai/`.
- Modify `backend/requirements.txt`: add Celery and callback runtime dependencies.
- Create `backend/vendor/tradingagents/`: vendored TradingAgents package committed inside TradingWeb.
- Modify `.github/workflows/ci.yml`: run AI app tests once the app exists.
- Create `.github/workflows/deploy-vps.yml`: deploy TradingWeb to the direct VPS over SSH after CI succeeds.
- Modify `scripts/deploy_direct.sh`: install AI dependencies, apply migrations on the VPS, and restart backend plus AI worker services.
- Modify `.env.example` and `.env.prod.example`: add Celery and AI settings.
- Modify `.env.vps.example`: add Redis, Celery, AI model, and production TradingAgents path settings.
- Modify `docs/LOCAL_DEV_RUNBOOK.md`: add local worker commands.
- Create `deploy/direct/tradingweb-celery-ai.service`: production worker service.

### TradingWeb Frontend

- Create `frontend/src/lib/api/aiAnalysis.ts`: typed API client for AI analysis.
- Create `frontend/src/lib/hooks/useAiAnalysis.ts`: TanStack Query hooks and polling rules.
- Create `frontend/src/pages/company/CompanyAiAnalysisSection.tsx`: AI tab UI.
- Create `frontend/src/pages/company/CompanyAiAnalysisComparison.tsx`: side-by-side comparison of recent analyses.
- Modify `frontend/src/pages/company/companyTabsModel.ts`: add `ai` tab id.
- Modify `frontend/src/pages/company/CompanyOverviewHeader.tsx`: add AI tab labels.
- Modify `frontend/src/pages/CompanyDetail.tsx`: render `CompanyAiAnalysisSection`.

### Vendored TradingAgents

- Create `backend/vendor/tradingagents/README.vendor.md`: documents source donor, vendoring rules, and deployment path.
- Create `backend/vendor/tradingagents/tradingagents/dataflows/claw_adapter.py`: dynamic TradingWeb CLAW adapter.
- Create `backend/vendor/tradingagents/tradingagents/dataflows/vn_news_adapter.py`: render prefetched TradingWeb news and corporate-event rows.
- Create `backend/vendor/tradingagents/tradingagents/dataflows/vn_market_rules.py`: market-rule context renderer.
- Modify `backend/vendor/tradingagents/pyproject.toml`: keep vendored package metadata and dependency declarations.
- Modify `backend/vendor/tradingagents/tradingagents/dataflows/interface.py`: register `claw` vendor for VN-compatible tool methods.
- Modify `backend/vendor/tradingagents/tradingagents/dataflows/config.py`: add reset/replace config helper.
- Modify `backend/vendor/tradingagents/tradingagents/dataflows/market_data_validator.py`: load OHLCV through configured vendor.
- Modify `backend/vendor/tradingagents/tradingagents/agents/utils/agent_utils.py`: resolve instrument identity through configured vendor when available.
- Modify `backend/vendor/tradingagents/tradingagents/graph/trading_graph.py`: use config reset, VN benchmark, vendor-aware returns, and optional external memory backend.
- Create tests under `backend/vendor/tradingagents/tests/`.

## API Contract

- `POST /api/v1/ai/analyses/`: create a run; returns `202`.
- `GET /api/v1/ai/analyses/?ticker=VNM`: list current user's runs.
- `GET /api/v1/ai/analyses/{run_id}/`: get status and summary metadata.
- `GET /api/v1/ai/analyses/{run_id}/events/`: get progress events.
- `GET /api/v1/ai/analyses/{run_id}/result/`: get completed report.
- `GET /api/v1/ai/disclaimer/`: get current disclaimer version and acceptance state.
- `POST /api/v1/ai/disclaimer/accept/`: record current user's acceptance.

Response envelope for create:

```json
{
  "id": "00000000-0000-0000-0000-000000000000",
  "status": "queued",
  "ticker": "VNM",
  "market": "VN",
  "analysis_date": "2026-07-07",
  "poll_url": "/api/v1/ai/analyses/00000000-0000-0000-0000-000000000000/"
}
```

## Task 0: Vendor TradingAgents Into TradingWeb

**Files:**
- Create: `backend/vendor/tradingagents/`
- Create: `backend/vendor/tradingagents/README.vendor.md`
- Modify: `backend/requirements.txt`
- Modify: `.gitignore` if it currently ignores `backend/vendor/`.

**Interfaces:**
- Produces: vendored Python package importable as `tradingagents`.
- Consumes: local source donor `C:\Users\WE\PyCharmMiscProject\TradingAgents\TradingAgents`.

- [ ] **Step 1: Copy the audited TradingAgents source into TradingWeb**

Run from `C:\Users\WE\Projects\TRADINGWEB` in PowerShell:

```powershell
if (Test-Path "backend\vendor\tradingagents") {
    throw "backend\vendor\tradingagents already exists. Inspect it before replacing."
}
New-Item -ItemType Directory -Force "backend\vendor" | Out-Null
Copy-Item -Recurse "C:\Users\WE\PyCharmMiscProject\TradingAgents\TradingAgents" "backend\vendor\tradingagents"
Get-ChildItem "backend\vendor\tradingagents" -Force -Recurse -Directory |
    Where-Object { $_.Name -in ".git", ".venv", "__pycache__", ".pytest_cache", "results", "worklog" } |
    Remove-Item -Recurse -Force
```

Expected: `backend\vendor\tradingagents\pyproject.toml` and `backend\vendor\tradingagents\tradingagents\__init__.py` exist.

- [ ] **Step 2: Add vendoring note**

Create `backend/vendor/tradingagents/README.vendor.md`:

```markdown
# Vendored TradingAgents

This directory contains the TradingWeb-owned TradingAgents integration package.
Production imports this package from `/opt/tradingweb/backend/vendor/tradingagents`.

Rules:
- Do not deploy a separate `/opt/tradingagents` checkout for customer AI analysis.
- Keep TradingWeb-specific CLAW, VN market, and prefetched-news behavior here.
- Keep RSS/news ingestion in `backend/aiagents/news_sources.py`; this package only renders prefetched rows from config.
- When refreshing from the upstream TradingAgents donor repo, review diffs before replacing local integration changes.
```

- [ ] **Step 3: Install vendored package in local backend env**

Run from `C:\Users\WE\Projects\TRADINGWEB\backend`:

```bash
pip install -e ./vendor/tradingagents
python -c "import tradingagents; print(tradingagents.__file__)"
```

Expected: output path starts with `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents`.

- [ ] **Step 4: Make deploy install the vendored package**

Do not add a local Windows path to `backend/requirements.txt`. The deploy script will install the vendored package with an absolute VPS path in Task 10:

```bash
"$APP_DIR/.venv/bin/pip" install -e "$APP_DIR/backend/vendor/tradingagents" --quiet
```

For CI, add the same editable install with the relative path from the backend working directory:

```bash
pip install -e ./vendor/tradingagents
```

- [ ] **Step 5: Verify Git will include the vendored package**

Run from `C:\Users\WE\Projects\TRADINGWEB`:

```bash
git check-ignore -v backend/vendor/tradingagents/pyproject.toml
git status --short backend/vendor/tradingagents | head
```

Expected: `git check-ignore` prints nothing, and `git status` shows vendored files as untracked or tracked.

- [ ] **Step 6: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/vendor/tradingagents backend/requirements.txt .gitignore
git commit -m "chore: vendor TradingAgents for TradingWeb AI analysis"
```

## Task 1: Backend AI App and Persistence

**Files:**
- Create: `backend/aiagents/__init__.py`
- Create: `backend/aiagents/apps.py`
- Create: `backend/aiagents/models.py`
- Create: `backend/aiagents/tests.py`
- Modify: `backend/config/settings.py`

**Interfaces:**
- Produces: model classes `AnalysisRun`, `AnalysisEvent`, `AnalysisResult`, `AnalysisUsage`, `LlmModelPrice`, `AnalysisDisclaimerAcceptance`, `AnalysisNewsItem`, `AgentMemoryEntry`.
- Produces: `tenant_key_for_user(user) -> str`.
- Consumes: `settings.AUTH_USER_MODEL`.

- [ ] **Step 1: Write failing model tests**

Add this to `backend/aiagents/tests.py`:

```python
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from aiagents.models import (
    AnalysisRun,
    AnalysisUsage,
    LlmModelPrice,
    tenant_key_for_user,
)


User = get_user_model()


class AiAgentModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="ai@example.com",
            username="aiuser",
            password="StrongPass123!",
        )

    def test_tenant_key_defaults_to_user_scope(self):
        self.assertEqual(tenant_key_for_user(self.user), f"user:{self.user.pk}")

    def test_analysis_run_defaults_to_vn_queued(self):
        run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=timezone.localdate(),
            config_snapshot={"market": "VN"},
            disclaimer_version="ai-vn-risk-v1",
        )
        self.assertEqual(run.market, "VN")
        self.assertEqual(run.output_language, "Vietnamese")
        self.assertEqual(run.status, AnalysisRun.Status.QUEUED)

    def test_usage_keeps_pricing_snapshot(self):
        run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=timezone.localdate(),
            config_snapshot={"market": "VN"},
            disclaimer_version="ai-vn-risk-v1",
        )
        price = LlmModelPrice.objects.create(
            provider="openai",
            model="gpt-test",
            input_usd_per_1m_tokens=Decimal("1.250000"),
            output_usd_per_1m_tokens=Decimal("5.000000"),
            effective_from=timezone.localdate(),
            is_active=True,
        )
        usage = AnalysisUsage.objects.create(
            analysis_run=run,
            provider=price.provider,
            model=price.model,
            agent_name="market",
            input_tokens=1000,
            output_tokens=2000,
            cost_usd=Decimal("0.011250"),
            source=AnalysisUsage.Source.CALLBACK,
            pricing_snapshot={
                "input_usd_per_1m_tokens": "1.250000",
                "output_usd_per_1m_tokens": "5.000000",
            },
        )
        self.assertEqual(usage.pricing_snapshot["input_usd_per_1m_tokens"], "1.250000")
```

- [ ] **Step 2: Run test to verify it fails**

Run from `C:\Users\WE\Projects\TRADINGWEB\backend`:

```bash
python manage.py test aiagents.tests.AiAgentModelTests -v 2
```

Expected: FAIL with `ModuleNotFoundError: No module named 'aiagents'`.

- [ ] **Step 3: Create app files**

Create `backend/aiagents/apps.py`:

```python
from django.apps import AppConfig


class AiagentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "aiagents"
    verbose_name = "AI Agents"
```

Create empty `backend/aiagents/__init__.py`.

- [ ] **Step 4: Implement persistence models**

Create `backend/aiagents/models.py`:

```python
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


def tenant_key_for_user(user) -> str:
    return f"user:{user.pk}"


class AnalysisRun(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant_key = models.CharField(max_length=64, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_analysis_runs")
    ticker = models.CharField(max_length=20, db_index=True)
    market = models.CharField(max_length=8, default="VN", db_index=True)
    analysis_date = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED, db_index=True)
    task_id = models.CharField(max_length=120, blank=True, default="")
    output_language = models.CharField(max_length=40, default="Vietnamese")
    config_snapshot = models.JSONField(default=dict, blank=True)
    data_sources = models.JSONField(default=dict, blank=True)
    market_rules_snapshot = models.JSONField(default=dict, blank=True)
    estimated_cost_usd = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    disclaimer_version = models.CharField(max_length=80)
    error_code = models.CharField(max_length=60, blank=True, default="")
    error_message = models.CharField(max_length=500, blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_analysis_runs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant_key", "ticker", "-created_at"]),
            models.Index(fields=["user", "status", "-created_at"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.ticker} {self.analysis_date} {self.status}"


class AnalysisEvent(models.Model):
    analysis_run = models.ForeignKey(AnalysisRun, on_delete=models.CASCADE, related_name="events")
    event_type = models.CharField(max_length=40)
    message = models.CharField(max_length=500)
    progress = models.PositiveSmallIntegerField(default=0)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_analysis_events"
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["analysis_run", "created_at"])]


class AnalysisResult(models.Model):
    analysis_run = models.OneToOneField(AnalysisRun, on_delete=models.CASCADE, related_name="result")
    final_decision = models.TextField()
    decision_label = models.CharField(max_length=30, blank=True, default="")
    confidence = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    summary_markdown = models.TextField(blank=True, default="")
    full_report_markdown = models.TextField(blank=True, default="")
    report_sections = models.JSONField(default=dict, blank=True)
    final_state = models.JSONField(default=dict, blank=True)
    data_sources = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_analysis_results"


class AnalysisUsage(models.Model):
    class Source(models.TextChoices):
        PROVIDER = "provider", "Provider"
        CALLBACK = "callback", "Callback"
        ESTIMATED = "estimated", "Estimated"
        MANUAL = "manual", "Manual"

    analysis_run = models.ForeignKey(AnalysisRun, on_delete=models.CASCADE, related_name="usage_rows")
    provider = models.CharField(max_length=40)
    model = models.CharField(max_length=120)
    agent_name = models.CharField(max_length=80, blank=True, default="")
    input_tokens = models.IntegerField(null=True, blank=True)
    output_tokens = models.IntegerField(null=True, blank=True)
    latency_ms = models.IntegerField(null=True, blank=True)
    cost_usd = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    source = models.CharField(max_length=30, choices=Source.choices, default=Source.CALLBACK)
    pricing_snapshot = models.JSONField(default=dict, blank=True)
    raw_usage_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_analysis_usage"
        indexes = [
            models.Index(fields=["analysis_run", "created_at"]),
            models.Index(fields=["provider", "model", "created_at"]),
        ]


class LlmModelPrice(models.Model):
    provider = models.CharField(max_length=40)
    model = models.CharField(max_length=120)
    input_usd_per_1m_tokens = models.DecimalField(max_digits=14, decimal_places=6)
    output_usd_per_1m_tokens = models.DecimalField(max_digits=14, decimal_places=6)
    effective_from = models.DateField(default=timezone.localdate)
    effective_to = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=8, default="USD")
    source_note = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_llm_model_prices"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "model", "effective_from"],
                name="uniq_ai_llm_model_price_effective_date",
            )
        ]
        indexes = [models.Index(fields=["provider", "model", "is_active"])]


class AnalysisNewsItem(models.Model):
    analysis_run = models.ForeignKey(AnalysisRun, on_delete=models.CASCADE, related_name="news_items")
    ticker = models.CharField(max_length=20, db_index=True)
    title = models.CharField(max_length=500)
    source_name = models.CharField(max_length=160, blank=True, default="")
    url = models.URLField(max_length=1000, blank=True, default="")
    published_at = models.DateTimeField(null=True, blank=True)
    language = models.CharField(max_length=16, default="vi")
    summary = models.TextField(blank=True, default="")
    matched_terms = models.JSONField(default=list, blank=True)
    relevance_score = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    source_quality = models.CharField(max_length=40, blank=True, default="")
    is_stale = models.BooleanField(default=False)
    stale_reason = models.CharField(max_length=255, blank=True, default="")
    raw_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_analysis_news_items"
        indexes = [
            models.Index(fields=["analysis_run", "published_at"]),
            models.Index(fields=["ticker", "published_at"]),
        ]


class AnalysisDisclaimerAcceptance(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_disclaimer_acceptances")
    version = models.CharField(max_length=80)
    accepted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_disclaimer_acceptances"
        constraints = [
            models.UniqueConstraint(fields=["user", "version"], name="uniq_ai_disclaimer_acceptance")
        ]


class AgentMemoryEntry(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RESOLVED = "resolved", "Resolved"

    tenant_key = models.CharField(max_length=64, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_memory_entries")
    ticker = models.CharField(max_length=20, db_index=True)
    trade_date = models.DateField(db_index=True)
    rating = models.CharField(max_length=30, blank=True, default="")
    decision = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    raw_return = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    alpha_return = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    holding_days = models.IntegerField(null=True, blank=True)
    reflection = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ai_agent_memory_entries"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_key", "user", "ticker", "trade_date"],
                name="uniq_ai_agent_memory_entry_per_user_date",
            )
        ]
```

- [ ] **Step 5: Register the app and make migrations**

Modify `backend/config/settings.py`:

```python
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "drf_spectacular",
    "django_filters",
    "core.apps.CoreConfig",
    "clawdata.apps.ClawdataConfig",
    "accounts.apps.AccountsConfig",
    "companies.apps.CompaniesConfig",
    "userdata.apps.UserdataConfig",
    "policies.apps.PoliciesConfig",
    "aiagents.apps.AiagentsConfig",
]
```

Run from `backend`:

```bash
python manage.py makemigrations aiagents
python manage.py migrate --database default
```

Expected: migration file is generated under `backend/aiagents/migrations/` and applies successfully against a local/CI test database.

Safety rule: if local `POSTGRES_HOST`/`POSTGRES_PORT` points at the VPS database or SSH tunnel, do not run `migrate` locally. Generate and review the migration file locally, then let the GitHub Actions/VPS deploy path apply it after a production backup.

- [ ] **Step 6: Run model tests**

Run:

```bash
python manage.py test aiagents.tests.AiAgentModelTests -v 2
```

Expected: PASS.

- [ ] **Step 7: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/aiagents backend/config/settings.py
git commit -m "feat: add AI analysis persistence models"
```

## Task 2: Backend API Contract and Authorization

**Files:**
- Create: `backend/aiagents/serializers.py`
- Create: `backend/aiagents/language.py`
- Create: `backend/aiagents/services.py`
- Create: `backend/aiagents/views.py`
- Create: `backend/aiagents/urls.py`
- Modify: `backend/aiagents/tests.py`
- Modify: `backend/config/urls.py`

**Interfaces:**
- Consumes: models from Task 1.
- Produces: `create_analysis_run(user, validated_data) -> AnalysisRun`.
- Produces: `get_owned_run(user, run_id) -> AnalysisRun`.
- Produces: `/api/v1/ai/` route tree.

- [ ] **Step 1: Add failing API tests**

Append to `backend/aiagents/tests.py`:

```python
from unittest.mock import patch

from rest_framework import status
from rest_framework.test import APIClient

from aiagents.models import AnalysisDisclaimerAcceptance


class AiAnalysisApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="api@example.com",
            username="apiuser",
            password="StrongPass123!",
        )
        self.other = User.objects.create_user(
            email="other@example.com",
            username="otheruser",
            password="StrongPass123!",
        )
        login = self.client.post(
            "/api/v1/auth/login/",
            {"login": "api@example.com", "password": "StrongPass123!"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

    def accept_disclaimer(self):
        AnalysisDisclaimerAcceptance.objects.create(
            user=self.user,
            version="ai-vn-risk-v1",
        )

    def test_create_requires_authentication(self):
        client = APIClient()
        res = client.post("/api/v1/ai/analyses/", {"ticker": "VNM"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    @patch("aiagents.services.enqueue_analysis_run")
    def test_create_rejects_non_vn_market(self, enqueue):
        self.accept_disclaimer()
        res = self.client.post(
            "/api/v1/ai/analyses/",
            {"ticker": "AAPL", "market": "US"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("market", res.data)
        enqueue.assert_not_called()

    @patch("aiagents.services.enqueue_analysis_run")
    def test_create_analysis_returns_accepted(self, enqueue):
        self.accept_disclaimer()
        res = self.client.post(
            "/api/v1/ai/analyses/",
            {"ticker": "vnm", "market": "VN", "analysts": ["market", "fundamentals"]},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(res.data["ticker"], "VNM")
        self.assertEqual(res.data["market"], "VN")
        self.assertEqual(res.data["status"], "queued")
        enqueue.assert_called_once()

    def test_create_requires_disclaimer_acceptance(self):
        res = self.client.post("/api/v1/ai/analyses/", {"ticker": "VNM"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res.data["error"]["code"], "DISCLAIMER_REQUIRED")

    @patch("aiagents.services.enqueue_analysis_run")
    def test_user_cannot_read_another_users_run(self, enqueue):
        self.accept_disclaimer()
        created = self.client.post("/api/v1/ai/analyses/", {"ticker": "VNM"}, format="json")
        self.client.credentials()
        other_login = self.client.post(
            "/api/v1/auth/login/",
            {"login": "other@example.com", "password": "StrongPass123!"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {other_login.data['access']}")
        res = self.client.get(f"/api/v1/ai/analyses/{created.data['id']}/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
```

- [ ] **Step 2: Run API tests to verify failure**

Run:

```bash
python manage.py test aiagents.tests.AiAnalysisApiTests -v 2
```

Expected: FAIL because serializers/views/urls are missing.

- [ ] **Step 3: Implement serializers**

Create `backend/aiagents/language.py`:

```python
TRADINGWEB_TO_TRADINGAGENTS_LANGUAGE = {
    "vi": "Vietnamese",
    "en": "English",
    "cn": "Simplified Chinese",
    "tw": "Traditional Chinese",
}


def tradingagents_language_for_user(user) -> str:
    return TRADINGWEB_TO_TRADINGAGENTS_LANGUAGE.get(
        getattr(user, "preferred_language", "vi"),
        "Vietnamese",
    )
```

Create `backend/aiagents/serializers.py`:

```python
import re

from django.utils import timezone
from rest_framework import serializers

from aiagents.models import AnalysisEvent, AnalysisResult, AnalysisRun


TICKER_RE = re.compile(r"^[A-Z0-9]{1,10}$")
ALLOWED_ANALYSTS = {"market", "news", "fundamentals"}


class AnalysisCreateSerializer(serializers.Serializer):
    ticker = serializers.CharField(max_length=20)
    market = serializers.CharField(max_length=8, default="VN", required=False)
    analysis_date = serializers.DateField(required=False)
    analysts = serializers.ListField(
        child=serializers.ChoiceField(choices=sorted(ALLOWED_ANALYSTS)),
        required=False,
        allow_empty=False,
    )

    def validate_ticker(self, value):
        ticker = value.strip().upper()
        if not TICKER_RE.match(ticker):
            raise serializers.ValidationError("Invalid VN ticker.")
        return ticker

    def validate_market(self, value):
        market = value.strip().upper()
        if market != "VN":
            raise serializers.ValidationError("Only VN market is supported.")
        return market

    def validate(self, attrs):
        attrs.setdefault("analysis_date", timezone.localdate())
        attrs.setdefault("analysts", ["market", "news", "fundamentals"])
        return attrs


class AnalysisRunSerializer(serializers.ModelSerializer):
    poll_url = serializers.SerializerMethodField()

    class Meta:
        model = AnalysisRun
        fields = [
            "id",
            "status",
            "ticker",
            "market",
            "analysis_date",
            "estimated_cost_usd",
            "error_code",
            "error_message",
            "created_at",
            "updated_at",
            "poll_url",
        ]

    def get_poll_url(self, obj):
        return f"/api/v1/ai/analyses/{obj.id}/"


class AnalysisEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AnalysisEvent
        fields = ["id", "event_type", "message", "progress", "payload", "created_at"]


class AnalysisResultSerializer(serializers.ModelSerializer):
    run = AnalysisRunSerializer(source="analysis_run")

    class Meta:
        model = AnalysisResult
        fields = [
            "run",
            "final_decision",
            "decision_label",
            "confidence",
            "summary_markdown",
            "full_report_markdown",
            "data_sources",
            "created_at",
        ]
```

- [ ] **Step 4: Implement service helpers**

Create `backend/aiagents/services.py`:

```python
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404

from aiagents.language import tradingagents_language_for_user
from aiagents.models import (
    AnalysisDisclaimerAcceptance,
    AnalysisEvent,
    AnalysisRun,
    tenant_key_for_user,
)


DISCLAIMER_VERSION = "ai-vn-risk-v1"


def has_current_disclaimer_acceptance(user) -> bool:
    return AnalysisDisclaimerAcceptance.objects.filter(
        user=user,
        version=DISCLAIMER_VERSION,
    ).exists()


def record_disclaimer_acceptance(user) -> AnalysisDisclaimerAcceptance:
    acceptance, _ = AnalysisDisclaimerAcceptance.objects.get_or_create(
        user=user,
        version=DISCLAIMER_VERSION,
    )
    return acceptance


def get_owned_run(user, run_id) -> AnalysisRun:
    return get_object_or_404(
        AnalysisRun.objects.filter(user=user, tenant_key=tenant_key_for_user(user)),
        id=run_id,
    )


def enqueue_analysis_run(run: AnalysisRun) -> None:
    from aiagents.tasks import run_analysis_task

    transaction.on_commit(lambda: run_analysis_task.delay(str(run.id)))


def create_analysis_run(user, validated_data) -> AnalysisRun:
    output_language = tradingagents_language_for_user(user)
    market_rules = {
        "settlement_cycle": "T+2",
        "currency": "VND",
        "price_limits": {"HOSE": 7.0, "HNX": 10.0, "UPCOM": 15.0},
        "trading_sessions": ["09:00-11:30", "13:00-14:45", "14:45-15:00 ATC"],
        "opening_auction": "ATO on HOSE for eligible instruments",
        "closing_auction": "ATC",
        "foreign_ownership_limit_required": True,
    }
    config_snapshot = {
        "market": "VN",
        "analysis_date": str(validated_data["analysis_date"]),
        "analysts": validated_data["analysts"],
        "output_language": output_language,
        "output_language_source": getattr(user, "preferred_language", "vi"),
        "market_rules": market_rules,
        "vn_financials": {
            "currency": "VND",
            "default_unit": "million VND",
            "required_statement_types": ["KQKD", "CDKT", "LCTT", "CSTC"],
            "use_claw_ratios_without_rederiving": True,
        },
        "vn_news": {
            "required": True,
            "language": "vi",
            "region": "VN",
            "max_age_days": 14,
            "categories": ["stock_market", "business", "macro", "banking", "real_estate"],
            "max_per_source": 30,
            "min_web_news_rows": 2,
            "allow_google_news_fallback": True,
            "require_source_url": True,
        },
        "data_vendors": {
            "core_stock_apis": "claw",
            "technical_indicators": "claw",
            "fundamental_data": "claw",
            "news_data": "claw_events_and_vn_rss",
            "macro_data": "claw",
            "prediction_markets": "claw",
        },
        "quick_think_llm": getattr(settings, "AI_QUICK_THINK_LLM", ""),
        "deep_think_llm": getattr(settings, "AI_DEEP_THINK_LLM", ""),
    }
    with transaction.atomic():
        run = AnalysisRun.objects.create(
            user=user,
            tenant_key=tenant_key_for_user(user),
            ticker=validated_data["ticker"],
            market="VN",
            output_language=output_language,
            analysis_date=validated_data["analysis_date"],
            config_snapshot=config_snapshot,
            data_sources={"market_data": "claw"},
            market_rules_snapshot=market_rules,
            disclaimer_version=DISCLAIMER_VERSION,
        )
        AnalysisEvent.objects.create(
            analysis_run=run,
            event_type="queued",
            message="Analysis queued.",
            progress=5,
            payload={"ticker": run.ticker, "market": "VN"},
        )
        enqueue_analysis_run(run)
    return run
```

- [ ] **Step 5: Implement DRF views and URLs**

Create `backend/aiagents/views.py`:

```python
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from aiagents.models import AnalysisRun
from aiagents.serializers import (
    AnalysisCreateSerializer,
    AnalysisEventSerializer,
    AnalysisResultSerializer,
    AnalysisRunSerializer,
)
from aiagents.services import (
    DISCLAIMER_VERSION,
    create_analysis_run,
    get_owned_run,
    has_current_disclaimer_acceptance,
    record_disclaimer_acceptance,
    tenant_key_for_user,
)


class AnalysisListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = AnalysisRun.objects.filter(
            user=request.user,
            tenant_key=tenant_key_for_user(request.user),
        )
        ticker = request.query_params.get("ticker")
        if ticker:
            qs = qs.filter(ticker=ticker.strip().upper())
        return Response(AnalysisRunSerializer(qs[:20], many=True).data)

    def post(self, request):
        if not has_current_disclaimer_acceptance(request.user):
            return Response(
                {"error": {"code": "DISCLAIMER_REQUIRED", "message": "AI risk disclaimer acceptance is required."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = AnalysisCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        run = create_analysis_run(request.user, serializer.validated_data)
        return Response(AnalysisRunSerializer(run).data, status=status.HTTP_202_ACCEPTED)


class AnalysisDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, run_id):
        return Response(AnalysisRunSerializer(get_owned_run(request.user, run_id)).data)


class AnalysisEventsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, run_id):
        run = get_owned_run(request.user, run_id)
        return Response(AnalysisEventSerializer(run.events.all(), many=True).data)


class AnalysisResultView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, run_id):
        run = get_owned_run(request.user, run_id)
        if run.status != AnalysisRun.Status.COMPLETED:
            return Response(
                {"error": {"code": "RESULT_NOT_READY", "message": "Analysis result is not ready."}},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(AnalysisResultSerializer(run.result).data)


class DisclaimerView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            {
                "version": DISCLAIMER_VERSION,
                "accepted": has_current_disclaimer_acceptance(request.user),
            }
        )


class DisclaimerAcceptView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        record_disclaimer_acceptance(request.user)
        return Response({"version": DISCLAIMER_VERSION, "accepted": True})
```

Create `backend/aiagents/urls.py`:

```python
from django.urls import path

from aiagents.views import (
    AnalysisDetailView,
    AnalysisEventsView,
    AnalysisListCreateView,
    AnalysisResultView,
    DisclaimerAcceptView,
    DisclaimerView,
)


urlpatterns = [
    path("analyses/", AnalysisListCreateView.as_view(), name="ai-analysis-list-create"),
    path("analyses/<uuid:run_id>/", AnalysisDetailView.as_view(), name="ai-analysis-detail"),
    path("analyses/<uuid:run_id>/events/", AnalysisEventsView.as_view(), name="ai-analysis-events"),
    path("analyses/<uuid:run_id>/result/", AnalysisResultView.as_view(), name="ai-analysis-result"),
    path("disclaimer/", DisclaimerView.as_view(), name="ai-disclaimer"),
    path("disclaimer/accept/", DisclaimerAcceptView.as_view(), name="ai-disclaimer-accept"),
]
```

Modify `backend/config/urls.py` inside the `api/v1/` include:

```python
path("ai/", include("aiagents.urls")),
```

- [ ] **Step 6: Run API tests**

Run:

```bash
python manage.py test aiagents.tests.AiAnalysisApiTests -v 2
```

Expected: PASS.

- [ ] **Step 7: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/aiagents backend/config/urls.py
git commit -m "feat: add AI analysis API contract"
```

## Task 3: Celery Bootstrap and Idempotent Task Shell

**Files:**
- Create: `backend/config/celery.py`
- Modify: `backend/config/__init__.py`
- Modify: `backend/config/settings.py`
- Modify: `backend/aiagents/tasks.py`
- Modify: `backend/aiagents/tests.py`
- Modify: `backend/requirements.txt`

**Interfaces:**
- Consumes: `AnalysisRun` and `AnalysisEvent`.
- Produces: `run_analysis_task(run_id: str)`.
- Produces: settings `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `AI_TASK_SOFT_TIME_LIMIT`, `AI_TASK_TIME_LIMIT`.

- [ ] **Step 1: Add failing task tests**

Append to `backend/aiagents/tests.py`:

```python
from unittest.mock import patch

from aiagents.tasks import run_analysis_task


class AiAnalysisTaskShellTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="task@example.com",
            username="taskuser",
            password="StrongPass123!",
        )

    def make_run(self):
        return AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=timezone.localdate(),
            config_snapshot={"market": "VN", "analysts": ["market"]},
            disclaimer_version="ai-vn-risk-v1",
        )

    @patch("aiagents.tasks.run_tradingagents_for_run")
    def test_task_marks_completed_with_mock_runtime(self, runtime):
        runtime.return_value = {
            "final_decision": "HOLD",
            "decision_label": "HOLD",
            "summary_markdown": "Summary",
            "full_report_markdown": "Full report",
            "report_sections": {"market": "Market report", "final": "HOLD"},
            "final_state": {"final_trade_decision": "HOLD"},
            "data_sources": {"market_data": "claw"},
        }
        run = self.make_run()
        run_analysis_task(str(run.id))
        run.refresh_from_db()
        self.assertEqual(run.status, AnalysisRun.Status.COMPLETED)
        self.assertEqual(run.events.last().event_type, "completed")
        self.assertEqual(run.result.decision_label, "HOLD")

    @patch("aiagents.tasks.run_tradingagents_for_run")
    def test_task_does_not_rerun_terminal_run(self, runtime):
        run = self.make_run()
        run.status = AnalysisRun.Status.COMPLETED
        run.completed_at = timezone.now()
        run.save(update_fields=["status", "completed_at"])
        run_analysis_task(str(run.id))
        runtime.assert_not_called()
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```bash
python manage.py test aiagents.tests.AiAnalysisTaskShellTests -v 2
```

Expected: FAIL because `aiagents.tasks` is missing.

- [ ] **Step 3: Add dependencies and Celery config**

Modify `backend/requirements.txt`:

```text
celery[redis]>=5.5,<6
langchain-core>=0.3.81
```

Create `backend/config/celery.py`:

```python
import os

from celery import Celery


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("tradingweb")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
```

Modify `backend/config/__init__.py`:

```python
from .celery import app as celery_app

__all__ = ("celery_app",)
```

Modify `backend/config/settings.py` after Redis settings:

```python
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", REDIS_URL)
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL)
CELERY_TASK_DEFAULT_QUEUE = os.getenv("CELERY_TASK_DEFAULT_QUEUE", "default")
CELERY_TASK_ROUTES = {
    "aiagents.tasks.run_analysis_task": {"queue": os.getenv("AI_CELERY_QUEUE", "aiagents")},
}
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
AI_CELERY_QUEUE = os.getenv("AI_CELERY_QUEUE", "aiagents")
AI_TASK_SOFT_TIME_LIMIT = int(os.getenv("AI_TASK_SOFT_TIME_LIMIT", "900"))
AI_TASK_TIME_LIMIT = int(os.getenv("AI_TASK_TIME_LIMIT", "960"))
```

- [ ] **Step 4: Implement task shell**

Create `backend/aiagents/tasks.py`:

```python
import logging

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from aiagents.models import AnalysisEvent, AnalysisResult, AnalysisRun


logger = logging.getLogger(__name__)


def run_tradingagents_for_run(run: AnalysisRun) -> dict:
    return {
        "final_decision": "NO_DATA",
        "decision_label": "NO_DATA",
        "summary_markdown": "TradingAgents runtime is not connected yet.",
        "full_report_markdown": "TradingAgents runtime is not connected yet.",
        "report_sections": {"final": "NO_DATA"},
        "final_state": {"final_trade_decision": "NO_DATA"},
        "data_sources": {"market_data": "claw"},
    }


def _write_event(run, event_type: str, message: str, progress: int, payload: dict | None = None):
    AnalysisEvent.objects.create(
        analysis_run=run,
        event_type=event_type,
        message=message,
        progress=progress,
        payload=payload or {},
    )


@shared_task(
    bind=True,
    soft_time_limit=getattr(settings, "AI_TASK_SOFT_TIME_LIMIT", 900),
    time_limit=getattr(settings, "AI_TASK_TIME_LIMIT", 960),
)
def run_analysis_task(self, run_id: str):
    with transaction.atomic():
        run = AnalysisRun.objects.select_for_update().get(id=run_id)
        if run.status in {
            AnalysisRun.Status.COMPLETED,
            AnalysisRun.Status.FAILED,
            AnalysisRun.Status.CANCELLED,
        }:
            return {"status": run.status}
        run.status = AnalysisRun.Status.RUNNING
        run.task_id = getattr(self.request, "id", "") or run.task_id
        run.started_at = run.started_at or timezone.now()
        run.save(update_fields=["status", "task_id", "started_at", "updated_at"])
        _write_event(run, "running", "Analysis started.", 15)

    try:
        payload = run_tradingagents_for_run(run)
        with transaction.atomic():
            run = AnalysisRun.objects.select_for_update().get(id=run_id)
            AnalysisResult.objects.update_or_create(
                analysis_run=run,
                defaults={
                    "final_decision": payload["final_decision"],
                    "decision_label": payload["decision_label"],
                    "summary_markdown": payload["summary_markdown"],
                    "full_report_markdown": payload["full_report_markdown"],
                    "report_sections": payload.get("report_sections", {}),
                    "final_state": payload["final_state"],
                    "data_sources": payload["data_sources"],
                },
            )
            run.status = AnalysisRun.Status.COMPLETED
            run.data_sources = payload["data_sources"]
            run.completed_at = timezone.now()
            run.save(update_fields=["status", "data_sources", "completed_at", "updated_at"])
            _write_event(run, "completed", "Analysis completed.", 100)
        return {"status": AnalysisRun.Status.COMPLETED}
    except Exception as exc:
        logger.exception("AI analysis failed", extra={"analysis_run_id": run_id})
        with transaction.atomic():
            run = AnalysisRun.objects.select_for_update().get(id=run_id)
            run.status = AnalysisRun.Status.FAILED
            run.error_code = "INTERNAL_ERROR"
            run.error_message = "Unable to complete AI analysis."
            run.completed_at = timezone.now()
            run.save(update_fields=["status", "error_code", "error_message", "completed_at", "updated_at"])
            _write_event(run, "failed", run.error_message, 100, {"error_code": run.error_code})
        raise exc
```

- [ ] **Step 5: Run task tests**

Run:

```bash
python manage.py test aiagents.tests.AiAnalysisTaskShellTests -v 2
```

Expected: PASS.

- [ ] **Step 6: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/config backend/requirements.txt backend/aiagents
git commit -m "feat: add Celery AI task shell"
```

## Task 4: Internal LLM Usage and Cost Ledger

**Files:**
- Create: `backend/aiagents/costing.py`
- Create: `backend/aiagents/callbacks.py`
- Create: `backend/aiagents/management/commands/seed_llm_prices.py`
- Modify: `backend/aiagents/tests.py`
- Modify: `backend/aiagents/tasks.py`
- Create: `backend/aiagents/management/__init__.py`
- Create: `backend/aiagents/management/commands/__init__.py`

**Interfaces:**
- Consumes: `LlmModelPrice`, `AnalysisUsage`, `AnalysisRun`.
- Produces: `calculate_llm_cost(provider, model, input_tokens, output_tokens, as_of_date) -> CostCalculation`.
- Produces: `DbUsageCallbackHandler(analysis_run_id: str, default_agent_name: str = "")`.
- Produces: `refresh_run_cost(run: AnalysisRun) -> None`.

- [ ] **Step 1: Add failing cost tests**

Append to `backend/aiagents/tests.py`:

```python
from aiagents.costing import calculate_llm_cost, refresh_run_cost


class AiUsageCostTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="cost@example.com",
            username="costuser",
            password="StrongPass123!",
        )
        self.run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=timezone.localdate(),
            config_snapshot={"market": "VN"},
            disclaimer_version="ai-vn-risk-v1",
        )
        LlmModelPrice.objects.create(
            provider="openai",
            model="gpt-cost-test",
            input_usd_per_1m_tokens=Decimal("2.000000"),
            output_usd_per_1m_tokens=Decimal("8.000000"),
            effective_from=timezone.localdate(),
            currency="USD",
            source_note="unit-test",
            is_active=True,
        )

    def test_calculate_llm_cost_uses_database_price(self):
        result = calculate_llm_cost("openai", "gpt-cost-test", 1000, 2000, timezone.localdate())
        self.assertEqual(result.cost_usd, Decimal("0.018000"))
        self.assertEqual(result.snapshot["source"], "ai_llm_model_prices")

    def test_refresh_run_cost_sums_usage_rows(self):
        AnalysisUsage.objects.create(
            analysis_run=self.run,
            provider="openai",
            model="gpt-cost-test",
            input_tokens=1000,
            output_tokens=2000,
            cost_usd=Decimal("0.018000"),
            source=AnalysisUsage.Source.CALLBACK,
            raw_usage_payload={"token_usage": {"prompt_tokens": 1000, "completion_tokens": 2000}},
        )
        refresh_run_cost(self.run)
        self.run.refresh_from_db()
        self.assertEqual(self.run.estimated_cost_usd, Decimal("0.018000"))
```

- [ ] **Step 2: Run cost tests to verify failure**

Run:

```bash
python manage.py test aiagents.tests.AiUsageCostTests -v 2
```

Expected: FAIL because `aiagents.costing` is missing.

- [ ] **Step 3: Implement cost calculation**

Create `backend/aiagents/costing.py`:

```python
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db import models
from django.db.models import Sum
from django.utils import timezone

from aiagents.models import AnalysisRun, AnalysisUsage, LlmModelPrice


SIX_PLACES = Decimal("0.000001")
ONE_MILLION = Decimal("1000000")


@dataclass(frozen=True)
class CostCalculation:
    cost_usd: Decimal | None
    snapshot: dict


def calculate_llm_cost(
    provider: str,
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    as_of_date=None,
) -> CostCalculation:
    if input_tokens is None or output_tokens is None:
        return CostCalculation(None, {"source": "missing_tokens"})
    effective_date = as_of_date or timezone.localdate()
    price = (
        LlmModelPrice.objects.filter(
            provider=provider,
            model=model,
            is_active=True,
            effective_from__lte=effective_date,
        )
        .filter(models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=effective_date))
        .order_by("-effective_from", "-id")
        .first()
    )
    if price is None:
        return CostCalculation(None, {"source": "missing_price", "provider": provider, "model": model})
    cost = (
        Decimal(input_tokens) * price.input_usd_per_1m_tokens / ONE_MILLION
        + Decimal(output_tokens) * price.output_usd_per_1m_tokens / ONE_MILLION
    ).quantize(SIX_PLACES, rounding=ROUND_HALF_UP)
    return CostCalculation(
        cost,
        {
            "source": "ai_llm_model_prices",
            "provider": provider,
            "model": model,
            "effective_from": str(price.effective_from),
            "effective_to": None if price.effective_to is None else str(price.effective_to),
            "currency": price.currency,
            "source_note": price.source_note,
            "input_usd_per_1m_tokens": str(price.input_usd_per_1m_tokens),
            "output_usd_per_1m_tokens": str(price.output_usd_per_1m_tokens),
        },
    )


def refresh_run_cost(run: AnalysisRun) -> None:
    total = run.usage_rows.exclude(cost_usd__isnull=True).aggregate(total=Sum("cost_usd"))["total"]
    run.estimated_cost_usd = total or Decimal("0.000000")
    run.save(update_fields=["estimated_cost_usd", "updated_at"])
```

- [ ] **Step 4: Implement callback handler**

Create `backend/aiagents/callbacks.py`:

```python
import time

from django.utils import timezone
from langchain_core.callbacks import BaseCallbackHandler

from aiagents.costing import calculate_llm_cost
from aiagents.models import AnalysisRun, AnalysisUsage


class DbUsageCallbackHandler(BaseCallbackHandler):
    def __init__(self, analysis_run_id: str, default_agent_name: str = ""):
        self.analysis_run_id = analysis_run_id
        self.default_agent_name = default_agent_name
        self._start_times: dict[str, float] = {}

    def on_llm_start(self, serialized, prompts, run_id, parent_run_id=None, tags=None, metadata=None, **kwargs):
        self._start_times[str(run_id)] = time.perf_counter()

    def on_llm_end(self, response, run_id, parent_run_id=None, tags=None, **kwargs):
        run_key = str(run_id)
        elapsed = self._start_times.pop(run_key, None)
        latency_ms = None if elapsed is None else int((time.perf_counter() - elapsed) * 1000)
        usage = self._extract_usage(response)
        raw_usage_payload = usage.pop("raw_usage_payload", {})
        provider = usage.get("provider") or ""
        model = usage.get("model") or ""
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        calculation = calculate_llm_cost(provider, model, input_tokens, output_tokens, timezone.localdate())
        AnalysisUsage.objects.create(
            analysis_run=AnalysisRun.objects.get(id=self.analysis_run_id),
            provider=provider,
            model=model,
            agent_name=self.default_agent_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cost_usd=calculation.cost_usd,
            source=AnalysisUsage.Source.CALLBACK,
            pricing_snapshot=calculation.snapshot,
            raw_usage_payload=raw_usage_payload,
        )

    def _extract_usage(self, response) -> dict:
        llm_output = getattr(response, "llm_output", None) or {}
        token_usage = llm_output.get("token_usage") or llm_output.get("usage") or {}
        generations = getattr(response, "generations", None) or []
        first_generation = generations[0][0] if generations and generations[0] else None
        message = getattr(first_generation, "message", None)
        response_metadata = getattr(message, "response_metadata", None) or {}
        usage_metadata = getattr(message, "usage_metadata", None) or {}
        model = (
            llm_output.get("model_name")
            or response_metadata.get("model_name")
            or response_metadata.get("model")
            or ""
        )
        raw_usage_payload = {
            "llm_output_usage": token_usage,
            "response_usage": usage_metadata,
            "response_model": model,
        }
        return {
            "provider": response_metadata.get("provider", ""),
            "model": model,
            "input_tokens": (
                token_usage.get("prompt_tokens")
                or token_usage.get("input_tokens")
                or usage_metadata.get("input_tokens")
            ),
            "output_tokens": (
                token_usage.get("completion_tokens")
                or token_usage.get("output_tokens")
                or usage_metadata.get("output_tokens")
            ),
            "raw_usage_payload": raw_usage_payload,
        }
```

- [ ] **Step 5: Implement price seeding command**

Create empty package files:

```text
backend/aiagents/management/__init__.py
backend/aiagents/management/commands/__init__.py
```

Create `backend/aiagents/management/commands/seed_llm_prices.py`:

```python
import json
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError

from aiagents.models import LlmModelPrice


class Command(BaseCommand):
    help = "Seed LLM model prices from a JSON file."

    def add_arguments(self, parser):
        parser.add_argument("path")

    def handle(self, *args, **options):
        try:
            with open(options["path"], "r", encoding="utf-8") as fh:
                rows = json.load(fh)
        except OSError as exc:
            raise CommandError(str(exc)) from exc
        created = 0
        for row in rows:
            _, was_created = LlmModelPrice.objects.update_or_create(
                provider=row["provider"],
                model=row["model"],
                effective_from=row["effective_from"],
                defaults={
                    "input_usd_per_1m_tokens": Decimal(str(row["input_usd_per_1m_tokens"])),
                    "output_usd_per_1m_tokens": Decimal(str(row["output_usd_per_1m_tokens"])),
                    "is_active": bool(row.get("is_active", True)),
                },
            )
            created += 1 if was_created else 0
        self.stdout.write(self.style.SUCCESS(f"Loaded {len(rows)} price rows, created {created}."))
```

- [ ] **Step 6: Update task to refresh cost after completion**

Modify `backend/aiagents/tasks.py` in the completed transaction:

```python
from aiagents.costing import refresh_run_cost
```

Then after saving `run.completed_at`:

```python
refresh_run_cost(run)
```

- [ ] **Step 7: Add operator-maintained seed file**

Create `ops/llm_prices.example.json`:

```json
[
  {
    "provider": "openai",
    "model": "gpt-4o-mini",
    "input_usd_per_1m_tokens": "0.000000",
    "output_usd_per_1m_tokens": "0.000000",
    "effective_from": "2026-07-07",
    "is_active": true
  },
  {
    "provider": "deepseek",
    "model": "deepseek-chat",
    "input_usd_per_1m_tokens": "0.000000",
    "output_usd_per_1m_tokens": "0.000000",
    "effective_from": "2026-07-07",
    "is_active": true
  },
  {
    "provider": "qwen",
    "model": "qwen-plus",
    "input_usd_per_1m_tokens": "0.000000",
    "output_usd_per_1m_tokens": "0.000000",
    "effective_from": "2026-07-07",
    "is_active": true
  }
]
```

The zero values are deliberate in the example file so no stale public pricing is embedded in code. Operators must replace them with current provider prices before enabling paid LLM runs.

- [ ] **Step 8: Run cost tests**

Run:

```bash
python manage.py test aiagents.tests.AiUsageCostTests -v 2
```

Expected: PASS.

- [ ] **Step 9: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/aiagents ops/llm_prices.example.json
git commit -m "feat: add internal AI usage cost ledger"
```

## Task 4A: CLAW AI Service Boundary

**Files:**
- Create: `backend/clawdata/ai_services.py`
- Modify: `backend/clawdata/tests.py`

**Interfaces:**
- Produces: `get_ai_ohlcv(symbol: str, start_date: str, end_date: str) -> list[dict]`.
- Produces: `get_ai_company_profile(symbol: str) -> dict`.
- Produces: `get_ai_fundamentals(symbol: str, curr_date: str) -> dict`.
- Produces: `get_ai_financial_statements(symbol: str, statement_type: str, frequency: str, curr_date: str) -> list[dict]`.
- Produces: `get_ai_corporate_events(symbol: str, curr_date: str, lookback_days: int = 30) -> list[dict]`.
- Produces: `get_ai_money_flow(symbol: str, curr_date: str, lookback_days: int = 30) -> dict`.
- Produces: `get_ai_market_context(curr_date: str) -> dict`.
- Produces: `get_ai_benchmark(symbol: str, benchmark_code: str, start_date: str, end_date: str) -> list[dict]`.

- [ ] **Step 1: Add failing CLAW AI service tests**

Append to `backend/clawdata/tests.py`:

```python
from unittest.mock import patch

from django.test import SimpleTestCase

from clawdata import ai_services


class ClawAiServicesTests(SimpleTestCase):
    @patch("clawdata.ai_services.fetch_daily_candles")
    def test_get_ai_ohlcv_uses_daily_candle_boundary(self, fetch_mock):
        fetch_mock.return_value = [{"date": "2026-07-07", "close": 101.0}]
        rows = ai_services.get_ai_ohlcv("vnm", "2026-07-01", "2026-07-07")
        self.assertEqual(rows, [{"date": "2026-07-07", "close": 101.0}])
        args, kwargs = fetch_mock.call_args
        self.assertEqual(args[0], "VNM")
        self.assertEqual(args[1].from_date, "2026-07-01")
        self.assertEqual(args[1].to_date, "2026-07-07")

    @patch("clawdata.ai_services.fetch_company_events")
    @patch("clawdata.ai_services.fetch_company_dividends")
    def test_get_ai_corporate_events_combines_events_and_dividends(self, dividends_mock, events_mock):
        events_mock.return_value = [{"title": "AGM"}]
        dividends_mock.return_value = [{"title": "Dividend"}]
        rows = ai_services.get_ai_corporate_events("VNM", "2026-07-07", lookback_days=30)
        self.assertEqual(rows, [{"title": "AGM"}, {"title": "Dividend"}])
```

- [ ] **Step 2: Run CLAW AI service tests to verify failure**

Run from `backend`:

```bash
python manage.py test clawdata.tests.ClawAiServicesTests -v 2
```

Expected: FAIL because `clawdata.ai_services` does not exist.

- [ ] **Step 3: Implement CLAW AI service boundary**

Create `backend/clawdata/ai_services.py`:

```python
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from clawdata.macro_queries import MacroHeatmapParams, fetch_macro_heatmap
from clawdata.moneyflow_queries import fetch_foreign_moneyflow, fetch_moneyflow_overview, fetch_proprietary_moneyflow
from clawdata.queries import (
    CompanyEventParams,
    DailyCandleParams,
    FinancialReportParams,
    FundamentalParams,
    fetch_company_detail,
    fetch_company_dividends,
    fetch_company_events,
    fetch_daily_candles,
    fetch_financial_reports,
    fetch_fundamental_analysis,
)


def _symbol(value: str) -> str:
    return value.strip().upper()


def _iso_date(value: str | date | datetime) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _lookback_start(curr_date: str, lookback_days: int) -> str:
    end_date = datetime.fromisoformat(curr_date).date()
    return (end_date - timedelta(days=lookback_days)).isoformat()


def get_ai_ohlcv(symbol: str, start_date: str, end_date: str) -> list[dict[str, Any]]:
    params = DailyCandleParams(from_date=_iso_date(start_date), to_date=_iso_date(end_date), limit=500)
    return fetch_daily_candles(_symbol(symbol), params)


def get_ai_company_profile(symbol: str) -> dict[str, Any]:
    return fetch_company_detail(_symbol(symbol)) or {}


def get_ai_fundamentals(symbol: str, curr_date: str) -> dict[str, Any]:
    return fetch_fundamental_analysis(_symbol(symbol), FundamentalParams(frequency="quarter"))


def get_ai_financial_statements(
    symbol: str,
    statement_type: str,
    frequency: str,
    curr_date: str,
) -> list[dict[str, Any]]:
    params = FinancialReportParams(
        ticker=_symbol(symbol),
        report_type=statement_type.upper(),
        frequency=frequency,
        limit=12,
    )
    return fetch_financial_reports(params)


def get_ai_corporate_events(symbol: str, curr_date: str, lookback_days: int = 30) -> list[dict[str, Any]]:
    params = CompanyEventParams(
        from_date=_lookback_start(curr_date, lookback_days),
        to_date=_iso_date(curr_date),
        limit=200,
        language="vi",
    )
    ticker = _symbol(symbol)
    return [*fetch_company_events(ticker, params), *fetch_company_dividends(ticker, params)]


def get_ai_money_flow(symbol: str, curr_date: str, lookback_days: int = 30) -> dict[str, Any]:
    return {
        "overview": fetch_moneyflow_overview(curr_date),
        "foreign": fetch_foreign_moneyflow(curr_date, limit=10),
        "proprietary": fetch_proprietary_moneyflow(curr_date, limit=10),
        "symbol": _symbol(symbol),
        "lookback_days": lookback_days,
    }


def get_ai_market_context(curr_date: str) -> dict[str, Any]:
    return {
        "moneyflow": fetch_moneyflow_overview(curr_date),
        "macro": fetch_macro_heatmap(MacroHeatmapParams(period="latest")),
    }


def get_ai_benchmark(symbol: str, benchmark_code: str, start_date: str, end_date: str) -> list[dict[str, Any]]:
    return get_ai_ohlcv(benchmark_code, start_date, end_date)
```

- [ ] **Step 4: Run CLAW AI service tests**

Run from `backend`:

```bash
python manage.py test clawdata.tests.ClawAiServicesTests -v 2
```

Expected: PASS.

- [ ] **Step 5: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/clawdata/ai_services.py backend/clawdata/tests.py
git commit -m "feat: add CLAW AI service boundary"
```

## Task 5: TradingAgents Config Isolation and CLAW Adapter

**Files:**
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\dataflows\claw_adapter.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\dataflows\config.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\dataflows\interface.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tests\test_claw_adapter.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tests\test_config_reset.py`

**Interfaces:**
- Produces: `reset_config(config: dict | None = None) -> None`.
- Produces: `load_ohlcv_from_claw(symbol: str, end_date: str, look_back_days: int = 260) -> pandas.DataFrame`.
- Produces: `get_claw_stock_data(symbol: str, start_date: str, end_date: str) -> str`.
- Produces: `get_claw_fundamentals(symbol: str, curr_date: str | None = None) -> str`.
- Produces: `get_claw_indicators(symbol: str, indicator: str, curr_date: str, look_back_days: int = 30) -> str`.

- [ ] **Step 1: Add failing TradingAgents config tests**

Create `backend/vendor/tradingagents/tests/test_config_reset.py` in the TradingWeb repo:

```python
from tradingagents.dataflows.config import get_config, reset_config, set_config


def test_reset_config_drops_previous_nested_vendor_override():
    reset_config()
    set_config({"data_vendors": {"core_stock_apis": "claw"}})
    assert get_config()["data_vendors"]["core_stock_apis"] == "claw"
    reset_config()
    assert get_config()["data_vendors"]["core_stock_apis"] == "yfinance"


def test_reset_config_isolates_consecutive_customer_runs():
    reset_config(
        {
            "ticker": "VNM",
            "output_language": "Vietnamese",
            "tenant_key": "user:1",
            "results_dir": "/var/lib/tradingweb/aiagents/run-a/results",
            "vn_news": {"prefetched_rows": [{"title": "VNM news"}]},
        }
    )
    assert get_config()["ticker"] == "VNM"
    assert get_config()["vn_news"]["prefetched_rows"][0]["title"] == "VNM news"

    reset_config(
        {
            "ticker": "FPT",
            "output_language": "English",
            "tenant_key": "user:2",
            "results_dir": "/var/lib/tradingweb/aiagents/run-b/results",
            "vn_news": {"prefetched_rows": [{"title": "FPT news"}]},
        }
    )
    config = get_config()
    assert config["ticker"] == "FPT"
    assert config["output_language"] == "English"
    assert config["tenant_key"] == "user:2"
    assert config["results_dir"].endswith("run-b/results")
    assert config["vn_news"]["prefetched_rows"] == [{"title": "FPT news"}]
    assert "VNM" not in str(config)
    assert "user:1" not in str(config)
```

- [ ] **Step 2: Add failing CLAW adapter tests**

Create `tests/test_claw_adapter.py`:

```python
from unittest.mock import patch

import pandas as pd

from tradingagents.dataflows.claw_adapter import (
    get_claw_indicators,
    get_claw_stock_data,
    load_ohlcv_from_claw,
)


def test_load_ohlcv_from_claw_normalizes_rows():
    payload = {
        "results": [
            {"date": "2026-07-06", "open": 10, "high": 11, "low": 9, "close": 10.5, "volume": 1000},
            {"date": "2026-07-07", "open": 11, "high": 12, "low": 10, "close": 11.5, "volume": 2000},
        ]
    }
    with patch("tradingagents.dataflows.claw_adapter.fetch_ohlcv_for_adapter", return_value=payload):
        df = load_ohlcv_from_claw("VNM", "2026-07-07", look_back_days=5)
    assert list(df.columns) == ["Date", "Open", "High", "Low", "Close", "Volume"]
    assert pd.Timestamp("2026-07-07") == df.iloc[-1]["Date"]
    assert df.iloc[-1]["Close"] == 11.5


def test_get_claw_stock_data_returns_csv_string():
    payload = {
        "results": [
            {"date": "2026-07-07", "open": 11, "high": 12, "low": 10, "close": 11.5, "volume": 2000}
        ]
    }
    with patch("tradingagents.dataflows.claw_adapter.fetch_ohlcv_for_adapter", return_value=payload):
        output = get_claw_stock_data("VNM", "2026-07-01", "2026-07-07")
    assert "# Stock data for VNM from 2026-07-01 to 2026-07-07" in output
    assert "Close" in output
    assert "11.5" in output


def test_get_claw_indicators_uses_claw_ohlcv():
    payload = {
        "results": [
            {"date": "2026-07-01", "open": 10, "high": 11, "low": 9, "close": 10.0, "volume": 1000},
            {"date": "2026-07-02", "open": 10, "high": 12, "low": 9, "close": 11.0, "volume": 1100},
            {"date": "2026-07-03", "open": 11, "high": 12, "low": 10, "close": 11.5, "volume": 1200},
            {"date": "2026-07-06", "open": 11, "high": 13, "low": 10, "close": 12.0, "volume": 1300},
            {"date": "2026-07-07", "open": 12, "high": 13, "low": 11, "close": 12.5, "volume": 1400},
        ]
    }
    with patch("tradingagents.dataflows.claw_adapter.fetch_ohlcv_for_adapter", return_value=payload):
        output = get_claw_indicators("VNM", "rsi", "2026-07-07", look_back_days=3)
    assert "## rsi values" in output
    assert "Source: TradingWeb CLAW" in output
```

- [ ] **Step 3: Run TradingAgents tests to verify failure**

Run from `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents`:

```bash
pytest tests/test_config_reset.py tests/test_claw_adapter.py -q
```

Expected: FAIL because `reset_config` and `claw_adapter` are missing.

- [ ] **Step 4: Add config reset helper**

Modify `tradingagents/dataflows/config.py`:

```python
def reset_config(config: dict | None = None):
    """Replace the process-global dataflow config with a fresh default plus optional overrides."""
    global _config
    _config = deepcopy(default_config.DEFAULT_CONFIG)
    if config:
        set_config(config)
```

- [ ] **Step 5: Implement dynamic CLAW adapter**

Create `tradingagents/dataflows/claw_adapter.py`:

```python
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from tradingagents.dataflows.errors import NoMarketDataError, VendorNotConfiguredError
from stockstats import wrap


def _import_claw_services():
    try:
        from clawdata.ai_services import (
            get_ai_company_profile,
            get_ai_corporate_events,
            get_ai_financial_statements,
            get_ai_fundamentals,
            get_ai_ohlcv,
        )
    except Exception as exc:
        raise VendorNotConfiguredError("TradingWeb CLAW AI services are not importable in this runtime.") from exc
    return get_ai_company_profile, get_ai_corporate_events, get_ai_financial_statements, get_ai_fundamentals, get_ai_ohlcv


def fetch_ohlcv_for_adapter(symbol: str, start_date: str, end_date: str):
    *_, get_ai_ohlcv = _import_claw_services()
    return get_ai_ohlcv(symbol.upper(), start_date, end_date)


def _rows_from_payload(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        value = payload.get("results") or payload.get("data") or payload.get("items") or []
        return value if isinstance(value, list) else []
    return []


def _row_value(row: dict, *keys: str):
    for key in keys:
        if key in row and row[key] is not None:
            return row[key]
    return None


def normalize_claw_ohlcv(payload: Any, symbol: str, end_date: str) -> pd.DataFrame:
    rows = _rows_from_payload(payload)
    normalized = []
    cutoff = pd.to_datetime(end_date)
    for row in rows:
        date_value = _row_value(row, "date", "trading_date", "Date")
        if date_value is None:
            continue
        date = pd.to_datetime(date_value, errors="coerce")
        if pd.isna(date) or date > cutoff:
            continue
        normalized.append(
            {
                "Date": date.normalize(),
                "Open": float(_row_value(row, "open", "Open")),
                "High": float(_row_value(row, "high", "High")),
                "Low": float(_row_value(row, "low", "Low")),
                "Close": float(_row_value(row, "close", "Close")),
                "Volume": float(_row_value(row, "volume", "Volume") or 0),
            }
        )
    df = pd.DataFrame(normalized)
    if df.empty:
        raise NoMarketDataError(symbol, symbol.upper(), f"no CLAW rows on or before {end_date}")
    return df.sort_values("Date").reset_index(drop=True)


def load_ohlcv_from_claw(symbol: str, end_date: str, look_back_days: int = 260) -> pd.DataFrame:
    start_date = (datetime.strptime(end_date, "%Y-%m-%d").date() - timedelta(days=max(int(look_back_days), 1))).isoformat()
    payload = fetch_ohlcv_for_adapter(symbol.upper(), start_date, end_date)
    return normalize_claw_ohlcv(payload, symbol, end_date)


def get_claw_stock_data(symbol: str, start_date: str, end_date: str) -> str:
    datetime.strptime(start_date, "%Y-%m-%d")
    datetime.strptime(end_date, "%Y-%m-%d")
    df = load_ohlcv_from_claw(symbol, end_date, look_back_days=600)
    df = df[df["Date"] >= pd.to_datetime(start_date)]
    if df.empty:
        raise NoMarketDataError(symbol, symbol.upper(), f"no CLAW rows between {start_date} and {end_date}")
    csv_string = df.to_csv(index=False)
    header = f"# Stock data for {symbol.upper()} from {start_date} to {end_date}\n"
    header += f"# Source: TradingWeb CLAW\n"
    header += f"# Total records: {len(df)}\n\n"
    return header + csv_string


def get_claw_indicators(symbol: str, indicator: str, curr_date: str, look_back_days: int = 30) -> str:
    df = load_ohlcv_from_claw(symbol, curr_date, look_back_days=max(look_back_days + 80, 120))
    stock_df = wrap(df.copy())
    stock_df[indicator]
    cutoff = pd.to_datetime(curr_date)
    start = cutoff - pd.Timedelta(days=look_back_days)
    window = stock_df[(stock_df["Date"] >= start) & (stock_df["Date"] <= cutoff)].copy()
    lines = [
        f"## {indicator} values from {start.date()} to {curr_date}",
        "",
        f"Source: TradingWeb CLAW",
        f"Symbol: {symbol.upper()}",
        "",
        "| Date | Value |",
        "|---|---:|",
    ]
    for _, row in window.iterrows():
        value = row.get(indicator)
        rendered = "N/A" if pd.isna(value) else str(value)
        lines.append(f"| {pd.to_datetime(row['Date']).strftime('%Y-%m-%d')} | {rendered} |")
    return "\n".join(lines)


def get_claw_fundamentals(symbol: str, curr_date: str | None = None) -> str:
    get_ai_company_profile, _, _, get_ai_fundamentals, _ = _import_claw_services()
    detail = get_ai_company_profile(symbol.upper())
    if detail is None:
        raise NoMarketDataError(symbol, symbol.upper(), "company detail missing in CLAW")
    fundamentals = get_ai_fundamentals(symbol.upper(), curr_date or datetime.utcnow().strftime("%Y-%m-%d"))
    return "\n\n".join(
        [
            f"# CLAW fundamentals for {symbol.upper()}",
            "Currency: VND",
            "Ratio methodology: use CLAW-provided ratios without re-deriving P/E or P/B.",
            f"Company:\n{detail}",
            f"Fundamentals:\n{fundamentals}",
        ]
    )


def _financial_report_rows(symbol: str, report_type: str) -> list[dict]:
    _, _, get_ai_financial_statements, _, _ = _import_claw_services()
    return get_ai_financial_statements(symbol.upper(), report_type, "quarter", datetime.utcnow().strftime("%Y-%m-%d"))


def render_claw_financial_statement(symbol: str, report_type: str) -> str:
    rows = _financial_report_rows(symbol, report_type)
    lines = [
        f"## CLAW {report_type} financial statement for {symbol.upper()}",
        "",
        "Currency: VND",
        "Default unit: preserve CLAW unit field, commonly million VND.",
        "Ratio methodology: use CLAW-provided ratios without re-deriving P/E or P/B.",
        "",
    ]
    if not rows:
        lines.append("NO_DATA_AVAILABLE: CLAW returned no verified financial rows for this statement.")
        return "\n".join(lines)
    for report in rows:
        lines.append(f"### {report.get('report_type', report_type)} {report.get('year')} {report.get('period')}")
        lines.append(f"Schema: {report.get('financial_schema', 'unknown')}")
        lines.append(f"Unit: {report.get('unit') or 'million VND'}")
        lines.append("| Field code | Label | Value | Unit |")
        lines.append("|---|---|---:|---|")
        for value in report.get("values", []):
            label = value.get("label") or value.get("label_en") or ""
            unit = value.get("unit") or report.get("unit") or "million VND"
            lines.append(f"| {value.get('field_code')} | {label} | {value.get('value')} | {unit} |")
        lines.append("")
    return "\n".join(lines)


def get_claw_balance_sheet(symbol: str, curr_date: str | None = None) -> str:
    return render_claw_financial_statement(symbol, "CDKT")


def get_claw_cashflow(symbol: str, curr_date: str | None = None) -> str:
    return render_claw_financial_statement(symbol, "LCTT")


def get_claw_income_statement(symbol: str, curr_date: str | None = None) -> str:
    return render_claw_financial_statement(symbol, "KQKD")


def _render_company_events(symbol: str, curr_date: str | None = None) -> str:
    _, get_ai_corporate_events, _, _, _ = _import_claw_services()
    events = get_ai_corporate_events(symbol.upper(), curr_date or datetime.utcnow().strftime("%Y-%m-%d"), lookback_days=30)
    lines = [
        f"## CLAW corporate events for {symbol.upper()}",
        "",
        "Source: TradingWeb CLAW corporate events and dividends.",
        "| Date | Type | Title |",
        "|---|---|---|",
    ]
    for row in events:
        lines.append(
            f"| {row.get('date') or row.get('ex_date') or row.get('record_date') or ''} | {row.get('type') or row.get('event_type') or 'event'} | {row.get('title') or row.get('content') or row.get('description') or ''} |"
        )
    if len(lines) == 5:
        lines.append("| N/A | N/A | No attributed CLAW corporate events in the configured window. |")
    return "\n".join(lines)


def get_claw_news(symbol: str, curr_date: str | None = None) -> str:
    from tradingagents.dataflows.vn_news_adapter import get_vn_news

    date_value = curr_date or datetime.now().strftime("%Y-%m-%d")
    return _render_company_events(symbol, date_value) + "\n\n" + get_vn_news(symbol, date_value, look_back_days=14)


def get_claw_global_news(curr_date: str | None = None) -> str:
    date_value = curr_date or datetime.now().strftime("%Y-%m-%d")
    return "\n".join(
        [
            "## VN market context",
            "",
            f"Date: {date_value}",
            "Source: TradingWeb CLAW market snapshot, money-flow, and VN-focused news where available.",
            "Use this as Vietnam market context only. Do not infer company-specific catalysts from generic market news.",
        ]
    )


def get_claw_insider_transactions(symbol: str, curr_date: str | None = None) -> str:
    return _render_company_events(symbol, curr_date)


def get_claw_macro_indicators(curr_date: str | None = None) -> str:
    return get_claw_global_news(curr_date)


def get_claw_prediction_markets(curr_date: str | None = None) -> str:
    return "DATA_UNAVAILABLE: prediction markets are outside VN equities scope. Proceed without prediction-market claims."
```

- [ ] **Step 6: Register vendor methods**

Modify `tradingagents/dataflows/interface.py` imports:

```python
from .claw_adapter import (
    get_claw_balance_sheet,
    get_claw_cashflow,
    get_claw_fundamentals,
    get_claw_global_news,
    get_claw_indicators,
    get_claw_income_statement,
    get_claw_insider_transactions,
    get_claw_macro_indicators,
    get_claw_news,
    get_claw_prediction_markets,
    get_claw_stock_data,
)
```

Add `"claw"` to `VENDOR_LIST`.

Add `"claw"` to each compatible `VENDOR_METHODS` entry:

```python
"get_stock_data": {
    "alpha_vantage": get_alpha_vantage_stock,
    "yfinance": get_YFin_data_online,
    "claw": get_claw_stock_data,
},
"get_indicators": {
    "alpha_vantage": get_alpha_vantage_indicator,
    "yfinance": get_stock_stats_indicators_window,
    "claw": get_claw_indicators,
},
"get_fundamentals": {
    "alpha_vantage": get_alpha_vantage_fundamentals,
    "yfinance": get_yfinance_fundamentals,
    "claw": get_claw_fundamentals,
},
"get_balance_sheet": {
    "alpha_vantage": get_alpha_vantage_balance_sheet,
    "yfinance": get_yfinance_balance_sheet,
    "claw": get_claw_balance_sheet,
},
"get_cashflow": {
    "alpha_vantage": get_alpha_vantage_cashflow,
    "yfinance": get_yfinance_cashflow,
    "claw": get_claw_cashflow,
},
"get_income_statement": {
    "alpha_vantage": get_alpha_vantage_income_statement,
    "yfinance": get_yfinance_income_statement,
    "claw": get_claw_income_statement,
},
"get_news": {
    "alpha_vantage": get_alpha_vantage_news,
    "yfinance": get_news_yfinance,
    "claw": get_claw_news,
},
"get_global_news": {
    "yfinance": get_global_news_yfinance,
    "alpha_vantage": get_alpha_vantage_global_news,
    "claw": get_claw_global_news,
},
"get_insider_transactions": {
    "alpha_vantage": get_alpha_vantage_insider_transactions,
    "yfinance": get_yfinance_insider_transactions,
    "claw": get_claw_insider_transactions,
},
"get_macro_indicators": {
    "fred": get_fred_macro_data,
    "claw": get_claw_macro_indicators,
},
"get_prediction_markets": {
    "polymarket": get_polymarket_prediction_markets,
    "claw": get_claw_prediction_markets,
},
```

- [ ] **Step 7: Run TradingAgents adapter tests**

Run:

```bash
pytest tests/test_config_reset.py tests/test_claw_adapter.py -q
```

Expected: PASS.

- [ ] **Step 8: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/vendor/tradingagents/tradingagents/dataflows backend/vendor/tradingagents/tests/test_config_reset.py backend/vendor/tradingagents/tests/test_claw_adapter.py
git commit -m "feat: add CLAW vendor adapter"
```

## Task 5A: Full VN Data Enrichment Adapter

**Files:**
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\dataflows\claw_adapter.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\dataflows\vn_news_adapter.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\dataflows\vn_market_rules.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\dataflows\interface.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\pyproject.toml`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tests\test_vn_enrichment_adapter.py`

**Interfaces:**
- Consumes: TradingWeb `clawdata.ai_services` only for CLAW data.
- Consumes: prefetched `vn_news.prefetched_rows` supplied by TradingWeb `backend/aiagents/news_cache.py`.
- Produces: `render_vn_market_rules(exchange: str | None = None) -> str`.
- Produces: `get_vn_news(symbol: str, curr_date: str, look_back_days: int = 14) -> str`.
- Produces: `get_claw_balance_sheet`, `get_claw_cashflow`, `get_claw_income_statement`, `get_claw_fundamentals`, `get_claw_news`, and `get_claw_global_news` as complete VN enrichment renderers.

- [ ] **Step 1: Write failing enrichment tests**

Create `backend/vendor/tradingagents/tests/test_vn_enrichment_adapter.py`:

```python
from unittest.mock import patch

from tradingagents.dataflows.config import reset_config
from tradingagents.dataflows.claw_adapter import (
    get_claw_balance_sheet,
    get_claw_cashflow,
    get_claw_income_statement,
)
from tradingagents.dataflows.vn_market_rules import render_vn_market_rules
from tradingagents.dataflows.vn_news_adapter import get_vn_news


def test_financial_statement_rendering_includes_vnd_unit_and_statement_type():
    rows = [
        {
            "ticker": "VNM",
            "report_type": "CDKT",
            "year": 2026,
            "period": "Q2",
            "unit": "million VND",
            "values": [
                {"field_code": "bsa1", "label": "Total assets", "value": 1000000, "unit": "million VND"}
            ],
        }
    ]
    with patch("tradingagents.dataflows.claw_adapter.get_ai_financial_statements_for_adapter", return_value=rows):
        output = get_claw_balance_sheet("VNM", curr_date="2026-07-07")
    assert "CDKT" in output
    assert "million VND" in output
    assert "bsa1" in output


def test_news_rendering_uses_prefetched_rows_from_tradingweb():
    reset_config(
        {
            "vn_news": {
                "prefetched_rows": [
                    {
                        "title": "Vinamilk VNM announces quarterly update",
                        "source": "CafeF",
                        "url": "https://cafef.vn/vnm-update.htm",
                        "published_at": "2026-07-06T09:00:00+00:00",
                        "summary": "Company update",
                        "language": "vi",
                    }
                ]
            }
        }
    )
    output = get_vn_news("VNM", "2026-07-07", look_back_days=14, company_name="Vinamilk")
    assert "Vinamilk VNM announces quarterly update" in output
    assert "https://cafef.vn/vnm-update.htm" in output
    assert "2026-07-06" in output


def test_vn_market_rules_render_price_limits_and_settlement():
    output = render_vn_market_rules("HOSE")
    assert "T+2" in output
    assert "+/-7%" in output
    assert "foreign ownership" in output
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```bash
pytest tests/test_vn_enrichment_adapter.py -q
```

Expected: FAIL because `vn_news_adapter`, `vn_market_rules`, and complete financial-statement renderers are missing.

- [ ] **Step 3: Implement VN market rules renderer**

Create `tradingagents/dataflows/vn_market_rules.py`:

```python
PRICE_LIMITS = {"HOSE": "+/-7%", "HNX": "+/-10%", "UPCOM": "+/-15%"}


def render_vn_market_rules(exchange: str | None = None) -> str:
    exchange_key = (exchange or "HOSE").upper()
    limit = PRICE_LIMITS.get(exchange_key, "HOSE +/-7%, HNX +/-10%, UPCOM +/-15%")
    return "\n".join(
        [
            "## Vietnam market rules",
            "",
            "- Settlement cycle for listed equities is T+2.",
            f"- Daily price limit for {exchange_key} is {limit}.",
            "- Opening and closing auctions use ATO/ATC where applicable.",
            "- Prices and financial statements are in VND unless explicitly labeled otherwise.",
            "- Foreign ownership limits and remaining foreign room can affect whether foreign investors can buy.",
            "- Do not recommend same-day round trips in newly purchased listed shares.",
        ]
    )
```

- [ ] **Step 4: Implement prefetched-row VN news adapter**

Create `tradingagents/dataflows/vn_news_adapter.py`:

```python
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
import re

from tradingagents.dataflows.config import get_config


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_curr_date(curr_date: str) -> datetime:
    parsed = datetime.fromisoformat(str(curr_date).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = datetime.combine(parsed.date(), time.max, tzinfo=timezone.utc)
    return _as_utc(parsed)


def _parse_published_at(value: str | datetime | None) -> datetime | None:
    if isinstance(value, datetime):
        return _as_utc(value)
    if not value:
        return None
    try:
        return _as_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def normalize_news_rows(rows: list[dict], curr_date: str, look_back_days: int, include_stale: bool = False) -> list[dict]:
    cutoff = _parse_curr_date(curr_date)
    start = cutoff - timedelta(days=look_back_days)
    normalized = []
    for row in rows:
        title = _clean_text(str(row.get("title") or ""))
        source = _clean_text(str(row.get("source") or row.get("source_name") or ""))
        url = _clean_text(str(row.get("url") or ""))
        published = _parse_published_at(row.get("published_at"))
        if not title or not source or not url or published is None:
            continue
        is_stale = published < start or published > cutoff + timedelta(days=1)
        if is_stale and not include_stale:
            continue
        normalized.append(
            {
                "title": title,
                "source": source,
                "url": url,
                "published_at": published.isoformat(),
                "summary": _clean_text(str(row.get("summary") or "")),
                "language": _clean_text(str(row.get("language") or "vi")),
                "matched_terms": row.get("matched_terms") or [],
                "relevance_score": row.get("relevance_score"),
                "source_quality": _clean_text(str(row.get("source_quality") or "")),
                "is_stale": is_stale,
                "stale_reason": _clean_text(str(row.get("stale_reason") or "")),
            }
        )
    return normalized


def get_vn_news(symbol: str, curr_date: str, look_back_days: int = 14, company_name: str = "") -> str:
    config = get_config().get("vn_news") or {}
    rows = normalize_news_rows(config.get("prefetched_rows") or [], curr_date, look_back_days)
    lines = [
        f"## VN news for {symbol.upper()}",
        "",
        "Sources: TradingWeb-prefetched CLAW events and VN RSS/news rows.",
        "Rules: use only attributed rows below. Do not infer unreported catalysts.",
        "",
        "| Date | Source | Title | URL |",
        "|---|---|---|---|",
    ]
    if not rows:
        lines.append("| N/A | N/A | No recent attributed VN news found. Do not infer unreported catalysts. | N/A |")
    for row in rows:
        lines.append(f"| {row['published_at'][:10]} | {row['source']} | {row['title']} | {row['url']} |")
    return "\n".join(lines)
```

- [ ] **Step 5: Implement complete financial statement renderers**

Add these helpers to `tradingagents/dataflows/claw_adapter.py`:

```python
def get_ai_financial_statements_for_adapter(symbol: str, report_type: str, curr_date: str | None = None):
    _, _, get_ai_financial_statements, _, _ = _import_claw_services()
    return get_ai_financial_statements(
        symbol.upper(),
        report_type,
        "quarter",
        curr_date or datetime.utcnow().strftime("%Y-%m-%d"),
    )


def render_claw_financial_statement(symbol: str, report_type: str, curr_date: str | None = None) -> str:
    rows = get_ai_financial_statements_for_adapter(symbol, report_type, curr_date)
    lines = [
        f"## CLAW {report_type} financial statement for {symbol.upper()}",
        "",
        "Currency: VND",
        "Default scale: preserve CLAW unit field, commonly million VND.",
        "Ratio methodology: use CLAW-provided ratios without re-deriving P/E or P/B.",
        "",
    ]
    for report in rows:
        lines.append(f"### {report.get('report_type', report_type)} {report.get('year')} {report.get('period')}")
        lines.append(f"Unit: {report.get('unit') or 'million VND'}")
        lines.append("| Field code | Label | Value | Unit |")
        lines.append("|---|---|---:|---|")
        for value in report.get("values", []):
            lines.append(
                f"| {value.get('field_code')} | {value.get('label') or value.get('label_en') or ''} | {value.get('value')} | {value.get('unit') or report.get('unit') or 'million VND'} |"
            )
    return "\n".join(lines)


def get_claw_balance_sheet(symbol: str, curr_date: str | None = None) -> str:
    return render_claw_financial_statement(symbol, "CDKT", curr_date)


def get_claw_cashflow(symbol: str, curr_date: str | None = None) -> str:
    return render_claw_financial_statement(symbol, "LCTT", curr_date)


def get_claw_income_statement(symbol: str, curr_date: str | None = None) -> str:
    return render_claw_financial_statement(symbol, "KQKD", curr_date)
```

Do not import `clawdata.queries` from the vendored package. All TradingWeb data access in `claw_adapter.py` must go through `_import_claw_services()` and `clawdata.ai_services`.

- [ ] **Step 6: Implement complete news renderers**

Modify `tradingagents/dataflows/claw_adapter.py`:

```python
from tradingagents.dataflows.vn_news_adapter import get_vn_news


def get_claw_news(symbol: str, curr_date: str | None = None) -> str:
    return get_vn_news(symbol, curr_date or datetime.now().strftime("%Y-%m-%d"), look_back_days=14)


def get_claw_global_news(curr_date: str | None = None) -> str:
    date_value = curr_date or datetime.now().strftime("%Y-%m-%d")
    return "\n".join(
        [
            "## VN market context",
            "",
            f"Date: {date_value}",
            "Source: TradingWeb CLAW market snapshot and Vietnamese market news where available.",
            "Use this as Vietnam market context only. Do not infer company-specific catalysts from generic market news.",
        ]
    )
```

- [ ] **Step 7: Run enrichment tests**

Run:

```bash
pytest tests/test_vn_enrichment_adapter.py tests/test_claw_adapter.py -q
```

Expected: PASS.

- [ ] **Step 8: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/vendor/tradingagents/pyproject.toml backend/vendor/tradingagents/tradingagents/dataflows backend/vendor/tradingagents/tests/test_vn_enrichment_adapter.py
git commit -m "feat: add full VN data enrichment adapter"
```

## Task 5B: TradingWeb VN News Sources, Cache, and Prefetch

**Files:**
- Create: `backend/aiagents/news_sources.py`
- Create: `backend/aiagents/news_normalization.py`
- Create: `backend/aiagents/news_cache.py`
- Modify: `backend/aiagents/tests.py`

**Interfaces:**
- Consumes: `AnalysisRun`, `AnalysisNewsItem`, `news_bot` source/feed/filter ideas.
- Produces: `fetch_vn_rss_articles(categories: list[str] | None = None, max_per_source: int = 30) -> list[RawNewsArticle]`.
- Produces: `collect_vn_news_rows(symbol: str, curr_date: str, look_back_days: int = 14, company_name: str = "") -> list[dict]`.
- Produces: `replace_run_news_items(run: AnalysisRun, rows: list[dict]) -> list[AnalysisNewsItem]`.
- Produces: `prefetch_news_rows_for_run(run: AnalysisRun) -> list[dict]`.
- Produces: `serialize_news_items(items: list[AnalysisNewsItem]) -> list[dict]`.

- [ ] **Step 1: Add failing news cache tests**

Append to `backend/aiagents/tests.py`:

```python
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from aiagents.models import AnalysisNewsItem, AnalysisRun, tenant_key_for_user
from aiagents.news_cache import prefetch_news_rows_for_run, replace_run_news_items

User = get_user_model()


class AiNewsCacheTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="newscache@example.com",
            username="newscache",
            password="StrongPass123!",
        )
        self.run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=date(2026, 7, 7),
            config_snapshot={"vn_news": {"max_age_days": 14}},
            disclaimer_version="ai-vn-risk-v1",
        )

    def test_replace_run_news_items_persists_attribution_and_stale_flag(self):
        rows = [
            {
                "title": "Vinamilk VNM announces quarterly update",
                "source": "CafeF",
                "url": "https://cafef.vn/vnm-update.htm",
                "published_at": "2026-07-06T09:00:00+00:00",
                "summary": "Company update",
                "language": "vi",
                "is_stale": False,
                "relevance": "matched alias: VNM",
            }
        ]
        items = replace_run_news_items(self.run, rows)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source_name, "CafeF")
        self.assertFalse(items[0].is_stale)
        self.assertEqual(items[0].raw_payload["relevance"], "matched alias: VNM")

    @patch("aiagents.news_cache.collect_news_rows_from_sources")
    def test_prefetch_news_rows_for_run_fetches_once_and_serializes_db_rows(self, collect_mock):
        collect_mock.return_value = [
            {
                "title": "Vinamilk VNM announces quarterly update",
                "source": "CafeF",
                "url": "https://cafef.vn/vnm-update.htm",
                "published_at": "2026-07-06T09:00:00+00:00",
                "summary": "Company update",
                "language": "vi",
                "is_stale": False,
            }
        ]
        rows = prefetch_news_rows_for_run(self.run)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "CafeF")
        self.assertEqual(AnalysisNewsItem.objects.filter(analysis_run=self.run).count(), 1)
        collect_mock.assert_called_once()
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```bash
python manage.py test aiagents.tests.AiNewsCacheTests -v 2
```

Expected: FAIL because `backend/aiagents/news_sources.py`, `backend/aiagents/news_normalization.py`, and `backend/aiagents/news_cache.py` do not exist.

- [ ] **Step 3: Implement TradingWeb news source helpers**

Create `backend/aiagents/news_sources.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
import logging
import re
from typing import Iterable
from urllib.parse import quote_plus

import feedparser
import requests

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RawNewsArticle:
    title: str
    url: str
    source_name: str
    published_at: datetime | None = None
    summary: str = ""
    keywords: tuple[str, ...] = ()


CATEGORY_FEEDS: dict[str, dict[str, list[str]]] = {
    "stock_market": {
        "vnexpress": ["https://vnexpress.net/rss/kinh-doanh.rss"],
        "cafef": ["https://cafef.vn/thi-truong-chung-khoan.rss"],
        "vietstock": ["https://vietstock.vn/830/chung-khoan/co-phieu.rss"],
    },
    "macro": {
        "cafef": ["https://cafef.vn/vi-mo-dau-tu.rss"],
        "vietstock": ["https://vietstock.vn/761/kinh-te/vi-mo.rss"],
    },
    "banking": {"cafef": ["https://cafef.vn/tai-chinh-ngan-hang.rss"]},
    "real_estate": {"cafef": ["https://cafef.vn/bat-dong-san.rss"]},
    "business": {
        "vnexpress": ["https://vnexpress.net/rss/kinh-doanh.rss"],
        "cafef": ["https://cafef.vn/doanh-nghiep.rss"],
        "vietstock": ["https://vietstock.vn/737/doanh-nghiep/hoat-dong-kinh-doanh.rss"],
    },
    "insider": {"vietstock": ["https://vietstock.vn/739/chung-khoan/giao-dich-noi-bo.rss"]},
    "ipo_listing": {"vietstock": ["https://vietstock.vn/741/chung-khoan/niem-yet.rss"]},
}

DEFAULT_CATEGORIES = ["stock_market", "business", "macro", "banking", "real_estate"]
SOURCE_NAMES = {"vnexpress": "VnExpress", "cafef": "CafeF", "vietstock": "VietStock"}
SOURCE_PRIORITY = {"VietStock": 3, "CafeF": 2, "VnExpress": 1, "Google News RSS": 0}
GENERIC_COMPANY_TOKENS = {"cong", "ctcp", "phan", "tap", "doan", "tong", "ngan", "hang", "viet", "nam", "vietnam", "corporation", "group", "jsc"}
HTML_TAG_RE = re.compile(r"<[^>]+>")


def clean_text(value: str) -> str:
    clean = HTML_TAG_RE.sub("", value or "")
    return re.sub(r"\s+", " ", clean).strip()


def iter_feed_urls(categories: Iterable[str] | None) -> list[tuple[str, str]]:
    chosen = list(categories or DEFAULT_CATEGORIES)
    seen: set[tuple[str, str]] = set()
    feeds: list[tuple[str, str]] = []
    for category in chosen:
        for source_key, urls in CATEGORY_FEEDS.get(category, {}).items():
            for url in urls:
                key = (source_key, url)
                if key not in seen:
                    seen.add(key)
                    feeds.append((source_key, url))
    return feeds


def parse_entry_date(entry) -> datetime | None:
    value = entry.get("published") or entry.get("updated")
    if not value:
        return None
    try:
        return parsedate_to_datetime(value)
    except Exception:
        return None


def source_headers(source_key: str) -> dict[str, str]:
    referer = "https://vietstock.vn/" if source_key == "vietstock" else "https://www.google.com/"
    return {
        "User-Agent": "Mozilla/5.0 (compatible; TradingWebNewsBot/1.0)",
        "Accept": "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5",
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
        "Referer": referer,
    }


def parse_feed(source_key: str, url: str, limit: int) -> list[RawNewsArticle]:
    source_name = SOURCE_NAMES[source_key]
    response = requests.get(url, timeout=15, headers=source_headers(source_key))
    response.raise_for_status()
    feed = feedparser.parse(response.text)
    articles: list[RawNewsArticle] = []
    for entry in feed.entries[:limit]:
        link = str(entry.get("link") or "").strip()
        title = clean_text(str(entry.get("title") or ""))
        if not title or not link:
            continue
        tags = tuple(tag.get("term", "") for tag in getattr(entry, "tags", []) if tag.get("term"))
        articles.append(
            RawNewsArticle(
                title=title,
                url=link,
                source_name=source_name,
                published_at=parse_entry_date(entry),
                summary=clean_text(str(entry.get("description") or entry.get("summary") or "")),
                keywords=tags,
            )
        )
    return articles


def fetch_vn_rss_articles(categories: list[str] | None = None, max_per_source: int = 30) -> list[RawNewsArticle]:
    articles: list[RawNewsArticle] = []
    counts: dict[str, int] = {}
    seen_urls: set[str] = set()
    for source_key, url in iter_feed_urls(categories):
        remaining = max_per_source - counts.get(source_key, 0)
        if remaining <= 0:
            continue
        try:
            for article in parse_feed(source_key, url, remaining):
                if article.url in seen_urls:
                    continue
                seen_urls.add(article.url)
                articles.append(article)
                counts[source_key] = counts.get(source_key, 0) + 1
        except Exception as exc:
            logger.warning("VN RSS fetch failed source=%s url=%s error=%s", source_key, url, exc)
    return articles


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_curr_date(curr_date: str) -> datetime:
    parsed = datetime.fromisoformat(str(curr_date).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = datetime.combine(parsed.date(), time.max, tzinfo=timezone.utc)
    return as_utc(parsed)


def parse_published_at(value: str | datetime | None) -> datetime | None:
    if isinstance(value, datetime):
        return as_utc(value)
    if not value:
        return None
    try:
        return as_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


def aliases(symbol: str, company_name: str = "", configured_aliases: dict | None = None) -> set[str]:
    result = {symbol.upper(), symbol.casefold()}
    clean_name = clean_text(company_name)
    if clean_name:
        result.add(clean_name.casefold())
        for token in re.split(r"\W+", clean_name.casefold()):
            if len(token) >= 4 and token not in GENERIC_COMPANY_TOKENS:
                result.add(token)
    for alias in (configured_aliases or {}).get(symbol.upper(), []):
        result.add(str(alias).casefold())
    return {alias for alias in result if alias}


def relevance_reason(article: RawNewsArticle, alias_set: set[str]) -> str:
    text = re.sub(r"[^\w\s]", " ", f"{article.title} {article.summary} {' '.join(article.keywords)}".casefold())
    for alias in sorted(alias_set, key=len, reverse=True):
        if alias.casefold() in text:
            return f"matched alias: {alias}"
    return ""


def title_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.casefold(), b.casefold()).ratio()


def dedupe_rows(rows: list[dict]) -> list[dict]:
    kept: list[dict] = []
    for row in sorted(rows, key=lambda r: SOURCE_PRIORITY.get(r["source"], 0), reverse=True):
        if any(row["url"] == old["url"] or title_similarity(row["title"], old["title"]) >= 0.86 for old in kept):
            continue
        kept.append(row)
    return kept


def fetch_google_news_rss(symbol: str, company_name: str, curr_date: str, look_back_days: int) -> list[dict]:
    query = quote_plus(f"{symbol} {company_name or symbol} co phieu")
    url = f"https://news.google.com/rss/search?q={query}&hl=vi&gl=VN&ceid=VN:vi"
    response = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
    response.raise_for_status()
    feed = feedparser.parse(response.text)
    rows = []
    for entry in feed.entries[:20]:
        rows.append(
            {
                "title": clean_text(str(entry.get("title") or "")),
                "source": "Google News RSS",
                "url": str(entry.get("link") or ""),
                "published_at": str(entry.get("published") or ""),
                "summary": clean_text(str(entry.get("summary") or "")),
                "language": "vi",
                "relevance": "google_news_query",
            }
        )
    return rows


def normalize_news_rows(rows: list[dict], curr_date: str, look_back_days: int, include_stale: bool = False) -> list[dict]:
    cutoff = parse_curr_date(curr_date)
    start = cutoff - timedelta(days=look_back_days)
    normalized = []
    for row in rows:
        title = clean_text(str(row.get("title") or ""))
        source = clean_text(str(row.get("source") or row.get("source_name") or ""))
        url = clean_text(str(row.get("url") or ""))
        published = parse_published_at(row.get("published_at"))
        if not title or not source or not url or published is None:
            continue
        is_stale = published < start or published > cutoff + timedelta(days=1)
        if is_stale and not include_stale:
            continue
        normalized.append(
            {
                "title": title,
                "source": source,
                "url": url,
                "published_at": published.isoformat(),
                "summary": clean_text(str(row.get("summary") or "")),
                "language": clean_text(str(row.get("language") or "vi")),
                "matched_terms": row.get("matched_terms") or ([row.get("relevance")] if row.get("relevance") else []),
                "relevance_score": row.get("relevance_score", 0.75 if row.get("relevance") else 0.0),
                "source_quality": clean_text(str(row.get("source_quality") or "financial_media")),
                "is_stale": is_stale,
                "stale_reason": "outside configured lookback window" if is_stale else "",
                "relevance": clean_text(str(row.get("relevance") or "")),
            }
        )
    return dedupe_rows(normalized)


def collect_vn_news_rows(
    symbol: str,
    curr_date: str,
    look_back_days: int = 14,
    company_name: str = "",
    categories: list[str] | None = None,
    max_per_source: int = 30,
    min_web_news_rows: int = 2,
    allow_google_news_fallback: bool = True,
    configured_aliases: dict | None = None,
) -> list[dict]:
    alias_set = aliases(symbol, company_name, configured_aliases)
    rows: list[dict] = []
    for article in fetch_vn_rss_articles(categories=categories, max_per_source=max_per_source):
        reason = relevance_reason(article, alias_set)
        if not reason:
            continue
        rows.append(
            {
                "title": article.title,
                "source": article.source_name,
                "url": article.url,
                "published_at": article.published_at.isoformat() if article.published_at else "",
                "summary": article.summary,
                "language": "vi",
                "matched_terms": [reason],
                "relevance_score": 0.80,
                "source_quality": SOURCE_PRIORITY.get(article.source_name, "financial_media"),
                "relevance": reason,
            }
        )
    if len(rows) < min_web_news_rows and allow_google_news_fallback:
        rows.extend(fetch_google_news_rss(symbol, company_name, curr_date, look_back_days))
    return normalize_news_rows(rows, curr_date, look_back_days)
```

- [ ] **Step 4: Add normalization module boundary**

Create `backend/aiagents/news_normalization.py` by moving these pure helpers out of `backend/aiagents/news_sources.py` after Step 3:

```python
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from difflib import SequenceMatcher
import re

GENERIC_COMPANY_TOKENS = {
    "cong",
    "cong ty",
    "co phan",
    "tap doan",
    "holdings",
    "jsc",
    "corp",
    "corporation",
}


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_curr_date(curr_date: str) -> datetime:
    parsed = datetime.fromisoformat(str(curr_date).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = datetime.combine(parsed.date(), time.max, tzinfo=timezone.utc)
    return as_utc(parsed)


def aliases(symbol: str, company_name: str = "", configured_aliases: dict | None = None) -> set[str]:
    values = {symbol.upper(), symbol.lower()}
    if company_name:
        values.add(company_name)
        for token in re.split(r"[,\\-()\\s]+", company_name):
            cleaned = clean_text(token).lower()
            if cleaned and cleaned not in GENERIC_COMPANY_TOKENS and len(cleaned) >= 3:
                values.add(cleaned)
    for value in (configured_aliases or {}).get(symbol.upper(), []):
        if value:
            values.add(str(value))
    return {clean_text(value) for value in values if clean_text(value)}


def relevance_reason(title: str, summary: str, url: str, alias_set: set[str]) -> tuple[str, float, list[str]]:
    haystack = f"{title} {summary} {url}".lower()
    matched = [alias for alias in alias_set if alias.lower() in haystack]
    if matched:
        return f"matched aliases: {', '.join(sorted(matched))}", 0.90, sorted(matched)
    best = max((SequenceMatcher(None, alias.lower(), haystack).ratio() for alias in alias_set), default=0)
    if best >= 0.62:
        return "fuzzy company-name match", 0.62, []
    return "", 0.0, []


def dedupe_rows(rows: list[dict]) -> list[dict]:
    seen = set()
    output = []
    for row in rows:
        key = (clean_text(row.get("title", "")).lower(), clean_text(row.get("source", "")).lower())
        if key in seen:
            continue
        seen.add(key)
        output.append(row)
    return output
```

Then update `backend/aiagents/news_sources.py` to import these helpers:

```python
from aiagents.news_normalization import aliases, clean_text, dedupe_rows, parse_curr_date, relevance_reason
```

- [ ] **Step 5: Implement news cache and prefetch helpers**

Create `backend/aiagents/news_cache.py`:

```python
from __future__ import annotations

from datetime import datetime, time, timezone
from typing import Iterable

from django.utils.dateparse import parse_date, parse_datetime

from aiagents.models import AnalysisNewsItem, AnalysisRun


def _clean(value) -> str:
    return str(value or "").strip()


def _parse_published_at(value) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = parse_datetime(_clean(value))
        if parsed is None:
            parsed_date = parse_date(_clean(value))
            if parsed_date is None:
                return None
            parsed = datetime.combine(parsed_date, time.min)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _company_name_from_detail(detail) -> str:
    if not detail:
        return ""
    if isinstance(detail, dict):
        for key in ("company_name", "name", "short_name", "organ_name", "ticker_name"):
            if detail.get(key):
                return _clean(detail[key])
        return ""
    for key in ("company_name", "name", "short_name", "organ_name", "ticker_name"):
        value = getattr(detail, key, "")
        if value:
            return _clean(value)
    return ""


def get_company_name_for_run(run: AnalysisRun) -> str:
    try:
        from clawdata.ai_services import get_ai_company_profile
    except Exception:
        return ""
    try:
        return _company_name_from_detail(get_ai_company_profile(run.ticker))
    except Exception:
        return ""


def replace_run_news_items(run: AnalysisRun, rows: Iterable[dict]) -> list[AnalysisNewsItem]:
    AnalysisNewsItem.objects.filter(analysis_run=run).delete()
    objects: list[AnalysisNewsItem] = []
    for row in rows:
        title = _clean(row.get("title"))
        source = _clean(row.get("source") or row.get("source_name"))
        url = _clean(row.get("url"))
        published_at = _parse_published_at(row.get("published_at"))
        if not title or not source:
            continue
        objects.append(
            AnalysisNewsItem(
                analysis_run=run,
                ticker=run.ticker.upper(),
                title=title[:500],
                source_name=source[:160],
                url=url[:1000],
                published_at=published_at,
                language=_clean(row.get("language") or "vi")[:16],
                summary=_clean(row.get("summary")),
                matched_terms=list(row.get("matched_terms") or []),
                relevance_score=row.get("relevance_score"),
                source_quality=_clean(row.get("source_quality"))[:40],
                is_stale=bool(row.get("is_stale", False)),
                stale_reason=_clean(row.get("stale_reason"))[:255],
                raw_payload=dict(row),
            )
        )
    if objects:
        AnalysisNewsItem.objects.bulk_create(objects)
    return list(AnalysisNewsItem.objects.filter(analysis_run=run).order_by("-published_at", "id"))


def serialize_news_items(items: Iterable[AnalysisNewsItem]) -> list[dict]:
    rows = []
    for item in items:
        rows.append(
            {
                "title": item.title,
                "source": item.source_name,
                "url": item.url,
                "published_at": item.published_at.isoformat() if item.published_at else "",
                "summary": item.summary,
                "language": item.language,
                "matched_terms": item.matched_terms,
                "relevance_score": None if item.relevance_score is None else float(item.relevance_score),
                "source_quality": item.source_quality,
                "is_stale": item.is_stale,
                "stale_reason": item.stale_reason,
                "raw_payload": item.raw_payload,
            }
        )
    return rows


def collect_news_rows_from_sources(run: AnalysisRun, company_name: str) -> list[dict]:
    from aiagents.news_sources import collect_vn_news_rows

    config = run.config_snapshot.get("vn_news") or {}
    max_age_days = int(config.get("max_age_days", 14))
    return collect_vn_news_rows(
        run.ticker,
        str(run.analysis_date),
        look_back_days=max_age_days,
        company_name=company_name,
        categories=config.get("categories"),
        max_per_source=int(config.get("max_per_source", 30)),
        min_web_news_rows=int(config.get("min_web_news_rows", 2)),
        allow_google_news_fallback=bool(config.get("allow_google_news_fallback", True)),
        configured_aliases=config.get("aliases") or {},
    )


def prefetch_news_rows_for_run(run: AnalysisRun) -> list[dict]:
    company_name = get_company_name_for_run(run)
    rows = collect_news_rows_from_sources(run, company_name)
    items = replace_run_news_items(run, rows)
    return serialize_news_items(items)
```

- [ ] **Step 6: Run news cache tests**

Run:

```bash
python manage.py test aiagents.tests.AiNewsCacheTests -v 2
```

Expected: PASS.

- [ ] **Step 7: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/aiagents/news_sources.py backend/aiagents/news_normalization.py backend/aiagents/news_cache.py backend/aiagents/tests.py
git commit -m "feat: persist VN news cache for AI analysis"
```

## Task 6: Vendor-Aware Snapshot, Identity, Returns, and Memory Hooks

**Files:**
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\dataflows\market_data_validator.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\agents\utils\agent_utils.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\graph\trading_graph.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tradingagents\default_config.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents\tests\test_vn_vendor_paths.py`

**Interfaces:**
- Consumes: `get_config()` and `load_ohlcv_from_claw`.
- Produces: `build_verified_market_snapshot()` using CLAW when configured.
- Produces: `_fetch_returns()` using CLAW for `market = "VN"`.
- Produces: optional config key `external_memory_log`.

- [ ] **Step 1: Add failing vendor-path tests**

Create `tests/test_vn_vendor_paths.py`:

```python
from unittest.mock import patch

import pandas as pd

from tradingagents.dataflows.config import reset_config
from tradingagents.dataflows.market_data_validator import build_verified_market_snapshot
from tradingagents.graph.trading_graph import TradingAgentsGraph


def test_verified_snapshot_uses_claw_loader_when_configured():
    reset_config({"data_vendors": {"technical_indicators": "claw"}})
    df = pd.DataFrame(
        [
            {"Date": pd.Timestamp("2026-07-06"), "Open": 10, "High": 11, "Low": 9, "Close": 10, "Volume": 1000},
            {"Date": pd.Timestamp("2026-07-07"), "Open": 11, "High": 12, "Low": 10, "Close": 11, "Volume": 2000},
        ]
    )
    with patch("tradingagents.dataflows.market_data_validator.load_ohlcv_from_claw", return_value=df) as loader:
        output = build_verified_market_snapshot("VNM", "2026-07-07", look_back_days=2)
    loader.assert_called_once()
    assert "Verified market data snapshot for VNM" in output


def test_vn_fetch_returns_uses_claw_not_yfinance():
    graph = TradingAgentsGraph.__new__(TradingAgentsGraph)
    graph.config = {"market": "VN", "benchmark_ticker": "VNINDEX"}
    prices = pd.DataFrame(
        [
            {"Date": pd.Timestamp("2026-07-01"), "Close": 100},
            {"Date": pd.Timestamp("2026-07-02"), "Close": 105},
        ]
    )
    benchmark = pd.DataFrame(
        [
            {"Date": pd.Timestamp("2026-07-01"), "Close": 1000},
            {"Date": pd.Timestamp("2026-07-02"), "Close": 1010},
        ]
    )
    with patch("tradingagents.graph.trading_graph.load_ohlcv_from_claw", side_effect=[prices, benchmark]):
        raw, alpha, days = graph._fetch_returns("VNM", "2026-07-01", holding_days=1, benchmark="VNINDEX")
    assert round(raw, 4) == 0.05
    assert round(alpha, 4) == 0.04
    assert days == 1


def test_vn_instrument_context_includes_market_rules():
    graph = TradingAgentsGraph.__new__(TradingAgentsGraph)
    graph.config = {
        "market": "VN",
        "market_rules": {"settlement_cycle": "T+2", "currency": "VND"},
    }
    with patch("tradingagents.graph.trading_graph.resolve_instrument_identity", return_value={"company_name": "Vinamilk"}):
        context = graph.resolve_instrument_context("VNM", "stock")
    assert "T+2" in context
    assert "VND" in context
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```bash
pytest tests/test_vn_vendor_paths.py -q
```

Expected: FAIL because the validator and returns still use yfinance paths.

- [ ] **Step 3: Make snapshot vendor-aware**

Modify `tradingagents/dataflows/market_data_validator.py` imports:

```python
from tradingagents.dataflows.claw_adapter import load_ohlcv_from_claw
from tradingagents.dataflows.config import get_config
from tradingagents.dataflows.stockstats_utils import load_ohlcv
```

Replace `_verified_rows` loader block:

```python
    config = get_config()
    vendor = config.get("data_vendors", {}).get("technical_indicators") or config.get("data_vendors", {}).get("core_stock_apis")
    if vendor == "claw":
        data = load_ohlcv_from_claw(symbol, curr_date, look_back_days=260)
    else:
        data = load_ohlcv(symbol, curr_date)
```

- [ ] **Step 4: Make instrument identity vendor-aware**

Modify `tradingagents/agents/utils/agent_utils.py` by adding a CLAW identity helper near `resolve_instrument_identity`:

```python
def resolve_claw_instrument_identity(ticker: str) -> dict:
    try:
        from clawdata.queries import fetch_company_detail
    except Exception:
        return {}
    detail = fetch_company_detail(ticker.upper())
    if not detail:
        return {}
    return {
        "symbol": ticker.upper(),
        "name": detail.get("name") or detail.get("company_name") or "",
        "exchange": detail.get("exchange") or "",
        "sector": detail.get("icb_level1_name") or detail.get("sector") or "",
        "industry": detail.get("icb_level4_name") or detail.get("industry") or "",
        "source": "claw",
    }
```

Then make `resolve_instrument_identity` check configured vendor first:

```python
from tradingagents.dataflows.config import get_config


config = get_config()
if config.get("market") == "VN" or config.get("data_vendors", {}).get("core_stock_apis") == "claw":
    identity = resolve_claw_instrument_identity(ticker)
    if identity:
        return identity
```

- [ ] **Step 5: Correct output language design comment**

Modify `tradingagents/default_config.py` near `output_language`:

```python
    # Output language for all customer-facing agent text.
    # Current prompts append get_language_instruction() to analysts,
    # researchers, debaters, managers, trader, and portfolio manager, so
    # non-English runs are localized end-to-end.
    "output_language": "English",
```

- [ ] **Step 6: Inject VN market rules into instrument context**

Modify `TradingAgentsGraph.resolve_instrument_context` in `tradingagents/graph/trading_graph.py`:

```python
    def resolve_instrument_context(self, ticker: str, asset_type: str = "stock") -> str:
        identity = resolve_instrument_identity(ticker)
        context = build_instrument_context(ticker, asset_type, identity)
        if self.config.get("market") == "VN":
            rules = self.config.get("market_rules", {})
            lines = [
                "",
                "## Vietnam market rules",
                f"- Settlement cycle: {rules.get('settlement_cycle', 'T+2')}",
                f"- Currency: {rules.get('currency', 'VND')}",
                "- Daily price limits: HOSE +/-7%, HNX +/-10%, UPCOM +/-15%.",
                "- Opening and closing auctions use ATO/ATC where applicable.",
                "- Foreign ownership limits and remaining foreign room can affect foreign investor execution.",
                "- Do not recommend same-day round trips in newly purchased listed shares.",
            ]
            context = context + "\n" + "\n".join(lines)
        return context
```

- [ ] **Step 7: Make graph config reset and memory injectable**

Modify imports in `tradingagents/graph/trading_graph.py`:

```python
from tradingagents.dataflows.claw_adapter import load_ohlcv_from_claw
from tradingagents.dataflows.config import reset_config
```

Replace constructor config update:

```python
self.config = config or DEFAULT_CONFIG
reset_config(self.config)
```

Replace memory log initialization:

```python
self.memory_log = self.config.get("external_memory_log") or TradingMemoryLog(self.config)
```

- [ ] **Step 8: Make realized returns use CLAW in VN mode**

Modify `_fetch_returns` in `tradingagents/graph/trading_graph.py`:

```python
        try:
            if self.config.get("market") == "VN":
                stock = load_ohlcv_from_claw(ticker, end_str, look_back_days=holding_days + 10)
                bench = load_ohlcv_from_claw(benchmark, end_str, look_back_days=holding_days + 10)
                stock = stock[stock["Date"] >= pd.to_datetime(trade_date)].sort_values("Date")
                bench = bench[bench["Date"] >= pd.to_datetime(trade_date)].sort_values("Date")
            else:
                from tradingagents.dataflows.symbol_utils import normalize_symbol
                stock = yf.Ticker(normalize_symbol(ticker)).history(start=trade_date, end=end_str)
                bench = yf.Ticker(benchmark).history(start=trade_date, end=end_str)
```

Also add local import near top of the function:

```python
import pandas as pd
```

- [ ] **Step 9: Set VN benchmark default in TradingWeb config builder**

This step is implemented in Task 7, but Task 6 must support this config:

```python
{
    "market": "VN",
    "benchmark_ticker": "VNINDEX",
    "data_vendors": {
        "core_stock_apis": "claw",
        "technical_indicators": "claw",
        "fundamental_data": "claw",
        "news_data": "claw",
        "macro_data": "claw",
        "prediction_markets": "claw"
    }
}
```

- [ ] **Step 10: Run vendor-path tests**

Run:

```bash
pytest tests/test_vn_vendor_paths.py -q
```

Expected: PASS.

- [ ] **Step 11: Commit checkpoint**

Run only when the user wants commits:

```bash
git add tradingagents/dataflows tradingagents/agents tradingagents/graph tests/test_vn_vendor_paths.py
git commit -m "feat: make VN analysis paths vendor aware"
```

## Task 7: TradingWeb Runtime Bridge to Real TradingAgents

**Files:**
- Create: `backend/aiagents/runtime.py`
- Modify: `backend/aiagents/tasks.py`
- Modify: `backend/aiagents/tests.py`
- Modify: `.env.example`
- Modify: `.env.prod.example`
- Modify: `backend/config/settings.py`

**Interfaces:**
- Consumes: `DbUsageCallbackHandler`, `AnalysisRun`.
- Produces: `build_tradingagents_config(run: AnalysisRun, prefetched_news_rows: list[dict] | None = None) -> dict`.
- Produces: `run_tradingagents_for_run(run: AnalysisRun) -> dict` replacing the mock task shell.

- [ ] **Step 1: Add failing runtime tests**

Append to `backend/aiagents/tests.py`:

```python
from aiagents.runtime import build_tradingagents_config, summarize_final_state


class AiTradingAgentsRuntimeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="runtime@example.com",
            username="runtimeuser",
            password="StrongPass123!",
        )
        self.run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=timezone.localdate(),
            config_snapshot={"market": "VN", "analysts": ["market"]},
            disclaimer_version="ai-vn-risk-v1",
        )

    def test_build_config_forces_claw_vn_scope(self):
        config = build_tradingagents_config(self.run)
        self.assertEqual(config["market"], "VN")
        self.assertEqual(config["output_language"], "Vietnamese")
        self.assertEqual(config["benchmark_ticker"], "VNINDEX")
        self.assertEqual(config["data_vendors"]["core_stock_apis"], "claw")
        self.assertEqual(config["data_vendors"]["prediction_markets"], "claw")
        self.assertEqual(config["market_rules"]["settlement_cycle"], "T+2")

    def test_build_config_can_include_prefetched_news_rows(self):
        rows = [{"title": "VNM news", "source": "CafeF", "url": "https://cafef.vn/vnm.htm"}]
        config = build_tradingagents_config(self.run, prefetched_news_rows=rows)
        self.assertEqual(config["vn_news"]["prefetched_rows"], rows)

    def test_summarize_final_state_extracts_customer_report(self):
        payload = summarize_final_state(
            {
                "final_trade_decision": "HOLD: valuation is balanced",
                "market_report": "Market report",
                "news_report": "News report",
                "fundamentals_report": "Fund report",
            }
        )
        self.assertEqual(payload["decision_label"], "HOLD")
        self.assertIn("Market report", payload["full_report_markdown"])
        self.assertEqual(payload["report_sections"]["market"], "Market report")
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```bash
python manage.py test aiagents.tests.AiTradingAgentsRuntimeTests -v 2
```

Expected: FAIL because runtime helpers are missing.

- [ ] **Step 3: Add settings and env keys**

Modify `backend/config/settings.py`:

```python
TRADINGAGENTS_PACKAGE_PATH = os.getenv("TRADINGAGENTS_PACKAGE_PATH", str(BASE_DIR / "vendor" / "tradingagents")).strip()
AI_RESULTS_DIR = os.getenv("AI_RESULTS_DIR", str(BASE_DIR / "media" / "aiagents"))
AI_LLM_PROVIDER = os.getenv("AI_LLM_PROVIDER", "openai")
AI_QUICK_THINK_LLM = os.getenv("AI_QUICK_THINK_LLM", "gpt-4o-mini")
AI_DEEP_THINK_LLM = os.getenv("AI_DEEP_THINK_LLM", AI_QUICK_THINK_LLM)
AI_MAX_DEBATE_ROUNDS = int(os.getenv("AI_MAX_DEBATE_ROUNDS", "1"))
AI_MAX_RISK_DISCUSS_ROUNDS = int(os.getenv("AI_MAX_RISK_DISCUSS_ROUNDS", "1"))
AI_MAX_RECUR_LIMIT = int(os.getenv("AI_MAX_RECUR_LIMIT", "80"))
AI_TEMPERATURE = os.getenv("AI_TEMPERATURE", "0.2")
```

Append local/development values to `.env.example` and `.env.prod.example`:

```text
# AI analysis
CELERY_BROKER_URL=redis://127.0.0.1:6379/0
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/0
AI_CELERY_QUEUE=aiagents
TRADINGAGENTS_PACKAGE_PATH=C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents
AI_RESULTS_DIR=C:\Users\WE\Projects\TRADINGWEB\backend\media\aiagents
AI_LLM_PROVIDER=openai
AI_QUICK_THINK_LLM=gpt-4o-mini
AI_DEEP_THINK_LLM=gpt-4o-mini
AI_MAX_DEBATE_ROUNDS=1
AI_MAX_RISK_DISCUSS_ROUNDS=1
AI_MAX_RECUR_LIMIT=80
AI_TEMPERATURE=0.2
```

Append production VPS values to `.env.vps.example` in Task 10. Production must use `TRADINGAGENTS_PACKAGE_PATH=/opt/tradingweb/backend/vendor/tradingagents`, not a local Windows path or separate `/opt/tradingagents` checkout.

- [ ] **Step 4: Implement runtime bridge**

Create `backend/aiagents/runtime.py`:

```python
import sys
from pathlib import Path

from django.conf import settings

from aiagents.callbacks import DbUsageCallbackHandler
from aiagents.models import AnalysisRun
from aiagents.news_cache import prefetch_news_rows_for_run


def ensure_tradingagents_importable() -> None:
    package_path = getattr(settings, "TRADINGAGENTS_PACKAGE_PATH", "")
    if package_path and package_path not in sys.path:
        sys.path.insert(0, package_path)


def build_tradingagents_config(run: AnalysisRun, prefetched_news_rows: list[dict] | None = None) -> dict:
    run_dir = Path(settings.AI_RESULTS_DIR) / str(run.id)
    vn_news = dict(run.config_snapshot.get("vn_news", {}))
    if prefetched_news_rows is not None:
        vn_news["prefetched_rows"] = prefetched_news_rows
    return {
        "market": "VN",
        "benchmark_ticker": "VNINDEX",
        "llm_provider": settings.AI_LLM_PROVIDER,
        "quick_think_llm": settings.AI_QUICK_THINK_LLM,
        "deep_think_llm": settings.AI_DEEP_THINK_LLM,
        "output_language": run.output_language,
        "temperature": settings.AI_TEMPERATURE,
        "max_debate_rounds": settings.AI_MAX_DEBATE_ROUNDS,
        "max_risk_discuss_rounds": settings.AI_MAX_RISK_DISCUSS_ROUNDS,
        "max_recur_limit": settings.AI_MAX_RECUR_LIMIT,
        "checkpoint_enabled": False,
        "data_cache_dir": str(run_dir / "cache"),
        "results_dir": str(run_dir / "results"),
        "data_vendors": {
            "core_stock_apis": "claw",
            "technical_indicators": "claw",
            "fundamental_data": "claw",
            "news_data": "claw",
            "macro_data": "claw",
            "prediction_markets": "claw",
        },
        "market_rules": run.market_rules_snapshot,
        "vn_financials": run.config_snapshot.get("vn_financials", {}),
        "vn_news": vn_news,
        "tool_vendors": {
            "get_stock_data": "claw",
            "get_indicators": "claw",
            "get_fundamentals": "claw",
            "get_balance_sheet": "claw",
            "get_cashflow": "claw",
            "get_income_statement": "claw",
            "get_news": "claw",
            "get_global_news": "claw",
            "get_macro_indicators": "claw",
            "get_prediction_markets": "claw",
        },
    }


def parse_decision_label(final_decision: str) -> str:
    value = (final_decision or "").strip().upper()
    for label in ("BUY", "HOLD", "SELL", "NO_DATA"):
        if value.startswith(label):
            return label
    return "UNKNOWN"


def summarize_final_state(final_state: dict) -> dict:
    final_decision = final_state.get("final_trade_decision", "")
    report_sections = {
        "metadata": final_state.get("metadata_report", ""),
        "market": final_state.get("market_report", ""),
        "technical": final_state.get("technical_report", ""),
        "fundamentals": final_state.get("fundamentals_report", ""),
        "financials": final_state.get("financials_report", ""),
        "news": final_state.get("news_report", ""),
        "market_rules": final_state.get("market_rules_report", ""),
        "research_debate": str(final_state.get("investment_debate_state", {}).get("history", "")),
        "risk_debate": str(final_state.get("risk_debate_state", {}).get("history", "")),
        "final": final_decision,
    }
    ordered_titles = [
        ("Metadata", "metadata"),
        ("Market Analysis", "market"),
        ("Technical Indicators", "technical"),
        ("Fundamental Analysis", "fundamentals"),
        ("Financial Statements", "financials"),
        ("News and Corporate Events", "news"),
        ("VN Market Rules", "market_rules"),
        ("Bull/Bear Debate", "research_debate"),
        ("Risk Debate", "risk_debate"),
        ("Final Decision", "final"),
    ]
    full_report = "\n\n".join(
        f"## {title}\n\n{report_sections[key]}"
        for title, key in ordered_titles
        if report_sections.get(key)
    )
    summary = final_decision[:1200]
    return {
        "final_decision": final_decision,
        "decision_label": parse_decision_label(final_decision),
        "summary_markdown": summary,
        "full_report_markdown": full_report,
        "report_sections": report_sections,
        "final_state": final_state,
        "data_sources": {"market_data": "claw", "market": "VN"},
    }


def run_tradingagents_analysis(run: AnalysisRun) -> dict:
    ensure_tradingagents_importable()
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    prefetched_news_rows = prefetch_news_rows_for_run(run)
    config = build_tradingagents_config(run, prefetched_news_rows=prefetched_news_rows)
    callbacks = [DbUsageCallbackHandler(str(run.id))]
    analysts = run.config_snapshot.get("analysts") or ["market", "news", "fundamentals"]
    graph = TradingAgentsGraph(
        selected_analysts=analysts,
        debug=False,
        config=config,
        callbacks=callbacks,
    )
    final_state, _signal = graph.propagate(run.ticker, str(run.analysis_date), asset_type="stock")
    payload = summarize_final_state(final_state)
    payload["data_sources"]["news_data"] = "claw_events_and_vn_rss"
    payload["data_sources"]["news_items_count"] = len(prefetched_news_rows)
    return payload
```

- [ ] **Step 5: Wire task to real runtime**

Modify `backend/aiagents/tasks.py`:

```python
from aiagents.runtime import run_tradingagents_analysis
```

Replace `run_tradingagents_for_run` body:

```python
def run_tradingagents_for_run(run: AnalysisRun) -> dict:
    return run_tradingagents_analysis(run)
```

- [ ] **Step 6: Run runtime tests**

Run:

```bash
python manage.py test aiagents.tests.AiTradingAgentsRuntimeTests -v 2
```

Expected: PASS.

- [ ] **Step 7: Run a local smoke command with mocked runtime first**

Run:

```bash
python manage.py test aiagents.tests.AiAnalysisTaskShellTests -v 2
```

Expected: PASS.

- [ ] **Step 8: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/aiagents backend/config/settings.py .env.example .env.prod.example
git commit -m "feat: connect AI tasks to TradingAgents runtime"
```

## Task 8: Frontend API Hooks and Polling

**Files:**
- Create: `frontend/src/lib/api/aiAnalysis.ts`
- Create: `frontend/src/lib/hooks/useAiAnalysis.ts`

**Interfaces:**
- Produces: `createAiAnalysis(input: CreateAiAnalysisInput): Promise<AiAnalysisRun>`.
- Produces: `useAiAnalysisRun(runId?: string)`.
- Produces: `useCreateAiAnalysis()`.
- Produces: `useAiDisclaimer()`.

- [ ] **Step 1: Create API client module**

Create `frontend/src/lib/api/aiAnalysis.ts`:

```typescript
import { apiClient } from './client'

export type AiRunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'

export interface AiAnalysisRun {
  id: string
  status: AiRunStatus
  ticker: string
  market: 'VN'
  analysis_date: string
  estimated_cost_usd: string | null
  error_code: string
  error_message: string
  created_at: string
  updated_at: string
  poll_url: string
}

export interface AiAnalysisEvent {
  id: number
  event_type: string
  message: string
  progress: number
  payload: Record<string, unknown>
  created_at: string
}

export interface AiAnalysisResult {
  run: AiAnalysisRun
  final_decision: string
  decision_label: string
  confidence: string | null
  summary_markdown: string
  full_report_markdown: string
  data_sources: Record<string, unknown>
  created_at: string
}

export interface AiAnalysisComparisonItem {
  analysis_run_id: string
  ticker: string
  analysis_date: string
  decision_label: string
  summary_markdown: string
  report_sections: Record<string, string>
  data_sources: Record<string, unknown>
  estimated_cost_usd: string | null
  created_at: string
}

export interface CreateAiAnalysisInput {
  ticker: string
  market?: 'VN'
  analysis_date?: string
  analysts?: Array<'market' | 'news' | 'fundamentals'>
}

export interface AiDisclaimerState {
  version: string
  accepted: boolean
}

export async function createAiAnalysis(input: CreateAiAnalysisInput): Promise<AiAnalysisRun> {
  const payload: CreateAiAnalysisInput = {
    ticker: input.ticker,
    market: 'VN',
  }
  if (input.analysis_date) payload.analysis_date = input.analysis_date
  if (input.analysts) payload.analysts = input.analysts
  const { data } = await apiClient.post<AiAnalysisRun>('/ai/analyses/', payload)
  return data
}

export async function fetchAiAnalyses(ticker: string): Promise<AiAnalysisRun[]> {
  const { data } = await apiClient.get<AiAnalysisRun[]>('/ai/analyses/', { params: { ticker } })
  return data
}

export async function fetchAiAnalysisRun(runId: string): Promise<AiAnalysisRun> {
  const { data } = await apiClient.get<AiAnalysisRun>(`/ai/analyses/${runId}/`)
  return data
}

export async function fetchAiAnalysisEvents(runId: string): Promise<AiAnalysisEvent[]> {
  const { data } = await apiClient.get<AiAnalysisEvent[]>(`/ai/analyses/${runId}/events/`)
  return data
}

export async function fetchAiAnalysisResult(runId: string): Promise<AiAnalysisResult> {
  const { data } = await apiClient.get<AiAnalysisResult>(`/ai/analyses/${runId}/result/`)
  return data
}

export async function fetchAiAnalysisComparison(ticker: string, limit = 5): Promise<AiAnalysisComparisonItem[]> {
  const { data } = await apiClient.get<AiAnalysisComparisonItem[]>('/ai/analyses/compare/', {
    params: { ticker, limit },
  })
  return data
}

export async function fetchAiDisclaimer(): Promise<AiDisclaimerState> {
  const { data } = await apiClient.get<AiDisclaimerState>('/ai/disclaimer/')
  return data
}

export async function acceptAiDisclaimer(): Promise<AiDisclaimerState> {
  const { data } = await apiClient.post<AiDisclaimerState>('/ai/disclaimer/accept/', {})
  return data
}
```

- [ ] **Step 2: Create TanStack Query hooks**

Create `frontend/src/lib/hooks/useAiAnalysis.ts`:

```typescript
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  acceptAiDisclaimer,
  createAiAnalysis,
  fetchAiAnalyses,
  fetchAiAnalysisEvents,
  fetchAiAnalysisComparison,
  fetchAiAnalysisResult,
  fetchAiAnalysisRun,
  fetchAiDisclaimer,
  type CreateAiAnalysisInput,
} from '../api/aiAnalysis'

export function useAiAnalyses(ticker: string) {
  return useQuery({
    queryKey: ['ai-analyses', ticker],
    queryFn: () => fetchAiAnalyses(ticker),
    enabled: Boolean(ticker),
    staleTime: 30_000,
  })
}

export function useAiAnalysisRun(runId?: string) {
  return useQuery({
    queryKey: ['ai-analysis-run', runId],
    queryFn: () => fetchAiAnalysisRun(runId!),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status === 'queued' || status === 'running' ? 4000 : false
    },
  })
}

export function useAiAnalysisEvents(runId?: string) {
  return useQuery({
    queryKey: ['ai-analysis-events', runId],
    queryFn: () => fetchAiAnalysisEvents(runId!),
    enabled: Boolean(runId),
    refetchInterval: 4000,
  })
}

export function useAiAnalysisResult(runId?: string, enabled = false) {
  return useQuery({
    queryKey: ['ai-analysis-result', runId],
    queryFn: () => fetchAiAnalysisResult(runId!),
    enabled: Boolean(runId) && enabled,
  })
}

export function useAiAnalysisComparison(ticker: string) {
  return useQuery({
    queryKey: ['ai-analysis-comparison', ticker],
    queryFn: () => fetchAiAnalysisComparison(ticker, 5),
    enabled: Boolean(ticker),
    staleTime: 30_000,
  })
}

export function useCreateAiAnalysis() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: CreateAiAnalysisInput) => createAiAnalysis(input),
    onSuccess: (run) => {
      queryClient.invalidateQueries({ queryKey: ['ai-analyses', run.ticker] })
      queryClient.setQueryData(['ai-analysis-run', run.id], run)
    },
  })
}

export function useAiDisclaimer() {
  const queryClient = useQueryClient()
  const state = useQuery({
    queryKey: ['ai-disclaimer'],
    queryFn: fetchAiDisclaimer,
  })
  const accept = useMutation({
    mutationFn: acceptAiDisclaimer,
    onSuccess: (data) => {
      queryClient.setQueryData(['ai-disclaimer'], data)
    },
  })
  return {
    data: state.data,
    error: state.error,
    isError: state.isError,
    isFetching: state.isFetching,
    isLoading: state.isLoading,
    refetch: state.refetch,
    accept,
  }
}
```

- [ ] **Step 3: Run frontend type build**

Run from `C:\Users\WE\Projects\TRADINGWEB\frontend`:

```bash
npm run build
```

Expected: PASS.

- [ ] **Step 4: Commit checkpoint**

Run only when the user wants commits:

```bash
git add frontend/src/lib/api/aiAnalysis.ts frontend/src/lib/hooks/useAiAnalysis.ts
git commit -m "feat: add AI analysis frontend API hooks"
```

## Task 9: Company AI Analysis Tab UI

**Files:**
- Create: `frontend/src/pages/company/CompanyAiAnalysisSection.tsx`
- Create: `frontend/src/pages/company/CompanyAiAnalysisComparison.tsx`
- Modify: `frontend/src/pages/company/companyTabsModel.ts`
- Modify: `frontend/src/pages/company/CompanyOverviewHeader.tsx`
- Modify: `frontend/src/pages/CompanyDetail.tsx`
- Modify: `frontend/src/lib/i18n/translations.ts`

**Interfaces:**
- Consumes: hooks from Task 8.
- Produces: `CompanyAiAnalysisSection({ ticker, language }: { ticker: string; language: Language })`.

- [ ] **Step 1: Add AI tab id**

Modify `frontend/src/pages/company/companyTabsModel.ts`:

```typescript
export type CompanyTabId =
  | "chart"
  | "fundamentals"
  | "financials"
  | "health"
  | "profile"
  | "dividends"
  | "events"
  | "ai";

export const COMPANY_TABS: CompanyTabDefinition[] = [
  { id: "chart", label: "Chart" },
  { id: "fundamentals", label: "Fundamentals" },
  { id: "financials", label: "Financials" },
  { id: "health", label: "Health" },
  { id: "profile", label: "Profile" },
  { id: "dividends", label: "Dividends" },
  { id: "events", label: "Events" },
  { id: "ai", label: "AI" },
];
```

- [ ] **Step 2: Add labels**

Modify `frontend/src/pages/company/CompanyOverviewHeader.tsx` in `getCompanyTabLabels`:

```tsx
    case "ai":
      return { labelFull: "AI Analysis", labelMobile: language === "vi" ? <span>AI<br />analysis</span> : "AI" };
```

- [ ] **Step 3: Create section component**

Create `frontend/src/pages/company/CompanyAiAnalysisSection.tsx`:

```tsx
import { Bot, CheckCircle2, Clock3, RefreshCw, ShieldAlert, Sparkles, XCircle } from 'lucide-react'

import { Button } from '../../components/ui/button'
import { Progress } from '../../components/ui/progress'
import { t, type Language } from '../../lib/store/languageStore'
import { CompanyAiAnalysisComparison } from './CompanyAiAnalysisComparison'
import {
  useAiAnalyses,
  useAiAnalysisComparison,
  useAiAnalysisEvents,
  useAiAnalysisResult,
  useAiAnalysisRun,
  useAiDisclaimer,
  useCreateAiAnalysis,
} from '../../lib/hooks/useAiAnalysis'

interface CompanyAiAnalysisSectionProps {
  ticker: string
  language: Language
}

function latestProgress(events: Array<{ progress: number }>) {
  return events.length ? events[events.length - 1].progress : 0
}

export function CompanyAiAnalysisSection({ ticker, language }: CompanyAiAnalysisSectionProps) {
  const disclaimer = useAiDisclaimer()
  const analyses = useAiAnalyses(ticker)
  const createRun = useCreateAiAnalysis()
  const currentRunId = createRun.data?.id || analyses.data?.[0]?.id
  const run = useAiAnalysisRun(currentRunId)
  const events = useAiAnalysisEvents(currentRunId)
  const result = useAiAnalysisResult(currentRunId, run.data?.status === 'completed')
  const comparison = useAiAnalysisComparison(ticker)
  const text = (key: string, fallback: string) => t(key, language) || fallback
  const progress = latestProgress(events.data || [])
  const canStart = disclaimer.data?.accepted && !createRun.isPending && run.data?.status !== 'queued' && run.data?.status !== 'running'

  const handleAccept = () => disclaimer.accept.mutate()
  const handleStart = () => createRun.mutate({ ticker, market: 'VN', analysts: ['market', 'news', 'fundamentals'] })

  return (
    <section className="min-h-[420px] bg-[#111111] text-foreground">
      <div className="flex flex-col gap-4">
        <div className="flex flex-col gap-3 border-b border-[#2a2a2a] pb-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-sm font-semibold text-[#ffb800]">
              <Bot className="h-4 w-4" />
              <span>{text('aiAnalysis.title', 'AI analysis for VN equities')}</span>
            </div>
            <h2 className="mt-2 text-xl font-bold text-foreground">{ticker}</h2>
            <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
              {text('aiAnalysis.subtitle', 'Results use CLAW data and language models. This is not personalized investment advice.')}
            </p>
          </div>
          <Button onClick={handleStart} disabled={!canStart}>
            <Sparkles className="mr-2 h-4 w-4" />
            {createRun.isPending ? text('aiAnalysis.starting', 'Starting') : text('aiAnalysis.run', 'Run analysis')}
          </Button>
        </div>

        {!disclaimer.data?.accepted && (
          <div className="border border-amber-500/30 bg-amber-500/10 p-4">
            <div className="flex items-start gap-3">
              <ShieldAlert className="mt-0.5 h-5 w-5 text-amber-400" />
              <div className="min-w-0 flex-1">
                <div className="font-semibold text-amber-200">
                  {text('aiAnalysis.disclaimerTitle', 'Accept risk notice before using AI')}
                </div>
                <p className="mt-1 text-sm text-amber-100/80">
                    {text('aiAnalysis.disclaimerBody', 'AI analysis can be wrong, incomplete, or stale. You remain responsible for your own investment decisions.')}
                </p>
                <Button className="mt-3" variant="secondary" onClick={handleAccept} disabled={disclaimer.accept.isPending}>
                  {text('aiAnalysis.accept', 'I understand and agree')}
                </Button>
              </div>
            </div>
          </div>
        )}

        {run.data && (
          <div className="border border-[#2a2a2a] bg-[#151515] p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-sm font-semibold">
                {run.data.status === 'completed' && <CheckCircle2 className="h-4 w-4 text-emerald-400" />}
                {run.data.status === 'failed' && <XCircle className="h-4 w-4 text-red-400" />}
                {(run.data.status === 'queued' || run.data.status === 'running') && <Clock3 className="h-4 w-4 text-[#ffb800]" />}
                <span>{run.data.status.toUpperCase()}</span>
              </div>
              <div className="text-xs text-muted-foreground">
                {text('aiAnalysis.estimatedCost', 'Estimated cost')}: {run.data.estimated_cost_usd || '0.000000'} USD
              </div>
            </div>
            {(run.data.status === 'queued' || run.data.status === 'running') && (
              <div className="mt-4">
                <Progress value={progress} />
                <div className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
                  <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                  <span>{events.data?.at(-1)?.message || text('aiAnalysis.processing', 'Processing')}</span>
                </div>
              </div>
            )}
            {run.data.status === 'failed' && (
              <p className="mt-3 text-sm text-red-300">{run.data.error_message || text('aiAnalysis.failed', 'Analysis failed.')}</p>
            )}
          </div>
        )}

        {result.data && (
          <article className="prose prose-invert max-w-none border border-[#2a2a2a] bg-[#151515] p-4">
            <div className="mb-4 text-sm font-semibold text-[#ffb800]">{result.data.decision_label}</div>
            <pre className="whitespace-pre-wrap break-words font-sans text-sm leading-6 text-[#e2e2e2]">
              {result.data.full_report_markdown}
            </pre>
          </article>
        )}

        <CompanyAiAnalysisComparison results={comparison.data || []} />
      </div>
    </section>
  )
}
```

- [ ] **Step 4: Render the tab in company detail**

Add these keys to `frontend/src/lib/i18n/translations.ts` in a new `aiAnalysis` translation dictionary and include it in the exported merged translations object:

```typescript
const aiAnalysis: TranslationDict = {
    'aiAnalysis.title': { vi: 'Phan tich AI cho co phieu Viet Nam', en: 'AI analysis for VN equities', cn: 'AI analysis for VN equities', tw: 'AI analysis for VN equities' },
    'aiAnalysis.subtitle': { vi: 'Ket qua dua tren du lieu CLAW va mo hinh ngon ngu. Day khong phai khuyen nghi dau tu ca nhan.', en: 'Results use CLAW data and language models. This is not personalized investment advice.', cn: 'Results use CLAW data and language models. This is not personalized investment advice.', tw: 'Results use CLAW data and language models. This is not personalized investment advice.' },
    'aiAnalysis.run': { vi: 'Chay phan tich', en: 'Run analysis', cn: 'Run analysis', tw: 'Run analysis' },
    'aiAnalysis.starting': { vi: 'Dang tao', en: 'Starting', cn: 'Starting', tw: 'Starting' },
    'aiAnalysis.disclaimerTitle': { vi: 'Xac nhan rui ro truoc khi su dung AI', en: 'Accept risk notice before using AI', cn: 'Accept risk notice before using AI', tw: 'Accept risk notice before using AI' },
    'aiAnalysis.disclaimerBody': { vi: 'Phan tich AI co the sai, thieu du lieu hoac cham so voi thi truong. Ban chiu trach nhiem cho quyet dinh dau tu cua minh.', en: 'AI analysis can be wrong, incomplete, or stale. You remain responsible for your own investment decisions.', cn: 'AI analysis can be wrong, incomplete, or stale. You remain responsible for your own investment decisions.', tw: 'AI analysis can be wrong, incomplete, or stale. You remain responsible for your own investment decisions.' },
    'aiAnalysis.accept': { vi: 'Toi hieu va dong y', en: 'I understand and agree', cn: 'I understand and agree', tw: 'I understand and agree' },
    'aiAnalysis.estimatedCost': { vi: 'Chi phi uoc tinh', en: 'Estimated cost', cn: 'Estimated cost', tw: 'Estimated cost' },
    'aiAnalysis.processing': { vi: 'Dang xu ly', en: 'Processing', cn: 'Processing', tw: 'Processing' },
    'aiAnalysis.failed': { vi: 'Khong the hoan tat phan tich.', en: 'Analysis failed.', cn: 'Analysis failed.', tw: 'Analysis failed.' },
    'aiAnalysis.compare': { vi: 'So sanh lich su', en: 'Compare history', cn: 'Compare history', tw: 'Compare history' },
}
```

- [ ] **Step 5: Render the tab in company detail**

Modify imports in `frontend/src/pages/CompanyDetail.tsx`:

```typescript
import { CompanyAiAnalysisSection } from './company/CompanyAiAnalysisSection';
```

Add render block next to other non-chart sections:

```tsx
                            {!chartOnly && activeTab === 'ai' && (
                                <CompanyAiAnalysisSection ticker={effectiveTicker} language={language} />
                            )}
```

- [ ] **Step 6: Run frontend build**

Run:

```bash
npm run build
```

Expected: PASS.

- [ ] **Step 7: Manual UI smoke**

Start frontend and backend in local dev, authenticate, open:

```text
http://localhost:5173/stocks/VNM
```

Expected:
- AI tab appears in the tab bar.
- First visit shows disclaimer acceptance.
- After acceptance, the run button is enabled.
- Starting a run shows queued/running status and progress.
- Completed mock or real runs show the report area without text overlap.

- [ ] **Step 8: Commit checkpoint**

Run only when the user wants commits:

```bash
git add frontend/src/lib frontend/src/pages
git commit -m "feat: add company AI analysis tab"
```

## Task 9A: History Comparison and Memory Resolution

**Files:**
- Modify: `backend/aiagents/models.py`
- Modify: `backend/aiagents/serializers.py`
- Modify: `backend/aiagents/services.py`
- Modify: `backend/aiagents/views.py`
- Modify: `backend/aiagents/urls.py`
- Create: `backend/aiagents/management/commands/resolve_ai_memory.py`
- Modify: `backend/aiagents/tests.py`
- Create: `frontend/src/pages/company/CompanyAiAnalysisComparison.tsx`
- Modify: `frontend/src/pages/company/CompanyAiAnalysisSection.tsx`

**Interfaces:**
- Produces: `GET /api/v1/ai/analyses/compare/?ticker=VNM&limit=5`.
- Produces: `resolve_pending_memory_entries(as_of_date: date, holding_days: int = 5) -> int`.
- Consumes: `AnalysisResult.report_sections` from Task 7.

- [ ] **Step 1: Add backend tests for comparison and memory resolution**

Append to `backend/aiagents/tests.py`:

```python
from aiagents.services import resolve_pending_memory_entries
from aiagents.models import AgentMemoryEntry, AnalysisResult


class AiComparisonAndMemoryTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="compare@example.com",
            username="compareuser",
            password="StrongPass123!",
        )
        login = self.client.post(
            "/api/v1/auth/login/",
            {"login": "compare@example.com", "password": "StrongPass123!"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

    def test_compare_endpoint_returns_report_sections(self):
        run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=timezone.localdate(),
            status=AnalysisRun.Status.COMPLETED,
            config_snapshot={"market": "VN"},
            disclaimer_version="ai-vn-risk-v1",
        )
        AnalysisResult.objects.create(
            analysis_run=run,
            final_decision="HOLD",
            decision_label="HOLD",
            summary_markdown="Summary",
            full_report_markdown="Full",
            report_sections={"market": "Market", "news": "News"},
        )
        res = self.client.get("/api/v1/ai/analyses/compare/?ticker=VNM&limit=5")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data[0]["report_sections"]["market"], "Market")

    def test_memory_resolution_updates_pending_rows(self):
        entry = AgentMemoryEntry.objects.create(
            tenant_key=tenant_key_for_user(self.user),
            user=self.user,
            ticker="VNM",
            trade_date=timezone.localdate() - timezone.timedelta(days=10),
            decision="HOLD",
        )
        count = resolve_pending_memory_entries(timezone.localdate(), holding_days=5)
        entry.refresh_from_db()
        self.assertEqual(count, 1)
        self.assertEqual(entry.status, AgentMemoryEntry.Status.RESOLVED)
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```bash
python manage.py test aiagents.tests.AiComparisonAndMemoryTests -v 2
```

Expected: FAIL because the compare endpoint and memory resolver are missing.

- [ ] **Step 3: Add compare serializer and view**

Add to `backend/aiagents/serializers.py`:

```python
class AnalysisComparisonSerializer(serializers.ModelSerializer):
    analysis_run_id = serializers.UUIDField(source="analysis_run.id")
    ticker = serializers.CharField(source="analysis_run.ticker")
    analysis_date = serializers.DateField(source="analysis_run.analysis_date")
    estimated_cost_usd = serializers.DecimalField(source="analysis_run.estimated_cost_usd", max_digits=14, decimal_places=6)

    class Meta:
        model = AnalysisResult
        fields = [
            "analysis_run_id",
            "ticker",
            "analysis_date",
            "decision_label",
            "summary_markdown",
            "report_sections",
            "data_sources",
            "estimated_cost_usd",
            "created_at",
        ]
```

Add to `backend/aiagents/views.py`:

```python
class AnalysisCompareView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        ticker = (request.query_params.get("ticker") or "").strip().upper()
        limit = min(int(request.query_params.get("limit") or 5), 10)
        qs = AnalysisResult.objects.select_related("analysis_run").filter(
            analysis_run__user=request.user,
            analysis_run__tenant_key=tenant_key_for_user(request.user),
            analysis_run__ticker=ticker,
            analysis_run__status=AnalysisRun.Status.COMPLETED,
        ).order_by("-analysis_run__analysis_date", "-created_at")[:limit]
        return Response(AnalysisComparisonSerializer(qs, many=True).data)
```

Add route to `backend/aiagents/urls.py`:

```python
path("analyses/compare/", AnalysisCompareView.as_view(), name="ai-analysis-compare"),
```

- [ ] **Step 4: Add memory resolver service and command**

Add to `backend/aiagents/services.py`:

```python
from django.utils import timezone


def resolve_pending_memory_entries(as_of_date, holding_days: int = 5) -> int:
    from aiagents.runtime import ensure_tradingagents_importable

    ensure_tradingagents_importable()
    from tradingagents.dataflows.claw_adapter import load_ohlcv_from_claw

    cutoff = as_of_date - timezone.timedelta(days=holding_days)
    qs = AgentMemoryEntry.objects.filter(
        status=AgentMemoryEntry.Status.PENDING,
        trade_date__lte=cutoff,
    )
    count = 0
    for entry in qs:
        end_date = entry.trade_date + timezone.timedelta(days=holding_days + 7)
        stock = load_ohlcv_from_claw(
            entry.ticker,
            end_date.strftime("%Y-%m-%d"),
            look_back_days=holding_days + 10,
        )
        benchmark = load_ohlcv_from_claw(
            "VNINDEX",
            end_date.strftime("%Y-%m-%d"),
            look_back_days=holding_days + 10,
        )
        stock = stock[stock["Date"] >= entry.trade_date.strftime("%Y-%m-%d")].sort_values("Date")
        benchmark = benchmark[benchmark["Date"] >= entry.trade_date.strftime("%Y-%m-%d")].sort_values("Date")
        if len(stock) < 2 or len(benchmark) < 2:
            continue
        actual_days = min(holding_days, len(stock) - 1, len(benchmark) - 1)
        raw_return = (stock["Close"].iloc[actual_days] - stock["Close"].iloc[0]) / stock["Close"].iloc[0]
        benchmark_return = (benchmark["Close"].iloc[actual_days] - benchmark["Close"].iloc[0]) / benchmark["Close"].iloc[0]
        entry.raw_return = raw_return
        entry.alpha_return = raw_return - benchmark_return
        entry.holding_days = actual_days
        entry.reflection = "Resolved with CLAW return calculation."
        entry.status = AgentMemoryEntry.Status.RESOLVED
        entry.resolved_at = timezone.now()
        entry.save(update_fields=["raw_return", "alpha_return", "holding_days", "reflection", "status", "resolved_at"])
        count += 1
    return count
```

Create `backend/aiagents/management/commands/resolve_ai_memory.py`:

```python
from django.core.management.base import BaseCommand
from django.utils import timezone

from aiagents.services import resolve_pending_memory_entries


class Command(BaseCommand):
    help = "Resolve pending AI memory entries after their holding period."

    def add_arguments(self, parser):
        parser.add_argument("--holding-days", type=int, default=5)

    def handle(self, *args, **options):
        count = resolve_pending_memory_entries(timezone.localdate(), options["holding_days"])
        self.stdout.write(self.style.SUCCESS(f"Resolved {count} AI memory entries."))
```

- [ ] **Step 5: Add frontend comparison component**

Create `frontend/src/pages/company/CompanyAiAnalysisComparison.tsx`:

```tsx
import type { AiAnalysisComparisonItem } from '../../lib/api/aiAnalysis'

export function CompanyAiAnalysisComparison({ results }: { results: AiAnalysisComparisonItem[] }) {
  if (results.length < 2) return null
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      {results.slice(0, 2).map((result) => (
        <section key={result.analysis_run_id} className="border border-[#2a2a2a] bg-[#151515] p-3">
          <div className="text-xs text-muted-foreground">{result.analysis_date}</div>
          <div className="mt-1 text-sm font-bold text-[#ffb800]">{result.decision_label}</div>
          <pre className="mt-3 whitespace-pre-wrap break-words text-xs text-[#e2e2e2]">
            {result.summary_markdown}
          </pre>
        </section>
      ))}
    </div>
  )
}
```

- [ ] **Step 6: Run tests and build**

Run:

```bash
python manage.py test aiagents.tests.AiComparisonAndMemoryTests -v 2
npm run build
```

Expected: PASS.

- [ ] **Step 7: Commit checkpoint**

Run only when the user wants commits:

```bash
git add backend/aiagents frontend/src/pages/company/CompanyAiAnalysisComparison.tsx
git commit -m "feat: add AI history comparison and memory resolution"
```

## Task 10: Admin, Deployment, Runbooks, and Acceptance Verification

**Files:**
- Create: `.github/workflows/deploy-vps.yml`
- Create: `deploy/direct/tradingweb-celery-ai.service`
- Modify: `.github/workflows/ci.yml`
- Modify: `scripts/deploy_direct.sh`
- Modify: `backend/aiagents/admin.py`
- Modify: `docs/LOCAL_DEV_RUNBOOK.md`
- Modify: `docs/DIRECT_VPS_DEPLOY.md`
- Modify: `.env.prod.example`
- Modify: `.env.vps.example`

**Interfaces:**
- Produces: admin inspection for runs, usage, and prices.
- Produces: systemd unit `tradingweb-celery-ai.service`.
- Produces: GitHub Actions VPS deploy workflow that calls `scripts/deploy_direct.sh` remotely.
- Produces: local and production run commands.

- [ ] **Step 1: Register admin models**

Create `backend/aiagents/admin.py`:

```python
from django.contrib import admin

from aiagents.models import (
    AgentMemoryEntry,
    AnalysisDisclaimerAcceptance,
    AnalysisEvent,
    AnalysisResult,
    AnalysisRun,
    AnalysisUsage,
    LlmModelPrice,
)


class AnalysisEventInline(admin.TabularInline):
    model = AnalysisEvent
    extra = 0
    readonly_fields = ["event_type", "message", "progress", "payload", "created_at"]


class AnalysisUsageInline(admin.TabularInline):
    model = AnalysisUsage
    extra = 0
    readonly_fields = ["provider", "model", "agent_name", "input_tokens", "output_tokens", "cost_usd", "source", "created_at"]


@admin.register(AnalysisRun)
class AnalysisRunAdmin(admin.ModelAdmin):
    list_display = ["id", "ticker", "market", "user", "status", "estimated_cost_usd", "created_at"]
    list_filter = ["status", "market", "created_at"]
    search_fields = ["id", "ticker", "user__email"]
    readonly_fields = ["id", "created_at", "updated_at"]
    inlines = [AnalysisEventInline, AnalysisUsageInline]


admin.site.register(AnalysisResult)
admin.site.register(AnalysisUsage)
admin.site.register(LlmModelPrice)
admin.site.register(AnalysisDisclaimerAcceptance)
admin.site.register(AgentMemoryEntry)
```

- [ ] **Step 2: Add systemd worker service**

Create `deploy/direct/tradingweb-celery-ai.service`:

```ini
[Unit]
Description=TRADINGWEB AI analysis Celery worker
After=network.target postgresql.service redis-server.service
Wants=postgresql.service redis-server.service

[Service]
Type=simple
User=tradingweb
Group=www-data
WorkingDirectory=/opt/tradingweb/backend
EnvironmentFile=/etc/tradingweb/backend.env

ExecStart=/opt/tradingweb/.venv/bin/celery -A config worker \
    --loglevel=INFO \
    --queues=${AI_CELERY_QUEUE} \
    --concurrency=1 \
    --hostname=aiagents@%H

Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal
SyslogIdentifier=tradingweb-aiagents

PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/opt/tradingweb/backend/media /opt/tradingweb/backend/staticfiles /var/lib/tradingweb/aiagents
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
```

- [ ] **Step 3: Add VPS AI environment keys**

Append to `.env.vps.example`:

```text
# AI analysis worker
REDIS_URL=redis://127.0.0.1:6379/0
CELERY_BROKER_URL=redis://127.0.0.1:6379/0
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/0
CELERY_TASK_DEFAULT_QUEUE=default
AI_CELERY_QUEUE=aiagents
AI_WORKER_ENABLED=True
AI_RESULTS_DIR=/var/lib/tradingweb/aiagents
TRADINGAGENTS_PACKAGE_PATH=/opt/tradingweb/backend/vendor/tradingagents
AI_LLM_PROVIDER=openai
AI_QUICK_THINK_LLM=gpt-4o-mini
AI_DEEP_THINK_LLM=gpt-4o-mini
AI_MAX_DEBATE_ROUNDS=1
AI_MAX_RISK_DISCUSS_ROUNDS=1
AI_MAX_RECUR_LIMIT=80
AI_TEMPERATURE=0.2
```

Production role note for `/etc/tradingweb/backend.env`: `POSTGRES_USER` must be a TradingWeb application role that can write Django-owned app tables and read CLAW canonical schemas. Do not use a pure `claw_readonly` role for AI analysis runtime.

- [ ] **Step 4: Update direct deploy script for AI worker**

Modify the configuration block in `scripts/deploy_direct.sh`:

```bash
AI_WORKER_ENABLED="${AI_WORKER_ENABLED:-1}"
AI_WORKER_SERVICE_NAME="${AI_WORKER_SERVICE_NAME:-tradingweb-celery-ai}"
```

Add this after static/media directory creation in Step 5:

```bash
if [[ "$RUN_AS_ROOT" == "1" ]]; then
    install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" /var/lib/tradingweb/aiagents
else
    sudo install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" /var/lib/tradingweb/aiagents
fi
```

Add this after backend requirements are installed, before migrations run:

```bash
"$APP_DIR/.venv/bin/pip" install -e "$APP_DIR/backend/vendor/tradingagents" --quiet
echo "  -> Vendored TradingAgents installed"
```

Add this after the existing backend service restart:

```bash
if [[ "$AI_WORKER_ENABLED" == "1" || "$AI_WORKER_ENABLED" == "True" || "$AI_WORKER_ENABLED" == "true" ]]; then
    echo "  -> Installing and restarting $AI_WORKER_SERVICE_NAME"
    if [[ "$RUN_AS_ROOT" == "1" ]]; then
        cp "$APP_DIR/deploy/direct/tradingweb-celery-ai.service" "/etc/systemd/system/$AI_WORKER_SERVICE_NAME.service"
        systemctl daemon-reload
        systemctl restart "$AI_WORKER_SERVICE_NAME"
        systemctl enable "$AI_WORKER_SERVICE_NAME"
    else
        sudo cp "$APP_DIR/deploy/direct/tradingweb-celery-ai.service" "/etc/systemd/system/$AI_WORKER_SERVICE_NAME.service"
        sudo systemctl daemon-reload
        sudo systemctl restart "$AI_WORKER_SERVICE_NAME"
        sudo systemctl enable "$AI_WORKER_SERVICE_NAME"
    fi
fi
```

Expected: each deploy restarts both `tradingweb-backend` and `tradingweb-celery-ai` when `AI_WORKER_ENABLED=True`.

- [ ] **Step 5: Add GitHub Actions VPS deploy workflow**

Create `.github/workflows/deploy-vps.yml`:

```yaml
name: Deploy VPS

on:
  workflow_dispatch:
  workflow_run:
    workflows:
      - CI
    branches:
      - main
    types:
      - completed

concurrency:
  group: deploy-vps
  cancel-in-progress: false

jobs:
  deploy:
    name: Deploy direct VPS
    runs-on: ubuntu-latest
    if: github.event_name == 'workflow_dispatch' || github.event.workflow_run.conclusion == 'success'
    steps:
      - name: Configure SSH
        run: |
          mkdir -p ~/.ssh
          printf '%s\n' "${{ secrets.VPS_SSH_PRIVATE_KEY }}" > ~/.ssh/id_ed25519
          chmod 600 ~/.ssh/id_ed25519
          ssh-keyscan -H "${{ secrets.VPS_HOST }}" >> ~/.ssh/known_hosts

      - name: Deploy on VPS
        env:
          VPS_HOST: ${{ secrets.VPS_HOST }}
          VPS_USER: ${{ secrets.VPS_USER }}
          VPS_APP_DIR: ${{ vars.VPS_APP_DIR || '/opt/tradingweb' }}
          VPS_ENV_FILE: ${{ vars.VPS_ENV_FILE || '/etc/tradingweb/backend.env' }}
        run: |
          ssh -i ~/.ssh/id_ed25519 "$VPS_USER@$VPS_HOST" \
            "sudo bash -lc 'set -euo pipefail
              cd \"$VPS_APP_DIR\"
              sudo -u tradingweb git fetch origin main
              sudo -u tradingweb git checkout main
              sudo -u tradingweb git pull --ff-only origin main
              APP_DIR=\"$VPS_APP_DIR\" ENV_FILE=\"$VPS_ENV_FILE\" RUN_AS_ROOT=1 scripts/deploy_direct.sh
            '"
```

GitHub secrets:
- `VPS_HOST`: `23.142.84.61`
- `VPS_USER`: `ubuntu`
- `VPS_SSH_PRIVATE_KEY`: deploy key allowed to SSH to the VPS.

Production DB credentials remain in `/etc/tradingweb/backend.env`; do not copy them into GitHub secrets.

- [ ] **Step 6: Extend CI to cover aiagents**

Modify `.github/workflows/ci.yml` backend test step:

```yaml
      - name: Install vendored TradingAgents
        run: pip install -e ./vendor/tradingagents

      - name: Run tests
        run: python manage.py test clawdata aiagents --verbosity 2
```

Expected: CI exercises the new AI app against the ephemeral PostgreSQL service, not the VPS database.

- [ ] **Step 7: Add local runbook commands**

Append to `docs/LOCAL_DEV_RUNBOOK.md`:

```markdown
## AI Analysis Worker

Install TradingAgents into the backend virtual environment:

```bash
cd C:\Users\WE\Projects\TRADINGWEB\backend
pip install -e .\vendor\tradingagents
```

Run Redis, Django, and the AI worker in separate terminals:

```bash
cd C:\Users\WE\Projects\TRADINGWEB\backend
python manage.py runserver 127.0.0.1:8000
```

```bash
cd C:\Users\WE\Projects\TRADINGWEB\backend
celery -A config worker --loglevel=INFO --queues=aiagents --concurrency=1
```

Seed model prices from an operator-maintained JSON file:

```bash
python manage.py seed_llm_prices C:\Users\WE\Projects\TRADINGWEB\ops\llm_prices.json
```
```

- [ ] **Step 8: Add production deploy notes**

Append to `docs/DIRECT_VPS_DEPLOY.md`:

```markdown
## AI Analysis Worker

The AI worker runs TradingAgents outside gunicorn.

Required environment values in `/etc/tradingweb/backend.env`:

```text
REDIS_URL=redis://127.0.0.1:6379/0
CELERY_BROKER_URL=redis://127.0.0.1:6379/0
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/0
AI_CELERY_QUEUE=aiagents
AI_WORKER_ENABLED=True
AI_RESULTS_DIR=/var/lib/tradingweb/aiagents
TRADINGAGENTS_PACKAGE_PATH=/opt/tradingweb/backend/vendor/tradingagents
AI_LLM_PROVIDER=openai
AI_QUICK_THINK_LLM=gpt-4o-mini
AI_DEEP_THINK_LLM=gpt-4o-mini
AI_MAX_DEBATE_ROUNDS=1
AI_MAX_RISK_DISCUSS_ROUNDS=1
AI_MAX_RECUR_LIMIT=80
AI_TEMPERATURE=0.2
```

The production database is on this VPS. Before enabling AI analysis, ensure the application database role can:

- `SELECT` from CLAW canonical schemas used by `backend/clawdata`.
- `INSERT`, `UPDATE`, `DELETE`, and `SELECT` TradingWeb-owned app tables, including `ai_analysis_runs`, `ai_analysis_events`, `ai_analysis_results`, `ai_analysis_usage`, `ai_analysis_news_items`, `ai_llm_model_prices`, and `ai_agent_memory_entries`.
- Run migrations through a controlled deploy role. If runtime intentionally has lower privileges, use a separate migrator role for `manage.py migrate`.

Install Redis if it is not already present:

```bash
sudo apt update
sudo apt install -y redis-server
sudo systemctl enable --now redis-server
redis-cli ping
```

Install or update the vendored TradingAgents package from the deployed TradingWeb checkout:

```bash
cd /opt/tradingweb/backend
/opt/tradingweb/.venv/bin/pip install -e /opt/tradingweb/backend/vendor/tradingagents
/opt/tradingweb/.venv/bin/python -c "import tradingagents; print(tradingagents.__file__)"
```

Enable the worker:

```bash
sudo cp deploy/direct/tradingweb-celery-ai.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now tradingweb-celery-ai.service
sudo systemctl status tradingweb-celery-ai.service
```

GitHub Actions deploys the app by SSHing to `ubuntu@23.142.84.61`, pulling `main` into `/opt/tradingweb`, and running `scripts/deploy_direct.sh`. The vendored package is deployed as part of the TradingWeb repository; do not create or depend on a separate `/opt/tradingagents` checkout. Production secrets remain in `/etc/tradingweb/backend.env`; GitHub stores only SSH deploy credentials.
```

- [ ] **Step 9: Full backend verification**

Run from `backend`:

```bash
python manage.py test aiagents -v 2
python manage.py check
```

Expected: PASS.

- [ ] **Step 10: Full frontend verification**

Run from `frontend`:

```bash
npm run build
```

Expected: PASS.

- [ ] **Step 11: Full TradingAgents verification**

Run from `C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents`:

```bash
pytest tests/test_config_reset.py tests/test_claw_adapter.py tests/test_vn_enrichment_adapter.py tests/test_vn_vendor_paths.py -q
```

Expected: PASS.

- [ ] **Step 12: Manual end-to-end verification**

Use an authenticated local session and a test model price row:

```bash
cd C:\Users\WE\Projects\TRADINGWEB\backend
python manage.py shell
```

```python
from decimal import Decimal
from django.utils import timezone
from aiagents.models import LlmModelPrice
LlmModelPrice.objects.update_or_create(
    provider="openai",
    model="gpt-4o-mini",
    effective_from=timezone.localdate(),
    defaults={
        "input_usd_per_1m_tokens": Decimal("0.000000"),
        "output_usd_per_1m_tokens": Decimal("0.000000"),
        "is_active": True,
    },
)
```

Then:
- Start Django.
- Start Celery worker.
- Start Vite.
- Open `/stocks/VNM`.
- Accept disclaimer.
- Start one AI run.
- Confirm the request returns `202`.
- Confirm Celery transitions the run to `running`.
- Confirm terminal status is `completed` or a stable safe `failed` code.
- Confirm `ai_analysis_usage` rows exist when LLM callbacks report usage.
- Confirm `ai_analysis_runs.estimated_cost_usd` is updated from DB rows.
- Confirm `ai_analysis_news_items` rows exist for the run and include source name, URL, publish date, stale flag, and raw relevance evidence.
- Confirm no paid trace configuration is required.
- Confirm `systemctl status tradingweb-celery-ai` is active on the VPS after GitHub Actions deploy.
- Confirm `journalctl -u tradingweb-celery-ai --no-pager -n 50` shows the worker joined queue `aiagents`.

- [ ] **Step 13: Commit checkpoint**

Run only when the user wants commits:

```bash
git add .github/workflows/ci.yml .github/workflows/deploy-vps.yml scripts/deploy_direct.sh backend/aiagents/admin.py deploy/direct/tradingweb-celery-ai.service docs/LOCAL_DEV_RUNBOOK.md docs/DIRECT_VPS_DEPLOY.md .env.prod.example .env.vps.example
git commit -m "docs: document AI analysis deployment"
```

## Self-Review

Spec coverage:
- VN-only scope is implemented by serializers, runtime config, CLAW vendor registration, and graph vendor-aware paths.
- Persistence is covered by Task 1 models and Task 2 API ownership checks.
- Async execution is covered by Task 3 Celery setup and Task 7 runtime bridge.
- VN news coverage is covered by Task 5A source adapter, Task 5B PostgreSQL news cache, Task 7 prefetched config rows, and Task 10 manual URL/date verification.
- Internal usage/cost accounting is covered by Task 4 model prices, callback rows, and run cost refresh.
- Frontend polling UX is covered by Tasks 8 and 9.
- Deployment and runbook coverage is in Task 10.

Type consistency:
- `AnalysisRun.id` is UUID in models, URLs, serializers, and hooks.
- `market` is always `"VN"` in serializer, model defaults, runtime config, and frontend create calls.
- `status` values match backend model choices and frontend `AiRunStatus`.
- `AnalysisUsage.cost_usd` is `Decimal` in backend and serialized as string/null to frontend.

Verification commands:
- Backend: `python manage.py test aiagents -v 2` and `python manage.py check`.
- Frontend: `npm run build`.
- TradingAgents: `pytest tests/test_config_reset.py tests/test_claw_adapter.py tests/test_vn_enrichment_adapter.py tests/test_vn_vendor_paths.py -q`.
