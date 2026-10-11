"""Provider-free R4 preparation v2 contract and source/API regressions."""

from datetime import date, timedelta
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from unittest import SkipTest, TestCase as UnitTestCase
from unittest.mock import patch

from django.apps import apps

if not apps.is_installed("ai_chat.research_store"):
    raise SkipTest("R4 multi-objective preparation tests require the dedicated research profile")

from django.contrib.auth import get_user_model
from django.conf import settings
from django.test import Client, TestCase, override_settings
from jsonschema import Draft202012Validator, FormatChecker

from ai_chat.application.research.evidence import admit_observation
from ai_chat.application.research.live import requirements_for
from ai_chat.application.research.preparation import prepare_evidence, validate_preparation
from ai_chat.application.research.preparation_catalog import (
    OBJECTIVE_CATALOG,
    OBJECTIVE_ORDER,
    objective_options,
    requirements_for_preparation,
)
from ai_chat.domain.research_contracts import ResearchContractError, ResearchRequest, canonical_request_hash
from ai_chat.domain.research_execution import ResearchAuthority
from ai_chat.domain.research_preparation import ResearchPreparationSnapshot
from ai_chat.domain.research_preparation_request import (
    PREPARATION_REQUEST_KEYS,
    ResearchPreparationRequest,
    canonical_preparation_request_hash,
)
from ai_chat.infrastructure.research_preparation_repository import ResearchPreparationRepository
from ai_chat.research_store.models import (
    ChatResearchRun,
    PublishedResearchArtifact,
    ResearchCheckpoint,
    ResearchEvent,
    ResearchOutbox,
    ResearchPreparation,
    ResearchProviderGate,
    ResearchReservation,
    ResearchSettlement,
    ResearchStepAttempt,
    ResearchUsage,
)
from ai_chat.tests_research_live import NOW, live_request, live_row, source_fixture


ROOT = Path(__file__).resolve().parents[2]
V2_SCHEMA_PATH = ROOT / "contracts" / "ai_chat" / "research" / "v2" / "research_preparation.schema.json"

LABELS = {
    "dividends_paid": "Cổ tức đã trả",
    "repayments_of_borrowings": "Trả nợ vay gốc",
    "margin_lending": "Cho vay ký quỹ",
    "net_revenue": "Doanh thu thuần",
    "total_assets": "Tổng tài sản",
}
VALUES = {
    ("SSI", "dividends_paid"): Decimal("100"),
    ("SSI", "repayments_of_borrowings"): Decimal("200"),
    ("SSI", "margin_lending"): Decimal("300"),
    ("SSI", "net_revenue"): Decimal("400"),
    ("SSI", "total_assets"): Decimal("500"),
    ("ABC", "dividends_paid"): Decimal("1100"),
    ("ABC", "repayments_of_borrowings"): Decimal("1200"),
    ("ABC", "margin_lending"): Decimal("1300"),
    ("ABC", "net_revenue"): Decimal("1400"),
    ("ABC", "total_assets"): Decimal("1500"),
}


def v2_request(objectives=("dividends_paid",), entities=("SSI",), *, request_id="prep-request",
               idempotency_key="prep-key", as_of=date(2026, 10, 8), period_start=date(2025, 1, 1),
               period_end=date(2025, 12, 31), locale="vi", timezone="Asia/Ho_Chi_Minh"):
    return ResearchPreparationRequest(request_id, idempotency_key, tuple(objectives), tuple(entities), as_of,
                                      period_start, period_end, locale, timezone)


def v2_payload(objectives=("dividends_paid",), entities=("SSI",), *, request_id="prep-request",
               idempotency_key="prep-key", as_of="2026-10-08", period_start="2025-01-01",
               period_end="2025-12-31", locale="vi", timezone="Asia/Ho_Chi_Minh"):
    return {
        "schema_version": "research-preparation-request/v2",
        "request_id": request_id,
        "idempotency_key": idempotency_key,
        "objective_ids": list(objectives),
        "entity_ids": list(entities),
        "as_of": as_of,
        "period_start": period_start,
        "period_end": period_end,
        "locale": locale,
        "timezone": timezone,
    }


def source_row(entity, objective, value):
    """A deterministic synthetic row that preserves typed/raw-cell binding."""
    row = live_row()
    metric = objective
    label = LABELS[objective]
    instant = OBJECTIVE_CATALOG[objective].period_kind == "instant"
    column = "Số cuối năm" if instant else "Năm nay"
    raw_value = str(value)
    raw = f"| Khoản mục | {column} |\n|---|---|\n| {label} | {raw_value} |"
    cell = {
        "cell_id": f"cell-{entity}-{objective}",
        "role": "data",
        "status": "numeric",
        "unit": "VND",
        "period": "2025-12-31",
        "normalized_value": raw_value,
        "column_path": [column],
        "row_path": [label],
        "position": "closing" if instant else "flow",
        "raw_value": raw_value,
        "row_index": 2,
        "column_index": 1,
    }
    family = {}
    if objective == "margin_lending":
        cell["measure"] = "carrying_amount"
        family["table_family"] = "loans_and_credit_quality"
    row.update({
        "projection_id": int(hashlib.sha256(f"{entity}:{objective}".encode()).hexdigest()[:8], 16),
        "metric_key": metric,
        "value": Decimal(value),
        "unit": "VND",
        "fact_period": date(2025, 12, 31),
        "fact_consolidated": True,
        "projection_sha256": "a" * 64,
        "cell_id": cell["cell_id"],
        "chunk_id": f"chunk-{entity}-{objective}",
        "column_label": column,
        "row_label": label,
        "table_id": f"table-{entity}-{objective}",
        "content": raw,
        "content_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "chunk_metadata": {
            "table_contract": {"raw_markdown": raw},
            "typed_table_contract_v2": {
                "table_id": f"table-{entity}-{objective}",
                "cells": [cell],
                **family,
            },
        },
        "page_start": 20,
        "page_end": 20,
        "searchable": True,
        "document_id": f"document-{entity}",
        "ticker": entity,
        "document_period": date(2025, 12, 31),
        "report_type": "annual_audited_financial_statement",
        "consolidated": True,
        "tenant_key": "public",
        "corpus_id": "reviewed-corpus",
        "version_id": "source-v1",
        "source_sha256": "a" * 64,
        "source_uri": "https://example.com/synthetic-report.md",
        "source_metadata": {"official_published_at": "2026-03-27"},
        "lifecycle": "published",
        "is_active": True,
        "mechanical_acceptance": "accepted",
        "retrieval_acceptance": "accepted",
        "answer_acceptance": "accepted",
        "source_document_verified": True,
    })
    return row


def rows_for(objectives, entities):
    return [source_row(entity, objective, VALUES[(entity, objective)])
            for entity in entities for objective in objectives]


def source_for(rows):
    authority, warehouse, source, _, _ = source_fixture()
    warehouse.data = list(rows)
    def filtered_rows(*, entity, metric, period_end, corpus_id):
        return tuple(deepcopy(row) for row in warehouse.data
                     if row["ticker"] == entity and row["metric_key"] == metric
                     and row["fact_period"] == period_end and row["corpus_id"] == corpus_id)
    warehouse.rows = filtered_rows
    return authority, warehouse, source


def schema_validator(path, definition):
    schema = json.loads(path.read_text(encoding="utf-8"))
    return schema, Draft202012Validator({**schema, "$ref": f"#/$defs/{definition}"},
                                        format_checker=FormatChecker())


def model_effect_counts():
    models = (ChatResearchRun, ResearchReservation, ResearchStepAttempt, ResearchCheckpoint,
              ResearchOutbox, ResearchEvent, ResearchUsage, PublishedResearchArtifact, ResearchSettlement)
    return {model.__name__: model.objects.count() for model in models}


class PreparationV2ContractTests(UnitTestCase):
    def test_request_schema_has_exact_v2_fields_and_bounds(self):
        schema, validator = schema_validator(V2_SCHEMA_PATH, "preparation_request_v2")
        request = v2_payload(("net_revenue", "dividends_paid", "total_assets"), ("ABC", "SSI"))
        validator.validate(request)
        self.assertEqual(set(schema["$defs"]["preparation_request_v2"]["properties"]), PREPARATION_REQUEST_KEYS)
        self.assertEqual(schema["$defs"]["preparation_request_v2"]["properties"]["objective_ids"]["maxItems"], 3)
        self.assertEqual(schema["$defs"]["preparation_request_v2"]["properties"]["entity_ids"]["maxItems"], 2)
        self.assertEqual(ResearchPreparationRequest.from_dict(request).objective_ids,
                         ("dividends_paid", "net_revenue", "total_assets"))
        self.assertEqual(ResearchPreparationRequest.from_dict(request).entity_ids, ("ABC", "SSI"))

    def test_v1_and_v2_request_parsers_are_disjoint_and_v1_is_unchanged(self):
        authority, _, source, old_request, _ = source_fixture()
        v1_snapshot = prepare_evidence(old_request, authority, source, clock=lambda: NOW)
        v1_wire = v1_snapshot.to_dict()
        self.assertEqual(v1_wire["schema_version"], "research-preparation/v1")
        self.assertEqual(v1_wire["request"]["schema_version"], "research-request/v1")
        self.assertEqual(v1_wire["request_hash"], canonical_request_hash(old_request))
        self.assertEqual(ResearchPreparationSnapshot.from_dict(v1_wire).to_dict(), v1_wire)
        self.assertEqual(requirements_for(old_request), v1_snapshot.requirements)

        payload = v2_payload()
        self.assertEqual(ResearchPreparationRequest.from_dict(payload).to_dict(), payload)
        with self.assertRaises(ResearchContractError):
            ResearchRequest.from_dict(payload)
        with self.assertRaises(ResearchContractError):
            ResearchPreparationRequest.from_dict(old_request.to_dict())
        with self.assertRaises(ResearchContractError):
            ResearchPreparationRequest.from_dict({**payload, "question": "not a v2 field"})

    def test_invalid_catalog_axes_dates_locale_and_duplicate_ids_are_rejected(self):
        invalid = [
            ({"objective_ids": ["dividends_paid", "dividends_paid"]}, "invalid_request"),
            ({"entity_ids": ["SSI", "SSI"]}, "invalid_request"),
            ({"objective_ids": ["unknown_metric"]}, "unsupported_scope"),
            ({"objective_ids": ["dividends_paid", "repayments_of_borrowings", "net_revenue", "total_assets"]}, "unsupported_scope"),
            ({"entity_ids": ["SSI", "ABC", "XYZ"]}, "unsupported_scope"),
            ({"period_start": "2025-02-01"}, "unsupported_scope"),
            ({"period_end": "2025-09-30"}, "unsupported_scope"),
            ({"as_of": "2025-12-30"}, "unsupported_scope"),
            ({"locale": "en"}, "unsupported_scope"),
            ({"timezone": "not/a-zone"}, "invalid_request"),
        ]
        for changes, code in invalid:
            with self.subTest(changes=changes), self.assertRaises(ResearchContractError) as caught:
                ResearchPreparationRequest.from_dict({**v2_payload(), **changes})
            self.assertEqual(caught.exception.code, code)

    def test_canonical_hash_ignores_transport_ids_and_selection_order(self):
        first = v2_request(("total_assets", "dividends_paid", "net_revenue"), ("SSI", "ABC"))
        second = v2_request(("net_revenue", "total_assets", "dividends_paid"), ("ABC", "SSI"),
                            request_id="another-request", idempotency_key="another-key")
        self.assertEqual(first.objective_ids, second.objective_ids)
        self.assertEqual(first.entity_ids, second.entity_ids)
        self.assertEqual(canonical_preparation_request_hash(first), canonical_preparation_request_hash(second))

    def test_objective_compiler_has_exact_twelve_root_max_and_fixed_axes(self):
        request = v2_request(OBJECTIVE_ORDER[:3], ("ABC", "SSI"))
        requirements = requirements_for_preparation(request)
        self.assertEqual(len(requirements), 12)
        self.assertEqual(len({item.obligation_id for item in requirements}), 12)
        self.assertEqual({item.obligation_id for item in requirements}, {
            f"{prefix}:{entity}:{objective}"
            for entity in ("ABC", "SSI") for objective in request.objective_ids
            for prefix in ("metric", "excerpt")
        })
        for requirement in requirements:
            _, entity, objective = requirement.obligation_id.split(":")
            self.assertEqual(requirement.entity_id, entity)
            self.assertEqual(requirement.scope, "consolidated")
            self.assertEqual(requirement.unit, "VND")
            expected_kind = OBJECTIVE_CATALOG[objective].period_kind
            self.assertEqual(requirement.period_kind, expected_kind)
            if expected_kind == "instant":
                self.assertEqual(requirement.period_start, requirement.period_end)
            else:
                self.assertEqual(requirement.period_start, date(2025, 1, 1))
                self.assertEqual(requirement.period_end, date(2025, 12, 31))
        self.assertEqual(len(objective_options()), 5)

    def test_three_objectives_and_two_entities_keep_evidence_scoped_and_schema_valid(self):
        objectives = ("dividends_paid", "margin_lending", "net_revenue")
        entities = ("SSI", "ABC")
        request = v2_request(objectives, entities)
        authority, _, source = source_for(rows_for(objectives, entities))
        snapshot = prepare_evidence(request, authority, source, clock=lambda: NOW)

        self.assertEqual(snapshot.source_state, "ready")
        self.assertEqual(len(snapshot.requirements), 12)
        self.assertEqual(len(snapshot.evidence), 12)
        self.assertEqual(snapshot.missing_obligations, ())
        by_root = {item.observation.reference.obligation_id: item.observation for item in snapshot.evidence}
        self.assertEqual(set(by_root), {item.obligation_id for item in snapshot.requirements})
        for root, observation in by_root.items():
            prefix, entity, objective = root.split(":")
            self.assertEqual(observation.reference.entity_id, entity)
            if prefix == "metric":
                self.assertEqual(observation.value, VALUES[(entity, objective)])
            else:
                self.assertIsNone(observation.value)
                self.assertIn(entity, observation.text)
                self.assertIn(LABELS[objective], observation.text)

        schema, validator = schema_validator(V2_SCHEMA_PATH, "preparation")
        validator.validate(snapshot.to_dict())
        self.assertEqual(schema["$defs"]["preparation"]["properties"]["requirements"]["maxItems"], 12)
        self.assertEqual(ResearchPreparationSnapshot.from_dict(snapshot.to_dict()), snapshot)

    def test_partial_package_preserves_entity_objective_specific_gaps(self):
        objectives = ("dividends_paid", "net_revenue")
        entities = ("SSI", "ABC")
        request = v2_request(objectives, entities)
        authority, _, source = source_for([
            source_row("SSI", "dividends_paid", VALUES[("SSI", "dividends_paid")]),
            source_row("ABC", "net_revenue", VALUES[("ABC", "net_revenue")]),
        ])
        snapshot = prepare_evidence(request, authority, source, clock=lambda: NOW)
        expected_covered = {
            "metric:SSI:dividends_paid", "excerpt:SSI:dividends_paid",
            "metric:ABC:net_revenue", "excerpt:ABC:net_revenue",
        }
        expected_missing = {
            "metric:ABC:dividends_paid", "excerpt:ABC:dividends_paid",
            "metric:SSI:net_revenue", "excerpt:SSI:net_revenue",
        }
        self.assertEqual(snapshot.source_state, "partial")
        self.assertEqual({item.observation.reference.obligation_id for item in snapshot.evidence}, expected_covered)
        self.assertEqual(set(snapshot.missing_obligations), expected_missing)
        self.assertTrue(all(item.observation.reference.entity_id in {"SSI", "ABC"} for item in snapshot.evidence))

    def test_conflicting_source_rows_leave_both_roots_missing_without_order_choice(self):
        first = source_row("SSI", "dividends_paid", Decimal("100"))
        conflict = source_row("SSI", "dividends_paid", Decimal("200"))
        request = v2_request()
        for rows in ([first, conflict], [conflict, first]):
            authority, _, source = source_for(rows)
            snapshot = prepare_evidence(request, authority, source, clock=lambda: NOW)
            self.assertEqual(snapshot.source_state, "empty")
            self.assertEqual(set(snapshot.missing_obligations), {
                "metric:SSI:dividends_paid", "excerpt:SSI:dividends_paid"})

    def test_wrong_unit_scope_year_or_publication_clock_stays_a_gap(self):
        mutations = (
            lambda row: row.update(unit="million_VND"),
            lambda row: row["chunk_metadata"]["typed_table_contract_v2"]["cells"][0].update(unit="million_VND"),
            lambda row: row.update(fact_consolidated=False),
            lambda row: row["chunk_metadata"]["typed_table_contract_v2"]["cells"][0].update(period="2024-12-31"),
            lambda row: row["chunk_metadata"]["typed_table_contract_v2"]["cells"][0].update(column_path=["Năm trước"]),
            lambda row: row["source_metadata"].update(official_published_at="2026-10-09"),
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                row = source_row("SSI", "dividends_paid", Decimal("100"))
                mutation(row)
                authority, _, source = source_for([row])
                snapshot = prepare_evidence(v2_request(), authority, source, clock=lambda: NOW)
                self.assertEqual(snapshot.source_state, "empty")
                self.assertEqual(set(snapshot.missing_obligations), {
                    "metric:SSI:dividends_paid", "excerpt:SSI:dividends_paid"})

    def test_per_root_candidate_bound_and_total_package_bound_are_enforced(self):
        request = v2_request(OBJECTIVE_ORDER[:3], ("SSI", "ABC"))
        authority, _, source = source_for(rows_for(OBJECTIVE_ORDER[:3], ("SSI", "ABC")))
        requirements = requirements_for_preparation(request)
        source_request = request.to_research_request()
        candidate = source.retrieve(requirements[0], request=source_request, authority=authority)[0]
        with patch.object(source, "retrieve", return_value=(candidate,) * 33):
            with self.assertRaises(ResearchContractError) as caught:
                prepare_evidence(request, authority, source, clock=lambda: NOW)
            self.assertEqual(caught.exception.code, "ambiguous_evidence")

        accepted = admit_observation(candidate, requirements[0], source_request, authority, source, now=NOW)
        with patch.object(source, "retrieve", return_value=(candidate,) * 11), \
                patch("ai_chat.application.research.preparation.admit_observation", return_value=accepted):
            with self.assertRaises(ResearchContractError) as caught:
                prepare_evidence(request, authority, source, clock=lambda: NOW)
            self.assertEqual(caught.exception.code, "invalid_preparation")


@override_settings(RESEARCH_ENABLED=True, RESEARCH_LIVE_MODE=True, RESEARCH_FIXTURE_MODE=False,
                   RESEARCH_SOURCE_ONLY_MODE=True, RESEARCH_MODEL_CONFIG={},
                   RESEARCH_PREPARATION_DAILY_LIMIT=20)
class PreparationV2ApiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(pk=1, username="r4-v2-source", password="test")
        self.authority, self.warehouse, self.source = source_for(rows_for(OBJECTIVE_ORDER, ("SSI", "ABC")))
        self.store = ResearchPreparationRepository()
        self.store.provision_owner(self.authority)
        self.client.force_login(self.user)
        self.source_patch = patch("ai_chat.application.research.live.live_source_services", return_value=self.source)
        self.source_patch.start()
        self.addCleanup(self.source_patch.stop)
        self.clock_patch = patch("ai_chat.research_store.views.timezone.now", return_value=NOW)
        self.clock_patch.start()
        self.addCleanup(self.clock_patch.stop)
        self.network = patch("requests.sessions.Session.request", side_effect=AssertionError("Provider IO forbidden"))
        self.network.start()
        self.addCleanup(self.network.stop)

    def post(self, request=None, payload=None):
        body = payload if payload is not None else (request or v2_request()).to_dict()
        return self.client.post("/api/v2/ai/research-preparations", json.dumps(body), content_type="application/json")

    def post_raw_pairs(self, pairs):
        # Preserve duplicate top-level keys; json.dumps(dict) would erase the case.
        body = "{" + ",".join(json.dumps(key) + ":" + json.dumps(value) for key, value in pairs) + "}"
        return self.client.post("/api/v2/ai/research-preparations", body, content_type="application/json")

    def test_api_multiobjective_schema_hash_replay_and_history(self):
        request = v2_request(("net_revenue", "dividends_paid", "total_assets"), ("SSI", "ABC"))
        response = self.post(request)
        self.assertEqual(response.status_code, 201)
        first = response.json()
        _, response_validator = schema_validator(V2_SCHEMA_PATH, "preparation_response")
        response_validator.validate(first)
        self.assertEqual(first["schema_version"], "research-preparation-response/v2")
        self.assertEqual(first["manifest"]["schema_version"], "research-preparation/v2")
        self.assertEqual(first["source_state"], "ready")
        self.assertEqual(first["model_calls"], 0)
        self.assertEqual(len(first["manifest"]["requirements"]), 12)
        self.assertEqual(first["manifest"]["request"]["objective_ids"], ["dividends_paid", "net_revenue", "total_assets"])
        self.assertEqual(first["manifest"]["request"]["entity_ids"], ["ABC", "SSI"])

        equivalent = v2_request(("total_assets", "net_revenue", "dividends_paid"), ("ABC", "SSI"),
                                 request_id="transport-retry", idempotency_key=request.idempotency_key)
        duplicate = self.post(equivalent)
        self.assertEqual(duplicate.status_code, 200)
        self.assertTrue(duplicate.json()["duplicate"])
        self.assertEqual(duplicate.json()["content_hash"], first["content_hash"])
        self.assertEqual(ResearchPreparation.objects.count(), 1)

        opened = self.client.get("/api/v2/ai/research-preparations/" + first["manifest"]["preparation_id"])
        self.assertEqual(opened.status_code, 200)
        self.assertEqual(opened.json()["content_hash"], first["content_hash"])
        self.assertEqual(opened["Cache-Control"], "private, no-store")
        history = self.client.get("/api/v2/ai/research-preparations?limit=10").json()
        _, history_validator = schema_validator(V2_SCHEMA_PATH, "preparation_history")
        history_validator.validate(history)
        self.assertEqual(history["schema_version"], "research-preparation-history/v1")
        self.assertEqual(len(history["items"]), 1)
        self.assertIn("Cổ tức đã trả", history["items"][0]["question"])
        self.assertEqual(model_effect_counts(), {key: 0 for key in model_effect_counts()})

    def test_api_semantic_conflict_quota_and_rights_revalidation(self):
        first_response = self.post(v2_request())
        self.assertEqual(first_response.status_code, 201)
        first = first_response.json()
        conflicting = v2_request(("repayments_of_borrowings",), ("SSI",), idempotency_key="prep-key")
        with patch.object(self.source, "retrieve", side_effect=AssertionError("Conflict/quota must be rejected before source IO")):
            self.assertEqual(self.post(conflicting).status_code, 409)
            with override_settings(RESEARCH_PREPARATION_DAILY_LIMIT=1):
                self.assertEqual(self.post(v2_request(idempotency_key="second-key")).status_code, 429)
        with override_settings(RESEARCH_PREPARATION_DAILY_LIMIT=1):
            self.assertEqual(self.post(v2_request()).status_code, 200)

        url = "/api/v2/ai/research-preparations/" + first["manifest"]["preparation_id"]
        next(row for row in self.warehouse.data if row["ticker"] == "SSI" and row["metric_key"] == "dividends_paid")["is_active"] = False
        denied = self.client.get(url)
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn("manifest", denied.json())

    def test_many_root_deadline_exhaustion_returns_without_saving(self):
        request = v2_request(OBJECTIVE_ORDER[:3], ("SSI", "ABC"))
        requirements = requirements_for_preparation(request)
        ticks = 0

        def advancing_clock():
            nonlocal ticks
            ticks += 1
            return NOW + timedelta(seconds=ticks * 3)

        def prepare_with_deadline_clock(source_request, authority, source, *, clock):
            return prepare_evidence(source_request, authority, source, clock=advancing_clock)

        with patch("ai_chat.application.research.preparation.prepare_evidence", side_effect=prepare_with_deadline_clock), \
                patch.object(self.source, "retrieve", wraps=self.source.retrieve) as retrieve:
            response = self.post(request)
        self.assertEqual(response.status_code, 504)
        self.assertEqual(response.json()["error_code"], "deadline_exceeded")
        self.assertGreater(len(retrieve.call_args_list), 0)
        self.assertLess(len(retrieve.call_args_list), len(requirements))
        self.assertEqual(ResearchPreparation.objects.count(), 0)

    def test_second_entity_revocation_and_source_epoch_change_block_get_and_replay(self):
        cases = (
            ("dividends_paid", "revoke", "source_forbidden"),
            ("total_assets", "epoch", "source_changed"),
        )
        for objective, change, error_code in cases:
            with self.subTest(objective=objective, change=change):
                request = v2_request((objective,), ("SSI", "ABC"),
                                     request_id=f"{objective}-{change}", idempotency_key=f"{objective}-{change}")
                created = self.post(request)
                self.assertEqual(created.status_code, 201)
                self.assertEqual(created.json()["source_state"], "ready")
                package_id = created.json()["manifest"]["preparation_id"]
                second_entity_row = next(row for row in self.warehouse.data
                                         if row["ticker"] == "ABC" and row["metric_key"] == objective)
                if change == "revoke":
                    second_entity_row["source_metadata"]["rights_status"] = "revoked"
                else:
                    second_entity_row["source_metadata"]["source_revision"] = "epoch-change-on-ABC"

                opened = self.client.get("/api/v2/ai/research-preparations/" + package_id)
                replay = self.post(request)
                for blocked in (opened, replay):
                    self.assertIn(blocked.status_code, (403, 409))
                    self.assertEqual(blocked.json()["error_code"], error_code)
                    self.assertNotIn("manifest", blocked.json())

    def test_expiry_and_pinned_policy_change_block_empty_v2_packages(self):
        empty_authority, empty_warehouse, empty_source = source_for([])
        self.authority, self.warehouse, self.source = empty_authority, empty_warehouse, empty_source
        self.source_patch.stop()
        self.source_patch = patch("ai_chat.application.research.live.live_source_services", return_value=self.source)
        self.source_patch.start()
        self.addCleanup(self.source_patch.stop)

        expired_request = v2_request(idempotency_key="empty-expiry")
        expired = self.post(expired_request)
        self.assertEqual(expired.status_code, 201)
        self.assertEqual(expired.json()["source_state"], "empty")
        expired_id = expired.json()["manifest"]["preparation_id"]
        with patch("ai_chat.research_store.views.timezone.now", return_value=NOW + timedelta(hours=24)):
            denied = self.client.get("/api/v2/ai/research-preparations/" + expired_id)
        self.assertEqual(denied.status_code, 410)
        self.assertEqual(denied.json()["error_code"], "source_expired")
        self.assertNotIn("manifest", denied.json())

        policy_request = v2_request(idempotency_key="empty-policy-change")
        policy_package = self.post(policy_request)
        self.assertEqual(policy_package.status_code, 201)
        self.assertEqual(policy_package.json()["source_state"], "empty")
        policy_id = policy_package.json()["manifest"]["preparation_id"]
        self.source.policy = replace(self.source.policy, version="changed-pinned-policy/v2")
        changed = self.client.get("/api/v2/ai/research-preparations/" + policy_id)
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(changed.json()["error_code"], "source_changed")
        self.assertNotIn("manifest", changed.json())

    def test_source_only_profile_reports_zero_model_effects_and_keeps_v1_job_gate(self):
        self.assertEqual(model_effect_counts(), {key: 0 for key in model_effect_counts()})
        cap = self.client.get("/api/v2/ai/research-capabilities").json()
        self.assertFalse(cap["enabled"])
        self.assertTrue(cap["preparation_enabled"])
        self.assertEqual(cap["unavailable_reason"], "provider_deferred")
        self.assertEqual(self.post(v2_request()).json()["model_calls"], 0)
        self.assertEqual(settings.RESEARCH_MODEL_CONFIG, {})
        before = model_effect_counts()
        old_v1_job = live_request().to_dict()
        blocked = self.client.post("/api/v2/ai/research-jobs", json.dumps(old_v1_job), content_type="application/json")
        self.assertEqual(blocked.status_code, 503)
        self.assertEqual(blocked.json()["error_code"], "provider_deferred")
        self.assertEqual(model_effect_counts(), before)
        self.assertEqual(ResearchProviderGate.objects.count(), 0)

    def test_v1_source_request_remains_supported_and_v2_rejects_extra_or_oversized_json(self):
        payload = v2_payload()
        bad = {**payload, "question": "legacy request field"}
        self.assertEqual(self.post(payload=bad).status_code, 400)
        legacy = self.post(payload=live_request().to_dict())
        self.assertEqual(legacy.status_code, 201)
        self.assertEqual(legacy.json()["schema_version"], "research-preparation-response/v1")
        oversized = {**payload, "unused": "x" * 33000}
        self.assertEqual(self.post(payload=oversized).status_code, 400)
        self.assertEqual(ResearchPreparation.objects.count(), 1)

    def test_duplicate_json_keys_are_rejected_for_v2_but_legacy_v1_keeps_last_value(self):
        v2 = v2_payload()
        pairs = list(v2.items())
        duplicate_objective = pairs + [("objective_ids", ["total_assets"])]
        with patch.object(self.source, "retrieve", side_effect=AssertionError("Invalid v2 JSON must fail before source IO")):
            self.assertEqual(self.post_raw_pairs(duplicate_objective).status_code, 400)

            for first_version, last_version in (
                ("research-preparation-request/v2", "research-request/v1"),
                ("research-request/v1", "research-preparation-request/v2"),
            ):
                versionless = [(key, value) for key, value in pairs if key != "schema_version"]
                self.assertEqual(self.post_raw_pairs(
                    [("schema_version", first_version), *versionless, ("schema_version", last_version)]
                ).status_code, 400)

        legacy = live_request().to_dict()
        legacy_pairs = []
        for key, value in legacy.items():
            if key == "question":
                legacy_pairs.append((key, "unsupported first duplicate value"))
            else:
                legacy_pairs.append((key, value))
        legacy_pairs.append(("question", legacy["question"]))
        accepted = self.post_raw_pairs(legacy_pairs)
        self.assertEqual(accepted.status_code, 201)
        self.assertEqual(accepted.json()["schema_version"], "research-preparation-response/v1")
