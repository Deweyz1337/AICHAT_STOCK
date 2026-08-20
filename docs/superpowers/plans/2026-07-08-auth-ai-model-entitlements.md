# Auth And AI Model Entitlements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete TRADINGWEB login/account flows and add permission-based AI model access so guests and non-entitled users use low-tier models, while entitled users can use premium models.

**Architecture:** Keep the existing JWT login/register/profile system as the identity layer. Add AI-specific model profiles and per-user entitlements in the `aiagents` app, resolve an AI identity for both authenticated users and guests, and snapshot the resolved model profile onto every analysis run so workers execute the exact permitted model configuration. Frontend reads a capabilities endpoint and renders model access without trusting client-supplied model IDs.

**Tech Stack:** Django 6, Django REST Framework, SimpleJWT, Django sessions/cache, Celery, PostgreSQL, React, TypeScript, Zustand, TanStack Query.

---

## Implementation Status - 2026-07-08

Completed locally:

- Auth persistence: `email_verified_at`, cache-backed temp tokens, safer refresh cookie security, OTP delivery failure logs without OTP/full email, Chinese email registration tests.
- Auth admin/profile: fixed admin avatar field, exposed `email_verified_at` and `ai_model_access` on `/auth/me/`, typed the frontend auth store, and added a model tier badge in the user menu.
- Route protection: profile and change-password routes now use the existing `ProtectedRoute`.
- AI entitlement backend: model profiles, per-user entitlements, audit events, guest/user identity resolution, guest low-tier access, premium downgrade on unverified email, per-profile quota enforcement, capabilities endpoint, and run-level model snapshot.
- AI frontend: capabilities API/hook, model profile selector, guest/verified/downgrade messaging, and `model_profile_key` submit support.
- Deployment docs/scripts: `deploy-prod.yml` remains the primary rsync deploy path, stale `deploy-vps.yml` is disabled, `deploy_direct.sh` checks Redis before AI worker startup and seeds AI model profiles after migrations, env examples include OpenAI-compatible API key.
- Verification: backend check passed, 45 targeted account/AI tests passed, migrations have no detected drift for `accounts` and `aiagents`, frontend production build passed, Git Bash syntax check for `scripts/deploy_direct.sh` passed.

Still requires VPS deployment/ops before production use:

- Update `/etc/tradingweb/backend.env` on VPS with Redis/Celery/AI/OpenAI-compatible values.
- Start/enable Redis on VPS.
- Run a full `openclaw` backup before applying migrations.
- Deploy through **Deploy Direct VPS** (`deploy-prod.yml`) and verify `tradingweb-backend` plus `tradingweb-celery-ai`.
- Grant premium entitlements to real users through Django admin after users register and verify email.

---

## Current Codebase Findings

- Existing backend auth lives in `C:\Users\WE\Projects\TRADINGWEB\backend\accounts\`.
- `accounts.User` already extends `AbstractUser`, uses email as `USERNAME_FIELD`, and stores `preferred_language`, `preferred_currency`, 2FA flags, avatar, staff/superuser flags.
- Existing endpoints:
  - `POST /api/v1/auth/register/`
  - `POST /api/v1/auth/login/`
  - `POST /api/v1/auth/refresh/`
  - `POST /api/v1/auth/logout/`
  - `GET/PATCH /api/v1/auth/me/`
  - OTP and Google OIDC endpoints.
- Current login uses JWT access token plus HttpOnly `refresh_token` cookie.
- Current auth gap: `_temp_tokens` in `backend/accounts/views.py` is process-local memory, so 2FA/password reset breaks across multiple workers or process restarts.
- Current register/email verification gap: OTP verification for `email_verify` returns success but no persistent `email_verified_at` field is updated.
- Current admin gap: `accounts.admin.UserAdmin` references `avatar_url`, but the model field is now `avatar`.
- Existing AI endpoints in `backend/aiagents/views.py` all require `IsAuthenticated`.
- Existing AI run ownership is user-scoped: `AnalysisRun.user` is non-null and `tenant_key_for_user(user)` returns `user:<pk>`.
- Existing AI model selection is global: `runtime.build_tradingagents_config()` reads `settings.AI_QUICK_THINK_LLM` and `settings.AI_DEEP_THINK_LLM`, so it cannot vary by user permission yet.
- Existing AI usage/cost tables already exist: `AnalysisUsage` and `LlmModelPrice`.
- Existing frontend auth lives in:
  - `frontend/src/lib/store/authStore.ts`
  - `frontend/src/pages/Login.tsx`
  - `frontend/src/pages/Register.tsx`
  - `frontend/src/pages/Profile.tsx`
  - `frontend/src/components/auth/UserMenu.tsx`
- Existing AI UI lives in:
  - `frontend/src/lib/api/aiAnalysis.ts`
  - `frontend/src/lib/hooks/useAiAnalysis.ts`
  - `frontend/src/pages/company/CompanyAiAnalysisSection.tsx`

## VPS Reality Check - 2026-07-08

Read-only SSH checks on `ubuntu@23.142.84.61` found:

- Production app directory exists at `/opt/tradingweb`.
- Production env file exists at `/etc/tradingweb/backend.env`, readable only with `sudo`.
- Running services: `nginx.service`, `postgresql@14-main.service`, `tradingweb-backend.service`.
- `tradingweb-backend.service` runs Gunicorn as user `tradingweb`, group `www-data`, from `/opt/tradingweb/backend`, and loads `/etc/tradingweb/backend.env`.
- Redis is installed or known to systemd, but `redis-server` is currently inactive and port `6379` is not listening.
- No `/etc/systemd/system/tradingweb-celery-ai.service` is currently installed.
- Current `/opt/tradingweb/deploy/direct/` on VPS does not include `tradingweb-celery-ai.service`; it will appear only after the newer repo is deployed.
- Current `/etc/tradingweb/backend.env` contains core Django/PostgreSQL/OIDC/email vars, but no `REDIS_URL`, `CELERY_*`, `AI_*`, or `TRADINGAGENTS_*` vars yet.
- PostgreSQL database is `openclaw` on local port `5432`.
- `tradingweb_app` schema exists and is owned by `tradingweb_writer`.
- Existing Django tables include `tradingweb_app.accounts_user`, `tradingweb_app.django_migrations`, and `tradingweb_app.django_session`.
- `aiagents` tables are not on VPS yet.
- `tradingweb_writer` has `USAGE` and `CREATE` on `tradingweb_app`, and owns existing Django app tables.
- Running management commands manually without sourcing `/etc/tradingweb/backend.env` falls back to local defaults such as `POSTGRES_PORT=15432` and fails. All VPS commands in this plan must source the env file first.
- `/opt/tradingweb` currently appears to be rsync-deployed rather than a live git checkout. The `deploy-prod.yml` rsync workflow matches this reality; `deploy-vps.yml` currently expects `.git` in `/opt/tradingweb` and should be fixed or disabled before relying on it.

## Product Rules

- Guest users can run AI analysis only with the low-tier/default model profile.
- Logged-in users without an active entitlement can run AI analysis only with the low-tier/default model profile.
- Logged-in users with an active entitlement can run AI analysis with premium model profiles.
- The backend chooses or validates the model profile. The frontend can request a profile key, but must never send raw provider/model IDs.
- Every `AnalysisRun` must snapshot the resolved provider, backend URL, quick model, deep model, tier, and profile key at creation time.
- A user losing entitlement after a run is queued must not mutate the queued run. The queued run keeps the snapshot it was authorized with.
- Admins can grant, expire, and inspect entitlements through Django admin.
- Cost reporting continues to use `AnalysisUsage` plus `LlmModelPrice`.
- Each model profile owns quota limits: daily runs, monthly runs, and concurrent running/queued runs.
- Guest quota must be stricter than authenticated low-tier quota; premium quota must be configurable independently.
- Premium access can require verified email. If `requires_verified_email=True` and the user has not verified email, the backend falls back to low-tier.
- Disabling a premium profile or expiring an entitlement gracefully downgrades future runs to low-tier. Already queued runs keep their snapshot.
- Entitlement grants, revocations, expirations, and admin updates must be audit logged.
- Frontend should show customer-friendly tier names such as Standard/Premium and avoid exposing raw model IDs.
- Registration must not block Chinese email domains such as `qq.com`, `163.com`, `126.com`, `sina.com`, or `aliyun.com`.
- Email OTP delivery must be observable enough for support: send failures should be logged with purpose and email domain, without logging OTP codes.
- Google OIDC is optional convenience login; email/password plus OTP remains the primary path for customers who cannot reliably access Google.
- VPS operations must treat `/etc/tradingweb/backend.env` as the source of truth for runtime secrets and must never print secret values in deploy logs.
- VPS deploy must back up the full `openclaw` PostgreSQL database with `sudo -u postgres pg_dump` before auth/AI migrations because this plan changes identity, run ownership, disclaimer uniqueness, quota, and audit tables.
- Redis must be active before enabling cache-backed OTP temp tokens and AI Celery worker.
- Celery worker must be stopped or absent while migrations are being applied, then restarted after migrations and seed commands complete.

## File Structure

- Modify `backend/accounts/models.py`: add persistent email verification timestamp.
- Modify `backend/accounts/serializers.py`: expose `email_verified_at` and AI access summary in `UserSerializer`.
- Modify `backend/accounts/views.py`: replace in-memory temp tokens with cache-backed temp token helpers; persist email verification; secure refresh cookie settings; log OTP send failures safely.
- Modify `backend/accounts/admin.py`: fix avatar field and show verification/access fields.
- Add/update `backend/accounts/migrations/0008_rename_accounts_so_provide_341965_idx_accounts_so_provide_2a4809_idx_and_more.py` with `email_verified_at`.
- Modify `backend/aiagents/models.py`: add `AiModelProfile`, `AiModelEntitlement`; make `AnalysisRun.user` nullable for guests; add model profile snapshot fields; add `tenant_key` to disclaimer acceptance.
- Add `backend/aiagents/migrations/0002_ai_model_entitlements.py`.
- Add `backend/aiagents/identity.py`: resolve authenticated and guest AI identity from request.
- Add `backend/aiagents/entitlements.py`: resolve allowed model profiles and enforce access.
- Add `backend/aiagents/quotas.py`: enforce per-tier daily, monthly, and concurrent AI run limits.
- Modify `backend/aiagents/serializers.py`: add requested `model_profile_key` validation and expose run access fields.
- Modify `backend/aiagents/services.py`: accept an AI identity, snapshot model profile, and create runs for guests/users.
- Modify `backend/aiagents/runtime.py`: prefer model config from `run.config_snapshot`.
- Modify `backend/aiagents/views.py`: allow guest AI access while retaining tenant ownership checks; add capabilities endpoint.
- Modify `backend/aiagents/urls.py`: add `/api/v1/ai/capabilities/`.
- Modify `backend/aiagents/admin.py`: register model profiles and entitlements.
- Modify `backend/aiagents/admin.py`: write entitlement audit events on admin changes.
- Add `backend/aiagents/management/commands/seed_ai_model_profiles.py`.
- Modify `backend/aiagents/tests.py`: add guest/basic/premium entitlement, quota, downgrade, audit, and runtime snapshot tests.
- Modify `backend/accounts/tests.py`: cover Chinese email registration, email verification persistence, cache temp-token flow, OTP delivery failure logging, and `/auth/me/` access summary.
- Modify `frontend/src/lib/store/authStore.ts`: include `email_verified_at` and `ai_model_access`.
- Modify `frontend/src/lib/api/aiAnalysis.ts`: add capabilities types/API and `model_profile_key` create input.
- Modify `frontend/src/lib/hooks/useAiAnalysis.ts`: add `useAiCapabilities`.
- Modify `frontend/src/pages/company/CompanyAiAnalysisSection.tsx`: show access state and profile selector; guest low-tier remains usable.
- Modify `frontend/src/components/auth/UserMenu.tsx`: display model tier badge.
- Modify `frontend/src/App.tsx`: wrap profile/change-password routes with `ProtectedRoute`.
- Modify `docs/LOCAL_DEV_RUNBOOK.md`: add seed/profile commands and guest/premium smoke checks.
- Modify `scripts/deploy_direct.sh`: run `seed_ai_model_profiles` after migrations and verify Redis before enabling the AI worker.
- Modify `.github/workflows/deploy-vps.yml`: disable its automatic `workflow_run` trigger and keep `deploy-prod.yml` as the primary rsync-style deploy path until the workflows are consolidated.
- Modify `.env.vps.example`: include Redis, Celery, AI worker, model profile, and LLM endpoint env names needed by this plan.

---

### Task 1: Complete Existing Auth Persistence And Admin

**Files:**
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\accounts\models.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\accounts\serializers.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\accounts\views.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\accounts\admin.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\accounts\migrations\0008_user_email_verified_at.py`
- Test: `C:\Users\WE\Projects\TRADINGWEB\backend\accounts\tests.py`

- [ ] **Step 1: Write failing account tests**

Append these tests to `backend/accounts/tests.py`:

```python
class EmailVerificationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="verify@example.com",
            username="verifyuser",
            password="StrongPass123!",
        )

    def test_email_verify_sets_email_verified_at(self):
        from accounts.utils import generate_otp

        otp = generate_otp(self.user, "email_verify")
        res = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"purpose": "email_verify", "email": self.user.email, "code": otp.code},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.email_verified_at)


class ChineseEmailRegistrationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_register_allows_common_chinese_email_domains(self):
        domains = ["qq.com", "163.com", "126.com", "sina.com", "aliyun.com"]
        for index, domain in enumerate(domains, start=1):
            with self.subTest(domain=domain):
                res = self.client.post(
                    "/api/v1/auth/register/",
                    {
                        "email": f"customer{index}@{domain}",
                        "username": f"cnuser{index}",
                        "password": "StrongPass123!",
                        "password_confirm": "StrongPass123!",
                    },
                    format="json",
                )

                self.assertEqual(res.status_code, status.HTTP_201_CREATED)
                self.assertTrue(User.objects.filter(email=f"customer{index}@{domain}").exists())


class UserSerializerAccessShapeTests(TestCase):
    def test_me_includes_email_verification_and_ai_access_shape(self):
        client = APIClient()
        user = User.objects.create_user(
            email="shape@example.com",
            username="shapeuser",
            password="StrongPass123!",
        )
        login = client.post(
            "/api/v1/auth/login/",
            {"login": user.email, "password": "StrongPass123!"},
            format="json",
        )
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

        res = client.get("/api/v1/auth/me/")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("email_verified_at", res.data)
        self.assertIn("ai_model_access", res.data)
        self.assertEqual(res.data["ai_model_access"]["tier"], "low")


class OtpDeliveryLoggingTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="otp@qq.com",
            username="otpuser",
            password="StrongPass123!",
        )

    @patch("accounts.views.send_otp_email", side_effect=Exception("smtp blocked"))
    def test_send_otp_failure_logs_domain_without_code(self, send_email):
        with self.assertLogs("accounts.views", level="WARNING") as logs:
            res = self.client.post(
                "/api/v1/auth/otp/send/",
                {"purpose": "email_verify", "email": self.user.email},
                format="json",
            )

        self.assertEqual(res.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        output = "\n".join(logs.output)
        self.assertIn("qq.com", output)
        self.assertIn("email_verify", output)
        self.assertNotRegex(output, r"\b\d{6}\b")
```

- [ ] **Step 2: Run account tests and verify failure**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB
.\.venv\Scripts\python.exe backend\manage.py test accounts -v 2
```

Expected: FAIL because `email_verified_at`, `ai_model_access`, and safe OTP delivery logging do not exist yet.

- [ ] **Step 3: Add persistent email verification field**

In `backend/accounts/models.py`, add to `User` after `preferred_currency`:

```python
    email_verified_at = models.DateTimeField(null=True, blank=True)
```

Create migration:

```powershell
.\.venv\Scripts\python.exe backend\manage.py makemigrations accounts
```

Expected created migration name: `0008_user_email_verified_at.py`.

- [ ] **Step 4: Add serializer fields and AI access summary**

In `backend/accounts/serializers.py`, update `UserSerializer`:

```python
class UserSerializer(serializers.ModelSerializer):
    avatar_url = serializers.SerializerMethodField()
    admin_url = serializers.SerializerMethodField()
    ai_model_access = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id', 'email', 'username', 'first_name', 'last_name',
            'phone_number', 'avatar_url', 'admin_url',
            'preferred_language', 'preferred_currency',
            'email_verified_at',
            'is_2fa_enabled', 'is_sms_enabled',
            'is_staff', 'is_superuser',
            'ai_model_access',
            'date_joined',
        ]
        read_only_fields = [
            'id', 'email', 'date_joined', 'avatar_url', 'admin_url',
            'email_verified_at', 'is_staff', 'is_superuser', 'ai_model_access',
        ]

    def get_ai_model_access(self, obj):
        try:
            from aiagents.entitlements import serialize_access_for_user
            return serialize_access_for_user(obj)
        except Exception:
            return {
                "tier": "low",
                "profile_key": "low",
                "profile_name": "Low tier",
                "can_use_premium": False,
                "entitlement_expires_at": None,
            }
```

- [ ] **Step 5: Replace process-local temp tokens with cache-backed helpers**

In `backend/accounts/views.py`, import cache:

```python
from django.core.cache import cache
```

Also import logging:

```python
import logging
```

Add near the module globals:

```python
logger = logging.getLogger(__name__)
```

Replace `_temp_tokens = {}` with:

```python
TEMP_TOKEN_PREFIX = "accounts:temp-token:"
TEMP_TOKEN_TTL_SECONDS = 10 * 60


def _store_temp_token(payload: dict, ttl: int = TEMP_TOKEN_TTL_SECONDS) -> str:
    token = secrets.token_urlsafe(32)
    cache.set(f"{TEMP_TOKEN_PREFIX}{token}", payload, ttl)
    return token


def _get_temp_token(token: str) -> dict | None:
    if not token:
        return None
    return cache.get(f"{TEMP_TOKEN_PREFIX}{token}")


def _pop_temp_token(token: str) -> dict | None:
    if not token:
        return None
    key = f"{TEMP_TOKEN_PREFIX}{token}"
    payload = cache.get(key)
    cache.delete(key)
    return payload
```

Replace every `_temp_tokens[...] = payload` with `_store_temp_token(payload)`.

Replace every `_temp_tokens.get(temp_token)` with `_get_temp_token(temp_token)`.

Replace every `_temp_tokens.pop(temp_token, {})` with `_pop_temp_token(temp_token) or {}`.

- [ ] **Step 6: Log OTP delivery failures safely**

In `backend/accounts/views.py`, add helper:

```python
def _email_domain(email: str) -> str:
    if "@" not in email:
        return ""
    return email.rsplit("@", 1)[-1].strip().lower()


def _log_otp_delivery_failure(*, email: str, purpose: str, exc: Exception) -> None:
    logger.warning(
        "OTP delivery failed",
        extra={
            "email_domain": _email_domain(email),
            "purpose": purpose,
            "error_type": exc.__class__.__name__,
        },
    )
```

In `RegisterView.post`, replace:

```python
        except Exception:
            pass  # Don't block registration if email fails
```

with:

```python
        except Exception as exc:
            _log_otp_delivery_failure(email=user.email, purpose='email_verify', exc=exc)
```

In `LoginView.post`, replace:

```python
                except Exception:
                    pass  # Don't block login if email fails
```

with:

```python
                except Exception as exc:
                    _log_otp_delivery_failure(email=user.email, purpose='login_verify', exc=exc)
```

In `SendOTPView.post`, replace:

```python
        except Exception as e:
            return Response({'detail': _('Gửi email thất bại.')}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
```

with:

```python
        except Exception as exc:
            _log_otp_delivery_failure(email=user.email, purpose=purpose, exc=exc)
            return Response({'detail': _('Gửi email thất bại.')}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
```

This logs email domain and purpose only. Never log OTP code, full email local-part, or email message body.

- [ ] **Step 7: Persist email verification**

In `VerifyOTPView.post`, replace the `email_verify` branch with:

```python
        elif purpose == 'email_verify':
            if user.email_verified_at is None:
                user.email_verified_at = timezone.now()
                user.save(update_fields=['email_verified_at'])
            return Response({
                'message': _('Xác thực email thành công.'),
                'user': UserSerializer(user, context={'request': request}).data,
            })
```

Also import timezone in `backend/accounts/views.py`:

```python
from django.utils import timezone
```

- [ ] **Step 8: Use secure cookie settings from Django settings**

In `LoginView._issue_tokens` and `RefreshView.post`, replace `secure=False` with:

```python
secure=not settings.DEBUG,
```

- [ ] **Step 9: Fix accounts admin avatar field**

In `backend/accounts/admin.py`, replace the `Preferences` fieldset:

```python
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Preferences', {'fields': ('avatar', 'preferred_language', 'preferred_currency', 'email_verified_at')}),
    )
    readonly_fields = ('date_joined', 'last_login')
```

Update `list_display`:

```python
    list_display = [
        'email', 'username', 'preferred_language', 'preferred_currency',
        'email_verified_at', 'is_active', 'date_joined',
    ]
```

- [ ] **Step 10: Run account tests and commit**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test accounts -v 2
.\.venv\Scripts\python.exe backend\manage.py check
```

Expected: PASS.

Commit:

```powershell
git add backend/accounts
git commit -m "feat: complete account verification persistence"
```

---

### Task 2: Add AI Model Profiles And Entitlements

**Files:**
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\models.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\admin.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\migrations\0002_ai_model_entitlements.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\management\commands\seed_ai_model_profiles.py`
- Test: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\tests.py`

- [ ] **Step 1: Write failing model/entitlement tests**

Append to `backend/aiagents/tests.py`:

```python
class AiModelEntitlementTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="entitled@example.com",
            username="entitled",
            password="StrongPass123!",
        )

    def test_default_user_resolves_low_profile(self):
        from aiagents.entitlements import resolve_model_profile_for_user
        from aiagents.models import AiModelProfile

        AiModelProfile.objects.create(
            key="low",
            name="Low tier",
            tier=AiModelProfile.Tier.LOW,
            llm_provider="openai_compatible",
            backend_url="https://low.example/v1",
            quick_think_llm="low-fast",
            deep_think_llm="low-deep",
            is_active=True,
            is_default=True,
        )

        profile, access = resolve_model_profile_for_user(self.user)

        self.assertEqual(profile.key, "low")
        self.assertEqual(access["tier"], "low")
        self.assertFalse(access["can_use_premium"])

    def test_active_entitlement_resolves_premium_profile(self):
        from aiagents.entitlements import resolve_model_profile_for_user
        from aiagents.models import AiModelEntitlement, AiModelProfile

        low = AiModelProfile.objects.create(
            key="low",
            name="Low tier",
            tier=AiModelProfile.Tier.LOW,
            llm_provider="openai_compatible",
            backend_url="https://low.example/v1",
            quick_think_llm="low-fast",
            deep_think_llm="low-deep",
            is_active=True,
            is_default=True,
        )
        premium = AiModelProfile.objects.create(
            key="premium",
            name="Premium tier",
            tier=AiModelProfile.Tier.PREMIUM,
            llm_provider="openai_compatible",
            backend_url="https://premium.example/v1",
            quick_think_llm="premium-fast",
            deep_think_llm="premium-deep",
            is_active=True,
            priority=100,
        )
        AiModelEntitlement.objects.create(user=self.user, model_profile=premium, is_active=True)

        profile, access = resolve_model_profile_for_user(self.user)

        self.assertEqual(low.key, "low")
        self.assertEqual(profile.key, "premium")
        self.assertTrue(access["can_use_premium"])
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test aiagents.tests.AiModelEntitlementTests -v 2
```

Expected: FAIL because `AiModelProfile`, `AiModelEntitlement`, and `entitlements.py` do not exist yet.

- [ ] **Step 3: Add model profile and entitlement models**

Append to `backend/aiagents/models.py` before `AnalysisRun`:

```python
class AiModelProfile(models.Model):
    class Tier(models.TextChoices):
        LOW = "low", "Low"
        PREMIUM = "premium", "Premium"

    key = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=120)
    tier = models.CharField(max_length=20, choices=Tier.choices, default=Tier.LOW, db_index=True)
    llm_provider = models.CharField(max_length=40, default="openai_compatible")
    backend_url = models.URLField(max_length=500, blank=True, default="")
    quick_think_llm = models.CharField(max_length=120)
    deep_think_llm = models.CharField(max_length=120)
    temperature = models.CharField(max_length=20, blank=True, default="")
    max_debate_rounds = models.PositiveSmallIntegerField(default=1)
    max_risk_discuss_rounds = models.PositiveSmallIntegerField(default=1)
    max_recur_limit = models.PositiveSmallIntegerField(default=80)
    is_active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    priority = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_model_profiles"
        ordering = ["-priority", "key"]
        indexes = [
            models.Index(fields=["tier", "is_active"]),
            models.Index(fields=["is_default", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.tier})"


class AiModelEntitlement(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_model_entitlements")
    model_profile = models.ForeignKey(AiModelProfile, on_delete=models.PROTECT, related_name="entitlements")
    is_active = models.BooleanField(default=True)
    starts_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="granted_ai_model_entitlements",
    )
    notes = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_model_entitlements"
        indexes = [
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["starts_at", "expires_at"]),
        ]

    def is_current(self, at=None) -> bool:
        now = at or timezone.now()
        if not self.is_active:
            return False
        if self.starts_at and self.starts_at > now:
            return False
        if self.expires_at and self.expires_at <= now:
            return False
        return self.model_profile.is_active
```

- [ ] **Step 4: Add model snapshot fields to AnalysisRun**

In `AnalysisRun`, change `user` and add fields after `market`:

```python
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ai_analysis_runs",
        null=True,
        blank=True,
    )
    model_profile_key = models.CharField(max_length=60, default="low", db_index=True)
    model_tier = models.CharField(max_length=20, default="low", db_index=True)
```

- [ ] **Step 5: Generalize disclaimer acceptance by tenant key**

In `AnalysisDisclaimerAcceptance`, replace the model with:

```python
class AnalysisDisclaimerAcceptance(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ai_disclaimer_acceptances",
        null=True,
        blank=True,
    )
    tenant_key = models.CharField(max_length=80, db_index=True, default="")
    version = models.CharField(max_length=80)
    accepted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_disclaimer_acceptances"
        constraints = [
            models.UniqueConstraint(fields=["tenant_key", "version"], name="uniq_ai_disclaimer_acceptance_tenant")
        ]
```

- [ ] **Step 6: Create migration and data migration**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py makemigrations aiagents
```

Open the generated migration and add a data migration function before constraints are enforced:

```python
def backfill_ai_tenant_keys(apps, schema_editor):
    AnalysisRun = apps.get_model("aiagents", "AnalysisRun")
    AnalysisDisclaimerAcceptance = apps.get_model("aiagents", "AnalysisDisclaimerAcceptance")

    for run in AnalysisRun.objects.filter(tenant_key="").exclude(user_id=None):
        run.tenant_key = f"user:{run.user_id}"
        run.save(update_fields=["tenant_key"])

    for acceptance in AnalysisDisclaimerAcceptance.objects.filter(tenant_key="").exclude(user_id=None):
        acceptance.tenant_key = f"user:{acceptance.user_id}"
        acceptance.save(update_fields=["tenant_key"])
```

Add this operation after adding `tenant_key` and before adding the unique constraint:

```python
migrations.RunPython(backfill_ai_tenant_keys, migrations.RunPython.noop),
```

- [ ] **Step 7: Register admin screens**

In `backend/aiagents/admin.py`, import the new models:

```python
from aiagents.models import AiModelEntitlement, AiModelProfile
```

Add:

```python
@admin.register(AiModelProfile)
class AiModelProfileAdmin(admin.ModelAdmin):
    list_display = [
        "key", "name", "tier", "llm_provider", "quick_think_llm",
        "deep_think_llm", "is_default", "is_active", "priority",
    ]
    list_filter = ["tier", "llm_provider", "is_default", "is_active"]
    search_fields = ["key", "name", "quick_think_llm", "deep_think_llm"]


@admin.register(AiModelEntitlement)
class AiModelEntitlementAdmin(admin.ModelAdmin):
    list_display = ["user", "model_profile", "is_active", "starts_at", "expires_at", "granted_by"]
    list_filter = ["is_active", "model_profile__tier", "model_profile"]
    search_fields = ["user__email", "user__username", "notes"]
    autocomplete_fields = ["user", "granted_by", "model_profile"]
```

- [ ] **Step 8: Add seed command**

Create `backend/aiagents/management/commands/seed_ai_model_profiles.py`:

```python
from django.conf import settings
from django.core.management.base import BaseCommand

from aiagents.models import AiModelProfile


class Command(BaseCommand):
    help = "Seed default low and premium AI model profiles."

    def handle(self, *args, **options):
        low, _ = AiModelProfile.objects.update_or_create(
            key="low",
            defaults={
                "name": "Low tier",
                "tier": AiModelProfile.Tier.LOW,
                "llm_provider": getattr(settings, "AI_LLM_PROVIDER", "openai_compatible"),
                "backend_url": getattr(settings, "AI_LLM_BACKEND_URL", "") or "",
                "quick_think_llm": getattr(settings, "AI_QUICK_THINK_LLM", "gpt-4o-mini"),
                "deep_think_llm": getattr(settings, "AI_QUICK_THINK_LLM", "gpt-4o-mini"),
                "temperature": getattr(settings, "AI_TEMPERATURE", "0.2"),
                "max_debate_rounds": 1,
                "max_risk_discuss_rounds": 1,
                "max_recur_limit": getattr(settings, "AI_MAX_RECUR_LIMIT", 80),
                "is_active": True,
                "is_default": True,
                "priority": 0,
            },
        )
        premium, _ = AiModelProfile.objects.update_or_create(
            key="premium",
            defaults={
                "name": "Premium tier",
                "tier": AiModelProfile.Tier.PREMIUM,
                "llm_provider": getattr(settings, "AI_LLM_PROVIDER", "openai_compatible"),
                "backend_url": getattr(settings, "AI_LLM_BACKEND_URL", "") or "",
                "quick_think_llm": getattr(settings, "AI_DEEP_THINK_LLM", "gpt-4o-mini"),
                "deep_think_llm": getattr(settings, "AI_DEEP_THINK_LLM", "gpt-4o-mini"),
                "temperature": getattr(settings, "AI_TEMPERATURE", "0.2"),
                "max_debate_rounds": 2,
                "max_risk_discuss_rounds": 2,
                "max_recur_limit": getattr(settings, "AI_MAX_RECUR_LIMIT", 80),
                "is_active": True,
                "is_default": False,
                "priority": 100,
            },
        )
        self.stdout.write(self.style.SUCCESS(f"Seeded AI model profiles: {low.key}, {premium.key}"))
```

- [ ] **Step 9: Run tests and commit**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test aiagents.tests.AiModelEntitlementTests -v 2
.\.venv\Scripts\python.exe backend\manage.py check
```

Expected: PASS after Task 3 adds `entitlements.py`; if this task is executed independently, stop after migration/admin and continue to Task 3 before expecting tests to pass.

Commit after Task 3 passes:

```powershell
git add backend/aiagents
git commit -m "feat: add AI model profiles and entitlements"
```

---

### Task 3: Resolve Guest/User Identity And Model Access

**Files:**
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\identity.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\entitlements.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\services.py`
- Test: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\tests.py`

- [ ] **Step 1: Add identity helper**

Create `backend/aiagents/identity.py`:

```python
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AiRequestIdentity:
    user: object | None
    tenant_key: str
    is_authenticated: bool


def tenant_key_for_user(user) -> str:
    return f"user:{user.pk}"


def tenant_key_for_guest_session(request) -> str:
    if not request.session.session_key:
        request.session.save()
    return f"guest:{request.session.session_key}"


def resolve_ai_identity(request) -> AiRequestIdentity:
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return AiRequestIdentity(user=user, tenant_key=tenant_key_for_user(user), is_authenticated=True)
    return AiRequestIdentity(user=None, tenant_key=tenant_key_for_guest_session(request), is_authenticated=False)
```

- [ ] **Step 2: Keep backward-compatible model helper**

In `backend/aiagents/models.py`, replace `tenant_key_for_user` body with an import-safe version:

```python
def tenant_key_for_user(user) -> str:
    return f"user:{user.pk}"
```

This keeps existing imports working while the request-aware helper lives in `identity.py`.

- [ ] **Step 3: Add entitlement resolver**

Create `backend/aiagents/entitlements.py`:

```python
from __future__ import annotations

from django.conf import settings
from django.utils import timezone

from aiagents.models import AiModelEntitlement, AiModelProfile


def _settings_fallback_profile() -> AiModelProfile:
    return AiModelProfile(
        key="low",
        name="Low tier",
        tier=AiModelProfile.Tier.LOW,
        llm_provider=getattr(settings, "AI_LLM_PROVIDER", "openai_compatible"),
        backend_url=getattr(settings, "AI_LLM_BACKEND_URL", "") or "",
        quick_think_llm=getattr(settings, "AI_QUICK_THINK_LLM", "gpt-4o-mini"),
        deep_think_llm=getattr(settings, "AI_QUICK_THINK_LLM", "gpt-4o-mini"),
        temperature=getattr(settings, "AI_TEMPERATURE", "0.2"),
        max_debate_rounds=getattr(settings, "AI_MAX_DEBATE_ROUNDS", 1),
        max_risk_discuss_rounds=getattr(settings, "AI_MAX_RISK_DISCUSS_ROUNDS", 1),
        max_recur_limit=getattr(settings, "AI_MAX_RECUR_LIMIT", 80),
        is_active=True,
        is_default=True,
        priority=0,
    )


def get_default_low_profile() -> AiModelProfile:
    return (
        AiModelProfile.objects.filter(
            tier=AiModelProfile.Tier.LOW,
            is_default=True,
            is_active=True,
        )
        .order_by("-priority", "key")
        .first()
        or AiModelProfile.objects.filter(
            tier=AiModelProfile.Tier.LOW,
            is_active=True,
        )
        .order_by("-priority", "key")
        .first()
        or _settings_fallback_profile()
    )


def get_current_entitlement(user, at=None) -> AiModelEntitlement | None:
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    now = at or timezone.now()
    return (
        AiModelEntitlement.objects.select_related("model_profile")
        .filter(
            user=user,
            is_active=True,
            model_profile__is_active=True,
            starts_at__lte=now,
        )
        .filter(expires_at__isnull=True)
        .order_by("-model_profile__priority", "-created_at")
        .first()
        or AiModelEntitlement.objects.select_related("model_profile")
        .filter(
            user=user,
            is_active=True,
            model_profile__is_active=True,
            starts_at__lte=now,
            expires_at__gt=now,
        )
        .order_by("-model_profile__priority", "-created_at")
        .first()
    )


def resolve_model_profile_for_user(user, requested_key: str | None = None) -> tuple[AiModelProfile, dict]:
    low_profile = get_default_low_profile()
    entitlement = get_current_entitlement(user)
    entitled_profile = entitlement.model_profile if entitlement else None
    allowed_profiles = [low_profile]
    if entitled_profile and entitled_profile.key != low_profile.key:
        allowed_profiles.append(entitled_profile)

    if requested_key:
        requested = next((profile for profile in allowed_profiles if profile.key == requested_key), None)
        if requested is None:
            raise PermissionError("MODEL_PROFILE_FORBIDDEN")
        profile = requested
    else:
        profile = entitled_profile or low_profile

    access = {
        "tier": profile.tier,
        "profile_key": profile.key,
        "profile_name": profile.name,
        "can_use_premium": bool(entitled_profile and entitled_profile.tier == AiModelProfile.Tier.PREMIUM),
        "entitlement_expires_at": None if entitlement is None or entitlement.expires_at is None else entitlement.expires_at.isoformat(),
        "available_profiles": [
            {"key": item.key, "name": item.name, "tier": item.tier}
            for item in allowed_profiles
        ],
    }
    return profile, access


def serialize_access_for_user(user) -> dict:
    _profile, access = resolve_model_profile_for_user(user)
    return access


def serialize_access_for_guest() -> dict:
    profile = get_default_low_profile()
    return {
        "tier": profile.tier,
        "profile_key": profile.key,
        "profile_name": profile.name,
        "can_use_premium": False,
        "entitlement_expires_at": None,
        "available_profiles": [{"key": profile.key, "name": profile.name, "tier": profile.tier}],
    }
```

- [ ] **Step 4: Update disclaimer services to use tenant key**

In `backend/aiagents/services.py`, replace disclaimer helpers:

```python
def has_current_disclaimer_acceptance(identity) -> bool:
    return AnalysisDisclaimerAcceptance.objects.filter(
        tenant_key=identity.tenant_key,
        version=DISCLAIMER_VERSION,
    ).exists()


def record_disclaimer_acceptance(identity) -> AnalysisDisclaimerAcceptance:
    acceptance, _ = AnalysisDisclaimerAcceptance.objects.get_or_create(
        tenant_key=identity.tenant_key,
        version=DISCLAIMER_VERSION,
        defaults={"user": identity.user},
    )
    if identity.user and acceptance.user_id is None:
        acceptance.user = identity.user
        acceptance.save(update_fields=["user"])
    return acceptance
```

- [ ] **Step 5: Update ownership helper**

In `backend/aiagents/services.py`, replace `get_owned_run`:

```python
def get_owned_run(identity, run_id) -> AnalysisRun:
    qs = AnalysisRun.objects.filter(tenant_key=identity.tenant_key)
    if identity.user is not None:
        qs = qs.filter(user=identity.user)
    else:
        qs = qs.filter(user__isnull=True)
    return get_object_or_404(qs, id=run_id)
```

- [ ] **Step 6: Run entitlement tests**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test aiagents.tests.AiModelEntitlementTests -v 2
```

Expected: PASS.

---

### Task 4: Enforce Model Access In AI API And Run Creation

**Files:**
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\serializers.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\services.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\views.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\urls.py`
- Test: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\tests.py`

- [ ] **Step 1: Write failing API tests**

Append to `backend/aiagents/tests.py`:

```python
class AiGuestAndPremiumApiTests(TestCase):
    def setUp(self):
        from aiagents.models import AiModelProfile

        self.low = AiModelProfile.objects.create(
            key="low",
            name="Low tier",
            tier=AiModelProfile.Tier.LOW,
            llm_provider="openai_compatible",
            backend_url="https://low.example/v1",
            quick_think_llm="low-fast",
            deep_think_llm="low-deep",
            is_default=True,
            is_active=True,
        )
        self.premium = AiModelProfile.objects.create(
            key="premium",
            name="Premium tier",
            tier=AiModelProfile.Tier.PREMIUM,
            llm_provider="openai_compatible",
            backend_url="https://premium.example/v1",
            quick_think_llm="premium-fast",
            deep_think_llm="premium-deep",
            priority=100,
            is_active=True,
        )

    @patch("aiagents.services.enqueue_analysis_run")
    def test_guest_can_accept_disclaimer_and_create_low_tier_run(self, enqueue):
        client = APIClient()
        accept = client.post("/api/v1/ai/disclaimer/accept/", {}, format="json")
        self.assertEqual(accept.status_code, 200)

        res = client.post("/api/v1/ai/analyses/", {"ticker": "VNM"}, format="json")

        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(res.data["model_tier"], "low")
        run = AnalysisRun.objects.get(id=res.data["id"])
        self.assertIsNone(run.user_id)
        self.assertTrue(run.tenant_key.startswith("guest:"))
        self.assertEqual(run.config_snapshot["quick_think_llm"], "low-fast")
        enqueue.assert_called_once()

    @patch("aiagents.services.enqueue_analysis_run")
    def test_non_entitled_user_cannot_request_premium_profile(self, enqueue):
        user = User.objects.create_user(
            email="basic@example.com",
            username="basicuser",
            password="StrongPass123!",
        )
        client = APIClient()
        login = client.post("/api/v1/auth/login/", {"login": user.email, "password": "StrongPass123!"}, format="json")
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        client.post("/api/v1/ai/disclaimer/accept/", {}, format="json")

        res = client.post(
            "/api/v1/ai/analyses/",
            {"ticker": "VNM", "model_profile_key": "premium"},
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res.data["error"]["code"], "MODEL_PROFILE_FORBIDDEN")
        enqueue.assert_not_called()

    @patch("aiagents.services.enqueue_analysis_run")
    def test_entitled_user_gets_premium_by_default(self, enqueue):
        from aiagents.models import AiModelEntitlement

        user = User.objects.create_user(
            email="premium@example.com",
            username="premiumuser",
            password="StrongPass123!",
        )
        AiModelEntitlement.objects.create(user=user, model_profile=self.premium, is_active=True)
        client = APIClient()
        login = client.post("/api/v1/auth/login/", {"login": user.email, "password": "StrongPass123!"}, format="json")
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        client.post("/api/v1/ai/disclaimer/accept/", {}, format="json")

        res = client.post("/api/v1/ai/analyses/", {"ticker": "VNM"}, format="json")

        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(res.data["model_tier"], "premium")
        run = AnalysisRun.objects.get(id=res.data["id"])
        self.assertEqual(run.config_snapshot["quick_think_llm"], "premium-fast")
        enqueue.assert_called_once()
```

- [ ] **Step 2: Update create serializer**

In `backend/aiagents/serializers.py`, add field:

```python
    model_profile_key = serializers.SlugField(max_length=60, required=False)
```

Add `"model_profile_key"` to `AnalysisRunSerializer.fields`:

```python
            "model_profile_key",
            "model_tier",
```

- [ ] **Step 3: Update create_analysis_run signature and snapshot**

In `backend/aiagents/services.py`, import:

```python
from aiagents.entitlements import resolve_model_profile_for_user
```

Change signature:

```python
def create_analysis_run(identity, validated_data) -> AnalysisRun:
```

Inside it, before `config_snapshot`:

```python
    model_profile, access = resolve_model_profile_for_user(
        identity.user,
        requested_key=validated_data.get("model_profile_key"),
    )
```

In `config_snapshot`, replace the current quick/deep entries with:

```python
        "model_access": access,
        "model_profile_key": model_profile.key,
        "model_tier": model_profile.tier,
        "llm_provider": model_profile.llm_provider,
        "backend_url": model_profile.backend_url or None,
        "quick_think_llm": model_profile.quick_think_llm,
        "deep_think_llm": model_profile.deep_think_llm,
        "temperature": model_profile.temperature or getattr(settings, "AI_TEMPERATURE", "0.2"),
        "max_debate_rounds": model_profile.max_debate_rounds,
        "max_risk_discuss_rounds": model_profile.max_risk_discuss_rounds,
        "max_recur_limit": model_profile.max_recur_limit,
```

When creating `AnalysisRun`, set:

```python
            user=identity.user,
            tenant_key=identity.tenant_key,
            model_profile_key=model_profile.key,
            model_tier=model_profile.tier,
```

- [ ] **Step 4: Update views to resolve identity and allow guests**

In `backend/aiagents/views.py`, import:

```python
from rest_framework.permissions import AllowAny
from aiagents.identity import resolve_ai_identity
from aiagents.entitlements import serialize_access_for_guest, serialize_access_for_user
```

Set all AI view `permission_classes` to `[AllowAny]`.

In every handler, add:

```python
        identity = resolve_ai_identity(request)
```

Replace user filters:

```python
        qs = AnalysisRun.objects.filter(tenant_key=identity.tenant_key)
        if identity.user is not None:
            qs = qs.filter(user=identity.user)
        else:
            qs = qs.filter(user__isnull=True)
```

Change disclaimer calls:

```python
if not has_current_disclaimer_acceptance(identity):
```

Change create call:

```python
        try:
            run = create_analysis_run(identity, serializer.validated_data)
        except PermissionError:
            return Response(
                {"error": {"code": "MODEL_PROFILE_FORBIDDEN", "message": "Requested AI model profile is not allowed."}},
                status=status.HTTP_403_FORBIDDEN,
            )
```

- [ ] **Step 5: Add capabilities endpoint**

In `backend/aiagents/views.py`, add:

```python
class AiCapabilitiesView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        identity = resolve_ai_identity(request)
        if identity.user is not None:
            access = serialize_access_for_user(identity.user)
        else:
            access = serialize_access_for_guest()
        return Response({
            "authenticated": identity.is_authenticated,
            "tenant_key_type": "user" if identity.is_authenticated else "guest",
            "model_access": access,
        })
```

In `backend/aiagents/urls.py`, add:

```python
    path("capabilities/", AiCapabilitiesView.as_view(), name="ai-capabilities"),
```

- [ ] **Step 6: Run API tests**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test aiagents.tests.AiGuestAndPremiumApiTests -v 2
.\.venv\Scripts\python.exe backend\manage.py test aiagents -v 2
```

Expected: PASS.

Commit:

```powershell
git add backend/aiagents
git commit -m "feat: enforce AI model entitlements"
```

---

### Task 5: Make Runtime Use Per-Run Model Snapshot

**Files:**
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\runtime.py`
- Test: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\tests.py`

- [ ] **Step 1: Write failing runtime snapshot test**

Add to `AiTradingAgentsRuntimeTests`:

```python
    def test_build_config_prefers_run_model_snapshot(self):
        self.run.config_snapshot.update({
            "llm_provider": "openai_compatible",
            "backend_url": "https://premium.example/v1",
            "quick_think_llm": "premium-fast",
            "deep_think_llm": "premium-deep",
            "temperature": "0.1",
            "max_debate_rounds": 2,
            "max_risk_discuss_rounds": 2,
            "max_recur_limit": 120,
        })
        self.run.save(update_fields=["config_snapshot"])

        config = build_tradingagents_config(self.run)

        self.assertEqual(config["llm_provider"], "openai_compatible")
        self.assertEqual(config["backend_url"], "https://premium.example/v1")
        self.assertEqual(config["quick_think_llm"], "premium-fast")
        self.assertEqual(config["deep_think_llm"], "premium-deep")
        self.assertEqual(config["max_debate_rounds"], 2)
        self.assertEqual(config["max_risk_discuss_rounds"], 2)
        self.assertEqual(config["max_recur_limit"], 120)
```

- [ ] **Step 2: Run test and verify failure**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test aiagents.tests.AiTradingAgentsRuntimeTests.test_build_config_prefers_run_model_snapshot -v 2
```

Expected: FAIL because runtime still reads global settings.

- [ ] **Step 3: Update runtime config selection**

In `backend/aiagents/runtime.py`, add helper:

```python
def _snapshot_or_setting(run: AnalysisRun, key: str, setting_name: str, default=None):
    value = run.config_snapshot.get(key)
    if value not in (None, ""):
        return value
    return getattr(settings, setting_name, default)
```

In `build_tradingagents_config`, replace the LLM config block:

```python
        "llm_provider": _snapshot_or_setting(run, "llm_provider", "AI_LLM_PROVIDER", "openai"),
        "backend_url": _snapshot_or_setting(run, "backend_url", "AI_LLM_BACKEND_URL", None) or None,
        "quick_think_llm": _snapshot_or_setting(run, "quick_think_llm", "AI_QUICK_THINK_LLM"),
        "deep_think_llm": _snapshot_or_setting(run, "deep_think_llm", "AI_DEEP_THINK_LLM"),
        "output_language": run.output_language,
        "temperature": run.config_snapshot.get("temperature", _temperature_value()),
        "max_debate_rounds": run.config_snapshot.get("max_debate_rounds", settings.AI_MAX_DEBATE_ROUNDS),
        "max_risk_discuss_rounds": run.config_snapshot.get(
            "max_risk_discuss_rounds",
            settings.AI_MAX_RISK_DISCUSS_ROUNDS,
        ),
        "max_recur_limit": run.config_snapshot.get("max_recur_limit", settings.AI_MAX_RECUR_LIMIT),
```

- [ ] **Step 4: Run runtime tests and commit**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test aiagents.tests.AiTradingAgentsRuntimeTests -v 2
```

Expected: PASS.

Commit:

```powershell
git add backend/aiagents/runtime.py backend/aiagents/tests.py
git commit -m "feat: run AI with per-run model snapshots"
```

---

### Task 6: Update Frontend Auth And AI Access UI

**Files:**
- Modify: `C:\Users\WE\Projects\TRADINGWEB\frontend\src\lib\store\authStore.ts`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\frontend\src\lib\api\aiAnalysis.ts`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\frontend\src\lib\hooks\useAiAnalysis.ts`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\frontend\src\pages\company\CompanyAiAnalysisSection.tsx`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\frontend\src\components\auth\UserMenu.tsx`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\frontend\src\App.tsx`

- [ ] **Step 1: Extend frontend user type**

In `frontend/src/lib/store/authStore.ts`, add:

```ts
interface AiModelAccess {
    tier: 'low' | 'premium'
    profile_key: string
    profile_name: string
    can_use_premium: boolean
    entitlement_expires_at: string | null
    available_profiles: Array<{ key: string; name: string; tier: 'low' | 'premium' }>
}
```

Add to `User`:

```ts
    email_verified_at: string | null
    ai_model_access: AiModelAccess
```

- [ ] **Step 2: Add AI capabilities API**

In `frontend/src/lib/api/aiAnalysis.ts`, add:

```ts
export interface AiModelProfileOption {
    key: string
    name: string
    tier: 'low' | 'premium'
}

export interface AiModelAccess {
    tier: 'low' | 'premium'
    profile_key: string
    profile_name: string
    can_use_premium: boolean
    entitlement_expires_at: string | null
    available_profiles: AiModelProfileOption[]
}

export interface AiCapabilities {
    authenticated: boolean
    tenant_key_type: 'guest' | 'user'
    model_access: AiModelAccess
}
```

Add `model_profile_key` to `CreateAiAnalysisInput`:

```ts
    model_profile_key?: string
```

In `createAiAnalysis`, pass it:

```ts
    if (input.model_profile_key) payload.model_profile_key = input.model_profile_key
```

Add:

```ts
export async function fetchAiCapabilities(): Promise<AiCapabilities> {
    const { data } = await apiClient.get<AiCapabilities>('/ai/capabilities/')
    return data
}
```

- [ ] **Step 3: Add hook**

In `frontend/src/lib/hooks/useAiAnalysis.ts`, import and add:

```ts
import { fetchAiCapabilities } from '../api/aiAnalysis'

export function useAiCapabilities() {
    return useQuery({
        queryKey: ['ai-capabilities'],
        queryFn: fetchAiCapabilities,
        staleTime: 30_000,
    })
}
```

- [ ] **Step 4: Update AI section with access badge and selector**

In `CompanyAiAnalysisSection.tsx`, import `useState` and `useAiCapabilities`:

```ts
import { useState } from 'react'
```

Add hook and selected profile:

```ts
    const capabilities = useAiCapabilities()
    const profiles = capabilities.data?.model_access.available_profiles || []
    const defaultProfileKey = capabilities.data?.model_access.profile_key || profiles[0]?.key || 'low'
    const [selectedProfileKey, setSelectedProfileKey] = useState(defaultProfileKey)
    const effectiveProfileKey = profiles.some((profile) => profile.key === selectedProfileKey)
        ? selectedProfileKey
        : defaultProfileKey
```

Change start handler:

```ts
    const handleStart = () => createRun.mutate({
        ticker,
        market: 'VN',
        analysts: ['market', 'news', 'fundamentals'],
        model_profile_key: effectiveProfileKey,
    })
```

Render an access badge near the title:

```tsx
<div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
    <span className="border border-[#2a2a2a] bg-[#151515] px-2 py-1 text-muted-foreground">
        {capabilities.data?.authenticated ? 'Signed in' : 'Guest'}
    </span>
    <span className="border border-[#ffb800]/40 bg-[#ffb800]/10 px-2 py-1 text-[#ffb800]">
        {capabilities.data?.model_access.profile_name || 'Low tier'}
    </span>
</div>
```

Render profile selector before the button:

```tsx
{profiles.length > 1 && (
    <select
        value={effectiveProfileKey}
        onChange={(event) => setSelectedProfileKey(event.target.value)}
        className="h-10 border border-[#2a2a2a] bg-[#151515] px-3 text-sm text-foreground"
    >
        {profiles.map((profile) => (
            <option key={profile.key} value={profile.key}>
                {profile.name}
            </option>
        ))}
    </select>
)}
```

- [ ] **Step 5: Show model tier in user menu**

In `frontend/src/components/auth/UserMenu.tsx`, under user email, add:

```tsx
<p className="mt-1 text-[11px] uppercase tracking-wide text-[#ffb800]">
    {user?.ai_model_access?.profile_name || 'Low tier'}
</p>
```

- [ ] **Step 6: Protect account-only pages with ProtectedRoute**

In `frontend/src/App.tsx`, import:

```ts
import ProtectedRoute from './components/auth/ProtectedRoute'
```

Replace profile/change-password routes:

```tsx
<Route path="/profile" element={<ProtectedRoute><Profile /></ProtectedRoute>} />
<Route path="/change-password" element={<ProtectedRoute><ChangePassword /></ProtectedRoute>} />
```

- [ ] **Step 7: Build frontend and commit**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected: PASS.

Commit:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB
git add frontend/src
git commit -m "feat: show AI model access in frontend"
```

---

### Task 7: AI Quota, Audit, And Downgrade Hardening

**Files:**
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\models.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\admin.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\entitlements.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\quotas.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\services.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\views.py`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\management\commands\seed_ai_model_profiles.py`
- Create: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\migrations\0003_ai_quota_and_audit.py`
- Test: `C:\Users\WE\Projects\TRADINGWEB\backend\aiagents\tests.py`

- [ ] **Step 1: Write failing quota, downgrade, and audit tests**

Append to `backend/aiagents/tests.py`:

```python
class AiQuotaDowngradeAndAuditTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="quota@example.com",
            username="quotauser",
            password="StrongPass123!",
        )
        self.low = AiModelProfile.objects.create(
            key="low",
            name="Standard",
            tier=AiModelProfile.Tier.LOW,
            llm_provider="openai_compatible",
            backend_url="https://low.example/v1",
            quick_think_llm="low-fast",
            deep_think_llm="low-deep",
            is_active=True,
            is_default=True,
            daily_run_limit=1,
            monthly_run_limit=2,
            concurrent_run_limit=1,
        )
        self.premium = AiModelProfile.objects.create(
            key="premium",
            name="Premium",
            tier=AiModelProfile.Tier.PREMIUM,
            llm_provider="openai_compatible",
            backend_url="https://premium.example/v1",
            quick_think_llm="premium-fast",
            deep_think_llm="premium-deep",
            is_active=True,
            priority=100,
            daily_run_limit=10,
            monthly_run_limit=100,
            concurrent_run_limit=2,
            requires_verified_email=True,
        )

    @patch("aiagents.services.enqueue_analysis_run")
    def test_low_tier_daily_quota_blocks_second_run(self, enqueue):
        client = APIClient()
        client.post("/api/v1/ai/disclaimer/accept/", {}, format="json")
        first = client.post("/api/v1/ai/analyses/", {"ticker": "VNM"}, format="json")
        second = client.post("/api/v1/ai/analyses/", {"ticker": "FPT"}, format="json")

        self.assertEqual(first.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(second.data["error"]["code"], "AI_QUOTA_EXCEEDED")

    @patch("aiagents.services.enqueue_analysis_run")
    def test_concurrent_quota_blocks_when_run_is_active(self, enqueue):
        client = APIClient()
        client.post("/api/v1/ai/disclaimer/accept/", {}, format="json")
        first = client.post("/api/v1/ai/analyses/", {"ticker": "VNM"}, format="json")
        AnalysisRun.objects.filter(id=first.data["id"]).update(status=AnalysisRun.Status.RUNNING)

        second = client.post("/api/v1/ai/analyses/", {"ticker": "FPT"}, format="json")

        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(second.data["error"]["code"], "AI_CONCURRENT_LIMIT_EXCEEDED")

    def test_unverified_user_with_premium_entitlement_downgrades_to_low(self):
        AiModelEntitlement.objects.create(user=self.user, model_profile=self.premium, is_active=True)

        profile, access = resolve_model_profile_for_user(self.user)

        self.assertEqual(profile.key, "low")
        self.assertEqual(access["tier"], "low")
        self.assertEqual(access["downgrade_reason"], "EMAIL_NOT_VERIFIED")

    def test_disabled_premium_profile_downgrades_to_low(self):
        self.user.email_verified_at = timezone.now()
        self.user.save(update_fields=["email_verified_at"])
        AiModelEntitlement.objects.create(user=self.user, model_profile=self.premium, is_active=True)
        self.premium.is_active = False
        self.premium.save(update_fields=["is_active"])

        profile, access = resolve_model_profile_for_user(self.user)

        self.assertEqual(profile.key, "low")
        self.assertEqual(access["tier"], "low")
        self.assertEqual(access["downgrade_reason"], "NO_ACTIVE_ENTITLEMENT")

    def test_entitlement_audit_event_can_be_recorded(self):
        entitlement = AiModelEntitlement.objects.create(user=self.user, model_profile=self.low, is_active=True)

        event = record_entitlement_audit(
            entitlement=entitlement,
            actor=self.user,
            event_type=AiEntitlementAuditEvent.EventType.GRANTED,
            payload={"source": "unit-test"},
        )

        self.assertEqual(event.entitlement, entitlement)
        self.assertEqual(event.actor, self.user)
        self.assertEqual(event.event_type, AiEntitlementAuditEvent.EventType.GRANTED)
```

Add imports near the top of the test file:

```python
from django.utils import timezone
from aiagents.entitlements import record_entitlement_audit, resolve_model_profile_for_user
from aiagents.models import AiEntitlementAuditEvent, AiModelEntitlement, AiModelProfile
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB
.\.venv\Scripts\python.exe backend\manage.py test aiagents.tests.AiQuotaDowngradeAndAuditTests -v 2
```

Expected: FAIL because quota fields, audit model, quota service, and downgrade reasons do not exist yet.

- [ ] **Step 3: Add quota fields and audit model**

In `AiModelProfile`, add after `max_recur_limit`:

```python
    daily_run_limit = models.PositiveIntegerField(default=3)
    monthly_run_limit = models.PositiveIntegerField(default=30)
    concurrent_run_limit = models.PositiveSmallIntegerField(default=1)
    requires_verified_email = models.BooleanField(default=False)
```

Append after `AiModelEntitlement`:

```python
class AiEntitlementAuditEvent(models.Model):
    class EventType(models.TextChoices):
        GRANTED = "granted", "Granted"
        UPDATED = "updated", "Updated"
        REVOKED = "revoked", "Revoked"
        EXPIRED = "expired", "Expired"

    entitlement = models.ForeignKey(
        AiModelEntitlement,
        on_delete=models.CASCADE,
        related_name="audit_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ai_entitlement_audit_events",
    )
    event_type = models.CharField(max_length=30, choices=EventType.choices)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_entitlement_audit_events"
        indexes = [
            models.Index(fields=["entitlement", "created_at"]),
            models.Index(fields=["actor", "created_at"]),
            models.Index(fields=["event_type", "created_at"]),
        ]
```

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py makemigrations aiagents
```

Expected created migration: `0003_ai_quota_and_audit.py`.

- [ ] **Step 4: Add quota service**

Create `backend/aiagents/quotas.py`:

```python
from __future__ import annotations

from dataclasses import dataclass

from django.utils import timezone

from aiagents.models import AnalysisRun


class AiQuotaError(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True)
class AiQuotaSnapshot:
    daily_limit: int
    monthly_limit: int
    concurrent_limit: int
    daily_used: int
    monthly_used: int
    concurrent_used: int

    def as_dict(self) -> dict:
        return {
            "daily_limit": self.daily_limit,
            "monthly_limit": self.monthly_limit,
            "concurrent_limit": self.concurrent_limit,
            "daily_used": self.daily_used,
            "monthly_used": self.monthly_used,
            "concurrent_used": self.concurrent_used,
        }


def get_quota_snapshot(tenant_key: str, model_profile, now=None) -> AiQuotaSnapshot:
    current = now or timezone.now()
    day_start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = current.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    base = AnalysisRun.objects.filter(tenant_key=tenant_key, model_tier=model_profile.tier)
    active_statuses = [AnalysisRun.Status.QUEUED, AnalysisRun.Status.RUNNING]
    return AiQuotaSnapshot(
        daily_limit=model_profile.daily_run_limit,
        monthly_limit=model_profile.monthly_run_limit,
        concurrent_limit=model_profile.concurrent_run_limit,
        daily_used=base.filter(created_at__gte=day_start).count(),
        monthly_used=base.filter(created_at__gte=month_start).count(),
        concurrent_used=base.filter(status__in=active_statuses).count(),
    )


def enforce_quota(tenant_key: str, model_profile) -> AiQuotaSnapshot:
    snapshot = get_quota_snapshot(tenant_key, model_profile)
    if snapshot.concurrent_limit > 0 and snapshot.concurrent_used >= snapshot.concurrent_limit:
        raise AiQuotaError(
            "AI_CONCURRENT_LIMIT_EXCEEDED",
            "Too many AI analyses are already queued or running.",
            snapshot.as_dict(),
        )
    if snapshot.daily_limit > 0 and snapshot.daily_used >= snapshot.daily_limit:
        raise AiQuotaError(
            "AI_QUOTA_EXCEEDED",
            "Daily AI analysis quota exceeded.",
            snapshot.as_dict(),
        )
    if snapshot.monthly_limit > 0 and snapshot.monthly_used >= snapshot.monthly_limit:
        raise AiQuotaError(
            "AI_QUOTA_EXCEEDED",
            "Monthly AI analysis quota exceeded.",
            snapshot.as_dict(),
        )
    return snapshot
```

- [ ] **Step 5: Add audit helper and downgrade reasons**

In `backend/aiagents/entitlements.py`, import `AiEntitlementAuditEvent`:

```python
from aiagents.models import AiEntitlementAuditEvent, AiModelEntitlement, AiModelProfile
```

Add:

```python
def record_entitlement_audit(
    *,
    entitlement: AiModelEntitlement,
    actor=None,
    event_type: str,
    payload: dict | None = None,
) -> AiEntitlementAuditEvent:
    return AiEntitlementAuditEvent.objects.create(
        entitlement=entitlement,
        actor=actor,
        event_type=event_type,
        payload=payload or {},
    )
```

In `resolve_model_profile_for_user`, set `downgrade_reason`:

```python
    downgrade_reason = None
    if entitlement and entitled_profile and entitled_profile.requires_verified_email:
        if getattr(user, "email_verified_at", None) is None:
            entitled_profile = None
            downgrade_reason = "EMAIL_NOT_VERIFIED"
    if entitlement is None:
        downgrade_reason = "NO_ACTIVE_ENTITLEMENT"
```

Include it in `access`:

```python
        "downgrade_reason": downgrade_reason,
```

Only append `entitled_profile` to `allowed_profiles` after email verification and active checks pass.

- [ ] **Step 6: Enforce quota during run creation**

In `backend/aiagents/services.py`, import:

```python
from aiagents.quotas import enforce_quota
```

After resolving `model_profile`:

```python
    quota_snapshot = enforce_quota(identity.tenant_key, model_profile)
```

Add to `config_snapshot`:

```python
        "quota_snapshot": quota_snapshot.as_dict(),
```

- [ ] **Step 7: Return quota errors from API**

In `backend/aiagents/views.py`, import:

```python
from aiagents.quotas import AiQuotaError
```

In `AnalysisListCreateView.post`, extend the error handling:

```python
        try:
            run = create_analysis_run(identity, serializer.validated_data)
        except PermissionError:
            return Response(
                {"error": {"code": "MODEL_PROFILE_FORBIDDEN", "message": "Requested AI model profile is not allowed."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        except AiQuotaError as exc:
            return Response(
                {"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
```

- [ ] **Step 8: Write audit events from admin**

In `backend/aiagents/admin.py`, import:

```python
from aiagents.entitlements import record_entitlement_audit
from aiagents.models import AiEntitlementAuditEvent
```

In `AiModelEntitlementAdmin`, add:

```python
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        event_type = AiEntitlementAuditEvent.EventType.UPDATED if change else AiEntitlementAuditEvent.EventType.GRANTED
        record_entitlement_audit(
            entitlement=obj,
            actor=request.user if request.user.is_authenticated else None,
            event_type=event_type,
            payload={
                "changed_fields": list(form.changed_data),
                "is_active": obj.is_active,
                "expires_at": None if obj.expires_at is None else obj.expires_at.isoformat(),
            },
        )
```

- [ ] **Step 9: Update seed command with limits**

In `seed_ai_model_profiles.py`, add low defaults:

```python
                "daily_run_limit": 3,
                "monthly_run_limit": 30,
                "concurrent_run_limit": 1,
                "requires_verified_email": False,
```

Add premium defaults:

```python
                "daily_run_limit": 20,
                "monthly_run_limit": 300,
                "concurrent_run_limit": 2,
                "requires_verified_email": True,
```

- [ ] **Step 10: Run hardening tests and commit**

Run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test aiagents.tests.AiQuotaDowngradeAndAuditTests -v 2
.\.venv\Scripts\python.exe backend\manage.py test aiagents -v 2
.\.venv\Scripts\python.exe backend\manage.py check
```

Expected: PASS.

Commit:

```powershell
git add backend/aiagents
git commit -m "feat: harden AI entitlements with quota and audit"
```

---

### Task 8: End-To-End Verification And Runbook

**Files:**
- Modify: `C:\Users\WE\Projects\TRADINGWEB\docs\LOCAL_DEV_RUNBOOK.md`

- [ ] **Step 1: Add local seed instructions**

Add to `docs/LOCAL_DEV_RUNBOOK.md` under AI setup:

```powershell
.\.venv\Scripts\python.exe backend\manage.py migrate
.\.venv\Scripts\python.exe backend\manage.py seed_ai_model_profiles
```

- [ ] **Step 2: Add premium grant smoke command**

Add:

```powershell
.\.venv\Scripts\python.exe backend\manage.py shell -c "from django.contrib.auth import get_user_model; from aiagents.models import AiModelProfile, AiModelEntitlement; User=get_user_model(); u=User.objects.get(email='YOUR_EMAIL'); p=AiModelProfile.objects.get(key='premium'); AiModelEntitlement.objects.update_or_create(user=u, model_profile=p, defaults={'is_active': True})"
```

- [ ] **Step 3: Run full backend verification**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB
.\.venv\Scripts\python.exe backend\manage.py check
.\.venv\Scripts\python.exe backend\manage.py test accounts aiagents -v 2
```

Expected: PASS.

- [ ] **Step 4: Run frontend verification**

Run:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\frontend
npm.cmd run build
```

Expected: PASS.

- [ ] **Step 5: Manual smoke test guest low-tier**

Start local services from `docs/LOCAL_DEV_RUNBOOK.md`, then:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:5173/api/v1/ai/capabilities/" -WebSession $s
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:5173/api/v1/ai/disclaimer/accept/" -WebSession $s -ContentType "application/json" -Body "{}"
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:5173/api/v1/ai/analyses/" -WebSession $s -ContentType "application/json" -Body '{"ticker":"VNM"}'
```

Expected:

```text
model_tier: low
model_profile_key: low
```

- [ ] **Step 6: Manual smoke test premium user**

Log in through the UI as an entitled user, open a stock page, switch to the AI tab, and confirm:

```text
The access badge shows Premium tier.
Run analysis creates a run with model_tier=premium.
```

- [ ] **Step 7: Manual smoke test Chinese email registration**

Register a local test user with each common Chinese email domain:

```powershell
$domains = @("qq.com", "163.com", "126.com", "sina.com", "aliyun.com")
foreach ($domain in $domains) {
  $body = @{
    email = "local-cn-test-$domain@$domain"
    username = "local_cn_test_$($domain.Replace('.', '_'))"
    password = "StrongPass123!"
    password_confirm = "StrongPass123!"
  } | ConvertTo-Json

  Invoke-RestMethod `
    -Method Post `
    -Uri "http://127.0.0.1:5173/api/v1/auth/register/" `
    -ContentType "application/json" `
    -Body $body
}
```

Expected:

```text
Each response returns HTTP 201.
Backend logs do not contain any 6-digit OTP code.
If the email provider blocks delivery, logs include purpose=email_verify and the email domain only.
```

- [ ] **Step 8: Final commit**

```powershell
git add docs/LOCAL_DEV_RUNBOOK.md
git commit -m "docs: add AI entitlement local runbook"
```

---

### Task 9: VPS PostgreSQL Deployment And Operations

**Files:**
- Modify: `C:\Users\WE\Projects\TRADINGWEB\scripts\deploy_direct.sh`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\.github\workflows\deploy-vps.yml`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\.env.vps.example`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\docs\DIRECT_VPS_DEPLOY.md`
- Modify: `C:\Users\WE\Projects\TRADINGWEB\docs\LOCAL_DEV_RUNBOOK.md`

- [ ] **Step 1: Add VPS env requirements to `.env.vps.example`**

Add or verify these non-secret and secret env names exist in `.env.vps.example`:

```env
# Redis / Celery / AI worker
REDIS_URL=redis://127.0.0.1:6379/0
CELERY_BROKER_URL=redis://127.0.0.1:6379/0
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/0
CELERY_TASK_DEFAULT_QUEUE=default
AI_CELERY_QUEUE=aiagents
AI_WORKER_ENABLED=True

# TradingAgents runtime
AI_RESULTS_DIR=/var/lib/tradingweb/aiagents
TRADINGAGENTS_PACKAGE_PATH=/opt/tradingweb/backend/vendor/tradingagents
AI_LLM_PROVIDER=openai_compatible
AI_LLM_BACKEND_URL=
OPENAI_COMPATIBLE_API_KEY=
AI_QUICK_THINK_LLM=
AI_DEEP_THINK_LLM=
AI_MAX_DEBATE_ROUNDS=1
AI_MAX_RISK_DISCUSS_ROUNDS=1
AI_MAX_RECUR_LIMIT=80
AI_TEMPERATURE=0.2
```

Do not put real API keys in git. Real values belong only in `/etc/tradingweb/backend.env` on the VPS.

- [ ] **Step 2: Add Redis preflight to deploy script**

In `scripts/deploy_direct.sh`, after loading `$ENV_FILE`, add:

```bash
if [[ "$AI_WORKER_ENABLED" == "1" || "$AI_WORKER_ENABLED" == "True" || "$AI_WORKER_ENABLED" == "true" ]]; then
    if ! command -v redis-cli >/dev/null 2>&1; then
        echo "ERROR: redis-cli is missing. Install redis-server before enabling AI_WORKER_ENABLED."
        exit 1
    fi
    if ! redis-cli -u "${REDIS_URL:-redis://127.0.0.1:6379/0}" ping | grep -q PONG; then
        echo "ERROR: Redis is not reachable. Start redis-server before deploying AI worker."
        exit 1
    fi
fi
```

Expected on current VPS before Redis setup: deploy fails fast with Redis not reachable instead of deploying a broken Celery worker.

- [ ] **Step 3: Seed model profiles after migrations**

In `scripts/deploy_direct.sh`, after:

```bash
"$APP_DIR/.venv/bin/python" manage.py migrate --noinput
echo "  → Migrations applied"
```

add:

```bash
if "$APP_DIR/.venv/bin/python" manage.py help seed_ai_model_profiles >/dev/null 2>&1; then
    "$APP_DIR/.venv/bin/python" manage.py seed_ai_model_profiles
    echo "  -> AI model profiles seeded"
fi
```

Expected: deploy remains backward-compatible before the command exists, and seeds profiles automatically after this plan is implemented.

- [ ] **Step 4: Disable stale git-based deploy workflow auto trigger**

Current VPS `/opt/tradingweb` appears rsync-deployed and does not expose a live `.git` checkout. Keep `.github/workflows/deploy-prod.yml` as the primary deploy workflow because it already uses rsync and then runs `scripts/deploy_direct.sh`.

Disable automatic runs for `.github/workflows/deploy-vps.yml` by removing the `workflow_run` trigger:

```yaml
on:
  workflow_dispatch:
```

Expected: production deploys use the rsync-style `deploy-prod.yml` workflow until the two workflows are consolidated or `/opt/tradingweb` is intentionally converted into a git checkout.

- [ ] **Step 5: Add VPS pre-migration backup instructions**

Add to `docs\DIRECT_VPS_DEPLOY.md`:

```bash
ssh ubuntu@23.142.84.61
sudo bash -lc '
set -euo pipefail
install -d -o postgres -g postgres /opt/tradingweb/backups
sudo -u postgres pg_dump \
  -d openclaw \
  -F c \
  -f "/opt/tradingweb/backups/pre_auth_ai_$(date +%F_%H%M).dump"
ls -lh /opt/tradingweb/backups/pre_auth_ai_*.dump | tail -1
'
```

Expected: a full `openclaw` database backup file is created before migrations that add or alter `accounts` and `aiagents` tables. Use the `postgres` superuser for this backup so schemas outside the application role are not silently omitted.

- [ ] **Step 6: Add VPS Redis setup instructions**

Add to `docs\DIRECT_VPS_DEPLOY.md`:

```bash
ssh ubuntu@23.142.84.61
sudo apt-get update
sudo apt-get install -y redis-server
sudo systemctl enable --now redis-server
redis-cli ping
```

Expected:

```text
PONG
```

Current VPS check on 2026-07-08 showed `redis-server` inactive and no listener on `127.0.0.1:6379`; this step is mandatory before AI worker deploy.

- [ ] **Step 7: Add VPS env update instructions without printing secrets**

Add to `docs\DIRECT_VPS_DEPLOY.md`:

```bash
ssh ubuntu@23.142.84.61
sudoedit /etc/tradingweb/backend.env
```

Add these keys with real values where needed:

```env
REDIS_URL=redis://127.0.0.1:6379/0
CELERY_BROKER_URL=redis://127.0.0.1:6379/0
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/0
AI_CELERY_QUEUE=aiagents
AI_WORKER_ENABLED=True
AI_RESULTS_DIR=/var/lib/tradingweb/aiagents
TRADINGAGENTS_PACKAGE_PATH=/opt/tradingweb/backend/vendor/tradingagents
AI_LLM_PROVIDER=openai_compatible
AI_LLM_BACKEND_URL=https://your-llm-host.example/v1
OPENAI_COMPATIBLE_API_KEY=replace-in-vps-only
AI_QUICK_THINK_LLM=replace-with-low-tier-model-id
AI_DEEP_THINK_LLM=replace-with-premium-model-id
AI_MAX_DEBATE_ROUNDS=1
AI_MAX_RISK_DISCUSS_ROUNDS=1
AI_MAX_RECUR_LIMIT=80
AI_TEMPERATURE=0.2
```

Verify names only, not values:

```bash
sudo python3 - <<'PY'
from pathlib import Path
for line in Path("/etc/tradingweb/backend.env").read_text().splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        key = line.split("=", 1)[0]
        if key.startswith(("REDIS", "CELERY", "AI_", "TRADINGAGENTS", "OPENAI_COMPATIBLE")):
            print(key)
PY
```

Expected: names print, values do not.

- [ ] **Step 8: Add safe manual migrate/seed command**

Add to `docs\DIRECT_VPS_DEPLOY.md`:

```bash
ssh ubuntu@23.142.84.61
sudo bash -lc '
set -euo pipefail
cd /opt/tradingweb/backend
set -a
source /etc/tradingweb/backend.env
set +a
/opt/tradingweb/.venv/bin/python manage.py migrate --noinput
/opt/tradingweb/.venv/bin/python manage.py seed_ai_model_profiles
/opt/tradingweb/.venv/bin/python manage.py check --deploy
'
```

Expected: commands use VPS `POSTGRES_PORT=5432` from env. Do not run bare `sudo -u tradingweb /opt/tradingweb/.venv/bin/python manage.py ...` without sourcing `/etc/tradingweb/backend.env`, because that falls back to local defaults such as port `15432`.

- [ ] **Step 9: Add service deployment and verification commands**

Add to `docs\DIRECT_VPS_DEPLOY.md`:

```bash
ssh ubuntu@23.142.84.61
sudo bash -lc '
set -euo pipefail
install -d -o tradingweb -g www-data /var/lib/tradingweb/aiagents
cp /opt/tradingweb/deploy/direct/tradingweb-celery-ai.service /etc/systemd/system/tradingweb-celery-ai.service
systemctl daemon-reload
systemctl enable --now tradingweb-celery-ai.service
systemctl restart tradingweb-backend.service
systemctl status tradingweb-celery-ai.service --no-pager
systemctl status tradingweb-backend.service --no-pager
'
```

Expected: both services are active. Current VPS check on 2026-07-08 showed only `tradingweb-backend.service` installed.

- [ ] **Step 10: Add PostgreSQL schema verification commands**

Add to `docs\DIRECT_VPS_DEPLOY.md`:

```bash
ssh ubuntu@23.142.84.61
sudo -u postgres psql -d openclaw -AtF ',' -c "
select schemaname, tablename
from pg_tables
where schemaname = 'tradingweb_app'
  and tablename in (
    'accounts_user',
    'django_session',
    'ai_analysis_runs',
    'ai_model_profiles',
    'ai_model_entitlements',
    'ai_entitlement_audit_events'
  )
order by tablename;
"
sudo -u postgres psql -d openclaw -AtF ',' -c "
select n.nspname,
       pg_get_userbyid(n.nspowner) as owner,
       has_schema_privilege('tradingweb_writer', n.oid, 'USAGE') as usage,
       has_schema_privilege('tradingweb_writer', n.oid, 'CREATE') as create_priv
from pg_namespace n
where n.nspname = 'tradingweb_app';
"
```

Expected:

```text
tradingweb_app owns Django/AI app tables.
tradingweb_writer has USAGE and CREATE on tradingweb_app.
```

- [ ] **Step 11: Add API smoke tests through local backend port**

Add to `docs\DIRECT_VPS_DEPLOY.md`:

```bash
ssh ubuntu@23.142.84.61
curl -fsS http://127.0.0.1:8000/api/v1/core/health/
curl -fsS http://127.0.0.1:8000/api/v1/ai/capabilities/
```

Expected:

```text
health returns status=healthy.
AI capabilities returns guest low-tier/Standard profile without requiring login.
```

- [ ] **Step 12: Run final verification and commit**

Run locally:

```powershell
cd C:\Users\WE\Projects\TRADINGWEB
rg -n "redis-server|seed_ai_model_profiles|tradingweb-celery-ai|pre_auth_ai|AI_LLM_BACKEND_URL|deploy-vps" docs\DIRECT_VPS_DEPLOY.md scripts\deploy_direct.sh .github\workflows\deploy-vps.yml .env.vps.example
.\.venv\Scripts\python.exe backend\manage.py check
```

Expected: references exist and Django check passes.

Commit:

```powershell
git add scripts/deploy_direct.sh .github/workflows/deploy-vps.yml .env.vps.example docs/DIRECT_VPS_DEPLOY.md docs/LOCAL_DEV_RUNBOOK.md docs/superpowers/plans/2026-07-08-auth-ai-model-entitlements.md
git commit -m "docs: add VPS operations for AI model entitlements"
```

---

## Self-Review

- Spec coverage: login/register/profile are not rewritten, but existing gaps are addressed: persistent email verification, cache-backed temp tokens, admin field fix, protected account routes.
- Spec coverage: permission model supports guest low-tier, logged-in low-tier, and entitled premium-tier.
- Spec coverage: backend snapshots the exact selected model profile onto each run and runtime uses the snapshot.
- Spec coverage: quota limits cover daily, monthly, and concurrent AI usage by tenant/model tier before a paid LLM run is queued.
- Spec coverage: premium entitlement downgrade is explicit for unverified email, disabled profile, expired entitlement, or missing entitlement.
- Spec coverage: entitlement grants and admin changes are audit logged.
- Spec coverage: frontend displays current access and only offers allowed profiles returned by backend.
- Spec coverage: VPS PostgreSQL deployment covers backup, env sourcing, Redis, Celery service, seed order, schema verification, and workflow mismatch.
- No raw API keys are stored in the plan.
- No client-supplied raw model IDs are trusted.
- Tests cover guest, non-entitled user, entitled user, quota blocks, downgrade reasons, entitlement audit, `/me` shape, and runtime snapshot behavior.
