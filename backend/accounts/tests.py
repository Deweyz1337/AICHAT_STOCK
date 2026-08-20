from datetime import timedelta
from unittest.mock import patch

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

User = get_user_model()


class RegisterTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = '/api/v1/auth/register/'

    def test_register_success(self):
        data = {'email': 'test@example.com', 'username': 'testuser', 'password': 'StrongPass123!', 'password_confirm': 'StrongPass123!'}
        res = self.client.post(self.url, data, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(User.objects.filter(email='test@example.com').exists())

    def test_register_duplicate_email(self):
        User.objects.create_user(email='dup@example.com', username='dup', password='StrongPass123!')
        data = {'email': 'dup@example.com', 'username': 'dup2', 'password': 'StrongPass123!', 'password_confirm': 'StrongPass123!'}
        res = self.client.post(self.url, data, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_weak_password(self):
        data = {'email': 'weak@example.com', 'username': 'weakuser', 'password': '123', 'password_confirm': '123'}
        res = self.client.post(self.url, data, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_password_mismatch(self):
        data = {'email': 'mm@example.com', 'username': 'mmuser', 'password': 'StrongPass123!', 'password_confirm': 'Different123!'}
        res = self.client.post(self.url, data, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


class LoginTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = '/api/v1/auth/login/'
        self.user = User.objects.create_user(email='login@example.com', username='loginuser', password='StrongPass123!')

    def test_login_success(self):
        res = self.client.post(self.url, {'login': 'login@example.com', 'password': 'StrongPass123!'}, format='json')
        if res.status_code == 301:
            print("REDIRECT TO:", res.get('Location', 'None'))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('access', res.data)
        self.assertIn('user', res.data)
        self.assertIn('refresh_token', res.cookies)

    def test_login_wrong_password(self):
        res = self.client.post(self.url, {'login': 'login@example.com', 'password': 'WrongPass!'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_remember_me(self):
        res = self.client.post(self.url, {'login': 'login@example.com', 'password': 'StrongPass123!', 'remember_me': True}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        cookie = res.cookies.get('refresh_token')
        self.assertIsNotNone(cookie)
        self.assertEqual(cookie['max-age'], 30 * 24 * 3600)


class RefreshTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(email='ref@example.com', username='refuser', password='StrongPass123!')

    def test_refresh_success(self):
        login_res = self.client.post('/api/v1/auth/login/', {'login': 'ref@example.com', 'password': 'StrongPass123!'}, format='json')
        self.client.cookies = login_res.cookies
        res = self.client.post('/api/v1/auth/refresh/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('access', res.data)

    def test_refresh_no_token(self):
        res = self.client.post('/api/v1/auth/refresh/')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


class LogoutTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(email='out@example.com', username='outuser', password='StrongPass123!')

    def test_logout_success(self):
        login_res = self.client.post('/api/v1/auth/login/', {'login': 'out@example.com', 'password': 'StrongPass123!'}, format='json')
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_res.data['access']}")
        self.client.cookies = login_res.cookies
        res = self.client.post('/api/v1/auth/logout/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)


class MeTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(email='me@example.com', username='meuser', password='StrongPass123!')
        login_res = self.client.post('/api/v1/auth/login/', {'login': 'me@example.com', 'password': 'StrongPass123!'}, format='json')
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_res.data['access']}")

    def test_me_get(self):
        res = self.client.get('/api/v1/auth/me/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['email'], 'me@example.com')
        self.assertIsNone(res.data['admin_url'])

    def test_me_get_staff_has_admin_url(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        res = self.client.get('/api/v1/auth/me/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(str(res.data['admin_url']).startswith('/api/v1/'))

    def test_me_patch(self):
        res = self.client.patch('/api/v1/auth/me/', {'preferred_language': 'en'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['preferred_language'], 'en')

    def test_me_no_auth(self):
        client = APIClient()
        res = client.get('/api/v1/auth/me/')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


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


def _admin_request(factory, user, method="post", path="/"):
    request = factory.post(path) if method == "post" else factory.get(path)
    request.user = user
    # MessagesMiddleware is required for ModelAdmin.message_user
    setattr(request, "session", "session")
    messages = FallbackStorage(request)
    setattr(request, "_messages", messages)
    return request


def _message_texts(request):
    return [str(m.message) for m in request._messages]


class UserAdminActionsTests(TestCase):
    def setUp(self):
        from accounts.admin import UserAdmin
        from aiagents.models import AiModelProfile

        self.factory = RequestFactory()
        self.site = AdminSite()
        self.admin = UserAdmin(User, self.site)
        self.staff = User.objects.create_superuser(
            email="staff@example.com",
            username="staffadmin",
            password="StrongPass123!",
        )
        self.target = User.objects.create_user(
            email="target@example.com",
            username="targetuser",
            password="StrongPass123!",
        )
        self.premium_profile = AiModelProfile.objects.create(
            key="premium-test",
            name="Premium Test",
            tier="premium",
            quick_think_llm="gpt-test",
            deep_think_llm="gpt-test",
            is_active=True,
            priority=10,
        )
        self.low_profile = AiModelProfile.objects.create(
            key="low-test",
            name="Low Test",
            tier="low",
            quick_think_llm="gpt-test",
            deep_think_llm="gpt-test",
            is_active=True,
            is_default=True,
            priority=0,
        )

    def test_mark_email_verified(self):
        self.assertIsNone(self.target.email_verified_at)
        request = _admin_request(self.factory, self.staff)
        self.admin.mark_email_verified(request, User.objects.filter(pk=self.target.pk))
        self.target.refresh_from_db()
        self.assertIsNotNone(self.target.email_verified_at)

    def test_mark_email_verified_noop_when_already_set(self):
        prior = timezone.now() - timedelta(days=3)
        self.target.email_verified_at = prior
        self.target.save(update_fields=["email_verified_at"])
        request = _admin_request(self.factory, self.staff)
        self.admin.mark_email_verified(request, User.objects.filter(pk=self.target.pk))
        self.target.refresh_from_db()
        self.assertEqual(self.target.email_verified_at, prior)

    def test_grant_and_revoke_premium_with_audit(self):
        from aiagents.models import AiEntitlementAuditEvent, AiModelEntitlement

        request = _admin_request(self.factory, self.staff)
        qs = User.objects.filter(pk=self.target.pk)

        self.admin.grant_premium_30_days(request, qs)

        ent = AiModelEntitlement.objects.get(user=self.target, model_profile=self.premium_profile)
        self.assertTrue(ent.is_active)
        self.assertEqual(ent.granted_by_id, self.staff.pk)
        self.assertIsNotNone(ent.expires_at)
        self.assertGreater(ent.expires_at, timezone.now() + timedelta(days=29))
        self.assertTrue(
            AiEntitlementAuditEvent.objects.filter(
                entitlement=ent,
                event_type=AiEntitlementAuditEvent.EventType.GRANTED,
                actor=self.staff,
            ).exists()
        )
        self.assertEqual(self.admin.ai_tier(self.target), "premium")

        self.admin.revoke_premium(request, qs)
        ent.refresh_from_db()
        self.assertFalse(ent.is_active)
        self.assertTrue(
            AiEntitlementAuditEvent.objects.filter(
                entitlement=ent,
                event_type=AiEntitlementAuditEvent.EventType.REVOKED,
                actor=self.staff,
            ).exists()
        )
        # No entitlement row → product still falls back to default low.
        self.assertEqual(self.admin.ai_tier(self.target), "none (default low)")

    def test_grant_premium_without_profile_errors(self):
        from aiagents.models import AiModelEntitlement, AiModelProfile
        from django.contrib import messages as dj_messages

        AiModelProfile.objects.filter(tier="premium").delete()
        request = _admin_request(self.factory, self.staff)
        self.admin.grant_premium_30_days(request, User.objects.filter(pk=self.target.pk))
        self.assertEqual(AiModelEntitlement.objects.filter(user=self.target).count(), 0)
        levels = [m.level for m in request._messages]
        self.assertIn(dj_messages.ERROR, levels)

    def test_regrant_premium_writes_updated_audit(self):
        from aiagents.models import AiEntitlementAuditEvent, AiModelEntitlement

        request = _admin_request(self.factory, self.staff)
        qs = User.objects.filter(pk=self.target.pk)
        self.admin.grant_premium_30_days(request, qs)
        ent = AiModelEntitlement.objects.get(user=self.target, model_profile=self.premium_profile)
        self.admin.grant_premium_30_days(request, qs)
        self.assertTrue(
            AiEntitlementAuditEvent.objects.filter(
                entitlement=ent,
                event_type=AiEntitlementAuditEvent.EventType.UPDATED,
                actor=self.staff,
            ).exists()
        )
        # Single active row for resolved profile after re-grant
        self.assertEqual(
            AiModelEntitlement.objects.filter(
                user=self.target, model_profile=self.premium_profile, is_active=True
            ).count(),
            1,
        )

    def test_grant_deactivates_other_active_premium(self):
        from aiagents.models import AiEntitlementAuditEvent, AiModelEntitlement, AiModelProfile

        other = AiModelProfile.objects.create(
            key="premium-other",
            name="Premium Other",
            tier="premium",
            quick_think_llm="gpt-test",
            deep_think_llm="gpt-test",
            is_active=True,
            priority=1,
        )
        prior = AiModelEntitlement.objects.create(
            user=self.target,
            model_profile=other,
            is_active=True,
            granted_by=self.staff,
        )
        request = _admin_request(self.factory, self.staff)
        self.admin.grant_premium_30_days(request, User.objects.filter(pk=self.target.pk))
        prior.refresh_from_db()
        self.assertFalse(prior.is_active)
        self.assertTrue(
            AiEntitlementAuditEvent.objects.filter(
                entitlement=prior,
                event_type=AiEntitlementAuditEvent.EventType.REVOKED,
            ).exists()
        )
        self.assertTrue(
            AiModelEntitlement.objects.filter(
                user=self.target,
                model_profile=self.premium_profile,
                is_active=True,
            ).exists()
        )

    def test_premium_active_filter_yes_no(self):
        from accounts.admin import PremiumActiveFilter
        from aiagents.models import AiModelEntitlement

        now = timezone.now()
        active_user = self.target
        AiModelEntitlement.objects.create(
            user=active_user,
            model_profile=self.premium_profile,
            is_active=True,
            starts_at=now - timedelta(hours=1),
            expires_at=now + timedelta(days=10),
        )
        expired_user = User.objects.create_user(
            email="expired-prem@example.com",
            username="expiredprem",
            password="StrongPass123!",
        )
        AiModelEntitlement.objects.create(
            user=expired_user,
            model_profile=self.premium_profile,
            is_active=True,
            starts_at=now - timedelta(days=40),
            expires_at=now - timedelta(days=1),
        )
        inactive_user = User.objects.create_user(
            email="inactive-prem@example.com",
            username="inactiveprem",
            password="StrongPass123!",
        )
        AiModelEntitlement.objects.create(
            user=inactive_user,
            model_profile=self.premium_profile,
            is_active=False,
            starts_at=now - timedelta(hours=1),
            expires_at=now + timedelta(days=10),
        )

        # Django 6 SimpleListFilter expects multi-value params (list), takes [-1].
        filt = PremiumActiveFilter(None, {"premium_active": ["yes"]}, User, self.admin)
        yes_ids = set(filt.queryset(None, User.objects.all()).values_list("pk", flat=True))
        self.assertIn(active_user.pk, yes_ids)
        self.assertNotIn(expired_user.pk, yes_ids)
        self.assertNotIn(inactive_user.pk, yes_ids)

        filt_no = PremiumActiveFilter(None, {"premium_active": ["no"]}, User, self.admin)
        no_ids = set(filt_no.queryset(None, User.objects.all()).values_list("pk", flat=True))
        self.assertNotIn(active_user.pk, no_ids)
        self.assertIn(expired_user.pk, no_ids)
        self.assertIn(inactive_user.pk, no_ids)

    def test_ai_tier_uses_prefetched_entitlements(self):
        from aiagents.models import AiModelEntitlement

        AiModelEntitlement.objects.create(
            user=self.target,
            model_profile=self.premium_profile,
            is_active=True,
            starts_at=timezone.now() - timedelta(hours=1),
            expires_at=timezone.now() + timedelta(days=5),
        )
        user = (
            User.objects.filter(pk=self.target.pk)
            .prefetch_related("ai_model_entitlements__model_profile")
            .get()
        )
        with self.assertNumQueries(0):
            # Prefetched path should not hit the DB again for entitlement resolution.
            tier = self.admin.ai_tier(user)
        self.assertEqual(tier, "premium")

    def test_ai_tier_prefetch_matches_get_current_entitlement_null_expires_first(self):
        """
        Permanent low (expires_at NULL) must beat expiring higher-priority premium,
        matching get_current_entitlement staged selection — with and without prefetch.
        """
        from aiagents.entitlements import get_current_entitlement
        from aiagents.models import AiModelEntitlement

        now = timezone.now()
        AiModelEntitlement.objects.create(
            user=self.target,
            model_profile=self.low_profile,
            is_active=True,
            starts_at=now - timedelta(days=30),
            expires_at=None,
        )
        AiModelEntitlement.objects.create(
            user=self.target,
            model_profile=self.premium_profile,
            is_active=True,
            starts_at=now - timedelta(hours=1),
            expires_at=now + timedelta(days=30),
        )

        product = get_current_entitlement(self.target)
        self.assertIsNotNone(product)
        self.assertEqual(product.model_profile.tier, "low")

        plain_tier = self.admin.ai_tier(self.target)
        prefetched = (
            User.objects.filter(pk=self.target.pk)
            .prefetch_related("ai_model_entitlements__model_profile")
            .get()
        )
        prefetch_tier = self.admin.ai_tier(prefetched)
        self.assertEqual(plain_tier, product.model_profile.tier)
        self.assertEqual(prefetch_tier, product.model_profile.tier)
        self.assertEqual(prefetch_tier, "low")

    def test_ai_tier_prefetch_premium_inactive_profile_fallback(self):
        """Stage 3–4: active premium entitlement still wins if profile is_active=False."""
        from aiagents.entitlements import get_current_entitlement
        from aiagents.models import AiModelEntitlement

        self.premium_profile.is_active = False
        self.premium_profile.save(update_fields=["is_active"])
        now = timezone.now()
        AiModelEntitlement.objects.create(
            user=self.target,
            model_profile=self.premium_profile,
            is_active=True,
            starts_at=now - timedelta(hours=1),
            expires_at=None,
        )
        product = get_current_entitlement(self.target)
        self.assertIsNotNone(product)
        self.assertEqual(product.model_profile.tier, "premium")

        prefetched = (
            User.objects.filter(pk=self.target.pk)
            .prefetch_related("ai_model_entitlements__model_profile")
            .get()
        )
        self.assertEqual(self.admin.ai_tier(prefetched), "premium")
        self.assertEqual(self.admin.ai_tier(self.target), "premium")

    def test_entitlement_admin_cannot_hard_delete(self):
        from aiagents.admin import AiModelEntitlementAdmin
        from aiagents.models import AiModelEntitlement

        site = AdminSite()
        admin_obj = AiModelEntitlementAdmin(AiModelEntitlement, site)
        request = _admin_request(self.factory, self.staff, method="get")
        self.assertFalse(admin_obj.has_delete_permission(request))
        ent = AiModelEntitlement.objects.create(
            user=self.target,
            model_profile=self.premium_profile,
            is_active=True,
        )
        self.assertFalse(admin_obj.has_delete_permission(request, ent))

    def test_enable_disable_accounts(self):
        self.target.is_active = True
        self.target.save(update_fields=["is_active"])
        request = _admin_request(self.factory, self.staff)
        qs = User.objects.filter(pk=self.target.pk)

        self.admin.disable_accounts(request, qs)
        self.target.refresh_from_db()
        self.assertFalse(self.target.is_active)

        self.admin.enable_accounts(request, qs)
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_active)

    def test_disable_skips_self(self):
        request = _admin_request(self.factory, self.staff)
        self.admin.disable_accounts(request, User.objects.filter(pk=self.staff.pk))
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_disable_multi_select_skips_self_disables_others(self):
        other = User.objects.create_user(
            email="other-disable@example.com",
            username="otherdisable",
            password="StrongPass123!",
        )
        request = _admin_request(self.factory, self.staff)
        qs = User.objects.filter(pk__in=[self.staff.pk, other.pk, self.target.pk])
        self.admin.disable_accounts(request, qs)
        self.staff.refresh_from_db()
        other.refresh_from_db()
        self.target.refresh_from_db()
        self.assertTrue(self.staff.is_active)
        self.assertFalse(other.is_active)
        self.assertFalse(self.target.is_active)
        self.assertTrue(any("skipped your own account" in t for t in _message_texts(request)))

    def test_entitlement_inline_cannot_hard_delete(self):
        from accounts.admin import AiModelEntitlementInline

        inline = AiModelEntitlementInline(User, self.site)
        self.assertFalse(inline.can_delete)


class OTPCodeAdminTests(TestCase):
    def setUp(self):
        from accounts.admin import OTPCodeAdmin
        from accounts.models import OTPCode

        self.site = AdminSite()
        self.admin = OTPCodeAdmin(OTPCode, self.site)
        self.user = User.objects.create_user(
            email="otp-admin@example.com",
            username="otpadminuser",
            password="StrongPass123!",
        )
        self.otp = OTPCode.objects.create(
            user=self.user,
            code="123456",
            purpose="email_verify",
            expires_at=timezone.now() + timedelta(minutes=10),
        )

    def test_masked_code_hides_secret(self):
        masked = self.admin.masked_code(self.otp)
        self.assertEqual(masked, "******")
        self.assertNotIn("123456", masked)
        self.assertNotIn("12", masked)
        self.assertNotEqual(masked, self.otp.code)

    def test_str_does_not_leak_raw_code(self):
        text = str(self.otp)
        self.assertNotIn("123456", text)
        self.assertIn("email_verify", text)
        self.assertIn(self.user.email, text)

    def test_no_add_or_delete_permission(self):
        staff = User.objects.create_superuser(
            email="otp-staff@example.com",
            username="otpstaff",
            password="StrongPass123!",
        )
        factory = RequestFactory()
        request = factory.get("/")
        request.user = staff
        self.assertFalse(self.admin.has_add_permission(request))
        self.assertFalse(self.admin.has_delete_permission(request, self.otp))

    def test_has_change_permission_respects_model_perms(self):
        factory = RequestFactory()
        # Staff without OTP change permission
        limited = User.objects.create_user(
            email="limited@example.com",
            username="limitedstaff",
            password="StrongPass123!",
            is_staff=True,
        )
        request = factory.get("/")
        request.user = limited
        self.assertFalse(self.admin.has_change_permission(request))
        self.assertFalse(self.admin.has_change_permission(request, self.otp))

        # Superuser has change perm via default
        superuser = User.objects.create_superuser(
            email="otp-su@example.com",
            username="otpsu",
            password="StrongPass123!",
        )
        request.user = superuser
        self.assertTrue(self.admin.has_change_permission(request))

    def test_raw_code_not_in_admin_fields(self):
        self.assertNotIn("code", self.admin.fields)
        self.assertIn("masked_code", self.admin.fields)

    def test_otp_expired_filter(self):
        from accounts.admin import OTPExpiredFilter
        from accounts.models import OTPCode

        expired = OTPCode.objects.create(
            user=self.user,
            code="654321",
            purpose="login_verify",
            expires_at=timezone.now() - timedelta(minutes=5),
        )
        # Django 6 SimpleListFilter expects multi-value params (list), takes [-1].
        filt = OTPExpiredFilter(None, {"otp_expired": ["yes"]}, OTPCode, self.admin)
        ids = set(filt.queryset(None, OTPCode.objects.all()).values_list("pk", flat=True))
        self.assertIn(expired.pk, ids)
        self.assertNotIn(self.otp.pk, ids)

        filt_no = OTPExpiredFilter(None, {"otp_expired": ["no"]}, OTPCode, self.admin)
        live = set(filt_no.queryset(None, OTPCode.objects.all()).values_list("pk", flat=True))
        self.assertIn(self.otp.pk, live)
        self.assertNotIn(expired.pk, live)

    def test_otp_expired_filter_matches_is_expired_boundary(self):
        """At expires_at == now, is_expired() is False; filter must agree."""
        from accounts.admin import OTPExpiredFilter
        from accounts.models import OTPCode
        from unittest.mock import patch

        boundary = timezone.now()
        otp = OTPCode.objects.create(
            user=self.user,
            code="111222",
            purpose="password_reset",
            expires_at=boundary,
        )
        with patch("accounts.models.timezone.now", return_value=boundary):
            self.assertFalse(otp.is_expired())
        # Filter uses same now; patch queryset path by filtering with fixed now via mock on filter method
        with patch("accounts.admin.timezone.now", return_value=boundary):
            filt_yes = OTPExpiredFilter(None, {"otp_expired": ["yes"]}, OTPCode, self.admin)
            yes_ids = set(
                filt_yes.queryset(None, OTPCode.objects.all()).values_list("pk", flat=True)
            )
            filt_no = OTPExpiredFilter(None, {"otp_expired": ["no"]}, OTPCode, self.admin)
            no_ids = set(
                filt_no.queryset(None, OTPCode.objects.all()).values_list("pk", flat=True)
            )
        self.assertNotIn(otp.pk, yes_ids)
        self.assertIn(otp.pk, no_ids)


class PolicyCacheInvalidationAdminTests(TestCase):
    def test_invalidate_policy_cache_clears_locmem(self):
        from django.core.cache import cache
        from policies.admin import invalidate_policy_cache

        cache.set("keep_me_maybe", "x", 60)
        # Simulate a cache_page-shaped key fragment used by invalidation patterns.
        cache.set(
            "views.decorators.cache.cache_page.policies.GET.abc.def",
            b"stale",
            60,
        )
        how, level = invalidate_policy_cache()
        # LocMem has no delete_pattern → full clear
        self.assertIn("cache.clear", how)
        self.assertEqual(level, "success")
        self.assertIsNone(cache.get("keep_me_maybe"))
        self.assertIsNone(
            cache.get("views.decorators.cache.cache_page.policies.GET.abc.def")
        )

    def test_invalidate_policy_cache_delete_pattern_success(self):
        from django.core.cache import cache
        from policies.admin import invalidate_policy_cache

        class _PatternCache:
            def __init__(self):
                self.patterns = []

            def delete_pattern(self, pattern):
                self.patterns.append(pattern)
                return 2

        fake = _PatternCache()
        with patch("policies.admin.cache", fake):
            how, level = invalidate_policy_cache()
        self.assertEqual(level, "success")
        self.assertIn("pattern-delete", how)
        self.assertIn("~8 key", how)  # 4 prefixes×kinds × 2 deletes
        kinds = {p for p in fake.patterns}
        self.assertTrue(any("cache_page.policies" in p for p in kinds))
        self.assertTrue(any("cache_header.policy_categories" in p for p in kinds))

    def test_invalidate_policy_cache_delete_pattern_soft_fail_warns(self):
        from policies.admin import invalidate_policy_cache

        class _FailingCache:
            def delete_pattern(self, pattern):
                return None  # django-redis IGNORE_EXCEPTIONS soft failure

        with patch("policies.admin.cache", _FailingCache()):
            how, level = invalidate_policy_cache()
        self.assertEqual(level, "warning")
        self.assertIn("partial failure", how)

    def test_policy_admin_save_invalidates(self):
        from django.core.cache import cache
        from policies.admin import PolicyAdmin
        from policies.models import Policy, PolicyCategory

        cat = PolicyCategory.objects.create(
            code="tax",
            label={"vi": "Thuế", "en": "Tax"},
            color="#000",
            text_color="#fff",
            sort_order=1,
        )
        cache.set("marker", "1", 60)
        factory = RequestFactory()
        staff = User.objects.create_superuser(
            email="pol-staff@example.com",
            username="polstaff",
            password="StrongPass123!",
        )
        request = _admin_request(factory, staff)
        admin_obj = PolicyAdmin(Policy, AdminSite())
        policy = Policy(
            id="p-test-1",
            legal_ref="TEST/1",
            category=cat,
            effective_date=timezone.now().date(),
            source_url="https://example.com",
            title={"vi": "T", "en": "T"},
            one_liner={"vi": "o", "en": "o"},
            context={"vi": "c", "en": "c"},
            key_provisions={"vi": "k", "en": "k"},
            impact={"vi": "i", "en": "i"},
            conclusion={"vi": "x", "en": "x"},
        )

        class _Form:
            changed_data = []

        admin_obj.save_model(request, policy, _Form(), change=False)
        self.assertTrue(Policy.objects.filter(pk="p-test-1").exists())
        self.assertIsNone(cache.get("marker"))

    def test_clear_policy_cache_action_message_ignores_selection(self):
        from policies.admin import PolicyAdmin
        from policies.models import Policy, PolicyCategory

        cat = PolicyCategory.objects.create(
            code="tax2",
            label={"vi": "T", "en": "T"},
            color="#000",
            text_color="#fff",
            sort_order=2,
        )
        pol = Policy.objects.create(
            id="p-test-2",
            legal_ref="TEST/2",
            category=cat,
            effective_date=timezone.now().date(),
            source_url="https://example.com",
            title={"vi": "T", "en": "T"},
            one_liner={"vi": "o", "en": "o"},
            context={"vi": "c", "en": "c"},
            key_provisions={"vi": "k", "en": "k"},
            impact={"vi": "i", "en": "i"},
            conclusion={"vi": "x", "en": "x"},
        )
        staff = User.objects.create_superuser(
            email="pol-staff2@example.com",
            username="polstaff2",
            password="StrongPass123!",
        )
        request = _admin_request(RequestFactory(), staff)
        admin_obj = PolicyAdmin(Policy, AdminSite())
        admin_obj.clear_policy_cache(request, Policy.objects.filter(pk=pol.pk))
        texts = _message_texts(request)
        self.assertTrue(any("selection is ignored" in t for t in texts))


class AnalysisRunCancelAdminTests(TestCase):
    def setUp(self):
        from aiagents.admin import AnalysisRunAdmin
        from aiagents.models import AnalysisRun

        self.factory = RequestFactory()
        self.site = AdminSite()
        self.admin = AnalysisRunAdmin(AnalysisRun, self.site)
        self.superuser = User.objects.create_superuser(
            email="run-su@example.com",
            username="runsu",
            password="StrongPass123!",
        )
        self.staff = User.objects.create_user(
            email="run-staff@example.com",
            username="runstaff",
            password="StrongPass123!",
            is_staff=True,
        )
        self.stuck = AnalysisRun.objects.create(
            tenant_key="t1",
            ticker="AAA",
            market="VN",
            analysis_date=timezone.now().date(),
            status=AnalysisRun.Status.RUNNING,
            task_id="celery-task-abc",
            disclaimer_version="v1",
        )
        self.done = AnalysisRun.objects.create(
            tenant_key="t1",
            ticker="BBB",
            market="VN",
            analysis_date=timezone.now().date(),
            status=AnalysisRun.Status.COMPLETED,
            disclaimer_version="v1",
        )

    def test_cancel_stuck_runs_superuser(self):
        from aiagents.models import AnalysisRun

        request = _admin_request(self.factory, self.superuser)
        qs = AnalysisRun.objects.filter(pk__in=[self.stuck.pk, self.done.pk])
        self.admin.cancel_stuck_runs(request, qs)
        self.stuck.refresh_from_db()
        self.done.refresh_from_db()
        self.assertEqual(self.stuck.status, AnalysisRun.Status.CANCELLED)
        self.assertIn("admin_cancelled", self.stuck.error_code)
        self.assertIn("soft-cancel", self.stuck.error_message.lower())
        self.assertEqual(self.done.status, AnalysisRun.Status.COMPLETED)

    def test_cancel_stuck_runs_non_superuser_denied(self):
        from aiagents.models import AnalysisRun

        request = _admin_request(self.factory, self.staff)
        qs = AnalysisRun.objects.filter(pk=self.stuck.pk)
        self.admin.cancel_stuck_runs(request, qs)
        self.stuck.refresh_from_db()
        self.assertEqual(self.stuck.status, AnalysisRun.Status.RUNNING)
        self.assertTrue(
            any("Only superusers" in t for t in _message_texts(request))
        )

    def test_cancel_action_hidden_for_non_superuser(self):
        request = _admin_request(self.factory, self.staff, method="get")
        actions = self.admin.get_actions(request)
        self.assertNotIn("cancel_stuck_runs", actions)
        request_su = _admin_request(self.factory, self.superuser, method="get")
        actions_su = self.admin.get_actions(request_su)
        self.assertIn("cancel_stuck_runs", actions_su)

    def test_status_and_snapshots_are_readonly(self):
        request = _admin_request(self.factory, self.staff, method="get")
        ro = self.admin.get_readonly_fields(request, self.stuck)
        self.assertIn("status", ro)
        self.assertIn("config_snapshot_preview", ro)
        self.assertIn("data_sources_preview", ro)
        self.assertIn("market_rules_snapshot_preview", ro)
        # Full JSON field names must not be form-editable.
        fields = self.admin.get_fields(request, self.stuck)
        self.assertNotIn("config_snapshot", fields)
        self.assertNotIn("data_sources", fields)
        self.assertNotIn("market_rules_snapshot", fields)

    def test_cancel_always_sets_admin_cancelled_code(self):
        from aiagents.models import AnalysisRun

        self.stuck.error_code = "prior_worker_error"
        self.stuck.error_message = "worker said oops"
        self.stuck.save(update_fields=["error_code", "error_message"])
        request = _admin_request(self.factory, self.superuser)
        self.admin.cancel_stuck_runs(request, AnalysisRun.objects.filter(pk=self.stuck.pk))
        self.stuck.refresh_from_db()
        self.assertEqual(self.stuck.error_code, "admin_cancelled")
        self.assertIn("worker said oops", self.stuck.error_message)


class UserAdminPrivilegeLockdownTests(TestCase):
    def setUp(self):
        from accounts.admin import UserAdmin

        self.factory = RequestFactory()
        self.admin = UserAdmin(User, AdminSite())
        self.superuser = User.objects.create_superuser(
            email="priv-su@example.com",
            username="privsu",
            password="StrongPass123!",
        )
        self.support = User.objects.create_user(
            email="priv-support@example.com",
            username="privsupport",
            password="StrongPass123!",
            is_staff=True,
        )
        self.target = User.objects.create_user(
            email="priv-target@example.com",
            username="privtarget",
            password="StrongPass123!",
        )

    def test_non_superuser_privilege_fields_readonly(self):
        request = _admin_request(self.factory, self.support, method="get")
        ro = self.admin.get_readonly_fields(request, self.target)
        for name in ("is_superuser", "is_staff", "groups", "user_permissions"):
            self.assertIn(name, ro)
        request_su = _admin_request(self.factory, self.superuser, method="get")
        ro_su = self.admin.get_readonly_fields(request_su, self.target)
        self.assertNotIn("is_superuser", ro_su)

    def test_non_superuser_cannot_escalate_via_save_model(self):
        request = _admin_request(self.factory, self.support)
        self.target.is_superuser = True
        self.target.is_staff = True

        class _Form:
            changed_data = ["is_superuser", "is_staff"]

        self.admin.save_model(request, self.target, _Form(), change=True)
        self.target.refresh_from_db()
        self.assertFalse(self.target.is_superuser)
        self.assertFalse(self.target.is_staff)


class UserAdminCsvExportTests(TestCase):
    def setUp(self):
        from accounts.admin import UserAdmin

        self.factory = RequestFactory()
        self.admin = UserAdmin(User, AdminSite())
        self.staff = User.objects.create_superuser(
            email="csv-staff@example.com",
            username="csvstaff",
            password="StrongPass123!",
        )
        self.target = User.objects.create_user(
            email="csv-target@example.com",
            username="csvtarget",
            password="StrongPass123!",
        )

    def test_export_users_csv(self):
        request = _admin_request(self.factory, self.staff)
        response = self.admin.export_users_csv(
            request, User.objects.filter(pk=self.target.pk)
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        body = response.content.decode("utf-8")
        self.assertIn("csv-target@example.com", body)
        self.assertIn("ai_tier", body)
        # No password column or hash material.
        self.assertNotIn("password", body.lower())
        self.assertNotIn("pbkdf2", body.lower())
        self.assertNotIn(self.target.password, body)


class OpsAdminPanelTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            email="ops-staff@example.com",
            username="opsstaff",
            password="StrongPass123!",
            is_staff=True,
        )
        self.superuser = User.objects.create_superuser(
            email="ops-su@example.com",
            username="opssu",
            password="StrongPass123!",
        )
        self.client = APIClient()

    def test_get_ops_metrics_smoke(self):
        from core.admin_ops import get_feature_flags, get_ops_metrics, ping_redis

        metrics = get_ops_metrics()
        self.assertIn("new_users_7d", metrics)
        self.assertIn("premium_active", metrics)
        self.assertIn("failed_runs_24h", metrics)
        flags = dict(get_feature_flags())
        self.assertIn("AI_CHAT_V2_ENABLED", flags)
        self.assertIn("DEBUG", flags)
        self.assertNotIn("ADMIN_PATH", flags)
        self.assertNotIn("ADMIN_SLUG", flags)
        flags_su = dict(get_feature_flags(include_admin_path=True))
        self.assertIn("ADMIN_PATH", flags_su)
        redis = ping_redis()
        self.assertIn("ok", redis)

    def test_premium_active_counts_distinct_users(self):
        from aiagents.models import AiModelEntitlement, AiModelProfile
        from core.admin_ops import get_ops_metrics

        profile = AiModelProfile.objects.create(
            key="prem-ops",
            name="Prem Ops",
            tier="premium",
            quick_think_llm="x",
            deep_think_llm="x",
            is_active=True,
            priority=10,
        )
        user = User.objects.create_user(
            email="prem-count@example.com",
            username="premcount",
            password="StrongPass123!",
        )
        now = timezone.now()
        for _ in range(2):
            AiModelEntitlement.objects.create(
                user=user,
                model_profile=profile,
                is_active=True,
                starts_at=now,
                expires_at=None,
            )
        metrics = get_ops_metrics()
        self.assertEqual(metrics["premium_active"], 1)

    def test_ops_health_view_staff(self):
        from django.test import Client

        client = Client()
        client.force_login(self.staff)
        # ADMIN_PATH default api/v1/admin/
        res = client.get("/api/v1/admin/ops/health/")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "AI_CHAT_V2_ENABLED")
        self.assertContains(res, "Ops health")
        # Non-superuser should not see ADMIN_SLUG on flags panel.
        self.assertNotContains(res, "ADMIN_SLUG")

    def test_clear_cache_superuser(self):
        from django.core.cache import cache
        from django.test import Client

        cache.set("ops_clear_marker", "1", 60)
        client = Client()
        client.force_login(self.superuser)
        res = client.post("/api/v1/admin/ops/clear-cache/")
        self.assertIn(res.status_code, (302, 200))
        self.assertIsNone(cache.get("ops_clear_marker"))

    def test_clear_cache_denied_for_staff_when_debug_false(self):
        from django.core.cache import cache
        from django.test import Client, override_settings

        cache.set("ops_clear_deny_marker", "1", 60)
        client = Client()
        client.force_login(self.staff)
        with override_settings(DEBUG=False):
            res = client.post("/api/v1/admin/ops/clear-cache/")
        self.assertIn(res.status_code, (302, 200, 403))
        self.assertEqual(cache.get("ops_clear_deny_marker"), "1")
