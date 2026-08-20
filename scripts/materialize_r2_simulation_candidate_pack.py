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

from ai_knowledge.application.candidates import (  # noqa: E402
    CandidateUnionBuilder,
    merge_retrieval_variants,
)
from ai_knowledge.application.passages import FinancialPassageBuilderV1  # noqa: E402
from ai_knowledge.application.structure_prior import (  # noqa: E402
    FinancialStatementStructurePriorV1,
)
from ai_knowledge.application.query_policy import (  # noqa: E402
    FinancialStatementQueryPolicyV2,
    RetrievalRoute,
)
from ai_knowledge.application.ports import RetrievalFilter  # noqa: E402
from ai_knowledge.infrastructure.repository import (  # noqa: E402
    DjangoKnowledgeSearchRepository,
    DjangoKnowledgeVectorSearchRepository,
)
from ai_knowledge.management.commands.evaluate_knowledge_retrieval import Command as FtsCommand  # noqa: E402
from ai_knowledge.models import KnowledgeEmbeddingIndex  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Materialize a simulation-only hybrid reranker candidate pack.")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--embedding-manifest", type=Path, required=True)
    parser.add_argument("--index-id", required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--split", choices=("development",), default="development")
    parser.add_argument("--channel-limit", type=int, default=30)
    parser.add_argument("--route-aware-aliases", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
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


def main() -> int:
    args = parse_args()
    dataset = json.loads(args.dataset.resolve().read_text(encoding="utf-8"))
    manifest = json.loads(args.embedding_manifest.resolve().read_text(encoding="utf-8"))
    model_spec = manifest["models"]["bge_m3"]
    common = manifest["common"]
    index = KnowledgeEmbeddingIndex.objects.get(index_id=args.index_id)
    if index.status != KnowledgeEmbeddingIndex.Status.STAGED:
        raise RuntimeError(f"Index is not staged: {index.status}")
    if index.model_id != model_spec["model_id"] or index.dimension != model_spec["expected_dimension"]:
        raise RuntimeError("Index does not match the pinned BGE-M3 manifest")

    rows = [row for row in dataset["judgments"] if row["benchmark_split"] == args.split]
    policy = FinancialStatementQueryPolicyV2()
    plans = [
        policy.plan(row["query"], RetrievalRoute(query_type(row["query"])))
        for row in rows
    ]
    retrieval_query_groups = [
        plan.retrieval_queries if args.route_aware_aliases else (plan.original_query,)
        for plan in plans
    ]
    retrieval_queries = [query for group in retrieval_query_groups for query in group]

    from sentence_transformers import SentenceTransformer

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
    builder = CandidateUnionBuilder()
    passage_builder = FinancialPassageBuilderV1()
    structure_prior = FinancialStatementStructurePriorV1()
    queries = []
    leakage_count = 0
    vector_offset = 0
    for row, plan, retrieval_query_group in zip(
        rows, plans, retrieval_query_groups, strict=True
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
            FtsCommand._preview_retrieval_query(query, filters_data)
            for query in retrieval_query_group
        )
        lexical = merge_retrieval_variants(
            tuple(
                lexical_repository.search_text(query, filters, limit=args.channel_limit)
                for query in lexical_queries
            ),
            limit=args.channel_limit,
        )
        dense = merge_retrieval_variants(
            tuple(
                vector_repository.search_vector(
                    vector.tolist(),
                    filters,
                    index_id=index.index_id,
                    limit=args.channel_limit,
                )
                for vector in query_vectors
            ),
            limit=args.channel_limit,
        )
        union = builder.build(lexical, dense, channel_limit=args.channel_limit)
        candidate_rows = structure_prior.apply(
            union.candidates,
            plan.route,
            content=lambda candidate: candidate.chunk.content,
        )
        candidates = []
        relevant_pages = set(row["relevant_pages"])
        for rank, candidate in enumerate(candidate_rows, start=1):
            chunk = candidate.chunk
            invalid = (
                chunk.ticker != filters_data["ticker"]
                or chunk.period_end != filters_data["period_end"]
                or chunk.report_type != filters_data["report_type"]
                or chunk.consolidated != filters_data["consolidated"]
            )
            leakage_count += int(invalid)
            passage = passage_builder.build(chunk)
            candidates.append(
                {
                    "rank": rank,
                    "chunk_id": chunk.chunk_id,
                    "document_version_id": chunk.document_version_id,
                    "page_start": chunk.page_start,
                    "page_end": chunk.page_end,
                    "preliminary_score": candidate.preliminary_score,
                    "lexical_rank": candidate.lexical_rank,
                    "lexical_score": candidate.lexical_score,
                    "vector_rank": candidate.vector_rank,
                    "vector_similarity": candidate.vector_similarity,
                    "matched_channels": list(candidate.matched_channels),
                    "relevant": bool(
                        chunk.document_version_id
                        == row["relevant_document_version_id"]
                        and chunk.page_start in relevant_pages
                    ),
                    "passage": passage.text,
                    "passage_provenance": passage.provenance(),
                }
            )
        queries.append(
            {
                "query_id": row["query_id"],
                "query": row["query"],
                "retrieval_query": lexical_queries[0],
                "retrieval_queries": list(lexical_queries),
                "query_policy": plan.as_dict(),
                "query_type": query_type(row["query"]),
                "relevant_pages": sorted(relevant_pages),
                "candidates": candidates,
            }
        )

    payload = {
        "schema": "ai-knowledge-reranker-candidate-pack/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "simulation_only": True,
        "acceptance_promoted": False,
        "split": args.split,
        "candidate_union": {
            "version": builder.version,
            "channel_limit": args.channel_limit,
            "lexical_weight": 0.5,
            "vector_weight": 1.0,
            "rrf_k": 60,
        },
        "passage_builder_version": passage_builder.version,
        "structure_prior": {
            "version": structure_prior.version,
            "probe_char_limit": structure_prior.probe_char_limit,
            "removes_candidates": False,
        },
        "query_policy": {
            "version": policy.version,
            "route_aware_aliases_enabled": args.route_aware_aliases,
        },
        "index": {
            "index_id": index.index_id,
            "manifest_sha256": index.manifest_sha256,
            "embedded_chunk_count": index.embedded_chunk_count,
        },
        "runtime": {"query_encode_seconds": round(query_encode_seconds, 3)},
        "integrity": {
            "query_count": len(queries),
            "filter_leakage_count": leakage_count,
        },
        "queries": queries,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "integrity": payload["integrity"]}, ensure_ascii=False))
    return 1 if leakage_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
