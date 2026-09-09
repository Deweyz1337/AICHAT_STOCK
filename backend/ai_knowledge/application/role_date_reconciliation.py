"""Audited, pending-only reconciliation of parser-derived role dates.

Only a missing ``valid_from``/``valid_to`` bound may be filled, and only when
the current deterministic table parser finds exactly one Unicode-exact person
row for the same candidate.  This module never changes identity, review state,
source metadata, or published relations.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Any, Mapping, Sequence

from ai_knowledge.application.graph_staging import DETERMINISTIC_EXTRACTOR_VERSION, extract_relation_rows
from ai_knowledge.models import GraphReviewStatus


PLAN_SCHEMA = "ai-knowledge-role-date-reconciliation-plan/v1"
POLICY_VERSION = "r3-role-date-reconciliation-v2-lock-and-scope-guards"
_HONORIFIC_RE = re.compile(r"^(?:ông|bà|mr\.?|ms\.?|mrs\.?)\s+", re.IGNORECASE)


@dataclass(frozen=True)
class ExactSourceRow:
    predicate: str
    object_name: str
    raw_line: str
    valid_from: date | None
    valid_to: date | None


class RoleDateReconciliationError(ValueError):
    pass


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def sha256_json(value: Any) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def unicode_person_identity(value: str) -> str:
    """Normalize presentation only; preserve Unicode accents and distinctions."""

    value = re.sub(r"\*+", "", str(value)).strip(" .;:-|()")
    value = _HONORIFIC_RE.sub("", value)
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise RoleDateReconciliationError(f"invalid ISO date: {value}") from exc


def _iso(value: Any) -> str | None:
    parsed = _date(value)
    return parsed.isoformat() if parsed else None


def exact_source_rows(candidate: Mapping[str, Any], content: str) -> list[ExactSourceRow]:
    """Re-run the current parser and return rows matching source identity/row."""

    raw_line = str(candidate.get("raw_line") or "")
    object_name = str(candidate.get("object_canonical_name") or candidate.get("object_name") or "")
    predicate = str(candidate.get("predicate") or "")
    if not raw_line or not object_name or raw_line not in str(content):
        return []
    rows: list[ExactSourceRow] = []
    for extracted in extract_relation_rows(str(content)):
        if extracted.predicate != predicate or extracted.raw_line != raw_line:
            continue
        if unicode_person_identity(extracted.object_name) != unicode_person_identity(object_name):
            continue
        rows.append(ExactSourceRow(
            predicate=extracted.predicate,
            object_name=extracted.object_name,
            raw_line=extracted.raw_line,
            valid_from=_date(extracted.attributes.get("valid_from")),
            valid_to=_date(extracted.attributes.get("valid_to")),
        ))
    return rows


def safe_new_bounds(candidate: Mapping[str, Any], row: ExactSourceRow) -> tuple[date | None, date | None] | None:
    """Return only missing bounds; conflicting existing dates are not corrected."""

    old_from = _date(candidate.get("valid_from"))
    old_to = _date(candidate.get("valid_to"))
    new_from = old_from or row.valid_from
    new_to = old_to or row.valid_to
    if old_from and row.valid_from and old_from != row.valid_from:
        return None
    if old_to and row.valid_to and old_to != row.valid_to:
        return None
    if new_from and new_to and new_from > new_to:
        return None
    if new_from == old_from and new_to == old_to:
        return None
    return new_from, new_to


def candidate_plan_item(candidate: Mapping[str, Any], *, source_content: str) -> dict[str, Any] | None:
    """Build one frozen plan item or return None for a conservative skip."""

    if str(candidate.get("review_status", "")) != GraphReviewStatus.PENDING:
        return None
    if str(candidate.get("entity_type", "person")) != "person":
        return None
    if str(candidate.get("extraction_method", "deterministic_table")) != "deterministic_table":
        return None
    rows = exact_source_rows(candidate, source_content)
    if len(rows) != 1:
        return None
    bounds = safe_new_bounds(candidate, rows[0])
    if bounds is None:
        return None
    old_bounds = {"valid_from": _iso(candidate.get("valid_from")), "valid_to": _iso(candidate.get("valid_to"))}
    new_bounds = {"valid_from": _iso(bounds[0]), "valid_to": _iso(bounds[1])}
    return {
        "candidate_id": str(candidate["candidate_id"]),
        "tenant_key": str(candidate.get("tenant_key", "")),
        "corpus_id": str(candidate.get("corpus_id", "")),
        "subject_id": str(candidate.get("subject_id", "")),
        "object_id": str(candidate.get("object_id", "")),
        "object_canonical_name": str(candidate.get("object_canonical_name", "")),
        "entity_type": str(candidate.get("entity_type", "")),
        "predicate": str(candidate["predicate"]),
        "reporting_period_end": _iso(candidate.get("reporting_period_end")),
        "source_version_id": str(candidate["source_version_id"]),
        "source_version_source_sha256": str(candidate.get("source_version_source_sha256", "")),
        "source_version_content_sha256": str(candidate.get("source_version_content_sha256", "")),
        "source_lifecycle": str(candidate.get("source_lifecycle", "")),
        "source_is_active": bool(candidate.get("source_is_active", False)),
        "source_answer_acceptance": str(candidate.get("source_answer_acceptance", "")),
        "source_chunk_id": str(candidate["source_chunk_id"]),
        "source_chunk_content_sha256": str(candidate["source_chunk_content_sha256"]),
        "raw_line": rows[0].raw_line,
        "old_bounds": old_bounds,
        "new_bounds": new_bounds,
        "review_status": GraphReviewStatus.PENDING,
        "graph_eligible": bool(candidate.get("graph_eligible", False)),
        "extraction_method": str(candidate.get("extraction_method", "")),
        "extraction_version": str(candidate.get("extraction_version", "")),
        "parser_version": DETERMINISTIC_EXTRACTOR_VERSION,
    }


def _plan_material(plan: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema": plan.get("schema"),
        "policy_version": plan.get("policy_version"),
        "parser_version": plan.get("parser_version"),
        "tenant_key": plan.get("tenant_key"),
        "corpus_id": plan.get("corpus_id"),
        "items": plan.get("items", []),
    }


def plan_id(plan: Mapping[str, Any]) -> str:
    return "sha256:" + sha256_json(_plan_material(plan))


def build_plan(*, tenant_key: str, corpus_id: str, items: Sequence[Mapping[str, Any]], skipped_counts: Mapping[str, int] | None = None) -> dict[str, Any]:
    plan = {
        "schema": PLAN_SCHEMA,
        "policy_version": POLICY_VERSION,
        "parser_version": DETERMINISTIC_EXTRACTOR_VERSION,
        "tenant_key": tenant_key,
        "corpus_id": corpus_id,
        "dry_run": True,
        "items": sorted((dict(item) for item in items), key=lambda item: str(item["candidate_id"])),
        "skipped_counts": dict(sorted((skipped_counts or {}).items())),
    }
    plan["plan_id"] = plan_id(plan)
    return plan


def validate_frozen_plan(plan: Mapping[str, Any]) -> None:
    if plan.get("schema") != PLAN_SCHEMA:
        raise RoleDateReconciliationError("plan schema mismatch")
    if plan.get("policy_version") != POLICY_VERSION:
        raise RoleDateReconciliationError("plan policy version mismatch")
    if plan.get("parser_version") != DETERMINISTIC_EXTRACTOR_VERSION:
        raise RoleDateReconciliationError("plan parser version mismatch")
    expected = plan_id(plan)
    if plan.get("plan_id") != expected:
        raise RoleDateReconciliationError("plan_id mismatch; plan is not frozen")
    if not isinstance(plan.get("items"), list):
        raise RoleDateReconciliationError("plan items must be a list")
    if len({str(item.get("candidate_id")) for item in plan["items"]}) != len(plan["items"]):
        raise RoleDateReconciliationError("plan contains duplicate candidate ids")


def candidate_matches_plan(
    candidate: Mapping[str, Any],
    item: Mapping[str, Any],
    *,
    source_content: str,
    source_content_for_hash: str | None = None,
) -> bool:
    """Strict preflight guard used before appending any correction."""

    if str(candidate.get("candidate_id")) != str(item.get("candidate_id")):
        return False
    if str(candidate.get("review_status")) != GraphReviewStatus.PENDING:
        return False
    for field_name in ("tenant_key", "corpus_id", "subject_id", "object_id", "predicate"):
        if str(candidate.get(field_name, "")) != str(item.get(field_name, "")):
            return False
    if _iso(candidate.get("reporting_period_end")) != item.get("reporting_period_end"):
        return False
    if str(candidate.get("object_canonical_name", "")) != str(item.get("object_canonical_name", "")):
        return False
    if str(candidate.get("entity_type", "")) != str(item.get("entity_type", "")):
        return False
    if bool(candidate.get("graph_eligible", False)) != bool(item.get("graph_eligible", False)):
        return False
    if str(candidate.get("extraction_method", "")) != str(item.get("extraction_method", "")):
        return False
    if str(candidate.get("extraction_version", "")) != str(item.get("extraction_version", "")):
        return False
    if str(candidate.get("source_version_id")) != str(item.get("source_version_id")):
        return False
    if str(candidate.get("source_version_source_sha256", "")) != str(item.get("source_version_source_sha256", "")):
        return False
    if str(candidate.get("source_version_content_sha256", "")) != str(item.get("source_version_content_sha256", "")):
        return False
    if str(candidate.get("source_lifecycle", "")) != str(item.get("source_lifecycle", "")):
        return False
    if bool(candidate.get("source_is_active", False)) != bool(item.get("source_is_active", False)):
        return False
    if str(candidate.get("source_answer_acceptance", "")) != str(item.get("source_answer_acceptance", "")):
        return False
    if str(candidate.get("source_chunk_id")) != str(item.get("source_chunk_id")):
        return False
    if str(candidate.get("source_chunk_content_sha256")) != str(item.get("source_chunk_content_sha256")):
        return False
    content_for_hash = source_content if source_content_for_hash is None else source_content_for_hash
    if hashlib.sha256(str(content_for_hash).encode("utf-8")).hexdigest() != str(item.get("source_chunk_content_sha256")):
        return False
    candidate_raw_line = candidate.get("raw_line")
    if candidate_raw_line is None:
        candidate_raw_line = (candidate.get("attributes") or {}).get("raw_line", "")
    if str(candidate_raw_line) != str(item.get("raw_line", "")):
        return False
    if {"valid_from": _iso(candidate.get("valid_from")), "valid_to": _iso(candidate.get("valid_to"))} != item.get("old_bounds"):
        return False
    rows = exact_source_rows({**candidate, "raw_line": item["raw_line"]}, source_content)
    if len(rows) != 1:
        return False
    return safe_new_bounds(candidate, rows[0]) == (
        _date(item["new_bounds"].get("valid_from")),
        _date(item["new_bounds"].get("valid_to")),
    )


def apply_frozen_plan(*, plan: Mapping[str, Any], alias: str, actor_id: str, reason: str) -> int:
    """Apply after strict preflight; never changes review/entity/source state."""

    validate_frozen_plan(plan)
    if not actor_id or not reason:
        raise RoleDateReconciliationError("actor_id and reason are required")
    from django.db import transaction
    from ai_knowledge.models import KnowledgeRelationCandidate, KnowledgeRelationCorrection

    with transaction.atomic(using=alias):
        candidates = []
        for item in plan["items"]:
            candidate = KnowledgeRelationCandidate.objects.using(alias).select_for_update().select_related(
                "object", "source_version", "source_chunk"
            ).get(
                pk=item["candidate_id"],
                tenant_key=plan["tenant_key"],
                corpus_id=plan["corpus_id"],
            )
            candidate_data = {
                "candidate_id": str(candidate.id),
                "tenant_key": candidate.tenant_key,
                "corpus_id": candidate.corpus_id,
                "subject_id": str(candidate.subject_id),
                "review_status": candidate.review_status,
                "predicate": candidate.predicate,
                "object_id": str(candidate.object_id),
                "object_canonical_name": candidate.object.canonical_name,
                "entity_type": candidate.object.entity_type,
                "reporting_period_end": candidate.reporting_period_end,
                "graph_eligible": candidate.graph_eligible,
                "extraction_method": candidate.extraction_method,
                "extraction_version": candidate.extraction_version,
                "source_version_id": candidate.source_version.version_id,
                "source_version_source_sha256": candidate.source_version.source_sha256,
                "source_version_content_sha256": candidate.source_version.content_sha256,
                "source_lifecycle": candidate.source_version.lifecycle,
                "source_is_active": candidate.source_version.is_active,
                "source_answer_acceptance": candidate.source_version.answer_acceptance,
                "source_chunk_id": candidate.source_chunk_id,
                "source_chunk_content_sha256": candidate.source_chunk.content_sha256,
                "raw_line": (candidate.attributes or {}).get("raw_line"),
                "valid_from": candidate.valid_from,
                "valid_to": candidate.valid_to,
            }
            parser_content = (
                f"## {candidate.source_chunk.section_path}\n{candidate.source_chunk.content}"
                if candidate.source_chunk.section_path else candidate.source_chunk.content
            )
            if not candidate_matches_plan(
                candidate_data,
                item,
                source_content=parser_content,
                source_content_for_hash=candidate.source_chunk.content,
            ):
                raise RoleDateReconciliationError(f"candidate/source guard failed: {candidate.id}")
            candidates.append((candidate, item))
        appended = 0
        for candidate, item in candidates:
            for field_name in ("valid_from", "valid_to"):
                old_value = item["old_bounds"][field_name]
                new_value = item["new_bounds"][field_name]
                if old_value == new_value:
                    continue
                KnowledgeRelationCorrection.objects.using(alias).create(
                    candidate=candidate,
                    field_name=field_name,
                    old_value=old_value,
                    new_value=new_value,
                    actor_id=actor_id,
                    reason=reason,
                )
                setattr(candidate, field_name, _date(new_value))
                appended += 1
            candidate.save(using=alias, update_fields=["valid_from", "valid_to"])
    return appended
