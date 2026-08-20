from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from draft_r2_retrieval_judgment_curation import (
    classify_page,
    fold,
    is_toc,
    material_note_subject,
    meaningful_headings,
    period_phrase,
    split_pages,
)


CONSERVATIVE_NOTE_TOPICS = (
    "bao cao bo phan",
    "tai cau truc",
    "cong ty con",
    "ben lien quan",
    "von dieu le",
    "han che dau tu",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply a conservative simulated reviewer using blind packets and source pages only."
    )
    parser.add_argument("--assignment-dir", required=True, type=Path)
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--role", choices=["reviewer_a", "reviewer_b"], required=True)
    parser.add_argument("--reviewer-id", required=True)
    parser.add_argument("--provenance-output", required=True, type=Path)
    return parser.parse_args()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def review_page(row: dict, page: str) -> tuple[str, str | None, bool | None, list[str]]:
    ticker = row["filters"]["ticker"]
    period_end = row["filters"]["period_end"]
    report_type = row["filters"]["report_type"]
    period = period_phrase(report_type, period_end)
    category = classify_page(page)

    if is_toc(page):
        return "reject", None, None, ["page_is_table_of_contents", "conservative_user_review"]
    if category == "income_statement":
        return (
            "rewrite",
            f"Kết quả kinh doanh của {ticker} trong {period} như thế nào?",
            True,
            ["source_page_supports_statement_query", "conservative_user_review"],
        )
    if category == "balance_sheet":
        return (
            "rewrite",
            f"Tình hình tài chính của {ticker} tại ngày {period_end} như thế nào?",
            True,
            ["source_page_supports_statement_query", "conservative_user_review"],
        )
    if category == "cash_flow":
        return (
            "rewrite",
            f"Dòng tiền của {ticker} trong {period} như thế nào?",
            True,
            ["source_page_supports_statement_query", "conservative_user_review"],
        )
    if category == "financial_notes":
        subject = material_note_subject(meaningful_headings(page))
        if subject and any(topic in fold(subject) for topic in CONSERVATIVE_NOTE_TOPICS):
            return (
                "rewrite",
                f"Thuyết minh về {subject.lower()} của {ticker} trong {period} có nội dung gì?",
                True,
                ["material_note_topic", "conservative_user_review"],
            )
        return "reject", None, None, ["note_topic_not_material_enough", "conservative_user_review"]
    return "reject", None, None, ["non_financial_or_unsupported_page", "conservative_user_review"]


def main() -> int:
    args = parse_args()
    if not args.reviewer_id.startswith("simulated_"):
        raise ValueError("Simulated reviewer_id must start with 'simulated_'")
    corpus_root = args.corpus_root.resolve()
    role_dir = args.assignment_dir.resolve() / args.role
    packet_paths = sorted(role_dir.glob("batch-*_assignment.json"))
    if len(packet_paths) != 10:
        raise ValueError(f"Expected 10 assignment packets, found {len(packet_paths)}")

    page_cache: dict[str, dict[int, str]] = {}
    counts: Counter[str] = Counter()
    changed_files = []
    for path in packet_paths:
        packet = json.loads(path.read_text(encoding="utf-8"))
        if packet.get("reviewer_id") not in {None, args.reviewer_id}:
            raise ValueError(f"Packet already belongs to another reviewer: {path.name}")
        for row in packet["judgments"]:
            if row["review"].get("decision") not in {"pending", None}:
                raise ValueError(f"Review already completed: {row['query_id']}")
            source_name = row["evidence"]["source_output_file"]
            source = corpus_root / source_name
            pages = page_cache.setdefault(source_name, split_pages(source.read_text(encoding="utf-8")))
            page_number = row["evidence"]["relevant_pages"][0]
            page = pages.get(page_number)
            if page is None:
                raise ValueError(f"Source page missing: {row['query_id']}")
            if hashlib.sha256(page.encode("utf-8")).hexdigest() != row["evidence"]["page_content_sha256"]:
                raise ValueError(f"Source page hash mismatch: {row['query_id']}")
            decision, reviewed_query, confirmed, reasons = review_page(row, page)
            row["review"].update(
                decision=decision,
                reviewed_query=reviewed_query,
                relevant_pages_confirmed=confirmed,
                reason_codes=reasons,
                notes="Conservative simulated product-user review; not independent human evidence.",
            )
            counts[decision] += 1
        packet["reviewer_id"] = args.reviewer_id
        packet["status"] = "simulated_conservative_review_complete"
        packet["review_provenance"] = {
            "kind": "simulated_conservative_user_source_only",
            "read_ai_proposal": False,
            "counts_as_independent_human_review": False,
            "acceptance_eligible": False,
        }
        path.write_text(json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        changed_files.append({"file": str(path), "sha256": sha256(path)})

    provenance = {
        "schema": "ai-knowledge-simulated-conservative-review-provenance/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reviewer_id": args.reviewer_id,
        "role": args.role,
        "method": "blind_packet_plus_source_page_conservative_materiality_policy",
        "read_ai_proposal": False,
        "counts_as_independent_human_review": False,
        "acceptance_eligible": False,
        "acceptance_promoted": False,
        "candidate_count": sum(counts.values()),
        "decision_counts": dict(sorted(counts.items())),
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
