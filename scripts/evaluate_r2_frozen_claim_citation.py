from __future__ import annotations

import argparse
import hashlib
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

from ai_knowledge.application.citations import ExactExtractClaimVerifier  # noqa: E402
from ai_knowledge.application.hybrid import fuse_vector_primary_candidates  # noqa: E402
from ai_knowledge.application.ports import RetrievalFilter  # noqa: E402
from ai_knowledge.infrastructure.repository import (  # noqa: E402
    DjangoKnowledgeSearchRepository,
    DjangoKnowledgeVectorSearchRepository,
)
from ai_knowledge.models import KnowledgeEmbeddingIndex  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Open one frozen R2.5 claim/citation holdout once.")
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--embedding-manifest", type=Path, required=True)
    parser.add_argument("--index-id", required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def digest(path: Path) -> str:
    return hashlib.sha256(path.resolve().read_bytes()).hexdigest()


def resolve(value: str) -> Path:
    return (ROOT / value).resolve()


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = max(0, min(len(ordered) - 1, int((len(ordered) - 1) * fraction + 0.5)))
    return ordered[index]


def main() -> int:
    args = parse_args()
    if args.output.exists():
        raise ValueError("Claim/citation holdout output already exists; a second opening is forbidden")
    candidate_bytes = args.candidate.resolve().read_bytes()
    candidate_sha256 = hashlib.sha256(candidate_bytes).hexdigest()
    candidate = json.loads(candidate_bytes.decode("utf-8"))
    holdout = candidate["holdout_v1"]
    if candidate["status"] != "frozen_pending_holdout_v1" or holdout["status"] != "sealed_not_consumed":
        raise ValueError("Claim/citation candidate is not in the frozen pre-open state")
    if digest(resolve(candidate["verifier"]["implementation"])) != candidate["verifier"]["implementation_sha256"]:
        raise ValueError("Verifier implementation differs from the frozen candidate")
    if digest(resolve(candidate["retrieval"]["candidate_manifest"])) != candidate["retrieval"]["candidate_manifest_sha256"]:
        raise ValueError("Retrieval candidate manifest differs from the frozen citation candidate")
    for key in ("reservation", "judgments", "fixtures"):
        if digest(resolve(holdout[key])) != holdout[f"{key}_sha256"]:
            raise ValueError(f"Frozen holdout {key} hash mismatch")
    judgments = json.loads(resolve(holdout["judgments"]).read_text(encoding="utf-8"))
    reservation = json.loads(resolve(holdout["reservation"]).read_text(encoding="utf-8"))
    if judgments["status"] != "sealed_not_consumed" or reservation["seal"]["retrieval_executed"] is not False:
        raise ValueError("Holdout artifacts are not sealed and untouched")

    retrieval_candidate = json.loads(resolve(candidate["retrieval"]["candidate_manifest"]).read_text(encoding="utf-8"))
    index_contract = retrieval_candidate["embedding_index"]
    index = KnowledgeEmbeddingIndex.objects.get(
        index_id=args.index_id,
        tenant_key=judgments["tenant_key"],
        corpus_id=judgments["corpus_id"],
        status=KnowledgeEmbeddingIndex.Status.STAGED,
        embedded_chunk_count=184,
    )
    if (
        index.model_id != index_contract["model_id"]
        or index.model_revision != index_contract["model_revision"]
        or index.dimension != index_contract["dimension"]
    ):
        raise RuntimeError("Holdout index model contract differs from frozen retrieval")
    bakeoff = json.loads(args.embedding_manifest.resolve().read_text(encoding="utf-8"))
    model_spec = bakeoff["models"]["bge_m3"]
    common = bakeoff["common"]

    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(
        model_spec["model_id"], revision=model_spec["revision"], trust_remote_code=False,
        cache_folder=str(args.cache_dir.resolve()), device=common["device"],
    )
    model.max_seq_length = common["max_sequence_length"]
    encode_started = time.perf_counter()
    vectors = model.encode(
        [common["query_prefix"] + case["query"] for case in judgments["cases"]],
        batch_size=max(1, model_spec["batch_size"] * 2), convert_to_numpy=True,
        normalize_embeddings=True, show_progress_bar=False,
    )
    encode_seconds = time.perf_counter() - encode_started

    lexical_repository = DjangoKnowledgeSearchRepository()
    vector_repository = DjangoKnowledgeVectorSearchRepository()
    verifier = ExactExtractClaimVerifier()
    retrieval_config = candidate["retrieval"]
    status_correct = positive_count = support_retrieved = citation_correct = 0
    predicted_citation_count = false_verified = fabricated_quote_count = 0
    scope_violation_count = citation_page_mismatch_count = 0
    latencies = []
    details = []
    for case, vector in zip(judgments["cases"], vectors, strict=True):
        started = time.perf_counter()
        document = judgments["documents"][case["ticker"]]
        filters = RetrievalFilter(
            judgments["tenant_key"], judgments["corpus_id"], ticker=case["ticker"],
            period_end=date.fromisoformat(document["period_end"]), report_type=document["report_type"],
            consolidated=document["consolidated"],
        )
        lexical = lexical_repository.search_text(case["query"], filters, limit=retrieval_config["channel_limit"])
        dense = vector_repository.search_vector(
            vector.tolist(), filters, index_id=index.index_id, limit=retrieval_config["channel_limit"]
        )
        fused = fuse_vector_primary_candidates(
            lexical, dense, lexical_agreement_bonus=retrieval_config["lexical_agreement_bonus"],
            channel_limit=retrieval_config["channel_limit"], limit=retrieval_config["result_limit"],
        )
        chunks = tuple(row.chunk for row in fused)
        scope_violation_count += sum(
            chunk.document_version_id != document["version_id"]
            or chunk.ticker != case["ticker"]
            or chunk.period_end != document["period_end"]
            for chunk in chunks
        )
        expected_positive = case["expected_status"] == "verified"
        if expected_positive:
            positive_count += 1
            supporting = [
                chunk for chunk in chunks
                if case["claim_text"] in chunk.content and chunk.page_start in case["expected_pages"]
            ]
            support_retrieved += int(bool(supporting))
        verification = verifier.verify(
            claim_id=case["case_id"], claim_text=case["claim_text"], candidates=chunks
        )
        status_correct += int(verification.status.value == case["expected_status"])
        false_verified += int(not expected_positive and verification.status.value == "verified")
        predicted_citation_count += len(verification.citations)
        chunk_map = {chunk.chunk_id: chunk for chunk in chunks}
        for citation in verification.citations:
            chunk = chunk_map[citation.chunk_id]
            quote_valid = (
                chunk.content[citation.character_start:citation.character_end] == citation.quote
                and citation.quote == case["claim_text"]
            )
            fabricated_quote_count += int(not quote_valid)
            page_valid = citation.page_start in case["expected_pages"]
            citation_page_mismatch_count += int(not page_valid)
            citation_correct += int(expected_positive and quote_valid and page_valid)
        elapsed_ms = (time.perf_counter() - started) * 1000
        latencies.append(elapsed_ms)
        details.append({
            "case_id": case["case_id"],
            "expected_status": case["expected_status"],
            "actual_status": verification.status.value,
            "support_retrieved": bool(supporting) if expected_positive else None,
            "citation_pages": [citation.page_start for citation in verification.citations],
            "candidate_count": len(chunks),
            "elapsed_ms": round(elapsed_ms, 3),
        })

    case_count = len(details)
    metrics = {
        "case_count": case_count,
        "positive_case_count": positive_count,
        "status_accuracy": round(status_correct / case_count, 6),
        "retrieval_support_recall": round(support_retrieved / positive_count, 6),
        "citation_precision": round(citation_correct / predicted_citation_count, 6) if predicted_citation_count else 1.0,
        "citation_completeness": round(citation_correct / positive_count, 6),
        "false_verified_count": false_verified,
        "fabricated_quote_count": fabricated_quote_count,
        "scope_violation_count": scope_violation_count,
        "citation_page_mismatch_count": citation_page_mismatch_count,
        "query_encode_seconds": round(encode_seconds, 3),
        "pipeline_latency_ms_p50": round(percentile(latencies, 0.50), 3),
        "pipeline_latency_ms_p95": round(percentile(latencies, 0.95), 3),
    }
    gate = holdout["acceptance_gate"]
    gate_checks = {
        "status_accuracy": metrics["status_accuracy"] >= gate["minimum_status_accuracy"],
        "retrieval_support_recall": metrics["retrieval_support_recall"] >= gate["minimum_retrieval_support_recall"],
        "citation_precision": metrics["citation_precision"] >= gate["minimum_citation_precision"],
        "citation_completeness": metrics["citation_completeness"] >= gate["minimum_citation_completeness"],
        "false_verified_hard_zero": false_verified == gate["false_verified_count"],
        "fabricated_quote_hard_zero": fabricated_quote_count == gate["fabricated_quote_count"],
        "scope_violation_hard_zero": scope_violation_count == gate["scope_violation_count"],
        "citation_page_mismatch_hard_zero": citation_page_mismatch_count == gate["citation_page_mismatch_count"],
    }
    report = {
        "schema": "ai-knowledge-frozen-claim-citation-holdout-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "candidate_id": candidate["candidate_id"],
        "candidate_sha256": candidate_sha256,
        "reservation_id": holdout["reservation_id"],
        "judgments_sha256": holdout["judgments_sha256"],
        "index_id": index.index_id,
        "index_manifest_sha256": index.manifest_sha256,
        "evaluation_run": 1,
        "llm_executed": False,
        "metrics": metrics,
        "gate_checks": gate_checks,
        "gate_passed": all(gate_checks.values()),
        "cases": details,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"gate_passed": report["gate_passed"], "metrics": metrics}, ensure_ascii=False, indent=2))
    return 0 if report["gate_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
