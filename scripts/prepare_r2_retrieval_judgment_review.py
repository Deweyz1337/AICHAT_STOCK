from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


GENERIC_HEADINGS = {
    "bao cao tai chinh",
    "ban thuyet minh bao cao tai chinh",
    "chi tieu",
    "noi dung",
    "thong tin chung",
    "thuyet minh",
    "thuyet minh bao cao tai chinh",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prepare fail-closed review packets from full-corpus R2 retrieval candidates."
    )
    parser.add_argument("--candidate-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--holdout-ticker-count", type=int, default=20)
    return parser.parse_args()


def fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    ascii_text = "".join(char for char in normalized if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_text).split())


def heading_from_query(query: str) -> str:
    return query.split(":", 1)[1].strip() if ":" in query else query.strip()


def heading_kind(heading: str) -> str:
    value = fold(re.sub(r"\([^)]*(?:tiep theo|continued)[^)]*\)", "", heading, flags=re.I))
    if value in GENERIC_HEADINGS:
        return "generic"
    if "ket qua hoat dong" in value or "ket qua kinh doanh" in value:
        return "income_statement"
    if "tinh hinh tai chinh" in value or "bang can doi" in value:
        return "balance_sheet"
    if "luu chuyen tien" in value or "dong tien" in value:
        return "cash_flow"
    if "thuyet minh" in value:
        return "financial_notes_title"
    return "specific_heading"


def suggested_query(ticker: str, period_end: str, heading: str, kind: str) -> str | None:
    if kind == "income_statement":
        return f"Kết quả kinh doanh của {ticker} trong kỳ kết thúc ngày {period_end} như thế nào?"
    if kind == "balance_sheet":
        return f"Tình hình tài chính của {ticker} tại ngày {period_end} như thế nào?"
    if kind == "cash_flow":
        return f"Dòng tiền của {ticker} trong kỳ kết thúc ngày {period_end} như thế nào?"
    if kind == "specific_heading":
        return f"{heading.rstrip('.?')} của {ticker} tại kỳ {period_end} có nội dung gì?"
    return None


def ticker_split(tickers: set[str], holdout_count: int) -> tuple[set[str], set[str]]:
    if holdout_count < 1 or holdout_count >= len(tickers):
        raise ValueError("holdout-ticker-count must be between 1 and ticker_count - 1")
    ordered = sorted(tickers, key=lambda ticker: (hashlib.sha256(ticker.encode("ascii")).hexdigest(), ticker))
    holdout = set(ordered[:holdout_count])
    return set(tickers) - holdout, holdout


def main() -> int:
    args = parse_args()
    candidate_paths = sorted(args.candidate_dir.resolve().glob("batch-*_retrieval_judgment_candidates.json"))
    if not candidate_paths:
        raise ValueError("No batch retrieval candidate files found")

    payloads = [json.loads(path.read_text(encoding="utf-8")) for path in candidate_paths]
    corpus_ids = {payload["corpus_id"] for payload in payloads}
    if len(corpus_ids) != 1:
        raise ValueError("Candidate files do not share one corpus_id")
    all_rows = [row for payload in payloads for row in payload.get("judgments", [])]
    query_ids = [row["query_id"] for row in all_rows]
    if len(query_ids) != len(set(query_ids)):
        raise ValueError("Duplicate query_id found")
    if any(row.get("review_status") != "candidate_review_required" for row in all_rows):
        raise ValueError("Input contains a non-candidate review state")

    tickers = {row["filters"]["ticker"] for row in all_rows}
    development, holdout = ticker_split(tickers, args.holdout_ticker_count)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    kind_counts: Counter[str] = Counter()
    split_counts: Counter[str] = Counter()
    batch_counts: dict[str, int] = {}
    generic_by_ticker: defaultdict[str, int] = defaultdict(int)

    for payload in payloads:
        review_rows = []
        for row in payload["judgments"]:
            ticker = row["filters"]["ticker"]
            heading = heading_from_query(row["query"])
            kind = heading_kind(heading)
            split = "holdout" if ticker in holdout else "development"
            kind_counts[kind] += 1
            split_counts[split] += 1
            if kind in {"generic", "financial_notes_title"}:
                generic_by_ticker[ticker] += 1
            flags = ["raw_heading_query"]
            if kind == "generic":
                flags.append("generic_heading_rewrite_required")
            elif kind == "financial_notes_title":
                flags.append("broad_notes_query_rewrite_required")
            review_rows.append(
                {
                    **row,
                    "benchmark_split": split,
                    "heading": heading,
                    "heading_kind": kind,
                    "quality_flags": flags,
                    "suggested_investor_query": suggested_query(
                        ticker, row["filters"]["period_end"], heading, kind
                    ),
                    "review": {
                        "decision": "pending",
                        "reviewer_id": None,
                        "reviewed_query": None,
                        "relevant_pages_confirmed": None,
                        "notes": None,
                    },
                    "adjudication": {"status": "pending", "adjudicator_id": None, "notes": None},
                }
            )
        batch_id = payload["batch_id"]
        packet = {
            "schema": "ai-knowledge-retrieval-judgment-review-packet/v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "batch_id": batch_id,
            "corpus_id": next(iter(corpus_ids)),
            "status": "independent_review_required",
            "acceptance_promoted": False,
            "judgments": review_rows,
        }
        output = args.output_dir / f"{batch_id}_retrieval_judgment_review.json"
        output.write_text(json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        batch_counts[batch_id] = len(review_rows)

    summary = {
        "schema": "ai-knowledge-retrieval-judgment-review-plan/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "corpus_id": next(iter(corpus_ids)),
        "status": "independent_review_required",
        "acceptance_promoted": False,
        "split_policy": {
            "kind": "ticker_disjoint_deterministic_sha256",
            "development_tickers": sorted(development),
            "holdout_tickers": sorted(holdout),
            "holdout_ticker_count": len(holdout),
            "holdout_hidden_from_tuning": True,
        },
        "summary": {
            "batch_count": len(payloads),
            "ticker_count": len(tickers),
            "candidate_count": len(all_rows),
            "batch_candidate_counts": batch_counts,
            "split_candidate_counts": dict(sorted(split_counts.items())),
            "heading_kind_counts": dict(sorted(kind_counts.items())),
            "rewrite_required_count": sum(
                count for kind, count in kind_counts.items() if kind in {"generic", "financial_notes_title"}
            ),
            "ticker_with_rewrite_required_count": len(generic_by_ticker),
        },
        "review_rules": {
            "minimum_independent_reviewers": 2,
            "adjudication_required_on_disagreement": True,
            "candidate_generation_is_not_acceptance": True,
            "generic_headings_must_not_be_auto_accepted": True,
            "relevant_pages_must_be_reconfirmed": True,
        },
    }
    (args.output_dir / "retrieval_judgment_review_plan.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
