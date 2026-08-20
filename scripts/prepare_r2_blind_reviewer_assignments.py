from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create two blind, independent reviewer assignments from validated R2 AI drafts."
    )
    parser.add_argument("--draft-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    return parser.parse_args()


def canonical_hash(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def blind_row(row: dict) -> dict:
    draft = row["ai_draft"]
    evidence = {
        "source_output_file": row["source_output_file"],
        "source_pdf_sha256": row["source_pdf_sha256"],
        "page_content_sha256": draft["page_content_sha256"],
        "relevant_document_version_id": row["relevant_document_version_id"],
        "relevant_pages": row["relevant_pages"],
        "evidence_headings": draft.get("evidence_headings", []),
        "evidence_table_labels": draft.get("evidence_table_labels", []),
    }
    immutable = {
        "query_id": row["query_id"],
        "candidate_query": row["query"],
        "filters": row["filters"],
        "evidence": evidence,
    }
    return {
        **immutable,
        "immutable_payload_sha256": canonical_hash(immutable),
        "review": {
            "decision": "pending",
            "reviewed_query": None,
            "relevant_pages_confirmed": None,
            "reason_codes": [],
            "notes": None,
        },
    }


def main() -> int:
    args = parse_args()
    draft_dir = args.draft_dir.resolve()
    packet_paths = sorted(draft_dir.glob("batch-*_retrieval_judgment_review.json"))
    if not packet_paths:
        raise ValueError("No AI draft packets found")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).isoformat()
    role_counts = {}
    assignment_hashes = {}

    for role in ("reviewer_a", "reviewer_b"):
        role_dir = args.output_dir / role
        role_dir.mkdir(parents=True, exist_ok=True)
        role_rows = []
        for path in packet_paths:
            payload = json.loads(path.read_text(encoding="utf-8"))
            rows = [blind_row(row) for row in payload["judgments"]]
            role_rows.extend(rows)
            output = {
                "schema": "ai-knowledge-blind-retrieval-review-assignment/v1",
                "generated_at": generated_at,
                "assignment_role": role,
                "reviewer_id": None,
                "batch_id": payload["batch_id"],
                "corpus_id": payload["corpus_id"],
                "status": "independent_review_pending",
                "instructions": {
                    "independent_review": True,
                    "do_not_coordinate_with_other_reviewer": True,
                    "benchmark_split_hidden": True,
                    "ai_proposal_hidden": True,
                    "allowed_decisions": ["accept", "rewrite", "reject"],
                    "confirm_relevant_pages_for_accept_or_rewrite": True,
                },
                "judgments": rows,
            }
            (role_dir / f"{payload['batch_id']}_assignment.json").write_text(
                json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        role_counts[role] = len(role_rows)
        assignment_hashes[role] = canonical_hash(
            [{"query_id": row["query_id"], "hash": row["immutable_payload_sha256"]} for row in role_rows]
        )

    manifest = {
        "schema": "ai-knowledge-blind-retrieval-review-plan/v1",
        "generated_at": generated_at,
        "status": "independent_review_pending",
        "acceptance_promoted": False,
        "reviewer_roles": ["reviewer_a", "reviewer_b"],
        "assignment_counts": role_counts,
        "assignment_immutable_hashes": assignment_hashes,
        "assignments_are_identical": assignment_hashes["reviewer_a"] == assignment_hashes["reviewer_b"],
        "adjudication_policy": {
            "compare_only_after_both_reviews_complete": True,
            "disagreements_require_independent_adjudicator": True,
            "holdout_remains_hidden_until_benchmark_freeze": True,
        },
    }
    (args.output_dir / "blind_review_plan.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
