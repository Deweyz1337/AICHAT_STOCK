"""Read-only source review of R3 identity-root cases.

This compiler compares identifier history in the existing R3 queue with the
actual local Markdown chunks.  It emits evidence and human-reviewable draft
plans only; it never approves, rejects, edits entities, or writes the DB.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

DEFAULT_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
DEFAULT_QUEUE = REPO_ROOT / "output/ai_chat_eval/r3_review_queue_20260909T_final_context_registry.json"
DEFAULT_SETTINGS = "config.settings_chat_r2_e2e"
SCHEMA = "ai-knowledge-r3-identity-source-review/v1"
POLICY_VERSION = "r3-identity-source-review-v1"
_TAX_CODE_RE = re.compile(r"(?<!\d)(\d{10,14})(?!\d)")


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def normalize_name(value: str) -> str:
    value = re.sub(r"\*+|<[^>]+>", "", str(value)).strip(" .;:-|()")
    value = re.sub(r"^(?:ông|bà|mr\.?|ms\.?|mrs\.?)\s+", "", value, flags=re.IGNORECASE)
    return " ".join(value.casefold().split())


def identifier_history_classification(records: list[dict[str, Any]]) -> str:
    """Classify identifiers without treating differing numbers as a merge."""

    if not records:
        return "identifier_evidence_missing"
    if any(not record["ticker_matches"] or not record["company_name"] for record in records):
        return "issuer_metadata_conflict"
    codes = {record["tax_code"] for record in records if record["tax_code"]}
    if not codes:
        return "identifier_evidence_missing"
    if all(record["tax_code_hits"] for record in records) and len(codes) == 1:
        return "identifier_history_consistent"
    linked_history = any(
        len(record["source_codes"]) > 1
        and any("thay đổi" in line.casefold() or "thay doi" in line.casefold() for line in record["tax_code_lines"])
        for record in records
    )
    if len(codes) > 1 and linked_history and all(record["tax_code_hits"] for record in records):
        return "administrative_identifier_history"
    if len(codes) > 1 and all(record["tax_code_hits"] for record in records):
        return "explicit_identifier_conflict"
    return "identifier_evidence_incomplete"


def _parser_content(chunk: Any) -> str:
    return f"## {chunk.section_path}\n{chunk.content}" if chunk.section_path else chunk.content


def _relation_source_proof(rows: list[Any]) -> dict[str, Any]:
    from ai_knowledge.application.graph_staging import extract_relation_rows
    from ai_knowledge.application.role_date_reconciliation import unicode_person_identity

    if not rows:
        return {"verified": False, "reason": "no_candidate_rows"}
    by_chunk: defaultdict[str, list[Any]] = defaultdict(list)
    for row in rows:
        by_chunk[str(row.source_chunk_id)].append(row)
    if len(by_chunk) != 1:
        return {"verified": False, "reason": "candidate_rows_span_multiple_chunks"}
    chunk_rows = rows[0].source_chunk
    parsed = [r for r in extract_relation_rows(_parser_content(chunk_rows)) if r.predicate == rows[0].predicate]
    matches = []
    for row in rows:
        raw_line = str((row.attributes or {}).get("raw_line", ""))
        exact = [
            parsed_row for parsed_row in parsed
            if parsed_row.raw_line == raw_line
            and unicode_person_identity(parsed_row.object_name) == unicode_person_identity(row.object.canonical_name)
        ]
        if len(exact) != 1 or raw_line not in chunk_rows.content:
            return {"verified": False, "reason": "candidate_raw_line_not_unique_exact_parser_row"}
        matches.append({
            "candidate_id": str(row.id),
            "object_id": str(row.object_id),
            "object_name": row.object.canonical_name,
            "raw_line": raw_line,
        })
    if len(parsed) != len(rows) or len({item["object_id"] for item in matches}) != len(matches):
        return {"verified": False, "reason": "parser_roster_count_or_identity_mismatch"}
    return {
        "verified": True,
        "chunk_id": chunk_rows.chunk_id,
        "chunk_content_sha256": chunk_rows.content_sha256,
        "candidate_count": len(rows),
        "literal_rows": len(parsed),
        "rows": matches,
    }


def _load_queue(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise ValueError("invalid R3 queue artifact")
    return payload


def review_database(*, queue: dict[str, Any], alias: str, corpus_id: str, tenant_key: str, ticker: str | None = None) -> dict[str, Any]:
    from django.db import connections
    from ai_knowledge.models import KnowledgeDocument, KnowledgeRelationCandidate, KnowledgeRelationSetCoverage

    connection = connections[alias]
    connection.ensure_connection()
    with connection.cursor() as cursor:
        cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")

    identity_cases = [
        case for case in queue["cases"]
        if case.get("primary_root_cause") == "identity_conflict"
        and (ticker is None or case.get("ticker") == ticker)
    ]
    tickers = sorted({str(case.get("ticker")) for case in identity_cases})
    matrix: list[dict[str, Any]] = []
    draft_plans: list[dict[str, Any]] = []
    classification_counts: Counter[str] = Counter()
    for symbol in tickers:
        documents = KnowledgeDocument.objects.using(alias).filter(
            tenant_key=tenant_key, corpus_id=corpus_id, ticker=symbol,
        ).prefetch_related("versions__chunks").order_by("period_end")
        records: list[dict[str, Any]] = []
        for document in documents:
            for version in document.versions.all():
                metadata = version.source_metadata if isinstance(version.source_metadata, dict) else {}
                tax_code = str(metadata.get("tax_code") or "").strip()
                tax_lines: list[dict[str, Any]] = []
                source_codes: set[str] = set()
                for chunk in version.chunks.all():
                    for line in chunk.content.splitlines():
                        codes = set(_TAX_CODE_RE.findall(line))
                        if codes:
                            source_codes.update(codes)
                        if tax_code and tax_code in codes:
                            tax_lines.append({"chunk_id": chunk.chunk_id, "chunk_content_sha256": chunk.content_sha256, "raw_line": line.strip()})
                records.append({
                    "period_end": document.period_end.isoformat(),
                    "version_id": version.version_id,
                    "source_sha256": version.source_sha256,
                    "content_sha256": version.content_sha256,
                    "tax_code": tax_code,
                    "source_codes": sorted(source_codes),
                    "tax_code_hits": tax_lines,
                    "tax_code_lines": [item["raw_line"] for item in tax_lines],
                    "company_name": str(metadata.get("company_name") or ""),
                    "ticker_matches": str(metadata.get("ticker") or "").strip().upper() == symbol,
                })
        classification = identifier_history_classification(records)
        classification_counts[classification] += 1
        symbol_cases = [case for case in identity_cases if case.get("ticker") == symbol]
        relation_candidates = list(KnowledgeRelationCandidate.objects.using(alias).filter(
            tenant_key=tenant_key, corpus_id=corpus_id,
            source_version__document__ticker=symbol,
            predicate__in={str(case.get("predicate")) for case in symbol_cases},
        ).select_related("object", "source_chunk", "source_version").order_by(
            "source_version_id", "predicate", "reporting_period_end", "id"
        ))
        relation_by_key: defaultdict[tuple[str, str, str], list[Any]] = defaultdict(list)
        for candidate in relation_candidates:
            relation_by_key[(
                candidate.source_version.version_id,
                candidate.predicate,
                str(candidate.reporting_period_end),
            )].append(candidate)
        symbol_matrix = {
            "ticker": symbol,
            "classification": classification,
            "identifier_history": [
                {key: record[key] for key in ("period_end", "version_id", "source_sha256", "content_sha256", "tax_code", "source_codes", "tax_code_hits", "company_name", "ticker_matches")}
                for record in records
            ],
            "identity_case_count": len(symbol_cases),
            "relation_sets": [],
        }
        for case in symbol_cases:
            version_id = str(case.get("version_id"))
            predicate = str(case.get("predicate"))
            period = case.get("reporting_period_end")
            rows = relation_by_key.get((version_id, predicate, str(period)), [])
            proof = _relation_source_proof(rows)
            coverage = KnowledgeRelationSetCoverage.objects.using(alias).filter(
                tenant_key=tenant_key, corpus_id=corpus_id, subject_id=rows[0].subject_id if rows else None,
                predicate=predicate, reporting_period_end=period,
            ).first() if rows else None
            relation = {
                "case_id": case.get("case_id"),
                "case_key": case.get("case_key"),
                "version_id": version_id,
                "predicate": predicate,
                "reporting_period_end": period,
                "secondary_blockers": case.get("secondary_blockers", []),
                "source_relation_proof": proof,
                "coverage": {
                    "coverage_id": str(coverage.id) if coverage else None,
                    "expected_cardinality": coverage.expected_cardinality if coverage else None,
                    "extracted_cardinality": coverage.extracted_cardinality if coverage else None,
                    "review_status": coverage.review_status if coverage else None,
                    "completeness_status": coverage.completeness_status if coverage else None,
                },
                "reviewability": "draft_plan_candidate" if classification in {"administrative_identifier_history", "identifier_history_consistent"} and proof.get("verified") else "not_actionable",
            }
            symbol_matrix["relation_sets"].append(relation)
            if relation["reviewability"] == "draft_plan_candidate":
                draft_plans.append({
                    "schema": "ai-knowledge-graph-review-plan/v1",
                    "draft_status": "DRAFT_PENDING_HUMAN_APPROVAL",
                    "automatic_approval": False,
                    "ticker": symbol,
                    "case_id": case.get("case_id"),
                    "case_key": case.get("case_key"),
                    "identity_classification": classification,
                    "identity_evidence": records,
                    "relation_set": relation,
                    "next_action": "human_validate_identity_history_and_relation_roster_then_apply_existing_review_workflow",
                    "guard": "do_not_change_shared_entity_canonical_name_or_approve_automatically",
                })
        matrix.append(symbol_matrix)
    result = {
        "schema": SCHEMA,
        "policy_version": POLICY_VERSION,
        "mode": "dry_run",
        "scope": {
            "tenant_key": tenant_key,
            "corpus_id": corpus_id,
            "identity_root_case_count": len(identity_cases),
            "identity_root_ticker_count": len(tickers),
            "all401_queue_ticker_count": queue.get("scope", {}).get("ticker_count"),
        },
        "input_provenance": {
            "queue_path": str(DEFAULT_QUEUE),
            "queue_sha256": sha256_json(queue),
        },
        "bhn_priority": next((item for item in matrix if item["ticker"] == "BHN"), None),
        "summary": {
            "classifications": dict(sorted(classification_counts.items())),
            "relation_sets_draft_plan_candidates": len(draft_plans),
            "automatic_approvals": 0,
            "database_writes": False,
            "web_or_bai_calls": False,
        },
        "evidence_matrix": matrix,
        "draft_plans": draft_plans,
    }
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    parser.add_argument("--corpus-id", default=DEFAULT_CORPUS_ID)
    parser.add_argument("--tenant-key", default="public")
    parser.add_argument("--settings-module", default=DEFAULT_SETTINGS)
    parser.add_argument("--database-alias", default="knowledge")
    parser.add_argument("--ticker")
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings_module)
    import django

    django.setup()
    queue = _load_queue(args.queue)
    result = review_database(queue=queue, alias=args.database_alias, corpus_id=args.corpus_id, tenant_key=args.tenant_key, ticker=args.ticker)
    encoded = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n"
    if args.output.exists():
        raise RuntimeError(f"refusing to overwrite existing review artifact: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(encoded, encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
