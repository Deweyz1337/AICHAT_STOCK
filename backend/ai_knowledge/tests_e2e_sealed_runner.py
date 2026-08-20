from __future__ import annotations

import hashlib
import sys
import tempfile
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from r2_chat_e2e_case_catalog import (  # noqa: E402
    E2ECase,
    ExpectedSourceCell,
)
from run_r2_chat_e2e_20 import (  # noqa: E402
    evaluate_strict_product_gate,
    report_paths,
    validate_sealed_preconditions,
)


class SealedE2ERunnerTests(SimpleTestCase):
    def test_strict_gate_changes_wrong_ssb_coordinate_to_product_failure(self):
        case = self._case()
        answer = {
            "state": "full",
            "degradation": None,
            "claims": [
                {
                    "claim_id": "claim-wrong",
                    "claim_type": "observed",
                    "value": "28450000",
                    "unit": "%",
                    "period": "2026-03-31",
                    "source_cell_ids": ["wrong-cell"],
                    "execution_trace_id": "trace-1",
                }
            ],
        }
        evidence = [
            {
                "claim_scope": "claim-wrong",
                "metadata": {
                    "document_version_id": "sha256:ssb",
                    "table_id": "owner-equity-table",
                    "cell_id": "wrong-cell",
                    "table_title": "(a) Vốn góp của chủ sở hữu",
                    "row_path": ["Vốn góp của cổ đông"],
                    "column_path": ["31.03.2026"],
                    "period": "2026-03-31",
                    "position": "closing",
                },
            }
        ]

        strict = evaluate_strict_product_gate(
            case,
            answer=answer,
            evidence=evidence,
            observed_operation="point_lookup",
        )

        self.assertFalse(strict["passed"])
        self.assertIn("wrong_table", strict["failure_reasons"])
        self.assertIn("wrong_row", strict["failure_reasons"])
        self.assertIn("wrong_value", strict["failure_reasons"])
        self.assertIn("wrong_unit", strict["failure_reasons"])

    def test_sealed_preflight_requires_hash_strict_mode_and_empty_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "fresh60.json"
            catalog.write_bytes(b'{"schema":"fresh60"}\n')
            digest = hashlib.sha256(catalog.read_bytes()).hexdigest()
            output = root / "sealed-output"

            observed = validate_sealed_preconditions(
                case_file=catalog,
                expected_sha256=digest,
                output_dir=output,
                keep_data=False,
                strict_source_gate=True,
            )

            self.assertEqual(observed, digest)
            with self.assertRaisesRegex(ValueError, "catalog SHA-256"):
                validate_sealed_preconditions(
                    case_file=catalog,
                    expected_sha256="0" * 64,
                    output_dir=output,
                    keep_data=False,
                    strict_source_gate=True,
                )
            with self.assertRaisesRegex(ValueError, "strict source gate"):
                validate_sealed_preconditions(
                    case_file=catalog,
                    expected_sha256=digest,
                    output_dir=output,
                    keep_data=False,
                    strict_source_gate=False,
                )
            with self.assertRaisesRegex(ValueError, "keep-data"):
                validate_sealed_preconditions(
                    case_file=catalog,
                    expected_sha256=digest,
                    output_dir=output,
                    keep_data=True,
                    strict_source_gate=True,
                )

            output.mkdir()
            (output / "existing.json").write_text("{}", "utf-8")
            with self.assertRaisesRegex(FileExistsError, "must be empty"):
                validate_sealed_preconditions(
                    case_file=catalog,
                    expected_sha256=digest,
                    output_dir=output,
                    keep_data=False,
                    strict_source_gate=True,
                )

    def test_sealed_report_paths_are_deterministic(self):
        output = Path("output/fresh60")

        paths = report_paths(
            output_dir=output,
            run_id="random-run-id",
            sealed_run=True,
        )

        self.assertEqual(paths["json"], output / "raw_report.json")
        self.assertEqual(paths["markdown"], output / "raw_report.md")
        self.assertEqual(
            paths["manifest"],
            output / "sealed_run_manifest.json",
        )

    def _case(self) -> E2ECase:
        return E2ECase(
            case_id="fresh60-49",
            cohort="existing_ticker_new_target",
            ticker="SSB",
            sector="bank",
            table_archetype="other_assets",
            difficulty="hard",
            question="Tài sản Có khác của SSB là bao nhiêu?",
            expected_state="full",
            expected_operation="point_lookup",
            answerable=True,
            source_review={},
            catalog_schema="vn100-typed-table-qa-fresh60/v1",
            expected_cells=(
                ExpectedSourceCell(
                    document_version_id="sha256:ssb",
                    table_id="other-assets-table",
                    cell_id="other-assets-cell",
                    table_title="11. Tài sản Có khác",
                    row_path=("Tài sản Có khác",),
                    column_path=("31.03.2026",),
                    period="2026-03-31",
                    position="closing",
                    raw_value="3.119.309",
                    normalized_value="3119309000000",
                    unit="VND",
                    source_locator="sha256:ssb:page:30:lines:14-16",
                    source_lines=(16,),
                ),
            ),
        )
