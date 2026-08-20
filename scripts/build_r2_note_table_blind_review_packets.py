from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


MUTABLE_FIELDS = frozenset({"review"})


def _canonical_hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _assignment(case: dict) -> dict:
    immutable = {key: value for key, value in case.items() if key not in MUTABLE_FIELDS}
    return {
        **immutable,
        "immutable_payload_sha256": _canonical_hash(immutable),
        "review": case["review"],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--review-packet", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--batch-size", default=50, type=int)
    args = parser.parse_args()
    if args.batch_size < 1:
        raise SystemExit("--batch-size must be positive")
    source = json.loads(args.review_packet.read_text(encoding="utf-8"))
    if source.get("schema") != "ai-knowledge-note-table-human-review/v1":
        raise SystemExit("unsupported review packet schema")
    if source.get("status") != "awaiting_independent_human_review":
        raise SystemExit("review packet is not awaiting independent review")
    cases = source["cases"]
    if any(any(value is not None and value != "" for value in case["review"].values()) for case in cases):
        raise SystemExit("source review fields must be blank")

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).isoformat()
    file_records = []
    for role in ("reviewer_a", "reviewer_b"):
        role_dir = output_dir / role
        role_dir.mkdir(parents=True, exist_ok=True)
        ordered = sorted(
            cases,
            key=lambda case: hashlib.sha256(
                f"{role}:{case['case_id']}".encode("utf-8")
            ).hexdigest(),
        )
        for offset in range(0, len(ordered), args.batch_size):
            batch_number = offset // args.batch_size + 1
            batch_cases = [_assignment(case) for case in ordered[offset : offset + args.batch_size]]
            payload = {
                "schema": "ai-knowledge-note-table-blind-review-assignment/v1",
                "generated_at": generated_at,
                "role": role,
                "batch_number": batch_number,
                "blind": True,
                "promotion_eligible": False,
                "allowed_mutation": ["review"],
                "cases": batch_cases,
            }
            path = role_dir / f"batch_{batch_number:02d}.json"
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            file_records.append(
                {
                    "role": role,
                    "batch_number": batch_number,
                    "path": str(path.relative_to(output_dir)),
                    "case_count": len(batch_cases),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            )
    guide = """# Independent review guide — R2 financial note tables

Each role must be completed by a different reviewer without viewing the other
role's files. Review source context and raw Markdown only.

For every case, fill:

- `boundary_correct`: table starts/ends at the correct source rows;
- `note_context_correct`: note number/title belongs to the table;
- `unit_correct`: extracted unit and provenance match source; `unknown` is valid
  when source does not declare a table-level unit;
- `grouping_correct`: continuation grouping is correct;
- `row_labels_correct`: extracted row labels preserve source meaning;
- `decision`: `accept`, `reject`, or `adjudication_required`;
- `reviewer`, `reviewed_at`, and optional `notes`.

Do not edit any field outside `review`. Do not resolve uncertainty by assuming
VND, million VND, period, sign, or accounting meaning. The evaluator must
recompute every immutable hash before comparisons or promotion.
"""
    (output_dir / "REVIEWER_GUIDE.md").write_text(guide, encoding="utf-8")
    manifest = {
        "schema": "ai-knowledge-note-table-review-handoff/v1",
        "generated_at": generated_at,
        "source_packet": str(args.review_packet.resolve()),
        "source_packet_sha256": hashlib.sha256(args.review_packet.read_bytes()).hexdigest(),
        "reviewer_roles": ["reviewer_a", "reviewer_b"],
        "case_count_per_reviewer": len(cases),
        "independent_review_required": True,
        "adjudication_required_for_disagreement": True,
        "promotion_eligible": False,
        "files": file_records,
    }
    manifest_path = output_dir / "handoff_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "cases_per_reviewer": len(cases),
                "assignment_files": len(file_records),
                "manifest": str(manifest_path),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
