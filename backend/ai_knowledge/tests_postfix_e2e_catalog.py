from pathlib import Path

from django.test import SimpleTestCase

from ai_knowledge.tests_e2e_case_catalog import (
    BASELINE_QUESTIONS,
    FRESH50,
    ROOT,
)

from r2_chat_e2e_case_catalog import (
    load_case_catalog,
    validate_case_catalog,
)


POSTFIX = (
    ROOT
    / "contracts"
    / "ai_knowledge"
    / "v2"
    / "vn100_table_qa_postfix_fresh.v1.json"
)


class R2PostfixE2ECatalogTests(SimpleTestCase):
    def test_postfix_catalog_is_source_complete_and_unseen(self):
        cases = load_case_catalog(POSTFIX)
        fresh50 = load_case_catalog(FRESH50)
        prior_questions = BASELINE_QUESTIONS + tuple(
            case.question for case in fresh50
        )

        self.assertEqual(len(cases), 20)
        self.assertEqual(
            [case.case_id for case in cases],
            [f"postfix-{index:02d}" for index in range(1, 21)],
        )
        self.assertGreaterEqual(len({case.ticker for case in cases}), 6)
        self.assertEqual(
            {
                case.expected_operation for case in cases
            },
            {
                "aggregation",
                "comparison",
                "matrix_lookup",
                "point_lookup",
                "table_summary",
            },
        )
        self.assertGreaterEqual(
            sum(not case.answerable for case in cases),
            2,
        )
        self.assertEqual(
            validate_case_catalog(cases, prior_questions),
            (),
        )
