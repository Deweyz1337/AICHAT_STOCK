"""HTTP owner derivation, gate-off, 202 admission, reconnect and access tests."""
import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from unittest import SkipTest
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
from ai_chat.research_store.models import ChatResearchRun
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
