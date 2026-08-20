from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ALLOWED_SOURCE_STATUSES = {
    "sampled_source_match",
    "prior_sampled_source_verified",
    "image_pdf_visual_review_required",
    "source_missing",
    "source_review_required",
    "pdf_read_failed",
    "page_count_mismatch",
    "source_scope_mismatch",
}
JUDGMENT_READY_SOURCE_STATUSES = {"sampled_source_match", "prior_sampled_source_verified"}
MOJIBAKE_MARKERS = ("áº", "á»", "�")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate VN100 R2 batch-audit artifacts without promoting acceptance.")
    parser.add_argument("--batch-plan", required=True, type=Path)
    parser.add_argument("--audit-dir", required=True, type=Path)
    parser.add_argument("--visual-evidence", required=True, type=Path)
    parser.add_argument("--missing-source-reconciliation", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def load_json(path: Path) -> dict:
    return json.loads(path.resolve().read_text(encoding="utf-8"))


def add_failure(failures: list[dict], code: str, **details) -> None:
    failures.append({"code": code, **details})


def main() -> int:
    args = parse_args()
    plan = load_json(args.batch_plan)
    visual = load_json(args.visual_evidence)
    audit_dir = args.audit_dir.resolve()
    aggregate = load_json(audit_dir / "all_batches_audit_summary.json")
    failures: list[dict] = []

    expected_batches = {batch["batch_id"]: batch for batch in plan["batches"]}
    expected_documents = {
        document["document_version_id"]: (batch["batch_id"], document)
        for batch in plan["batches"]
        for document in batch["documents"]
    }
    if len(expected_documents) != plan["summary"]["document_count"]:
        add_failure(failures, "plan_duplicate_or_missing_document_versions")

    audit_documents: dict[str, tuple[str, dict]] = {}
    source_statuses: Counter[str] = Counter()
    judgments_seen = 0
    candidate_ids: set[str] = set()
    per_batch_summaries: dict[str, dict] = {}

    for batch_id, expected_batch in expected_batches.items():
        audit_path = audit_dir / f"{batch_id}_audit.json"
        judgment_path = audit_dir / f"{batch_id}_retrieval_judgment_candidates.json"
        if not audit_path.is_file() or not judgment_path.is_file():
            add_failure(failures, "missing_batch_artifact", batch_id=batch_id)
            continue
        audit = load_json(audit_path)
        judgments = load_json(judgment_path)
        if audit.get("batch_id") != batch_id or judgments.get("batch_id") != batch_id:
            add_failure(failures, "batch_id_mismatch", batch_id=batch_id)
        for payload_name, payload in (("audit", audit), ("judgments", judgments)):
            if payload.get("corpus_id") != plan["corpus_id"]:
                add_failure(failures, "corpus_id_mismatch", batch_id=batch_id, artifact=payload_name)
        if audit.get("corpus_fingerprint") != plan["corpus_fingerprint"]:
            add_failure(failures, "corpus_fingerprint_mismatch", batch_id=batch_id)

        documents = audit.get("documents", [])
        expected_ids = {document["document_version_id"] for document in expected_batch["documents"]}
        actual_ids = {document["document_version_id"] for document in documents}
        if expected_ids != actual_ids:
            add_failure(
                failures,
                "batch_document_set_mismatch",
                batch_id=batch_id,
                missing=sorted(expected_ids - actual_ids),
                unexpected=sorted(actual_ids - expected_ids),
            )
        for document in documents:
            version_id = document["document_version_id"]
            if version_id in audit_documents:
                add_failure(failures, "duplicate_audit_document_version", document_version_id=version_id)
            audit_documents[version_id] = (batch_id, document)
            if document.get("mechanical_status") != "passed" or not document.get("structure", {}).get("passed"):
                add_failure(failures, "document_quality_gate_failed", batch_id=batch_id, output_file=document.get("output_file"))
            if document.get("retrieval_acceptance") != "pending" or document.get("answer_acceptance") != "pending":
                add_failure(failures, "acceptance_was_promoted", batch_id=batch_id, output_file=document.get("output_file"))
            status = document.get("source_check", {}).get("status")
            source_statuses[status] += 1
            if status not in ALLOWED_SOURCE_STATUSES:
                add_failure(failures, "unknown_source_status", batch_id=batch_id, status=status)
            expected_ready = status in JUDGMENT_READY_SOURCE_STATUSES
            if bool(document.get("retrieval_judgment_ready")) != expected_ready:
                add_failure(failures, "judgment_readiness_mismatch", batch_id=batch_id, output_file=document.get("output_file"))

        batch_judgments = judgments.get("judgments", [])
        judgments_seen += len(batch_judgments)
        if judgments.get("status") != "candidate_review_required":
            add_failure(failures, "judgment_bundle_not_pending_review", batch_id=batch_id)
        for judgment in batch_judgments:
            query_id = judgment.get("query_id")
            if query_id in candidate_ids:
                add_failure(failures, "duplicate_query_id", query_id=query_id)
            candidate_ids.add(query_id)
            if judgment.get("review_status") != "candidate_review_required":
                add_failure(failures, "judgment_was_accepted", query_id=query_id)
            query = judgment.get("query", "")
            if any(marker in query for marker in MOJIBAKE_MARKERS) or any(
                0x80 <= ord(char) <= 0x9F for char in query
            ):
                add_failure(failures, "judgment_query_mojibake", query_id=query_id)
            version_id = judgment.get("relevant_document_version_id")
            audited = audit_documents.get(version_id)
            if not audited:
                add_failure(failures, "judgment_unknown_document_version", query_id=query_id)
                continue
            document = audited[1]
            if document["source_check"]["status"] not in JUDGMENT_READY_SOURCE_STATUSES:
                add_failure(failures, "judgment_without_source_evidence", query_id=query_id)
            if judgment.get("source_pdf_sha256") != document["source_check"].get("pdf_sha256"):
                add_failure(failures, "judgment_source_hash_mismatch", query_id=query_id)
            pages = judgment.get("relevant_pages", [])
            if not pages or any(not isinstance(page, int) or page < 1 or page > document["page_count"] for page in pages):
                add_failure(failures, "judgment_page_out_of_range", query_id=query_id)
            source_check = document["source_check"]
            if source_check["status"] == "prior_sampled_source_verified":
                evidenced_pages = set((source_check.get("prior_source_evidence") or {}).get("verified_pages", []))
            else:
                evidenced_pages = {
                    row["page"] for row in source_check.get("sample_pages", []) if row.get("passed")
                }
            if any(page not in evidenced_pages for page in pages):
                add_failure(failures, "judgment_page_lacks_source_evidence", query_id=query_id)

        summary = audit.get("summary", {})
        recomputed = {
            "document_count": len(documents),
            "mechanical_pass_count": sum(row.get("mechanical_status") == "passed" for row in documents),
            "structure_pass_count": sum(bool(row.get("structure", {}).get("passed")) for row in documents),
            "source_sample_pass_count": sum(
                row.get("source_check", {}).get("status") in JUDGMENT_READY_SOURCE_STATUSES for row in documents
            ),
            "source_missing_count": sum(row.get("source_check", {}).get("status") == "source_missing" for row in documents),
            "source_review_required_count": sum(
                row.get("source_check", {}).get("status") not in JUDGMENT_READY_SOURCE_STATUSES
                and row.get("source_check", {}).get("status") != "source_missing"
                for row in documents
            ),
            "judgment_candidate_count": len(batch_judgments),
        }
        for key, value in recomputed.items():
            if summary.get(key) != value:
                add_failure(failures, "batch_summary_mismatch", batch_id=batch_id, field=key, expected=value, actual=summary.get(key))
        if summary.get("batch_acceptance_status") == "accepted":
            add_failure(failures, "batch_acceptance_was_promoted", batch_id=batch_id)
        per_batch_summaries[batch_id] = summary

    if set(audit_documents) != set(expected_documents):
        add_failure(
            failures,
            "corpus_document_set_mismatch",
            missing_count=len(set(expected_documents) - set(audit_documents)),
            unexpected_count=len(set(audit_documents) - set(expected_documents)),
        )

    visual_by_batch = {review["batch_id"]: review for review in visual.get("reviews", [])}
    if set(visual_by_batch) != set(expected_batches):
        add_failure(failures, "visual_review_batch_coverage_mismatch")
    for batch_id, review in visual_by_batch.items():
        version_id = review.get("document_version_id")
        audited = audit_documents.get(version_id)
        if not audited or audited[0] != batch_id:
            add_failure(failures, "visual_review_unknown_document", batch_id=batch_id)
            continue
        document = audited[1]
        if review.get("result") != "rendered_legible":
            add_failure(failures, "visual_review_not_legible", batch_id=batch_id)
        if review.get("source_pdf_sha256") != document["source_check"].get("pdf_sha256"):
            add_failure(failures, "visual_review_source_hash_mismatch", batch_id=batch_id)
        pages = review.get("pages", [])
        if not pages or any(not isinstance(page, int) or page < 1 or page > document["page_count"] for page in pages):
            add_failure(failures, "visual_review_page_out_of_range", batch_id=batch_id)

    if visual.get("conclusion", {}).get("acceptance_promoted") is not False:
        add_failure(failures, "visual_evidence_claims_acceptance_promotion")

    if args.missing_source_reconciliation:
        reconciliation = load_json(args.missing_source_reconciliation)
        if reconciliation.get("corpus_id") != plan["corpus_id"]:
            add_failure(failures, "missing_source_reconciliation_corpus_mismatch")
        if reconciliation.get("corpus_fingerprint") != plan["corpus_fingerprint"]:
            add_failure(failures, "missing_source_reconciliation_fingerprint_mismatch")
        expected_missing = {
            document["output_file"]
            for _, document in audit_documents.values()
            if document.get("source_check", {}).get("status") == "source_missing"
        }
        reconciled = {document["output_file"] for document in reconciliation.get("documents", [])}
        if expected_missing != reconciled:
            add_failure(
                failures,
                "missing_source_reconciliation_coverage_mismatch",
                missing=sorted(expected_missing - reconciled),
                unexpected=sorted(reconciled - expected_missing),
            )
        if reconciliation.get("summary", {}).get("source_acceptance_promoted_count") != 0:
            add_failure(failures, "missing_source_reconciliation_promoted_acceptance")
        for document in reconciliation.get("documents", []):
            for candidate in document.get("candidates", []):
                if "accepted" in candidate.get("classification", ""):
                    add_failure(
                        failures,
                        "missing_source_candidate_was_accepted",
                        output_file=document.get("output_file"),
                    )
    if aggregate.get("corpus_fingerprint") != plan["corpus_fingerprint"]:
        add_failure(failures, "aggregate_fingerprint_mismatch")
    aggregate_summary = aggregate.get("summary", {})
    expected_aggregate = {
        "batch_count": len(expected_batches),
        "document_count": len(audit_documents),
        "mechanical_pass_count": sum(s.get("mechanical_pass_count", 0) for s in per_batch_summaries.values()),
        "structure_pass_count": sum(s.get("structure_pass_count", 0) for s in per_batch_summaries.values()),
        "source_sample_pass_count": sum(s.get("source_sample_pass_count", 0) for s in per_batch_summaries.values()),
        "source_missing_count": sum(s.get("source_missing_count", 0) for s in per_batch_summaries.values()),
        "source_review_required_count": sum(s.get("source_review_required_count", 0) for s in per_batch_summaries.values()),
        "batch_acceptance_pass_count": 0,
        "retrieval_acceptance_promoted_count": 0,
        "answer_acceptance_promoted_count": 0,
    }
    for key, value in expected_aggregate.items():
        if aggregate_summary.get(key) != value:
            add_failure(failures, "aggregate_summary_mismatch", field=key, expected=value, actual=aggregate_summary.get(key))

    unresolved_source_count = sum(
        count for status, count in source_statuses.items() if status not in JUDGMENT_READY_SOURCE_STATUSES
    )
    report = {
        "schema": "ai-knowledge-corpus-batch-audit-validation/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "corpus_id": plan["corpus_id"],
        "corpus_fingerprint": plan["corpus_fingerprint"],
        "summary": {
            "batch_count": len(expected_batches),
            "document_count": len(audit_documents),
            "judgment_candidate_count": judgments_seen,
            "visual_review_batch_count": len(visual_by_batch),
            "missing_source_reconciliation_count": (
                len(reconciliation.get("documents", [])) if args.missing_source_reconciliation else 0
            ),
            "source_status_counts": dict(sorted(source_statuses.items())),
            "unresolved_source_count": unresolved_source_count,
            "integrity_failure_count": len(failures),
            "artifact_gate_passed": not failures,
            "acceptance_ready": not failures and unresolved_source_count == 0 and judgments_seen > 0,
        },
        "safety": {
            "retrieval_acceptance_promoted": False,
            "answer_acceptance_promoted": False,
            "serving_enabled": False,
        },
        "failures": failures,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
