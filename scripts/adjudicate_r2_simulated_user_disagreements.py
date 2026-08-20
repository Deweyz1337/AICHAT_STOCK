from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


STRUCTURE_TERMS = ("cấu trúc tập đoàn", "cấu trúc doanh nghiệp", "cấu trúc công ty")
GENERIC_PROFILE_TERMS = ("ngành nghề kinh doanh", "lĩnh vực kinh doanh")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Simulate product-owner adjudication without promoting acceptance.")
    parser.add_argument("--review-status", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--adjudicator-id", required=True)
    return parser.parse_args()


def rewrite_outcome(disagreement: dict) -> tuple[str | None, str | None]:
    for role in ("reviewer_a_outcome", "reviewer_b_outcome"):
        decision, query, _pages = disagreement[role]
        if decision == "rewrite":
            return query, role
    return None, None


def decide(disagreement: dict) -> tuple[str, str | None, list[str]]:
    query, source_role = rewrite_outcome(disagreement)
    value = (query or "").casefold()
    if any(term in value for term in STRUCTURE_TERMS):
        return "rewrite", query, ["entity_structure_has_investor_value", f"selected_{source_role}"]
    if any(term in value for term in GENERIC_PROFILE_TERMS):
        return "reject", None, ["generic_company_profile_low_benchmark_value"]
    if value.startswith(("kết quả kinh doanh", "dòng tiền")):
        return "reject", None, ["statement_candidate_conflicted_with_source_or_duplicate_filter"]
    return "reject", None, ["conservative_adjudication_insufficient_specificity"]


def main() -> int:
    args = parse_args()
    if not args.adjudicator_id.startswith("simulated_"):
        raise ValueError("Simulated adjudicator_id must start with 'simulated_'")
    source = json.loads(args.review_status.resolve().read_text(encoding="utf-8"))
    if source.get("status") != "adjudication_required":
        raise ValueError("Review status is not ready for adjudication")

    rows = []
    counts: Counter[str] = Counter()
    for disagreement in source.get("disagreements", []):
        decision, query, reasons = decide(disagreement)
        counts[decision] += 1
        rows.append(
            {
                "query_id": disagreement["query_id"],
                "reviewer_a_outcome": disagreement["reviewer_a_outcome"],
                "reviewer_b_outcome": disagreement["reviewer_b_outcome"],
                "adjudication": {
                    "status": "simulated_complete",
                    "adjudicator_id": args.adjudicator_id,
                    "final_decision": decision,
                    "final_query": query,
                    "reason_codes": reasons,
                    "counts_as_independent_human_adjudication": False,
                    "acceptance_eligible": False,
                },
            }
        )

    payload = {
        "schema": "ai-knowledge-simulated-retrieval-adjudication/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "simulation_complete_human_adjudication_pending",
        "adjudicator_id": args.adjudicator_id,
        "counts_as_independent_human_adjudication": False,
        "acceptance_eligible": False,
        "acceptance_promoted": False,
        "summary": {
            "disagreement_count": len(rows),
            "final_decision_counts": dict(sorted(counts.items())),
        },
        "adjudications": rows,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
