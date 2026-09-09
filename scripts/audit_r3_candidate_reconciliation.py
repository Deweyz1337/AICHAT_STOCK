"""Read-only audit of R3 identity variants and stale coverage groups.

The command emits evidence and safe, human-reviewable next actions.  It does
not import review services, create corrections, approve candidates, delete
pending rows, or modify the database.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

EXPECTED_TICKER_COUNT = 401
DEFAULT_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
DEFAULT_SETTINGS = "config.settings_chat_r2_e2e"
SCHEMA = "ai-knowledge-r3-candidate-reconciliation/v1"
POLICY_VERSION = "r3-candidate-reconciliation-v1"
TARGET_VARIANTS: dict[str, tuple[str, ...]] = {
    "GEX": ("Tuân", "Tuấn"),
    "GTA": ("Xuyến", "Xuyên"),
    "TBC": ("Hải", "Hài"),
    "TNI": ("Hiền", "Hiển"),
    "TSA": ("Trường", "Trưởng"),
}
_HONORIFIC_RE = re.compile(r"(?:ông|bà|mr\.?|ms\.?|mrs\.?)\s+", re.IGNORECASE)


def _json_default(value: Any) -> str:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=_json_default)


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def normalize_source_name(value: str) -> str:
    value = re.sub(r"\*\*|__|<[^>]+>", "", str(value)).strip(" .;:-|()")
    value = _HONORIFIC_RE.sub("", value)
    return " ".join(value.split())


def exact_variant_hits(text: str, variants: Sequence[str]) -> set[str]:
    return {
        variant
        for variant in variants
        if re.search(r"(?<!\w)" + re.escape(variant) + r"(?!\w)", text, re.IGNORECASE)
    }


def source_lines_for_variants(content: str, variants: Sequence[str], *, limit: int = 12) -> list[str]:
    lines = [
        line.strip()
        for line in str(content).splitlines()
        if exact_variant_hits(line, variants)
    ]
    return list(dict.fromkeys(lines))[:limit]


def source_name_from_raw_line(raw_line: str) -> str | None:
    cells = [cell.strip() for cell in str(raw_line).strip().strip("|").split("|")]
    if cells and _HONORIFIC_RE.match(cells[0]):
        return normalize_source_name(cells[0])
    match = _HONORIFIC_RE.search(str(raw_line))
    if match:
        tail = str(raw_line)[match.start() :]
        return normalize_source_name(re.split(r"\s+-\s+|\||\(|\*", tail, maxsplit=1)[0])
    return None


def candidate_snapshot(row: Mapping[str, Any]) -> dict[str, Any]:
    """Return only immutable/source and candidate state needed for re-audit."""

    return {
        "candidate_id": str(row.get("candidate_id", "")),
        "subject_id": str(row.get("subject_id", "")),
        "predicate": str(row.get("predicate", "")),
        "object_id": str(row.get("object_id", "")),
        "reporting_period_end": row.get("reporting_period_end", row.get("period")),
        "reporting_period_start": row.get("reporting_period_start"),
        "valid_from": row.get("valid_from"),
        "valid_to": row.get("valid_to"),
        "review_status": str(row.get("review_status", row.get("review", ""))),
        "graph_eligible": bool(row.get("graph_eligible", row.get("eligible", False))),
        "ineligibility_code": str(row.get("ineligibility_code", row.get("ineligibility", ""))),
        "attributes": row.get("attributes", row.get("attrs", {})) or {},
        "source_version_id": str(row.get("source_version_id", row.get("version_id", row.get("version", "")))),
        "source_chunk_id": str(row.get("source_chunk_id", row.get("chunk_id", ""))),
        "source_chunk_sha256": str(row.get("source_chunk_sha256", row.get("chunk_sha256", ""))),
    }


def reconciliation_fingerprint(row: Mapping[str, Any], *, policy_version: str = POLICY_VERSION) -> str:
    return sha256_json({"policy_version": policy_version, "candidate": candidate_snapshot(row)})


def classify_source_variant_case(
    records: Sequence[Mapping[str, Any]],
    *,
    source_literal_variants: Iterable[str] = (),
) -> str:
    """Classify without treating accent folding as proof of identity.

    A raw line missing from its chunk is extraction-stale.  Multiple literal
    names for one entity inside one source version indicate a possible merge.
    Otherwise, distinct source literals for one entity across periods are only
    a cross-period spelling disagreement; no canonical rename is implied.
    """

    if any(
        row.get("raw_line")
        and str(row["raw_line"]) not in str(row.get("source_content", ""))
        for row in records
    ):
        return "rawextraction_stale"
    computed_hash_mismatch = any(
        row.get("source_content") is not None
        and row.get("source_chunk_sha256")
        and hashlib.sha256(str(row["source_content"]).encode("utf-8")).hexdigest()
        != str(row["source_chunk_sha256"])
        for row in records
    )
    if computed_hash_mismatch:
        return "rawextraction_stale"

    by_version: defaultdict[tuple[str, str], set[str]] = defaultdict(set)
    by_entity: defaultdict[str, set[str]] = defaultdict(set)
    for row in records:
        raw_name = source_name_from_raw_line(str(row.get("raw_line", "")))
        if raw_name:
            by_version[(str(row.get("source_version_id", row.get("version_id", ""))), str(row.get("source_chunk_id", row.get("chunk_id", ""))))].add(raw_name)
            by_entity[str(row.get("object_id", row.get("entity_id", "")))].add(raw_name)
    if any(len(names) > 1 for names in by_version.values()):
        return "incorrect_entity_merge"
    if any(len(names) > 1 for names in by_entity.values()) and len(set(source_literal_variants)) > 1:
        return "cross_period_source_spelling_disagreement"
    if records and source_literal_variants:
        return "cross_period_source_spelling_disagreement"
    return "unresolved_identity_case"


def safe_actions_for_case(case: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Build review-only actions; never emit canonical-name writes or approval."""

    classification = str(case.get("classification", ""))
    candidate_ids = [str(value) for value in case.get("candidate_ids", [])]
    actions: list[dict[str, Any]] = []
    if classification in {"cross_period_source_spelling_disagreement", "cross_period_source_spelling_disagreement"}:
        actions.append({
            "action": "source_local_identity_review",
            "candidate_ids": candidate_ids,
            "command": "review_graph_candidate <candidate_id> rejected --reviewer <human> --reason-code source_local_spelling_disagreement --reason <source-specific rationale> --artifact <immutable artifact>",
            "guard": "manual decision required; do not rename shared accepted entity",
        })
    elif classification == "incorrect_entity_merge":
        actions.append({
            "action": "candidate_identity_merge_review",
            "candidate_ids": candidate_ids,
            "command": "review_graph_candidate <candidate_id> rejected --reviewer <human> --reason-code possible_entity_merge --reason <source-specific rationale> --artifact <immutable artifact>",
            "guard": "manual decision required; correction API must append a candidate correction only after exact source-local proof",
        })
    elif classification == "rawextraction_stale":
        actions.append({
            "action": "stale_candidate_review",
            "candidate_ids": candidate_ids,
            "command": "review_graph_candidate <candidate_id> rejected --reviewer <human> --reason-code stale_source_extraction --reason <source-specific rationale> --artifact <immutable artifact>",
            "guard": "do not delete pending rows or bulk-reconcile coverage",
        })
    else:
        actions.append({
            "action": "manual_investigation_required",
            "candidate_ids": candidate_ids,
            "command": None,
            "guard": "not source-local exact; no mutation is safe",
        })
    return actions


def _proof(row: Any, variants: Sequence[str]) -> dict[str, Any]:
    content = str(row.source_chunk.content)
    attrs = row.attributes if isinstance(row.attributes, dict) else {}
    raw_line = str(attrs.get("raw_line", ""))
    computed = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return {
        "candidate_id": str(row.id),
        "entity_id": str(row.object_id),
        "entity_canonical_name_observed": row.object.canonical_name,
        "predicate": row.predicate,
        "reporting_period_end": row.reporting_period_end.isoformat() if row.reporting_period_end else None,
        "source_version_id": row.source_version.version_id,
        "source_version_sha256": row.source_version.source_sha256,
        "source_chunk_id": row.source_chunk.chunk_id,
        "source_chunk_content_sha256": row.source_chunk.content_sha256,
        "source_chunk_hash_verified": computed == row.source_chunk.content_sha256,
        "raw_line": raw_line,
        "raw_line_present_in_chunk": bool(raw_line and raw_line in content),
        "source_variant_hits": sorted(exact_variant_hits(content, variants)),
        "source_lines": source_lines_for_variants(content, variants),
        "review_status": row.review_status,
        "graph_eligible": row.graph_eligible,
        "ineligibility_code": row.ineligibility_code,
        "candidate_fingerprint": reconciliation_fingerprint({
            "candidate_id": row.id,
            "subject_id": row.subject_id,
            "predicate": row.predicate,
            "object_id": row.object_id,
            "reporting_period_end": row.reporting_period_end,
            "valid_from": row.valid_from,
            "valid_to": row.valid_to,
            "review_status": row.review_status,
            "graph_eligible": row.graph_eligible,
            "ineligibility_code": row.ineligibility_code,
            "attributes": attrs,
            "source_version_id": row.source_version.version_id,
            "source_chunk_id": row.source_chunk.chunk_id,
            "source_chunk_sha256": row.source_chunk.content_sha256,
        }),
    }


def _target_cases(alias: str, corpus_id: str, tenant_key: str) -> list[dict[str, Any]]:
    from ai_knowledge.models import KnowledgeRelationCandidate, KnowledgeChunk

    cases: list[dict[str, Any]] = []
    for ticker, variants in TARGET_VARIANTS.items():
        rows = list(
            KnowledgeRelationCandidate.objects.using(alias)
            .filter(tenant_key=tenant_key, corpus_id=corpus_id, source_version__document__ticker=ticker)
            .select_related("object", "source_version", "source_chunk", "source_version__document")
            .order_by("reporting_period_end", "source_version_id", "id")
        )
        relevant = [
            row for row in rows
            if exact_variant_hits(row.object.canonical_name, variants)
            or exact_variant_hits(str((row.attributes or {}).get("raw_line", "")), variants)
        ]
        by_entity: defaultdict[str, list[Any]] = defaultdict(list)
        for row in relevant:
            by_entity[str(row.object_id)].append(row)
        for entity_id, entity_rows in sorted(by_entity.items()):
            literals = sorted({normalize_source_name(source_name_from_raw_line(str((r.attributes or {}).get("raw_line", ""))) or "") for r in entity_rows if source_name_from_raw_line(str((r.attributes or {}).get("raw_line", "")))})
            source_hits: set[str] = set()
            for chunk in KnowledgeChunk.objects.using(alias).filter(
                version__document__ticker=ticker,
                version__document__corpus_id=corpus_id,
            ).only("chunk_id", "content", "content_sha256"):
                source_hits.update(exact_variant_hits(chunk.content, variants))
            proofs = [_proof(row, variants) for row in entity_rows]
            classification = classify_source_variant_case(
                [
                    {
                        "candidate_id": p["candidate_id"],
                        "object_id": p["entity_id"],
                        "source_version_id": p["source_version_id"],
                        "source_chunk_id": p["source_chunk_id"],
                        "source_chunk_sha256": p["source_chunk_content_sha256"],
                        "raw_line": p["raw_line"],
                        "source_content": next((r.source_chunk.content for r in entity_rows if str(r.id) == p["candidate_id"]), ""),
                    }
                    for p in proofs
                ],
                source_literal_variants=source_hits,
            )
            case = {
                "case_id": "identity-" + sha256_json({"ticker": ticker, "entity_id": entity_id, "candidate_ids": [p["candidate_id"] for p in proofs]})[:20],
                "ticker": ticker,
                "entity_id": entity_id,
                "entity_canonical_name": entity_rows[0].object.canonical_name,
                "source_literal_variants": literals,
                "source_variant_hits": sorted(source_hits),
                "classification": classification,
                "candidate_ids": [p["candidate_id"] for p in proofs],
                "fingerprint": sha256_json({"policy_version": POLICY_VERSION, "proofs": proofs}),
                "proof": proofs,
            }
            case["safe_actions"] = safe_actions_for_case(case)
            cases.append(case)
    return cases


def _coverage_mismatches(alias: str, corpus_id: str, tenant_key: str) -> list[dict[str, Any]]:
    from django.db.models import Count
    from ai_knowledge.models import KnowledgeRelationCandidate, KnowledgeRelationSetCoverage

    base = {"tenant_key": tenant_key, "corpus_id": corpus_id}
    grouped = KnowledgeRelationCandidate.objects.using(alias).filter(**base).values(
        "subject_id", "predicate", "reporting_period_end"
    ).annotate(candidate_count=Count("id"))
    coverage = {
        (str(row["subject_id"]), row["predicate"], str(row["reporting_period_end"])): row
        for row in KnowledgeRelationSetCoverage.objects.using(alias).filter(**base).values(
            "id", "subject_id", "predicate", "reporting_period_end", "extracted_cardinality", "expected_cardinality", "review_status", "completeness_status", "evidence"
        )
    }
    rows: list[dict[str, Any]] = []
    for group in grouped:
        key = (str(group["subject_id"]), group["predicate"], str(group["reporting_period_end"]))
        row = coverage.get(key)
        if row is None or row["extracted_cardinality"] != group["candidate_count"]:
            evidence = row.get("evidence") if row else []
            rows.append({
                "case_id": "coverage-" + sha256_json({"corpus_id": corpus_id, "key": key})[:20],
                "classification": "coverage_cardinality_mismatch",
                "primary_root_cause": "stale_candidates",
                "subject_id": key[0],
                "predicate": key[1],
                "reporting_period_end": key[2],
                "coverage_id": str(row["id"]) if row else None,
                "candidate_count": group["candidate_count"],
                "coverage_extracted_cardinality": row["extracted_cardinality"] if row else None,
                "coverage_expected_cardinality": row["expected_cardinality"] if row else None,
                "coverage_review_status": row["review_status"] if row else None,
                "coverage_completeness_status": row["completeness_status"] if row else None,
                "coverage_evidence_candidate_ids": sorted({str(item.get("candidate_id")) for item in evidence if isinstance(item, dict) and item.get("candidate_id")}),
                "safe_actions": [{
                    "action": "coverage_review_required",
                    "command": "review_graph_coverage <coverage_id> rejected --reviewer <human> --reason-code stale_candidate_coverage_mismatch --reason <reconcile exact source groups> --artifact <immutable artifact>",
                    "guard": "do not delete obsolete pending candidates or bulk-update expected cardinality",
                }],
            })
    return rows


def audit_database(*, alias: str, corpus_id: str, tenant_key: str) -> dict[str, Any]:
    from django.db import connections
    from ai_knowledge.models import KnowledgeDocument, KnowledgeRelationCandidate, KnowledgeRelationSetCoverage

    connection = connections[alias]
    connection.ensure_connection()
    with connection.cursor() as cursor:
        cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    ticker_count = KnowledgeDocument.objects.using(alias).filter(tenant_key=tenant_key, corpus_id=corpus_id).values("ticker").distinct().count()
    candidate_count = KnowledgeRelationCandidate.objects.using(alias).filter(tenant_key=tenant_key, corpus_id=corpus_id).count()
    coverage_count = KnowledgeRelationSetCoverage.objects.using(alias).filter(tenant_key=tenant_key, corpus_id=corpus_id).count()
    identity_cases = _target_cases(alias, corpus_id, tenant_key)
    mismatches = _coverage_mismatches(alias, corpus_id, tenant_key)
    return {
        "schema": SCHEMA,
        "mode": "dry_run",
        "scope": {"tenant_key": tenant_key, "corpus_id": corpus_id, "ticker_count": ticker_count, "expected_ticker_count": EXPECTED_TICKER_COUNT},
        "counts": {
            "tickers_scanned": ticker_count,
            "candidate_rows_scanned": candidate_count,
            "coverage_rows_scanned": coverage_count,
            "identity_cases": len(identity_cases),
            "coverage_mismatches": len(mismatches),
            "safe_actions": sum(len(case["safe_actions"]) for case in identity_cases) + sum(len(case["safe_actions"]) for case in mismatches),
        },
        "identity_cases": identity_cases,
        "coverage_mismatches": mismatches,
        "safety": {"database_writes": False, "approvals": False, "canonical_entity_overwrites": False, "bulk_deletes": False},
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-id", default=os.getenv("AI_KNOWLEDGE_CORPUS_ID", DEFAULT_CORPUS_ID))
    parser.add_argument("--tenant-key", default="public")
    parser.add_argument("--settings-module", default=DEFAULT_SETTINGS)
    parser.add_argument("--database-alias", default="knowledge")
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings_module)
    import django

    django.setup()
    result = audit_database(alias=args.database_alias, corpus_id=args.corpus_id, tenant_key=args.tenant_key)
    encoded = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, default=_json_default) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.output.exists():
            raise RuntimeError(f"refusing to overwrite existing audit artifact: {args.output}")
        args.output.write_text(encoded, encoding="utf-8", newline="\n")
    print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
