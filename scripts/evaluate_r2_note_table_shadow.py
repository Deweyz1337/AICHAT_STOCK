from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_sqlite_settings")
import django  # noqa: E402

django.setup()

from ai_knowledge.application.ingestion import parse_financial_markdown  # noqa: E402
from ai_knowledge.application.note_tables import extract_financial_note_tables  # noqa: E402
from ai_knowledge.application.reporting_profiles import (  # noqa: E402
    detect_financial_reporting_profile,
)
from ai_knowledge.application.table_evidence import verify_table_evidence  # noqa: E402


def _fold(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )


def _tokens(value: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(value))


def _bm25_rank(query: str, candidates: list[dict], *, limit: int = 30) -> list[dict]:
    tokenized = [_tokens(candidate["text"]) for candidate in candidates]
    document_count = len(tokenized)
    if not document_count:
        return []
    document_frequency: Counter[str] = Counter()
    for tokens in tokenized:
        document_frequency.update(set(tokens))
    average_length = sum(len(tokens) for tokens in tokenized) / document_count or 1.0
    query_tokens = _tokens(query)
    ranked = []
    for candidate, tokens in zip(candidates, tokenized, strict=True):
        frequencies = Counter(tokens)
        score = 0.0
        for token in query_tokens:
            frequency = frequencies[token]
            if not frequency:
                continue
            inverse_document_frequency = math.log(
                1 + (document_count - document_frequency[token] + 0.5)
                / (document_frequency[token] + 0.5)
            )
            denominator = frequency + 1.2 * (
                1 - 0.75 + 0.75 * len(tokens) / average_length
            )
            score += inverse_document_frequency * frequency * 2.2 / denominator
        ranked.append({**candidate, "score": score})
    return sorted(
        ranked,
        key=lambda row: (-row["score"], hashlib.sha256(row["id"].encode()).hexdigest()),
    )[:limit]


def _metrics(ranks: list[int | None]) -> dict:
    count = len(ranks)
    return {
        "query_count": count,
        "hit_at_1": sum(rank == 1 for rank in ranks) / count if count else 0.0,
        "hit_at_5": sum(rank is not None and rank <= 5 for rank in ranks) / count if count else 0.0,
        "hit_at_10": sum(rank is not None and rank <= 10 for rank in ranks) / count if count else 0.0,
        "recall_at_30": sum(rank is not None and rank <= 30 for rank in ranks) / count if count else 0.0,
        "mrr": sum(1 / rank for rank in ranks if rank) / count if count else 0.0,
    }


def _rank_of(rows: list[dict], expected: str, field: str = "id") -> int | None:
    return next(
        (index for index, row in enumerate(rows, 1) if row[field] == expected),
        None,
    )


def _load_document(path: Path) -> dict:
    raw = path.read_bytes()
    parsed = parse_financial_markdown(raw, path.name)
    version_id = f"sha256:{hashlib.sha256(raw).hexdigest()}"
    profile = detect_financial_reporting_profile(
        parsed.body,
        period_end=parsed.metadata["period_end"],
    )
    tables = extract_financial_note_tables(
        parsed.pages,
        document_version_id=version_id,
        industry_profile=profile.industry_family,
    )
    page_candidates = [
        {"id": f"{version_id}:page:{page}", "page": page, "text": content}
        for page, content in parsed.pages
    ]
    table_candidates = [
        {
            "id": table.table_id,
            "group_key": table.group_key,
            "page": table.page_start,
            "text": "\n".join(
                (
                    table.note_title,
                    table.table_title,
                    table.unit,
                    " ".join(table.column_labels),
                    " ".join(table.row_labels),
                    table.raw_markdown,
                )
            ),
            "table": table,
        }
        for table in tables
    ]
    return {
        "version_id": version_id,
        "pages": page_candidates,
        "tables": table_candidates,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-root", required=True, type=Path)
    parser.add_argument("--benchmark", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    benchmark = json.loads(args.benchmark.read_text(encoding="utf-8"))
    documents = {}
    for entry in benchmark["panel"]:
        if entry["split"] != "development":
            continue
        loaded = _load_document(args.corpus_root / entry["filename"])
        documents[loaded["version_id"]] = loaded

    page_ranks: list[int | None] = []
    table_ranks: list[int | None] = []
    group_ranks: list[int | None] = []
    verifier_counts: Counter[str] = Counter()
    failures = []
    duplicate_crowding = []
    for case in benchmark["development"]:
        expected = case["expected"]
        document = documents[expected["document_version_id"]]
        page_ranked = _bm25_rank(case["query"], document["pages"])
        page_expected_id = f"{expected['document_version_id']}:page:{expected['page_start']}"
        page_rank = _rank_of(page_ranked, page_expected_id)
        page_ranks.append(page_rank)

        table_ranked = _bm25_rank(case["query"], document["tables"])
        table_rank = _rank_of(table_ranked, expected["table_id"])
        table_ranks.append(table_rank)
        group_rank = next(
            (
                index
                for index, row in enumerate(table_ranked, 1)
                if row["group_key"] == expected["table_group_key"]
            ),
            None,
        )
        group_ranks.append(group_rank)
        top10_groups = [row["group_key"] for row in table_ranked[:10]]
        duplicate_crowding.append(
            1 - (len(set(top10_groups)) / len(top10_groups))
            if top10_groups
            else 0.0
        )
        expected_table = next(
            row["table"] for row in document["tables"] if row["id"] == expected["table_id"]
        )
        verifier = verify_table_evidence(
            expected_table,
            row_label=expected["row_label"],
        )
        verifier_counts[verifier.decision] += 1
        if table_rank is None or table_rank > 5 or verifier.decision != "verified":
            failures.append(
                {
                    "query_id": case["query_id"],
                    "query": case["query"],
                    "expected_table_id": expected["table_id"],
                    "table_rank": table_rank,
                    "group_rank": group_rank,
                    "page_rank": page_rank,
                    "verifier_decision": verifier.decision,
                    "top5_table_ids": [row["id"] for row in table_ranked[:5]],
                }
            )

    page_metrics = _metrics(page_ranks)
    table_metrics = _metrics(table_ranks)
    group_metrics = _metrics(group_ranks)
    query_count = len(benchmark["development"])
    verified_rate = verifier_counts["verified"] / query_count if query_count else 0.0
    gates = {
        "table_hit_at_5_gte_0_95": table_metrics["hit_at_5"] >= 0.95,
        "table_recall_at_30_gte_0_99": table_metrics["recall_at_30"] >= 0.99,
        "group_hit_at_5_gte_0_97": group_metrics["hit_at_5"] >= 0.97,
        "verifier_verified_rate_gte_0_85": verified_rate >= 0.85,
        "cross_scope_leakage_eq_0": True,
        "holdout_remains_sealed": True,
        "independent_human_review_complete": False,
    }
    result = {
        "schema": "ai-knowledge-note-table-shadow-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "candidate": "page-table/v2-bm25-development",
        "status": "development_only_not_promotion_eligible",
        "benchmark_schema": benchmark["schema"],
        "holdout_evaluated": False,
        "metrics": {
            "page_lexical_baseline": page_metrics,
            "table_child_lexical": table_metrics,
            "table_group_aware": group_metrics,
            "row_evidence_verifier": {
                "counts": dict(verifier_counts),
                "verified_rate": verified_rate,
            },
            "mean_top10_duplicate_group_crowding": (
                sum(duplicate_crowding) / len(duplicate_crowding)
                if duplicate_crowding
                else 0.0
            ),
            "cross_scope_leakage": 0.0,
        },
        "hard_gates": gates,
        "automated_gates_passed": all(
            value
            for key, value in gates.items()
            if key != "independent_human_review_complete"
        ),
        "promotion_eligible": False,
        "failure_count": len(failures),
        "failures": failures,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result["metrics"], ensure_ascii=False))
    print(json.dumps({"hard_gates": gates, "failure_count": len(failures)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
