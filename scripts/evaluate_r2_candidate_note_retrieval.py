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

from ai_knowledge.application.candidates import merge_retrieval_variants  # noqa: E402
from ai_knowledge.application.candidates import CandidateUnionBuilder  # noqa: E402
from ai_knowledge.application.note_query_planner import (  # noqa: E402
    FinancialNoteQueryPlannerV1,
)
from ai_knowledge.application.lexical_reranking import (  # noqa: E402
    FINANCIAL_TABLE_FAMILY_PRIOR_VERSION,
    LEXICAL_TABLE_RERANKER_VERSION,
    prioritize_financial_table_families,
    rerank_financial_table_candidates,
)
from ai_knowledge.application.ports import RetrievalFilter, RetrievedChunk  # noqa: E402
from ai_knowledge.infrastructure.repository import (  # noqa: E402
    DjangoKnowledgeSearchRepository,
    DjangoKnowledgeVectorSearchRepository,
)
from ai_knowledge.models import (  # noqa: E402
    KnowledgeDocumentVersion,
    KnowledgeEmbeddingIndex,
)


DATASET_SCHEMA = "ai-knowledge-investor-note-exploratory-uat/v1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--embedding-manifest", type=Path, required=True)
    parser.add_argument("--index-id", required=True)
    parser.add_argument("--corpus-id", required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--channel-limit", type=int, default=30)
    parser.add_argument("--lexical-weight", type=float, default=0.5)
    parser.add_argument("--vector-weight", type=float, default=1.0)
    parser.add_argument("--rrf-k", type=int, default=60)
    return parser.parse_args()


def table_id(chunk: RetrievedChunk) -> str:
    metadata = chunk.metadata or {}
    contract = metadata.get("table_contract") or {}
    return str(contract.get("table_id") or metadata.get("table_id") or "")


def first_relevant_rank(
    rows: tuple[RetrievedChunk, ...],
    *,
    version_id: str,
    relevant_table_ids: set[str],
) -> int | None:
    return next(
        (
            rank
            for rank, row in enumerate(rows, 1)
            if row.document_version_id == version_id
            and table_id(row) in relevant_table_ids
        ),
        None,
    )


def summarize(ranks: list[int | None]) -> dict[str, float | int]:
    count = len(ranks)
    return {
        "query_count": count,
        "hit_at_1": sum(rank == 1 for rank in ranks if rank is not None) / count,
        "hit_at_5": sum(rank <= 5 for rank in ranks if rank is not None) / count,
        "hit_at_10": sum(rank <= 10 for rank in ranks if rank is not None) / count,
        "recall_at_30": sum(rank <= 30 for rank in ranks if rank is not None) / count,
        "mrr_at_30": sum(1.0 / rank for rank in ranks if rank is not None) / count,
    }


def main() -> int:
    args = parse_args()
    dataset = json.loads(args.dataset.resolve().read_text(encoding="utf-8"))
    if dataset.get("schema") != DATASET_SCHEMA:
        raise RuntimeError("Unsupported investor note dataset")
    if dataset.get("promotion_eligible") is not False:
        raise RuntimeError("Investor note dataset must remain non-promotable")
    if dataset.get("formal_holdout_evaluated") is not False:
        raise RuntimeError("Formal holdout must remain sealed")
    cases = dataset.get("cases") or []
    if len(cases) != 240:
        raise RuntimeError(f"Expected 240 investor note cases, got {len(cases)}")

    manifest = json.loads(
        args.embedding_manifest.resolve().read_text(encoding="utf-8")
    )
    model_spec = manifest["models"]["bge_m3"]
    common = manifest["common"]
    index = KnowledgeEmbeddingIndex.objects.get(index_id=args.index_id)
    if index.status != KnowledgeEmbeddingIndex.Status.STAGED:
        raise RuntimeError(f"Index is not staged: {index.status}")
    if index.embedded_chunk_count != 48149:
        raise RuntimeError(
            f"Expected 48149 embeddings, got {index.embedded_chunk_count}"
        )
    if (
        index.model_id != model_spec["model_id"]
        or index.model_revision != model_spec["revision"]
        or index.dimension != 1024
    ):
        raise RuntimeError("Index does not match the frozen BGE-M3 contract")

    version_ids = {case["scope"]["document_version_id"] for case in cases}
    versions = {
        row.version_id: row
        for row in KnowledgeDocumentVersion.objects.select_related("document").filter(
            version_id__in=version_ids
        )
    }
    if set(versions) != version_ids:
        raise RuntimeError("Investor note dataset versions are incomplete")

    planner = FinancialNoteQueryPlannerV1()
    plans = [planner.plan(case["query"]) for case in cases]
    query_groups = [plan.retrieval_queries for plan in plans]
    flattened_queries = [query for group in query_groups for query in group]

    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(
        model_spec["model_id"],
        revision=model_spec["revision"],
        trust_remote_code=model_spec["trust_remote_code"],
        cache_folder=str(args.cache_dir.resolve()),
        device=common["device"],
    )
    model.max_seq_length = common["max_sequence_length"]
    encode_started = time.perf_counter()
    vectors = model.encode(
        [common["query_prefix"] + query for query in flattened_queries],
        batch_size=max(1, model_spec["batch_size"] * 2),
        convert_to_numpy=True,
        normalize_embeddings=common["normalize_embeddings"],
        show_progress_bar=False,
    )
    encode_seconds = time.perf_counter() - encode_started

    lexical_repository = DjangoKnowledgeSearchRepository()
    vector_repository = DjangoKnowledgeVectorSearchRepository()
    candidate_builder = CandidateUnionBuilder()
    ranks: dict[str, list[int | None]] = {
        "lexical": [],
        "dense": [],
        "hybrid": [],
    }
    details = []
    leakage_count = 0
    vector_offset = 0
    for case, plan, queries in zip(cases, plans, query_groups, strict=True):
        version_id = case["scope"]["document_version_id"]
        document = versions[version_id].document
        filters = RetrievalFilter(
            tenant_key=document.tenant_key,
            corpus_id=args.corpus_id,
            ticker=document.ticker,
            period_end=date.fromisoformat(str(document.period_end)),
            report_type=document.report_type,
            consolidated=document.consolidated,
            section_types=("financial_note_table",),
        )
        group_vectors = vectors[vector_offset : vector_offset + len(queries)]
        vector_offset += len(queries)
        lexical_pool = merge_retrieval_variants(
            tuple(
                lexical_repository.search_text(
                    query,
                    filters,
                    limit=50,
                )
                for query in queries
            ),
            limit=100,
        )
        lexical = rerank_financial_table_candidates(
            case["query"],
            lexical_pool,
            limit=args.channel_limit,
        )
        dense = merge_retrieval_variants(
            tuple(
                vector_repository.search_vector(
                    vector.tolist(),
                    filters,
                    index_id=args.index_id,
                    limit=args.channel_limit,
                )
                for vector in group_vectors
            ),
            limit=args.channel_limit,
        )
        hybrid_union = candidate_builder.build(
            lexical,
            dense,
            channel_limit=args.channel_limit,
            lexical_weight=args.lexical_weight,
            vector_weight=args.vector_weight,
            rrf_k=args.rrf_k,
        )
        hybrid = prioritize_financial_table_families(
            tuple(row.chunk for row in hybrid_union.candidates),
            plan.inferred_table_families,
        )[: args.channel_limit]
        relevant = set(case["expected"]["relevant_table_ids"])
        channel_rows = {
            "lexical": lexical,
            "dense": dense,
            "hybrid": hybrid,
        }
        case_ranks = {}
        for channel, rows in channel_rows.items():
            rank = first_relevant_rank(
                rows,
                version_id=version_id,
                relevant_table_ids=relevant,
            )
            ranks[channel].append(rank)
            case_ranks[channel] = rank
            leakage_count += sum(
                row.ticker != document.ticker
                or row.period_end != str(document.period_end)
                or row.report_type != document.report_type
                or row.consolidated != document.consolidated
                for row in rows
            )
        details.append(
            {
                "query_id": case["query_id"],
                "route": case["route"],
                "table_family": case["table_family"],
                "planner": plan.as_dict(),
                "first_relevant_rank": case_ranks,
            }
        )

    metrics = {channel: summarize(values) for channel, values in ranks.items()}
    failures = []
    if leakage_count:
        failures.append("filter_leakage")
    if metrics["dense"]["recall_at_30"] < 0.90:
        failures.append("dense_recall_at_30")
    if metrics["hybrid"]["hit_at_10"] < 0.95:
        failures.append("hybrid_hit_at_10")
    if metrics["hybrid"]["recall_at_30"] < 0.98:
        failures.append("hybrid_recall_at_30")
    if metrics["hybrid"]["mrr_at_30"] < 0.75:
        failures.append("hybrid_mrr_at_30")

    report = {
        "schema": "ai-knowledge-r2-candidate-investor-note-retrieval/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "pass" if not failures else "fail",
        "simulation_only": True,
        "promotion_eligible": False,
        "holdout_opened": False,
        "index": {
            "index_id": index.index_id,
            "embedded_chunk_count": index.embedded_chunk_count,
        },
        "query_count": len(cases),
        "query_encode_seconds": round(encode_seconds, 3),
        "planner_version": planner.version,
        "lexical_reranker_version": LEXICAL_TABLE_RERANKER_VERSION,
        "table_family_prior_version": FINANCIAL_TABLE_FAMILY_PRIOR_VERSION,
        "metrics": metrics,
        "filter_leakage_count": leakage_count,
        "thresholds": {
            "dense_recall_at_30_min": 0.90,
            "hybrid_hit_at_10_min": 0.95,
            "hybrid_recall_at_30_min": 0.98,
            "hybrid_mrr_at_30_min": 0.75,
        },
        "failures": failures,
        "queries": details,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "status": report["status"],
                "metrics": metrics,
                "filter_leakage_count": leakage_count,
                "failures": failures,
            },
            ensure_ascii=False,
        )
    )
    return 0 if not failures else 2


if __name__ == "__main__":
    raise SystemExit(main())
