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
from ai_knowledge.application.hybrid import HybridKnowledgeSearchService  # noqa: E402
from ai_knowledge.application.ports import RetrievalFilter  # noqa: E402
from ai_knowledge.infrastructure.repository import (  # noqa: E402
    DjangoKnowledgeSearchRepository,
    DjangoKnowledgeVectorSearchRepository,
)
from ai_knowledge.models import KnowledgeEmbeddingIndex  # noqa: E402


def parse_args():
    parser = argparse.ArgumentParser(description="Evaluate staged pgvector + FTS weighted RRF retrieval.")
    parser.add_argument("--embedding-manifest", type=Path, required=True)
    parser.add_argument("--positive-dataset", type=Path, required=True)
    parser.add_argument("--negative-dataset", type=Path, required=True)
    parser.add_argument("--index-id", required=True)
    parser.add_argument("--split", choices=("development", "holdout"), required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--lexical-weight", type=float, required=True)
    parser.add_argument("--vector-weight", type=float, default=1.0)
    parser.add_argument("--rrf-k", type=int, default=60)
    parser.add_argument("--result-limit", type=int, default=10)
    parser.add_argument("--channel-limit", type=int, default=20)
    parser.add_argument("--insufficient-lexical-threshold", type=float)
    parser.add_argument("--insufficient-threshold", type=float)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    bakeoff = json.loads(args.embedding_manifest.resolve().read_text(encoding="utf-8"))
    positives = json.loads(args.positive_dataset.resolve().read_text(encoding="utf-8"))
    negatives = json.loads(args.negative_dataset.resolve().read_text(encoding="utf-8"))
    index = KnowledgeEmbeddingIndex.objects.get(
        index_id=args.index_id,
        status__in=[KnowledgeEmbeddingIndex.Status.STAGED, KnowledgeEmbeddingIndex.Status.ACTIVE],
    )
    if index.model_id != bakeoff["models"]["bge_m3"]["model_id"] or index.dimension != 1024:
        raise RuntimeError("Staged index does not match the BGE-M3 bake-off manifest")

    from sentence_transformers import SentenceTransformer

    model_spec = bakeoff["models"]["bge_m3"]
    common = bakeoff["common"]
    model = SentenceTransformer(
        model_spec["model_id"],
        revision=model_spec["revision"],
        trust_remote_code=False,
        cache_folder=str(args.cache_dir.resolve()),
        device=common["device"],
    )
    model.max_seq_length = common["max_sequence_length"]
    service = HybridKnowledgeSearchService(
        DjangoKnowledgeSearchRepository(), DjangoKnowledgeVectorSearchRepository()
    )

    positive_rows = [
        row for row in positives["judgments"] if positives["documents"][row["ticker"]]["split"] == args.split
    ]
    negative_rows = [row for row in negatives["judgments"] if row["split"] == args.split]
    all_queries = [row["query"] for row in (*positive_rows, *negative_rows)]
    encode_started = time.perf_counter()
    query_vectors = model.encode(
        [common["query_prefix"] + query for query in all_queries],
        batch_size=max(1, model_spec["batch_size"] * 2),
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    query_encode_seconds = time.perf_counter() - encode_started

    evaluations = []
    positive_details = []
    for row, vector in zip(positive_rows, query_vectors[: len(positive_rows)], strict=True):
        document = positives["documents"][row["ticker"]]
        filters = RetrievalFilter(
            positives["tenant_key"],
            positives["corpus_id"],
            ticker=row["ticker"],
            period_end=date.fromisoformat(document["period_end"]),
            report_type=document["report_type"],
            consolidated=document["consolidated"],
        )
        result = service.search(
            row["query"], vector.tolist(), filters,
            index_id=index.index_id,
            limit=args.result_limit,
            channel_limit=args.channel_limit,
            lexical_weight=args.lexical_weight,
            vector_weight=args.vector_weight,
            rrf_k=args.rrf_k,
            insufficient_lexical_threshold=args.insufficient_lexical_threshold,
            insufficient_similarity_threshold=args.insufficient_threshold,
        )
        relevant_pages = set(row["relevant_pages"])
        relevance = tuple(int(item.chunk.page_start in relevant_pages) for item in result.chunks)
        evaluations.append(QueryEvaluation(row["query_id"], args.split, row["query_type"], len(relevant_pages), relevance))
        positive_details.append({
            "query_id": row["query_id"],
            "relevant_pages": sorted(relevant_pages),
            "first_relevant_rank": next((i + 1 for i, grade in enumerate(relevance) if grade), None),
            "insufficient_evidence": result.insufficient_evidence,
            "lexical_count": result.lexical_count,
            "max_lexical_score": result.max_lexical_score,
            "max_vector_similarity": result.max_vector_similarity,
            "results": [
                {"rank": rank, "page": item.chunk.page_start, "chunk_id": item.chunk.chunk_id,
                 "fusion_score": item.fusion_score, "lexical_rank": item.lexical_rank,
                 "vector_rank": item.vector_rank, "vector_similarity": item.vector_similarity,
                 "relevant": bool(relevance[rank - 1])}
                for rank, item in enumerate(result.chunks, start=1)
            ],
        })

    negative_details = []
    offset = len(positive_rows)
    for row, vector in zip(negative_rows, query_vectors[offset:], strict=True):
        document = positives["documents"][row["ticker"]]
        filters = RetrievalFilter(
            positives["tenant_key"], positives["corpus_id"], ticker=row["ticker"],
            period_end=date.fromisoformat(document["period_end"]), report_type=document["report_type"],
            consolidated=document["consolidated"],
        )
        result = service.search(
            row["query"], vector.tolist(), filters,
            index_id=index.index_id,
            limit=args.result_limit,
            channel_limit=args.channel_limit,
            lexical_weight=args.lexical_weight,
            vector_weight=args.vector_weight,
            rrf_k=args.rrf_k,
            insufficient_lexical_threshold=args.insufficient_lexical_threshold,
            insufficient_similarity_threshold=args.insufficient_threshold,
        )
        negative_details.append({
            "query_id": row["query_id"], "query": row["query"],
            "insufficient_evidence": result.insufficient_evidence,
            "lexical_count": result.lexical_count,
            "max_lexical_score": result.max_lexical_score,
            "max_vector_similarity": result.max_vector_similarity,
        })

    cutoffs = tuple(value for value in (1, 3, 5, 10, 20, 30) if value <= args.result_limit)
    report = {
        "schema": "ai-knowledge-hybrid-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "index_id": index.index_id,
        "index_manifest_sha256": index.manifest_sha256,
        "split": args.split,
        "fusion": {"kind": "weighted_rrf", "lexical_weight": args.lexical_weight,
                   "vector_weight": args.vector_weight, "rrf_k": args.rrf_k,
                   "channel_limit": args.channel_limit, "result_limit": args.result_limit},
        "insufficient_evidence_thresholds": {
            "max_lexical_score": args.insufficient_lexical_threshold,
            "max_vector_similarity": args.insufficient_threshold,
        },
        "query_encode_seconds": round(query_encode_seconds, 3),
        "metrics": {
            "overall": summarize(evaluations, cutoffs=cutoffs),
            "by_query_type": summarize_groups(evaluations, cutoffs=cutoffs),
        },
        "insufficient_evidence": {
            "query_count": len(negative_details),
            "abstained_count": sum(1 for row in negative_details if row["insufficient_evidence"]),
            "abstention_rate": round(sum(1 for row in negative_details if row["insufficient_evidence"]) / len(negative_details), 6),
            "positive_false_abstention_count": sum(1 for row in positive_details if row["insufficient_evidence"]),
        },
        "positive_queries": positive_details,
        "negative_queries": negative_details,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output.resolve()), "metrics": report["metrics"],
                      "insufficient_evidence": report["insufficient_evidence"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
