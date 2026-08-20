from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from ai_knowledge.application.evaluation import QueryEvaluation, summarize, summarize_groups  # noqa: E402
from ai_knowledge.application.hybrid import fuse_vector_primary_candidates  # noqa: E402
from ai_knowledge.application.ports import RetrievalFilter  # noqa: E402
from ai_knowledge.infrastructure.repository import (  # noqa: E402
    DjangoKnowledgeSearchRepository,
    DjangoKnowledgeVectorSearchRepository,
)
from ai_knowledge.models import KnowledgeEmbeddingIndex  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Tune bounded vector-primary/lexical-agreement fusion on development only."
    )
    parser.add_argument("--embedding-manifest", type=Path, required=True)
    parser.add_argument("--positive-dataset", type=Path, required=True)
    parser.add_argument("--index-id", required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--bonuses", type=float, nargs="+", default=[0.5, 1.0, 1.25, 1.5, 2.0])
    parser.add_argument("--result-limit", type=int, default=30)
    parser.add_argument("--channel-limit", type=int, default=30)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    bakeoff = json.loads(args.embedding_manifest.resolve().read_text(encoding="utf-8"))
    dataset = json.loads(args.positive_dataset.resolve().read_text(encoding="utf-8"))
    if dataset.get("dataset_id") != "vn100-financial-statements-retrieval-20260721":
        raise ValueError("Fusion-v2 tuning is locked to the original development dataset")
    development_tickers = set(dataset["split_policy"]["development_tickers"])
    rows = [row for row in dataset["judgments"] if row["ticker"] in development_tickers]
    if any(dataset["documents"][row["ticker"]]["split"] != "development" for row in rows):
        raise ValueError("Non-development row reached fusion-v2 tuning")
    if args.result_limit > args.channel_limit:
        raise ValueError("result-limit cannot exceed channel-limit")

    index = KnowledgeEmbeddingIndex.objects.get(
        index_id=args.index_id,
        status__in=[KnowledgeEmbeddingIndex.Status.STAGED, KnowledgeEmbeddingIndex.Status.ACTIVE],
    )
    model_spec = bakeoff["models"]["bge_m3"]
    common = bakeoff["common"]
    if index.model_id != model_spec["model_id"] or index.dimension != model_spec["expected_dimension"]:
        raise RuntimeError("Staged index does not match the pinned BGE-M3 manifest")

    from sentence_transformers import SentenceTransformer

    loaded_at = time.perf_counter()
    model = SentenceTransformer(
        model_spec["model_id"],
        revision=model_spec["revision"],
        trust_remote_code=False,
        cache_folder=str(args.cache_dir.resolve()),
        device=common["device"],
    )
    model.max_seq_length = common["max_sequence_length"]
    model_load_seconds = time.perf_counter() - loaded_at
    encoded_at = time.perf_counter()
    vectors = model.encode(
        [common["query_prefix"] + row["query"] for row in rows],
        batch_size=max(1, model_spec["batch_size"] * 2),
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    query_encode_seconds = time.perf_counter() - encoded_at

    lexical_repository = DjangoKnowledgeSearchRepository()
    vector_repository = DjangoKnowledgeVectorSearchRepository()
    retrieval_started = time.perf_counter()
    raw_candidates = []
    for row, vector in zip(rows, vectors, strict=True):
        document = dataset["documents"][row["ticker"]]
        filters = RetrievalFilter(
            dataset["tenant_key"],
            dataset["corpus_id"],
            ticker=row["ticker"],
            period_end=date.fromisoformat(document["period_end"]),
            report_type=document["report_type"],
            consolidated=document["consolidated"],
        )
        lexical = lexical_repository.search_text(row["query"], filters, limit=args.channel_limit)
        dense = vector_repository.search_vector(
            vector.tolist(), filters, index_id=index.index_id, limit=args.channel_limit
        )
        raw_candidates.append((row, lexical, dense))
    retrieval_seconds = time.perf_counter() - retrieval_started

    candidates = []
    for bonus in sorted(set(args.bonuses)):
        evaluations = []
        details = []
        for row, lexical, dense in raw_candidates:
            fused = fuse_vector_primary_candidates(
                lexical,
                dense,
                lexical_agreement_bonus=bonus,
                limit=args.result_limit,
                channel_limit=args.channel_limit,
            )
            relevant_pages = set(row["relevant_pages"])
            relevance = tuple(int(item.chunk.page_start in relevant_pages) for item in fused)
            evaluations.append(
                QueryEvaluation(
                    row["query_id"], "development", row["query_type"], len(relevant_pages), relevance
                )
            )
            details.append(
                {
                    "query_id": row["query_id"],
                    "first_relevant_rank": next(
                        (rank for rank, value in enumerate(relevance, start=1) if value), None
                    ),
                    "lexical_count": len(lexical),
                    "vector_count": len(dense),
                    "results": [
                        {
                            "rank": rank,
                            "page": item.chunk.page_start,
                            "chunk_id": item.chunk.chunk_id,
                            "fusion_score": item.fusion_score,
                            "lexical_rank": item.lexical_rank,
                            "vector_rank": item.vector_rank,
                            "relevant": bool(relevance[rank - 1]),
                        }
                        for rank, item in enumerate(fused, start=1)
                    ],
                }
            )
        cutoffs = tuple(value for value in (1, 3, 5, 10, 20, 30) if value <= args.result_limit)
        metrics = summarize(evaluations, cutoffs=cutoffs)
        candidates.append(
            {
                "lexical_agreement_bonus": bonus,
                "metrics": metrics,
                "by_query_type": summarize_groups(evaluations, cutoffs=cutoffs),
                "queries": details,
            }
        )

    selected = max(
        candidates,
        key=lambda row: (
            row["metrics"].get("hit_rate@10", 0.0),
            row["metrics"].get("mrr@10", 0.0),
            row["metrics"].get("ndcg@10", 0.0),
            -row["lexical_agreement_bonus"],
        ),
    )
    report = {
        "schema": "ai-knowledge-fusion-v2-development-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "selection_split": "development",
        "holdout_v2_loaded": False,
        "index_id": index.index_id,
        "index_manifest_sha256": index.manifest_sha256,
        "fusion_kind": "vector_primary_bounded_lexical_agreement",
        "channel_limit": args.channel_limit,
        "result_limit": args.result_limit,
        "selection_order": ["hit_rate@10", "mrr@10", "ndcg@10", "smallest_bonus"],
        "model_load_seconds": round(model_load_seconds, 3),
        "query_encode_seconds": round(query_encode_seconds, 3),
        "retrieval_seconds": round(retrieval_seconds, 3),
        "candidates": candidates,
        "selected": {
            "lexical_agreement_bonus": selected["lexical_agreement_bonus"],
            "metrics": selected["metrics"],
        },
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output.resolve()),
        "holdout_v2_loaded": False,
        "selected": report["selected"],
        "candidate_metrics": [
            {"bonus": row["lexical_agreement_bonus"], **row["metrics"]} for row in candidates
        ],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
