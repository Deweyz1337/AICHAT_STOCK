import json
from collections import Counter
from pathlib import Path

from django.test import SimpleTestCase

from ai_knowledge.application.table_qa_evaluation import (
    TableQAEvaluationRecord,
    summarize_table_qa,
)


class TableQAEvaluationTests(SimpleTestCase):
    def test_stage_metrics_are_calculated_independently(self):
        records = (
            self._record("q1", exact_cell=True, human=True),
            self._record("q2", exact_cell=True, human=True),
            self._record("q3", exact_cell=False, human=False),
            self._record(
                "q4",
                exact_cell=False,
                expected_answerable=False,
                answer_state="full",
                claim_correct=False,
                citation_correct=False,
                human=False,
            ),
        )

        summary = summarize_table_qa(records)

        self.assertEqual(summary["query_count"], 4)
        self.assertEqual(summary["exact_cell_accuracy"], 0.5)
        self.assertEqual(summary["false_positive_answer_rate"], 0.25)
        self.assertEqual(summary["claim_correctness"], 0.75)
        self.assertEqual(summary["citation_correctness"], 0.75)
        self.assertEqual(summary["human_acceptance"], 0.5)
        self.assertEqual(summary["sample_counts"]["exact_cell_accuracy"], 4)
        self.assertEqual(summary["model_calls"]["llm"], 0)

    def test_clarification_and_abstention_metrics_use_correct_denominators(self):
        records = (
            self._record(
                "clarify-hit",
                expected_answerable=False,
                expected_state="clarify",
                answer_state="clarify",
            ),
            self._record(
                "clarify-miss",
                expected_answerable=False,
                expected_state="clarify",
                answer_state="insufficient",
            ),
            self._record(
                "answer",
                expected_answerable=True,
                expected_state="full",
                answer_state="full",
            ),
        )

        summary = summarize_table_qa(records)

        self.assertEqual(summary["clarification_precision"], 1.0)
        self.assertEqual(summary["clarification_recall"], 0.5)
        self.assertEqual(summary["abstention_precision"], 1.0)

    def test_vn100_golden_has_expected_outcome_and_archetype_coverage(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "contracts"
            / "ai_knowledge"
            / "v2"
            / "vn100_table_qa_golden.v1.json"
        )
        payload = json.loads(path.read_text("utf-8"))
        cases = payload["cases"]
        self.assertGreaterEqual(len(cases), 40)
        self.assertEqual(
            len({case["query_id"] for case in cases}),
            len(cases),
        )
        self.assertTrue(
            all(
                case.get("question")
                and {"state", "answerable", "document_ids", "table_ids", "cell_ids"}
                <= set(case.get("expected") or {})
                for case in cases
            )
        )
        counts = Counter(case["table_archetype"] for case in cases)
        for archetype in (
            "simple_two_column",
            "multi_level_header",
            "fixed_asset_movement",
            "inventory_receivable",
            "related_party_matrix",
            "segment_reporting",
            "provision_risk",
            "multi_period_comparison",
        ):
            self.assertGreaterEqual(counts[archetype], 5)

    def _record(
        self,
        query_id: str,
        *,
        exact_cell: bool = True,
        expected_answerable: bool = True,
        expected_state: str = "full",
        answer_state: str = "full",
        claim_correct: bool = True,
        citation_correct: bool = True,
        human: bool | None = None,
    ) -> TableQAEvaluationRecord:
        return TableQAEvaluationRecord(
            query_id=query_id,
            ticker="ANV",
            sector="industrial",
            table_archetype="multi_level_header",
            operation="matrix_lookup",
            difficulty="medium",
            expected_document_ids=("doc-1",),
            observed_document_ids=("doc-1",),
            expected_table_ids=("table-1",),
            observed_table_ids=("table-1",),
            expected_row_paths=(("row",),),
            observed_row_paths=(("row",),),
            expected_column_paths=(("column",),),
            observed_column_paths=(("column",),),
            expected_cell_ids=("cell-1",),
            observed_cell_ids=(("cell-1",) if exact_cell else ("cell-2",)),
            expected_measure="carrying_amount",
            observed_measure="carrying_amount",
            expected_unit="VND",
            observed_unit="VND",
            expected_period="2026-03-31",
            observed_period="2026-03-31",
            expected_scope="consolidated",
            observed_scope="consolidated",
            expected_operation="matrix_lookup",
            observed_operation="matrix_lookup",
            expected_answerable=expected_answerable,
            expected_state=expected_state,
            answer_state=answer_state,
            claim_correct=claim_correct,
            citation_correct=citation_correct,
            human_accepted=human,
            latency_ms=100.0,
            llm_calls=0,
            embedding_calls=0,
            reranker_calls=0,
        )
