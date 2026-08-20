from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from draft_r2_retrieval_judgment_curation import (  # noqa: E402
    classify_page,
    meaningful_headings,
    split_pages,
    table_labels,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a source-backed taxonomy for R2 development retrieval misses.")
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--hybrid-top10", required=True, type=Path)
    parser.add_argument("--hybrid-top30", required=True, type=Path)
    parser.add_argument("--dense-top30", required=True, type=Path)
    parser.add_argument("--fts-top30", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def load(path: Path) -> dict:
    return json.loads(path.resolve().read_text(encoding="utf-8"))


def report_rows(report: dict) -> dict[str, dict]:
    return {row["query_id"]: row for row in report["queries"]}


def relevant_rank(row: dict, limit: int | None = None) -> int | None:
    for result in row.get("results", [])[:limit]:
        if result.get("relevant"):
            return int(result["rank"])
    return None


def result_preview(row: dict, limit: int = 10) -> list[dict]:
    return [
        {
            "rank": result["rank"],
            "page": result.get("page"),
            "chunk_id": result["chunk_id"],
            "score": result.get("score"),
            "lexical_rank": result.get("lexical_rank"),
            "vector_rank": result.get("vector_rank"),
            "relevant": result.get("relevant", False),
        }
        for result in row.get("results", [])[:limit]
    ]


def expected_category(query_type: str) -> str:
    return {
        "balance_sheet": "balance_sheet",
        "cash_flow": "cash_flow",
        "income_statement": "income_statement",
        "financial_notes": "financial_notes",
    }[query_type]


def main() -> int:
    args = parse_args()
    dataset = load(args.dataset)
    hybrid10 = report_rows(load(args.hybrid_top10))
    hybrid30 = report_rows(load(args.hybrid_top30))
    dense30 = report_rows(load(args.dense_top30))
    fts30 = report_rows(load(args.fts_top30))
    judgments = {row["query_id"]: row for row in dataset["judgments"] if row["benchmark_split"] == "development"}

    corpus_root = args.corpus_root.resolve()
    manifest_by_version = {}
    for raw in (corpus_root / "manifest" / "corpus_manifest.jsonl").read_text(encoding="utf-8").splitlines():
        if raw.strip():
            row = json.loads(raw)
            manifest_by_version[row["document_version_id"]] = row["output_file"]
    page_cache: dict[str, dict[int, str]] = {}
    misses = []
    primary_counts: Counter[str] = Counter()
    type_counts: Counter[str] = Counter()
    recovery_counts: Counter[str] = Counter()

    for query_id, baseline in hybrid10.items():
        if relevant_rank(baseline, 10) is not None:
            continue
        judgment = judgments[query_id]
        hybrid = hybrid30[query_id]
        dense = dense30[query_id]
        fts = fts30[query_id]
        h20, h30 = relevant_rank(hybrid, 20), relevant_rank(hybrid, 30)
        d20, d30 = relevant_rank(dense, 20), relevant_rank(dense, 30)
        f20, f30 = relevant_rank(fts, 20), relevant_rank(fts, 30)
        for key, value in (("hybrid@20", h20), ("hybrid@30", h30), ("dense@20", d20), ("dense@30", d30), ("fts@20", f20), ("fts@30", f30)):
            if value is not None:
                recovery_counts[key] += 1

        version_id = judgment["relevant_document_version_id"]
        output_file = manifest_by_version[version_id]
        pages = page_cache.setdefault(output_file, split_pages((corpus_root / output_file).read_text(encoding="utf-8")))
        page_number = judgment["relevant_pages"][0]
        page = pages[page_number]
        query_type = baseline["query_type"]
        detected = classify_page(page)
        headings = meaningful_headings(page)
        labels = table_labels(page)
        same_category_pages = [number for number, content in pages.items() if classify_page(content) == detected]
        reasons = []

        if h30 is not None:
            primary = "fusion_ranking_failure"
            reasons.append("relevant_chunk_is_in_hybrid_ranks_11_to_30")
        elif d30 is not None and d20 is None:
            primary = "candidate_pool_limit"
            reasons.append("dense_relevant_chunk_is_below_channel_limit_20")
        elif d20 is not None or f20 is not None:
            primary = "fusion_ranking_failure"
            reasons.append("a_channel_contains_relevant_chunk_but_fusion_top30_does_not")
        elif detected != expected_category(query_type):
            primary = "label_error_review_required"
            reasons.append(f"expected_{expected_category(query_type)}_but_source_page_detected_{detected}")
        elif len(page) > 12000:
            primary = "chunk_too_coarse"
            reasons.append("relevant_page_exceeds_12000_characters")
        elif not headings and not labels:
            primary = "missing_heading_context"
            reasons.append("relevant_page_has_no_detected_heading_or_table_label")
        else:
            primary = "dense_recall_failure"
            reasons.append("relevant_chunk_absent_from_fts_and_dense_top30")

        if len(same_category_pages) > 1:
            reasons.append("duplicate_statement_page_candidate")
        if query_type in {"balance_sheet", "cash_flow"} and f30 is None:
            reasons.append("query_normalization_review")
        primary_counts[primary] += 1
        type_counts[query_type] += 1
        misses.append(
            {
                "query_id": query_id,
                "query": judgment["query"],
                "query_type": query_type,
                "ticker": judgment["filters"]["ticker"],
                "period_end": judgment["filters"]["period_end"],
                "relevant_document_version_id": version_id,
                "relevant_page": page_number,
                "source_output_file": output_file,
                "source_page_character_count": len(page),
                "source_page_category": detected,
                "source_headings": headings[:8],
                "source_table_labels": labels[:12],
                "source_excerpt": " ".join(page[:1800].split()),
                "same_category_page_count": len(same_category_pages),
                "ranks": {
                    "fts_top20": f20,
                    "fts_top30": f30,
                    "dense_top20": d20,
                    "dense_top30": d30,
                    "hybrid_top20": h20,
                    "hybrid_top30": h30,
                },
                "primary_taxonomy": primary,
                "reason_codes": reasons,
                "review_status": "review_required",
                "top_results": {
                    "fts": result_preview(fts),
                    "dense": result_preview(dense),
                    "hybrid": result_preview(hybrid),
                },
            }
        )

    baseline_hit10 = len(judgments) - len(misses)
    payload = {
        "schema": "ai-knowledge-simulation-retrieval-miss-analysis/v1",
        "status": "development_miss_review_required",
        "simulation_only": True,
        "acceptance_promoted": False,
        "configuration": {
            "lexical_weight": 0.5,
            "vector_weight": 1.0,
            "rrf_k": 60,
            "channel_limit": 20,
            "baseline_top_k": 10,
            "diagnostic_top_k": 30,
        },
        "summary": {
            "development_query_count": len(judgments),
            "baseline_hit_at_10_count": baseline_hit10,
            "baseline_miss_at_10_count": len(misses),
            "candidate_recovery_counts_within_baseline_misses": dict(sorted(recovery_counts.items())),
            "primary_taxonomy_counts": dict(sorted(primary_counts.items())),
            "query_type_miss_counts": dict(sorted(type_counts.items())),
        },
        "misses": misses,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
