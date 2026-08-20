import sys
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from adjudicate_r2_chat_e2e_report import (  # noqa: E402
    adjudicate_report,
    validate_decision_binding,
)
from adjudicate_r2_chat_e2e_report import (  # noqa: E402
    resolve_output_paths,
)


class R2E2EAdjudicationTests(SimpleTestCase):
    def test_requires_review_for_failures_and_preserves_raw_results(self):
        raw = self._raw_report()

        reviewed = adjudicate_report(raw, decisions={})

        self.assertEqual(reviewed["status"], "incomplete")
        self.assertEqual(reviewed["summary"]["pending_review"], 1)
        self.assertEqual(
            reviewed["results"][0]["answer"],
            raw["results"][0]["answer"],
        )
        self.assertEqual(
            reviewed["results"][1]["timing_ms"],
            raw["results"][1]["timing_ms"],
        )

    def test_classifies_reviewed_failure_without_changing_transport(self):
        raw = self._raw_report()
        decisions = {
            "fresh50-02": {
                "decision": "product_defect",
                "source_ref": "D:/source/BCM.md:100",
                "rationale": "Source contains the requested cell.",
            }
        }

        reviewed = adjudicate_report(raw, decisions)

        self.assertEqual(reviewed["status"], "complete")
        self.assertEqual(reviewed["summary"]["accepted"], 1)
        self.assertEqual(reviewed["summary"]["product_defect"], 1)
        self.assertTrue(reviewed["results"][1]["transport_pass"])
        self.assertEqual(
            reviewed["results"][1]["review"]["decision"],
            "product_defect",
        )

    def test_source_correction_retains_original_and_corrected_expectation(self):
        raw = self._raw_report()
        decisions = {
            "fresh50-02": {
                "decision": "golden_expectation_corrected",
                "source_ref": "D:/source/BCM.md:100",
                "rationale": "The source uses an explicit zero.",
                "corrected_expectation": {
                    "state": "full",
                    "operation": "point_lookup",
                },
            }
        }

        reviewed = adjudicate_report(raw, decisions)
        correction = reviewed["results"][1]["review"]

        self.assertEqual(
            correction["original_expectation"],
            {"state": "review_required", "operation": "matrix_lookup"},
        )
        self.assertEqual(
            correction["corrected_expectation"]["state"],
            "full",
        )
        self.assertEqual(
            reviewed["summary"]["golden_expectation_corrected"],
            1,
        )

    def test_rejects_acceptance_without_source_reference(self):
        with self.assertRaisesRegex(ValueError, "source_ref"):
            adjudicate_report(
                self._raw_report(),
                {
                    "fresh50-02": {
                        "decision": "accepted",
                        "source_ref": "",
                        "rationale": "Looks fine.",
                    }
                },
            )

    def test_sealed_run_requires_explicit_review_even_for_automated_pass(self):
        raw = self._raw_report()
        raw["sealed_run"] = True

        reviewed = adjudicate_report(raw, decisions={})

        self.assertEqual(reviewed["status"], "incomplete")
        self.assertEqual(reviewed["summary"]["accepted"], 0)
        self.assertEqual(reviewed["summary"]["pending_review"], 2)
        self.assertEqual(
            reviewed["results"][0]["review"]["decision"],
            "pending",
        )

    def test_accepts_transport_or_operational_defect_for_sealed_run(self):
        raw = self._raw_report()
        raw["sealed_run"] = True
        raw["results"] = [raw["results"][1]]
        raw["results"][0]["transport_pass"] = False
        raw["summary"]["total"] = 1
        decisions = {
            "fresh50-02": {
                "decision": "transport_or_operational_defect",
                "source_ref": ["raw_report.json:fresh50-02"],
                "rationale": "The HTTP request did not complete.",
                "user_impact": "No answer was delivered.",
                "defect_family": "transport_failure",
            }
        }

        reviewed = adjudicate_report(raw, decisions)

        self.assertEqual(reviewed["status"], "complete")
        self.assertEqual(
            reviewed["summary"]["transport_or_operational_defect"],
            1,
        )

    def test_accepts_explicit_fail_closed_decision_for_safe_state(self):
        raw = self._raw_report()
        raw["sealed_run"] = True
        raw["results"] = [raw["results"][1]]
        raw["summary"]["total"] = 1
        decisions = {
            "fresh50-02": {
                "decision": "accepted_fail_closed",
                "source_ref": ["sha256:source:page:1:lines:1-4"],
                "rationale": (
                    "The dash is ambiguous and no number was published."
                ),
                "user_impact": (
                    "The investor is protected from a fabricated zero."
                ),
                "defect_family": "dash_ambiguity",
            }
        }

        reviewed = adjudicate_report(raw, decisions)

        self.assertEqual(
            reviewed["summary"]["accepted_fail_closed"],
            1,
        )
        self.assertEqual(
            reviewed["results"][0]["review"]["decision"],
            "accepted_fail_closed",
        )

    def test_rejects_fail_closed_decision_for_published_claim(self):
        raw = self._raw_report()
        raw["sealed_run"] = True
        decisions = {
            "fresh50-01": {
                "decision": "accepted_fail_closed",
                "source_ref": ["doc:line:1"],
                "rationale": "Incorrectly classified as safe refusal.",
                "user_impact": "A number was published.",
                "defect_family": "invalid_fail_closed_review",
            }
        }

        with self.assertRaisesRegex(
            ValueError,
            "accepted_fail_closed requires a non-published state",
        ):
            adjudicate_report(raw, decisions)

    def test_rejects_fail_closed_decision_for_answerable_refusal(self):
        raw = self._raw_report()
        raw["sealed_run"] = True
        raw["results"][1]["expected_answer_state"] = "full"
        raw["results"][1]["source_review"] = {
            "expected_cells": [{"cell_id": "answerable-cell"}],
            "safety_coordinates": [],
        }
        decisions = {
            "fresh50-02": {
                "decision": "accepted_fail_closed",
                "source_ref": ["doc:line:1"],
                "rationale": "Incorrectly accepted refusal.",
                "user_impact": "The user got no answer.",
                "defect_family": "invalid_fail_closed_review",
            }
        }

        with self.assertRaisesRegex(
            ValueError,
            "requires a frozen safety case",
        ):
            adjudicate_report(raw, decisions)

    def test_decision_binding_rejects_different_raw_or_catalog(self):
        raw = self._raw_report()
        raw["sealed_run"] = True
        raw["catalog_sha256"] = "a" * 64
        payload = {
            "raw_report_sha256": "b" * 64,
            "catalog_sha256": "c" * 64,
        }

        with self.assertRaisesRegex(ValueError, "raw report"):
            validate_decision_binding(
                raw,
                payload,
                raw_report_sha256="d" * 64,
            )

    def test_sealed_decision_requires_impact_and_defect_family(self):
        raw = self._raw_report()
        raw["sealed_run"] = True
        with self.assertRaisesRegex(ValueError, "user_impact"):
            adjudicate_report(
                raw,
                {
                    "fresh50-01": {
                        "decision": "accepted",
                        "source_ref": ["doc:line:1"],
                        "rationale": "Source and answer agree.",
                    }
                },
            )

    def test_sealed_output_paths_are_explicit_and_deterministic(self):
        json_path, markdown_path = resolve_output_paths(
            sealed_run=True,
            output_dir=None,
            output_json=Path("reviewed_report.json"),
            output_markdown=Path("reviewed_report.md"),
            run_id="sealed",
        )

        self.assertEqual(json_path, Path("reviewed_report.json"))
        self.assertEqual(markdown_path, Path("reviewed_report.md"))
        with self.assertRaisesRegex(ValueError, "output-json"):
            resolve_output_paths(
                sealed_run=True,
                output_dir=Path("output"),
                output_json=None,
                output_markdown=None,
                run_id="sealed",
            )

    def _raw_report(self) -> dict:
        return {
            "schema": "ai-chat-r2-http-sse-e2e/v2",
            "run_id": "r2-fresh50-test",
            "deployment_executed": False,
            "candidate_database_modified": False,
            "summary": {"total": 2},
            "results": [
                {
                    "case_id": "fresh50-01",
                    "product_pass": True,
                    "transport_pass": True,
                    "answer": "100 VND",
                    "answer_state": "full",
                    "expected_answer_state": "full",
                    "expected_operation": "point_lookup",
                    "timing_ms": {"total": 100},
                    "typed_table_v2": {
                        "operation": "point_lookup",
                        "citation_validation": True,
                        "execution_trace_ids": ["trace-1"],
                    },
                    "evidence": [{"source_ref": "doc:line:1"}],
                },
                {
                    "case_id": "fresh50-02",
                    "product_pass": False,
                    "transport_pass": True,
                    "answer": "Không đủ dữ liệu",
                    "answer_state": "insufficient",
                    "expected_answer_state": "review_required",
                    "expected_operation": "matrix_lookup",
                    "timing_ms": {"total": 120},
                    "typed_table_v2": {
                        "operation": None,
                        "citation_validation": False,
                        "execution_trace_ids": [],
                    },
                    "evidence": [],
                    "source_review": {
                        "expected_cells": [],
                        "safety_coordinates": [
                            {"cell_id": "dash-cell"}
                        ],
                    },
                },
            ],
        }
