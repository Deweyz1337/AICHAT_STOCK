from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a hash-pinned handoff manifest for R2 blind review packets.")
    parser.add_argument("--assignment-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    args = parse_args()
    root = args.assignment_dir.resolve()
    files = []
    for role in ("reviewer_a", "reviewer_b"):
        for path in sorted((root / role).glob("batch-*_assignment.json")):
            files.append(
                {
                    "role": role,
                    "file": str(path.relative_to(root)),
                    "sha256": sha256(path),
                    "bytes": path.stat().st_size,
                }
            )
    payload = {
        "schema": "ai-knowledge-r2-review-handoff-manifest/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "review_handoff_pending",
        "acceptance_promoted": False,
        "reviewer_packet_count": len(files),
        "candidate_count_per_reviewer": 582,
        "files": files,
        "allowed_mutations": [
            "reviewer_id",
            "review.decision",
            "review.reviewed_query",
            "review.relevant_pages_confirmed",
            "review.reason_codes",
            "review.notes",
        ],
        "immutable_fields": [
            "query_id",
            "candidate_query",
            "filters",
            "evidence",
            "immutable_payload_sha256",
        ],
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"reviewer_packet_count": len(files), "candidate_count_per_reviewer": 582}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
