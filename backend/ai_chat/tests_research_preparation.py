"""Provider-free source packages, authorization and lossless reconnect controls."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
import json
from pathlib import Path
from unittest import SkipTest, TestCase as UnitTestCase
from unittest import skipUnless
from unittest.mock import patch

from django.apps import apps
if not apps.is_installed("ai_chat.research_store"):
    raise SkipTest("R4 preparation tests require the dedicated research profile")
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from jsonschema import Draft202012Validator, FormatChecker

from ai_chat.application.research.preparation import prepare_evidence, validate_preparation
from ai_chat.application.research.live import live_services, compile_live
from ai_chat.domain.research_contracts import ResearchContractError
from ai_chat.domain.research_execution import ResearchAuthority
from ai_chat.domain.research_preparation import ResearchPreparationSnapshot
from ai_chat.infrastructure.research_preparation_repository import ResearchPreparationRepository
from ai_chat.research_store.models import (ChatResearchRun, ResearchPreparation, ResearchReservation,
    ResearchStepAttempt, ResearchEvent, ResearchOwner, PublishedResearchArtifact)
from ai_chat.tests_research_live import NOW, source_fixture


class PreparationGuardsTests(UnitTestCase):
    def setUp(self):
        self.authority, self.warehouse, self.source, self.request, self.requirements = source_fixture()

    def prepare(self):
        return prepare_evidence(self.request, self.authority, self.source, clock=lambda: NOW)

    def test_package_roundtrip_has_exact_sources_and_no_findings(self):
        snapshot = self.prepare()
        self.assertEqual(snapshot.source_state, "ready")
        self.assertEqual(len(snapshot.evidence), 2)
        self.assertEqual(snapshot.evidence[0].observation.value, Decimal("-100"))
        self.assertNotIn("findings", snapshot.to_dict())
        self.assertEqual(ResearchPreparationSnapshot.from_dict(snapshot.to_dict()), snapshot)
        self.assertEqual(snapshot.expires_at, NOW + timedelta(hours=24))

    def test_missing_or_future_sources_are_empty_without_fabricated_answer(self):
        self.warehouse.data[0]["source_metadata"].pop("official_published_at")
        snapshot = self.prepare()
        self.assertEqual(snapshot.source_state, "empty")
        self.assertEqual(snapshot.missing_obligations, tuple(item.obligation_id for item in self.requirements))

    def test_source_revocation_epoch_change_and_expiration_invalidate_read(self):
        for mutation, code in ((lambda row: row.update(is_active=False), "source_forbidden"),
                               (lambda row: row["source_metadata"].update(review_revision=2), "source_changed")):
            with self.subTest(code=code):
                self.setUp()
                snapshot = self.prepare()
                mutation(self.warehouse.data[0])
                with self.assertRaises(ResearchContractError) as caught:
                    validate_preparation(snapshot, self.authority, self.source, now=NOW)
                self.assertEqual(caught.exception.code, code)
        self.setUp()
        snapshot = self.prepare()
        with self.assertRaises(ResearchContractError) as caught:
            validate_preparation(snapshot, self.authority, self.source, now=snapshot.expires_at)
        self.assertEqual(caught.exception.code, "source_expired")

    def test_changed_policy_invalidates_even_an_empty_package(self):
        self.warehouse.data[0]["is_active"] = False
        snapshot = self.prepare()
        self.source.policy = replace(self.source.policy, external_processing=False)
        with self.assertRaises(ResearchContractError) as caught:
            validate_preparation(snapshot, self.authority, self.source, now=NOW)
        self.assertEqual(caught.exception.code, "source_changed")

    def test_hidden_gaps_and_oversized_candidates_are_rejected(self):
        self.warehouse.data[0]["is_active"] = False
        snapshot = self.prepare()
        with self.assertRaises(ResearchContractError):
            replace(snapshot, missing_obligations=())
        self.setUp()
        candidate = self.source.retrieve(self.requirements[0], request=self.request, authority=self.authority)[0]
        with patch.object(self.source, "retrieve", return_value=(candidate,) * 33), self.assertRaises(ResearchContractError):
            self.prepare()

    def test_deadline_after_read_does_not_publish_a_package(self):
        now = [NOW]
        original = self.source.retrieve
        def slow(*args, **kwargs):
            result = original(*args, **kwargs)
            now[0] = NOW + timedelta(seconds=61)
            return result
        with patch.object(self.source, "retrieve", side_effect=slow), self.assertRaises(ResearchContractError) as caught:
            prepare_evidence(self.request, self.authority, self.source, clock=lambda: now[0])
        self.assertEqual(caught.exception.code, "deadline_exceeded")

    def test_source_only_mode_rejects_job_factory_before_provider_or_source_io(self):
        from types import SimpleNamespace
        settings = SimpleNamespace(RESEARCH_SOURCE_ONLY_MODE=True)
        with self.assertRaises(ResearchContractError) as caught:
            live_services(None, self.authority, settings=settings)
        self.assertEqual(caught.exception.code, "provider_deferred")

    def test_missing_or_malformed_policy_has_a_safe_typed_error(self):
        from ai_chat.application.research.live import load_policy
        for content in ("not-json", "null", "[]", '{"corpus_id":"test"}'):
            with patch("pathlib.Path.read_text", return_value=content), self.assertRaises(ResearchContractError) as caught:
                load_policy("not-a-real-file")
            self.assertEqual(caught.exception.code, "source_forbidden")

    def test_model_worker_refuses_source_profile_before_recovery_or_repository(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with override_settings(RESEARCH_ENABLED=True, RESEARCH_LIVE_MODE=True, RESEARCH_FIXTURE_MODE=False,
                               RESEARCH_SOURCE_ONLY_MODE=True), patch(
                "ai_chat.research_store.management.commands.research_fixture_worker.ResearchRepository",
                side_effect=AssertionError("Worker must stop before opening model jobs")):
            with self.assertRaises(CommandError):
                call_command("research_worker")


@override_settings(RESEARCH_ENABLED=True, RESEARCH_LIVE_MODE=True, RESEARCH_FIXTURE_MODE=False,
                   RESEARCH_SOURCE_ONLY_MODE=True, RESEARCH_MODEL_CONFIG={}, RESEARCH_PREPARATION_DAILY_LIMIT=20)
class PreparationApiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(pk=1, username="sources", password="test")
        self.authority, self.warehouse, self.source, self.request, self.requirements = source_fixture()
        self.store = ResearchPreparationRepository()
        self.store.provision_owner(self.authority)
        self.client.force_login(self.user)
        self.source_patch = patch("ai_chat.application.research.live.live_source_services", return_value=self.source)
        self.source_patch.start()
        self.addCleanup(self.source_patch.stop)
        self.clock_patch = patch("ai_chat.research_store.views.timezone.now", return_value=NOW)
        self.clock_patch.start()
        self.addCleanup(self.clock_patch.stop)
        # Any accidental provider HTTP invocation is an immediate failure.
        self.network = patch("requests.sessions.Session.request", side_effect=AssertionError("Provider IO forbidden"))
        self.network.start()
        self.addCleanup(self.network.stop)

    def post(self, request=None):
        return self.client.post("/api/v2/ai/research-preparations", json.dumps((request or self.request).to_dict()),
                                content_type="application/json")

    def test_admission_read_duplicate_and_no_billable_job_records(self):
        with patch.object(self.source, "retrieve", wraps=self.source.retrieve) as retrieve:
            response = self.post()
            self.assertEqual(response.status_code, 201)
            first = response.json()
            duplicate = self.post().json()
            self.assertTrue(duplicate["duplicate"])
            self.assertEqual(first["content_hash"], duplicate["content_hash"])
            self.assertEqual(retrieve.call_count, 2)
        opened = self.client.get("/api/v2/ai/research-preparations/" + first["manifest"]["preparation_id"])
        self.assertEqual(opened.json()["content_hash"], first["content_hash"])
        self.assertEqual(opened["Cache-Control"], "private, no-store")
        self.assertEqual(first["model_calls"], 0)
        for model in (ChatResearchRun, ResearchReservation, ResearchStepAttempt, PublishedResearchArtifact):
            self.assertEqual(model.objects.count(), 0)
        schema = json.loads((Path(__file__).resolve().parents[2] /
            "contracts/ai_chat/research/v1/research_evidence.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator({**schema, "$ref": "#/$defs/preparation_response"},
                             format_checker=FormatChecker()).validate(first)

    def test_capabilities_preserves_source_work_but_direct_job_post_is_refused(self):
        cap = self.client.get("/api/v2/ai/research-capabilities").json()
        self.assertFalse(cap["enabled"])
        self.assertTrue(cap["preparation_enabled"])
        self.assertEqual(cap["unavailable_reason"], "provider_deferred")
        response = self.client.post("/api/v2/ai/research-jobs", json.dumps(self.request.to_dict()), content_type="application/json")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error_code"], "provider_deferred")
        self.assertFalse(ChatResearchRun.objects.exists())

    def test_authentication_csrf_gate_and_client_authority_forgery(self):
        url = "/api/v2/ai/research-preparations"
        self.assertEqual(Client().post(url, "{}", content_type="application/json").status_code, 401)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.post(url, "{}", content_type="application/json").status_code, 403)
        with override_settings(RESEARCH_ENABLED=False):
            self.assertEqual(self.post().status_code, 403)
        raw = self.request.to_dict()
        raw["principal_id"] = "2"
        self.assertEqual(self.client.post(url, json.dumps(raw), content_type="application/json").status_code, 400)
        self.assertFalse(ResearchPreparation.objects.exists())

    def test_quota_and_conflicting_keys_are_refused_before_retrieval(self):
        self.post()
        with patch.object(self.source, "retrieve", side_effect=AssertionError("Must not retrieve")):
            self.assertEqual(self.post(replace(self.request, as_of=self.request.as_of - timedelta(days=1))).status_code, 409)
            with override_settings(RESEARCH_PREPARATION_DAILY_LIMIT=1):
                self.assertEqual(self.post(replace(self.request, idempotency_key="another-key")).status_code, 429)
                self.assertEqual(self.post().status_code, 200)

    def test_revoked_or_corrupted_package_returns_no_raw_source(self):
        first = self.post().json()
        url = "/api/v2/ai/research-preparations/" + first["manifest"]["preparation_id"]
        self.warehouse.data[0]["is_active"] = False
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("manifest", response.json())
        self.warehouse.data[0]["is_active"] = True
        row = ResearchPreparation.objects.get()
        row.manifest["evidence"][0]["observation"]["text"] = "tampered"
        row.save(update_fields=["manifest"])
        self.assertEqual(self.client.get(url).status_code, 409)

    def test_expired_read_and_duplicate_do_not_renew_the_old_package(self):
        first = self.post().json()
        with patch("ai_chat.research_store.views.timezone.now", return_value=NOW + timedelta(hours=24)):
            self.assertEqual(self.client.get("/api/v2/ai/research-preparations/" + first["manifest"]["preparation_id"]).status_code, 410)
            self.assertEqual(self.post().status_code, 410)
        self.assertEqual(ResearchPreparation.objects.count(), 1)

    def test_owner_revocation_during_source_work_prevents_save(self):
        original = self.source.retrieve
        def revoke(*args, **kwargs):
            ResearchOwner.objects.filter(principal_id="1").update(allowed=False, authorization_epoch=2)
            return original(*args, **kwargs)
        with patch.object(self.source, "retrieve", side_effect=revoke):
            self.assertEqual(self.post().status_code, 403)
        self.assertFalse(ResearchPreparation.objects.exists())

    def test_owner_scoped_history_and_stable_pagination_with_equal_timestamps(self):
        ids = []
        for index in range(3):
            ids.append(self.post(replace(self.request, idempotency_key=f"key-{index}")).json()["manifest"]["preparation_id"])
        first = self.client.get("/api/v2/ai/research-preparations?limit=2").json()
        second = self.client.get("/api/v2/ai/research-preparations?limit=2&before=" + first["next_cursor"]).json()
        schema = json.loads((Path(__file__).resolve().parents[2] /
            "contracts/ai_chat/research/v1/research_evidence.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator({**schema, "$ref": "#/$defs/preparation_history"}, format_checker=FormatChecker()).validate(first)
        self.assertEqual(set(item["preparation_id"] for item in first["items"] + second["items"]), set(ids))
        self.assertIsNone(second["next_cursor"])
        other = get_user_model().objects.create_user(pk=2, username="other")
        self.store.provision_owner(ResearchAuthority("user:2", "2", 0, 0, True))
        self.client.force_login(other)
        self.assertEqual(self.client.get("/api/v2/ai/research-preparations").json()["items"], [])
        # Check ownership before source validation on an opening too.
        self.assertEqual(self.client.get("/api/v2/ai/research-preparations/" + ids[0]).status_code, 404)
        self.assertEqual(self.client.get("/api/v2/ai/research-preparations?before=" + ids[0]).status_code, 404)

    def test_job_event_backlog_is_drained_without_skipping_at_terminal_state(self):
        plan = compile_live(self.request, now=NOW)
        run, _ = self.store.admit(self.request, plan, self.authority, allowance=Decimal("10"), pending_limit=2, now=NOW)
        row = ChatResearchRun.objects.get(pk=run.run_id)
        initial = row.event_sequence
        ResearchEvent.objects.bulk_create([ResearchEvent(run=row, sequence=initial + i, event_type="progress", payload={})
                                          for i in range(1, 301)])
        row.event_sequence += 300
        row.state = "failed"
        row.save(update_fields=["state", "event_sequence"])
        cursor, seen = 0, []
        for _ in range(3):
            page = self.client.get(f"/api/v2/ai/research-jobs/{run.run_id}?after={cursor}").json()
            seen.extend(event["sequence"] for event in page["events"])
            cursor = page["sequence"]
        self.assertEqual(seen, list(range(1, row.event_sequence + 1)))
        self.assertEqual(cursor, row.event_sequence)
        self.assertFalse(page["has_more"])
        self.assertEqual(self.client.get(f"/api/v2/ai/research-jobs/{run.run_id}?after={cursor + 1}").status_code, 400)

    def test_job_history_and_invalid_cursor_bounds(self):
        for index in range(3):
            request = replace(self.request, idempotency_key=f"job-{index}")
            self.store.admit(request, compile_live(request, now=NOW), self.authority,
                             allowance=Decimal("10"), pending_limit=10, now=NOW)
        first = self.client.get("/api/v2/ai/research-jobs?limit=2").json()
        second = self.client.get("/api/v2/ai/research-jobs?limit=2&before=" + first["next_cursor"]).json()
        schema = json.loads((Path(__file__).resolve().parents[2] /
            "contracts/ai_chat/research/v1/research_evidence.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator({**schema, "$ref": "#/$defs/job_history"}, format_checker=FormatChecker()).validate(first)
        self.assertEqual(len({item["job_id"] for item in first["items"] + second["items"]}), 3)
        for url in ("/api/v2/ai/research-jobs?limit=51", "/api/v2/ai/research-preparations?limit=0",
                    "/api/v2/ai/research-preparations?before=bad", "/api/v2/ai/research-jobs?limit=-1"):
            self.assertEqual(self.client.get(url).status_code, 400)


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL row locks")
class PreparationConcurrencyTests(TransactionTestCase):
    def setUp(self):
        get_user_model().objects.create_user(pk=1, username="sources-race")
        self.authority, _, self.source, self.request, _ = source_fixture()
        ResearchPreparationRepository().provision_owner(self.authority)

    def race(self, requests):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        barrier = Barrier(2)
        def invoke(request):
            close_old_connections()
            try:
                authority, _, source, _, _ = source_fixture()
                snapshot = prepare_evidence(request, authority, source, clock=lambda: NOW)
                barrier.wait(timeout=10)
                try:
                    return ResearchPreparationRepository().save(snapshot, authority, source, now=NOW, daily_limit=1)
                except ResearchContractError as exc:
                    return exc.code
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(invoke, requests))

    def test_simultaneous_same_key_returns_one_package_without_reservation(self):
        results = self.race([self.request, self.request])
        self.assertEqual(ResearchPreparation.objects.count(), 1)
        self.assertEqual(sorted(result[1] for result in results), [False, True])
        self.assertEqual(len({result[0].preparation_id for result in results}), 1)
        self.assertFalse(ResearchReservation.objects.exists())

    def test_owner_lock_prevents_daily_package_quota_race(self):
        results = self.race([self.request, replace(self.request, idempotency_key="second")])
        self.assertEqual(results.count("preparation_quota"), 1)
        self.assertEqual(ResearchPreparation.objects.count(), 1)
