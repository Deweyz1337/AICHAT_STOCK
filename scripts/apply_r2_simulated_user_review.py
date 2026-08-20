from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply a clearly identified simulated product-user review to one blind reviewer role."
    )
    parser.add_argument("--draft-dir", required=True, type=Path)
    parser.add_argument("--assignment-dir", required=True, type=Path)
    parser.add_argument("--role", choices=["reviewer_a", "reviewer_b"], required=True)
    parser.add_argument("--reviewer-id", required=True)
    parser.add_argument("--provenance-output", required=True, type=Path)
    return parser.parse_args()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    args = parse_args()
    if not args.reviewer_id.startswith("simulated_"):
        raise ValueError("Simulated reviewer_id must start with 'simulated_'")

    draft_rows = {}
    draft_files = sorted(args.draft_dir.resolve().glob("batch-*_retrieval_judgment_review.json"))
    for path in draft_files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for row in payload["judgments"]:
            draft_rows[row["query_id"]] = row["ai_draft"]

    role_dir = args.assignment_dir.resolve() / args.role
    packet_paths = sorted(role_dir.glob("batch-*_assignment.json"))
    if len(packet_paths) != 10:
        raise ValueError(f"Expected 10 assignment packets, found {len(packet_paths)}")

    counts: Counter[str] = Counter()
    changed_files = []
    for path in packet_paths:
        packet = json.loads(path.read_text(encoding="utf-8"))
        if packet.get("reviewer_id") not in {None, args.reviewer_id}:
            raise ValueError(f"Packet already belongs to another reviewer: {path.name}")
        for row in packet["judgments"]:
            review = row["review"]
            if review.get("decision") not in {"pending", None}:
                raise ValueError(f"Review already completed: {row['query_id']}")
            draft = draft_rows.get(row["query_id"])
            if draft is None:
                raise ValueError(f"Missing source-backed draft: {row['query_id']}")
            proposal = draft["proposed_decision"]
            if proposal == "propose_rewrite":
                review.update(
                    decision="rewrite",
                    reviewed_query=draft["proposed_query"],
                    relevant_pages_confirmed=True,
                    reason_codes=["simulated_user_source_page_review", *draft.get("reason_codes", [])],
                    notes="AI-assisted product-user simulation; requires independent human confirmation.",
                )
                counts["rewrite"] += 1
            elif proposal == "propose_reject":
                review.update(
                    decision="reject",
                    reviewed_query=None,
                    relevant_pages_confirmed=None,
                    reason_codes=["simulated_user_source_page_review", *draft.get("reason_codes", [])],
                    notes="AI-assisted product-user simulation; requires independent human confirmation.",
                )
                counts["reject"] += 1
            else:
                raise ValueError(f"Unsupported proposal: {row['query_id']}:{proposal}")
        packet["reviewer_id"] = args.reviewer_id
        packet["status"] = "simulated_user_review_complete"
        packet["review_provenance"] = {
            "kind": "simulated_user_ai_assisted",
            "counts_as_independent_human_review": False,
            "acceptance_eligible": False,
        }
        path.write_text(json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        changed_files.append({"file": str(path), "sha256": file_sha256(path)})

    provenance = {
        "schema": "ai-knowledge-simulated-user-review-provenance/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reviewer_id": args.reviewer_id,
        "role": args.role,
        "method": "source_page_deterministic_curation_reviewed_as_product_user_proxy",
        "counts_as_independent_human_review": False,
        "acceptance_eligible": False,
        "acceptance_promoted": False,
        "candidate_count": sum(counts.values()),
        "decision_counts": dict(sorted(counts.items())),
        "draft_files": [{"file": str(path), "sha256": file_sha256(path)} for path in draft_files],
        "reviewed_files": changed_files,
    }
    args.provenance_output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.provenance_output.resolve().write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"candidate_count": sum(counts.values()), **dict(sorted(counts.items()))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
