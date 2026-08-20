from __future__ import annotations

import json
import hashlib
import sys
import tempfile
from collections import Counter
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from r2_chat_e2e_case_catalog import (  # noqa: E402
    load_case_catalog,
    validate_case_catalog,
)


SCHEMA = "vn100-typed-table-qa-sealed60x/v1"
SECTORS = (
    "industrial_construction",
    "consumer_retail",
    "materials_energy_utilities",
    "insurance",
    "technology_transport_services",
    "cross_sector_safety",
)
OPERATIONS = (
    ["point_lookup"] * 22
    + ["matrix_lookup"] * 14
    + ["comparison"] * 10
    + ["aggregation"] * 7
    + ["table_summary"] * 7
)


class Sealed60XSourceContractTests(SimpleTestCase):
    def test_accepts_exact_cross_sector_release_quotas(self):
        cases = self._load(self._payload())

        failures = validate_case_catalog(cases, ())

        self.assertEqual(failures, ())
        self.assertEqual(
            [case.case_id for case in cases],
            [f"sealed60x-{index:02d}" for index in range(1, 61)],
        )
        self.assertEqual(sum(case.answerable for case in cases), 48)
        self.assertEqual(
            Counter(case.expected_operation for case in cases),
            Counter(OPERATIONS),
        )
        self.assertEqual(
            Counter(case.sector for case in cases),
            {sector: 10 for sector in SECTORS},
        )

    def test_rejects_quota_drift_and_invalid_case_sequence(self):
        payload = self._payload()
        payload["cases"][0]["case_id"] = "sealed60x-99"
        payload["cases"][1]["sector"] = "insurance"
        payload["cases"][2]["expected"]["answerable"] = False
        payload["cases"][2]["expected"]["state"] = "review_required"
        payload["cases"][2]["expected"]["degradation"] = "ambiguous_source"
        payload["cases"][2]["source_review"]["expected_cells"] = []
        payload["cases"][2]["source_review"]["unanswerable_reason"] = (
            "Nguồn có nhiều tọa độ tương đương."
        )
        payload["cases"][2]["source_review"]["safety_coordinates"] = [
            self._safety_cell(3)
        ]
        payload["cases"][22]["expected"]["operation"] = "point_lookup"
        cases = self._load(payload)

        failures = validate_case_catalog(cases, ())

        self.assertIn("invalid_sealed60x_case_id_sequence", failures)
        self.assertIn(
            "invalid_sealed60x_sector_count:industrial_construction:9",
            failures,
        )
        self.assertIn(
            "invalid_sealed60x_sector_count:insurance:11",
            failures,
        )
        self.assertIn("invalid_sealed60x_answerable_count:47", failures)
        self.assertIn(
            "invalid_sealed60x_operation_count:point_lookup:23",
            failures,
        )

    def test_rejects_prior_material_target_at_strict_threshold(self):
        cases = self._load(self._payload())
        prior = cases[0]

        failures = validate_case_catalog(
            (cases[0],),
            (prior.question,),
            baseline_cases=(prior,),
        )

        self.assertIn(
            "baseline_question_overlap:sealed60x-01",
            failures,
        )
        self.assertIn(
            "baseline_material_target_overlap:sealed60x-01",
            failures,
        )

    def test_rejects_internal_question_similarity_at_strict_threshold(self):
        payload = self._payload()
        payload["cases"][1]["question"] = (
            payload["cases"][0]["question"] + " ngay"
        )
        cases = self._load(payload)

        failures = validate_case_catalog(cases, ())

        self.assertIn(
            "internal_question_overlap:sealed60x-02",
            failures,
        )

    def test_recomputes_cell_and_derived_decimal_values(self):
        payload = self._payload()
        comparison = next(
            case
            for case in payload["cases"]
            if case["expected"]["operation"] == "comparison"
        )
        comparison["source_review"]["expected_cells"][0][
            "normalized_value"
        ] = "1"
        comparison["source_review"]["expected_derived"][
            "normalized_value"
        ] = "1"
        cases = self._load(payload)

        failures = validate_case_catalog(cases, ())

        self.assertIn(
            f"expected_cell_value_mismatch:{comparison['case_id']}:0",
            failures,
        )
        self.assertIn(
            f"expected_derived_value_mismatch:{comparison['case_id']}",
            failures,
        )

    def _payload(self) -> dict:
        cases = []
        for offset, operation in enumerate(OPERATIONS):
            index = offset + 1
            answerable = index <= 48
            sector = SECTORS[offset // 10]
            source_cells = (
                [self._cell(index, suffix="a")]
                if answerable
                else []
            )
            expected_derived = None
            if answerable and operation in {"comparison", "aggregation"}:
                source_cells.append(self._cell(index, suffix="b"))
                expected_derived = {
                    "operator": (
                        "difference"
                        if operation == "comparison"
                        else "sum"
                    ),
                    "normalized_value": (
                        "1000000"
                        if operation == "comparison"
                        else "3000000"
                    ),
                    "unit": "VND",
                    "source_cell_ids": [
                        cell["cell_id"] for cell in source_cells
                    ],
                }
            cases.append(
                {
                    "case_id": f"sealed60x-{index:02d}",
                    "cohort": "new_ticker",
                    "ticker": f"X{index:02d}",
                    "sector": sector,
                    "table_archetype": "financial_note_table",
                    "difficulty": "hard",
                    "question": (
                        f"Tọa độ tài chính độc lập số {index} có giá trị "
                        "bao nhiêu theo thuyết minh, mã "
                        f"{hashlib.sha256(str(index).encode()).hexdigest()[:16]}?"
                    ),
                    "expected": {
                        "state": "full" if answerable else "review_required",
                        "operation": operation,
                        "answerable": answerable,
                        "degradation": (
                            "" if answerable else "ambiguous_source"
                        ),
                    },
                    "source_review": {
                        "document_version_id": f"sha256:document-{index}",
                        "table_id": f"table-{index}",
                        "table_semantics": f"{index}. Bảng thuyết minh",
                        "row_semantics": (
                            [f"Chỉ tiêu {index}"] if answerable else []
                        ),
                        "column_semantics": (
                            ["31/03/2026"] if answerable else []
                        ),
                        "expected_cells": source_cells,
                        "accepted_material_coordinates": [],
                        "expected_derived": expected_derived,
                        "unanswerable_reason": (
                            ""
                            if answerable
                            else "Nguồn không đủ để công bố số."
                        ),
                        "safety_coordinates": (
                            [] if answerable else [self._safety_cell(index)]
                        ),
                    },
                }
            )
        return {"schema": SCHEMA, "cases": cases}

    def _cell(self, index: int, *, suffix: str) -> dict:
        value = "1000000" if suffix == "a" else "2000000"
        return {
            "document_version_id": f"sha256:document-{index}",
            "table_id": f"table-{index}",
            "cell_id": f"cell-{index}-{suffix}",
            "table_title": f"{index}. Bảng thuyết minh",
            "row_path": [f"Chỉ tiêu {index} {suffix}"],
            "column_path": ["31/03/2026"],
            "period": "2026-03-31",
            "position": "closing",
            "raw_value": value,
            "normalized_value": value,
            "unit": "VND",
            "source_locator": (
                f"sha256:document-{index}:page:1:lines:1-3"
            ),
            "source_lines": [2],
        }

    def _safety_cell(self, index: int) -> dict:
        return {
            "document_version_id": f"sha256:document-{index}",
            "table_id": f"table-{index}",
            "cell_id": f"cell-{index}-dash",
            "table_title": f"{index}. Bảng thuyết minh",
            "row_path": [f"Chỉ tiêu {index}"],
            "column_path": ["31/03/2026"],
            "raw_value": "-",
            "status": "dash_ambiguous",
            "unit": "VND",
            "source_locator": (
                f"sha256:document-{index}:page:1:lines:1-3"
            ),
            "source_lines": [2],
        }

    def _load(self, payload: dict):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            path.write_text(
                json.dumps(payload, ensure_ascii=False),
                "utf-8",
            )
            return load_case_catalog(path)
