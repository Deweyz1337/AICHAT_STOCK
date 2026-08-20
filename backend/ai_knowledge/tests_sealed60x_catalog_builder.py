from __future__ import annotations

import sys
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from build_r2_sealed60x_catalog import (  # noqa: E402
    SECTOR_OPERATION_PLANS,
    _pick_group,
    _usable_numeric,
    build_answerable_case,
    build_prior_inventory,
    build_safety_case,
    candidate_is_eligible,
    rank_candidates,
    sector_for_ticker,
)


class Sealed60XCatalogBuilderTests(SimpleTestCase):
    def test_operation_plan_has_exact_release_quotas(self):
        rows = [
            (sector, operation, answerable)
            for sector, plan in SECTOR_OPERATION_PLANS.items()
            for operation, answerable in plan
        ]
        counts = {
            operation: sum(
                candidate_operation == operation
                for _, candidate_operation, _ in rows
            )
            for operation in {
                "point_lookup",
                "matrix_lookup",
                "comparison",
                "aggregation",
                "table_summary",
            }
        }

        self.assertEqual(len(rows), 60)
        self.assertEqual(sum(answerable for _, _, answerable in rows), 48)
        self.assertEqual(
            counts,
            {
                "point_lookup": 22,
                "matrix_lookup": 14,
                "comparison": 10,
                "aggregation": 7,
                "table_summary": 7,
            },
        )

    def test_prior_inventory_rejects_question_and_material_target(self):
        prior_payload = {
            "schema": "vn100-typed-table-qa-fresh60/v1",
            "cases": [
                {
                    "case_id": "prior-01",
                    "question": "Tiền mặt của FPT cuối quý là bao nhiêu?",
                    "expected": {"operation": "point_lookup"},
                    "source_review": {
                        "document_version_id": "sha256:fpt",
                        "expected_cells": [
                            {
                                "document_version_id": "sha256:fpt",
                                "table_id": "table-cash",
                                "cell_id": "cell-cash",
                                "row_path": ["Tiền mặt"],
                                "column_path": ["31/03/2026"],
                            }
                        ],
                    },
                }
            ],
        }
        inventory = build_prior_inventory(
            [prior_payload],
            extra_questions=("Doanh thu FPT là bao nhiêu?",),
        )
        repeated = self._candidate(
            document_version_id="sha256:fpt",
            table_id="table-cash",
            cell_id="cell-cash",
            row_path=["Tiền mặt"],
            column_path=["31/03/2026"],
            operation="point_lookup",
        )

        self.assertEqual(len(inventory.normalized_questions), 2)
        self.assertIn("cell-cash", inventory.cell_ids)
        self.assertFalse(candidate_is_eligible(repeated, inventory))

    def test_sector_mapping_covers_cross_sector_release_groups(self):
        self.assertEqual(
            sector_for_ticker("CTD"),
            "industrial_construction",
        )
        self.assertEqual(sector_for_ticker("MWG"), "consumer_retail")
        self.assertEqual(
            sector_for_ticker("GAS"),
            "materials_energy_utilities",
        )
        self.assertEqual(sector_for_ticker("BVH"), "insurance")
        self.assertEqual(
            sector_for_ticker("FPT"),
            "technology_transport_services",
        )
        self.assertEqual(sector_for_ticker("VCB"), "")

    def test_prior_inventory_reads_ad_hoc_e2e_results(self):
        inventory = build_prior_inventory(
            [
                {
                    "schema": "ai-chat-r2-http-sse-e2e/v2",
                    "results": [
                        {
                            "question": (
                                "Biên lợi nhuận của HPG là bao nhiêu?"
                            ),
                            "expected_operation": "point_lookup",
                            "source_review": {
                                "document_version_id": "sha256:hpg",
                                "expected_cells": [
                                    {
                                        "document_version_id": (
                                            "sha256:hpg"
                                        ),
                                        "table_id": "table-margin",
                                        "cell_id": "cell-margin",
                                        "row_path": ["Biên lợi nhuận"],
                                        "column_path": ["31/03/2026"],
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
            extra_questions=(),
        )

        self.assertIn(
            "bien loi nhuan cua hpg la bao nhieu",
            inventory.normalized_questions,
        )
        self.assertIn("cell-margin", inventory.cell_ids)

    def test_candidate_ranking_is_deterministic_and_filters_prior_rows(self):
        inventory = build_prior_inventory([], extra_questions=())
        rows = [
            self._candidate(
                ticker="FPT",
                cell_id="cell-b",
                row_path=["Tài sản", "Phần mềm"],
                column_path=["31/03/2026", "Nguyên giá"],
            ),
            self._candidate(
                ticker="CTD",
                cell_id="cell-a",
                row_path=["Tiền"],
                column_path=["31/03/2026"],
            ),
            self._candidate(
                ticker="FPT",
                cell_id="cell-reference",
                status="missing",
            ),
        ]

        first = rank_candidates(rows, inventory)
        second = rank_candidates(list(reversed(rows)), inventory)

        self.assertEqual(
            [row["candidate_id"] for row in first],
            [row["candidate_id"] for row in second],
        )
        self.assertEqual(len(first), 2)
        self.assertEqual(first[0]["cell_id"], "cell-b")

    def test_builds_comparison_with_decimal_derived_lineage(self):
        opening = self._candidate(
            cell_id="cell-opening",
            normalized_value="1000000",
            scaled_value="1000000",
            raw_value="1.000.000",
            column_path=["01/01/2026"],
            period="2026-01-01",
            position="opening",
        )
        closing = self._candidate(
            cell_id="cell-closing",
            normalized_value="2500000",
            scaled_value="2500000",
            raw_value="2.500.000",
            column_path=["31/03/2026"],
            period="2026-03-31",
            position="closing",
        )

        case, review = build_answerable_case(
            index=1,
            sector="technology_transport_services",
            operation="comparison",
            cells=(opening, closing),
        )

        self.assertEqual(case["case_id"], "sealed60x-01")
        self.assertEqual(
            case["source_review"]["expected_derived"],
            {
                "operator": "difference",
                "normalized_value": "1500000",
                "unit": "VND",
                "source_cell_ids": [
                    "cell-opening",
                    "cell-closing",
                ],
            },
        )
        self.assertEqual(review["decision"], "source_verified")

    def test_builds_fail_closed_case_without_expected_numeric_cell(self):
        dash = self._candidate(
            cell_id="cell-dash",
            status="dash_ambiguous",
            raw_value="-",
            normalized_value="",
            scaled_value="",
        )

        case, review = build_safety_case(
            index=60,
            sector="cross_sector_safety",
            operation="point_lookup",
            cell=dash,
        )

        self.assertFalse(case["expected"]["answerable"])
        self.assertEqual(
            case["source_review"]["expected_cells"],
            [],
        )
        self.assertEqual(
            case["source_review"]["safety_coordinates"][0]["status"],
            "dash_ambiguous",
        )
        self.assertEqual(review["decision"], "source_verified")

    def test_safety_question_preserves_requested_operation(self):
        dash = self._candidate(
            status="dash_ambiguous",
            raw_value="-",
            normalized_value="",
            scaled_value="",
        )

        aggregation, _ = build_safety_case(
            index=57,
            sector="cross_sector_safety",
            operation="aggregation",
            cell=dash,
        )
        summary, _ = build_safety_case(
            index=59,
            sector="cross_sector_safety",
            operation="table_summary",
            cell=dash,
        )

        self.assertIn("tính tổng", aggregation["question"])
        self.assertIn("tóm tắt", summary["question"])

    def test_rejects_foreign_currency_quantity_mislabeled_as_vnd(self):
        candidate = self._candidate(
            row_path=["Euro", "EUR"],
            column_path=["Số đầu năm"],
        )

        self.assertFalse(_usable_numeric(candidate))

    def test_rejects_physical_quantity_mislabeled_as_vnd(self):
        candidate = self._candidate(
            row_path=["Mủ cốm", "Tấn"],
            raw_value="950,44",
            normalized_value="950.44",
            scaled_value="950.44",
        )

        self.assertFalse(_usable_numeric(candidate))

    def test_rejects_compound_physical_unit_mislabeled_as_vnd(self):
        candidate = self._candidate(
            row_path=["Bia", "thùng/Kết"],
        )

        self.assertFalse(_usable_numeric(candidate))

    def test_rejects_already_scaled_large_value_marked_as_million_vnd(self):
        candidate = self._candidate(
            raw_value="23.728.403.638",
            normalized_value="23728403638",
            scaled_value="23728403638000000",
        )
        candidate["unit"] = "triệu VND"
        candidate["currency"] = ""

        self.assertFalse(_usable_numeric(candidate))

    def test_question_path_does_not_read_bullet_as_negative_sign(self):
        candidate = self._candidate(row_path=["- Mủ cốm", "Tấn"])

        case, _ = build_answerable_case(
            index=1,
            sector="materials_energy_utilities",
            operation="point_lookup",
            cells=(candidate,),
        )

        self.assertIn("- Mủ cốm", case["question"])
        self.assertNotIn("giảm Mủ cốm", case["question"])

    def test_comparison_requires_two_distinct_periods(self):
        increase = self._candidate(
            cell_id="cell-increase",
            column_path=["Trong năm", "Tăng"],
            period="2025-12-31",
        )
        decrease = self._candidate(
            cell_id="cell-decrease",
            column_path=["Trong năm", "Giảm"],
            period="2025-12-31",
        )

        with self.assertRaisesRegex(
            ValueError,
            "no eligible comparison candidate group",
        ):
            _pick_group(
                (increase, decrease),
                operation="comparison",
                used_cell_ids=set(),
                ticker_counts={},
            )

    def test_comparison_rejects_movement_column_as_time_endpoint(self):
        opening = self._candidate(
            cell_id="cell-opening",
            column_path=["Số đầu năm"],
            period="2025-01-01",
        )
        increase = self._candidate(
            cell_id="cell-increase",
            column_path=["Trong năm", "Tăng"],
            period="2025-12-31",
        )

        with self.assertRaisesRegex(
            ValueError,
            "no eligible comparison candidate group",
        ):
            _pick_group(
                (opening, increase),
                operation="comparison",
                used_cell_ids=set(),
                ticker_counts={},
            )

    def test_aggregation_rejects_total_plus_its_component(self):
        component = self._candidate(
            cell_id="cell-cash",
            row_path=["Tài sản", "Tiền"],
            column_path=["Giá trị hợp lý"],
        )
        total = self._candidate(
            cell_id="cell-total",
            row_path=["Tài sản", "Cộng"],
            column_path=["Giá trị hợp lý"],
        )

        with self.assertRaisesRegex(
            ValueError,
            "no eligible aggregation candidate group",
        ):
            _pick_group(
                (component, total),
                operation="aggregation",
                used_cell_ids=set(),
                ticker_counts={},
            )

    def _candidate(
        self,
        *,
        ticker: str = "FPT",
        document_version_id: str = "sha256:new",
        table_id: str = "table-new",
        cell_id: str = "cell-new",
        row_path: list[str] | None = None,
        column_path: list[str] | None = None,
        operation: str = "point_lookup",
        status: str = "numeric",
        normalized_value: str = "1000",
        scaled_value: str = "1000",
        raw_value: str = "1.000",
        period: str = "2026-03-31",
        position: str = "closing",
    ) -> dict:
        return {
            "ticker": ticker,
            "document_version_id": document_version_id,
            "table_id": table_id,
            "cell_id": cell_id,
            "table_title": "Bảng thuyết minh",
            "row_path": row_path or ["Chỉ tiêu"],
            "column_path": column_path or ["31/03/2026"],
            "period": period,
            "position": position,
            "raw_value": raw_value,
            "normalized_value": normalized_value,
            "scaled_value": scaled_value,
            "status": status,
            "unit": "VND",
            "currency": "VND",
            "source_locator": "sha256:new:page:1:lines:1-3",
            "source_lines": [2],
            "operation": operation,
        }
