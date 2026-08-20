from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from ai_knowledge.application.citations import ExactExtractClaimVerifier  # noqa: E402
from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository  # noqa: E402
from ai_knowledge.models import KnowledgeChunk  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate exact extract claim-to-citation verification.")
    parser.add_argument("--judgments", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    raw = args.judgments.resolve().read_bytes()
    dataset_sha256 = hashlib.sha256(raw).hexdigest()
    dataset = json.loads(raw.decode("utf-8"))
    if dataset["split"] != "development":
        raise ValueError("R2.5 initial verifier evaluation is development-only")
    verifier = ExactExtractClaimVerifier()
    if dataset["verifier_id"] != verifier.verifier_id:
        raise ValueError("Judgment verifier_id differs from implementation")

    case_results = []
    expected_citation_count = predicted_citation_count = correct_citation_count = 0
    status_correct = false_verified = fabricated_quote_count = scope_violation_count = 0
    for case in dataset["cases"]:
        stored = KnowledgeChunk.objects.select_related("version__document", "version").filter(
            chunk_id__in=case["candidate_chunk_ids"],
            version__document__tenant_key=dataset["tenant_key"],
            version__document__corpus_id=dataset["corpus_id"],
            searchable=True,
            version__is_active=True,
        )
        by_id = {chunk.chunk_id: chunk for chunk in stored}
        missing = [chunk_id for chunk_id in case["candidate_chunk_ids"] if chunk_id not in by_id]
        if missing:
            raise ValueError(f"{case['case_id']}: missing candidate chunks {missing}")
        candidates = tuple(
            DjangoKnowledgeSearchRepository._to_result(by_id[chunk_id])
            for chunk_id in case["candidate_chunk_ids"]
        )
        scope_violation_count += sum(chunk.ticker != case["ticker"] for chunk in candidates)
        result = verifier.verify(
            claim_id=case["case_id"], claim_text=case["claim_text"], candidates=candidates
        )
        predicted_ids = set(result.supporting_chunk_ids)
        expected_ids = set(case["expected_supporting_chunk_ids"])
        status_correct += int(result.status.value == case["expected_status"])
        false_verified += int(case["expected_status"] != "verified" and result.status.value == "verified")
        expected_citation_count += len(expected_ids)
        predicted_citation_count += len(predicted_ids)
        correct_citation_count += len(predicted_ids & expected_ids)
        for citation in result.citations:
            chunk = by_id[citation.chunk_id]
            fabricated_quote_count += int(
                chunk.content[citation.character_start:citation.character_end] != citation.quote
                or citation.quote != case["claim_text"]
            )
        case_results.append({
            "case_id": case["case_id"],
            "expected_status": case["expected_status"],
            "actual_status": result.status.value,
            "expected_supporting_chunk_ids": sorted(expected_ids),
            "actual_supporting_chunk_ids": sorted(predicted_ids),
            "passed": result.status.value == case["expected_status"] and predicted_ids == expected_ids,
        })

    case_count = len(case_results)
    passed_count = sum(row["passed"] for row in case_results)
    citation_precision = correct_citation_count / predicted_citation_count if predicted_citation_count else 1.0
    citation_completeness = correct_citation_count / expected_citation_count if expected_citation_count else 1.0
    metrics = {
        "case_count": case_count,
        "passed_count": passed_count,
        "status_accuracy": round(status_correct / case_count, 6),
        "citation_precision": round(citation_precision, 6),
        "citation_completeness": round(citation_completeness, 6),
        "false_verified_count": false_verified,
        "fabricated_quote_count": fabricated_quote_count,
        "scope_violation_count": scope_violation_count,
    }
    gate_checks = {
        "all_cases_passed": passed_count == case_count,
        "status_accuracy": metrics["status_accuracy"] == 1.0,
        "citation_precision": metrics["citation_precision"] == 1.0,
        "citation_completeness": metrics["citation_completeness"] == 1.0,
        "false_verified_hard_zero": false_verified == 0,
        "fabricated_quote_hard_zero": fabricated_quote_count == 0,
        "scope_violation_hard_zero": scope_violation_count == 0,
    }
    report = {
        "schema": "ai-knowledge-claim-citation-evaluation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_id": dataset["dataset_id"],
        "dataset_sha256": dataset_sha256,
        "split": dataset["split"],
        "verifier_id": verifier.verifier_id,
        "llm_executed": False,
        "retrieval_executed": False,
        "metrics": metrics,
        "gate_checks": gate_checks,
        "gate_passed": all(gate_checks.values()),
        "cases": case_results,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"gate_passed": report["gate_passed"], "metrics": metrics}, ensure_ascii=False, indent=2))
    return 0 if report["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
