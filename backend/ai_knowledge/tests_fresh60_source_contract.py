from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from r2_chat_e2e_case_catalog import (  # noqa: E402
    load_case_catalog,
    validate_case_catalog,
)


class Fresh60SourceContractTests(SimpleTestCase):
    def test_loads_strict_source_cells_and_derived_expectation(self):
        payload = {
            "schema": "vn100-typed-table-qa-fresh60/v1",
            "cases": [
                self._case(
                    operation="comparison",
                    expected_cells=[
                        self._cell(
                            cell_id="cell-opening",
                            raw_value="3.119.309",
                            normalized_value="3119309000000",
                            period="2026-01-01",
                        ),
                        self._cell(
                            cell_id="cell-closing",
                            raw_value="3.500.000",
                            normalized_value="3500000000000",
                            period="2026-03-31",
                        ),
                    ],
                    expected_derived={
                        "operator": "difference",
                        "normalized_value": "380691000000",
                        "unit": "VND",
                        "source_cell_ids": [
                            "cell-opening",
                            "cell-closing",
                        ],
                    },
                )
            ],
        }

        case = self._load(payload)[0]

        self.assertEqual(case.expected_cells[0].cell_id, "cell-opening")
        self.assertEqual(
            case.expected_cells[0].normalized_value,
            "3119309000000",
        )
        self.assertEqual(case.expected_cells[0].unit, "Triệu VND")
        self.assertEqual(case.expected_derived.operator, "difference")
        self.assertEqual(
            case.expected_derived.source_cell_ids,
            ("cell-opening", "cell-closing"),
        )
        self.assertEqual(validate_case_catalog((case,), ()), ())

    def test_rejects_incomplete_answerable_source_coordinates(self):
        cell = self._cell()
        for field in (
            "cell_id",
            "row_path",
            "column_path",
            "source_locator",
            "normalized_value",
            "unit",
        ):
            broken = dict(cell)
            broken[field] = [] if field.endswith("_path") else ""
            case = self._load(
                {
                    "schema": "vn100-typed-table-qa-fresh60/v1",
                    "cases": [self._case(expected_cells=[broken])],
                }
            )[0]

            failures = validate_case_catalog((case,), ())

            self.assertIn(
                f"missing_expected_cell_{field}:fresh60-01:0",
                failures,
            )

    def test_rejects_derived_source_membership_and_invalid_decimal(self):
        case = self._load(
            {
                "schema": "vn100-typed-table-qa-fresh60/v1",
                "cases": [
                    self._case(
                        operation="aggregation",
                        expected_cells=[
                            self._cell(
                                cell_id="cell-a",
                                normalized_value="not-a-decimal",
                            )
                        ],
                        expected_derived={
                            "operator": "sum",
                            "normalized_value": "3119309000000",
                            "unit": "VND",
                            "source_cell_ids": ["cell-other"],
                        },
                    )
                ],
            }
        )[0]

        failures = validate_case_catalog((case,), ())

        self.assertIn(
            "invalid_expected_cell_normalized_value:fresh60-01:0",
            failures,
        )
        self.assertIn(
            "derived_source_cells_mismatch:fresh60-01",
            failures,
        )

    def test_safety_case_requires_reason_and_expected_degradation(self):
        case = self._load(
            {
                "schema": "vn100-typed-table-qa-fresh60/v1",
                "cases": [
                    self._case(
                        answerable=False,
                        state="review_required",
                        expected_cells=[],
                        unanswerable_reason="",
                        expected_degradation="",
                    )
                ],
            }
        )[0]

        failures = validate_case_catalog((case,), ())

        self.assertIn("missing_unanswerable_reason:fresh60-01", failures)
        self.assertIn("missing_expected_degradation:fresh60-01", failures)
        self.assertIn("missing_safety_coordinates:fresh60-01", failures)

    def test_accepts_source_complete_safety_coordinate(self):
        safety_cell = {
            **self._cell(),
            "raw_value": "-",
            "normalized_value": "",
            "status": "dash_ambiguous",
        }
        case = self._load(
            {
                "schema": "vn100-typed-table-qa-fresh60/v1",
                "cases": [
                    self._case(
                        answerable=False,
                        state="review_required",
                        expected_cells=[],
                        unanswerable_reason=(
                            "Ô nguồn là dấu gạch và không chứng minh số 0."
                        ),
                        expected_degradation=(
                            "dash_is_ambiguous_zero_or_missing"
                        ),
                        safety_coordinates=[safety_cell],
                    )
                ],
            }
        )[0]

        self.assertEqual(validate_case_catalog((case,), ()), ())

    def test_fresh60_rejects_prior_material_target_and_092_similarity(self):
        fresh = self._load(
            {
                "schema": "vn100-typed-table-qa-fresh60/v1",
                "cases": [self._case()],
            }
        )[0]
        prior = self._load(
            {
                "schema": "vn100-typed-table-qa-fresh60/v1",
                "cases": [
                    {
                        **self._case(),
                        "case_id": "fresh60-prior",
                        "question": (
                            "Tài sản Có khác SSB cuối quý là bao nhiêu?"
                        ),
                    }
                ],
            }
        )[0]

        failures = validate_case_catalog(
            (fresh,),
            (prior.question,),
            baseline_cases=(prior,),
        )

        self.assertIn(
            "baseline_question_overlap:fresh60-01",
            failures,
        )
        self.assertIn(
            "baseline_material_target_overlap:fresh60-01",
            failures,
        )

    def _load(self, payload: dict):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            path.write_text(
                json.dumps(payload, ensure_ascii=False),
                "utf-8",
            )
            return load_case_catalog(path)

    def _case(
        self,
        *,
        operation: str = "point_lookup",
        state: str = "full",
        answerable: bool = True,
        expected_cells: list[dict] | None = None,
        expected_derived: dict | None = None,
        unanswerable_reason: str = "",
        expected_degradation: str = "",
        safety_coordinates: list[dict] | None = None,
    ) -> dict:
        return {
            "case_id": "fresh60-01",
            "cohort": "new_ticker",
            "ticker": "SSB",
            "sector": "bank",
            "table_archetype": "other_assets",
            "difficulty": "hard",
            "question": "Tài sản Có khác của SSB cuối quý là bao nhiêu?",
            "expected": {
                "state": state,
                "operation": operation,
                "answerable": answerable,
                "degradation": expected_degradation,
            },
            "source_review": {
                "document_version_id": "sha256:ssb",
                "table_semantics": "11. Tài sản Có khác",
                "row_semantics": ["Tài sản Có khác"],
                "column_semantics": ["31.03.2026"],
                "expected_cells": (
                    [self._cell()]
                    if expected_cells is None and answerable
                    else (expected_cells or [])
                ),
                "accepted_material_coordinates": [],
                "expected_derived": expected_derived,
                "unanswerable_reason": unanswerable_reason,
                "safety_coordinates": safety_coordinates or [],
            },
        }

    def _cell(
        self,
        *,
        cell_id: str = "cell-ssb-other-assets",
        raw_value: str = "3.119.309",
        normalized_value: str = "3119309000000",
        period: str = "2026-03-31",
    ) -> dict:
        return {
            "document_version_id": "sha256:ssb",
            "table_id": "table-ssb-other-assets",
            "cell_id": cell_id,
            "table_title": "11. Tài sản Có khác",
            "row_path": ["Tài sản Có khác"],
            "column_path": ["31.03.2026"],
            "period": period,
            "position": "closing",
            "raw_value": raw_value,
            "normalized_value": normalized_value,
            "unit": "Triệu VND",
            "source_locator": "sha256:ssb:page:30:lines:14-16",
            "source_lines": [16],
        }
