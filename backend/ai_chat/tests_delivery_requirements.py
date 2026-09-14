"""Public request-normalization regressions for output components."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from django.test import SimpleTestCase

from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.domain.contracts import AnswerRequirements, Obligation, TurnRequest


class OutputRequirementsNormalizationTests(SimpleTestCase):
    """Planner shape must not change the request's user-visible components."""

    # Keep this public normalizer regression runnable from a clean checkout.
    # The ignored baseline matrix is an evidence artifact, while the recorded
    # planner payloads below are part of the frozen acceptance fixture.
    _ACCEPTANCE_FIXTURE = (
        Path(__file__).resolve().parents[2]
        / "scripts"
        / "fixtures"
        / "delivery_acceptance.v1.json"
    )

    @classmethod
    def _recorded_plan(cls, name: str) -> tuple[TurnRequest, tuple[Obligation, ...]]:
        fixture = json.loads(cls._ACCEPTANCE_FIXTURE.read_text(encoding="utf-8"))
        case_id = {"auto": "Q207-plan-a", "ui": "Q207-plan-b"}[name]
        section = next(case for case in fixture["cases"] if case["id"] == case_id)
        recorded_plan = section["recorded_plan"]
        request = TurnRequest(
            section["question"],
            f"q207-{name}",
            # HDC is the issuer in the accepted source bundle and both raw
            # recorded plans.  Keeping it explicit avoids deriving test input
            # from an ignored runner snapshot.
            ticker="HDC",
            locale="vi",
            known_as_of="2026-09-14",
        )
        values: list[Obligation] = []
        for raw in recorded_plan["obligations"]:
            kwargs = {
                key: raw[key]
                for key in (
                    "obligation_id", "kind", "entities", "concept_id", "period",
                    "operation", "evidence_requirement", "action_types", "fetch_all",
                    "query_text", "relation_predicates", "answer_role",
                )
                if key in raw
            }
            for key in ("entities", "action_types", "relation_predicates"):
                if isinstance(kwargs.get(key), list):
                    kwargs[key] = tuple(kwargs[key])
            values.append(Obligation(**kwargs))
        return request, tuple(values)

    @staticmethod
    def _numeric(
        obligation_id: str,
        ticker: str,
        metric: str = "net_revenue",
        operation: str = "percentage_change",
    ) -> Obligation:
        return Obligation(
            obligation_id,
            "structured_fact",
            (ticker,),
            metric,
            operation=operation,
            requirements=AnswerRequirements(
                metric_keys=(metric,),
                operation=operation,
            ),
        )

    def test_recorded_q207_plans_have_identical_financial_requirements(self):
        normalized_by_plan = {}
        for name in ("auto", "ui"):
            request, raw = self._recorded_plan(name)
            normalized = normalize_obligations(request, raw)
            normalized_by_plan[name] = normalized
            financial = [
                item
                for item in normalized
                if item.requirements.operation == "percentage_change"
            ]
            self.assertEqual(len(financial), 1)
            self.assertEqual(len(financial[0].output_requirements), 4)
            self.assertEqual(
                {part.component_kind for part in financial[0].output_requirements},
                {"result", "formula", "operands", "sources"},
            )
            self.assertEqual(financial[0].requirements.metric_keys, ("net_revenue",))
            self.assertEqual(financial[0].requirements.unresolved, ())
        self.assertEqual(
            {
                part.component_kind
                for part in normalized_by_plan["auto"]
                if part.requirements.operation == "percentage_change"
                for part in part.output_requirements
            },
            {
                part.component_kind
                for part in normalized_by_plan["ui"]
                if part.requirements.operation == "percentage_change"
                for part in part.output_requirements
            },
        )

    def test_formula_education_node_is_absorbed_only_after_matching_requirement(self):
        numeric = self._numeric("growth", "HDC")
        existing = replace(
            numeric.requirements,
            output_requirements=numeric.requirements.output_requirements,
        )
        numeric = replace(numeric, requirements=existing)
        auxiliary = Obligation(
            "formula-education",
            "education",
            concept_id="revenue_growth_rate_formula",
            operation="define",
        )
        text = "Tính tăng trưởng doanh thu thuần HDC và nêu công thức cùng nguồn."
        normalized = normalize_obligations(
            TurnRequest(text, "auxiliary-formula", locale="vi"),
            (numeric, auxiliary),
        )
        self.assertEqual([item.obligation_id for item in normalized], ["growth"])
        self.assertEqual(
            {part.component_kind for part in normalized[0].output_requirements},
            {"result", "formula", "sources"},
        )
        self.assertEqual(
            [part.goal_id for part in normalized[0].output_requirements],
            ["growth", "growth", "growth"],
        )

    def test_true_roe_education_remains_independent_from_numeric_goal(self):
        numeric = self._numeric("growth", "HDC")
        education = Obligation("roe", "education", concept_id="roe", operation="define")
        text = "Giải thích ROE là gì, đồng thời tính tăng trưởng doanh thu HDC và nêu công thức."
        normalized = normalize_obligations(
            TurnRequest(text, "roe-and-growth", locale="vi"),
            (numeric, education),
        )
        self.assertEqual([item.obligation_id for item in normalized], ["growth", "roe"])
        self.assertEqual(
            {part.component_kind for part in normalized[0].output_requirements},
            {"result", "formula"},
        )
        self.assertEqual(
            {part.component_kind for part in normalized[1].output_requirements},
            {"education"},
        )

    def test_standalone_formula_education_is_explicit_when_no_numeric_goal_exists(self):
        education = Obligation(
            "formula-education",
            "education",
            concept_id="revenue_growth_rate_formula",
            operation="define",
        )
        text = "Công thức tính tỷ lệ tăng trưởng doanh thu là gì?"
        normalized = normalize_obligations(
            TurnRequest(text, "standalone-formula", locale="vi"),
            (education,),
        )
        self.assertEqual([item.obligation_id for item in normalized], ["formula-education"])
        self.assertEqual(
            {part.component_kind for part in normalized[0].output_requirements},
            {"education"},
        )
        self.assertIn(
            "education_concept_unsupported",
            normalized[0].requirements.unresolved,
        )

    def test_negated_formula_does_not_force_formula_or_keep_auxiliary_node(self):
        numeric = self._numeric("growth", "HDC")
        auxiliary = Obligation(
            "formula-education",
            "education",
            concept_id="revenue_growth_rate_formula",
            operation="define",
        )
        text = "Tính tăng trưởng doanh thu HDC, không cần nêu công thức."
        normalized = normalize_obligations(
            TurnRequest(text, "negated-formula", locale="vi"),
            (numeric, auxiliary),
        )
        self.assertEqual([item.obligation_id for item in normalized], ["growth"])
        self.assertNotIn(
            "formula",
            {part.component_kind for part in normalized[0].output_requirements},
        )

    def test_formula_scope_stays_with_hdc_net_revenue_goal(self):
        hdc_revenue = self._numeric("hdc-growth", "HDC", "net_revenue")
        hdc_profit = self._numeric("hdc-profit", "HDC", "gross_profit", "difference")
        fpt_revenue = self._numeric("fpt-growth", "FPT", "net_revenue")
        auxiliary = Obligation(
            "formula-education",
            "education",
            concept_id="revenue_growth_rate_formula",
            operation="define",
        )
        text = (
            "Tính tăng trưởng doanh thu thuần HDC, chỉ nêu công thức cho HDC; "
            "đồng thời tính chênh lệch lợi nhuận gộp HDC và tăng trưởng doanh thu FPT."
        )
        normalized = normalize_obligations(
            TurnRequest(text, "scoped-formula", locale="vi"),
            (hdc_revenue, hdc_profit, fpt_revenue, auxiliary),
        )
        by_id = {item.obligation_id: item for item in normalized}
        self.assertEqual(set(by_id), {"hdc-growth", "hdc-profit", "fpt-growth"})
        self.assertIn(
            "formula",
            {part.component_kind for part in by_id["hdc-growth"].output_requirements},
        )
        self.assertNotIn(
            "formula",
            {part.component_kind for part in by_id["hdc-profit"].output_requirements},
        )
        self.assertNotIn(
            "formula",
            {part.component_kind for part in by_id["fpt-growth"].output_requirements},
        )
        self.assertEqual(by_id["hdc-growth"].requirements.metric_keys, ("net_revenue",))
        self.assertEqual(by_id["fpt-growth"].requirements.metric_keys, ("net_revenue",))
