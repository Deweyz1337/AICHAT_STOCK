"""Prepared evidence bundle handoff tests; no model or provider work is allowed."""

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
from unittest import SkipTest
from unittest.mock import patch

from django.apps import apps

if not apps.is_installed("ai_chat.research_store"):
    raise SkipTest("R4 prepared-bundle tests require the dedicated research profile")

from django.contrib.auth import get_user_model
from django.test import TestCase
from jsonschema import Draft202012Validator, FormatChecker

from ai_chat.application.research.preparation import prepare_evidence
from ai_chat.application.research.prepared_bundle import load_prepared_bundle
from ai_chat.domain.research_contracts import ResearchContractError
from ai_chat.domain.research_preparation import PREPARATION_SCHEMA_V1, PREPARATION_SCHEMA_V2
from ai_chat.domain.research_prepared_bundle import PreparedEvidenceBundle
from ai_chat.infrastructure.research_preparation_repository import ResearchPreparationRepository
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
from ai_chat.tests_research_live import NOW, source_fixture
from ai_chat.tests_research_multitarget import (
    OBJECTIVE_ORDER,
    rows_for,
    source_for,
    source_row,
    v2_request,
)


ROOT = Path(__file__).resolve().parents[2]
BUNDLE_SCHEMA_PATH = ROOT / "contracts" / "ai_chat" / "research" / "v2" / "research_prepared_bundle.schema.json"
MODEL_EFFECT_MODELS = (
    ResearchPreparation,
    ChatResearchRun,
    ResearchReservation,
    ResearchStepAttempt,
    ResearchCheckpoint,
    ResearchOutbox,
    ResearchEvent,
    ResearchUsage,
    PublishedResearchArtifact,
    ResearchSettlement,
    ResearchProviderGate,
)


def bundle_schema_validator():
    schema = json.loads(BUNDLE_SCHEMA_PATH.read_text(encoding="utf-8"))
    return schema, Draft202012Validator(schema, format_checker=FormatChecker())


def model_effect_counts():
    return {model.__name__: model.objects.count() for model in MODEL_EFFECT_MODELS}


class PreparedEvidenceBundleTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_user(pk=1, username="prepared-bundle-owner")
        self.authority, self.warehouse, self.source, self.v1_request, _ = source_fixture()
        self.repository = ResearchPreparationRepository()
        self.repository.provision_owner(self.authority)

    def save_preparation(self, request, authority=None, source=None):
        authority = authority or self.authority
        source = source or self.source
        snapshot = prepare_evidence(request, authority, source, clock=lambda: NOW)
        self.repository.save(snapshot, authority, source, now=NOW)
        return snapshot

    def load(self, snapshot, authority=None, source=None, *, clock=lambda: NOW, expected_hash=None):
        return load_prepared_bundle(
            self.repository,
            snapshot.preparation_id,
            expected_hash or snapshot.content_hash,
            authority or self.authority,
            source or self.source,
            clock=clock,
        )

    @staticmethod
    def obligations_by_root(bundle):
        return {
            obligation.obligation_id: obligation
            for objective in bundle.objectives
            for entity in objective.entities
            for obligation in entity.obligations
        }

    def test_v1_preparation_projects_one_exact_root_pair_and_roundtrips_schema_hash(self):
        snapshot = self.save_preparation(self.v1_request)
        bundle = self.load(snapshot)

        self.assertEqual(bundle.original_preparation_schema, PREPARATION_SCHEMA_V1)
        self.assertEqual(bundle.preparation_id, snapshot.preparation_id)
        self.assertEqual(bundle.preparation_content_hash, snapshot.content_hash)
        self.assertEqual(bundle.request_hash, snapshot.request_hash)
        self.assertEqual(bundle.source_policy_hash, snapshot.source_policy_hash)
        self.assertEqual(bundle.as_of, self.v1_request.as_of)
        self.assertEqual(bundle.prepared_at, snapshot.prepared_at)
        self.assertEqual(bundle.expires_at, snapshot.expires_at)
        self.assertEqual(bundle.model_calls, 0)
        self.assertEqual(bundle.continuation_gate, "model_selection_and_provider_gate_required")
        self.assertEqual(len(bundle.objectives), 1, "legacy v1 is projected only through its allowed one-objective template")
        self.assertEqual(tuple(item.kind for item in bundle.objectives[0].entities[0].obligations), ("metric", "excerpt"))
        self.assertEqual({item.status for item in bundle.objectives[0].entities[0].obligations}, {"covered"})

        schema, validator = bundle_schema_validator()
        validator.validate(bundle.to_dict())
        self.assertEqual(bundle.to_dict()["schema_version"], "research-prepared-bundle/v1")
        restored = PreparedEvidenceBundle.from_dict(bundle.to_dict())
        self.assertEqual(restored, bundle)
        self.assertEqual(restored.content_hash, bundle.content_hash)
        self.assertEqual(bundle.bundle_hash, bundle.content_hash)
        self.assertEqual(self.load(snapshot), bundle)

        with self.assertRaises(ResearchContractError):
            self.load(snapshot, expected_hash="0" * 64)

    def test_v2_matrix_is_exact_objective_entity_cartesian_product(self):
        objectives = ("total_assets", "margin_lending", "net_revenue")
        entities = ("SSI", "ABC")
        authority, _, source = source_for(rows_for(objectives, entities))
        snapshot = self.save_preparation(v2_request(objectives, entities), authority, source)
        bundle = self.load(snapshot, authority, source)

        self.assertEqual(bundle.original_preparation_schema, PREPARATION_SCHEMA_V2)
        self.assertEqual(tuple(item.objective_id for item in bundle.objectives),
                         tuple(item for item in OBJECTIVE_ORDER if item in objectives))
        self.assertEqual(len(bundle.evidence), 12)
        obligations = self.obligations_by_root(bundle)
        expected_roots = {
            f"{kind}:{entity}:{objective}"
            for objective in objectives for entity in entities for kind in ("metric", "excerpt")
        }
        self.assertEqual(set(obligations), expected_roots)
        self.assertEqual(len(obligations), len(expected_roots))
        self.assertTrue(all(item.status == "covered" and len(item.evidence_ids) == 1
                            for item in obligations.values()))
        records = {item.evidence_id: item for item in bundle.evidence}
        self.assertEqual(set(records), {evidence_id for item in obligations.values() for evidence_id in item.evidence_ids})
        for root, obligation in obligations.items():
            kind, entity, objective = root.split(":")
            self.assertEqual(obligation.kind, kind)
            self.assertEqual(len(obligation.evidence_ids), 1)
            record = records[obligation.evidence_ids[0]]
            self.assertEqual((record.obligation_id, record.entity_id), (root, entity))
            self.assertIn(objective, record.obligation_id)
            self.assertFalse({"grant", "rights", "capability", "authority"} & set(record.to_dict()))

        _, validator = bundle_schema_validator()
        validator.validate(bundle.to_dict())

    def test_partial_and_empty_v2_results_keep_gaps_scoped_to_each_pair(self):
        objectives = ("dividends_paid", "net_revenue")
        entities = ("SSI", "ABC")
        rows = [
            source_row("SSI", "dividends_paid", 100),
            source_row("ABC", "net_revenue", 1400),
        ]
        authority, _, source = source_for(rows)
        partial_snapshot = self.save_preparation(v2_request(objectives, entities), authority, source)
        partial = self.load(partial_snapshot, authority, source)
        obligations = self.obligations_by_root(partial)
        covered = {"metric:SSI:dividends_paid", "excerpt:SSI:dividends_paid",
                   "metric:ABC:net_revenue", "excerpt:ABC:net_revenue"}
        self.assertEqual({root for root, item in obligations.items() if item.status == "covered"}, covered)
        self.assertEqual({root for root, item in obligations.items() if item.status == "gap"}, set(obligations) - covered)
        for root, item in obligations.items():
            self.assertEqual(item.evidence_ids != (), item.status == "covered")
            self.assertTrue(all(next(record for record in partial.evidence if record.evidence_id == evidence_id).obligation_id == root
                                for evidence_id in item.evidence_ids))

        empty_authority, _, empty_source = source_for([])
        empty_snapshot = self.save_preparation(v2_request(("total_assets",), ("ABC", "SSI"),
                                                         request_id="empty-request", idempotency_key="empty-key"),
                                               empty_authority, empty_source)
        empty = self.load(empty_snapshot, empty_authority, empty_source)
        self.assertEqual(empty.evidence, ())
        self.assertEqual({item.status for item in self.obligations_by_root(empty).values()}, {"gap"})
        self.assertTrue(all(item.evidence_ids == () for item in self.obligations_by_root(empty).values()))

    def test_strict_wire_rejects_forged_matrix_unknown_ids_and_execution_inputs(self):
        objectives = ("dividends_paid", "net_revenue")
        authority, _, source = source_for(rows_for(objectives, ("SSI", "ABC")))
        snapshot = self.save_preparation(v2_request(objectives, ("SSI", "ABC")), authority, source)
        wire = self.load(snapshot, authority, source).to_dict()

        invalid_wires = []
        for key in ("provider_key", "model", "budget", "client_authority", "principal_id", "reservation_id"):
            invalid_wires.append({**deepcopy(wire), key: "forbidden-input"})
        duplicate_objective = deepcopy(wire)
        duplicate_objective["objectives"].append(deepcopy(duplicate_objective["objectives"][0]))
        invalid_wires.append(duplicate_objective)
        unknown_objective = deepcopy(wire)
        unknown_objective["objectives"][0]["objective_id"] = "unknown_metric"
        invalid_wires.append(unknown_objective)
        wrong_root = deepcopy(wire)
        wrong_root["objectives"][0]["entities"][0]["obligations"][0]["obligation_id"] = "metric:VNM:net_revenue"
        invalid_wires.append(wrong_root)
        hidden_root = deepcopy(wire)
        hidden_root["objectives"][0]["entities"][0]["obligations"].pop()
        invalid_wires.append(hidden_root)
        unknown_evidence = deepcopy(wire)
        unknown_evidence["objectives"][0]["entities"][0]["obligations"][0]["evidence_ids"].append("missing-evidence")
        invalid_wires.append(unknown_evidence)
        forged_status = deepcopy(wire)
        forged_status["objectives"][0]["entities"][0]["obligations"][0]["status"] = "gap"
        invalid_wires.append(forged_status)
        forged_calls = deepcopy(wire)
        forged_calls["model_calls"] = 1
        invalid_wires.append(forged_calls)
        boolean_calls = deepcopy(wire)
        boolean_calls["model_calls"] = True
        invalid_wires.append(boolean_calls)
        wrong_gate = deepcopy(wire)
        wrong_gate["continuation_gate"] = "ready_for_provider"
        invalid_wires.append(wrong_gate)
        bad_binding = deepcopy(wire)
        bad_binding["preparation_content_hash"] = "not-a-sha256"
        invalid_wires.append(bad_binding)

        for candidate in invalid_wires:
            with self.subTest(mutated_keys=sorted(set(candidate) - set(wire))):
                with self.assertRaises(ResearchContractError):
                    PreparedEvidenceBundle.from_dict(candidate)

        unknown_kind = deepcopy(wire)
        unknown_kind["objectives"][0]["entities"][0]["obligations"][0]["kind"] = "provider"
        with self.assertRaises(ResearchContractError):
            PreparedEvidenceBundle.from_dict(unknown_kind)

    def test_wrong_owner_rights_policy_epoch_second_entity_and_expiry_block_load(self):
        objectives = ("net_revenue",)
        entities = ("ABC", "SSI")
        authority, warehouse, source = source_for(rows_for(objectives, entities))
        snapshot = self.save_preparation(v2_request(objectives, entities), authority, source)

        wrong_owner = replace(authority, principal_id="other-principal")
        with self.assertRaises(ResearchContractError):
            self.load(snapshot, wrong_owner, source)

        owner = ResearchOwner.objects.get(principal_id=authority.principal_id)
        owner.allowed = False
        owner.authorization_epoch += 1
        owner.save(update_fields=["allowed", "authorization_epoch"])
        with self.assertRaises(ResearchContractError):
            self.load(snapshot, authority, source)
        owner.allowed = True
        owner.authorization_epoch -= 1
        owner.save(update_fields=["allowed", "authorization_epoch"])

        second_entity_row = next(row for row in warehouse.data if row["ticker"] == "SSI")
        second_entity_row["is_active"] = False
        with self.assertRaises(ResearchContractError):
            self.load(snapshot, authority, source)
        second_entity_row["is_active"] = True

        second_entity_row["source_metadata"]["review_revision"] = 2
        with self.assertRaises(ResearchContractError):
            self.load(snapshot, authority, source)
        second_entity_row["source_metadata"].pop("review_revision")

        source.policy = replace(source.policy, external_processing=False)
        with self.assertRaises(ResearchContractError):
            self.load(snapshot, authority, source)
        source.policy = replace(source.policy, external_processing=True)

        with self.assertRaises(ResearchContractError):
            self.load(snapshot, authority, source, clock=lambda: snapshot.expires_at)

    def test_deadline_and_expiry_are_rechecked_after_repository_read(self):
        snapshot = self.save_preparation(self.v1_request)
        original_read = self.repository.read
        current = [NOW]

        def slow_read(*args, **kwargs):
            result = original_read(*args, **kwargs)
            current[0] = NOW + timedelta(seconds=61)
            return result

        with patch.object(self.repository, "read", side_effect=slow_read):
            with self.assertRaises(ResearchContractError) as caught:
                self.load(snapshot, clock=lambda: current[0])
        self.assertEqual(caught.exception.code, "deadline_exceeded")

        current[0] = NOW
        def read_past_expiry(*args, **kwargs):
            result = original_read(*args, **kwargs)
            current[0] = snapshot.expires_at
            return result

        with patch.object(self.repository, "read", side_effect=read_past_expiry):
            with self.assertRaises(ResearchContractError) as caught:
                self.load(snapshot, clock=lambda: current[0])
        self.assertIn(caught.exception.code, {"source_expired", "deadline_exceeded"})

        ticks = iter((NOW, NOW + timedelta(seconds=1), NOW))
        with self.assertRaises(ResearchContractError) as caught:
            self.load(snapshot, clock=lambda: next(ticks))
        self.assertEqual(caught.exception.code, "deadline_exceeded")

    def test_deserialized_archive_is_not_future_authority_and_load_has_no_model_effects(self):
        snapshot = self.save_preparation(self.v1_request)
        bundle = self.load(snapshot)
        counts_before = model_effect_counts()
        owner_before = tuple(ResearchOwner.objects.values_list("authorization_epoch", "policy_epoch", "allowed"))
        first = self.load(snapshot)
        second = self.load(snapshot)
        self.assertEqual(first, second)
        self.assertEqual(first.content_hash, second.content_hash)
        self.assertEqual(model_effect_counts(), counts_before)
        self.assertEqual(tuple(ResearchOwner.objects.values_list("authorization_epoch", "policy_epoch", "allowed")),
                         owner_before)

        archived = PreparedEvidenceBundle.from_dict(bundle.to_dict())
        self.assertEqual(archived.content_hash, bundle.content_hash)
        self.warehouse.data[0]["is_active"] = False
        # Parsing an old serialized bundle verifies only its structure/hash. A
        # fresh owner-scoped repository load remains mandatory for current use.
        self.assertEqual(PreparedEvidenceBundle.from_dict(archived.to_dict()), archived)
        with self.assertRaises(ResearchContractError):
            self.load(snapshot)
        self.assertEqual(model_effect_counts(), counts_before)

    def test_empty_policy_change_is_still_revalidated_before_bundle_return(self):
        self.warehouse.data[0]["is_active"] = False
        snapshot = self.save_preparation(self.v1_request)
        self.assertEqual(snapshot.source_state, "empty")
        self.source.policy = replace(self.source.policy, external_processing=False)
        with self.assertRaises(ResearchContractError):
            self.load(snapshot)
