from datetime import date
from decimal import Decimal
import json
import os
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.apps import apps
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from aiagents.costing import calculate_llm_cost, refresh_run_cost
from aiagents.news_cache import prefetch_news_rows_for_run, replace_run_news_items
from aiagents.runtime import build_tradingagents_config, summarize_final_state
from aiagents.services import resolve_pending_memory_entries
from aiagents.tasks import run_analysis_task
from aiagents.models import (
    AgentMemoryEntry,
    AiDisclaimerAcceptance,
    AiModelEntitlement,
    AiModelProfile,
    AnalysisDisclaimerAcceptance,
    AnalysisEvent,
    AnalysisNewsItem,
    AnalysisResult,
    AnalysisRun,
    AnalysisUsage,
    LlmModelPrice,
    tenant_key_for_user,
)


User = get_user_model()


class AiagentsModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="ai@example.com",
            username="aiuser",
            password="StrongPass123!",
        )

    def test_tenant_key_for_user_is_user_scoped(self):
        self.assertEqual(tenant_key_for_user(self.user), f"user:{self.user.pk}")

    def test_disclaimer_model_keeps_legacy_django_identity(self):
        self.assertIs(AiDisclaimerAcceptance, AnalysisDisclaimerAcceptance)
        self.assertEqual(AnalysisDisclaimerAcceptance._meta.model_name, "analysisdisclaimeracceptance")
        self.assertEqual(AnalysisDisclaimerAcceptance._meta.db_table, "ai_disclaimer_acceptances")
        self.assertIs(
            apps.get_model("aiagents", "AnalysisDisclaimerAcceptance"),
            AnalysisDisclaimerAcceptance,
        )

    def test_analysis_run_defaults_to_vn_and_queued(self):
        run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=timezone.localdate(),
            disclaimer_version="ai-vn-risk-v1",
        )
        self.assertEqual(run.market, "VN")
        self.assertEqual(run.status, AnalysisRun.Status.QUEUED)
        self.assertEqual(run.output_language, "Vietnamese")

    def test_usage_price_and_news_audit_rows_are_persisted(self):
        run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=timezone.localdate(),
            disclaimer_version="ai-vn-risk-v1",
        )
        price = LlmModelPrice.objects.create(
            provider="openai",
            model="gpt-test",
            input_usd_per_1m_tokens=Decimal("2.000000"),
            output_usd_per_1m_tokens=Decimal("8.000000"),
            effective_from=timezone.localdate(),
            currency="USD",
            source_note="unit-test",
        )
        usage = AnalysisUsage.objects.create(
            analysis_run=run,
            provider=price.provider,
            model=price.model,
            input_tokens=1000,
            output_tokens=2000,
            cost_usd=Decimal("0.018000"),
            pricing_snapshot={"price_id": price.pk},
            raw_usage_payload={"token_usage": {"prompt_tokens": 1000}},
        )
        news = AnalysisNewsItem.objects.create(
            analysis_run=run,
            ticker="VNM",
            title="Vinamilk VNM announces quarterly update",
            source_name="CafeF",
            url="https://cafef.vn/vnm-update.htm",
            published_at=timezone.now(),
            matched_terms=["VNM", "Vinamilk"],
            relevance_score=Decimal("0.9000"),
            source_quality="financial_media",
            raw_payload={"relevance": "matched alias: VNM"},
        )
        self.assertEqual(usage.raw_usage_payload["token_usage"]["prompt_tokens"], 1000)
        self.assertEqual(news.matched_terms, ["VNM", "Vinamilk"])
        self.assertEqual(news.source_quality, "financial_media")

    def test_unique_disclaimer_and_memory_constraints(self):
        AnalysisDisclaimerAcceptance.objects.create(user=self.user, version="ai-vn-risk-v1")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AnalysisDisclaimerAcceptance.objects.create(user=self.user, version="ai-vn-risk-v1")

        AgentMemoryEntry.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            trade_date=timezone.localdate(),
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AgentMemoryEntry.objects.create(
                    user=self.user,
                    tenant_key=tenant_key_for_user(self.user),
                    ticker="VNM",
                    trade_date=timezone.localdate(),
                )

    def test_events_order_by_created_at_then_id(self):
        run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=timezone.localdate(),
            disclaimer_version="ai-vn-risk-v1",
        )
        AnalysisEvent.objects.create(analysis_run=run, event_type="queued", message="Queued", progress=5)
        AnalysisEvent.objects.create(analysis_run=run, event_type="running", message="Running", progress=20)
        self.assertEqual([event.event_type for event in run.events.all()], ["queued", "running"])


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

    def test_guest_create_requires_disclaimer_acceptance(self):
        client = APIClient()
        res = client.post("/api/v1/ai/analyses/", {"ticker": "VNM"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res.data["error"]["code"], "DISCLAIMER_REQUIRED")

    @patch("aiagents.services.enqueue_analysis_run")
    def test_create_rejects_non_vn_market(self, enqueue):
        self.accept_disclaimer()
        res = self.client.post(
            "/api/v1/ai/analyses/",
            {"ticker": "AAPL", "market": "US"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("market", res.data["error"]["details"])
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


class AiEntitlementApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.low = AiModelProfile.objects.create(
            key="low",
            name="Standard",
            tier=AiModelProfile.Tier.LOW,
            llm_provider="openai_compatible",
            backend_url="https://low.example/v1",
            quick_think_llm="low-fast",
            deep_think_llm="low-deep",
            daily_run_limit=3,
            monthly_run_limit=30,
            concurrent_run_limit=1,
            is_default=True,
        )
        self.premium = AiModelProfile.objects.create(
            key="premium-gpt-5-5",
            name="GPT-5.5",
            tier=AiModelProfile.Tier.PREMIUM,
            llm_provider="openai_compatible",
            backend_url="https://premium.example/v1",
            quick_think_llm="cx/gpt-5.5",
            deep_think_llm="cx/gpt-5.5",
            max_debate_rounds=2,
            max_risk_discuss_rounds=2,
            daily_run_limit=20,
            monthly_run_limit=300,
            concurrent_run_limit=2,
            requires_verified_email=True,
            priority=100,
        )
        self.premium_grok = AiModelProfile.objects.create(
            key="premium-grok-4-5",
            name="Grok 4.5",
            tier=AiModelProfile.Tier.PREMIUM,
            llm_provider="openai_compatible",
            backend_url="https://premium.example/v1",
            quick_think_llm="xai/grok-4.5",
            deep_think_llm="xai/grok-4.5",
            max_debate_rounds=2,
            max_risk_discuss_rounds=2,
            daily_run_limit=20,
            monthly_run_limit=300,
            concurrent_run_limit=2,
            requires_verified_email=True,
            priority=90,
        )
        self.user = User.objects.create_user(
            email="premium@example.com",
            username="premiumuser",
            password="StrongPass123!",
            email_verified_at=timezone.now(),
        )
        login = self.client.post(
            "/api/v1/auth/login/",
            {"login": "premium@example.com", "password": "StrongPass123!"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

    def accept_disclaimer(self):
        AnalysisDisclaimerAcceptance.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            version="ai-vn-risk-v1",
        )

    def test_capabilities_are_public_and_default_to_guest_low_profile(self):
        client = APIClient()

        res = client.get("/api/v1/ai/capabilities/")

        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data["authenticated"])
        self.assertEqual(res.data["model_access"]["profile_key"], "low")
        self.assertEqual(res.data["model_access"]["downgrade_reason"], "GUEST")

    def test_capabilities_do_not_expose_backend_url_or_raw_model_ids(self):
        AiModelEntitlement.objects.create(user=self.user, model_profile=self.premium)

        res = self.client.get("/api/v1/ai/capabilities/")

        self.assertEqual(res.status_code, 200)
        body = json.dumps(res.data)
        self.assertNotIn("backend_url", body)
        self.assertNotIn("quick_think_llm", body)
        self.assertNotIn("deep_think_llm", body)
        self.assertNotIn("https://premium.example/v1", body)
        self.assertNotIn("cx/gpt-5.5", body)
        self.assertNotIn("xai/grok-4.5", body)

    def test_verified_entitled_user_can_request_premium_profile(self):
        AiModelEntitlement.objects.create(user=self.user, model_profile=self.premium)
        self.accept_disclaimer()

        with patch("aiagents.services.enqueue_analysis_run") as enqueue:
            res = self.client.post(
                "/api/v1/ai/analyses/",
                {"ticker": "VNM", "model_profile_key": "premium-gpt-5-5"},
                format="json",
            )

        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(res.data["model_profile_key"], "premium-gpt-5-5")
        self.assertEqual(res.data["model_tier"], "premium")
        run = AnalysisRun.objects.get(id=res.data["id"])
        self.assertEqual(run.config_snapshot["quick_think_llm"], "cx/gpt-5.5")
        self.assertEqual(run.config_snapshot["deep_think_llm"], "cx/gpt-5.5")
        self.assertEqual(run.config_snapshot["backend_url"], "https://premium.example/v1")
        enqueue.assert_called_once()

    def test_premium_entitlement_allows_selecting_all_active_premium_models(self):
        AiModelEntitlement.objects.create(user=self.user, model_profile=self.premium)
        self.accept_disclaimer()

        caps = self.client.get("/api/v1/ai/capabilities/")

        self.assertEqual(caps.status_code, 200)
        self.assertEqual(
            [profile["key"] for profile in caps.data["model_access"]["available_profiles"]],
            ["low", "premium-gpt-5-5", "premium-grok-4-5"],
        )

        with patch("aiagents.services.enqueue_analysis_run") as enqueue:
            res = self.client.post(
                "/api/v1/ai/analyses/",
                {"ticker": "SSI", "model_profile_key": "premium-grok-4-5"},
                format="json",
            )

        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        run = AnalysisRun.objects.get(id=res.data["id"])
        self.assertEqual(run.config_snapshot["quick_think_llm"], "xai/grok-4.5")
        self.assertEqual(run.config_snapshot["deep_think_llm"], "xai/grok-4.5")
        enqueue.assert_called_once()

    def test_legacy_inactive_premium_entitlement_still_unlocks_active_premium_models(self):
        legacy = AiModelProfile.objects.create(
            key="premium",
            name="Legacy premium",
            tier=AiModelProfile.Tier.PREMIUM,
            llm_provider="openai_compatible",
            backend_url="https://premium.example/v1",
            quick_think_llm="xai/grok-4.5",
            deep_think_llm="cx/gpt-5.5",
            requires_verified_email=True,
            is_active=False,
            priority=200,
        )
        AiModelEntitlement.objects.create(user=self.user, model_profile=legacy)

        caps = self.client.get("/api/v1/ai/capabilities/")

        self.assertEqual(caps.status_code, 200)
        self.assertTrue(caps.data["model_access"]["can_use_premium"])
        self.assertEqual(
            [profile["key"] for profile in caps.data["model_access"]["available_profiles"]],
            ["low", "premium-gpt-5-5", "premium-grok-4-5"],
        )

    def test_unverified_entitled_user_is_downgraded_to_low_profile(self):
        self.user.email_verified_at = None
        self.user.save(update_fields=["email_verified_at"])
        AiModelEntitlement.objects.create(user=self.user, model_profile=self.premium)

        res = self.client.get("/api/v1/ai/capabilities/")

        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["model_access"]["profile_key"], "low")
        self.assertEqual(res.data["model_access"]["downgrade_reason"], "EMAIL_NOT_VERIFIED")
        self.assertFalse(res.data["model_access"]["can_use_premium"])

    def test_guest_analysis_uses_session_tenant_and_low_profile(self):
        client = APIClient()
        accept = client.post("/api/v1/ai/disclaimer/accept/", {}, format="json")
        self.assertEqual(accept.status_code, 200)

        with patch("aiagents.services.enqueue_analysis_run"):
            res = client.post("/api/v1/ai/analyses/", {"ticker": "VNM"}, format="json")

        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        run = AnalysisRun.objects.get(id=res.data["id"])
        self.assertIsNone(run.user)
        self.assertTrue(run.tenant_key.startswith("guest:"))
        self.assertEqual(run.model_profile_key, "low")

    def test_quota_blocks_second_active_low_tier_run_for_same_tenant(self):
        self.accept_disclaimer()
        AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=timezone.localdate(),
            status=AnalysisRun.Status.QUEUED,
            model_profile_key="low",
            model_tier=AiModelProfile.Tier.LOW,
            disclaimer_version="ai-vn-risk-v1",
        )

        with patch("aiagents.services.enqueue_analysis_run") as enqueue:
            res = self.client.post("/api/v1/ai/analyses/", {"ticker": "FPT"}, format="json")

        self.assertEqual(res.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(res.data["error"]["code"], "AI_CONCURRENT_LIMIT_EXCEEDED")
        enqueue.assert_not_called()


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
            "confidence": Decimal("0.66"),
            "confidence_label": "medium",
            "vn_constraints": "T+2",
            "summary_markdown": "Summary",
            "full_report_markdown": "Full report",
            "report_sections": {
                "market": "Market report",
                "final": "HOLD",
                "confidence_label": "medium",
                "vn_constraints": "T+2",
            },
            "final_state": {"final_trade_decision": "HOLD"},
            "data_sources": {"market_data": "claw"},
        }
        run = self.make_run()
        run_analysis_task(str(run.id))
        run.refresh_from_db()
        self.assertEqual(run.status, AnalysisRun.Status.COMPLETED)
        self.assertEqual(run.events.last().event_type, "run.completed")
        self.assertEqual(run.result.decision_label, "HOLD")
        self.assertEqual(run.result.confidence, Decimal("0.66"))
        self.assertEqual(run.result.report_sections.get("vn_constraints"), "T+2")

    @patch("aiagents.tasks.run_tradingagents_for_run")
    def test_task_does_not_rerun_terminal_run(self, runtime):
        run = self.make_run()
        run.status = AnalysisRun.Status.COMPLETED
        run.completed_at = timezone.now()
        run.save(update_fields=["status", "completed_at"])
        run_analysis_task(str(run.id))
        runtime.assert_not_called()

    @patch("aiagents.provider_capacity.acquire_provider_capacity")
    def test_capacity_retry_exhaustion_marks_run_failed(self, acquire):
        from aiagents.provider_capacity import ProviderCapacityBusy

        acquire.side_effect = ProviderCapacityBusy("LLM_GLOBAL_CAPACITY_BUSY")
        run = self.make_run()

        result = run_analysis_task.apply(
            args=[str(run.id)],
            throw=False,
            retries=run_analysis_task.max_retries,
        )

        self.assertTrue(result.failed())
        run.refresh_from_db()
        self.assertEqual(run.status, AnalysisRun.Status.FAILED)
        self.assertEqual(run.error_code, "LLM_CAPACITY_EXHAUSTED")
        self.assertIsNotNone(run.completed_at)
        failure_events = run.events.filter(event_type="run.failed")
        self.assertEqual(failure_events.count(), 1)
        self.assertEqual(failure_events.get().payload["error_code"], "LLM_CAPACITY_EXHAUSTED")

    @patch("aiagents.provider_capacity.acquire_provider_capacity")
    def test_capacity_failure_does_not_change_terminal_run(self, acquire):
        from aiagents.provider_capacity import ProviderCapacityBusy

        acquire.side_effect = ProviderCapacityBusy("LLM_GLOBAL_CAPACITY_BUSY")
        run = self.make_run()
        run.status = AnalysisRun.Status.COMPLETED
        run.completed_at = timezone.now()
        run.save(update_fields=["status", "completed_at"])

        result = run_analysis_task.apply(
            args=[str(run.id)],
            throw=False,
            retries=run_analysis_task.max_retries,
        )

        self.assertTrue(result.successful())
        self.assertEqual(result.result, {"status": AnalysisRun.Status.COMPLETED})
        run.refresh_from_db()
        self.assertEqual(run.status, AnalysisRun.Status.COMPLETED)
        self.assertFalse(run.events.filter(event_type="run.failed").exists())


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
        self.assertEqual(result.snapshot["currency"], "USD")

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
        collect_mock.return_value = (
            [
                {
                    "title": "Vinamilk VNM announces quarterly update",
                    "source": "CafeF",
                    "url": "https://cafef.vn/vnm-update.htm",
                    "published_at": "2026-07-06T09:00:00+00:00",
                    "summary": "Company update",
                    "language": "vi",
                    "is_stale": False,
                }
            ],
            {"anysearch": "disabled"},
        )

        rows, meta = prefetch_news_rows_for_run(self.run)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "CafeF")
        self.assertEqual(meta.get("anysearch"), "disabled")
        self.assertEqual(AnalysisNewsItem.objects.filter(analysis_run=self.run).count(), 1)
        collect_mock.assert_called_once()

    @patch("aiagents.news_cache.collect_news_rows_from_sources")
    @patch("clawdata.ai_services.get_ai_company_profile")
    def test_prefetch_survives_claw_sql_error_without_aborting_transaction(
        self, profile_mock, collect_mock
    ):
        """CLAW missing-table errors must not poison later AnalysisNewsItem writes."""
        from django.db import DatabaseError

        profile_mock.side_effect = DatabaseError('relation "company.profile" does not exist')
        collect_mock.return_value = (
            [
                {
                    "title": "Vinamilk VNM announces quarterly update",
                    "source": "CafeF",
                    "url": "https://cafef.vn/vnm-update.htm",
                    "published_at": "2026-07-06T09:00:00+00:00",
                    "summary": "Company update",
                    "language": "vi",
                    "is_stale": False,
                }
            ],
            {"anysearch": "disabled"},
        )

        rows, meta = prefetch_news_rows_for_run(self.run)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "CafeF")
        self.assertEqual(meta.get("anysearch"), "disabled")
        self.assertEqual(AnalysisNewsItem.objects.filter(analysis_run=self.run).count(), 1)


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

    @override_settings(AI_LLM_BACKEND_URL="")
    def test_build_config_forces_claw_vn_scope(self):
        config = build_tradingagents_config(self.run)

        self.assertEqual(config["market"], "VN")
        self.assertIsNone(config["backend_url"])
        self.assertEqual(config["output_language"], "Vietnamese")
        self.assertEqual(config["benchmark_ticker"], "VNINDEX")
        self.assertEqual(config["data_vendors"]["core_stock_apis"], "claw")
        self.assertEqual(config["data_vendors"]["macro_data"], "default")
        self.assertEqual(config["market_rules"]["settlement_cycle"], "T+2")

    @override_settings(AI_LLM_BACKEND_URL="https://example.test/v1")
    def test_build_config_passes_custom_llm_backend_url(self):
        config = build_tradingagents_config(self.run)

        self.assertEqual(config["backend_url"], "https://example.test/v1")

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

    def test_build_config_includes_data_pack_when_provided(self):
        pack = {
            "ticker": "VNM",
            "analysis_date": "2026-07-09",
            "data_quality": {"ohlcv": "ok"},
            "verified_snapshot": {"close": 10.0, "close_50_sma": 11.0},
            "fixed_indicators": ["close_50_sma"],
            "market_markdown": "## market",
            "fundamentals_markdown": "## funda",
            "macro_markdown": "## macro",
            "max_quarters": 4,
        }
        config = build_tradingagents_config(self.run, data_pack=pack)
        self.assertEqual(config["vn_data_pack"]["verified_snapshot"]["close"], 10.0)
        # Default when snapshot omits graph_variant: brief_debate (free reliability path)
        self.assertEqual(config["graph_variant"], "brief_debate")


class AiPhaseEventsAndDataPackTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="phase@example.com",
            username="phaseuser",
            password="StrongPass123!",
        )
        self.run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=date(2026, 7, 9),
            config_snapshot={"vn_news": {"max_age_days": 14}, "model_tier": "low"},
            model_tier="low",
            disclaimer_version="ai-vn-risk-v1",
        )

    def test_emit_phase_event_writes_title_key_payload(self):
        from aiagents.phase_events import emit_phase_event

        event = emit_phase_event(self.run, "phase.market.started", section_key="market")
        self.assertEqual(event.event_type, "phase.market.started")
        self.assertEqual(event.progress, 20)
        self.assertEqual(event.payload["title_key"], "aiAnalysis.phase.market")
        self.assertEqual(event.payload["section_key"], "market")

    def test_build_data_pack_returns_structure_without_claw(self):
        from aiagents.data_pack import build_data_pack

        with patch.dict("sys.modules", {"clawdata.ai_services": None}):
            # Force import failure path via mock of import inside function
            with patch("aiagents.data_pack.build_data_pack", wraps=build_data_pack):
                pack = build_data_pack("VNM", "2026-07-09", model_tier="low")
        self.assertEqual(pack["ticker"], "VNM")
        self.assertIn("data_quality", pack)
        self.assertIn("market_markdown", pack)
        self.assertEqual(pack["max_quarters"], 4)

    def test_build_data_pack_premium_uses_more_quarters(self):
        from aiagents.data_pack import build_data_pack

        pack = build_data_pack("VNM", "2026-07-09", model_tier="premium")
        self.assertEqual(pack["max_quarters"], 8)

    @patch("aiagents.news_sources.collect_vn_news_rows", return_value=[])
    @patch("aiagents.news_cache._corporate_event_rows")
    def test_collect_news_merges_corporate_events_first(self, events_mock, _web_mock):
        from aiagents.news_cache import collect_news_rows_from_sources

        events_mock.return_value = [
            {
                "title": "AGM 2026",
                "source": "CLAW Corporate Events",
                "url": "claw://corporate-event/VNM/1",
                "published_at": "2026-07-01",
                "summary": "AGM",
                "language": "vi",
                "source_quality": "claw_events",
            }
        ]
        rows, meta = collect_news_rows_from_sources(self.run, "Vinamilk")
        self.assertTrue(any(r.get("title") == "AGM 2026" for r in rows))
        self.assertIn("anysearch", meta)


class AiCapabilitiesFeatureMatrixTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        AiModelProfile.objects.create(
            key="free-1",
            name="Standard",
            tier=AiModelProfile.Tier.LOW,
            quick_think_llm="oc/hy3-free",
            deep_think_llm="oc/hy3-free",
            max_debate_rounds=1,
            max_risk_discuss_rounds=1,
            is_active=True,
            is_default=True,
            priority=90,
        )

    def test_capabilities_include_feature_matrix_fields(self):
        res = self.client.get("/api/v1/ai/capabilities/")
        self.assertEqual(res.status_code, 200)
        profiles = res.data["model_access"]["available_profiles"]
        self.assertTrue(profiles)
        first = profiles[0]
        self.assertIn("graph_variant", first)
        self.assertIn("has_multi_agent_debate", first)
        self.assertIn("feature_keys", first)
        self.assertIn("news_sources", first)
        # Free/low profiles default to brief_debate unless AI_GRAPH_VARIANT is forced.
        self.assertEqual(first["graph_variant"], "brief_debate")
        self.assertTrue(first["has_multi_agent_debate"])
        self.assertTrue(first.get("has_briefing"))


class AiPartialResultsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="partial@example.com",
            username="partialuser",
            password="StrongPass123!",
        )
        self.run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="FPT",
            analysis_date=timezone.localdate(),
            status=AnalysisRun.Status.RUNNING,
            config_snapshot={"market": "VN"},
            disclaimer_version="ai-vn-risk-v1",
        )

    def test_extract_and_upsert_partial_sections(self):
        from aiagents.partial_results import (
            extract_report_sections_from_state,
            upsert_partial_result,
        )

        sections = extract_report_sections_from_state(
            {"market_report": "Market text", "news_report": "", "fundamentals_report": "Funda text"}
        )
        self.assertEqual(sections["market"], "Market text")
        self.assertNotIn("news", sections)
        self.assertEqual(sections["fundamentals"], "Funda text")

        seen = upsert_partial_result(self.run, sections, emit_events=False, previously_seen=set())
        self.assertIn("market", seen)
        result = AnalysisResult.objects.get(analysis_run=self.run)
        self.assertEqual(result.report_sections["market"], "Market text")
        self.assertEqual(result.decision_label, "PENDING")

        seen = upsert_partial_result(
            self.run,
            {"final": "HOLD: balanced"},
            emit_events=False,
            previously_seen=seen,
        )
        result.refresh_from_db()
        self.assertEqual(result.decision_label, "HOLD")
        self.assertIn("HOLD", result.final_decision)

    def test_result_api_returns_partial_while_running(self):
        AnalysisResult.objects.create(
            analysis_run=self.run,
            final_decision="",
            decision_label="PENDING",
            summary_markdown="Market text",
            full_report_markdown="## Market\n\nMarket text",
            report_sections={"market": "Market text"},
        )
        login = self.client.post(
            "/api/v1/auth/login/",
            {"login": "partial@example.com", "password": "StrongPass123!"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        res = self.client.get(f"/api/v1/ai/analyses/{self.run.id}/result/")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data.get("is_partial"))
        self.assertEqual(res.data["run_status"], "running")
        self.assertEqual(res.data["report_sections"]["market"], "Market text")

    def test_ai_analysis_api_redacts_sensitive_run_and_event_payload_fields(self):
        self.run.config_snapshot = {
            "market": "VN",
            "backend_url": "https://private-gateway.example/v1",
            "api_key": "sk-never-expose-this",
        }
        self.run.save(update_fields=["config_snapshot", "updated_at"])
        AnalysisEvent.objects.create(
            analysis_run=self.run,
            event_type="debug.config",
            message="debug",
            progress=50,
            payload={
                "backend_url": "https://private-gateway.example/v1",
                "nested": {"api_key": "sk-never-expose-this", "safe": "ok"},
            },
        )
        AnalysisResult.objects.create(
            analysis_run=self.run,
            final_decision="",
            decision_label="PENDING",
            summary_markdown="Market text",
            full_report_markdown="## Market\n\nMarket text",
            report_sections={"market": "Market text"},
        )
        login = self.client.post(
            "/api/v1/auth/login/",
            {"login": "partial@example.com", "password": "StrongPass123!"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

        detail = self.client.get(f"/api/v1/ai/analyses/{self.run.id}/")
        result = self.client.get(f"/api/v1/ai/analyses/{self.run.id}/result/")
        events = self.client.get(f"/api/v1/ai/analyses/{self.run.id}/events/")

        self.assertEqual(detail.status_code, 200)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(events.status_code, 200)
        public_body = json.dumps({"detail": detail.data, "result": result.data, "events": events.data})
        self.assertNotIn("config_snapshot", public_body)
        self.assertNotIn("https://private-gateway.example/v1", public_body)
        self.assertNotIn("sk-never-expose-this", public_body)
        self.assertIn("[redacted]", public_body)

    def test_result_api_409_when_no_sections_yet(self):
        login = self.client.post(
            "/api/v1/auth/login/",
            {"login": "partial@example.com", "password": "StrongPass123!"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        res = self.client.get(f"/api/v1/ai/analyses/{self.run.id}/result/")
        self.assertEqual(res.status_code, 409)


class AiBriefingAndGraphVariantTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="brief@example.com",
            username="briefuser",
            password="StrongPass123!",
        )
        self.run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="SSI",
            analysis_date=date(2026, 7, 9),
            config_snapshot={"model_tier": "low", "graph_variant": "brief_debate"},
            model_tier="low",
            disclaimer_version="ai-vn-risk-v1",
        )

    def test_compile_research_brief_respects_size_budget(self):
        from aiagents.runtime import ensure_tradingagents_importable

        ensure_tradingagents_importable()
        from tradingagents.agents.briefing import (
            BRIEF_MAX_CHARS,
            compile_research_brief,
            estimate_tokens,
        )

        pack = {
            "ticker": "SSI",
            "analysis_date": "2026-07-09",
            "data_quality": {"ohlcv": "ok", "fundamentals": "ok", "macro": "partial"},
            "verified_snapshot": {
                "date": "2026-07-09",
                "close": 28.5,
                "close_50_sma": 27.1,
                "rsi": 55.0,
                "macd": 0.12,
            },
            "fundamentals": {"pe": 12.5, "pb": 1.8, "roe": 0.15},
            "market_context": {"macro": {"vnindex": 1280}, "moneyflow": {"net": 100}},
        }
        long_report = "Market essay. " * 400
        brief = compile_research_brief(
            ticker="SSI",
            trade_date="2026-07-09",
            data_pack=pack,
            market_report=long_report,
            news_report=long_report,
            fundamentals_report=long_report,
            sentiment_report=long_report,
        )
        self.assertLessEqual(len(brief), BRIEF_MAX_CHARS)
        self.assertLessEqual(estimate_tokens(brief), 1600)
        self.assertIn("Research brief", brief)
        self.assertIn("SSI", brief)
        self.assertIn("Market snapshot", brief)

    def test_brief_includes_tier_capped_news_peers_and_cashflow(self):
        from aiagents.runtime import ensure_tradingagents_importable

        ensure_tradingagents_importable()
        from tradingagents.agents.briefing import compile_research_brief

        pack = {
            "ticker": "SSI",
            "analysis_date": "2026-07-09",
            "model_tier": "low",
            "data_quality": {"cashflow_quarter": "ok", "cashflow_annual": "ok"},
            "profile": {"name": "SSI", "icb_level3": {"name": "Dịch vụ tài chính"}},
            "peers": [
                {"ticker": "VCK", "market_cap_ratio": 1.2, "pe": 19, "pb": 2.8, "roe": 0.19, "size_comparable": True},
                {"ticker": "HCM", "market_cap_ratio": 0.4, "pe": 20, "pb": 2.1, "roe": 0.10, "size_comparable": True},
                {"ticker": "MBS", "market_cap_ratio": 0.2, "size_comparable": False},
            ],
            "cashflow_summary": {"quarter": [{"year": 2026, "period": 1, "totals": {"cfa18": -1}}]},
            "news_rows": [
                {"title": f"News {i}", "source": "AnySearch", "published_at": "2026-07-01", "url": f"https://example.com/{i}"}
                for i in range(10)
            ],
            "anysearch_quality": "ok",
        }
        brief = compile_research_brief(data_pack=pack, max_chars=12000)
        self.assertIn("Business / industry", brief)
        self.assertIn("Peers / competitive position", brief)
        self.assertIn("Cash-flow evidence", brief)
        self.assertIn("AnySearch: ok", brief)
        self.assertIn("News 5", brief)
        self.assertNotIn("News 6", brief)
        self.assertIn("VCK", brief)
        self.assertNotIn("MBS", brief)

    def test_briefing_node_writes_compiled_brief(self):
        from aiagents.runtime import ensure_tradingagents_importable

        ensure_tradingagents_importable()
        from tradingagents.agents.briefing import create_briefing_node
        from tradingagents.dataflows.config import reset_config

        reset_config(
            {
                "vn_data_pack": {
                    "ticker": "SSI",
                    "analysis_date": "2026-07-09",
                    "data_quality": {"ohlcv": "ok"},
                    "verified_snapshot": {"close": 10.0, "rsi": 50},
                    "fundamentals": {"pe": 10},
                    "market_context": {},
                }
            }
        )
        node = create_briefing_node()
        out = node(
            {
                "company_of_interest": "SSI",
                "trade_date": "2026-07-09",
                "market_report": "Bullish momentum on volume.",
                "news_report": "AGM approved dividend.",
                "fundamentals_report": "ROE stable.",
                "sentiment_report": "",
            }
        )
        self.assertIn("compiled_brief", out)
        self.assertIn("SSI", out["compiled_brief"])

    def test_bull_uses_brief_not_full_essays(self):
        from aiagents.runtime import ensure_tradingagents_importable

        ensure_tradingagents_importable()
        from tradingagents.agents.briefing import get_debate_research_context

        brief = "# Research brief: SSI\n\nClose 28.5\n"
        ctx = get_debate_research_context(
            {
                "compiled_brief": brief,
                "market_report": "SHOULD_NOT_APPEAR_FULL_ESSAY " * 50,
                "news_report": "ESSAY",
                "fundamentals_report": "ESSAY",
                "sentiment_report": "",
            }
        )
        self.assertIn("Compiled research brief", ctx)
        self.assertIn("Close 28.5", ctx)
        self.assertNotIn("SHOULD_NOT_APPEAR_FULL_ESSAY", ctx)

    def test_trader_prompt_includes_brief(self):
        from aiagents.runtime import ensure_tradingagents_importable

        ensure_tradingagents_importable()
        from tradingagents.agents.trader.trader import create_trader

        captured = {}

        class _LLM:
            def invoke(self, messages):
                captured["messages"] = messages

                class _R:
                    content = "**Action**: Hold\n\n**Reasoning**: test\n\nFINAL TRANSACTION PROPOSAL: **HOLD**"

                return _R()

            def with_structured_output(self, schema):
                raise AttributeError("no structured")

        node = create_trader(_LLM())
        node(
            {
                "company_of_interest": "SSI",
                "investment_plan": "Plan only",
                "compiled_brief": "# Research brief: SSI\n\nClose 28.5 BRIEF_MARKER\n",
                "market_report": "FULL_ESSAY_SHOULD_NOT_APPEAR",
                "news_report": "",
                "fundamentals_report": "",
                "sentiment_report": "",
                "instrument_context": "Ticker SSI",
            }
        )
        blob = str(captured.get("messages"))
        self.assertIn("BRIEF_MARKER", blob)
        self.assertIn("Compiled research brief", blob)
        self.assertNotIn("FULL_ESSAY_SHOULD_NOT_APPEAR", blob)

    def test_graph_variant_normalize_and_setup_slim_vs_full(self):
        from aiagents.runtime import ensure_tradingagents_importable

        ensure_tradingagents_importable()
        from tradingagents.graph.setup import GraphSetup, normalize_graph_variant
        from tradingagents.graph.conditional_logic import ConditionalLogic

        self.assertEqual(normalize_graph_variant("SLIM"), "slim")
        self.assertEqual(normalize_graph_variant(""), "brief_debate")
        self.assertEqual(normalize_graph_variant("nope"), "brief_debate")

        class _DummyLLM:
            pass

        def _noop_tools(state):
            return state

        setup = GraphSetup(
            quick_thinking_llm=_DummyLLM(),
            deep_thinking_llm=_DummyLLM(),
            tool_nodes={
                "market": _noop_tools,
                "news": _noop_tools,
                "fundamentals": _noop_tools,
            },
            conditional_logic=ConditionalLogic(max_debate_rounds=1, max_risk_discuss_rounds=1),
        )
        slim = setup.setup_graph(
            selected_analysts=["market", "news", "fundamentals"],
            graph_variant="slim",
        )
        full = setup.setup_graph(
            selected_analysts=["market", "news", "fundamentals"],
            graph_variant="full",
        )
        legacy = setup.setup_graph(
            selected_analysts=["market", "news", "fundamentals"],
            graph_variant="legacy",
        )
        brief = setup.setup_graph(
            selected_analysts=["market", "news", "fundamentals"],
            graph_variant="brief_debate",
        )
        slim_nodes = set(slim.nodes.keys())
        full_nodes = set(full.nodes.keys())
        self.assertIn("Briefing", slim_nodes)
        self.assertIn("Research Manager", slim_nodes)
        self.assertNotIn("Bull Researcher", slim_nodes)
        self.assertNotIn("Aggressive Analyst", slim_nodes)
        self.assertIn("Briefing", full_nodes)
        self.assertIn("Bull Researcher", full_nodes)
        self.assertIn("Aggressive Analyst", full_nodes)

        # Critical fixed edges (START/END use __start__/__end__).
        slim_edges = set(slim.edges)
        full_edges = set(full.edges)
        legacy_edges = set(legacy.edges)
        brief_edges = set(brief.edges)
        self.assertIn(("Briefing", "Research Manager"), slim_edges)
        self.assertIn(("Trader", "Portfolio Manager"), slim_edges)
        self.assertNotIn(("Briefing", "Bull Researcher"), slim_edges)
        self.assertIn(("Briefing", "Bull Researcher"), full_edges)
        self.assertIn(("Trader", "Aggressive Analyst"), full_edges)
        self.assertIn(("Briefing", "Bull Researcher"), brief_edges)
        self.assertIn(("Trader", "Aggressive Analyst"), brief_edges)
        self.assertNotIn(("Briefing", "Bull Researcher"), legacy_edges)
        # Last analyst clear → Bull in legacy (no Briefing node).
        self.assertTrue(any(dst == "Bull Researcher" for _, dst in legacy_edges))

    @override_settings(AI_GRAPH_VARIANT="legacy")
    def test_forced_legacy_variant_on_capabilities(self):
        AiModelProfile.objects.create(
            key="std-legacy",
            name="Standard",
            tier=AiModelProfile.Tier.LOW,
            quick_think_llm="x",
            deep_think_llm="x",
            is_active=True,
            is_default=True,
            priority=50,
        )
        from aiagents.entitlements import _profile_features

        profile = AiModelProfile.objects.get(key="std-legacy")
        features = _profile_features(profile)
        self.assertEqual(features["graph_variant"], "legacy")

    def test_parse_decision_label_and_confidence_extract(self):
        from aiagents.runtime import (
            confidence_score_from_label,
            extract_structured_decision_fields,
            parse_decision_label,
            summarize_final_state,
        )

        self.assertEqual(parse_decision_label("HOLD: valuation is balanced"), "HOLD")
        self.assertEqual(
            parse_decision_label("**Rating**: Overweight\n\n**Executive Summary**: add"),
            "BUY",
        )
        self.assertEqual(
            parse_decision_label("**Rating**: Underweight\n\n**Executive Summary**: trim"),
            "SELL",
        )
        self.assertEqual(parse_decision_label("**Rating**: Buy"), "BUY")
        self.assertEqual(parse_decision_label("**Rating**: Hold"), "HOLD")
        self.assertEqual(parse_decision_label("**Rating**: Sell"), "SELL")
        self.assertEqual(parse_decision_label("no rating here"), "UNKNOWN")

        md = (
            "**Rating**: Hold\n\n"
            "**Executive Summary**: stay flat\n\n"
            "**Investment Thesis**: balanced\n\n"
            "**Confidence**: medium\n\n"
            "**VN Constraints**: T+2 settlement; HOSE ±7%"
        )
        fields = extract_structured_decision_fields(md)
        self.assertEqual(fields["confidence_label"], "medium")
        self.assertEqual(fields["confidence"], confidence_score_from_label("medium"))
        self.assertIn("T+2", fields["vn_constraints"])

        payload = summarize_final_state({"final_trade_decision": md, "compiled_brief": "brief body"})
        self.assertEqual(payload["decision_label"], "HOLD")
        self.assertEqual(payload["confidence"], Decimal("0.66"))
        self.assertEqual(payload["report_sections"]["confidence_label"], "medium")
        self.assertIn("T+2", payload["report_sections"]["vn_constraints"])


class AiAnySearchAndPackCacheTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="search@example.com",
            username="searchuser",
            password="StrongPass123!",
        )
        self.run = AnalysisRun.objects.create(
            user=self.user,
            tenant_key=tenant_key_for_user(self.user),
            ticker="VNM",
            analysis_date=date(2026, 7, 9),
            config_snapshot={"vn_news": {"max_age_days": 14}, "model_tier": "low"},
            model_tier="low",
            disclaimer_version="ai-vn-risk-v1",
        )

    @override_settings(ANYSEARCH_ENABLED=True, ANYSEARCH_API_KEY="test-key-not-real")
    @patch("aiagents.anysearch_client.requests.post")
    def test_anysearch_client_normalizes_results(self, post_mock):
        from aiagents.anysearch_client import search_anysearch

        post_mock.return_value.status_code = 200
        post_mock.return_value.json.return_value = {
            "results": [
                {
                    "title": "VNM dividend",
                    "url": "https://example.com/vnm",
                    "source": "CafeF",
                    "summary": "Pays dividend",
                    "published_at": "2026-07-01",
                }
            ]
        }
        post_mock.return_value.raise_for_status = lambda: None
        rows = search_anysearch("VNM", max_results=8)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_quality"], "anysearch")
        self.assertEqual(rows[0]["title"], "VNM dividend")
        post_mock.assert_called_once()
        called_url = post_mock.call_args.args[0]
        called_payload = post_mock.call_args.kwargs["json"]
        self.assertEqual(called_url, "https://api.anysearch.com/v1/search")
        self.assertEqual(called_payload["zone"], "intl")
        self.assertIn("news", called_payload["content_types"])

    @override_settings(ANYSEARCH_ENABLED=True, ANYSEARCH_API_KEY="")
    @patch("aiagents.anysearch_client.requests.post")
    def test_anysearch_client_supports_official_anonymous_mode(self, post_mock):
        from aiagents.anysearch_client import anysearch_enabled, search_anysearch

        post_mock.return_value.json.return_value = {"data": {"results": []}}
        post_mock.return_value.raise_for_status = lambda: None
        self.assertTrue(anysearch_enabled())
        search_anysearch("SSI latest news", max_results=1)
        headers = post_mock.call_args.kwargs["headers"]
        self.assertNotIn("Authorization", headers)

    @override_settings(ANYSEARCH_ENABLED=True, ANYSEARCH_API_KEY="test-key-not-real")
    @patch("aiagents.anysearch_client.search_anysearch")
    @patch("aiagents.news_sources.collect_vn_news_rows", return_value=[])
    @patch("aiagents.news_cache._corporate_event_rows", return_value=[])
    def test_news_merge_includes_anysearch(self, _events, _web, search_mock):
        from aiagents.news_cache import collect_news_rows_from_sources

        search_mock.return_value = [
            {
                "title": "AnySearch hit",
                "source": "AnySearch",
                "url": "https://example.com/a",
                "published_at": "2026-07-02",
                "summary": "x",
                "language": "vi",
                "source_quality": "anysearch",
            }
        ]
        rows, meta = collect_news_rows_from_sources(self.run, "Vinamilk")
        self.assertTrue(any(r.get("title") == "AnySearch hit" for r in rows))
        self.assertEqual(meta.get("anysearch"), "ok")

    @override_settings(ANYSEARCH_ENABLED=True, ANYSEARCH_API_KEY="test-key-not-real")
    @patch(
        "aiagents.anysearch_client.requests.post",
        side_effect=RuntimeError("request failed at https://private-anysearch.invalid/search"),
    )
    def test_anysearch_failure_is_non_fatal(self, _post):
        from aiagents.anysearch_client import (
            AnySearchError,
            fetch_anysearch_rows_for_run,
            search_anysearch,
        )

        with self.assertRaises(AnySearchError) as raised:
            search_anysearch("VNM")
        self.assertEqual(str(raised.exception), "RuntimeError")
        rows, quality = fetch_anysearch_rows_for_run("VNM")
        self.assertEqual(rows, [])
        self.assertEqual(quality, "error")

    def test_anysearch_queries_add_industry_and_peers_only_for_premium(self):
        from aiagents.anysearch_client import anysearch_queries_for_run

        free = anysearch_queries_for_run(
            "SSI", "Chứng khoán SSI", model_tier="low",
            industry_name="Dịch vụ tài chính", peer_tickers=["HCM", "VCI"],
        )
        premium = anysearch_queries_for_run(
            "SSI", "Chứng khoán SSI", model_tier="premium",
            industry_name="Dịch vụ tài chính", peer_tickers=["HCM", "VCI"],
        )
        self.assertEqual(len(free), 1)
        self.assertGreaterEqual(len(premium), 12)
        self.assertTrue(any("triển vọng ngành" in query for query in premium))
        self.assertTrue(any("HCM VCI" in query for query in premium))
        self.assertTrue(any("quản trị" in query for query in premium))
        self.assertTrue(any("rủi ro" in query for query in premium))

    def test_anysearch_normalizes_official_nested_response(self):
        from aiagents.anysearch_client import _normalize_results

        rows = _normalize_results(
            {
                "code": 0,
                "data": {
                    "results": [
                        {"title": "SSI result", "url": "https://example.com/ssi", "snippet": "detail"}
                    ]
                },
            },
            max_results=5,
        )
        self.assertEqual(rows[0]["title"], "SSI result")
        self.assertEqual(rows[0]["summary"], "detail")

    def test_news_adapter_keeps_undated_anysearch_with_explicit_label(self):
        from aiagents.runtime import ensure_tradingagents_importable

        ensure_tradingagents_importable()
        from tradingagents.dataflows.config import reset_config
        from tradingagents.dataflows.vn_news_adapter import get_vn_news

        reset_config({"vn_news": {"prefetched_rows": [{
            "title": "SSI business plan 2026",
            "source": "AnySearch",
            "url": "https://example.com/ssi-plan",
            "published_at": "",
            "source_quality": "anysearch",
        }]}})
        text = get_vn_news("SSI", "2026-07-10", look_back_days=30)
        self.assertIn("SSI business plan 2026", text)
        self.assertIn("Không rõ ngày", text)

    def test_usage_callback_counts_llm_tool_requests(self):
        from aiagents.callbacks import DbUsageCallbackHandler

        callback = DbUsageCallbackHandler(str(self.run.id))
        callback.on_llm_start({}, [], "llm-1", metadata={"langgraph_node": "News Analyst"})
        response = SimpleNamespace(
            llm_output={},
            generations=[[SimpleNamespace(message=SimpleNamespace(
                tool_calls=[{"name": "get_news", "args": {}}],
                response_metadata={},
                usage_metadata={},
            ))]],
        )
        callback.on_llm_end(response, "llm-1")
        self.assertEqual(callback.tool_request_count, 1)
        self.assertEqual(callback.tool_request_names, {"get_news": 1})

    def test_cashflow_summary_keeps_verified_totals_only(self):
        from aiagents.data_pack import _cashflow_summary

        reports = [{
            "year": 2026,
            "period": 1,
            "frequency": "quarter",
            "values": [
                {"field_code": "cfa18", "value": 10},
                {"field_code": "cfa26", "value": -2},
                {"field_code": "cfa14", "value": 99},
            ],
        }]
        summary = _cashflow_summary(reports, 1)
        self.assertEqual(summary[0]["totals"], {"cfa18": 10, "cfa26": -2})

    @override_settings(AI_DATA_PACK_CACHE_ENABLED=True, AI_DATA_PACK_CACHE_TTL_SEC=3600)
    def test_pack_cache_roundtrip(self):
        from aiagents.pack_cache import get_cached_data_pack, set_cached_data_pack

        pack = {
            "ticker": "VNM",
            "analysis_date": "2026-07-09",
            "data_quality": {"ohlcv": "ok", "indicators": "ok"},
            "verified_snapshot": {"close": 10.0},
        }
        set_cached_data_pack("VNM", "2026-07-09", pack, model_tier="low")
        hit = get_cached_data_pack("VNM", "2026-07-09", "low")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["ticker"], "VNM")

    @override_settings(AI_DATA_PACK_CACHE_ENABLED=True)
    def test_pack_cache_skips_error_packs_and_honors_file_ttl(self):
        import json
        import time
        from pathlib import Path

        from django.core.cache import cache

        from aiagents.pack_cache import (
            get_cached_data_pack,
            is_pack_cacheable,
            pack_cache_key,
            set_cached_data_pack,
            _file_cache_path,
        )

        # Distinct ticker/date so sibling tests' cache entries cannot collide.
        ticker, day = "HPG", "2026-07-11"
        bad = {
            "ticker": ticker,
            "data_quality": {"ohlcv": "error", "indicators": "error"},
            "verified_snapshot": {},
        }
        self.assertFalse(is_pack_cacheable(bad))
        set_cached_data_pack(ticker, day, bad, model_tier="low")
        key = pack_cache_key(ticker, day, "low")
        cache.delete(key)
        path = _file_cache_path(key)
        if path.exists():
            path.unlink()
        self.assertIsNone(get_cached_data_pack(ticker, day, "low"))

        day2 = "2026-07-12"
        key2 = pack_cache_key(ticker, day2, "low")
        path2 = _file_cache_path(key2)
        path2.parent.mkdir(parents=True, exist_ok=True)
        envelope = {
            "expires_at": time.time() - 10,
            "pack": {
                "ticker": ticker,
                "data_quality": {"ohlcv": "ok"},
                "verified_snapshot": {"close": 1},
            },
        }
        path2.write_text(json.dumps(envelope), encoding="utf-8")
        self.assertIsNone(get_cached_data_pack(ticker, day2, "low"))
        self.assertFalse(Path(path2).exists())

    def test_aggregate_usage_costs_helper(self):
        from aiagents.costing import aggregate_usage_costs

        AnalysisUsage.objects.create(
            analysis_run=self.run,
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=100,
            output_tokens=50,
            cost_usd=Decimal("0.001000"),
            source=AnalysisUsage.Source.CALLBACK,
        )
        summary = aggregate_usage_costs(tenant_key=tenant_key_for_user(self.user))
        self.assertEqual(summary["row_count"], 1)
        self.assertTrue(summary["by_model"])


class AiModelProfileSeedTests(TestCase):
    @patch.dict(
        os.environ,
        {
            "AI_FREE_MODEL_1": "oc/deepseek-v4-flash-free",
            "AI_FREE_MODEL_1_NAME": "DeepSeek V4 Flash",
            "AI_FREE_MODEL_2": "oc/should-not-be-seeded",
            "AI_PREMIUM_GROK_LLM": "xai/grok-4.5",
            "AI_PREMIUM_GPT_LLM": "cx/gpt-5.5",
            "AI_PREMIUM_DEBATE_ROUNDS": "3",
            "AI_PREMIUM_RISK_ROUNDS": "2",
        },
        clear=False,
    )
    def test_seed_keeps_one_free_model_and_separate_premium_model_choices(self):
        from django.core.management import call_command

        AiModelProfile.objects.create(
            key="free-2", name="Old free", tier="low",
            quick_think_llm="old", deep_think_llm="old", is_active=True,
        )
        call_command("seed_ai_model_profiles", verbosity=0)
        active_free = list(AiModelProfile.objects.filter(tier="low", is_active=True))
        self.assertEqual([profile.key for profile in active_free], ["free-1"])
        self.assertEqual(active_free[0].quick_think_llm, "oc/deepseek-v4-flash-free")
        premium_profiles = {
            profile.key: profile
            for profile in AiModelProfile.objects.filter(tier="premium", is_active=True)
        }
        self.assertEqual(set(premium_profiles), {"premium-grok-4-5", "premium-gpt-5-5"})
        self.assertEqual(premium_profiles["premium-grok-4-5"].quick_think_llm, "xai/grok-4.5")
        self.assertEqual(premium_profiles["premium-grok-4-5"].deep_think_llm, "xai/grok-4.5")
        self.assertEqual(premium_profiles["premium-gpt-5-5"].quick_think_llm, "cx/gpt-5.5")
        self.assertEqual(premium_profiles["premium-gpt-5-5"].deep_think_llm, "cx/gpt-5.5")
        self.assertEqual(premium_profiles["premium-gpt-5-5"].max_debate_rounds, 3)
        self.assertEqual(premium_profiles["premium-grok-4-5"].max_risk_discuss_rounds, 2)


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

    @patch("aiagents.services.load_ohlcv_for_memory")
    def test_memory_resolution_updates_pending_rows(self, load_ohlcv):
        import pandas as pd

        prices = pd.DataFrame(
            [
                {"Date": pd.Timestamp(timezone.localdate() - timezone.timedelta(days=10)), "Close": 100},
                {"Date": pd.Timestamp(timezone.localdate() - timezone.timedelta(days=5)), "Close": 105},
            ]
        )
        benchmark = pd.DataFrame(
            [
                {"Date": pd.Timestamp(timezone.localdate() - timezone.timedelta(days=10)), "Close": 1000},
                {"Date": pd.Timestamp(timezone.localdate() - timezone.timedelta(days=5)), "Close": 1010},
            ]
        )
        load_ohlcv.side_effect = [prices, benchmark]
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
        self.assertEqual(entry.holding_days, 1)
