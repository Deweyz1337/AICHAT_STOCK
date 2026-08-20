from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a non-promotable benchmark preview from simulated reviews.")
    parser.add_argument("--assignment-dir", required=True, type=Path)
    parser.add_argument("--review-plan", required=True, type=Path)
    parser.add_argument("--adjudication", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def load_role(root: Path, role: str) -> dict[str, dict]:
    rows = {}
    for path in sorted((root / role).glob("batch-*_assignment.json")):
        packet = json.loads(path.read_text(encoding="utf-8"))
        for row in packet["judgments"]:
            rows[row["query_id"]] = row
    return rows


def outcome(row: dict) -> tuple[str, str | None]:
    decision = row["review"]["decision"]
    if decision == "rewrite":
        return decision, row["review"]["reviewed_query"]
    if decision == "accept":
        return decision, row["candidate_query"]
    return decision, None


def main() -> int:
    args = parse_args()
    root = args.assignment_dir.resolve()
    role_a = load_role(root, "reviewer_a")
    role_b = load_role(root, "reviewer_b")
    plan = json.loads(args.review_plan.resolve().read_text(encoding="utf-8"))
    adjudication = json.loads(args.adjudication.resolve().read_text(encoding="utf-8"))
    adjudicated = {row["query_id"]: row["adjudication"] for row in adjudication["adjudications"]}
    holdout = set(plan["split_policy"]["holdout_tickers"])

    rows = []
    counts: Counter[str] = Counter()
    seen_queries = set()
    for query_id in sorted(role_a):
        a_decision, a_query = outcome(role_a[query_id])
        b_decision, b_query = outcome(role_b[query_id])
        if (a_decision, (a_query or "").casefold()) == (b_decision, (b_query or "").casefold()):
            final_decision, final_query, resolution = a_decision, a_query, "reviewer_agreement"
        else:
            resolved = adjudicated.get(query_id)
            if not resolved:
                raise ValueError(f"Missing adjudication: {query_id}")
            final_decision = resolved["final_decision"]
            final_query = resolved.get("final_query")
            resolution = "simulated_adjudication"

        ticker = role_a[query_id]["filters"]["ticker"]
        split = "holdout" if ticker in holdout else "development"
        counts[f"decision:{final_decision}"] += 1
        counts[f"split:{split}:all"] += 1
        if final_decision not in {"accept", "rewrite"}:
            continue
        query_key = " ".join((final_query or "").casefold().split())
        if not final_query or query_key in seen_queries:
            raise ValueError(f"Missing or duplicate final query: {query_id}")
        seen_queries.add(query_key)
        counts[f"split:{split}:eligible"] += 1
        source = role_a[query_id]
        rows.append(
            {
                "query_id": query_id,
                "query": final_query,
                "benchmark_split": split,
                "filters": source["filters"],
                "relevant_document_version_id": source["evidence"]["relevant_document_version_id"],
                "relevant_pages": source["evidence"]["relevant_pages"],
                "source_pdf_sha256": source["evidence"]["source_pdf_sha256"],
                "page_content_sha256": source["evidence"]["page_content_sha256"],
                "resolution": resolution,
                "review_provenance": "simulation_only_not_human_acceptance",
            }
        )

    payload = {
        "schema": "ai-knowledge-retrieval-benchmark-preview/v1",
        "status": "simulation_only_human_acceptance_pending",
        "acceptance_eligible": False,
        "acceptance_promoted": False,
        "holdout_hidden_from_tuning": True,
        "summary": {
            "source_candidate_count": len(role_a),
            "eligible_preview_query_count": len(rows),
            **dict(sorted(counts.items())),
        },
        "judgments": rows,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
