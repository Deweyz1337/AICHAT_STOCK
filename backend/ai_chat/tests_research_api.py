"""HTTP owner derivation, gate-off, 202 admission, reconnect and access tests."""
import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from unittest import SkipTest
from unittest.mock import patch
from uuid import uuid4
from django.apps import apps

if not apps.is_installed("ai_chat.research_store"):
    raise SkipTest("R4 API tests require config.settings_research_test")

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from django.core.management import call_command
from io import StringIO

from ai_chat.application.research.local_fixture import FIXTURE_QUESTION, fixture_services
from ai_chat.domain.research_execution import ResearchAuthority
from ai_chat.domain.research_contracts import ResearchContractError
from ai_chat.infrastructure.research_repository import ResearchRepository
from ai_chat.research_store.models import ChatResearchRun, ResearchOwner
from ai_chat.tests_research_contracts import make_request


@override_settings(RESEARCH_ENABLED=True, RESEARCH_FIXTURE_MODE=True)
class ResearchApiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="researcher", password="test-only-password")
        self.authority = ResearchAuthority(f"user:{self.user.pk}", str(self.user.pk), 0, 0, True)
        self.repository = ResearchRepository()
        self.repository.provision_owner(self.authority)
        self.client.force_login(self.user)
        self.request = make_request(entity_ids=("DEMO",), question=FIXTURE_QUESTION, as_of=date(2026, 10, 8))

    def post(self, payload=None):
        return self.client.post("/api/v2/ai/research-jobs", data=json.dumps(payload or self.request.to_dict()),
                                content_type="application/json")

    @staticmethod
    def native_job_request(**overrides):
        payload = {
            "schema_version": "research-job-request/v2",
            "request_id": "native-request-001",
            "idempotency_key": "native-key-001",
            "preparation_id": str(uuid4()),
            "preparation_content_hash": "a" * 64,
            "finalization_mode": "closed_evidence_selection",
        }
        payload.update(overrides)
        return payload

    def post_raw(self, body, *, content_type="application/json", path="/api/v2/ai/research-jobs", client=None, **extra):
        return (client or self.client).post(path, data=body, content_type=content_type, **extra)

    @staticmethod
    def native_effect_counts():
        from ai_chat.research_store.models import (
            ChatResearchRun,
            PublishedResearchArtifact,
            ResearchCheckpoint,
            ResearchEvent,
            ResearchOutbox,
            ResearchOwner,
            ResearchPreparation,
            ResearchProviderGate,
            ResearchReservation,
            ResearchSettlement,
            ResearchStepAttempt,
            ResearchUsage,
        )

        models = (
            ResearchOwner, ResearchProviderGate, ResearchPreparation, ChatResearchRun,
            ResearchReservation, ResearchStepAttempt, ResearchCheckpoint, ResearchOutbox,
            ResearchEvent, ResearchUsage, PublishedResearchArtifact, ResearchSettlement,
        )
        return {model.__name__: model.objects.count() for model in models}

    def test_gate_off_never_creates_run(self):
        with override_settings(RESEARCH_ENABLED=False):
            self.assertEqual(self.post().status_code, 403)
        self.assertEqual(ChatResearchRun.objects.count(), 0)

    def test_authentication_csrf_and_no_client_authority(self):
        anonymous = Client().post("/api/v2/ai/research-jobs", data="{}", content_type="application/json")
        self.assertEqual(anonymous.status_code, 401)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.post("/api/v2/ai/research-jobs", data="{}", content_type="application/json").status_code, 403)
        for key in ("tenant_id", "principal_id", "accepted", "model", "tools"):
            payload = self.request.to_dict()
            payload[key] = "forged"
            self.assertEqual(self.post(payload).status_code, 400)
        self.assertFalse(ChatResearchRun.objects.exists())

    def test_research_sessions_do_not_overwrite_existing_chat_cookie_names(self):
        from django.conf import settings
        self.assertEqual(settings.SESSION_COOKIE_NAME, "r4_fixture_session")
        self.assertEqual(settings.CSRF_COOKIE_NAME, "r4_fixture_csrf")
        self.client.cookies["sessionid"] = "preserved-main-chat-session"
        self.client.cookies["csrftoken"] = "preserved-main-chat-csrf"
        response = self.client.get("/research")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("sessionid", response.cookies)
        self.assertNotIn("csrftoken", response.cookies)

    def test_202_duplicate_and_conflicting_request(self):
        first, duplicate = self.post(), self.post()
        self.assertEqual(first.status_code, 202)
        self.assertEqual(first.json()["job_id"], duplicate.json()["job_id"])
        self.assertTrue(duplicate.json()["duplicate"])
        changed = replace(self.request, as_of=date(2026, 10, 7))
        self.assertEqual(self.post(changed.to_dict()).status_code, 409)

    def test_api_wire_schema_and_page_is_independent(self):
        path = Path(__file__).resolve().parents[2] / "contracts/ai_chat/research/v1/research_evidence.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        admission = self.post().json()
        Draft202012Validator({**schema, "$ref": "#/$defs/admission"}, format_checker=FormatChecker()).validate(admission)
        status = self.client.get(f"/api/v2/ai/research-jobs/{admission['job_id']}").json()
        Draft202012Validator({**schema, "$ref": "#/$defs/status"}, format_checker=FormatChecker()).validate(status)
        page = self.client.get("/research")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "csrfmiddlewaretoken")
        self.assertContains(page, "report.textContent=artifact.rendered_text")

    def test_status_reconnect_cancel_and_draft_artifact_unavailable(self):
        job_id = self.post().json()["job_id"]
        status = self.client.get(f"/api/v2/ai/research-jobs/{job_id}").json()
        self.assertEqual(status["job"]["state"], "queued")
        cursor = status["sequence"]
        self.assertEqual(self.client.get(f"/api/v2/ai/research-jobs/{job_id}?after={cursor}").json()["events"], [])
        self.assertEqual(self.client.get(f"/api/v2/ai/research-jobs/{job_id}/artifact").status_code, 404)
        self.assertEqual(self.client.post(f"/api/v2/ai/research-jobs/{job_id}/cancel").status_code, 202)
        self.repository.recover(now=timezone.now())
        self.assertEqual(self.client.get(f"/api/v2/ai/research-jobs/{job_id}").json()["job"]["state"], "cancelled")

    def test_other_user_cannot_read_cancel_or_get_artifact(self):
        job_id = self.post().json()["job_id"]
        other = get_user_model().objects.create_user(username="other")
        self.repository.provision_owner(ResearchAuthority(f"user:{other.pk}", str(other.pk), 0, 0, True))
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/api/v2/ai/research-jobs/{job_id}").status_code, 404)
        self.assertEqual(self.client.post(f"/api/v2/ai/research-jobs/{job_id}/cancel").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v2/ai/research-jobs/{job_id}/artifact").status_code, 404)

    def test_real_question_directional_and_wrong_fixture_scope_remain_gated(self):
        for request in (replace(self.request, entity_ids=("HPG",)), replace(self.request, question="Should I buy?"),
                        replace(self.request, answer_kind="directional_outlook", horizon_months=12)):
            self.assertEqual(self.post(request.to_dict()).status_code, 422)
        self.assertFalse(ChatResearchRun.objects.exists())

    def test_fixture_worker_completes_independently_and_artifact_reads_after_reload(self):
        job_id = self.post().json()["job_id"]
        pipeline, source, requirements = fixture_services(self.repository, self.authority, now=timezone.now())
        pipeline.execute(job_id, self.authority, requirements, clock=timezone.now)
        response = self.client.get(f"/api/v2/ai/research-jobs/{job_id}/artifact")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["manifest"]["fixture"])
        self.assertEqual(response.json()["manifest"]["answer_state"], "full")
        self.assertEqual(self.client.get(f"/api/v2/ai/research-jobs/{job_id}").json()["job"]["state"], "completed")

    def test_background_worker_rechecks_disabled_user_before_any_io(self):
        job_id = self.post().json()["job_id"]
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        call_command("research_fixture_worker", stdout=StringIO())
        run = ChatResearchRun.objects.get(pk=job_id)
        self.assertEqual(run.state, "failed")
        self.assertEqual(run.error_code, "authorization_changed")
        self.assertFalse(run.attempts.exists())

    def test_user_revocation_during_synthesis_blocks_late_output_and_publication(self):
        from unittest.mock import patch
        job_id = self.post().json()["job_id"]
        pipeline, _, requirements = fixture_services(self.repository, self.authority, now=timezone.now())
        original = pipeline.synthesizer.finalize
        def revoke(evidence, **kwargs):
            self.user.is_active = False
            self.user.save(update_fields=["is_active"])
            return original(evidence, **kwargs)
        with patch.object(pipeline.synthesizer, "finalize", side_effect=revoke), self.assertRaises(ResearchContractError):
            pipeline.execute(job_id, self.authority, requirements, clock=timezone.now)
        run = ChatResearchRun.objects.get(pk=job_id)
        self.assertIsNone(run.attempts.get(step_id="finalize").output_payload)
        self.assertEqual(run.attempts.get(step_id="finalize").cost_outcome, "confirmed")
        self.assertFalse(hasattr(run, "artifact"))

    def test_native_job_v2_is_provider_deferred_before_any_admission_or_source_effect(self):
        class ForbiddenModelConfig:
            def __bool__(self):
                raise AssertionError("native v2 gate must not inspect model configuration")

            def __getitem__(self, key):
                raise AssertionError("native v2 gate must not inspect model configuration")

            def get(self, *args, **kwargs):
                raise AssertionError("native v2 gate must not inspect model configuration")

        from ai_chat.infrastructure.research_preparation_repository import ResearchPreparationRepository

        before = self.native_effect_counts()
        forbidden = AssertionError("native v2 must stop before provider/source/repository work")
        with override_settings(RESEARCH_LIVE_MODE=True, RESEARCH_FIXTURE_MODE=False,
                               RESEARCH_SOURCE_ONLY_MODE=False, RESEARCH_MODEL_CONFIG=ForbiddenModelConfig()), \
             patch("ai_chat.application.research.live.live_services", side_effect=forbidden), \
             patch("ai_chat.application.research.live.live_source_services", side_effect=forbidden), \
             patch.object(ResearchRepository, "admit", side_effect=forbidden), \
             patch.object(ResearchRepository, "provider_blocked", side_effect=forbidden), \
             patch.object(ResearchPreparationRepository, "lookup", side_effect=forbidden), \
             patch.object(ResearchPreparationRepository, "preflight", side_effect=forbidden), \
             patch.object(ResearchPreparationRepository, "save", side_effect=forbidden), \
             patch.object(ResearchPreparationRepository, "read", side_effect=forbidden):
            response = self.post_raw(json.dumps(self.native_job_request()))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json().get("error_code"), "provider_deferred")
        self.assertEqual(self.native_effect_counts(), before)

    def test_native_job_v2_strict_shapes_reject_before_effects(self):
        payload = self.native_job_request()

        def with_duplicate(key, first, second):
            if key == "schema_version":
                pairs = [(key, first), (key, second)]
            else:
                pairs = [("schema_version", payload["schema_version"]), (key, first), (key, second)]
            pairs.extend((name, value) for name, value in payload.items()
                         if name not in {"schema_version", key})
            return "{" + ",".join(json.dumps(name) + ":" + json.dumps(value) for name, value in pairs) + "}"

        duplicate_version_native_first = with_duplicate(
            "schema_version", payload["schema_version"], "research-request/v1"
        )
        duplicate_version_v1_first = with_duplicate(
            "schema_version", "research-request/v1", payload["schema_version"]
        )
        duplicate_idempotency = with_duplicate("idempotency_key", "native-key-001", "second-key")
        nested_extra = json.dumps({**payload, "unreviewed": {"client_authority": {"allowed": True}}})
        unknown_version = json.dumps({**payload, "schema_version": "research-job-request/v99"})
        invalid_uuid = json.dumps({**payload, "preparation_id": "not-a-uuid"})
        invalid_hash = json.dumps({**payload, "preparation_content_hash": "A" * 64})
        boolean_field = json.dumps({**payload, "request_id": True})
        invalid_mode = json.dumps({**payload, "finalization_mode": "provider_selected"})
        nonfinite_hash = json.dumps(payload).replace(json.dumps(payload["preparation_content_hash"]), "NaN", 1)
        oversized_body = "{" + '"padding":"' + ("x" * 32768) + '"}'

        invalid_bodies = (
            ("duplicate schema, native then v1", duplicate_version_native_first, "application/json"),
            ("duplicate schema, v1 then native", duplicate_version_v1_first, "application/json"),
            ("duplicate request key", duplicate_idempotency, "application/json"),
            ("unknown version", unknown_version, "application/json"),
            ("nested unknown authority", nested_extra, "application/json"),
            ("non-finite number", nonfinite_hash, "application/json"),
            ("invalid UUID", invalid_uuid, "application/json"),
            ("invalid hash", invalid_hash, "application/json"),
            ("boolean in string field", boolean_field, "application/json"),
            ("unsupported finalization mode", invalid_mode, "application/json"),
            ("oversized body", oversized_body, "application/json"),
            ("wrong content type", json.dumps(payload), "text/plain"),
        )
        before = self.native_effect_counts()
        for label, body, content_type in invalid_bodies:
            with self.subTest(case=label):
                response = self.post_raw(body, content_type=content_type)
                self.assertIn(response.status_code, (400, 415, 422))
                self.assertEqual(self.native_effect_counts(), before)

    def test_authentication_and_enforced_csrf_are_distinct_for_native_job_v2(self):
        body = json.dumps(self.native_job_request())
        before = self.native_effect_counts()
        anonymous = Client(enforce_csrf_checks=True)
        anonymous_capabilities = anonymous.get("/api/v2/ai/research-capabilities")
        self.assertEqual(anonymous_capabilities.status_code, 200)
        anonymous_token = anonymous.cookies["r4_fixture_csrf"].value
        self.assertTrue(anonymous_token)
        anonymous_valid_csrf = self.post_raw(
            body, client=anonymous, HTTP_X_CSRFTOKEN=anonymous_token
        )
        self.assertEqual(anonymous_valid_csrf.status_code, 401)

        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        missing_token = self.post_raw(body, client=strict)
        self.assertEqual(missing_token.status_code, 403)

        page = strict.get("/research")
        self.assertEqual(page.status_code, 200)
        token = page.cookies["r4_fixture_csrf"].value
        valid_csrf = self.post_raw(body, client=strict, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(valid_csrf.status_code, 503)
        self.assertEqual(valid_csrf.json().get("error_code"), "provider_deferred")
        self.assertEqual(self.native_effect_counts(), before)

    def test_gated_and_owner_denied_native_job_v2_have_no_research_effects(self):
        before = self.native_effect_counts()
        with override_settings(RESEARCH_ENABLED=False):
            gated = self.post_raw(json.dumps(self.native_job_request()))
        self.assertEqual(gated.status_code, 403)
        self.assertEqual(gated.json().get("error_code"), "research_gated")
        self.assertEqual(self.native_effect_counts(), before)

        ResearchOwner.objects.filter(principal_id=str(self.user.pk)).update(allowed=False)
        before_owner_denial = self.native_effect_counts()
        denied = self.post_raw(json.dumps(self.native_job_request()))
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json().get("error_code"), "authorization_changed")
        self.assertEqual(self.native_effect_counts(), before_owner_denial)

    def test_source_only_v1_job_stays_provider_deferred_without_admission(self):
        before = self.native_effect_counts()
        with override_settings(RESEARCH_LIVE_MODE=True, RESEARCH_FIXTURE_MODE=False,
                               RESEARCH_SOURCE_ONLY_MODE=True):
            response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json().get("error_code"), "provider_deferred")
        self.assertEqual(self.native_effect_counts(), before)

    def test_native_preparation_v2_and_native_job_v2_remain_separate_contracts(self):
        from ai_chat.domain.research_preparation_request import ResearchPreparationRequest

        preparation = ResearchPreparationRequest(
            request_id="preparation-only-request",
            idempotency_key="preparation-only-key",
            objective_ids=("net_revenue",),
            entity_ids=("VCB",),
            as_of=date(2026, 10, 8),
            period_start=date(2025, 1, 1),
            period_end=date(2025, 12, 31),
        )
        job_v2 = self.native_job_request()
        before = self.native_effect_counts()

        preparation_sent_as_job = self.post_raw(json.dumps(preparation.to_dict()))
        self.assertIn(preparation_sent_as_job.status_code, (400, 422))
        job_sent_as_preparation = self.post_raw(
            json.dumps(job_v2), path="/api/v2/ai/research-preparations"
        )
        self.assertIn(job_sent_as_preparation.status_code, (400, 422))
        self.assertEqual(self.native_effect_counts(), before)
