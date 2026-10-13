"""Offline checks for the default-off Chat/source workspace bridge."""

import json
from datetime import date
from types import SimpleNamespace
from unittest import SkipTest
from unittest.mock import patch
from uuid import uuid4

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import Resolver404, resolve, reverse

if not apps.is_installed("ai_chat.research_store") or not apps.is_installed("ai_chat"):
    raise SkipTest("Chat/research integration tests require config.settings_chat_research_test")

from rest_framework_simplejwt.tokens import AccessToken

from ai_chat.research_chat_integration import (
    research_chat_urlpatterns,
    research_chat_workspace_enabled,
)
from ai_chat import research_chat_integration
from ai_chat.research_store.models import (
    ChatResearchRun,
    PublishedResearchArtifact,
    ResearchEvent,
    ResearchOutbox,
    ResearchOwner,
    ResearchPreparation,
    ResearchReservation,
    ResearchSettlement,
    ResearchStepAttempt,
)
from ai_chat.tests_research_live import source_fixture


SCOPE = {
    "entity_ids": ["SSI"],
    "period_start": "2025-01-01",
    "period_end": "2025-12-31",
}


class _ConfiguredNoopRouter:
    def db_for_read(self, model, **hints):
        return None

    def db_for_write(self, model, **hints):
        return None

    def allow_relation(self, obj1, obj2, **hints):
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        return None


class WorkspaceGateTests(SimpleTestCase):
    def test_only_exact_shared_source_profile_flags_enable_the_bridge(self):
        self.assertTrue(research_chat_workspace_enabled())
        rejected = (
            {"AI_CHAT_RESEARCH_SOURCE_WORKSPACE_ENABLED": 1},
            {"AI_CHAT_RESEARCH_SHARED_AUTH_STATE": False},
            {"RESEARCH_ENABLED": False},
            {"RESEARCH_LIVE_MODE": False},
            {"RESEARCH_FIXTURE_MODE": True},
            {"RESEARCH_SOURCE_ONLY_MODE": False},
            {"RESEARCH_DATABASE_ALIAS": "knowledge"},
            {"DATABASE_ROUTERS": [f"{__name__}._ConfiguredNoopRouter"]},
            {
                "DATABASE_ROUTERS": [
                    "ai_knowledge.db_router.AIKnowledgeDatabaseRouter",
                    f"{__name__}._ConfiguredNoopRouter",
                ]
            },
            {
                "DATABASE_ROUTERS": ["ai_knowledge.db_router.AIKnowledgeDatabaseRouter"],
                "AI_KNOWLEDGE_DATABASE_ALIAS": "default",
            },
            {
                "DATABASE_ROUTERS": ["ai_knowledge.db_router.AIKnowledgeDatabaseRouter"],
                "AI_KNOWLEDGE_DATABASE_ALIAS": "knowledge",
                "DATABASES": {"default": settings.DATABASES["default"]},
            },
            {"CSRF_COOKIE_NAME": "r4_fixture_csrf"},
            {"CSRF_COOKIE_HTTPONLY": True},
            {"CSRF_USE_SESSIONS": True},
            {"MIDDLEWARE": ["django.contrib.sessions.middleware.SessionMiddleware"]},
            {"INSTALLED_APPS": ["django.contrib.auth"]},
        )
        for changes in rejected:
            with self.subTest(changes=changes), override_settings(**changes):
                self.assertFalse(research_chat_workspace_enabled())
        for invalid_routers in (["unexpected.Router"], [object()]):
            with self.subTest(invalid_routers=invalid_routers), patch.object(
                research_chat_integration.settings,
                "DATABASE_ROUTERS",
                invalid_routers,
            ):
                self.assertFalse(research_chat_workspace_enabled())

    def test_pinned_knowledge_router_is_accepted_only_with_configured_alias(self):
        databases = {
            "default": dict(settings.DATABASES["default"]),
            "knowledge": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        }
        with override_settings(
            DATABASE_ROUTERS=["ai_knowledge.db_router.AIKnowledgeDatabaseRouter"],
            AI_KNOWLEDGE_DATABASE_ALIAS="knowledge",
            DATABASES=databases,
        ):
            self.assertTrue(research_chat_workspace_enabled())

    def test_pinned_knowledge_router_routes_only_knowledge_model_metadata(self):
        from ai_knowledge.db_router import AIKnowledgeDatabaseRouter

        databases = {
            "default": dict(settings.DATABASES["default"]),
            "knowledge": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        }
        labels = ("auth", "ai_chat", "ai_chat_research", "ai_knowledge")
        with override_settings(
            DATABASE_ROUTERS=["ai_knowledge.db_router.AIKnowledgeDatabaseRouter"],
            AI_KNOWLEDGE_DATABASE_ALIAS="knowledge",
            DATABASES=databases,
        ):
            router = AIKnowledgeDatabaseRouter()
            for label in labels:
                model = SimpleNamespace(_meta=SimpleNamespace(app_label=label))
                expected = "knowledge" if label == "ai_knowledge" else None
                with self.subTest(label=label):
                    self.assertEqual(router.db_for_read(model), expected)
                    self.assertEqual(router.db_for_write(model), expected)

    def test_source_routes_are_composed_only_when_the_gate_is_on(self):
        patterns = research_chat_urlpatterns()
        self.assertEqual(len(patterns), 1)
        self.assertEqual(str(patterns[0].pattern), "api/v2/ai/")
        with override_settings(AI_CHAT_RESEARCH_SOURCE_WORKSPACE_ENABLED=False):
            self.assertEqual(research_chat_urlpatterns(), [])


class ResearchChatWorkspaceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(pk=1, username="chat-source-user", password="test-only")

    def add_owner(self, *, allowed=True):
        return ResearchOwner.objects.create(
            tenant_id=f"user:{self.user.pk}",
            principal_id=str(self.user.pk),
            authorization_epoch=1,
            policy_epoch=1,
            allowed=allowed,
        )

    @staticmethod
    def effect_counts():
        models = (
            ResearchPreparation,
            ChatResearchRun,
            ResearchReservation,
            ResearchStepAttempt,
            ResearchEvent,
            ResearchOutbox,
            PublishedResearchArtifact,
            ResearchSettlement,
        )
        return {model.__name__: model.objects.count() for model in models}

    def test_default_off_returns_disabled_without_auth_model_or_database_access(self):
        client = Client()
        with override_settings(AI_CHAT_RESEARCH_SOURCE_WORKSPACE_ENABLED=False):
            with patch("ai_chat.research_chat_integration.shared_user") as shared_user, patch(
                "ai_chat.research_chat_integration._lookup_owner"
            ) as lookup_owner:
                with CaptureQueriesContext(connection) as queries:
                    response = client.get(reverse("ai-chat-research-workspace"))
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["enabled"])
        self.assertIsNone(body["principal_id"])
        self.assertIsNone(body["scope"])
        self.assertEqual(body["unavailable_reason"], "feature_disabled")
        self.assertEqual(len(queries), 0)
        shared_user.assert_not_called()
        lookup_owner.assert_not_called()
        self.assertIn("csrftoken", response.cookies)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(set(part.strip() for part in response["Vary"].split(",")), {"Cookie", "Authorization"})

    def test_authenticated_session_returns_contract_without_claiming_source_readiness(self):
        self.add_owner()
        self.client.force_login(self.user)
        response = self.client.get(reverse("ai-chat-research-workspace"))
        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["enabled"])
        self.assertFalse(body["source_validated"])
        self.assertEqual(body["model_calls"], 0)
        self.assertTrue(body["provider_required_for_report"])
        self.assertEqual(body["principal_id"], str(self.user.pk))
        self.assertEqual(body["scope"], SCOPE)
        self.assertEqual(body["bounds"], {"max_objectives": 3, "max_entities": 2})
        self.assertTrue(body["objectives"])
        self.assertTrue(all("legacy_question" not in item for item in body["objectives"]))
        self.assertIsNone(body["unavailable_reason"])
        self.assertIn("csrftoken", response.cookies)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertIn("Cookie", response["Vary"])
        self.assertIn("Authorization", response["Vary"])

    def test_pinned_knowledge_router_keeps_session_and_bearer_owner_reads_on_default(self):
        self.add_owner()
        databases = {
            "default": dict(settings.DATABASES["default"]),
            "knowledge": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        }
        session_client = Client()
        session_client.force_login(self.user)
        bearer = str(AccessToken.for_user(self.user))
        with override_settings(
            DATABASE_ROUTERS=["ai_knowledge.db_router.AIKnowledgeDatabaseRouter"],
            AI_KNOWLEDGE_DATABASE_ALIAS="knowledge",
            DATABASES=databases,
        ):
            self.assertTrue(research_chat_workspace_enabled())
            with CaptureQueriesContext(connections["default"]) as session_queries:
                session_response = session_client.get(reverse("ai-chat-research-workspace"))
            with CaptureQueriesContext(connections["default"]) as bearer_queries:
                bearer_response = self.client.get(
                    reverse("ai-chat-research-workspace"),
                    HTTP_AUTHORIZATION=f"Bearer {bearer}",
                )
        for response in (session_response, bearer_response):
            self.assertEqual(response.status_code, 200, response.content)
            self.assertTrue(response.json()["enabled"])
            self.assertEqual(response.json()["principal_id"], str(self.user.pk))
        self.assertGreater(len(session_queries), 0)
        self.assertGreater(len(bearer_queries), 0)
        self.assertTrue(
            any("ai_chat_research_researchowner" in query["sql"].lower() for query in session_queries)
        )
        self.assertTrue(
            any("ai_chat_research_researchowner" in query["sql"].lower() for query in bearer_queries)
        )

    def test_workspace_scope_must_be_explicit_and_a_complete_annual_period(self):
        invalid_scopes = (
            None,
            {"entity_ids": ["SSI", "SSI"], "period_start": "2025-01-01", "period_end": "2025-12-31"},
            {"entity_ids": ["ssi"], "period_start": "2025-01-01", "period_end": "2025-12-31"},
            {"entity_ids": ["SSI"], "period_start": "2025-02-01", "period_end": "2025-12-31"},
            {"entity_ids": ["SSI"], "period_start": "2025-01-01", "period_end": "2025-13-01"},
            {**SCOPE, "unexpected": True},
        )
        for scope in invalid_scopes:
            with self.subTest(scope=scope), override_settings(RESEARCH_CHAT_PREPARATION_SCOPE=scope):
                with patch("ai_chat.research_chat_integration.shared_user") as shared_user, patch(
                    "ai_chat.research_chat_integration._lookup_owner"
                ) as lookup_owner:
                    response = self.client.get(reverse("ai-chat-research-workspace"))
            self.assertFalse(response.json()["enabled"])
            self.assertIsNone(response.json()["scope"])
            self.assertEqual(response.json()["unavailable_reason"], "invalid_scope")
            shared_user.assert_not_called()
            lookup_owner.assert_not_called()

    def test_guest_invalid_bearer_and_unsupported_authorization_fail_closed(self):
        self.add_owner()
        guest = Client().get(reverse("ai-chat-research-workspace"))
        self.assertFalse(guest.json()["enabled"])
        self.assertEqual(guest.json()["unavailable_reason"], "authentication_required")

        self.client.force_login(self.user)
        for header in ("Bearer not-a-token", "Basic dXNlcjpwYXNz", "Bearer one two"):
            with self.subTest(header=header):
                response = self.client.get(reverse("ai-chat-research-workspace"), HTTP_AUTHORIZATION=header)
                self.assertFalse(response.json()["enabled"])
                self.assertIsNone(response.json()["principal_id"])
                self.assertEqual(response.json()["unavailable_reason"], "authentication_required")

    def test_locally_signed_bearer_uses_same_auth_database_and_existing_owner(self):
        self.add_owner()
        token = str(AccessToken.for_user(self.user))
        response = Client().get(
            reverse("ai-chat-research-workspace"),
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertTrue(response.json()["enabled"])
        self.assertEqual(response.json()["principal_id"], str(self.user.pk))

    def test_missing_or_denied_owner_is_not_provisioned_and_clears_workspace(self):
        self.client.force_login(self.user)
        missing = self.client.get(reverse("ai-chat-research-workspace"))
        self.assertFalse(missing.json()["enabled"])
        self.assertEqual(missing.json()["unavailable_reason"], "authorization_changed")
        self.assertEqual(ResearchOwner.objects.count(), 0)

        self.add_owner(allowed=False)
        denied = self.client.get(reverse("ai-chat-research-workspace"))
        self.assertFalse(denied.json()["enabled"])
        self.assertEqual(denied.json()["principal_id"], str(self.user.pk))
        self.assertEqual(denied.json()["unavailable_reason"], "authorization_changed")
        self.assertEqual(self.effect_counts(), {name: 0 for name in self.effect_counts()})

    def test_research_source_mutation_keeps_csrf_for_session_and_bearer(self):
        self.add_owner()
        url = reverse("research-chat-source-preparations")
        payload = json.dumps({"malformed": True})
        source_factory = patch(
            "ai_chat.application.research.live.live_source_services",
            side_effect=AssertionError("CSRF rejection must precede source setup"),
        )
        with source_factory as factory:
            strict_session = Client(enforce_csrf_checks=True)
            strict_session.force_login(self.user)
            strict_session.get(reverse("ai-chat-research-workspace"))
            session_response = strict_session.post(url, payload, content_type="application/json")
            self.assertEqual(session_response.status_code, 403)

            strict_bearer = Client(enforce_csrf_checks=True)
            token = str(AccessToken.for_user(self.user))
            strict_bearer.get(
                reverse("ai-chat-research-workspace"),
                HTTP_AUTHORIZATION=f"Bearer {token}",
            )
            bearer_response = strict_bearer.post(
                url,
                payload,
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {token}",
            )
            self.assertEqual(bearer_response.status_code, 403)
        factory.assert_not_called()
        self.assertFalse(ResearchPreparation.objects.exists())

    def test_source_preparation_save_open_and_history_create_no_model_job(self):
        self.add_owner()
        self.client.force_login(self.user)
        _authority, _warehouse, source, _legacy_request, _requirements = source_fixture()
        key = str(uuid4())
        payload = {
            "schema_version": "research-preparation-request/v2",
            "request_id": key,
            "idempotency_key": key,
            "objective_ids": ["dividends_paid"],
            "entity_ids": ["SSI"],
            "as_of": "2026-10-13",
            "period_start": "2025-01-01",
            "period_end": "2025-12-31",
            "locale": "vi",
            "timezone": "Asia/Ho_Chi_Minh",
        }
        with patch(
            "ai_chat.application.research.live.live_source_services",
            return_value=source,
        ) as source_factory:
            created = self.client.post(
                reverse("research-chat-source-preparations"),
                json.dumps(payload),
                content_type="application/json",
            )
            self.assertEqual(created.status_code, 201, created.content)
            body = created.json()
            self.assertEqual(body["model_calls"], 0)
            preparation_id = body["manifest"]["preparation_id"]
            opened = self.client.get(
                reverse("research-chat-source-preparation-detail", args=[preparation_id])
            )
            self.assertEqual(opened.status_code, 200, opened.content)
            self.assertEqual(opened.json()["content_hash"], body["content_hash"])
            history = self.client.get(reverse("research-chat-source-preparations"))
        self.assertEqual(history.status_code, 200, history.content)
        self.assertEqual(len(history.json()["items"]), 1)
        self.assertEqual(source_factory.call_count, 2)
        self.assertEqual(ResearchPreparation.objects.count(), 1)
        self.assertEqual(
            {name: count for name, count in self.effect_counts().items() if name != "ResearchPreparation"},
            {name: 0 for name in self.effect_counts() if name != "ResearchPreparation"},
        )

    def _assert_csrf_checked_save_and_idempotent_replay(self, *, authorization=None):
        self.add_owner()
        client = Client(enforce_csrf_checks=True)
        auth_headers = {"HTTP_AUTHORIZATION": authorization} if authorization else {}
        if authorization is None:
            client.force_login(self.user)
        workspace = client.get(reverse("ai-chat-research-workspace"), **auth_headers)
        self.assertTrue(workspace.json()["enabled"])
        self.assertIn("csrftoken", client.cookies)
        csrf_token = client.cookies["csrftoken"].value

        _authority, _warehouse, source, _legacy_request, _requirements = source_fixture()
        key = str(uuid4())
        payload = {
            "schema_version": "research-preparation-request/v2",
            "request_id": key,
            "idempotency_key": key,
            "objective_ids": ["dividends_paid"],
            "entity_ids": ["SSI"],
            "as_of": "2026-10-13",
            "period_start": "2025-01-01",
            "period_end": "2025-12-31",
            "locale": "vi",
            "timezone": "Asia/Ho_Chi_Minh",
        }
        post_headers = {**auth_headers, "HTTP_X_CSRFTOKEN": csrf_token}
        with patch(
            "ai_chat.application.research.live.live_source_services",
            return_value=source,
        ) as source_factory:
            first = client.post(
                reverse("research-chat-source-preparations"),
                json.dumps(payload),
                content_type="application/json",
                **post_headers,
            )
            self.assertEqual(first.status_code, 201, first.content)
            first_body = first.json()
            replay = client.post(
                reverse("research-chat-source-preparations"),
                json.dumps(payload),
                content_type="application/json",
                **post_headers,
            )
        self.assertEqual(replay.status_code, 200, replay.content)
        replay_body = replay.json()
        self.assertFalse(first_body["duplicate"])
        self.assertTrue(replay_body["duplicate"])
        self.assertEqual(first_body["content_hash"], replay_body["content_hash"])
        self.assertEqual(first_body["model_calls"], 0)
        self.assertEqual(replay_body["model_calls"], 0)
        self.assertEqual(ResearchPreparation.objects.count(), 1)
        self.assertEqual(source_factory.call_count, 2)
        self.assertEqual(
            {name: count for name, count in self.effect_counts().items() if name != "ResearchPreparation"},
            {name: 0 for name in self.effect_counts() if name != "ResearchPreparation"},
        )

    def test_valid_session_csrf_allows_source_preparation_and_idempotent_replay(self):
        self._assert_csrf_checked_save_and_idempotent_replay()

    def test_valid_bearer_csrf_allows_source_preparation_and_idempotent_replay(self):
        token = str(AccessToken.for_user(self.user))
        self._assert_csrf_checked_save_and_idempotent_replay(authorization=f"Bearer {token}")

    def test_denied_owner_never_initializes_source_or_writes_preparation(self):
        self.add_owner(allowed=False)
        self.client.force_login(self.user)
        with patch(
            "ai_chat.application.research.live.live_source_services",
            side_effect=AssertionError("Denied owner must not initialize sources"),
        ) as source_factory:
            response = self.client.post(
                reverse("research-chat-source-preparations"),
                "{}",
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error_code"], "authorization_changed")
        source_factory.assert_not_called()
        self.assertEqual(self.effect_counts(), {name: 0 for name in self.effect_counts()})

    def test_invalid_bearer_does_not_fall_back_to_session_on_source_api(self):
        self.add_owner()
        self.client.force_login(self.user)
        with patch(
            "ai_chat.application.research.live.live_source_services",
            side_effect=AssertionError("Invalid credentials must be rejected before source setup"),
        ) as source_factory:
            response = self.client.post(
                reverse("research-chat-source-preparations"),
                "{}",
                content_type="application/json",
                HTTP_AUTHORIZATION="Bearer invalid-token",
            )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error_code"], "authentication_required")
        source_factory.assert_not_called()
        self.assertFalse(ResearchPreparation.objects.exists())

    def test_mounted_source_routes_recheck_gate_before_auth_db_or_source(self):
        self.add_owner()
        self.client.force_login(self.user)
        url = reverse("research-chat-source-preparations")
        self.assertEqual(resolve(url).url_name, "research-chat-source-preparations")
        with override_settings(AI_CHAT_RESEARCH_SOURCE_WORKSPACE_ENABLED=False):
            with patch(
                "ai_chat.research_store.views.shared_user",
                side_effect=AssertionError("Disabled mounted bridge must reject before auth"),
            ) as auth_bridge, patch(
                "ai_chat.application.research.live.live_source_services",
                side_effect=AssertionError("Disabled mounted bridge must reject before source setup"),
            ) as source_factory:
                with CaptureQueriesContext(connection) as queries:
                    responses = (
                        self.client.get(url),
                        self.client.post(url, "{}", content_type="application/json"),
                    )
        for response in responses:
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["error_code"], "research_gated")
            self.assertEqual(response["Cache-Control"], "private, no-store")
            self.assertEqual(set(part.strip() for part in response["Vary"].split(",")), {"Cookie", "Authorization"})
        self.assertEqual(len(queries), 0)
        auth_bridge.assert_not_called()
        source_factory.assert_not_called()
        self.assertEqual(self.effect_counts(), {name: 0 for name in self.effect_counts()})

    def test_mounted_request_marker_prevents_session_fallback_on_gate_race(self):
        self.add_owner()
        self.client.force_login(self.user)
        url = reverse("research-chat-source-preparations")
        with patch(
            "ai_chat.research_store.urls_sources.research_chat_workspace_enabled",
            return_value=True,
        ) as route_gate, patch(
            "ai_chat.research_store.views.research_chat_workspace_enabled",
            return_value=False,
        ) as endpoint_gate, patch(
            "ai_chat.research_store.views.shared_user",
            side_effect=AssertionError("Gate race must reject before legacy/session auth"),
        ) as auth_bridge, patch(
            "ai_chat.application.research.live.live_source_services",
            side_effect=AssertionError("Gate race must reject before source setup"),
        ) as source_factory:
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(url)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error_code"], "research_gated")
        route_gate.assert_called_once()
        endpoint_gate.assert_called_once()
        auth_bridge.assert_not_called()
        source_factory.assert_not_called()
        self.assertEqual(len(queries), 0)
        self.assertEqual(self.effect_counts(), {name: 0 for name in self.effect_counts()})

    def test_chat_and_source_routes_coexist_without_async_worker_or_job_routes(self):
        self.assertEqual(settings_value("AI_CHAT_V2_ASYNC_EXECUTION"), False)
        self.assertEqual(settings_value("AI_CHAT_WORKER_ENABLED"), False)
        self.assertFalse(settings_value("AI_CHAT_R2_DOCUMENT_ENABLED"))
        self.assertFalse(settings_value("AI_CHAT_R3_RELATIONSHIP_ENABLED"))
        self.assertEqual(resolve("/api/v2/ai/chat/capabilities").url_name, "ai-chat-v2-capabilities")
        self.assertEqual(resolve("/api/v2/ai/chat/research-workspace").url_name, "ai-chat-research-workspace")
        self.assertEqual(resolve("/api/v2/ai/research-preparations").url_name, "research-chat-source-preparations")
        with self.assertRaises(Resolver404):
            resolve("/api/v2/ai/research-jobs")


def settings_value(name):
    from django.conf import settings

    return getattr(settings, name)
