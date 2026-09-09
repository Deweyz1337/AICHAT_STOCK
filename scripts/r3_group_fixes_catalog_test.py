"""DB-free source-bound smoke-catalog checks for the three approved groups."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
CATALOG = REPO_ROOT / "evaluation/question_catalogs/r3_group_fixes_smoke_20260909_vi.jsonl"
PLAN_DIR = REPO_ROOT / "output/ai_chat_eval/r3_source_review_proposals/ALL401_source_local_context_final_20260909/drafts"
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import run_r3_live_catalog as live_catalog


class R3GroupFixCatalogTests(unittest.TestCase):
    def test_catalog_has_exactly_three_source_bound_cases(self):
        rows = [json.loads(line) for line in CATALOG.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(rows), 3)
        self.assertEqual({row["id"] for row in rows}, {
            "R3-GROUP-FIXES-001",
            "R3-GROUP-FIXES-002",
            "R3-GROUP-FIXES-003",
        })
        self.assertTrue(all(row["known_as_of"] == "2026-09-09" for row in rows))
        self.assertTrue(all(row["as_of"] == "2026-09-09" for row in rows))

    def test_runner_sends_catalog_as_of_as_knowledge_horizon(self):
        rows = [json.loads(line) for line in CATALOG.read_text(encoding="utf-8").splitlines() if line.strip()]
        case = next(row for row in rows if row["id"] == "R3-GROUP-FIXES-002")
        client = _FakeLiveClient()
        live_catalog.run_turn(client, case, conversation_id=None, default_known_as_of="1900-01-01")
        post = next(call for call in client.calls if call[0] == "POST")
        self.assertEqual(post[2]["known_as_of"], case["as_of"])
        self.assertEqual(case["question"], "Công ty con TNEX của MSB tại ngày 31/12/2024 có tỷ lệ sở hữu bao nhiêu?")

    def test_catalog_names_counts_and_source_chunks_match_plans(self):
        rows = [json.loads(line) for line in CATALOG.read_text(encoding="utf-8").splitlines() if line.strip()]
        expected_tickers = {"HRC", "MSB", "VPD"}
        actual_tickers = set()
        for row in rows:
            plan_path = PLAN_DIR / row["source_plan"]
            self.assertTrue(plan_path.is_file(), plan_path)
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            ticker = plan["plan_id"].split("-")[4]
            actual_tickers.add(ticker)
            self.assertEqual(plan["schema"], "ai-knowledge-graph-review-plan/v1")
            self.assertEqual(len(row["relation_sets"]), 1)
            expected = row["relation_sets"][0]
            matching = [
                relation
                for source in plan["sources"]
                for relation in source["relation_sets"]
                if relation["predicate"] == expected["predicate"]
                and relation["reporting_period_end"] == expected["reporting_period_end"]
            ]
            self.assertEqual(len(matching), 1)
            relation = matching[0]
            self.assertEqual(relation["expected_cardinality"], expected["expected_cardinality"])
            self.assertEqual(relation["chunk_id"], expected["source_chunk_id"])
            names = self._names_from_reason(relation["relation_reason"])
            self.assertEqual(names, set(expected["gold_names"]))
            self.assertEqual(len(names), expected["expected_cardinality"])
            self.assertIn(expected["source_chunk_id"], relation["completeness_reason"])
        self.assertEqual(actual_tickers, expected_tickers)

    @staticmethod
    def _names_from_reason(reason: str) -> set[str]:
        match = re.search(r"names=(.*?); each candidate", reason)
        if not match:
            return set()
        return {name.strip() for name in match.group(1).split(", ") if name.strip()}


class _FakeLiveClient:
    def __init__(self):
        self.calls = []

    def csrf_header(self):
        return {}

    def request(self, method, path, payload=None, headers=None):
        self.calls.append((method, path, payload, headers))
        if method == "POST":
            return {"json": {"turn_id": "fake-turn"}}
        if path.endswith("/events"):
            return {"status_code": 200}
        return {
            "json": {
                "answer": {
                    "state": "full",
                    "text": "ok",
                    "routing": {
                        "attempted_routes": ["R3"],
                        "coverage_qualified_routes": ["R3"],
                        "answering_routes": ["R3"],
                    },
                },
                "capability_id": "relationship_graph",
                "evidence": [{"id": "fake-evidence"}],
                "status": "completed",
            }
        }


if __name__ == "__main__":
    unittest.main()
