"""Adversarial tests for the independent chatbot financial gold scorer."""

from __future__ import annotations

import sys
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from chat_eval_contract import match_goal, score_case_gold, score_goals
from review_chat_smoke import review


SOURCE = {
    "document_version_id": "doc-2025",
    "table_id": "table-1",
    "row_path": ["Doanh thu thuần"],
    "column_path": ["Năm nay"],
    "cell_id": "cell-2025",
}


def goal(goal_id="g1", **overrides):
    value = {
        "goal_id": goal_id,
        "issuer": "DGW",
        "metric": "net_revenue",
        "period_end": "2025-12-31",
        "period_kind": "annual",
        "claim_kind": "direct",
        "scope": "consolidated",
        "basis": "reported_amount",
        "unit": "VND",
        "value": "100",
        "source": dict(SOURCE),
    }
    value.update(overrides)
    return value


def claim(**overrides):
    value = {
        "status": "accepted",
        "ticker": "DGW",
        "metric": "net_revenue",
        "period_end": "2025-12-31",
        "period_kind": "annual",
        "claim_type": "direct",
        "scope": "consolidated",
        "predicate": "reported_amount",
        "unit": "VND",
        "value": "100",
        "evidence_ids": ["receipt-1"],
    }
    value.update(overrides)
    return value


def receipt(**metadata):
    merged = dict(SOURCE)
    merged.update(metadata)
    return {"evidence_id": "receipt-1", "metadata": merged}


class EvaluationContractTests(SimpleTestCase):
    def test_complete_structured_gold_can_produce_an_independent_pass(self):
        scored = score_case_gold(
            {"id": "G", "family": "point", "gold": {"level": "independent", "source_review": "manual_pdf_review", "goals": [goal()]}},
            {"state": "full", "claims": [claim()]},
            [receipt()],
        )

        self.assertEqual(scored["gold_status"], "graded")
        self.assertEqual(scored["gold_level"], "independent")
        self.assertTrue(scored["strong_financial_pass"])

    def test_multi_metric_period_goals_are_independent_and_claims_are_not_reused(self):
        goals = [
            goal(
                "revenue-2024",
                period_end="2024-12-31",
                value="90",
                source=dict(SOURCE, cell_id="cell-2024"),
            ),
            goal(
                "revenue-2025",
                period_end="2025-12-31",
                value="100",
                source=dict(SOURCE, cell_id="cell-2025"),
            ),
        ]
        claims = [
            claim(period_end="2024-12-31", value="90"),
            claim(period_end="2025-12-31", value="100", evidence_ids=["receipt-2"]),
        ]
        evidence = [
            receipt(cell_id="cell-2024"),
            {"evidence_id": "receipt-2", "metadata": dict(SOURCE, cell_id="cell-2025")},
        ]

        result = score_goals(goals, claims, evidence)

        self.assertEqual(result["matched_goal_count"], 2)
        self.assertEqual(result["unmatched_goal_count"], 0)
        self.assertEqual([item["claim_index"] for item in result["goal_results"]], [0, 1])

        one_claim = score_goals(goals, [claims[1]], evidence)
        self.assertEqual(one_claim["matched_goal_count"], 1)
        self.assertEqual(one_claim["unmatched_goal_count"], 1)
        self.assertEqual(one_claim["goal_results"][0]["status"], "unmatched")
        self.assertIn("period_end_mismatch", one_claim["goal_results"][0]["stages"])

    def test_semantic_and_source_dimensions_each_reject_a_near_miss(self):
        expected = goal(source=dict(SOURCE, exclusive=True))
        cases = (
            ("issuer", claim(ticker="SSI"), "issuer_mismatch"),
            ("metric", claim(metric="margin_lending"), "metric_mismatch"),
            ("period", claim(period_end="2024-12-31"), "period_end_mismatch"),
            ("scope", claim(scope="separate"), "scope_mismatch"),
            ("basis", claim(predicate="carrying_amount"), "basis_mismatch"),
            (
                "source",
                claim(),
                "source_coordinate_mismatch",
            ),
        )
        for _label, observed, stage in cases:
            result = match_goal(expected, observed, [receipt(document_version_id="other-doc")])
            self.assertFalse(result["matched"], _label)
            self.assertIn(stage, result["stages"], _label)

    def test_correct_value_with_wrong_meaning_does_not_pass(self):
        result = match_goal(
            goal(metric="margin_lending", basis="carrying_amount", value="38616232016646"),
            claim(metric="margin_lending_revenue", predicate="original_cost", value="38616232016646"),
            [receipt()],
        )

        self.assertFalse(result["matched"])
        self.assertIn("metric_mismatch", result["stages"])
        self.assertIn("basis_mismatch", result["stages"])
        self.assertNotEqual(result["stages"], [])

    def test_duplicate_goals_are_reported_and_do_not_create_a_strong_pass(self):
        goals = [goal("duplicate"), goal("duplicate")]
        result = score_goals(goals, [claim()], [receipt()])
        self.assertEqual(result["matched_goal_count"], 1)
        self.assertEqual(result["unmatched_goal_count"], 1)
        self.assertEqual(result["duplicate_goal_ids"], ["duplicate"])
        self.assertEqual(result["duplicate_goal_count"], 1)

        scored = score_case_gold(
            {"id": "DUP", "family": "point", "gold": {"goals": goals}},
            {"state": "full", "claims": [claim()]},
            [receipt()],
        )
        self.assertFalse(scored["strong_financial_pass"])
        self.assertIn("duplicate_goal_id", scored["stage_counts"])

    def test_unit_aliases_use_the_shared_numeric_registry_but_dimensions_stay_distinct(self):
        alias_match = match_goal(goal(unit="VND"), claim(unit="dong"), [receipt()])
        self.assertTrue(alias_match["matched"])

        percent_mismatch = match_goal(
            goal(unit="%"),
            claim(unit="percentage points"),
            [receipt()],
        )
        self.assertFalse(percent_mismatch["matched"])
        self.assertIn("unit_mismatch", percent_mismatch["stages"])

    def test_missing_and_ungraded_gold_are_distinct_from_a_failed_answer(self):
        answer = {"state": "full", "claims": [claim()]}
        ungraded = score_case_gold({"id": "U", "family": "point"}, answer, [receipt()])
        missing = score_case_gold({"id": "M", "family": "point", "gold": {}}, answer, [receipt()])
        self.assertEqual(ungraded["gold_status"], "ungraded")
        self.assertEqual(missing["gold_status"], "missing")
        self.assertFalse(ungraded["strong_financial_pass"])
        self.assertFalse(missing["strong_financial_pass"])

    def test_legacy_value_gold_is_only_a_weak_baseline(self):
        case = {
            "id": "Q001",
            "family": "point",
            "expected_verified_value": "100",
            "gold_basis": "prior review",
        }
        scored = score_case_gold(case, {"state": "full", "claims": [claim()]}, [receipt()])
        self.assertEqual(scored["gold_status"], "weak_baseline")
        self.assertTrue(scored["legacy_baseline_pass"])
        self.assertFalse(scored["strong_financial_pass"])

    def test_review_exposes_per_case_gold_stages_and_false_full(self):
        case = {"id": "G1", "family": "point", "gold": {"goals": [goal()]}}
        result = {
            "snapshot": {
                "body": {
                    "status": "completed",
                    "answer": {"state": "full", "claims": [claim(metric="margin_lending")]},
                    "evidence": [receipt()],
                }
            }
        }
        reviewed = review(case, result)
        self.assertFalse(reviewed["strong_financial_pass"])
        self.assertTrue(reviewed["false_full_against_gold"])
        self.assertIsNone(reviewed["false_insufficient_against_gold"])
        self.assertIn("gold_metric_mismatch", reviewed["failures"])

    def test_bound_receipt_supplies_missing_period_kind_and_operation(self):
        observed = claim()
        observed.pop("period_kind")
        result = match_goal(
            goal(operation="point_lookup"),
            observed,
            [receipt(period_kind="annual", basis="reported_amount", operation="point_lookup")],
        )
        self.assertTrue(result["matched"])
        self.assertEqual(result["observed"]["period_kind"], "annual")
        self.assertEqual(result["observed"]["operation"], "point_lookup")

    def test_claim_receipt_conflict_is_not_hidden_by_metadata_augmentation(self):
        result = match_goal(
            goal(),
            claim(period_kind="quarter"),
            [receipt(period_kind="annual")],
        )
        self.assertFalse(result["matched"])
        self.assertIn("period_kind_mismatch", result["stages"])
        self.assertIn("receipt_metadata_conflict", result["stages"])

    def test_reference_only_claim_cannot_discharge_a_direct_goal(self):
        result = match_goal(
            goal(),
            claim(answer_role="support", reference_only=True),
            [receipt()],
        )
        self.assertFalse(result["matched"])
        self.assertTrue(result["fact_matched"] is False)
        self.assertIn("reference_only_claim", result["stages"])

    def test_dangling_receipt_id_is_a_source_gap(self):
        result = match_goal(goal(), claim(evidence_ids=["missing-receipt"]), [])
        self.assertFalse(result["matched"])
        self.assertFalse(result["source_matched"])
        self.assertEqual(result["source_status"], "missing")
        self.assertIn("source_missing", result["stages"])

    def test_same_document_different_location_is_fact_match_needing_source_review(self):
        result = match_goal(
            goal(),
            claim(),
            [receipt(row_path=["Lợi nhuận gộp"])],
        )
        self.assertFalse(result["matched"])
        self.assertTrue(result["fact_matched"])
        self.assertEqual(result["source_status"], "needs_review")
        self.assertIn("source_needs_review", result["stages"])

    def test_different_document_mapping_is_source_review_until_gold_is_exclusive(self):
        result = match_goal(goal(), claim(), [receipt(document_version_id="other-doc")])
        self.assertFalse(result["matched"])
        self.assertTrue(result["fact_matched"])
        self.assertEqual(result["source_status"], "needs_review")
        exclusive = match_goal(goal(source=dict(SOURCE, exclusive=True)), claim(), [receipt(document_version_id="other-doc")])
        self.assertFalse(exclusive["matched"])
        self.assertEqual(exclusive["source_status"], "mismatch")

    def test_structural_failure_vetoes_strict_financial_pass(self):
        case = {"id": "STRUCT", "family": "point", "gold": {"level": "independent", "source_review": "manual_pdf_review", "goals": [goal()]}}
        result = review(
            case,
            {
                "snapshot": {
                    "body": {
                        "status": "pending",
                        "answer": {"state": "full", "claims": [claim()]},
                        "evidence": [receipt()],
                    }
                }
            },
        )
        self.assertFalse(result["strong_financial_pass"])
        self.assertFalse(result["gold_pass"])
        self.assertIn("transport_not_completed", result["failures"])

    def test_claim_source_coordinates_cannot_forge_an_empty_receipt(self):
        observed = claim(source=dict(SOURCE), evidence_ids=["receipt-1"])
        result = match_goal(
            goal(),
            observed,
            [{"evidence_id": "receipt-1", "metadata": {}}],
        )
        self.assertFalse(result["matched"])
        self.assertFalse(result["source_matched"])
        self.assertEqual(result["source_status"], "missing")
        self.assertIn("source_missing", result["stages"])

    def test_review_marks_a_number_without_derived_operands_unverified(self):
        result = review(
            {"id": "DERIVED-SHAPE", "family": "arithmetic", "gold": {"goals": [goal()]}},
            {
                "snapshot": {
                    "body": {
                        "status": "completed",
                        "answer": {"state": "full", "claims": [claim(operation="difference")]},
                        "evidence": [receipt()],
                    }
                }
            },
        )
        self.assertIn("derived_operands_unverified", result["failures"])
        self.assertFalse(result["strong_financial_pass"])

    def test_derived_goal_requires_two_bound_operands_and_recomputed_value(self):
        source_a = dict(SOURCE, cell_id="cell-a", row_path=["A"])
        source_b = dict(SOURCE, cell_id="cell-b", row_path=["B"])
        receipts = [
            {"evidence_id": "r1", "metadata": dict(source_a, scope="consolidated", period_kind="annual")},
            {"evidence_id": "r2", "metadata": dict(source_b, scope="consolidated", period_kind="annual")},
        ]
        derived_goal = {
            "goal_id": "difference",
            "issuer": "DGW",
            "metric": "net_revenue",
            "period_end": "2025-12-31",
            "period_kind": "annual",
            "claim_kind": "derived",
            "operation": "difference",
            "scope": "consolidated",
            "unit": "VND",
            "value": "30",
            "source": [source_a, source_b],
            "operands": [
                {
                    "issuer": "DGW", "metric": "net_revenue", "period_end": "2025-12-31",
                    "period_kind": "annual", "scope": "consolidated", "basis": "reported_amount",
                    "unit": "VND", "value": "100", "source": source_a,
                },
                {
                    "issuer": "DGW", "metric": "net_revenue", "period_end": "2024-12-31",
                    "period_kind": "annual", "scope": "consolidated", "basis": "reported_amount",
                    "unit": "VND", "value": "70", "source": source_b,
                },
            ],
        }
        derived_claim = {
            "status": "accepted", "ticker": "DGW", "metric": "net_revenue",
            "period_end": "2025-12-31", "period_kind": "annual", "claim_type": "derived",
            "operation": "difference", "scope": "consolidated", "unit": "VND", "value": "30",
            "evidence_ids": ["r1", "r2"],
            "operands": [
                {"ticker": "DGW", "metric": "net_revenue", "period_end": "2025-12-31", "period_kind": "annual", "scope": "consolidated", "predicate": "reported_amount", "unit": "VND", "value": "100", "evidence_ids": ["r1"]},
                {"ticker": "DGW", "metric": "net_revenue", "period_end": "2024-12-31", "period_kind": "annual", "scope": "consolidated", "predicate": "reported_amount", "unit": "VND", "value": "70", "evidence_ids": ["r2"]},
            ],
        }
        scored = score_case_gold(
            {"id": "DERIVED", "gold": {"level": "independent", "source_review": "manual_pdf_review", "expected_operation": "difference", "goals": [derived_goal]}},
            {"state": "full", "claims": [derived_claim]},
            receipts,
        )
        self.assertTrue(scored["strong_financial_pass"], scored)
        self.assertEqual(scored["operation_status"], "matched")

        incomplete_claim = dict(derived_claim, operands=None)
        incomplete = score_case_gold(
            {"id": "DERIVED-MISSING", "gold": {"level": "independent", "source_review": "manual_pdf_review", "expected_operation": "difference", "goals": [derived_goal]}},
            {"state": "full", "claims": [incomplete_claim]},
            receipts,
        )
        self.assertFalse(incomplete["strong_financial_pass"])
        self.assertIn("derived_operands_unverified", incomplete["stage_counts"])
