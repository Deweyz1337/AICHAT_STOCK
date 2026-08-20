from copy import deepcopy

from django.test import SimpleTestCase

from ai_knowledge.application.release_reporting import (
    build_release_acceptance_artifacts,
)


class TypedTableReleaseReportingTests(SimpleTestCase):
    def test_builds_passed_reports_claim_lineage_and_human_review(self):
        artifacts = build_release_acceptance_artifacts(
            self._e2e_payload(),
            test_summary={"status": "passed", "tests_run": 210},
        )

        self.assertEqual(artifacts["benchmark_report"]["status"], "passed")
        self.assertEqual(artifacts["e2e_report"]["status"], "passed")
        self.assertEqual(len(artifacts["accepted_claims"]), 1)
        self.assertEqual(
            artifacts["accepted_claims"][0]["source_cell_ids"],
            ["cell-1"],
        )
        self.assertEqual(
            artifacts["accepted_claims"][0]["execution_trace_id"],
            "trace-1",
        )
        self.assertEqual(len(artifacts["human_review"]["reviews"]), 1)
        self.assertEqual(
            artifacts["human_review"]["reviews"][0]["decision"],
            "accepted",
        )

    def test_rejects_incomplete_or_uncited_published_answer(self):
        payload = self._e2e_payload()
        payload["summary"]["product_passed"] = 0
        payload["results"][0]["typed_table_v2"]["citation_validation"] = False

        with self.assertRaisesRegex(
            ValueError,
            "E2E acceptance invariants failed",
        ):
            build_release_acceptance_artifacts(
                payload,
                test_summary={"status": "passed", "tests_run": 210},
            )

    def test_same_fact_can_be_accepted_under_distinct_execution_traces(self):
        payload = self._e2e_payload()
        second = deepcopy(payload["results"][0])
        second["case"] = 2
        second["question"] = "Tóm tắt bảng có cùng ô nguồn."
        second["typed_table_v2"]["execution_trace_ids"] = ["trace-2"]
        second["evidence"][0]["metadata"]["execution_trace_id"] = "trace-2"
        payload["results"].append(second)
        payload["summary"]["total"] = 2
        payload["summary"]["transport_passed"] = 2
        payload["summary"]["product_passed"] = 2

        artifacts = build_release_acceptance_artifacts(
            payload,
            test_summary={"status": "passed", "tests_run": 210},
        )

        self.assertEqual(len(artifacts["accepted_claims"]), 2)
        self.assertEqual(
            {
                row["execution_trace_id"]
                for row in artifacts["accepted_claims"]
            },
            {"trace-1", "trace-2"},
        )

    def _e2e_payload(self) -> dict:
        return {
            "schema": "ai-chat-r2-fresh20-http-sse-e2e/v1",
            "run_id": "run-1",
            "generated_at": "2026-07-24T00:00:00+00:00",
            "summary": {
                "total": 1,
                "transport_passed": 1,
                "product_passed": 1,
            },
            "operation": {
                "llm_calls": 0,
                "neural_reranker_calls": 0,
                "embedding_calls_at_request_time": 0,
            },
            "results": [
                {
                    "case": 1,
                    "ticker": "BAF",
                    "question": "Nguyên giá máy móc đầu kỳ?",
                    "answer": "1.200 triệu VND",
                    "answer_state": "full",
                    "expected_answer_state": "full",
                    "transport_pass": True,
                    "product_pass": True,
                    "timing_ms": {"total": 100},
                    "typed_table_v2": {
                        "operation": "matrix_lookup",
                        "answer_shape": "scalar",
                        "selected_table_ids": ["table-1"],
                        "row_paths": [["Nguyên giá", "Số dư đầu kỳ"]],
                        "column_paths": [["Máy móc và thiết bị"]],
                        "execution_trace_ids": ["trace-1"],
                        "claim_ids": ["claim-1"],
                        "citation_validation": True,
                        "model_calls": {
                            "llm": 0,
                            "embedding": 0,
                            "reranker": 0,
                        },
                    },
                    "evidence": [
                        {
                            "claim_scope": "claim-1",
                            "source_ref": "doc:table-1:line:10",
                            "metadata": {
                                "cell_id": "cell-1",
                                "execution_trace_id": "trace-1",
                                "table_id": "table-1",
                                "row_path": [
                                    "Nguyên giá",
                                    "Số dư đầu kỳ",
                                ],
                                "column_path": ["Máy móc và thiết bị"],
                                "source_line": 10,
                            },
                        }
                    ],
                }
            ],
        }
