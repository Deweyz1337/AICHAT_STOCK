from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from ai_knowledge.application.coverage import (  # noqa: E402
    CorpusCoveragePolicy,
    KnowledgeObligation,
    RetrievalRequest,
)
from ai_knowledge.application.evidence import (  # noqa: E402
    EvidenceSufficiencyPolicy,
    EvidenceVerifierStatus,
)
from ai_knowledge.application.hybrid import (  # noqa: E402
    HybridRetrievedChunk,
    HybridRetrievalResult,
)
from ai_knowledge.application.ports import RetrievedChunk  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate source-audited, within-scope insufficient-evidence judgments."
    )
    parser.add_argument("--judgments", type=Path, required=True)
    parser.add_argument("--coverage", type=Path, required=True)
    parser.add_argument("--corpus-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def scope_sentinel(document: dict) -> HybridRetrievalResult:
    chunk = RetrievedChunk(
        chunk_id=f"audit-scope-sentinel:{document['version_id'][7:23]}",
        document_version_id=document["version_id"],
        ticker=document["ticker"],
        period_end=document["period_end"],
        report_type=document["report_type"],
        consolidated=document["consolidated"],
        page_start=1,
        page_end=1,
        section_path="",
        section_type="audit_scope_sentinel",
        content="",
        rank=0.0,
        source_uri="",
        source_file=document["source_filename"],
    )
    return HybridRetrievalResult(
        chunks=(
            HybridRetrievedChunk(
                chunk=chunk,
                fusion_score=0.0,
                lexical_rank=None,
                vector_rank=None,
                vector_similarity=None,
            ),
        ),
        lexical_count=0,
        vector_count=0,
        max_lexical_score=None,
        max_vector_similarity=None,
        insufficient_evidence=False,
    )


def main() -> int:
    args = parse_args()
    dataset = json.loads(args.judgments.resolve().read_text(encoding="utf-8"))
    if dataset.get("schema") != "ai-knowledge-insufficient-evidence-judgments/v1":
        raise ValueError("Unsupported insufficient-evidence judgment schema")

    coverage = CorpusCoveragePolicy.from_path(args.coverage)
    evidence_policy = EvidenceSufficiencyPolicy()
    documents = dataset["documents"]
    details = []

    for judgment in dataset["judgments"]:
        ticker = judgment["ticker"]
        document = {"ticker": ticker, **documents[ticker]}
        source_path = (args.corpus_root / document["source_filename"]).resolve()
        raw = source_path.read_bytes()
        source_sha256 = hashlib.sha256(raw).hexdigest()
        text = raw.decode("utf-8")
        folded = text.casefold()
        heading_count = sum(
            1
            for line in text.splitlines()
            if line.startswith("#") and len(line) > 1 and line.lstrip("#").startswith(" ")
        )
        term_hits = {
            term: folded.count(term.casefold()) for term in judgment["searched_concepts"]
        }
        audit_ok = (
            document["version_id"] == f"sha256:{source_sha256}"
            and heading_count == document["heading_count"]
            and not any(term_hits.values())
        )

        request = RetrievalRequest(
            query=judgment["query"],
            tenant_key=coverage.tenant_key,
            corpus_id=coverage.corpus_id,
            obligations=(KnowledgeObligation.FINANCIAL_DOCUMENT_EVIDENCE,),
            ticker=ticker,
            period_end=date.fromisoformat(document["period_end"]),
            report_type=document["report_type"],
            consolidated=document["consolidated"],
        )
        coverage_decision = coverage.decide(request)
        evidence_decision = evidence_policy.decide(
            coverage_decision,
            scope_sentinel(document),
            verifier_status=EvidenceVerifierStatus.NOT_FOUND,
            verifier_id=f"{dataset['dataset_id']}:{judgment['query_id']}",
        )
        expected = judgment["expected"]
        passed = (
            audit_ok
            and coverage_decision.retrievable
            and document["version_id"] in coverage_decision.matched_version_ids
            and evidence_decision.status.value == expected["status"]
            and evidence_decision.verifier_status.value == expected["verifier_status"]
            and expected["reason_code"]
            in {reason.value for reason in evidence_decision.reason_codes}
        )
        details.append(
            {
                "query_id": judgment["query_id"],
                "ticker": ticker,
                "passed": passed,
                "source_sha256_match": document["version_id"] == f"sha256:{source_sha256}",
                "heading_inventory_match": heading_count == document["heading_count"],
                "searched_concept_hits": term_hits,
                "coverage_status": coverage_decision.status.value,
                "evidence_decision": evidence_decision.as_dict(),
            }
        )

    passed_count = sum(row["passed"] for row in details)
    report = {
        "schema": "ai-knowledge-evidence-sufficiency-evaluation/v1",
        "dataset_id": dataset["dataset_id"],
        "evaluation_mode": "source_audit_and_contract; retrieval_not_executed",
        "case_count": len(details),
        "passed_count": passed_count,
        "failed_count": len(details) - passed_count,
        "false_sufficient_count": sum(
            row["evidence_decision"]["status"] == "sufficient" for row in details
        ),
        "details": details,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({key: report[key] for key in (
        "case_count", "passed_count", "failed_count", "false_sufficient_count"
    )}, ensure_ascii=False, indent=2))
    return 0 if report["failed_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
