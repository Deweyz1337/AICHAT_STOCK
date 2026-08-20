from __future__ import annotations

import sys
import hashlib
import tempfile
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from evaluate_r2_sealed60x_release_gate import (  # noqa: E402
    evaluate_release_gate,
    reviewed_report_matches_inputs,
    validate_sealed_anchor,
    validate_test_output,
)


class Sealed60XReleaseGateTests(SimpleTestCase):
    def test_blocks_release_when_human_review_finds_product_defects(self):
        report = {
            "status": "complete",
            "summary": {
                "total": 60,
                "transport_passed": 60,
                "product_passed": 12,
                "product_defect": 37,
                "accepted_fail_closed": 8,
                "pending_review": 0,
                "model_call_totals": {
                    "llm": 0,
                    "embedding": 0,
                    "reranker": 0,
                },
            },
        }

        gate = evaluate_release_gate(
            report,
            test_evidence=self._test_evidence(),
        )

        self.assertEqual(gate["decision"], "blocked")
        self.assertFalse(gate["gates"]["zero_product_defects"]["passed"])
        self.assertFalse(
            gate["gates"]["all_safety_cases_accepted_fail_closed"]["passed"]
        )
        self.assertFalse(gate["finalization_executed"])

    def test_rejects_fabricated_passing_summary_without_results(self):
        report = {
            "schema": "ai-chat-r2-http-sse-e2e-reviewed/v2",
            "status": "complete",
            "sealed_run": True,
            "catalog_sha256": "a" * 64,
            "summary": {
                "total": 60,
                "transport_passed": 60,
                "product_passed": 60,
                "accepted": 48,
                "accepted_fail_closed": 12,
                "pending_review": 0,
                "model_call_totals": {
                    "llm": 0,
                    "embedding": 0,
                    "reranker": 0,
                },
            },
            "results": [],
        }

        gate = evaluate_release_gate(
            report,
            test_evidence=self._test_evidence(),
        )

        self.assertEqual(gate["decision"], "blocked")
        self.assertFalse(gate["gates"]["result_contract"]["passed"])

    def test_adjudicated_source_defect_is_not_counted_as_product_defect(self):
        answerable = [
            self._reviewed_result(
                f"sealed60y-{index:02d}",
                decision=(
                    "source_or_metadata_defect"
                    if index == 1
                    else "accepted"
                ),
                safety=False,
            )
            for index in range(1, 49)
        ]
        safety = [
            self._reviewed_result(
                f"sealed60y-{index:02d}",
                decision=(
                    "golden_expectation_corrected"
                    if index == 59
                    else "accepted_fail_closed"
                ),
                safety=True,
            )
            for index in range(49, 61)
        ]
        report = {
            "schema": "ai-chat-r2-http-sse-e2e-reviewed/v2",
            "status": "complete",
            "sealed_run": True,
            "summary": {
                "total": 60,
                "transport_passed": 60,
                "product_passed": 58,
                "accepted": 47,
                "accepted_fail_closed": 11,
                "source_or_metadata_defect": 1,
                "golden_expectation_corrected": 1,
                "product_defect": 0,
                "transport_or_operational_defect": 0,
                "pending_review": 0,
                "model_call_totals": {
                    "llm": 0,
                    "embedding": 0,
                    "reranker": 0,
                },
            },
            "results": [*answerable, *safety],
        }

        gate = evaluate_release_gate(
            report,
            test_evidence=self._test_evidence(),
        )

        self.assertTrue(gate["gates"]["result_contract"]["passed"])
        self.assertTrue(gate["gates"]["zero_product_defects"]["passed"])
        self.assertTrue(gate["gates"]["automated_product_gate"]["passed"])
        self.assertTrue(
            gate["gates"]["all_answerable_cases_accepted"]["passed"]
        )
        self.assertTrue(
            gate["gates"]["all_safety_cases_accepted_fail_closed"][
                "passed"
            ]
        )

    def test_blocks_release_when_post_review_catalog_validation_fails(self):
        gate = evaluate_release_gate(
            {},
            test_evidence=self._test_evidence(),
            catalog_validation={
                "schema": "r2-sealed60x-catalog-validation/v2",
                "valid": False,
                "failures": ["internal_question_overlap"],
            },
        )

        self.assertEqual(gate["decision"], "blocked")
        self.assertFalse(
            gate["gates"]["catalog_validation"]["passed"]
        )

    def test_test_output_binding_rejects_claimed_count_not_in_log(self):
        content = "Ran 1 test in 0.001s\nOK\n"
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "tests.log"
            log.write_text(content, "utf-8")
            evidence = self._test_evidence()
            evidence["output_path"] = str(log)
            evidence["output_sha256"] = hashlib.sha256(
                log.read_bytes()
            ).hexdigest()

            self.assertFalse(
                validate_test_output(evidence, root=ROOT)
            )

    def test_test_output_binding_accepts_powershell_utf16_log(self):
        content = "Ran 409 tests in 5.0s\r\nOK\r\n"
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "tests.log"
            log.write_text(content, "utf-16")
            evidence = self._test_evidence()
            evidence["tests_run"] = 409
            evidence["output_path"] = str(log)
            evidence["output_sha256"] = hashlib.sha256(
                log.read_bytes()
            ).hexdigest()

            self.assertTrue(validate_test_output(evidence, root=ROOT))

    def test_reviewed_report_binding_rejects_mutated_content(self):
        raw = {
            "schema": "ai-chat-r2-http-sse-e2e/v2",
            "sealed_run": True,
            "summary": {"total": 1},
            "results": [
                {
                    "case_id": "sealed60x-01",
                    "answer_state": "full",
                    "source_review": {
                        "expected_cells": [{"cell_id": "cell-1"}],
                        "safety_coordinates": [],
                    },
                    "evidence": [{"source_ref": "source:1"}],
                    "typed_table_v2": {
                        "citation_validation": {"valid": True},
                        "execution_trace_ids": ["trace-1"],
                    },
                }
            ],
        }
        decisions = {
            "sealed60x-01": {
                "decision": "accepted",
                "source_ref": ["source:1"],
                "rationale": "verified",
                "user_impact": "correct",
                "defect_family": "none",
            }
        }
        from adjudicate_r2_chat_e2e_report import adjudicate_report

        reviewed = adjudicate_report(raw, decisions)
        reviewed["results"][0]["review"]["decision"] = "product_defect"

        self.assertFalse(
            reviewed_report_matches_inputs(
                reviewed,
                raw_report=raw,
                decisions=decisions,
            )
        )

    def test_sealed_anchor_rejects_raw_not_in_original_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw_path = root / "raw_report.json"
            markdown_path = root / "raw_report.md"
            manifest_path = root / "sealed_run_manifest.json"
            raw_path.write_text('{"run_id":"forged"}', "utf-8")
            markdown_path.write_text("# raw\n", "utf-8")
            manifest = {
                "schema": "ai-chat-r2-sealed-run/v1",
                "run_id": "original",
                "catalog_sha256": "c" * 64,
                "raw_json_sha256": "a" * 64,
                "raw_markdown_sha256": hashlib.sha256(
                    markdown_path.read_bytes()
                ).hexdigest(),
                "case_count": 60,
            }
            manifest_path.write_text(
                __import__("json").dumps(manifest),
                "utf-8",
            )
            checksums = {
                "schema": "r2-sealed60x-raw-artifact-checksums/v1",
                "artifacts": [],
            }

            bindings = validate_sealed_anchor(
                raw_report={"run_id": "forged"},
                raw_report_path=raw_path,
                raw_markdown_path=markdown_path,
                catalog_sha256="c" * 64,
                manifest=manifest,
                manifest_path=manifest_path,
                checksums=checksums,
            )

        self.assertFalse(bindings["raw_to_sealed_manifest"])

    def _test_evidence(self) -> dict:
        return {
            "schema": "r2-regression-test-evidence/executed-v2",
            "command": (
                "python backend\\manage.py test ai_chat ai_knowledge "
                "--settings=config.test_sqlite_settings --noinput"
            ),
            "tests_run": 400,
            "exit_code": 0,
            "executed_by_release_gate": True,
            "output_sha256": "a" * 64,
        }

    @staticmethod
    def _reviewed_result(
        case_id: str,
        *,
        decision: str,
        safety: bool,
    ) -> dict:
        published = not safety
        return {
            "case_id": case_id,
            "transport_pass": True,
            "product_pass": decision
            in {"accepted", "accepted_fail_closed"},
            "answer_state": "full" if published else "review_required",
            "claim_count": 1 if published else 0,
            "evidence": [{"source_ref": "source:1"}] if published else [],
            "typed_table_v2": {
                "citation_validation": published,
                "execution_trace_ids": ["trace-1"] if published else [],
            },
            "source_review": {
                "expected_cells": (
                    [{"cell_id": "cell-1"}] if not safety else []
                ),
                "safety_coordinates": (
                    [{"cell_id": "cell-1"}] if safety else []
                ),
            },
            "review": {"decision": decision},
        }
