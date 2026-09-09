"""Prepare individual, non-applicable identity/source-gate draft artifacts.

The output intentionally uses a draft-only schema rather than the live gate
review schema. Existing review commands must reject these files until main
manually inspects and recreates approved artifacts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
SCRIPTS_DIR = REPO_ROOT / "scripts"
for path in (BACKEND_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

DRAFT_SCHEMA = "ai-knowledge-r3-governance-gate-draft/v1"
EXPECTED_DB_HOST = "127.0.0.1"
EXPECTED_DB_PORT = "15434"
EXPECTED_DB_NAME = "tradingweb_knowledge_r2_evaluation_1103_20260829"
EXPECTED_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
TARGETS: Mapping[str, Mapping[str, str]] = {
    "CHP": {
        "version_id": "sha256:f45b67e3539e4cd475094e97e0ad5241ac536ae9a3721ee12ce1fccd78162950",
        "period": "2025-12-31",
    },
    "VID": {
        "version_id": "sha256:13363759c447a2c4b036da101d3894bd917dd1145ea908f321388d0d0fd7ac34",
        "period": "2024-12-31",
    },
    "SVT": {
        "version_id": "sha256:3facadae8c59d546ed16b77ae480181e4c05df530c091e31962c506e39609ef3",
        "period": "2024-12-31",
    },
    "DLG": {
        "version_id": "sha256:3e5988008139f788026ea78b55c9085370ab3938d5c4c5c7ddcbf98d9b7eebc8",
        "period": "2025-12-31",
    },
    "MHC": {
        "version_id": "sha256:de9bd6194b04f838656ead6cab1f15e0523e18607419968bcf202df75dd84379",
        "period": "2024-12-31",
    },
}
VIETNAM_TZ = timezone(timedelta(hours=7))
DEFAULT_OUTPUT_DIR = Path("output/ai_chat_eval/r3_governance_gate_drafts_20260909")
KNOWN_AS_OF = "2026-09-09T23:59:59+07:00"
_DATE_RE = re.compile(r"(?<!\d)(?P<day>\d{1,2})[/-](?P<month>\d{1,2})[/-](?P<year>20\d{2})(?!\d)")
_HONORIFIC_RE = re.compile(r"^(?:ông|bà|mr\.?|ms\.?|mrs\.?)\s+", re.IGNORECASE)


def strict_name(value: str) -> str:
    value = re.sub(r"\*\*|__", "", str(value)).strip(" .;:-")
    value = _HONORIFIC_RE.sub("", value)
    return " ".join(value.casefold().split())


def _json_bytes(value: Mapping[str, Any]) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_json_bytes(value))


def _fresh_directory(path: Path) -> None:
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise RuntimeError(f"output directory must be new or empty: {path}")
    path.mkdir(parents=True, exist_ok=True)


def _raw_line(candidate: Any) -> str:
    attrs = candidate.attributes if isinstance(candidate.attributes, dict) else {}
    return str(attrs.get("raw_line") or "")


def _role(candidate: Any) -> str:
    attrs = candidate.attributes if isinstance(candidate.attributes, dict) else {}
    for key in ("role", "qualifier", "relation_role", "position"):
        if attrs.get(key):
            return str(attrs[key]).strip()
    cells = [cell.strip() for cell in _raw_line(candidate).strip().strip("|").split("|")]
    return cells[1] if len(cells) == 2 else ""


def _latest_gate(version: Any, gate: str, alias: str) -> Any:
    from ai_knowledge.models import KnowledgeGraphSourceGateDecision

    return (
        KnowledgeGraphSourceGateDecision.objects.using(alias)
        .filter(version=version, gate=gate)
        .order_by("-created_at", "-id")
        .first()
    )


def _first_page_evidence(version: Any, alias: str) -> dict[str, Any]:
    from ai_knowledge.models import KnowledgeChunk

    page = (
        KnowledgeChunk.objects.using(alias)
        .filter(version=version, ordinal=0)
        .only("chunk_id", "ordinal", "page_start", "page_end", "content", "content_sha256")
        .first()
    )
    if page is None:
        raise RuntimeError(f"first source page missing for {version.document.ticker}")
    content = str(page.content)
    metadata_name = str(version.source_metadata.get("company_name") or "") if isinstance(version.source_metadata, dict) else ""
    ticker = str(version.document.ticker)
    lines = [
        line.strip()
        for line in content.splitlines()
        if line.strip() and (
            ticker in line.upper()
            or (metadata_name and strict_name(metadata_name) in strict_name(line))
            or "năm tài chính kết thúc" in line.casefold()
            or "year ended" in line.casefold()
            or "31/12/" in line
            or "31 tháng 12 năm" in line.casefold()
        )
    ]
    return {
        "chunk_id": str(page.chunk_id),
        "ordinal": int(page.ordinal),
        "page_start": page.page_start,
        "page_end": page.page_end,
        "content_sha256": str(page.content_sha256),
        "content_hash_verified": hashlib.sha256(content.encode("utf-8")).hexdigest() == str(page.content_sha256),
        "issuer_metadata_name": metadata_name,
        "issuer_ticker": ticker,
        "issuer_period_evidence_lines": list(dict.fromkeys(lines))[:20],
    }


def _source_draft(
    record: Mapping[str, Any],
    version: Any,
    gate: str,
    *,
    disclosure_date: date,
    reviewer_id: str,
    first_page: Mapping[str, Any],
) -> dict[str, Any]:
    source = record["source_evidence"]
    payload: dict[str, Any] = {
        "schema": DRAFT_SCHEMA,
        "artifact_kind": "source_gate_draft",
        "proposal_status": "draft_not_approved",
        "gate": gate,
        "target_id": str(version.version_id),
        "proposed_decision": "accepted",
        "reviewer_id": reviewer_id,
        "known_as_of": KNOWN_AS_OF,
        "source_version_id": str(version.version_id),
        "ticker": str(version.document.ticker),
        "reporting_period_end": record["reporting_period_end"],
        "official_url": source["official_url"],
        "official_known_as_of": datetime.combine(
            disclosure_date, time(23, 59, 59, 999999), tzinfo=VIETNAM_TZ
        ).isoformat(),
        "evidence_artifacts": [
            source["official_url"],
            source["roster_official_url"],
            f"urn:local-md:chunk:{first_page['chunk_id']}",
        ],
        "source_snapshot": {
            "source_file": record["source_file"],
            "disclosure_chunk_id": source["disclosure_chunk_id"],
            "disclosure_sentence": source["disclosure_sentence"],
            "publication_date": source["publication_date"],
            "roster_chunk_id": source["roster_chunk_id"],
            "roster_content_sha256": source["roster_content_sha256"],
            "first_page": dict(first_page),
        },
        "rights_policy": "approved-test" if gate == "rights" else None,
        "rights_scope": "local-development-only" if gate == "rights" else None,
        "draft_reason": (
            "Explicit source-local disclosure date and exact source snapshot are present; "
            "main must inspect before creating a live temporal gate decision."
            if gate == "temporal"
            else "User-authorized approved-test rights scope; main must inspect before creating a live rights gate decision."
        ),
        "db_write_performed": False,
        "external_ai_called": False,
    }
    return payload


def _identity_draft(
    *,
    record: Mapping[str, Any],
    version: Any,
    candidate: Any,
    entity: Any,
    kind: str,
    first_page: Mapping[str, Any],
    reviewer_id: str,
) -> dict[str, Any]:
    source = record["source_evidence"]
    return {
        "schema": DRAFT_SCHEMA,
        "artifact_kind": "identity_draft",
        "proposal_status": "draft_not_approved",
        "identity_scope": kind,
        "target_id": str(entity.id),
        "proposed_decision": "accepted",
        "reviewer_id": reviewer_id,
        "known_as_of": KNOWN_AS_OF,
        "ticker": str(version.document.ticker),
        "source_version_id": str(version.version_id),
        "candidate_id": str(candidate.id) if candidate is not None else None,
        "entity_type": str(entity.entity_type),
        "entity_current_review_status": str(entity.review_status),
        "entity_display_name": str(entity.canonical_name),
        "strict_normalized_entity_name": strict_name(str(entity.canonical_name)),
        "issuer_metadata_name": (
            str(version.source_metadata.get("company_name") or "")
            if isinstance(version.source_metadata, dict)
            else ""
        ),
        "source_snapshot": {
            "disclosure_chunk_id": source["disclosure_chunk_id"],
            "roster_chunk_id": source["roster_chunk_id"],
            "roster_content_sha256": source["roster_content_sha256"],
            "first_page": dict(first_page),
            "raw_line": _raw_line(candidate) if candidate is not None else None,
            "role_literal": _role(candidate) if candidate is not None else None,
            "candidate_display_name": str(candidate.object.canonical_name) if candidate is not None else None,
            "candidate_strict_normalized_name": strict_name(str(candidate.object.canonical_name)) if candidate is not None else None,
        },
        "evidence_artifacts": [
            source["official_url"],
            source["roster_official_url"],
            f"urn:local-md:chunk:{first_page['chunk_id']}",
        ],
        "draft_reason": (
            "Source-local identity context only; main must inspect the exact Unicode-preserving "
            "display name and issuer scope before any identity decision."
        ),
        "db_write_performed": False,
        "external_ai_called": False,
    }


def prepare(records: Mapping[str, Mapping[str, Any]], alias: str, output_dir: Path, reviewer_id: str) -> dict[str, Any]:
    from ai_knowledge.models import KnowledgeDocumentVersion, KnowledgeRelationCandidate

    _fresh_directory(output_dir)
    identity_dir = output_dir / "identity"
    source_dir = output_dir / "source_gates"
    identity_dir.mkdir()
    source_dir.mkdir()
    identity_actions: list[str] = []
    issuer_actions: list[str] = []
    source_actions: list[str] = []
    first_pages: dict[str, Any] = {}
    for ticker, target in TARGETS.items():
        record = records[ticker]
        version = (
            KnowledgeDocumentVersion.objects.using(alias)
            .select_related("document")
            .get(version_id=target["version_id"], document__ticker=ticker)
        )
        first_page = _first_page_evidence(version, alias)
        first_pages[ticker] = first_page
        candidate_ids = {
            str(row["candidate_id"])
            for row in record["candidates"]
            if str(row["candidate_id"]) not in {
                str(item["candidate_id"]) for item in record["pending_only_exclusions"]
            }
        }
        candidates = list(
            KnowledgeRelationCandidate.objects.using(alias)
            .select_related("object", "subject")
            .filter(id__in=sorted(candidate_ids), source_version=version, predicate="HAS_EXECUTIVE")
            .order_by("id")
        )
        if len(candidates) != len(candidate_ids):
            raise RuntimeError(f"remaining candidate set changed for {ticker}")
        for candidate in candidates:
            payload = _identity_draft(
                record=record,
                version=version,
                candidate=candidate,
                entity=candidate.object,
                kind="executive_candidate_context",
                first_page=first_page,
                reviewer_id=reviewer_id,
            )
            path = identity_dir / f"{ticker}-candidate-{candidate.id}.json"
            _write_json(path, payload)
            identity_actions.append(str(path.resolve()))
        subjects = {candidate.subject for candidate in candidates}
        for subject in sorted(subjects, key=lambda entity: str(entity.id)):
            if str(subject.review_status) != "pending":
                continue
            payload = _identity_draft(
                record=record,
                version=version,
                candidate=None,
                entity=subject,
                kind="pending_issuer_only",
                first_page=first_page,
                reviewer_id=reviewer_id,
            )
            path = identity_dir / f"{ticker}-issuer-{subject.id}.json"
            _write_json(path, payload)
            issuer_actions.append(str(path.resolve()))
        publication_date = date.fromisoformat(str(record["source_evidence"]["publication_date"]))
        for gate in ("temporal", "rights"):
            latest = _latest_gate(version, gate, alias)
            if latest is not None and str(latest.decision) == "accepted":
                continue
            if latest is not None and str(latest.decision) != "pending":
                continue
            payload = _source_draft(
                record,
                version,
                gate,
                disclosure_date=publication_date,
                reviewer_id=reviewer_id,
                first_page=first_page,
            )
            path = source_dir / f"{ticker}-{gate}-{version.version_id.removeprefix('sha256:')}.json"
            _write_json(path, payload)
            source_actions.append(str(path.resolve()))
    result = {
        "schema": DRAFT_SCHEMA,
        "proposal_status": "draft_not_approved",
        "reviewer_id": reviewer_id,
        "known_as_of": KNOWN_AS_OF,
        "corpus_id": EXPECTED_CORPUS_ID,
        "db_write_performed": False,
        "external_ai_called": False,
        "identity_candidate_context_draft_count": len(identity_actions),
        "unique_identity_target_count": len({
            json.loads(Path(path).read_text(encoding="utf-8"))["target_id"]
            for path in identity_actions
        }),
        "pending_issuer_identity_draft_count": len(issuer_actions),
        "pending_source_gate_draft_count": len(source_actions),
        "identity_draft_files": identity_actions,
        "issuer_identity_draft_files": issuer_actions,
        "source_gate_draft_files": source_actions,
        "first_page_evidence": first_pages,
        "note": "These files are draft-only and intentionally incompatible with live gate-review commands.",
    }
    _write_json(output_dir / "readiness.json", result)
    return result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reconciliation-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--reviewer", default="codex-main-source-review")
    parser.add_argument("--settings-module", default="config.settings_chat_r2_e2e")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings_module)
    import django

    django.setup()
    from ai_knowledge.application.governance_scope_reconciliation import (
        TARGETS as helper_targets,
        assert_local_eval_db,
        load_reconciliation_records,
    )
    from ai_knowledge.db_router import knowledge_database_alias

    if dict(helper_targets) != dict(TARGETS):
        raise RuntimeError("draft target constants differ from guarded reconciliation target constants")
    alias = knowledge_database_alias()
    assert_local_eval_db(alias)
    records = load_reconciliation_records(args.reconciliation_dir.resolve())
    result = prepare(records, alias, args.output_dir.resolve(), args.reviewer)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
