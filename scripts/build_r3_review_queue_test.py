"""Focused, DB-free tests for the durable R3 review queue compiler."""

from __future__ import annotations

import sys
import unittest
import json
import tempfile
import types
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from build_r3_review_queue import (  # noqa: E402
    DISPOSITION_SCHEMA,
    POLICY_VERSION,
    SCHEMA,
    classify_primary_root_cause,
    finalize_case,
    make_case_id,
    make_case_key,
    suppression_for_case,
    _proposal_cases,
    current_accepted_set_guard,
)
import build_r3_review_queue as queue_module  # noqa: E402


class ReviewQueueRuleTests(unittest.TestCase):
    def case(self, **updates):
        value = {
            "case_key": make_case_key("sha256:version", "HAS_EXECUTIVE", "2025-12-31"),
            "ticker": "CHP",
            "version_id": "sha256:version",
            "predicate": "HAS_EXECUTIVE",
            "reporting_period_end": "2025-12-31",
            "secondary_blockers": ["candidate_review_pending"],
            "source_snapshot": {"source_sha256": "source"},
            "candidate_snapshot": [{
                "candidate_id": "candidate-1",
                "review_status": "pending",
                "graph_eligible": False,
                "source_chunk_sha256": "chunk",
            }],
            "evidence": [],
            "current_db_state": {"accepted_complete_set": False},
        }
        value.update(updates)
        return value

    def test_case_key_and_id_are_stable_and_include_period(self):
        key = make_case_key("v1", "HAS_EXECUTIVE", "2025-12-31")
        self.assertEqual(key, "v1|HAS_EXECUTIVE|2025-12-31")
        self.assertEqual(make_case_id(key), make_case_id(key))
        self.assertNotEqual(make_case_id(key), make_case_id("v1|HAS_EXECUTIVE|2024-12-31"))

    def test_db_case_read_phase_uses_transaction_local_read_only(self):
        statements = []

        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, statement):
                statements.append(statement)

        class Connection:
            def ensure_connection(self):
                pass

            def cursor(self):
                return Cursor()

        class Atomic:
            def __enter__(self):
                statements.append("BEGIN")
                return self

            def __exit__(self, *args):
                statements.append("END")
                return False

        fake_db = types.ModuleType("django.db")
        fake_db.connections = {"knowledge": Connection()}
        fake_db.transaction = types.SimpleNamespace(atomic=lambda using: Atomic())
        with patch.dict(sys.modules, {"django.db": fake_db}):
            with patch.object(queue_module, "_db_cases_read_only", return_value=([], {"ticker_count": 401})):
                result = queue_module._db_cases("knowledge", "corpus", "public")
        self.assertEqual(result[1]["ticker_count"], 401)
        self.assertIn("SET TRANSACTION READ ONLY", statements)
        self.assertNotIn("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY", statements)
        self.assertEqual(statements[0], "BEGIN")
        self.assertEqual(statements[-1], "END")

    def test_root_cause_has_one_primary_and_sorted_secondary_codes(self):
        primary, secondary = classify_primary_root_cause([
            "rights_pending",
            "mixed_body_heading",
            "explicit_disclosure_sentence_missing",
        ])
        self.assertEqual(primary, "temporal_evidence")
        self.assertEqual(secondary, sorted(secondary))
        self.assertIn("rights_pending", secondary)
        self.assertIn("mixed_body_heading", secondary)

    def test_fingerprint_contains_policy_and_reopens_when_candidate_state_changes(self):
        first = finalize_case(self.case(), {"schema": DISPOSITION_SCHEMA, "dispositions": []})
        registry = {"schema": DISPOSITION_SCHEMA, "dispositions": [{
            "case_id": first["case_id"],
            "status": "deferred",
            "fingerprint": first["fingerprint"],
            "policy_version": POLICY_VERSION,
        }]}
        self.assertEqual(suppression_for_case(first, registry), (True, "registry_deferred_unchanged"))
        changed = finalize_case(self.case(candidate_snapshot=[{
            "candidate_id": "candidate-1",
            "review_status": "accepted",
            "graph_eligible": True,
            "source_chunk_sha256": "chunk",
        }]), registry)
        self.assertNotEqual(changed["fingerprint"], first["fingerprint"])
        self.assertEqual(suppression_for_case(changed, registry), (False, "fingerprint_changed_reopen"))

    def test_missing_or_unknown_fingerprint_never_suppresses(self):
        registry = {"schema": DISPOSITION_SCHEMA, "dispositions": [{
            "case_id": "r3q-any",
            "status": "deferred",
            "fingerprint": "",
            "policy_version": POLICY_VERSION,
        }]}
        self.assertEqual(suppression_for_case({"case_id": "r3q-any", "fingerprint": ""}, registry)[0], False)
        self.assertEqual(suppression_for_case({"case_id": "r3q-any", "fingerprint": "unknown"}, registry)[0], False)

    def test_applied_and_deferred_are_visible_but_not_actionable(self):
        raw = self.case(current_db_state={"accepted_complete_set": True})
        first = finalize_case(raw, {"schema": DISPOSITION_SCHEMA, "dispositions": []})
        registry = {"schema": DISPOSITION_SCHEMA, "dispositions": [{
            "case_id": first["case_id"], "status": "applied",
            "fingerprint": first["fingerprint"], "policy_version": POLICY_VERSION,
        }]}
        second = finalize_case(raw, registry)
        self.assertEqual(second["queue_status"], "suppressed_current_db_accepted_set")
        self.assertFalse(second["actionable"])

    def test_applied_registry_record_cannot_suppress_pending_db_case(self):
        raw = self.case()
        first = finalize_case(raw, {"schema": DISPOSITION_SCHEMA, "dispositions": []})
        registry = {"schema": DISPOSITION_SCHEMA, "dispositions": [{
            "case_id": first["case_id"], "status": "applied",
            "fingerprint": first["fingerprint"], "policy_version": POLICY_VERSION,
        }]}
        second = finalize_case(raw, registry)
        self.assertEqual(second["suppression_reason"], "registry_applied_without_accepted_db_state")
        self.assertTrue(second["actionable"])

    def test_matching_registry_decision_is_visible_and_verified_group_overrides(self):
        raw = self.case()
        baseline = finalize_case(raw, {"schema": DISPOSITION_SCHEMA, "dispositions": []})
        registry = {"schema": DISPOSITION_SCHEMA, "dispositions": [{
            "case_id": baseline["case_id"], "status": "deferred",
            "fingerprint": baseline["fingerprint"], "policy_version": POLICY_VERSION,
            "primary_group": "governance_scope", "next_action": "reconcile source",
            "unblock_condition": "new evidence", "reason": "human verified",
        }]}
        result = finalize_case(raw, registry)
        self.assertEqual(result["primary_group_override"], "governance_scope")
        self.assertEqual(result["primary_root_cause"], "governance_scope")
        self.assertEqual(result["registry_decision"]["next_action"], "reconcile source")
        self.assertTrue(result["registry_decision"]["applied_to_case"])

    def test_mismatched_registry_group_is_visible_but_not_applied(self):
        raw = self.case()
        baseline = finalize_case(raw, {"schema": DISPOSITION_SCHEMA, "dispositions": []})
        registry = {"schema": DISPOSITION_SCHEMA, "dispositions": [{
            "case_id": baseline["case_id"], "status": "deferred",
            "fingerprint": "sha256:" + "0" * 64, "policy_version": POLICY_VERSION,
            "primary_group": "governance_scope", "next_action": "old",
        }]}
        result = finalize_case(raw, registry)
        self.assertIsNone(result.get("primary_group_override"))
        self.assertFalse(result["registry_decision"]["applied_to_case"])
        self.assertTrue(result["actionable"])

    def test_current_accepted_set_suppresses_without_registry(self):
        current = finalize_case(self.case(current_db_state={"accepted_complete_set": True}), {"schema": DISPOSITION_SCHEMA, "dispositions": []})
        self.assertEqual(current["suppression_reason"], "current_db_accepted_set")
        self.assertFalse(current["actionable"])

    def test_accepted_set_requires_live_source_entities_and_current_coverage_count(self):
        source = SimpleNamespace(lifecycle="published", is_active=True, answer_acceptance="accepted")
        subject = SimpleNamespace(review_status="accepted", graph_eligible=True)
        obj = SimpleNamespace(review_status="accepted", graph_eligible=True)
        row = SimpleNamespace(
            source_version=source,
            subject=subject,
            object=obj,
            review_status="accepted",
            graph_eligible=True,
            ineligibility_code="",
        )
        coverage = SimpleNamespace(
            review_status="accepted", completeness_status="complete",
            expected_cardinality=1, extracted_cardinality=1,
        )
        self.assertEqual(current_accepted_set_guard(
            coverage_row=coverage, version_rows=[row], relation_rows=[row],
        ), (True, []))

        source.is_active = False
        accepted, blockers = current_accepted_set_guard(
            coverage_row=coverage, version_rows=[row], relation_rows=[row],
        )
        self.assertFalse(accepted)
        self.assertIn("source_inactive", blockers)

    def test_accepted_set_rejects_stale_candidate_flags_and_coverage_drift(self):
        source = SimpleNamespace(lifecycle="published", is_active=True, answer_acceptance="accepted")
        entity = SimpleNamespace(review_status="accepted", graph_eligible=True)
        row = SimpleNamespace(
            source_version=source, subject=entity, object=entity,
            review_status="accepted", graph_eligible=True,
            ineligibility_code="",
        )
        coverage = SimpleNamespace(
            review_status="accepted", completeness_status="complete",
            expected_cardinality=3, extracted_cardinality=2,
        )
        accepted, blockers = current_accepted_set_guard(
            coverage_row=coverage, version_rows=[row], relation_rows=[row],
        )
        self.assertFalse(accepted)
        self.assertIn("coverage_cardinality_mismatch", blockers)
        self.assertIn("coverage_current_count_mismatch", blockers)

        row.subject.graph_eligible = False
        accepted, blockers = current_accepted_set_guard(
            coverage_row=coverage, version_rows=[row], relation_rows=[row, row],
        )
        self.assertFalse(accepted)
        self.assertIn("subject_entity_gate", blockers)

    def test_accepted_db_state_suppresses_stale_proposal_for_same_case(self):
        stale_proposal = self.case(
            secondary_blockers=["explicit_disclosure_sentence_missing"],
            current_db_state={"accepted_complete_set": True},
        )
        result = finalize_case(stale_proposal, {"schema": DISPOSITION_SCHEMA, "dispositions": []})
        self.assertEqual(result["suppression_reason"], "current_db_accepted_set")
        self.assertFalse(result["actionable"])

    def test_policy_change_reopens_even_when_source_and_candidates_match(self):
        raw = self.case()
        current = finalize_case(raw, {"schema": DISPOSITION_SCHEMA, "dispositions": []})
        old_registry = {"schema": DISPOSITION_SCHEMA, "dispositions": [{
            "case_id": current["case_id"], "status": "deferred",
            "fingerprint": current["fingerprint"], "policy_version": "older-policy",
        }]}
        self.assertEqual(suppression_for_case(current, old_registry), (False, "policy_version_changed_reopen"))

    def test_run_local_proposal_paths_do_not_change_fingerprint(self):
        first = finalize_case(self.case(source_snapshot={"proposal_files": [{"path": "C:/run-a/blocker.json", "sha256": "same"}]}), {"schema": DISPOSITION_SCHEMA, "dispositions": []})
        second = finalize_case(self.case(source_snapshot={"proposal_files": [{"path": "D:/run-b/blocker.json", "sha256": "same"}]}), {"schema": DISPOSITION_SCHEMA, "dispositions": []})
        self.assertEqual(first["fingerprint"], second["fingerprint"])

    def test_top_level_source_blocker_is_unioned_into_relation_case(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "CHP_version.json"
            path.write_text(json.dumps({
                "schema": "ai-knowledge-r3-source-review-blockers/v1",
                "version_id": "v1",
                "ticker": "CHP",
                "source_period_end": "2025-12-31",
                "blockers": ["explicit_disclosure_sentence_missing"],
                "relation_blockers": {"HAS_EXECUTIVE|2025-12-31": ["candidate_review_pending"]},
            }), encoding="utf-8")
            cases = _proposal_cases(Path(root))
        self.assertEqual(len(cases), 1)
        self.assertEqual(set(cases[0]["secondary_blockers"]), {"explicit_disclosure_sentence_missing", "candidate_review_pending"})

    def test_temporal_disclosure_cascade_precedes_issuer_ticker_absence(self):
        primary, _ = classify_primary_root_cause([
            "explicit_disclosure_sentence_missing",
            "issuer_name_not_found_in_disclosure",
            "ticker_not_explicit_in_disclosure",
        ])
        self.assertEqual(primary, "temporal_evidence")

    def test_explicit_identity_warning_still_precedes_temporal_cascade(self):
        primary, _ = classify_primary_root_cause([
            "identity_warning:inconsistent_tax_code",
            "explicit_disclosure_sentence_missing",
        ])
        self.assertEqual(primary, "identity_conflict")

    def test_draft_and_pending_candidate_are_manual_not_stale(self):
        primary, _ = classify_primary_root_cause(["draft_requires_human_review", "candidate_review_pending"])
        self.assertEqual(primary, "manual_review")

    def test_queue_module_has_no_mutating_review_or_delete_path(self):
        source = (SCRIPTS / "build_r3_review_queue.py").read_text(encoding="utf-8")
        for forbidden in ("call_command", ".create(", ".save(", "DELETE FROM", "approve_candidate", "bulk_delete"):
            self.assertNotIn(forbidden, source)
        self.assertIn('"database_writes": False', source)
        self.assertEqual(SCHEMA, "ai-knowledge-r3-review-queue/v1")


if __name__ == "__main__":
    unittest.main()
