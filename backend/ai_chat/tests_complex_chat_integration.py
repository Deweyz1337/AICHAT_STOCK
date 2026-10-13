"""Offline SQLite/auth/fencing/history checks for one complex ChatTurn."""
import json
from dataclasses import replace
from datetime import timedelta
from unittest import SkipTest
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

if not apps.is_installed("ai_chat"):
    raise SkipTest("Complex Chat integration requires the isolated Chat profile")

from ai_chat.application.complex_chat.executor import ComplexChatExecutor
from ai_chat.complex_chat_integration import (
    execute_complex_turn,
    guarded_complex_answer,
)
from ai_chat.domain.complex_chat import SourceBatch
from ai_chat.domain.contracts import Answer, AuthorizationContext, TurnRequest
from ai_chat.infrastructure.complex_chat_repository import (
    ComplexChatRepository,
    ComplexRunError,
)
from ai_chat.models import (
    ChatConversation,
    ChatEvent,
    ChatTurn,
    ChatUsageLedger,
    ComplexChatRun,
)
from ai_chat.tests_complex_chat import ClaimComposer, candidate, grant_for


class CurrentAuthority:
    def __init__(self):
        self.revoked = False
        self.epoch = "source-1"
        self.ttl = timedelta(hours=1)

    def current_grant(self, item, auth, *, now):
        return replace(grant_for(item), tenant_key=auth.tenant_key, principal_id=auth.principal_id,
            policy_epoch=auth.policy_version, source_epoch=self.epoch,
            valid_until=timezone.now() + self.ttl, revoked=self.revoked)


class PlannedSource:
    def retrieve(self, obligation, request, auth, *, now, max_attempts=1):
        year = int(obligation.periods[0][:4])
        ticker = obligation.entities[0]
        item = candidate(obligation.obligation_id, entity=ticker, year=year,
                         value="100" if year == 2023 else "120", kind="R1" if obligation.kind == "metric" else "R2")
        item = replace(item, evidence_id=obligation.obligation_id + ":source")
        return SourceBatch(obligation_id=obligation.obligation_id, candidates=(item,),
                           coverage="exact", complete_set=True)


class ComplexChatIntegrationTests(TransactionTestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(username="complex-test", password="test", email="test@example.invalid")
        key = f"user:{self.user.pk}"
        self.auth = AuthorizationContext(tenant_key=key, principal_id=key, service_plan="internal", locale="vi")
        self.now = timezone.now()
        self.repository = ComplexChatRepository()
        self.source_authority = CurrentAuthority()
        self.override = override_settings(AI_CHAT_COMPLEX_SOURCE_AUTHORITY=self.source_authority)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.request = TurnRequest(text="So sánh chất lượng tăng trưởng doanh thu SSI trong năm 2023 và 2024",
                                   ticker="SSI", idempotency_key="same-question", capability_id="complex_question_answer", locale="vi")
        self.client.force_login(self.user)

    def admitted(self):
        return self.repository.admit(self.auth, self.request, now=self.now)[0]

    def executor(self, composer=None):
        return ComplexChatExecutor(source_port=PlannedSource(), source_authority=self.source_authority,
                                   composer=composer or ClaimComposer(fixture=True))

    def test_duplicate_admission_is_one_turn_run_conversation_and_reserve(self):
        first, created = self.repository.admit(self.auth, self.request, now=self.now)
        second, replay = self.repository.admit(self.auth, self.request, now=self.now)
        self.assertTrue(created)
        self.assertFalse(replay)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual((ChatTurn.objects.count(), ComplexChatRun.objects.count(), ChatConversation.objects.count(), ChatUsageLedger.objects.count()), (1, 1, 1, 1))

    def test_key_cannot_change_question_or_switch_interactive_branch(self):
        turn = self.admitted()
        with self.assertRaises(ComplexRunError):
            self.repository.admit(self.auth, replace(self.request, text=self.request.text + " khác"), now=self.now)
        turn.capability = "financial_fact"
        turn.save()
        with self.assertRaises(ComplexRunError):
            self.repository.admit(self.auth, self.request, now=self.now)
        self.assertEqual(ComplexChatRun.objects.count(), 1)

    def test_guest_cannot_admit_or_create_conversation(self):
        guest = AuthorizationContext(tenant_key="public", principal_id="guest:test")
        with self.assertRaises(ComplexRunError):
            self.repository.admit(guest, self.request, now=self.now)
        self.assertEqual(ChatConversation.objects.count(), 0)
        from ai_chat.views import _runtime_catalog
        self.assertEqual(next(item for item in _runtime_catalog("free")
            if item["capability_id"] == "complex_question_answer")["status"], "gated")

    def test_cross_owner_conversation_cannot_be_reused(self):
        other = ChatConversation.objects.create(tenant_key="user:other", principal_id="user:other")
        with self.assertRaises(ComplexRunError):
            self.repository.admit(self.auth, replace(self.request, conversation_id=str(other.pk)), now=self.now)
        self.assertFalse(ChatTurn.objects.exists())

    def test_pending_quota_is_bounded_without_reset(self):
        self.admitted()
        self.repository.admit(self.auth, replace(self.request, idempotency_key="second"), now=self.now)
        with self.assertRaises(ComplexRunError):
            self.repository.admit(self.auth, replace(self.request, idempotency_key="third"), now=self.now)
        self.assertEqual(ComplexChatRun.objects.count(), 2)

    def test_cancel_invalidates_lease_and_late_publication(self):
        turn = self.admitted()
        epoch, _, _ = self.repository.acquire(turn.pk, self.auth, now=self.now)
        self.repository.mark_composition(turn.pk, epoch, self.auth, now=self.now)
        self.repository.cancel(turn.pk, self.auth, now=self.now)
        answer = Answer("insufficient", "late", "complex_question_answer")
        with self.assertRaises(ComplexRunError):
            self.repository.publish(turn.pk, epoch, self.auth, answer, now=self.now, revalidate=lambda *a, **k: True)
        turn.refresh_from_db()
        self.assertEqual(turn.status, "cancelled")
        self.assertEqual(turn.answer_text, "")
        self.assertIsNone(ChatUsageLedger.objects.get(turn=turn, entry_type="settle").cost_usd)

    def test_expired_queued_request_closes_without_dispatch(self):
        turn = self.admitted()
        self.assertIsNone(self.repository.acquire(turn.pk, self.auth, now=self.now + timedelta(seconds=31)))
        turn.refresh_from_db()
        self.assertEqual(turn.status, "failed")
        self.assertFalse(turn.complex_run.model_dispatched)

    def test_dispatch_crash_is_unknown_and_never_recomposed(self):
        turn = self.admitted()
        epoch, _, _ = self.repository.acquire(turn.pk, self.auth, now=self.now)
        self.repository.mark_composition(turn.pk, epoch, self.auth, now=self.now)
        self.assertIsNone(self.repository.acquire(turn.pk, self.auth, now=self.now + timedelta(seconds=121)))
        turn.refresh_from_db()
        self.assertEqual(turn.error_code, "PROVIDER_OUTCOME_UNKNOWN")
        self.assertEqual(turn.complex_run.cost_status, "unknown")

    def test_source_only_recovery_fences_old_worker_and_keeps_total_source_budget(self):
        turn = self.admitted()
        old, _, _ = self.repository.acquire(turn.pk, self.auth, now=self.now)
        self.repository.reserve_source_call(turn.pk, old, self.auth, now=self.now)
        new, _, _ = self.repository.acquire(turn.pk, self.auth, now=self.now + timedelta(seconds=31))
        self.assertGreater(new, old)
        with self.assertRaises(ComplexRunError):
            self.repository.mark_composition(turn.pk, old, self.auth, now=self.now + timedelta(seconds=32))
        self.assertEqual(ComplexChatRun.objects.get(turn=turn).source_calls, 1)

    def test_worker_publishes_same_turn_once_and_no_report_artifact(self):
        turn = self.admitted()
        composer = ClaimComposer(fixture=True)
        result = execute_complex_turn(turn.pk, executor=self.executor(composer))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(composer.calls, 1)
        self.assertEqual(execute_complex_turn(turn.pk, executor=self.executor(composer))["status"], "completed")
        self.assertEqual(composer.calls, 1)
        self.assertEqual(ChatUsageLedger.objects.filter(turn=turn, entry_type="settle").count(), 1)
        self.assertFalse(ChatEvent.objects.filter(turn=turn, event_type="token").exists())
        from ai_chat.research_store.models import PublishedResearchArtifact
        self.assertEqual(PublishedResearchArtifact.objects.count(), 0)

    def test_revocation_hides_detail_history_and_context(self):
        turn = self.admitted()
        self.assertEqual(execute_complex_turn(turn.pk, executor=self.executor())["status"], "completed")
        turn.refresh_from_db()
        self.assertTrue(guarded_complex_answer(turn).evidence)
        later = ChatTurn.objects.create(tenant_key=self.auth.tenant_key, principal_id=self.auth.principal_id,
            conversation=turn.conversation, idempotency_key="later", input_text="vì sao", capability="financial_fact")
        from ai_chat.infrastructure.repository import ChatTurnRepository
        self.assertEqual(ChatTurnRepository().conversation_context(later), {})
        self.source_authority.revoked = True
        from ai_chat.views import _turn_payload
        payload = _turn_payload(turn)
        self.assertEqual(payload["evidence"], [])
        self.assertEqual(payload["answer"]["degradation"], "source_authorization_changed")
        self.assertEqual(ChatTurnRepository().conversation_context(later), {})

    def test_stored_text_tamper_is_not_replayed(self):
        turn = self.admitted()
        self.assertEqual(execute_complex_turn(turn.pk, executor=self.executor())["status"], "completed")
        turn.refresh_from_db()
        turn.answer_text = "tampered"
        turn.save()
        self.assertNotEqual(guarded_complex_answer(turn).text, "tampered")

    def test_entitlement_revoked_during_composition_cannot_publish(self):
        turn = self.admitted()
        original = ClaimComposer(fixture=True)
        dispatch = original.dispatch
        def revoke(prepared):
            result = dispatch(prepared)
            self.user.is_superuser = False
            self.user.save(update_fields=["is_superuser"])
            return result
        original.dispatch = revoke
        with override_settings(AI_CHAT_COMPLEX_ALLOWED_PLANS=("internal",)):
            result = execute_complex_turn(turn.pk, executor=self.executor(original))
        turn.refresh_from_db()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(turn.answer_text, "")
        self.assertEqual(turn.error_code, "AUTHORIZATION_CHANGED")
        self.assertIsNone(ChatUsageLedger.objects.get(turn=turn, entry_type="settle").cost_usd)

    def test_history_http_revalidates_and_sse_has_no_source_bytes(self):
        turn = self.admitted()
        self.assertEqual(execute_complex_turn(turn.pk, executor=self.executor())["status"], "completed")
        history = self.client.get(f"/api/v2/ai/chat/conversations/{turn.conversation_id}/turns")
        self.assertEqual(history.status_code, 200)
        self.assertTrue(history.json()["turns"][0]["evidence"])
        self.source_authority.revoked = True
        denied = self.client.get(f"/api/v2/ai/chat/conversations/{turn.conversation_id}/turns")
        self.assertEqual(denied.json()["turns"][0]["evidence"], [])
        events = self.client.get(f"/api/v2/ai/chat/turns/{turn.pk}/events")
        self.assertEqual(events.status_code, 200)
        raw = b"".join(events.streaming_content)
        self.assertNotIn(b"revenue was", raw)
        self.assertIn(b"done", raw)

    def test_actual_chat_post_returns_pending_same_turn_and_get_does_not_execute(self):
        payload = {"text": self.request.text, "ticker": "SSI", "idempotency_key": "http", "capability_id": "complex_question_answer"}
        response = self.client.post("/api/v2/ai/chat/turns", json.dumps(payload), content_type="application/json")
        self.assertEqual(response.status_code, 202, response.content)
        turn_id = response.json()["turn_id"]
        fetched = self.client.get(f"/api/v2/ai/chat/turns/{turn_id}")
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json()["status"], "queued")
        self.assertFalse(ComplexChatRun.objects.get(turn_id=turn_id).model_dispatched)
        from pathlib import Path

        import jsonschema
        schema = json.loads((Path(__file__).resolve().parents[2] / "contracts/ai_chat/v2/chat_turn_response.schema.json").read_text())
        jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(fetched.json())

    @override_settings(AI_CHAT_COMPLEX_ENABLED=False)
    def test_flag_off_blocks_explicit_complex_request_without_effects(self):
        payload = {"text": self.request.text, "idempotency_key": "http", "capability_id": "complex_question_answer"}
        response = self.client.post("/api/v2/ai/chat/turns", json.dumps(payload), content_type="application/json")
        self.assertEqual(response.status_code, 404)
        self.assertFalse(ComplexChatRun.objects.exists())

    def test_malformed_authorization_never_falls_back_to_session(self):
        payload = {"text": self.request.text, "idempotency_key": "http", "capability_id": "complex_question_answer"}
        response = self.client.post("/api/v2/ai/chat/turns", json.dumps(payload), content_type="application/json", HTTP_AUTHORIZATION="Basic invalid")
        self.assertEqual(response.status_code, 401)
        self.assertFalse(ComplexChatRun.objects.exists())

    def test_safe_no_api_answer_and_clarification_stay_in_chat(self):
        for index, text in enumerate((self.request.text, "Phân tích sâu SSI")):
            turn, _ = self.repository.admit(self.auth, replace(self.request, text=text,
                idempotency_key=f"no-api-{index}"), now=timezone.now())
            with override_settings(AI_CHAT_COMPLEX_MODEL_CONFIG={"enabled": False}):
                self.assertEqual(execute_complex_turn(turn.pk)["status"], "completed")
            turn.refresh_from_db()
            self.assertEqual(turn.answer_payload["state"], "insufficient" if index == 0 else "clarify")
            self.assertFalse(turn.complex_run.model_dispatched)
            self.assertEqual(guarded_complex_answer(turn).degradation, turn.answer_payload["degradation"])

    @override_settings(AI_CHAT_COMPLEX_WORKER_ENABLED=False)
    def test_missing_worker_gates_before_admission(self):
        response = self.client.post("/api/v2/ai/chat/turns", json.dumps({"text": self.request.text,
            "idempotency_key": "disabled-worker", "capability_id": "complex_question_answer"}), content_type="application/json")
        self.assertEqual(response.status_code, 404)
        self.assertFalse(ComplexChatRun.objects.exists())

    def test_simple_question_cannot_force_complex_branch(self):
        response = self.client.post("/api/v2/ai/chat/turns", json.dumps({"text": "Doanh thu SSI năm 2024",
            "idempotency_key": "simple", "capability_id": "complex_question_answer"}), content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ComplexChatRun.objects.exists())

    def test_malformed_cutoff_and_duplicate_fields_never_admit(self):
        for cutoff in ("not-a-date", "2024-01-01junk", "2024-02-31"):
            response = self.client.post("/api/v2/ai/chat/turns", json.dumps({"text": self.request.text,
                "known_as_of": cutoff, "idempotency_key": "bad-date", "capability_id": "complex_question_answer"}), content_type="application/json")
            self.assertEqual(response.status_code, 400)
        body = '{"text": "Phân tích sâu SSI", "idempotency_key":"a", "idempotency_key":"b"}'
        self.assertEqual(self.client.post("/api/v2/ai/chat/turns", body, content_type="application/json").status_code, 400)
        self.assertFalse(ComplexChatRun.objects.exists())

    def test_lost_enqueue_recovery_redelivers_durable_run_without_recomposition(self):
        turn = self.admitted()
        from ai_chat.complex_chat_tasks import recover_complex_chat_tasks
        with override_settings(AI_CHAT_COMPLEX_RECOVERY_ENABLED=True), patch(
                "ai_chat.complex_chat_tasks.enqueue_complex_chat_turn") as enqueue:
            result = recover_complex_chat_tasks.run()
            self.assertEqual(result["delivered"], 1)
            enqueue.assert_called_once_with(str(turn.pk))
        self.assertEqual(execute_complex_turn(turn.pk, executor=self.executor())["status"], "completed")
        with override_settings(AI_CHAT_COMPLEX_RECOVERY_ENABLED=True), patch(
                "ai_chat.complex_chat_tasks.enqueue_complex_chat_turn") as enqueue:
            self.assertEqual(recover_complex_chat_tasks.run()["delivered"], 0)
            enqueue.assert_not_called()

    def test_inactive_queued_user_is_closed_without_call(self):
        turn = self.admitted()
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.assertEqual(execute_complex_turn(turn.pk, executor=self.executor())["status"], "failed")
        turn.refresh_from_db()
        self.assertFalse(turn.complex_run.model_dispatched)
        self.assertEqual(turn.error_code, "AUTHORIZATION_CHANGED")

    def test_followup_inherits_only_fresh_axes_and_replay_keeps_original_scope(self):
        historical = replace(self.request, known_as_of="2026-01-01")
        turn, _ = self.repository.admit(self.auth, historical, now=timezone.now())
        self.assertEqual(execute_complex_turn(turn.pk, executor=self.executor())["status"], "completed")
        from ai_chat.complex_chat_integration import _followup_scope
        followup = replace(self.request, text="Phân tích sâu vì sao", ticker=None,
            conversation_id=str(turn.conversation_id), idempotency_key="followup")
        scoped = _followup_scope(followup, self.auth)
        self.assertEqual(scoped.context["complex_entities"], ["SSI"])
        self.assertEqual(scoped.context["complex_periods"], ["2023", "2024"])
        self.assertEqual(scoped.known_as_of, "2026-01-01")
        explicit = _followup_scope(replace(followup, text="Phân tích sâu FPT năm 2025", known_as_of="2026-02-01"), self.auth)
        self.assertNotIn("complex_entities", explicit.context)
        self.assertNotIn("complex_periods", explicit.context)
        self.assertEqual(explicit.known_as_of, "2026-02-01")
        later, _ = self.repository.admit(self.auth, scoped, now=timezone.now())
        self.source_authority.revoked = True
        self.assertEqual(_followup_scope(replace(followup, idempotency_key="new"), self.auth).context, {})
        self.assertEqual(_followup_scope(followup, self.auth).context, scoped.context)
        self.assertEqual(str(later.conversation_id), str(turn.conversation_id))

    def test_visibility_deadline_cannot_exceed_source_ttl(self):
        turn = self.admitted()
        self.assertEqual(execute_complex_turn(turn.pk, executor=self.executor())["status"], "completed")
        self.source_authority.ttl = timedelta(seconds=3)
        turn.refresh_from_db()
        from datetime import datetime

        from ai_chat.views import _turn_payload
        payload = _turn_payload(turn)
        self.assertLessEqual(datetime.fromisoformat(payload["complex_revalidate_at"]), timezone.now() + timedelta(seconds=3))
        self.source_authority.ttl = timedelta(seconds=-1)
        self.assertEqual(_turn_payload(turn)["evidence"], [])

    def test_session_csrf_is_required_before_complex_admission(self):
        from django.test import Client
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        body = json.dumps({"text": self.request.text, "idempotency_key": "csrf", "capability_id": "complex_question_answer"})
        self.assertEqual(strict.post("/api/v2/ai/chat/turns", body, content_type="application/json").status_code, 403)
        self.assertFalse(ComplexChatRun.objects.exists())
        strict.get("/api/v2/ai/chat/capabilities")
        token = strict.cookies["csrftoken"].value
        self.assertEqual(strict.post("/api/v2/ai/chat/turns", body, content_type="application/json", HTTP_X_CSRFTOKEN=token).status_code, 202)

    def test_configured_boundary_wires_separate_aliases_mapping_and_epoch(self):
        from pathlib import Path
        from types import SimpleNamespace

        from ai_chat.complex_chat_integration import configured_source_boundary
        epoch = lambda auth, *, now: "current-auth-epoch"
        config = {"AI_CHAT_COMPLEX_SOURCE_AUTHORITY": None, "AI_CHAT_COMPLEX_SOURCE_IDENTITY": None,
            "AI_CHAT_COMPLEX_SOURCE_POLICY_PATH": str(Path(__file__).resolve().parent / "fixture-policy-not-present.json"),
            "AI_CHAT_COMPLEX_CORPUS_ID": "exact-corpus", "AI_CHAT_COMPLEX_FINANCIAL_DATABASE_ALIAS": "default",
            "AI_CHAT_COMPLEX_KNOWLEDGE_DATABASE_ALIAS": "knowledge", "AI_CHAT_COMPLEX_AUTHORIZATION_EPOCH_RESOLVER": epoch}
        with override_settings(**config), patch("ai_chat.infrastructure.complex_chat_records.DjangoComplexChatRecords", autospec=True) as constructor:
            constructor.return_value = SimpleNamespace(corpus_id="exact-corpus")
            authority, identity = configured_source_boundary()
            self.assertIs(authority, identity)
            self.assertIs(authority.authorization_epoch_resolver, epoch)
            self.assertEqual(constructor.call_args.kwargs["financial_database_alias"], "default")
            self.assertEqual(constructor.call_args.kwargs["knowledge_database_alias"], "knowledge")
            self.assertEqual(constructor.return_value.source_tenant_resolver, authority.source_context)

    @override_settings(AI_CHAT_COMPLEX_MANUAL_WORKER=False, AI_CHAT_V2_ASYNC_EXECUTION=True,
                       AI_CHAT_COMPLEX_RECOVERY_ENABLED=True, CELERY_BEAT_SCHEDULE={})
    def test_async_without_periodic_recovery_schedule_stays_gated(self):
        from ai_chat.complex_chat_integration import complex_chat_enabled
        self.assertFalse(complex_chat_enabled())
        schedule = {"complex-recovery": {"task": "ai_chat.complex_chat.recover", "schedule": 5,
            "options": {"queue": "ai_chat_complex"}}}
        with override_settings(CELERY_BEAT_SCHEDULE=schedule):
            self.assertTrue(complex_chat_enabled())

    def test_existing_capability_selection_is_not_intercepted_by_complex(self):
        from django.test import RequestFactory

        from ai_chat.complex_chat_integration import maybe_admit_complex
        request = RequestFactory().post("/api/v2/ai/chat/turns", "{}", content_type="application/json")
        self.assertIsNone(maybe_admit_complex(request, replace(self.request, capability_id="financial_fact"), self.auth))
        self.assertIsNone(maybe_admit_complex(request, replace(self.request, text="Giá SSI hôm nay", capability_id=None), self.auth))
        self.assertFalse(ComplexChatRun.objects.exists())
