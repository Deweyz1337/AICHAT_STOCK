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

from ai_knowledge.application.evaluation import (  # noqa: E402
    QueryEvaluation,
    summarize,
    summarize_groups,
    unique_binary_relevance,
)
from ai_knowledge.application.hybrid import HybridKnowledgeSearchService  # noqa: E402
from ai_knowledge.application.candidates import merge_retrieval_variants  # noqa: E402
from ai_knowledge.application.ports import RetrievalFilter  # noqa: E402
from ai_knowledge.application.query_policy import (  # noqa: E402
    FinancialStatementQueryPolicyV2,
    RetrievalRoute,
)
from ai_knowledge.infrastructure.repository import (  # noqa: E402
    DjangoKnowledgeSearchRepository,
    DjangoKnowledgeVectorSearchRepository,
)
from ai_knowledge.management.commands.evaluate_knowledge_retrieval import Command as FtsEvaluationCommand  # noqa: E402
from ai_knowledge.models import KnowledgeEmbeddingIndex  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate dense or weighted-RRF retrieval on a simulation preview.")
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--embedding-manifest", required=True, type=Path)
    parser.add_argument("--index-id", required=True)
    parser.add_argument("--cache-dir", required=True, type=Path)
    parser.add_argument("--mode", choices=("dense", "hybrid"), required=True)
    parser.add_argument("--split", choices=("development", "holdout"), default="development")
    parser.add_argument("--allow-holdout", action="store_true")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--channel-limit", type=int, default=20)
    parser.add_argument("--lexical-weight", type=float, default=0.5)
    parser.add_argument("--vector-weight", type=float, default=1.0)
    parser.add_argument("--rrf-k", type=int, default=60)
    parser.add_argument(
        "--route-aware-aliases",
        action="store_true",
        help="Append bounded Vietnamese statement-title aliases to the retrieval query.",
    )
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def query_type(query: str) -> str:
    value = query.casefold()
    if value.startswith("kết quả kinh doanh"):
        return "income_statement"
    if value.startswith("tình hình tài chính"):
        return "balance_sheet"
    if value.startswith("dòng tiền"):
        return "cash_flow"
    return "financial_notes"


def unique_page_relevance(
    ranked: list[tuple],
    *,
    relevant_document_version_id: str,
    relevant_pages: set[int],
) -> tuple[int, ...]:
    """Credit each relevant document page at most once.

    page-table/v2 can return both a parent page and multiple table-child chunks
    anchored to the same page. Counting every child as a separate relevant item
    makes recall and NDCG exceed 1.0 even though the benchmark labels pages.
    """

    keys = tuple((chunk.document_version_id, chunk.page_start) for chunk, *_ in ranked)
    relevant_keys = {
        (relevant_document_version_id, page) for page in relevant_pages
    }
    return unique_binary_relevance(keys, relevant_keys=relevant_keys)


def main() -> int:
    args = parse_args()
    if args.split == "holdout" and not args.allow_holdout:
        raise RuntimeError("Holdout evaluation requires --allow-holdout after configuration freeze")
    dataset = json.loads(args.dataset.resolve().read_text(encoding="utf-8"))
    if dataset.get("schema") != "ai-knowledge-retrieval-benchmark-preview/v1":
        raise RuntimeError("Unsupported preview schema")
    if dataset.get("acceptance_eligible") is not False or dataset.get("acceptance_promoted") is not False:
        raise RuntimeError("Preview must remain non-promotable")

    bakeoff = json.loads(args.embedding_manifest.resolve().read_text(encoding="utf-8"))
    model_spec = bakeoff["models"]["bge_m3"]
    common = bakeoff["common"]
    index = KnowledgeEmbeddingIndex.objects.get(index_id=args.index_id)
    if index.status != KnowledgeEmbeddingIndex.Status.STAGED:
        raise RuntimeError(f"Index is not staged: {index.status} {index.embedded_chunk_count}/{index.expected_chunk_count}")
    if index.model_id != model_spec["model_id"] or index.model_revision != model_spec["revision"] or index.dimension != 1024:
        raise RuntimeError("Index does not match pinned BGE-M3 manifest")

    selected = [row for row in dataset["judgments"] if row["benchmark_split"] == args.split]
    from sentence_transformers import SentenceTransformer

    query_policy = FinancialStatementQueryPolicyV2()
    query_plans = [
        query_policy.plan(row["query"], RetrievalRoute(query_type(row["query"])))
        for row in selected
    ]
    retrieval_query_groups = [
        plan.retrieval_queries if args.route_aware_aliases else (plan.original_query,)
        for plan in query_plans
    ]
    retrieval_queries = [query for group in retrieval_query_groups for query in group]
    model = SentenceTransformer(
        model_spec["model_id"],
        revision=model_spec["revision"],
        trust_remote_code=model_spec["trust_remote_code"],
        cache_folder=str(args.cache_dir.resolve()),
        device=common["device"],
    )
    model.max_seq_length = common["max_sequence_length"]
    started = time.perf_counter()
    vectors = model.encode(
        [common["query_prefix"] + query for query in retrieval_queries],
        batch_size=max(1, model_spec["batch_size"] * 2),
        convert_to_numpy=True,
        normalize_embeddings=common["normalize_embeddings"],
        show_progress_bar=False,
    )
    query_encode_seconds = time.perf_counter() - started

    lexical_repository = DjangoKnowledgeSearchRepository()
    vector_repository = DjangoKnowledgeVectorSearchRepository()
    hybrid_service = HybridKnowledgeSearchService(lexical_repository, vector_repository)
    evaluations = []
    details = []
    leakage_count = 0
    vector_offset = 0
    for row, retrieval_query_group, query_plan in zip(
        selected, retrieval_query_groups, query_plans, strict=True
    ):
        query_vectors = vectors[
            vector_offset : vector_offset + len(retrieval_query_group)
        ]
        vector_offset += len(retrieval_query_group)
        filters_data = row["filters"]
        filters = RetrievalFilter(
            filters_data["tenant_key"],
            filters_data["corpus_id"],
            ticker=filters_data["ticker"],
            period_end=date.fromisoformat(filters_data["period_end"]),
            report_type=filters_data["report_type"],
            consolidated=filters_data["consolidated"],
        )
        lexical_queries = tuple(
            FtsEvaluationCommand._preview_retrieval_query(query, filters_data)
            for query in retrieval_query_group
        )
        if args.mode == "dense":
            results = merge_retrieval_variants(
                tuple(
                    vector_repository.search_vector(
                        vector.tolist(),
                        filters,
                        index_id=index.index_id,
                        limit=args.limit,
                    )
                    for vector in query_vectors
                ),
                limit=args.limit,
            )
            ranked = [(result, None, rank, result.rank, result.rank) for rank, result in enumerate(results, start=1)]
        else:
            result = hybrid_service.search_variants(
                lexical_queries,
                tuple(vector.tolist() for vector in query_vectors),
                filters,
                index_id=index.index_id,
                limit=args.limit,
                channel_limit=args.channel_limit,
                lexical_weight=args.lexical_weight,
                vector_weight=args.vector_weight,
                rrf_k=args.rrf_k,
                route=query_plan.route,
            )
            ranked = [
                (item.chunk, item.lexical_rank, item.vector_rank, item.vector_similarity, item.fusion_score)
                for item in result.chunks
            ]
        relevant_pages = set(row["relevant_pages"])
        relevance = unique_page_relevance(
            ranked,
            relevant_document_version_id=row["relevant_document_version_id"],
            relevant_pages=relevant_pages,
        )
        leaks = [
            chunk.chunk_id
            for chunk, *_ in ranked
            if chunk.ticker != filters_data["ticker"]
            or chunk.period_end != filters_data["period_end"]
            or chunk.report_type != filters_data["report_type"]
            or chunk.consolidated != filters_data["consolidated"]
        ]
        leakage_count += len(leaks)
        kind = query_type(row["query"])
        evaluations.append(QueryEvaluation(row["query_id"], args.split, kind, len(relevant_pages), relevance))
        details.append(
            {
                "query_id": row["query_id"],
                "query": row["query"],
                "retrieval_query": (
                    lexical_queries[0]
                    if args.mode == "hybrid"
                    else retrieval_query_group[0]
                ),
                "retrieval_queries": (
                    list(lexical_queries)
                    if args.mode == "hybrid"
                    else list(retrieval_query_group)
                ),
                "query_policy": query_plan.as_dict(),
                "query_type": kind,
                "first_relevant_rank": next((rank for rank, grade in enumerate(relevance, start=1) if grade), None),
                "filter_leaks": leaks,
                "results": [
                    {
                        "rank": rank,
                        "chunk_id": chunk.chunk_id,
                        "page": chunk.page_start,
                        "lexical_rank": lexical_rank,
                        "vector_rank": vector_rank,
                        "vector_similarity": vector_similarity,
                        "score": score,
                        "relevant": bool(relevance[rank - 1]),
                    }
                    for rank, (chunk, lexical_rank, vector_rank, vector_similarity, score) in enumerate(ranked, start=1)
                ],
            }
        )

    report = {
        "schema": "ai-knowledge-simulation-preview-retrieval-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": args.mode,
        "split": args.split,
        "simulation_only": True,
        "acceptance_promoted": False,
        "metrics_must_not_drive_release": True,
        "index": {
            "index_id": index.index_id,
            "manifest_sha256": index.manifest_sha256,
            "embedded_chunk_count": index.embedded_chunk_count,
        },
        "fusion": None if args.mode == "dense" else {
            "kind": "weighted_rrf",
            "lexical_weight": args.lexical_weight,
            "vector_weight": args.vector_weight,
            "rrf_k": args.rrf_k,
            "channel_limit": args.channel_limit,
        },
        "query_policy": {
            "version": query_policy.version,
            "route_aware_aliases_enabled": args.route_aware_aliases,
        },
        "route_aware_aliases": args.route_aware_aliases,
        "query_encode_seconds": round(query_encode_seconds, 3),
        "integrity": {"filter_leakage_count": leakage_count},
        "metrics": {
            "overall": summarize(evaluations),
            "by_query_type": summarize_groups(evaluations),
        },
        "queries": details,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"mode": args.mode, "split": args.split, "metrics": report["metrics"], "integrity": report["integrity"]}, ensure_ascii=False))
    return 1 if leakage_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
