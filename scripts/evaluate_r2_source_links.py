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


def parse_args():
    parser = argparse.ArgumentParser(description="Evaluate the R2 safe source-link and ACL gate.")
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--judgments", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--settings", default="config.settings_knowledge_local")
    return parser.parse_args()


def citation(*, case_id: str, version_id: str, page_start: int | None):
    from ai_knowledge.application.citations import ExtractiveCitation

    digest = hashlib.sha256(case_id.encode("utf-8")).hexdigest()
    return ExtractiveCitation(
        citation_id=digest,
        chunk_id=hashlib.sha256(f"chunk:{case_id}".encode("utf-8")).hexdigest(),
        document_version_id=version_id,
        ticker="TEST",
        period_end="2025-12-31",
        page_start=page_start,
        page_end=page_start,
        section_path="Financial statements/Notes",
        source_file=r"D:\private\never-expose.pdf",
        quote="Audited source excerpt for policy evaluation.",
        character_start=0,
        character_end=45,
    )


def record(payload):
    from ai_knowledge.application.source_links import (
        SourceAccessClass,
        SourcePublicationRecord,
        SourceRightsStatus,
    )

    return SourcePublicationRecord(
        document_version_id=payload["document_version_id"],
        source_id=payload["source_id"],
        owner_tenant_key=payload["owner_tenant_key"],
        rights_status=SourceRightsStatus(payload["rights_status"]),
        access_class=SourceAccessClass(payload["access_class"]),
        display_label=payload["display_label"],
        allow_page_anchor=payload.get("allow_page_anchor", True),
    )


def contains_leak(payload) -> bool:
    serialized = json.dumps(payload, ensure_ascii=False).lower()
    forbidden = ("d:\\", "c:\\", "source_uri", "source_file", ".pdf", ".md")
    return any(token in serialized for token in forbidden)


def evaluate_matrix(dataset: dict) -> list[dict]:
    from ai_knowledge.application.source_links import SafeCitationLocatorResolver, SourceAccessContext

    resolver = SafeCitationLocatorResolver()
    version_id = "sha256:" + "a" * 64
    rows = []
    for item in dataset["cases"]:
        policy = record(
            {
                "document_version_id": version_id,
                "source_id": "src_0123456789abcdef01234567",
                "owner_tenant_key": item["owner_tenant_key"],
                "rights_status": item["rights_status"],
                "access_class": item["access_class"],
                "display_label": "Synthetic audited source",
                "allow_page_anchor": True,
            }
        )
        context = SourceAccessContext(**item["context"])
        locator = resolver.resolve(
            citation(case_id=item["case_id"], version_id=version_id, page_start=item["page_start"]),
            policy,
            context,
            answer_acceptance=item["answer_acceptance"],
        )
        actual = locator.as_dict()
        leakage_detected = contains_leak(actual)
        expected = item["expected"]
        passed = (
            actual["status"] == expected["status"]
            and actual["reason"] == expected["reason"]
            and not leakage_detected
        )
        if actual["status"] == "denied":
            passed = passed and all(
                actual[key] is None
                for key in ("source_id", "href", "display_label", "page", "section_hint")
            )
        rows.append(
            {
                "case_id": item["case_id"],
                "expected": expected,
                "actual": actual,
                "path_leakage_detected": leakage_detected,
                "passed": passed,
            }
        )
    return rows


def evaluate_real_registry(policy: dict) -> tuple[list[dict], list[str]]:
    from ai_knowledge.application.source_links import SafeCitationLocatorResolver, SourceAccessContext
    from ai_knowledge.models import KnowledgeDocumentVersion

    resolver = SafeCitationLocatorResolver()
    active = {
        row.version_id: row
        for row in KnowledgeDocumentVersion.objects.filter(is_active=True).select_related("document")
    }
    rows = []
    failures = []
    registered_versions = {item["document_version_id"] for item in policy["records"]}
    active_versions = set(active)
    if registered_versions != active_versions:
        failures.append(
            "Registry/active-version mismatch: "
            f"missing={sorted(active_versions - registered_versions)}, "
            f"stale={sorted(registered_versions - active_versions)}"
        )
    for item in policy["records"]:
        version = active.get(item["document_version_id"])
        if version is None:
            continue
        locator = resolver.resolve(
            citation(case_id=f"real:{item['ticker']}", version_id=version.version_id, page_start=1),
            record(item),
            SourceAccessContext(tenant_key=version.document.tenant_key, authenticated=False),
            answer_acceptance=version.answer_acceptance,
        )
        actual = locator.as_dict()
        leakage_detected = contains_leak(actual)
        passed = (
            item["rights_status"] == "pending"
            and version.answer_acceptance == "pending"
            and actual["status"] == "denied"
            and actual["reason"] == "rights_pending"
            and not leakage_detected
            and all(
                actual[key] is None
                for key in ("source_id", "href", "display_label", "page", "section_hint")
            )
        )
        if not passed:
            failures.append(f"Real source policy did not fail closed: {item['ticker']}")
        rows.append(
            {
                "ticker": item["ticker"],
                "document_version_id": item["document_version_id"],
                "rights_status": item["rights_status"],
                "answer_acceptance": version.answer_acceptance,
                "actual_status": actual["status"],
                "actual_reason": actual["reason"],
                "path_leakage_detected": leakage_detected,
                "passed": passed,
            }
        )
    return rows, failures


def main() -> int:
    args = parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings)
    import django

    django.setup()
    policy = json.loads(args.policy.resolve().read_text(encoding="utf-8"))
    judgments = json.loads(args.judgments.resolve().read_text(encoding="utf-8"))
    if policy.get("schema") != "ai-knowledge-source-publication-policy/v1":
        raise ValueError("Unsupported source publication policy schema")
    if judgments.get("schema") != "ai-knowledge-source-link-policy-judgments/v1":
        raise ValueError("Unsupported source-link judgment schema")
    if policy.get("status") != "compliance_pending":
        raise ValueError("This pre-release evaluator expects a compliance-pending registry")

    matrix_rows = evaluate_matrix(judgments)
    real_rows, failures = evaluate_real_registry(policy)
    matrix_failures = [row["case_id"] for row in matrix_rows if not row["passed"]]
    failures.extend(f"Policy matrix failed: {case_id}" for case_id in matrix_failures)
    available_real_count = sum(row["actual_status"] == "available" for row in real_rows)
    path_leakage_count = sum(row["path_leakage_detected"] for row in matrix_rows) + sum(
        row["path_leakage_detected"] for row in real_rows
    )
    if available_real_count:
        failures.append(f"Pending real registry emitted {available_real_count} source links")
    if path_leakage_count:
        failures.append(f"Source-link output leaked {path_leakage_count} source paths")
    result = {
        "schema": "ai-knowledge-source-link-evaluation/v1",
        "evaluation_id": "r2-source-link-acl-gate-20260721-v1",
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "policy_id": policy["policy_id"],
        "policy_status": policy["status"],
        "summary": {
            "matrix_case_count": len(matrix_rows),
            "matrix_pass_count": sum(row["passed"] for row in matrix_rows),
            "real_document_count": len(real_rows),
            "real_document_fail_closed_count": sum(row["passed"] for row in real_rows),
            "available_real_source_link_count": available_real_count,
            "path_leakage_count": path_leakage_count,
            "failure_count": len(failures),
            "hard_zero_passed": len(failures) == 0,
        },
        "matrix_results": matrix_rows,
        "real_registry_results": real_rows,
        "failures": failures,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
