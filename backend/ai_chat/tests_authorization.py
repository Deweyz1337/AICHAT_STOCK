from __future__ import annotations

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from ai_chat.application.authorization import (
    authenticated_context,
    service_plan_for_user,
    worker_context_for_turn,
)
from ai_chat.models import ChatConversation, ChatTurn
from ai_chat.tasks import execute_chat_turn_task
from aiagents.models import AiModelEntitlement, AiModelProfile


@override_settings(
    AI_CHAT_V2_ENABLED=True,
    AI_CHAT_V2_ASYNC_EXECUTION=True,
    AI_CHAT_WORKER_ENABLED=True,
)
class ChatAuthorizationResolutionTests(TestCase):
    def _user(self, email: str = "chat-auth@example.com", **flags):
        User = get_user_model()
        return User.objects.create_user(
            email=email,
            username=email.split("@", 1)[0],
            password="safe-test-password",
            **flags,
        )

    def _premium_entitlement(self, user, *, requires_verified_email: bool = False):
        profile = AiModelProfile.objects.create(
            key=f"premium-{user.pk}",
            name="Premium test",
            tier=AiModelProfile.Tier.PREMIUM,
            quick_think_llm="test-quick",
            deep_think_llm="test-deep",
            requires_verified_email=requires_verified_email,
            is_active=True,
        )
        return AiModelEntitlement.objects.create(user=user, model_profile=profile)

    def test_authenticated_user_without_entitlement_is_free_and_user_scoped(self):
        user = self._user()

        self.assertEqual(service_plan_for_user(user), "free")
        context = authenticated_context(user, locale="vi")
        self.assertEqual(context.service_plan, "free")
        self.assertEqual(context.tenant_key, f"user:{user.pk}")
        self.assertEqual(context.principal_id, f"user:{user.pk}")

    def test_active_premium_entitlement_resolves_premium(self):
        user = self._user("premium-chat-auth@example.com")
        self._premium_entitlement(user)

        self.assertEqual(service_plan_for_user(user), "premium")

    def test_unverified_premium_entitlement_fails_closed_to_free(self):
        user = self._user("unverified-chat-auth@example.com")
        self._premium_entitlement(user, requires_verified_email=True)

        self.assertEqual(service_plan_for_user(user), "free")

    def test_only_superuser_is_internal_and_unknown_tier_is_not_privileged(self):
        staff = self._user("staff-chat-auth@example.com", is_staff=True)
        superuser = self._user(
            "superuser-chat-auth@example.com",
            is_staff=True,
            is_superuser=True,
        )
        self.assertEqual(service_plan_for_user(staff), "free")
        self.assertEqual(service_plan_for_user(superuser), "internal")

        user = self._user("unknown-tier-chat-auth@example.com")
        profile = AiModelProfile.objects.create(
            key=f"unknown-{user.pk}",
            name="Unknown test",
            tier="future-tier",
            quick_think_llm="test-quick",
            deep_think_llm="test-deep",
            is_active=True,
        )
        AiModelEntitlement.objects.create(user=user, model_profile=profile)
        self.assertEqual(service_plan_for_user(user), "free")

    def test_worker_re_resolves_plan_after_admission_instead_of_using_snapshot(self):
        user = self._user("downgrade-chat-auth@example.com")
        entitlement = self._premium_entitlement(user)
        conversation = ChatConversation.objects.create(
            tenant_key=f"user:{user.pk}",
            principal_id=f"user:{user.pk}",
            locale="vi",
        )
        turn = ChatTurn.objects.create(
            tenant_key=f"user:{user.pk}",
            principal_id=f"user:{user.pk}",
            conversation=conversation,
            idempotency_key="downgrade-before-worker",
            input_text="Giải thích BCTC FPT",
            capability="document_explanation",
            request_payload={
                "capability_id": "document_explanation",
                "service_plan": "premium",
                "locale": "vi",
                "ticker": "FPT",
            },
            status=ChatTurn.Status.QUEUED,
        )

        # Revoke after admission.  The persisted premium snapshot must not
        # survive this boundary.
        entitlement.is_active = False
        entitlement.save(update_fields=["is_active"])
        context = worker_context_for_turn(turn)

        self.assertEqual(context.service_plan, "free")
        self.assertEqual(context.tenant_key, f"user:{user.pk}")

        with override_settings(
            AI_CHAT_R2_DOCUMENT_ENABLED=True,
            AI_CHAT_R2_ALLOWED_PLANS=("premium", "enterprise", "internal"),
        ), patch("ai_chat.tasks.DjangoCacheAdmission") as admission_cls:
            admission_cls.return_value.acquire.return_value = "lease-token"
            result = execute_chat_turn_task.run(str(turn.id))

        turn.refresh_from_db()
        self.assertEqual(result["status"], ChatTurn.Status.FAILED)
        self.assertEqual(turn.error_code, "ENTITLEMENT_REQUIRED")


@override_settings(
    AI_CHAT_V2_ENABLED=True,
    AI_CHAT_R2_DOCUMENT_ENABLED=True,
    AI_CHAT_R2_ALLOWED_PLANS=("premium", "enterprise", "internal"),
    AI_CHAT_V2_ASYNC_EXECUTION=True,
)
class ChatAuthorizationApiTests(TestCase):
    def test_authenticated_low_user_cannot_open_r2(self):
        User = get_user_model()
        user = User.objects.create_user(
            email="low-chat-api@example.com",
            username="low-chat-api",
            password="safe-test-password",
        )
        self.client.force_login(user)

        response = self.client.post(
            "/api/v2/ai/chat/turns",
            {
                "text": "Giải thích báo cáo tài chính FPT",
                "ticker": "FPT",
                "capability_id": "document_explanation",
                "idempotency_key": "authenticated-low-r2",
            },
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "ENTITLEMENT_REQUIRED")

    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_authenticated_premium_user_is_admitted_and_user_scoped(self, enqueue):
        User = get_user_model()
        user = User.objects.create_user(
            email="premium-chat-api@example.com",
            username="premium-chat-api",
            password="safe-test-password",
        )
        profile = AiModelProfile.objects.create(
            key="premium-api-test",
            name="Premium API test",
            tier=AiModelProfile.Tier.PREMIUM,
            quick_think_llm="test-quick",
            deep_think_llm="test-deep",
            is_active=True,
        )
        AiModelEntitlement.objects.create(user=user, model_profile=profile)
        self.client.force_login(user)

        response = self.client.post(
            "/api/v2/ai/chat/turns",
            {
                "text": "Giải thích báo cáo tài chính FPT",
                "ticker": "FPT",
                "capability_id": "document_explanation",
                "idempotency_key": "authenticated-premium-r2",
            },
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 202)
        turn = ChatTurn.objects.get(id=response.json()["turn_id"])
        self.assertEqual(turn.tenant_key, f"user:{user.pk}")
        self.assertEqual(turn.principal_id, f"user:{user.pk}")
        self.assertEqual(turn.request_payload["service_plan"], "premium")
        enqueue.assert_called_once_with(str(turn.id))
