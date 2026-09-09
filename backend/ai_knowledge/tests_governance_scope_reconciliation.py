from __future__ import annotations

import os
import sys
import json
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_chat_r2_e2e")
BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import django

django.setup()

from ai_knowledge.application.governance_scope_reconciliation import (  # noqa: E402
    LHG_TARGETS,
    PDV_TARGETS,
    TARGETS,
    build_gate_artifact,
    exclusion_reason,
    GovernanceScopeExecutionError,
    load_reconciliation_records,
    validate_exclusion_classification,
    strict_name,
)


class GovernanceScopeReconciliationTests(unittest.TestCase):
    def test_target_set_is_exactly_the_five_reviewed_sources(self):
        self.assertEqual(set(TARGETS), {"CHP", "VID", "SVT", "DLG", "MHC"})
        self.assertEqual(set(PDV_TARGETS), {"PDV:2025-12-31"})
        self.assertEqual(set(LHG_TARGETS), {"LHG:2024-12-31", "LHG:2025-12-31"})

    def test_only_explicit_accounting_and_mhc_chair_roles_are_excluded(self):
        self.assertEqual(
            exclusion_reason("Kế toán trưởng"),
            "literal_role_is_chief_accountant_not_executive",
        )
        self.assertEqual(
            exclusion_reason("Trưởng phòng TC-KT kiêm Phụ trách kế toán"),
            "literal_role_is_finance_accounting_department_head_not_executive",
        )
        self.assertEqual(
            exclusion_reason("Chủ tịch HĐQT - Đại diện theo pháp luật của Công ty"),
            "literal_role_is_board_chair_legal_representative_not_executive",
        )

    def test_legitimate_executive_scope_is_not_excluded(self):
        for role in ("Tổng Giám đốc", "Phó Tổng Giám đốc", "Giám đốc đầu tư phát triển"):
            with self.subTest(role=role):
                self.assertIsNone(exclusion_reason(role))

    def test_accountant_is_excluded_only_from_explicit_executive_scope(self):
        self.assertEqual(
            exclusion_reason("Kế toán trưởng", "HAS_EXECUTIVE"),
            "literal_role_is_chief_accountant_not_executive",
        )
        self.assertIsNone(exclusion_reason("Kế toán trưởng", "HAS_BOARD_MEMBER"))

    def test_board_secretary_is_excluded_but_secretary_member_is_retained(self):
        self.assertEqual(
            exclusion_reason("Thư ký Hội đồng Quản trị", "HAS_BOARD_MEMBER"),
            "literal_role_is_board_secretary_not_board_member",
        )
        self.assertIsNone(exclusion_reason("Thư ký kiêm Thành viên HĐQT", "HAS_BOARD_MEMBER"))

    def test_person_identity_normalization_preserves_diacritics(self):
        self.assertNotEqual(strict_name("Ông Tuân"), strict_name("Ông Tuấn"))
        self.assertEqual(strict_name("Bà  Nguyễn  Thị Thu "), "nguyễn thị thu")

    def test_reject_artifact_is_explicit_and_auditable(self):
        record = {
            "source_version_id": TARGETS["CHP"]["version_id"],
            "source_evidence": {
                "roster_chunk_id": "a" * 64,
                "disclosure_chunk_id": "b" * 64,
            },
        }
        artifact = build_gate_artifact(
            record=record,
            gate="relation",
            target_id="candidate-id",
            decision="rejected",
            reviewer_id="reviewer",
            reason="Reject only the explicitly non-executive source role in the reviewed roster; preserve the candidate row for audit.",
        )
        self.assertEqual(artifact["schema"], "ai-knowledge-graph-gate-review/v1")
        self.assertEqual(artifact["decision"], "rejected")
        self.assertFalse(artifact["passed"])
        self.assertIn("urn:local-md:chunk:" + "a" * 64, artifact["evidence_artifacts"])

    def test_coverage_artifact_carries_recalculated_remaining_count(self):
        record = {
            "source_version_id": TARGETS["MHC"]["version_id"],
            "source_evidence": {
                "roster_chunk_id": "a" * 64,
                "disclosure_chunk_id": "b" * 64,
            },
        }
        artifact = build_gate_artifact(
            record=record,
            gate="completeness",
            target_id="coverage-id",
            decision="accepted",
            reviewer_id="reviewer",
            reason="Rebased exact source roster.",
            expected_cardinality=1,
        )
        self.assertEqual(artifact["expected_cardinality"], 1)
        self.assertTrue(artifact["passed"])

    def test_exclusion_ids_must_equal_all_mechanically_nonexecutive_rows(self):
        rows = [
            {"candidate_id": "accountant", "role_literal": "Kế toán trưởng"},
            {"candidate_id": "director", "role_literal": "Tổng Giám đốc"},
        ]
        with self.assertRaises(GovernanceScopeExecutionError):
            validate_exclusion_classification(rows, [])
        self.assertEqual(
            validate_exclusion_classification(
                rows,
                [{
                    "candidate_id": "accountant",
                    "reason_code": "literal_role_is_chief_accountant_not_executive",
                }],
            ),
            {"accountant": "literal_role_is_chief_accountant_not_executive"},
        )

    def test_known_v2_records_without_top_level_schema_are_accepted_only_as_legacy_shape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for ticker, target in TARGETS.items():
                payload = {
                    "proposal_status": "blocked_pending_only_scope_reconciliation",
                    "ticker": ticker,
                    "source_version_id": target["version_id"],
                    "reporting_period_end": target["period"],
                    "predicate": "HAS_EXECUTIVE",
                    "exact_review_plan": None,
                    "source_evidence": {
                        "official_url": "urn:local-md:chunk:" + "b" * 64,
                        "disclosure_chunk_id": "b" * 64,
                    },
                }
                (root / f"{ticker}.json").write_text(json.dumps(payload), encoding="utf-8")
            records = load_reconciliation_records(root)
            self.assertEqual(set(records), set(TARGETS))

    def test_explicit_target_key_and_predicate_are_loaded_for_prospective_record(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = PDV_TARGETS["PDV:2025-12-31"]
            payload = {
                "schema": "ai-knowledge-r3-governance-scope-reconciliation/v1",
                "proposal_status": "blocked_pending_only_scope_reconciliation",
                "target_key": "PDV:2025-12-31",
                "ticker": "PDV",
                "corpus_id": target["corpus_id"],
                "source_version_id": target["version_id"],
                "reporting_period_end": target["period"],
                "predicate": target["predicate"],
                "exact_review_plan": None,
                "source_evidence": {
                    "roster_chunk_id": "a" * 64,
                    "disclosure_chunk_id": "b" * 64,
                    "official_url": "urn:local-md:chunk:" + "b" * 64,
                },
            }
            (root / "PDV.json").write_text(json.dumps(payload), encoding="utf-8")
            records = load_reconciliation_records(root, targets=PDV_TARGETS)
            self.assertEqual(records["PDV:2025-12-31"]["predicate"], "HAS_EXECUTIVE")

    def test_command_has_locked_apply_preflight_and_never_calls_shared_plan_applier(self):
        command_path = Path(__file__).resolve().parent / "management" / "commands" / "apply_r3_governance_scope_reconciliation.py"
        command_text = command_path.read_text(encoding="utf-8")
        self.assertIn("validate_all(records, alias, lock=True, targets=targets)", command_text)
        self.assertNotIn("apply_graph_review_plan", command_text)
        self.assertIn('"--target-set"', command_text)


if __name__ == "__main__":
    unittest.main()
