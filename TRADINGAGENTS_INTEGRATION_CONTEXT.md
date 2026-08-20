# TRADINGWEB TradingAgents Integration Context

Last updated: 2026-07-08

This file is a handoff note for future local sessions. It summarizes the new TradingAgents integration inside TRADINGWEB, what is already implemented, what still needs to be tested or deployed, and how to run the local smoke path safely before touching production.

## Current Architecture

TRADINGWEB now vendors TradingAgents under:

```text
backend/vendor/tradingagents
```

The customer-facing integration is owned by the Django `aiagents` app, not by a separate TradingAgents service. TradingAgents should be treated as a vendored execution engine. TRADINGWEB owns:

- user identity and entitlement checks
- VN equity scope
- CLAW data boundaries
- news/cache rows
- run records, events, usage and cost records
- model profile selection and quota checks

Production deploys still go through the TRADINGWEB repo. Do not create a separate `/opt/tradingagents` checkout on the VPS.

## Feature Overview And Code Map

The integration adds customer-facing VN equity AI analysis inside TRADINGWEB. At a high level, customers can request an AI analysis for a Vietnamese ticker, accept a risk disclaimer, see run status/events/results, and use only the model tier they are allowed to use.

Main customer features:

- VN-only AI analysis requests for listed equities.
- Guest users can run only the Standard/low model profile.
- Logged-in users without entitlement also use Standard/low.
- Logged-in users with an active entitlement and verified email can use Premium.
- Backend returns safe profile choices through `/api/v1/ai/capabilities/`.
- Frontend shows Standard/Premium profile selector without exposing raw provider model ids.
- Every AI run stores model/config snapshots so queued work is not changed by later entitlement edits.
- News is part of the AI analysis scope and should be treated as a required component, not an optional MVP cut.
- Usage/cost should be calculated from database records, not from Langfuse or another paid tracing product.

Primary backend files:

- `backend/aiagents/models.py`: analysis run/result/event/usage/news models plus `AiModelProfile`, `AiModelEntitlement`, and `AiEntitlementAuditEvent`.
- `backend/aiagents/identity.py`: resolves authenticated user vs guest session tenant keys.
- `backend/aiagents/entitlements.py`: resolves Standard/Premium access and downgrade reasons.
- `backend/aiagents/quotas.py`: enforces daily/monthly/concurrent limits.
- `backend/aiagents/services.py`: creates runs, records disclaimer acceptance, snapshots model profile config, enqueues Celery work.
- `backend/aiagents/runtime.py`: builds TradingAgents config from the run snapshot.
- `backend/aiagents/views.py`: REST endpoints for capabilities, analyses, events, results, comparison and disclaimer.
- `backend/aiagents/admin.py`: admin management for model profiles and entitlements.
- `backend/aiagents/management/commands/seed_ai_model_profiles.py`: seeds Standard and Premium profiles from environment settings.
- `backend/vendor/tradingagents`: vendored TradingAgents engine.

Primary auth files:

- `backend/accounts/models.py`: custom user and `email_verified_at`.
- `backend/accounts/views.py`: login/register/OTP/profile/OIDC flows.
- `backend/accounts/utils.py`: OTP generation and Resend email sending.
- `backend/accounts/serializers.py`: `/auth/me/` user shape including AI access.

Primary frontend files:

- `frontend/src/lib/api/aiAnalysis.ts`: AI API types and calls.
- `frontend/src/lib/hooks/useAiAnalysis.ts`: React Query hooks including capabilities.
- `frontend/src/pages/company/CompanyAiAnalysisSection.tsx`: AI tab UI, disclaimer, model selector and run status.
- `frontend/src/lib/store/authStore.ts`: current user shape with AI model access.
- `frontend/src/components/auth/UserMenu.tsx`: user menu tier badge.

## Environment Sources

Local development:

- Source of truth: repo-root `.env`
- Django loads it from `backend/config/settings.py` with `load_dotenv(BASE_DIR.parent / '.env')`.
- `.env` is ignored by git.
- Use `.env.example` as the local template.

Production VPS:

- Source of truth: `/etc/tradingweb/backend.env`
- `tradingweb-backend.service` loads it through `EnvironmentFile=/etc/tradingweb/backend.env`.
- `tradingweb-celery-ai.service` should also load the same file after deploy.
- Do not use `/opt/tradingweb/.env` for production secrets.
- Repo files `.env.example`, `.env.vps.example`, and `.env.prod.example` are templates only.

## Dependencies And Manual Deploy Path

Python dependencies are installed from:

```text
backend/requirements.txt
```

Important integration dependencies:

- `celery`: async AI worker.
- `redis`: broker/client support.
- `django-redis`: Django cache backend for cache-backed temp tokens and cache use.
- `resend`: OTP email delivery.
- `python-dotenv`: local repo-root `.env` loading.
- Vendored TradingAgents dependencies are included under `backend/vendor/tradingagents` and installed into the backend venv with:

```bash
pip install -e backend/vendor/tradingagents
```

Frontend dependencies are installed from:

```text
frontend/package.json
frontend/package-lock.json
```

Production deploy is manual through GitHub Actions:

- Workflow to use: **Deploy Direct VPS**
- File: `.github/workflows/deploy-prod.yml`
- Trigger: `workflow_dispatch`
- Behavior: checkout repo in GitHub Actions, rsync source to VPS `/tmp/tradingweb-release/`, rsync into `/opt/tradingweb`, then run `scripts/deploy_direct.sh`.

Do not use `.github/workflows/deploy-vps.yml`; it is intentionally disabled because it assumed `/opt/tradingweb` was a live git checkout. The VPS reality check showed `/opt/tradingweb` is rsync-managed.

`scripts/deploy_direct.sh` currently does these relevant steps:

- validates required env values from `/etc/tradingweb/backend.env`
- verifies Redis if `AI_WORKER_ENABLED=True`
- creates/updates `/opt/tradingweb/.venv`
- installs `backend/requirements.txt`
- installs vendored TradingAgents editable package
- runs `npm ci` and frontend build
- runs `manage.py migrate`
- runs `manage.py seed_ai_model_profiles`
- collects static files
- runs `manage.py check --deploy`
- restarts `tradingweb-backend`
- installs/restarts `tradingweb-celery-ai` when AI worker is enabled
- reloads nginx and runs health checks

VPS services:

- Existing: `tradingweb-backend.service`, `nginx.service`, `postgresql@14-main.service`.
- Expected after deploy: `tradingweb-celery-ai.service`.
- Redis was observed inactive before this handoff and must be enabled before AI worker deploy.

## Implemented So Far

Auth and account:

- Persistent `accounts.User.email_verified_at`
- `/auth/me/` includes `email_verified_at` and `ai_model_access`
- OTP temp tokens moved from process memory to Django cache
- OTP delivery failures are logged with purpose and email domain, without OTP code or full email
- Common China email domains are allowed by tests
- User admin avatar field was fixed
- Frontend auth store understands `email_verified_at` and `ai_model_access`
- User menu displays the current AI model tier/profile
- Profile and change-password routes are protected

AI model access:

- `AiModelProfile` defines Standard/Premium model configs
- `AiModelEntitlement` grants users access to premium profiles
- `AiEntitlementAuditEvent` records entitlement admin changes
- Guests can use only low-tier/Standard
- Logged-in users without entitlement use low-tier/Standard
- Premium profiles can require verified email
- Future runs gracefully downgrade to Standard when entitlement is missing, expired, disabled, or email is unverified
- Every `AnalysisRun` snapshots model profile key, tier, provider, backend URL, quick/deep model, temperature, debate limits and quota snapshot
- Quota checks cover daily, monthly and concurrent queued/running runs per tenant and tier
- AI disclaimer acceptance supports both authenticated users and guest sessions
- `/api/v1/ai/capabilities/` exposes the safe profile options for the current request identity

Frontend AI:

- `frontend/src/lib/api/aiAnalysis.ts` has capabilities types and `model_profile_key` support
- `frontend/src/lib/hooks/useAiAnalysis.ts` has `useAiCapabilities`
- `CompanyAiAnalysisSection` shows model profile options returned by the backend and submits only profile keys
- Guest/downgrade messages are shown without exposing raw model ids

Deploy and ops:

- `scripts/deploy_direct.sh` runs `seed_ai_model_profiles` after migrations
- `scripts/deploy_direct.sh` checks Redis before enabling the AI worker
- `.github/workflows/deploy-vps.yml` is intentionally disabled because it assumed `/opt/tradingweb` is a git checkout
- Primary VPS deploy path is `.github/workflows/deploy-prod.yml` named "Deploy Direct VPS", which rsyncs the repo then runs `scripts/deploy_direct.sh`
- Full `openclaw` backup was created and downloaded locally before production migration work:

```text
D:\BACKUP\vps_backup_08_07_2026\openclaw_full_2026-07-08_063440.dump
D:\BACKUP\vps_backup_08_07_2026\openclaw_globals_2026-07-08_063440.sql
D:\BACKUP\vps_backup_08_07_2026\SHA256SUMS.txt
```

## Current Verification Evidence

Commands run locally after the implementation:

```powershell
.\.venv\Scripts\python.exe backend\manage.py check --settings=config.test_sqlite_settings
.\.venv\Scripts\python.exe backend\manage.py test accounts aiagents -v 2 --settings=config.test_sqlite_settings
npm.cmd run build
git diff --check
```

Results:

- Django check passed
- 45 targeted account and AI tests passed
- Frontend production build passed
- Migration drift check for `accounts` and `aiagents` passed in a SQLite/migrations-enabled process
- `scripts/deploy_direct.sh` syntax checked with Git Bash `bash -n`

## Local Test Plan Before Production Deploy

1. Start the VPS database tunnel in a separate PowerShell terminal:

```powershell
ssh -N -L 15432:127.0.0.1:5432 ubuntu@23.142.84.61
```

2. Start Redis locally:

```powershell
docker run --name tradingweb-redis -p 6379:6379 -d redis:7-alpine
```

If it already exists:

```powershell
docker start tradingweb-redis
```

3. Update repo-root `.env` for local testing. Do not commit this file.

Required local values:

```env
POSTGRES_DB=openclaw
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=15432
POSTGRES_USER=<local-vps-db-user>
POSTGRES_PASSWORD=<local-vps-db-password>

REDIS_URL=redis://127.0.0.1:6379/0
CELERY_BROKER_URL=redis://127.0.0.1:6379/0
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/0

RESEND_API_KEY=<resend-api-key>
RESEND_FROM_EMAIL=noreply@trading.panvnstock.com

TRADINGAGENTS_PACKAGE_PATH=C:\Users\WE\Projects\TRADINGWEB\backend\vendor\tradingagents
AI_RESULTS_DIR=C:\Users\WE\Projects\TRADINGWEB\backend\media\aiagents
AI_LLM_PROVIDER=openai_compatible
AI_LLM_BACKEND_URL=https://nick-claw1.tail69eb28.ts.net:8443/v1
OPENAI_COMPATIBLE_API_KEY=<openai-compatible-api-key>
AI_QUICK_THINK_LLM=<model-id>
AI_DEEP_THINK_LLM=<model-id>
AI_CELERY_QUEUE=aiagents
```

4. Verify model ids before using them in TradingAgents.

The two candidate model ids tested on 2026-07-08:

```text
oc/hy3-free
oc/nemotron-3-ultra-free
```

With the API key, both passed authentication but returned a response that failed normal single-JSON parsing with `JSONDecodeError: Extra data`. This suggests the endpoint may return multiple JSON objects or a streaming-like format. Before relying on these models in TradingAgents, inspect raw response format and confirm the client can parse it.

5. Run migrations and seed profiles locally through the DB tunnel only after confirming you want to modify the VPS database:

```powershell
.\.venv\Scripts\python.exe backend\manage.py migrate
.\.venv\Scripts\python.exe backend\manage.py seed_ai_model_profiles
```

6. Start Django:

```powershell
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000
```

7. Start Vite:

```powershell
cd frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

8. Start Celery AI worker:

```powershell
cd backend
..\.venv\Scripts\celery.exe -A config worker --loglevel=INFO --queues=aiagents --pool=solo
```

9. Browser smoke test:

- Open `http://127.0.0.1:5173`
- Visit a VN ticker page such as `VNM` or `FPT`
- Open the AI tab
- Accept the AI disclaimer
- Run Standard profile first
- Confirm run moves from queued to running/completed or fails with a clear error
- Inspect Django/Celery logs
- Grant Premium entitlement in Django admin only after Standard path is stable
- Retry with Premium profile

## Production Deploy Checklist

Production is not deployed yet for this auth/AI entitlement work.

Before deploy:

- Keep the backup files listed above.
- Update `/etc/tradingweb/backend.env` with Redis/Celery/AI variables.
- Start and enable Redis on the VPS:

```bash
sudo apt install -y redis-server
sudo systemctl enable --now redis-server
redis-cli ping
```

- Ensure `/etc/tradingweb/backend.env` includes:

```env
REDIS_URL=redis://127.0.0.1:6379/0
CELERY_BROKER_URL=redis://127.0.0.1:6379/0
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/0
AI_WORKER_ENABLED=True
AI_CELERY_QUEUE=aiagents
TRADINGAGENTS_PACKAGE_PATH=/opt/tradingweb/backend/vendor/tradingagents
AI_RESULTS_DIR=/var/lib/tradingweb/aiagents
AI_LLM_PROVIDER=openai_compatible
AI_LLM_BACKEND_URL=https://nick-claw1.tail69eb28.ts.net:8443/v1
OPENAI_COMPATIBLE_API_KEY=<secret>
AI_QUICK_THINK_LLM=<model-id>
AI_DEEP_THINK_LLM=<model-id>
RESEND_API_KEY=<secret>
RESEND_FROM_EMAIL=noreply@trading.panvnstock.com
```

Deploy:

- Commit and push the current code to GitHub.
- Run GitHub Actions workflow **Deploy Direct VPS** (`deploy-prod.yml`).

After deploy:

```bash
sudo systemctl status tradingweb-backend --no-pager
sudo systemctl status tradingweb-celery-ai --no-pager
curl -fsSL -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/api/v1/core/health/
curl -fsSL -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/api/v1/ai/capabilities/
```

Check database:

```bash
cd /opt/tradingweb/backend
set -a && source /etc/tradingweb/backend.env && set +a
/opt/tradingweb/.venv/bin/python manage.py showmigrations accounts aiagents
/opt/tradingweb/.venv/bin/python manage.py shell -c "from aiagents.models import AiModelProfile; print(list(AiModelProfile.objects.values_list('key','tier','is_active')))"
```

## Known Risks And Follow-Ups

- The OpenAI-compatible endpoint accepted the API key but the quick test response did not parse as one JSON object. Inspect raw response before using it for customer runs.
- Local `.env` currently needs manual update; `.env.example` is a template, not an active file.
- VPS `/etc/tradingweb/backend.env` currently lacks Redis/Celery/AI variables until manually updated.
- Redis is currently not active on the VPS until installed/enabled.
- `tradingweb-celery-ai.service` is not installed on the VPS until the new deploy runs.
- Resend can technically send to China email domains, but deliverability to `qq.com`, `163.com`, `126.com`, `sina.com`, and `aliyun.com` must be tested with real inboxes.
- The current OTP email template has mojibake text inherited from existing files. It works mechanically, but should be cleaned up before customer-facing launch.
- Full AI analysis should be smoke-tested with Standard first before granting Premium entitlements to customers.

## Conversation Decisions And Attention Points

These points were discussed and should be preserved for future sessions:

- Scope is VN equities only for this integration phase.
- There is no "MVP that drops parallel components"; auth, entitlement, news, AI run persistence, quotas, usage/cost, local test and deploy readiness all need to exist together.
- Do not use Langfuse because it has paid-plan concerns. Usage and cost tracking should be computed from PostgreSQL records such as `AnalysisUsage` and `LlmModelPrice`.
- TradingAgents should be copied/vendored inside TRADINGWEB so GitHub Actions deploys it together with the app. Avoid a separate production checkout of TradingAgents.
- News is required. Existing news-related code and the old `news_bot` project were treated as source-code donors, but the customer analysis should keep news inside TRADINGWEB rather than running `news_bot` as a separate service.
- The `default_config.py` comment in TradingAgents claimed internal debate should stay English, but code inspection showed language instructions are attached to debate agents too. Therefore output language should not be hardcoded to Vietnamese; use each user's selected language where supported.
- Multi-user language handling should come from `user.preferred_language` through TRADINGWEB config, not global hardcoding.
- Guest access is allowed for AI analysis, but only through Standard/low profile and session-scoped tenant keys.
- Premium access requires backend entitlement; frontend can request only a profile key and must never send raw model ids.
- Premium profiles can require verified email. Unverified entitled users should downgrade to Standard, not fail unexpectedly.
- **Free vs premium data budget:** share decision contract and CLAW truth; **do not** give free the same thick pack as premium. Extra news/peers/search/statements raise free context length, tool calls, and 502/timeout risk. Differentiate pack size, brief caps, search queries, rounds, and optional nodes by tier. Canonical note: `docs/TRADINGAGENTS_WORKFLOW_QUALITY_AND_EXTENSIBILITY.md` §4.2 J.
- Chinese email domains should be accepted by registration. Domains mentioned: `qq.com`, `163.com`, `126.com`, `sina.com`, `aliyun.com`.
- Resend is already wired for OTP sending, but China deliverability must be tested with real inboxes and DNS/authentication configured correctly.
- Resend settings belong in env. Local `.env.example` now includes `RESEND_API_KEY` and `RESEND_FROM_EMAIL`; production uses `/etc/tradingweb/backend.env`.
- Current environment strategy is intentionally split:
  - Local development uses repo-root `.env`.
  - Production VPS uses `/etc/tradingweb/backend.env`.
  - Tracked `.env.*.example` files are templates only.
- Do not move production secrets into repo-root `.env` on the VPS.
- Before production migration/deploy, keep the full `openclaw` backup. Backup completed locally under `D:\BACKUP\vps_backup_08_07_2026`.
- Production deploy should use GitHub Actions **Deploy Direct VPS** (`deploy-prod.yml`) manually. The stale `deploy-vps.yml` path was disabled because it expected a git checkout on the VPS.
- VPS currently needs Redis enabled and AI/Celery env variables added before the AI worker can run.
- The local DB tunnel test path modifies the VPS database if `manage.py migrate` is run through `127.0.0.1:15432`; use it intentionally and keep the backup.
- The OpenAI-compatible endpoint and candidate models need more investigation. A simple non-streaming request with the provided key authenticated, but response parsing failed with `JSONDecodeError: Extra data`.
- API keys and secrets should not be committed. They may be used in one-off commands for testing only when the user explicitly permits it.
- The OTP email template contains mojibake from existing source text. Fix it before customer launch, especially if targeting Vietnamese/Chinese recipients.
- `makemigrations` through normal settings may hang locally if the DB tunnel is missing because normal settings try PostgreSQL. Use `config.test_sqlite_settings` for fast local tests, and a migrations-enabled SQLite process for drift checks.
- `accounts` had a duplicate `0008` migration during implementation. The duplicate manual migration was removed; keep the existing `0008_rename...and_more.py` that also adds `email_verified_at`.
- `aiagents` needed a generated `0003` rename-index migration after manual `0002`; keep it so `makemigrations --check` stays clean.
