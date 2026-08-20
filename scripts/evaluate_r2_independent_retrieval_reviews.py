from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


FINAL_DECISIONS = {"accept", "rewrite", "reject"}


def canonical_hash(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def immutable_payload(row: dict) -> dict:
    return {
        "query_id": row["query_id"],
        "candidate_query": row["candidate_query"],
        "filters": row["filters"],
        "evidence": row["evidence"],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate two completed blind R2 retrieval reviews without promoting acceptance."
    )
    parser.add_argument("--assignment-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def load_role(root: Path, role: str, failures: list[str]) -> tuple[dict[str, dict], set[str]]:
    rows = {}
    reviewer_ids = set()
    for path in sorted((root / role).glob("batch-*_assignment.json")):
        packet = json.loads(path.read_text(encoding="utf-8"))
        reviewer_id = packet.get("reviewer_id")
        if reviewer_id:
            reviewer_ids.add(str(reviewer_id))
        for row in packet.get("judgments", []):
            query_id = row["query_id"]
            if query_id in rows:
                failures.append(f"duplicate_query:{role}:{query_id}")
            if row.get("immutable_payload_sha256") != canonical_hash(immutable_payload(row)):
                failures.append(f"immutable_payload_changed:{role}:{query_id}")
            rows[query_id] = row
    return rows, reviewer_ids


def completed(row: dict) -> bool:
    review = row.get("review", {})
    decision = review.get("decision")
    if decision not in FINAL_DECISIONS:
        return False
    if decision == "rewrite" and not review.get("reviewed_query"):
        return False
    if decision in {"accept", "rewrite"} and review.get("relevant_pages_confirmed") is not True:
        return False
    return True


def normalized_outcome(row: dict) -> tuple:
    review = row["review"]
    decision = review["decision"]
    query = review.get("reviewed_query") if decision == "rewrite" else row["candidate_query"] if decision == "accept" else None
    return decision, " ".join((query or "").casefold().split()), tuple(row["evidence"]["relevant_pages"])


def main() -> int:
    args = parse_args()
    root = args.assignment_dir.resolve()
    failures: list[str] = []
    role_a, ids_a = load_role(root, "reviewer_a", failures)
    role_b, ids_b = load_role(root, "reviewer_b", failures)
    if len(ids_a) > 1 or len(ids_b) > 1:
        failures.append("reviewer_id_inconsistent_across_batches")
    if ids_a and ids_b and ids_a == ids_b:
        failures.append("reviewers_not_independent")
    if set(role_a) != set(role_b):
        failures.append("review_population_mismatch")

    counts = Counter()
    disagreements = []
    for query_id in sorted(set(role_a) & set(role_b)):
        a_done = completed(role_a[query_id])
        b_done = completed(role_b[query_id])
        counts["reviewer_a_complete" if a_done else "reviewer_a_pending"] += 1
        counts["reviewer_b_complete" if b_done else "reviewer_b_pending"] += 1
        if a_done and b_done:
            if normalized_outcome(role_a[query_id]) == normalized_outcome(role_b[query_id]):
                counts["agreement"] += 1
            else:
                counts["disagreement"] += 1
                disagreements.append(
                    {
                        "query_id": query_id,
                        "reviewer_a_outcome": normalized_outcome(role_a[query_id]),
                        "reviewer_b_outcome": normalized_outcome(role_b[query_id]),
                        "adjudication": {"status": "pending", "adjudicator_id": None, "final_decision": None, "final_query": None, "notes": None},
                    }
                )

    total = len(role_a)
    both_complete = counts["reviewer_a_complete"] == total and counts["reviewer_b_complete"] == total
    status = "adjudication_required" if both_complete and disagreements else "ready_for_adjudication_close" if both_complete else "awaiting_independent_reviews"
    result = {
        "schema": "ai-knowledge-independent-retrieval-review-evaluation/v1",
        "status": status,
        "acceptance_promoted": False,
        "summary": {
            "candidate_count": total,
            **dict(sorted(counts.items())),
            "failure_count": len(failures),
            "review_artifact_valid": not failures,
            "both_reviews_complete": both_complete,
        },
        "failures": failures,
        "disagreements": disagreements,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, **result["summary"]}, ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
