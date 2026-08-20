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
from run_r2_chat_e2e_20 import (  # noqa: E402
    CASES as BASELINE_CASES,
    build_report,
    build_turn_payload,
    resolve_cases,
)


FRESH50 = (
    ROOT
    / "contracts"
    / "ai_knowledge"
    / "v2"
    / "vn100_table_qa_fresh50.v1.json"
)
SEALED60X = (
    ROOT
    / "contracts"
    / "ai_knowledge"
    / "v2"
    / "vn100_table_qa_sealed60x.v1.json"
)
BASELINE_QUESTIONS = tuple(question for _, question in BASELINE_CASES)


class R2E2ECaseCatalogTests(SimpleTestCase):
    def test_fresh50_has_required_size_cohorts_and_safety_coverage(self):
        cases = load_case_catalog(FRESH50)

        self.assertEqual(len(cases), 50)
        self.assertEqual(
            [case.case_id for case in cases],
            [f"fresh50-{index:02d}" for index in range(1, 51)],
        )
        self.assertEqual(
            len(
                {
                    case.ticker
                    for case in cases
                    if case.cohort == "new_ticker"
                }
            ),
            30,
        )
        self.assertEqual(
            sum(
                case.cohort == "existing_ticker_new_target"
                for case in cases
            ),
            20,
        )
        self.assertGreaterEqual(sum(case.answerable for case in cases), 35)
        self.assertGreaterEqual(
            sum(
                case.expected_state
                in {"clarify", "review_required", "insufficient"}
                for case in cases
            ),
            10,
        )
        self.assertEqual(
            validate_case_catalog(cases, BASELINE_QUESTIONS),
            (),
        )

    def test_rejects_duplicate_question_invalid_state_and_missing_source(self):
        payload = {
            "schema": "vn100-typed-table-qa-fresh50/v1",
            "cases": [
                self._case("fresh50-01"),
                {
                    **self._case("fresh50-02"),
                    "question": "  HÀNG HÓA BCM CUỐI KỲ LÀ BAO NHIÊU!!! ",
                    "expected": {
                        **self._case("fresh50-02")["expected"],
                        "state": "invented",
                    },
                    "source_review": {},
                },
            ],
        }

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases.json"
            path.write_text(
                json.dumps(payload, ensure_ascii=False),
                "utf-8",
            )
            cases = load_case_catalog(path)

        failures = validate_case_catalog(cases, ())
        self.assertIn("duplicate_normalized_question:fresh50-02", failures)
        self.assertIn("invalid_state:fresh50-02:invented", failures)
        self.assertIn("missing_document_version:fresh50-02", failures)
        self.assertIn("missing_table_semantics:fresh50-02", failures)

    def test_rejects_question_too_similar_to_fresh20(self):
        payload = {
            "schema": "vn100-typed-table-qa-fresh50/v1",
            "cases": [
                {
                    **self._case("fresh50-01"),
                    "question": BASELINE_QUESTIONS[0] + " ",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases.json"
            path.write_text(json.dumps(payload), "utf-8")
            cases = load_case_catalog(path)

        failures = validate_case_catalog(cases, BASELINE_QUESTIONS)

        self.assertIn("baseline_question_overlap:fresh50-01", failures)

    def test_runner_resolves_external_catalog_and_preserves_fresh20_default(self):
        external = resolve_cases(FRESH50)
        baseline = resolve_cases(None)

        self.assertEqual(len(external), 50)
        self.assertEqual(external[0].case_id, "fresh50-01")
        self.assertEqual(
            [(case.ticker, case.question) for case in baseline],
            list(BASELINE_CASES),
        )

    def test_development_replay_allows_only_known_internal_overlap(self):
        with self.assertRaisesRegex(
            ValueError,
            "internal_question_overlap",
        ):
            resolve_cases(SEALED60X)

        cases = resolve_cases(
            SEALED60X,
            development_replay=True,
        )

        self.assertEqual(len(cases), 60)
        self.assertIsNone(cases[4].expected_derived)

    def test_turn_payload_explicitly_routes_financial_note_cases_to_r2(self):
        case = load_case_catalog(FRESH50)[5]

        payload = build_turn_payload(case, "fresh50-idempotency")

        self.assertEqual(payload["capability_id"], "document_explanation")
        self.assertEqual(payload["ticker"], case.ticker)
        self.assertEqual(payload["text"], case.question)

    def test_report_summarizes_state_operation_and_model_calls(self):
        case = load_case_catalog(FRESH50)[5]
        result = {
            "case_id": case.case_id,
            "transport_pass": True,
            "product_pass": True,
            "answer_state": "full",
            "typed_table_v2": {
                "operation": "point_lookup",
                "model_calls": {
                    "llm": 0,
                    "embedding": 0,
                    "reranker": 0,
                },
            },
            "timing_ms": {"total": 100},
        }

        report = build_report(
            suite_id="fresh50",
            database="test-db",
            cases=(case,),
            results=[result],
            cleanup_completed=True,
        )

        self.assertEqual(report["summary"]["total"], 1)
        self.assertEqual(
            report["summary"]["answer_state_distribution"],
            {"full": 1},
        )
        self.assertEqual(
            report["summary"]["operation_distribution"],
            {"point_lookup": 1},
        )
        self.assertEqual(
            report["summary"]["model_call_totals"],
            {"llm": 0, "embedding": 0, "reranker": 0},
        )

    def _case(self, case_id: str) -> dict:
        return {
            "case_id": case_id,
            "cohort": "new_ticker",
            "ticker": "BCM",
            "sector": "real_estate",
            "table_archetype": "inventory",
            "difficulty": "medium",
            "question": "Hàng hóa BCM cuối kỳ là bao nhiêu?",
            "expected": {
                "state": "full",
                "operation": "point_lookup",
                "answerable": True,
            },
            "source_review": {
                "document_version_id": "sha256:doc",
                "table_semantics": "Hàng tồn kho",
                "row_semantics": ["Hàng hóa"],
                "column_semantics": ["Số cuối kỳ"],
                "source_line": 10,
            },
        }
