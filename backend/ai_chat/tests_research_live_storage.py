"""Durable live-mode pipeline tests; source and HTTP adapters are controlled doubles."""
from datetime import timedelta
from decimal import Decimal
from unittest import SkipTest
from unittest.mock import patch
from django.apps import apps
if not apps.is_installed("ai_chat.research_store"):
    raise SkipTest("R4 live storage tests require the dedicated research profile")
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from ai_chat.application.research.live import compile_live
from ai_chat.application.research.pipeline import ResearchPipeline
from ai_chat.application.research.provider_contracts import ResearchProviderFailure
from ai_chat.domain.research_contracts import ResearchContractError
from ai_chat.infrastructure.research_repository import ResearchRepository
from ai_chat.infrastructure.research_model import provider_key
from ai_chat.research_store.models import ChatResearchRun, PublishedResearchArtifact, ResearchStepAttempt, ResearchSettlement
from ai_chat.tests_research_live import NOW, FakeResponse, chat_response, model_fixture, source_fixture


class LivePipelineStorageTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_user(pk=1, username="r4-test", password="test")
        self.authority, self.warehouse, self.source, self.request, self.requirements = source_fixture()
        self.synth, self.session, _, _, self.plan = model_fixture()
        self.repository = ResearchRepository()
        self.repository.provision_owner(self.authority)
        self.run, _ = self.repository.admit(self.request, self.plan, self.authority,
            allowance=Decimal("10"), pending_limit=2, now=NOW)
        self.ids = [self.source.retrieve(item, request=self.request, authority=self.authority)[0].reference.evidence_id
                    for item in self.requirements]
        self.session.post.return_value = FakeResponse(chat_response(self.ids))
        self.pipeline = ResearchPipeline(self.repository, self.source, self.source, self.synth, live_allowed=True)

    def execute(self, now=NOW):
        return self.pipeline.execute(self.run.run_id, self.authority, self.requirements, clock=lambda: now)

    def test_multi_step_publication_preserves_all_evidence_usage_and_one_settlement(self):
        self.assertIsNotNone(self.execute())
        artifact = self.repository.read_artifact(self.run.run_id, self.authority, self.source, now=NOW)
        self.assertFalse(artifact.fixture)
        self.assertEqual(artifact.answer_state, "full")
        self.assertEqual(len(artifact.evidence), 2)
        self.assertEqual(len(artifact.findings), 2)
        self.assertEqual(ResearchStepAttempt.objects.count(), 3)
        attempt = ResearchStepAttempt.objects.get(step_id="finalize")
        self.assertEqual(attempt.actual_usage["input_tokens"], 300)
        self.assertEqual(attempt.actual_cost, Decimal("1"))
        self.assertEqual(attempt.output_payload["provider_receipt"]["response_id"], "response-1")
        self.assertEqual(ResearchSettlement.objects.get().refunded_amount, Decimal("9"))
        self.assertIsNone(self.execute())
        self.assertEqual(self.session.post.call_count, 1)

    def test_durable_provider_receipt_survives_loss_before_final_checkpoint(self):
        original = self.repository.checkpoint
        def crash_final(lease, authority, steps, *, now):
            if "finalize" in steps:
                raise RuntimeError("simulated loss after confirmed provider receipt")
            return original(lease, authority, steps, now=now)
        with patch.object(self.repository, "checkpoint", side_effect=crash_final):
            with self.assertRaises(RuntimeError):
                self.execute()
        self.assertIsNotNone(self.execute(NOW + timedelta(seconds=121)))
        self.assertEqual(self.session.post.call_count, 1)
        self.assertEqual(ResearchStepAttempt.objects.filter(step_id="finalize").count(), 1)

    def test_cancel_during_provider_withholds_result_but_keeps_confirmed_usage(self):
        def cancel_then_reply(*args, **kwargs):
            self.repository.cancel(self.run.run_id, self.authority)
            return FakeResponse(chat_response(self.ids))
        self.session.post.side_effect = cancel_then_reply
        with self.assertRaises(ResearchContractError):
            self.execute()
        attempt = ResearchStepAttempt.objects.get(step_id="finalize")
        self.assertIsNone(attempt.output_payload)
        self.assertEqual(attempt.actual_usage["llm_calls"], 1)
        self.repository.recover(now=NOW)
        self.repository.settle(self.run.run_id, self.authority)
        self.assertEqual(ChatResearchRun.objects.get().state, "cancelled")
        self.assertFalse(PublishedResearchArtifact.objects.exists())
        self.assertEqual(ResearchSettlement.objects.get().confirmed_charge, Decimal("1"))

    def test_unknown_provider_outcome_is_held_without_retry_or_artifact(self):
        import requests
        self.session.post.side_effect = requests.Timeout("unknown")
        with self.assertRaises(ResearchProviderFailure):
            self.execute()
        self.repository.terminate(self.run.run_id, self.authority, state="failed", reason_code="dependency_error", now=NOW)
        settlement = self.repository.settle(self.run.run_id, self.authority)
        self.assertEqual(settlement.pending_hold, Decimal("1"))
        self.assertIsNone(settlement.refundable_amount)
        self.assertFalse(ResearchSettlement.objects.exists())
        self.assertFalse(PublishedResearchArtifact.objects.exists())
        self.assertEqual(self.session.post.call_count, 1)

    def test_revocation_during_provider_prevents_publication_without_erasing_usage(self):
        def revoke_then_reply(*args, **kwargs):
            self.warehouse.data[0]["is_active"] = False
            return FakeResponse(chat_response(self.ids))
        self.session.post.side_effect = revoke_then_reply
        with self.assertRaises(ResearchContractError):
            self.execute()
        self.assertFalse(PublishedResearchArtifact.objects.exists())
        self.assertEqual(ResearchStepAttempt.objects.get(step_id="finalize").actual_usage["llm_calls"], 1)

    def test_missing_root_stays_partial(self):
        self.session.post.return_value = FakeResponse(chat_response(self.ids[:1]))
        self.execute()
        artifact = self.repository.read_artifact(self.run.run_id, self.authority, self.source, now=NOW)
        self.assertEqual(artifact.answer_state, "partial")
        self.assertEqual(artifact.missing_obligations, (self.requirements[1].obligation_id,))

    def test_quota_failure_sets_r4_only_hold_and_blocks_new_admission(self):
        response = FakeResponse({"error": {"code": "insufficient_user_quota", "message": "balance=0"}})
        response.status_code = 400
        self.session.post.return_value = response
        with self.assertRaises(ResearchProviderFailure):
            self.execute()
        self.assertTrue(self.repository.provider_blocked(self.synth.provider_key))
        self.assertIsNotNone(ResearchStepAttempt.objects.get(step_id="finalize").provider_receipt)
        config = {"base_url": "https://provider.example/v1", "model": "test-model", "api_key": "test-key",
                  "api_kind": "chat_completions", "timeout_seconds": 30, "max_output_tokens": 2048}
        self.client.force_login(get_user_model().objects.get(pk=1))
        with override_settings(RESEARCH_ENABLED=True, RESEARCH_LIVE_MODE=True, RESEARCH_FIXTURE_MODE=False,
                               RESEARCH_MODEL_CONFIG=config):
            response = self.client.get("/api/v2/ai/research-capabilities")
            self.assertFalse(response.json()["enabled"])
            self.assertEqual(response.json()["unavailable_reason"], "provider_quota_exhausted")
        changed_model = {**config, "model": "other-model"}
        self.assertEqual(provider_key(config), provider_key(changed_model))
        self.repository.reset_provider_gate(self.synth.provider_key)
        self.assertFalse(self.repository.provider_blocked(self.synth.provider_key))

    def test_provider_hold_does_not_revoke_an_existing_source_authorized_artifact(self):
        self.execute()
        self.repository.block_provider(self.synth.provider_key)
        artifact = self.repository.read_artifact(self.run.run_id, self.authority, self.source, now=NOW)
        self.assertEqual(artifact.answer_state, "full")
