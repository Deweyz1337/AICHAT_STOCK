from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from r2_chat_e2e_case_catalog import (  # noqa: E402
    load_case_catalog,
    validate_case_catalog,
)
from run_r2_chat_e2e_20 import CASES as FRESH20_CASES  # noqa: E402


FRESH50 = (
    ROOT
    / "contracts"
    / "ai_knowledge"
    / "v2"
    / "vn100_table_qa_fresh50.v1.json"
)
POSTFIX20 = (
    ROOT
    / "contracts"
    / "ai_knowledge"
    / "v2"
    / "vn100_table_qa_postfix_fresh.v1.json"
)
FRESH60 = (
    ROOT
    / "contracts"
    / "ai_knowledge"
    / "v2"
    / "vn100_table_qa_fresh60_sector_holdout.v1.json"
)


class Fresh60E2ECatalogTests(SimpleTestCase):
    def test_has_exact_sector_state_and_operation_quotas(self):
        cases = load_case_catalog(FRESH60)

        self.assertEqual(len(cases), 60)
        self.assertEqual(
            [case.case_id for case in cases],
            [f"fresh60-{index:02d}" for index in range(1, 61)],
        )
        self.assertEqual(
            Counter(case.sector for case in cases),
            Counter({"bank": 30, "real_estate": 20, "securities": 10}),
        )
        self.assertEqual(sum(case.answerable for case in cases), 48)
        self.assertEqual(sum(not case.answerable for case in cases), 12)
        self.assertEqual(
            Counter(case.expected_operation for case in cases),
            Counter(
                {
                    "point_lookup": 27,
                    "matrix_lookup": 11,
                    "comparison": 11,
                    "aggregation": 5,
                    "table_summary": 6,
                }
            ),
        )

    def test_is_source_complete_and_independent_from_prior_suites(self):
        cases = load_case_catalog(FRESH60)
        fresh50 = load_case_catalog(FRESH50)
        postfix20 = load_case_catalog(POSTFIX20)
        prior_cases = fresh50 + postfix20
        prior_questions = (
            tuple(question for _, question in FRESH20_CASES)
            + tuple(case.question for case in prior_cases)
        )

        failures = validate_case_catalog(
            cases,
            prior_questions,
            baseline_cases=prior_cases,
        )

        self.assertEqual(failures, ())
        self.assertTrue(
            all(
                case.expected_cells or not case.answerable
                for case in cases
            )
        )
        self.assertTrue(
            all(
                cell.source_lines
                for case in cases
                for cell in case.expected_cells
            )
        )

    def test_has_exact_sector_safety_distribution(self):
        cases = load_case_catalog(FRESH60)
        safety = Counter(
            case.sector for case in cases if not case.answerable
        )

        self.assertEqual(
            safety,
            Counter({"bank": 6, "real_estate": 4, "securities": 2}),
        )
