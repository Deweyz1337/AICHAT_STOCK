import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from django.test import SimpleTestCase


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "audit_r3_publish_readiness.py"
CATALOG = (
    Path(__file__).resolve().parents[2]
    / "evaluation"
    / "question_catalogs"
    / "r3_db_wave1_smoke_20260909_vi.jsonl"
)
WAVE4_CATALOG = (
    Path(__file__).resolve().parents[2]
    / "evaluation"
    / "question_catalogs"
    / "r3_db_wave4_smoke_20260909_vi.jsonl"
)


def load_audit_module():
    spec = importlib.util.spec_from_file_location("r3_publish_readiness_test_module", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class R3PublishReadinessUnitTests(SimpleTestCase):
    def test_latest_review_map_uses_newest_row_in_ordered_input(self):
        module = load_audit_module()
        rows = [
            {"entity_id": "e1", "decision": "accepted", "reason_code": "new", "reviewer_id": "r2", "created_at": None},
            {"entity_id": "e1", "decision": "rejected", "reason_code": "old", "reviewer_id": "r1", "created_at": None},
        ]
        self.assertEqual(module._latest_review_map(rows, key_name="entity_id")["e1"]["reason_code"], "new")

    def test_gate_without_decision_is_not_ready_and_does_not_infer_metadata(self):
        module = load_audit_module()
        result = module._format_gate(None, is_temporal=True)
        self.assertFalse(result["decision_ready"])
        self.assertEqual(result["blockers"], ["temporal_not_reviewed"])

    def test_zero_candidate_identity_and_relation_gates_are_explicitly_not_applicable(self):
        module = load_audit_module()
        self.assertEqual(module._identity_gate([], {})["status"], "not_applicable")
        self.assertEqual(module._relation_gate([], {})["status"], "not_applicable")

    def test_company_blockers_preserve_source_and_coverage_gate_blockers(self):
        module = load_audit_module()
        blockers = module._company_blocker_codes(
            ["temporal_not_reviewed", "rights_not_reviewed"],
            ["relation_review_required"],
            ["coverage_missing"],
            ["identity_review_not_recorded"],
        )
        self.assertEqual(
            blockers,
            [
                "coverage_missing",
                "identity_review_not_recorded",
                "relation_review_required",
                "rights_not_reviewed",
                "temporal_not_reviewed",
            ],
        )

    def test_catalog_keeps_diagnostics_and_adds_canonical_controls(self):
        cases = [json.loads(line) for line in CATALOG.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(cases), 15)
        self.assertEqual([case["expected_route"] for case in cases], ["R3"] * 15)
        self.assertEqual(len({case["id"] for case in cases}), 15)
        questions = " ".join(case["question"] for case in cases)
        for ticker in ("FPT", "FRT", "ACC"):
            self.assertIn(ticker, questions)
        self.assertIn("Ngô Anh Quân", questions)
        self.assertEqual({case["as_of"] for case in cases}, {"2026-09-09"})
        self.assertEqual(
            [case["expected_outcome"] for case in cases[:4]],
            ["diagnostic_original_regression"] * 4,
        )
        self.assertEqual(
            [case["expected_answer"] for case in cases[4:]],
            [
                {"relation_count": 7},
                {"relation_count": 5},
                {"disclosed_annual_relation_count": 5, "period_end_relation_count": 4},
                {"relation_count": 3},
                {"relation_count": 2},
                {"relation_count": 5},
                {"relation_count": 3},
                {"relation_count": 7},
                {"relation_count": 2},
                {"relation_count": 5},
                {"relation_count": 4},
            ],
        )

    def test_identity_gate_reports_current_and_latest_statuses(self):
        module = load_audit_module()
        accepted = SimpleNamespace(id="entity-1", review_status="accepted", graph_eligible=True)
        candidate = SimpleNamespace(subject=accepted, object=accepted)
        result = module._identity_gate(
            [candidate],
            {"entity-1": {"decision": "accepted"}},
        )
        self.assertTrue(result["ready"])
        self.assertEqual(result["current_review_status_counts"], {"accepted": 1})
        self.assertEqual(result["latest_decision_status_counts"], {"accepted": 1})

    def test_wave4_catalog_has_ten_sources_and_eleven_source_relation_sets(self):
        cases = [json.loads(line) for line in WAVE4_CATALOG.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(cases), 10)
        self.assertEqual(len({case["id"] for case in cases}), 10)
        self.assertEqual({case["as_of"] for case in cases}, {"2026-09-09"})
        self.assertEqual({case["expected_route"] for case in cases}, {"R3"})
        self.assertEqual(sum(len(case["relation_sets"]) for case in cases), 11)
        self.assertEqual(
            sum(len(relation["gold_names"]) for case in cases for relation in case["relation_sets"]),
            53,
        )
        self.assertEqual(
            [
                (case["source_plan"], relation["predicate"], relation["expected_cardinality"])
                for case in cases
                for relation in case["relation_sets"]
            ],
            [
                ("DHC_2de20b06d7920d3e799470ea6fb1c6b5a80cf8b709ce4715335f5818ded8cfe9.json", "HAS_BOARD_MEMBER", 5),
                ("DHC_2de20b06d7920d3e799470ea6fb1c6b5a80cf8b709ce4715335f5818ded8cfe9.json", "HAS_EXECUTIVE", 3),
                ("EIB_577e9a032809834e813bf199e2bc64132c9a9945731ab6cd221c595006e3c3f0.json", "HAS_BOARD_MEMBER", 5),
                ("EVE_aa5f08a4be4a70d63d21108f75633889d836fa31b34c036858883b541c6a8f77.json", "HAS_EXECUTIVE", 3),
                ("MHC_de9bd6194b04f838656ead6cab1f15e0523e18607419968bcf202df75dd84379.json", "HAS_BOARD_MEMBER", 3),
                ("TBC_fcb92d4da9aff7c5de43fd988eb4195461155eb5f63056449cc3c6ae65c3148a.json", "HAS_EXECUTIVE", 4),
                ("TMS_61a9397f154e4a3809fd9d8e93e33701dfab99d02d672ad6f7d547e6b471acd1.json", "HAS_BOARD_MEMBER", 7),
                ("TMT_946b4973dac7c8f365fde3a84b2fe7c1e2147276e466e6b8d8b84039ab7b88ba.json", "HAS_BOARD_MEMBER", 7),
                ("TMT_afffdd4c062dcd856e37c6ff8f26dcdf63acad12c4c05e3e5b9e1b5d24517072.json", "HAS_BOARD_MEMBER", 7),
                ("TBC_f05ab3b54fd22c8bec6c23367fac66f997f2429f17db74e519d6b8511e6af48d.json", "HAS_EXECUTIVE", 4),
                ("TDW_b58373f32dc9b100b443e662d5f47dab1f4abf4994bd77039a516405ba1fb0db.json", "HAS_EXECUTIVE", 5),
            ],
        )
        self.assertEqual(
            {
                relation["source_chunk_id"]
                for case in cases
                for relation in case["relation_sets"]
            },
            {
                "7b17f250463c8818c31a121728be019414e72c65363a144944330cc6b54b02fd",
                "8ce955181f0e4a9592e421d11b7bf9525bb6e644829c4ef0c616ad0b0bf3b9bc",
                "2945cf5b8ff914ef1feee240cfbb5b4a17f119d4a2a2f88443692fa9bad7032f",
                "1aa713655e856e3ff3ddaed4de8f91ab487863e7603b2a571433262da8a2712d",
                "aade97b23d87b49c3636c590e965434d98565161eea382e5f66bf1641a93e72a",
                "7aa66aaf2b3f079a8e4182ec0a7f6b80a78a84cbe760d86e2ad934fa0de1ef63",
                "40a997884826d306ed15cd2d86c47c006b9c66bb58cc57dc668741120943bfbe",
                "6926cae6156cd029e6799e590c24521c49c53e062a624d8e6fc44c93d2ecdc54",
                "53505ec1ec09a716379c9f794aae1a42e3fa74618b5fc1b4e0fb65a9cfd9832f",
                "7c5c0b0f66a4dbcbe966f2121be17a5ebd43cfe252b309760320e51c0b051054",
            },
        )
