from __future__ import annotations

import sys
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from r2_chat_e2e_case_catalog import (  # noqa: E402
    E2ECase,
    ExpectedDerivedValue,
    ExpectedSourceCell,
)
from r2_e2e_strict_source_gate import (  # noqa: E402
    evaluate_strict_source_gate,
)


class StrictSourceGateTests(SimpleTestCase):
    def test_rejects_ssb_wrong_table_row_value_and_unit(self):
        case = self._case()
        claims, evidence = self._observed(
            table_id="owner-equity-table",
            table_title="(a) Vốn góp của chủ sở hữu",
            cell_id="owner-equity-cell",
            row_path=["Vốn góp của cổ đông"],
            value="28450000",
            unit="%",
        )

        result = evaluate_strict_source_gate(
            case,
            claims=claims,
            evidence=evidence,
            answer_state="full",
            degradation="",
            observed_operation="point_lookup",
        )

        self.assertFalse(result.passed)
        self.assertEqual(
            set(result.failure_reasons),
            {"wrong_table", "wrong_row", "wrong_value", "wrong_unit"},
        )

    def test_accepts_exact_material_coordinate(self):
        case = self._case()
        claims, evidence = self._observed()

        result = evaluate_strict_source_gate(
            case,
            claims=claims,
            evidence=evidence,
            answer_state="full",
            degradation="",
            observed_operation="point_lookup",
        )

        self.assertTrue(result.passed)
        self.assertEqual(result.failure_reasons, ())
        self.assertEqual(result.observed_cells[0].cell_id, "other-assets-cell")

    def test_rejects_undeclared_duplicate_but_accepts_declared_coordinate(self):
        claims, evidence = self._observed(
            table_id="duplicate-table",
            cell_id="duplicate-cell",
        )

        rejected = evaluate_strict_source_gate(
            self._case(),
            claims=claims,
            evidence=evidence,
            answer_state="full",
            degradation="",
            observed_operation="point_lookup",
        )
        accepted = evaluate_strict_source_gate(
            self._case(
                accepted_material_coordinates=(
                    self._cell(
                        table_id="duplicate-table",
                        cell_id="duplicate-cell",
                    ),
                )
            ),
            claims=claims,
            evidence=evidence,
            answer_state="full",
            degradation="",
            observed_operation="point_lookup",
        )

        self.assertFalse(rejected.passed)
        self.assertIn("wrong_table", rejected.failure_reasons)
        self.assertTrue(accepted.passed)

    def test_comparison_requires_source_set_operator_and_derived_value(self):
        opening = self._cell(
            cell_id="opening-cell",
            period="2026-01-01",
            normalized_value="3000000000000",
        )
        closing = self._cell(
            cell_id="closing-cell",
            period="2026-03-31",
            normalized_value="3500000000000",
        )
        case = self._case(
            operation="comparison",
            expected_cells=(opening, closing),
            expected_derived=ExpectedDerivedValue(
                operator="difference",
                normalized_value="500000000000",
                unit="VND",
                source_cell_ids=("opening-cell", "closing-cell"),
            ),
        )
        claims = [
            self._claim(
                cell_ids=["opening-cell"],
                value="3000000000000",
                period="2026-01-01",
            ),
            self._claim(
                cell_ids=["closing-cell"],
                value="3500000000000",
                period="2026-03-31",
            ),
            self._claim(
                claim_type="derived",
                cell_ids=["opening-cell"],
                value="499999999999",
            ),
        ]
        evidence = [
            self._evidence(
                cell_id="opening-cell",
                period="2026-01-01",
            ),
            self._evidence(
                cell_id="closing-cell",
                period="2026-03-31",
            ),
        ]

        result = evaluate_strict_source_gate(
            case,
            claims=claims,
            evidence=evidence,
            answer_state="full",
            degradation="",
            observed_operation="aggregation",
        )

        self.assertFalse(result.passed)
        self.assertIn("wrong_operator", result.failure_reasons)
        self.assertIn("wrong_derived_source_set", result.failure_reasons)
        self.assertIn("wrong_derived_value", result.failure_reasons)

    def test_safety_case_rejects_claim_and_accepts_expected_degradation(self):
        case = self._case(
            state="review_required",
            answerable=False,
            expected_cells=(),
            expected_degradation="dash_is_ambiguous_zero_or_missing",
        )

        rejected = evaluate_strict_source_gate(
            case,
            claims=[self._claim()],
            evidence=[self._evidence()],
            answer_state="review_required",
            degradation="dash_is_ambiguous_zero_or_missing",
            observed_operation="",
        )
        accepted = evaluate_strict_source_gate(
            case,
            claims=[],
            evidence=[],
            answer_state="review_required",
            degradation="dash_is_ambiguous_zero_or_missing",
            observed_operation="",
        )

        self.assertFalse(rejected.passed)
        self.assertEqual(
            rejected.failure_reasons,
            ("safety_state_published_claim",),
        )
        self.assertTrue(accepted.passed)

    def _case(
        self,
        *,
        operation: str = "point_lookup",
        state: str = "full",
        answerable: bool = True,
        expected_cells: tuple[ExpectedSourceCell, ...] | None = None,
        accepted_material_coordinates: tuple[
            ExpectedSourceCell, ...
        ] = (),
        expected_derived: ExpectedDerivedValue | None = None,
        expected_degradation: str = "",
    ) -> E2ECase:
        return E2ECase(
            case_id="fresh60-01",
            cohort="new_ticker",
            ticker="SSB",
            sector="bank",
            table_archetype="other_assets",
            difficulty="hard",
            question="Tài sản Có khác của SSB là bao nhiêu?",
            expected_state=state,
            expected_operation=operation,
            answerable=answerable,
            source_review={},
            catalog_schema="vn100-typed-table-qa-fresh60/v1",
            expected_cells=(
                (self._cell(),)
                if expected_cells is None and answerable
                else (expected_cells or ())
            ),
            accepted_material_coordinates=accepted_material_coordinates,
            expected_derived=expected_derived,
            expected_degradation=expected_degradation,
        )

    def _cell(
        self,
        *,
        table_id: str = "other-assets-table",
        cell_id: str = "other-assets-cell",
        period: str = "2026-03-31",
        normalized_value: str = "3119309000000",
    ) -> ExpectedSourceCell:
        return ExpectedSourceCell(
            document_version_id="sha256:ssb",
            table_id=table_id,
            cell_id=cell_id,
            table_title="11. Tài sản Có khác",
            row_path=("Tài sản Có khác",),
            column_path=("31.03.2026",),
            period=period,
            position="closing",
            raw_value="3.119.309",
            normalized_value=normalized_value,
            unit="VND",
            source_locator="sha256:ssb:page:30:lines:14-16",
            source_lines=(16,),
        )

    def _observed(
        self,
        *,
        table_id: str = "other-assets-table",
        table_title: str = "11. Tài sản Có khác",
        cell_id: str = "other-assets-cell",
        row_path: list[str] | None = None,
        value: str = "3119309000000",
        unit: str = "VND",
    ) -> tuple[list[dict], list[dict]]:
        return (
            [self._claim(cell_ids=[cell_id], value=value, unit=unit)],
            [
                self._evidence(
                    table_id=table_id,
                    table_title=table_title,
                    cell_id=cell_id,
                    row_path=row_path,
                )
            ],
        )

    def _claim(
        self,
        *,
        claim_type: str = "observed",
        cell_ids: list[str] | None = None,
        value: str = "3119309000000",
        unit: str = "VND",
        period: str = "2026-03-31",
    ) -> dict:
        return {
            "claim_id": "claim-1",
            "claim_type": claim_type,
            "value": value,
            "unit": unit,
            "period": period,
            "source_cell_ids": cell_ids or ["other-assets-cell"],
            "execution_trace_id": "trace-1",
        }

    def _evidence(
        self,
        *,
        table_id: str = "other-assets-table",
        table_title: str = "11. Tài sản Có khác",
        cell_id: str = "other-assets-cell",
        row_path: list[str] | None = None,
        period: str = "2026-03-31",
    ) -> dict:
        return {
            "source_ref": "sha256:ssb:table:cell",
            "claim_scope": "claim-1",
            "metadata": {
                "document_version_id": "sha256:ssb",
                "table_id": table_id,
                "cell_id": cell_id,
                "table_title": table_title,
                "row_path": (
                    row_path
                    if row_path is not None
                    else ["Tài sản Có khác"]
                ),
                "column_path": ["31.03.2026"],
                "period": period,
                "position": "closing",
                "execution_trace_id": "trace-1",
            },
        }
