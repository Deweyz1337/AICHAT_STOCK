from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate blind R2 reviewer assignments and leakage controls.")
    parser.add_argument("--assignment-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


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


def main() -> int:
    args = parse_args()
    root = args.assignment_dir.resolve()
    failures: list[str] = []
    role_rows: dict[str, dict[str, dict]] = {}

    for role in ("reviewer_a", "reviewer_b"):
        rows = {}
        paths = sorted((root / role).glob("batch-*_assignment.json"))
        if len(paths) != 10:
            failures.append(f"packet_count:{role}:{len(paths)}")
        for path in paths:
            packet = json.loads(path.read_text(encoding="utf-8"))
            if packet.get("assignment_role") != role:
                failures.append(f"role_mismatch:{path.name}")
            if packet.get("reviewer_id") is not None:
                failures.append(f"reviewer_identity_preassigned:{role}:{path.name}")
            # Inspect the review payload only. Policy metadata is allowed to
            # state that a field is hidden without leaking the field value.
            serialized = json.dumps(packet.get("judgments", []), ensure_ascii=False)
            for forbidden in ("benchmark_split", "ai_draft", "proposed_query", "proposed_decision"):
                if forbidden in serialized:
                    failures.append(f"leakage:{role}:{path.name}:{forbidden}")
            for row in packet.get("judgments", []):
                query_id = row["query_id"]
                if query_id in rows:
                    failures.append(f"duplicate_query:{role}:{query_id}")
                expected_hash = canonical_hash(immutable_payload(row))
                if row.get("immutable_payload_sha256") != expected_hash:
                    failures.append(f"immutable_hash:{role}:{query_id}")
                if row.get("review", {}).get("decision") != "pending":
                    failures.append(f"review_not_pending:{role}:{query_id}")
                rows[query_id] = row
        role_rows[role] = rows

    a = role_rows["reviewer_a"]
    b = role_rows["reviewer_b"]
    if set(a) != set(b):
        failures.append("reviewer_query_population_mismatch")
    for query_id in set(a) & set(b):
        if a[query_id]["immutable_payload_sha256"] != b[query_id]["immutable_payload_sha256"]:
            failures.append(f"reviewer_payload_mismatch:{query_id}")

    plan = json.loads((root / "blind_review_plan.json").read_text(encoding="utf-8"))
    if plan.get("acceptance_promoted") is not False:
        failures.append("acceptance_promoted")
    if not plan.get("assignments_are_identical"):
        failures.append("plan_assignments_not_identical")

    result = {
        "schema": "ai-knowledge-blind-retrieval-review-validation/v1",
        "summary": {
            "reviewer_count": 2,
            "candidate_count_per_reviewer": len(a),
            "failure_count": len(failures),
            "artifact_gate_passed": not failures,
            "acceptance_promoted": False,
        },
        "failures": failures,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
