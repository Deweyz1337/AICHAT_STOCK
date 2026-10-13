"""Identity, grant, coverage, and persistence guards for complex-chat evidence."""

from __future__ import annotations

from dataclasses import fields
from datetime import date, datetime, timedelta, timezone
import re
from typing import Any, Protocol

from ...domain.complex_chat import (
    AcceptedSourceEvidence,
    ComplexChatPlan,
    ComplexObligation,
    MAX_EVIDENCE,
    MAX_ENTITIES,
    MAX_OBLIGATIONS,
    MAX_PERIODS,
    MAX_SOURCE_CALLS,
    SourceBatch,
    SourceCandidate,
    SourceGap,
    SourceGrantProof,
)
from ...domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, TurnRequest
from .planner import ALL_SOURCE_GAPS_TEMPLATE, CLARIFICATION_TEMPLATES, OUT_OF_SCOPE_TEMPLATE


OBLIGATION_SOURCE = {
    "metric": "R1",
    "document": "R2",
    "relationship": "R3",
}
GAP_CODES = frozenset({
    "source_identity_unavailable", "source_authority_unavailable", "source_constraints_unsupported",
    "graph_knowledge_cutoff_unsupported", "source_binding_mismatch", "source_rights_changed",
    "source_unavailable", "source_partial", "source_error", "no_evidence", "unsupported_obligation",
    "deadline_exceeded", "evidence_limit_exceeded", "external_processing_forbidden", "composition_unavailable",
    "composition_invalid",
})


class SourcePort(Protocol):
    def retrieve(
        self,
        obligation: ComplexObligation,
        request: TurnRequest,
        authority: AuthorizationContext,
        *,
        now: datetime,
        max_attempts: int = 1,
    ) -> SourceBatch: ...


class SourceIdentityPort(Protocol):
    def resolve_candidate(
        self,
        source_kind: str,
        obligation: ComplexObligation,
        raw_item: Any,
        authority: AuthorizationContext,
        *,
        now: datetime,
    ) -> SourceCandidate | None: ...


class SourceAuthorityPort(Protocol):
    def current_grant(
        self,
        candidate: SourceCandidate,
        authority: AuthorizationContext,
        *,
        now: datetime,
    ) -> SourceGrantProof: ...


class EvidenceAdmissionError(ValueError):
    def __init__(self, reason_code: str, message: str):
        super().__init__(message)
        self.reason_code = reason_code if reason_code in GAP_CODES else "source_error"


def normalize_gap_code(value: object, default: str = "source_error") -> str:
    code = str(value or "").strip()
    return code if code in GAP_CODES else default


def allows_external_processing(candidate: SourceCandidate, grant: SourceGrantProof) -> bool:
    if not grant.external_processing:
        return False
    if candidate.source_kind == "R3":
        return grant.anchor_external_processing is True
    return True


def candidate_to_wire(candidate: SourceCandidate) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for item in fields(SourceCandidate):
        value = getattr(candidate, item.name)
        if isinstance(value, (date, datetime)):
            value = value.isoformat()
        result[item.name] = value
    return result


def grant_to_wire(grant: SourceGrantProof) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for item in fields(SourceGrantProof):
        value = getattr(grant, item.name)
        if isinstance(value, datetime):
            value = value.isoformat()
        result[item.name] = value
    return result


def _parse_date(value: object, name: str) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise EvidenceAdmissionError("source_binding_mismatch", f"Invalid {name}")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise EvidenceAdmissionError("source_binding_mismatch", f"Invalid {name}") from exc


def _parse_datetime(value: object, name: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise EvidenceAdmissionError("source_binding_mismatch", f"Invalid {name}")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise EvidenceAdmissionError("source_binding_mismatch", f"Invalid {name}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise EvidenceAdmissionError("source_binding_mismatch", f"Invalid {name}")
    return parsed


def candidate_from_wire(value: object) -> SourceCandidate:
    if not isinstance(value, dict):
        raise EvidenceAdmissionError("source_binding_mismatch", "Missing source candidate")
    names = {item.name for item in fields(SourceCandidate)}
    if set(value) != names:
        raise EvidenceAdmissionError("source_binding_mismatch", "Source candidate shape changed")
    data = dict(value)
    for name in ("period_start", "period_end", "valid_from", "valid_to"):
        data[name] = _parse_date(data[name], name)
    data["known_as_of"] = _parse_datetime(data["known_as_of"], "known_as_of")
    try:
        return SourceCandidate(**data)
    except (TypeError, ValueError) as exc:
        raise EvidenceAdmissionError("source_binding_mismatch", "Invalid source candidate") from exc


def grant_from_wire(value: object) -> SourceGrantProof:
    if not isinstance(value, dict):
        raise EvidenceAdmissionError("source_binding_mismatch", "Missing source grant")
    names = {item.name for item in fields(SourceGrantProof)}
    if set(value) != names:
        raise EvidenceAdmissionError("source_binding_mismatch", "Source grant shape changed")
    data = dict(value)
    data["valid_until"] = _parse_datetime(data["valid_until"], "valid_until")
    try:
        return SourceGrantProof(**data)
    except (TypeError, ValueError) as exc:
        raise EvidenceAdmissionError("source_binding_mismatch", "Invalid source grant") from exc


def validate_candidate(
    candidate: SourceCandidate,
    obligation: ComplexObligation,
    plan: ComplexChatPlan,
) -> None:
    if type(candidate) is not SourceCandidate or type(obligation) is not ComplexObligation:
        raise EvidenceAdmissionError("source_binding_mismatch", "Invalid source result")
    expected_kind = OBLIGATION_SOURCE.get(obligation.kind)
    if candidate.obligation_id != obligation.obligation_id or candidate.source_kind != expected_kind:
        raise EvidenceAdmissionError("source_binding_mismatch", "Evidence belongs to another obligation or source")
    if obligation.entities and candidate.entity_id not in obligation.entities:
        raise EvidenceAdmissionError("source_binding_mismatch", "Evidence belongs to another entity")
    if obligation.periods:
        matched = False
        for period in obligation.periods:
            if len(period) == 4 and period.isdigit():
                year = int(period)
                if candidate.period_start and candidate.period_end:
                    matched = matched or candidate.period_start.year <= year <= candidate.period_end.year
                else:
                    observed = candidate.period_end or candidate.period_start or candidate.valid_to or candidate.valid_from
                    matched = matched or (observed is not None and observed.year == year)
            elif len(period) == 7 and period[4:6] == "-Q" and period[:4].isdigit():
                quarter = int(period[-1])
                year = int(period[:4])
                if candidate.period_start and candidate.period_end:
                    q_start_month = 1 + (quarter - 1) * 3
                    q_start = date(year, q_start_month, 1)
                    next_month = q_start_month + 3
                    next_year = year
                    if next_month > 12:
                        next_month -= 12
                        next_year += 1
                    q_end = date(next_year, next_month, 1) - timedelta(days=1)
                    matched = matched or (candidate.period_start <= q_end and candidate.period_end >= q_start)
                else:
                    observed = candidate.period_end or candidate.period_start or candidate.valid_to or candidate.valid_from
                    matched = matched or (
                        observed is not None and observed.year == year and (observed.month - 1) // 3 + 1 == quarter
                    )
        if not matched:
            raise EvidenceAdmissionError("source_binding_mismatch", "Evidence is outside requested period")
    if plan.requested_as_of is not None:
        if candidate.known_as_of is None:
            code = "graph_knowledge_cutoff_unsupported" if candidate.source_kind == "R3" else "source_constraints_unsupported"
            raise EvidenceAdmissionError(code, "Source cannot prove the requested knowledge cutoff")
        if candidate.known_as_of.astimezone(timezone.utc).date() > plan.requested_as_of:
            raise EvidenceAdmissionError("source_binding_mismatch", "Evidence was not known by the requested cutoff")


def validate_grant(
    candidate: SourceCandidate,
    grant: SourceGrantProof,
    authority: AuthorizationContext,
    *,
    now: datetime,
    require_external_processing: bool = False,
) -> None:
    if type(grant) is not SourceGrantProof or type(authority) is not AuthorizationContext:
        raise EvidenceAdmissionError("source_authority_unavailable", "Current source authority could not be verified")
    if now.tzinfo is None or now.utcoffset() is None:
        raise EvidenceAdmissionError("source_error", "Clock must return an aware datetime")
    if (grant.tenant_key, grant.principal_id) != (authority.tenant_key, authority.principal_id):
        raise EvidenceAdmissionError("source_rights_changed", "Source grant belongs to another principal")
    if grant.policy_epoch != authority.policy_version:
        raise EvidenceAdmissionError("source_rights_changed", "Source policy epoch changed")
    if (grant.source_id, grant.source_version, grant.source_sha256) != (
        candidate.source_id, candidate.source_version, candidate.source_sha256,
    ):
        raise EvidenceAdmissionError("source_binding_mismatch", "Grant does not bind the exact source bytes")
    if candidate.source_kind == "R3":
        if (candidate.release_id, candidate.release_sha256) != (grant.release_id, grant.release_sha256):
            raise EvidenceAdmissionError("source_binding_mismatch", "Current graph release identity changed")
        if (
            candidate.anchor_source_id, candidate.anchor_source_version, candidate.anchor_source_sha256,
        ) != (
            grant.anchor_source_id, grant.anchor_source_version, grant.anchor_source_sha256,
        ):
            raise EvidenceAdmissionError("source_binding_mismatch", "Graph source anchor changed")
        if any(value is None for value in (
            grant.anchor_published, grant.anchor_revoked, grant.anchor_access, grant.anchor_process,
            grant.anchor_persist, grant.anchor_display, grant.anchor_external_processing,
            grant.anchor_valid_until,
        )):
            raise EvidenceAdmissionError("source_authority_unavailable", "Graph anchor grant is unavailable")
        if (
            not grant.anchor_published or grant.anchor_revoked or not grant.anchor_access
            or not grant.anchor_process or not grant.anchor_persist or not grant.anchor_display
        ):
            raise EvidenceAdmissionError("source_rights_changed", "Graph anchor rights are unavailable")
        if require_external_processing and not grant.anchor_external_processing:
            raise EvidenceAdmissionError("external_processing_forbidden", "Graph anchor cannot be sent for composition")
        if now.astimezone(timezone.utc) >= grant.anchor_valid_until.astimezone(timezone.utc):
            raise EvidenceAdmissionError("source_rights_changed", "Graph anchor grant expired")
    if not grant.published or grant.revoked or not grant.access or not grant.process or not grant.persist or not grant.display:
        raise EvidenceAdmissionError("source_rights_changed", "Required source rights are unavailable")
    if require_external_processing and not grant.external_processing:
        raise EvidenceAdmissionError("external_processing_forbidden", "Source cannot be sent for composition")
    if now.astimezone(timezone.utc) >= grant.valid_until.astimezone(timezone.utc):
        raise EvidenceAdmissionError("source_rights_changed", "Source grant expired")


def admit_candidate(
    candidate: SourceCandidate,
    obligation: ComplexObligation,
    plan: ComplexChatPlan,
    authority: AuthorizationContext,
    source_authority: SourceAuthorityPort,
    *,
    now: datetime,
    require_external_processing: bool = False,
) -> AcceptedSourceEvidence:
    validate_candidate(candidate, obligation, plan)
    if source_authority is None or not callable(getattr(source_authority, "current_grant", None)):
        raise EvidenceAdmissionError("source_authority_unavailable", "Source authority resolver is unavailable")
    try:
        grant = source_authority.current_grant(candidate, authority, now=now)
    except Exception as exc:
        raise EvidenceAdmissionError("source_authority_unavailable", "Source authority could not be revalidated") from exc
    validate_grant(candidate, grant, authority, now=now, require_external_processing=require_external_processing)
    return AcceptedSourceEvidence(candidate=candidate, grant=grant, admitted_at=now)


def accepted_to_receipt(item: AcceptedSourceEvidence) -> EvidenceReceipt:
    candidate = item.candidate
    return EvidenceReceipt(
        evidence_id=candidate.evidence_id,
        source_type=candidate.source_kind,
        source_ref=candidate.locator,
        claim_scope=candidate.obligation_id,
        metadata={
            "r4_complex_chat": True,
            "complex_candidate": candidate_to_wire(candidate),
            "complex_grant": grant_to_wire(item.grant),
            "admitted_at": item.admitted_at.isoformat(),
        },
    )


def _safe_evidence_free_answer(answer: Answer, metadata: dict[str, Any]) -> bool:
    """Allow only fixed non-factual templates to bypass source revalidation."""

    if (
        answer.capability_id != "complex_question_answer" or answer.claims or answer.evidence
        or type(answer.routing_metadata) is not dict
    ):
        return False
    if set(answer.routing_metadata) != {"complex_chat"}:
        return False
    if metadata.get("enabled") is not True or metadata.get("version") != "r4-complex-chat/v1":
        return False
    request_hash = metadata.get("request_hash")
    if not isinstance(request_hash, str) or re.fullmatch(r"[0-9a-f]{64}", request_hash) is None:
        return False
    if metadata.get("plan_id") != f"complex:{request_hash[:24]}":
        return False
    model_call = metadata.get("model_call")
    if type(model_call) is not dict or model_call != {
        "called": False,
        "status": "not_dispatched",
        "usage_status": "not_dispatched",
        "input_tokens": None,
        "output_tokens": None,
        "fixture": False,
    }:
        return False
    if (
        type(metadata.get("model_calls")) is not int or metadata.get("model_calls") != 0
        or metadata.get("fixture") is not False
        or metadata.get("semantic_quality_evaluated") is not False
        or metadata.get("semantic_status") != "not_present"
    ):
        return False
    source_call_count = metadata.get("source_call_count")
    if type(source_call_count) is not int or not 0 <= source_call_count <= MAX_SOURCE_CALLS:
        return False
    intent = metadata.get("intent")
    if intent not in {"comparison", "explanation", "relationship_analysis", "multi_source_synthesis", "unsupported"}:
        return False
    for key, maximum in (("entities", MAX_ENTITIES), ("periods", MAX_PERIODS)):
        items = metadata.get(key)
        if type(items) is not list or len(items) > maximum:
            return False
        if any(type(item) is not str or not item or len(item) > 128 for item in items):
            return False

    obligations = metadata.get("obligations")
    gaps = metadata.get("gaps")
    if type(obligations) is not list or len(obligations) > MAX_OBLIGATIONS:
        return False
    if type(gaps) is not list or len(gaps) > MAX_EVIDENCE + MAX_SOURCE_CALLS:
        return False
    obligation_by_id: dict[str, dict[str, Any]] = {}
    obligation_fields = {
        "obligation_id", "kind", "metric_key", "entities", "periods", "depends_on", "required",
    }
    for item in obligations:
        if type(item) is not dict or set(item) != obligation_fields:
            return False
        obligation_id = item.get("obligation_id")
        kind = item.get("kind")
        if type(obligation_id) is not str or not obligation_id or len(obligation_id) > 256:
            return False
        if kind not in {"metric", "document", "relationship", "calculation", "context"}:
            return False
        if type(item.get("required")) is not bool:
            return False
        for key in ("entities", "periods", "depends_on"):
            values = item.get(key)
            if type(values) is not list or any(type(value) is not str or not value for value in values):
                return False
        metric_key = item.get("metric_key")
        if metric_key is not None and type(metric_key) is not str:
            return False
        if obligation_id in obligation_by_id:
            return False
        obligation_by_id[obligation_id] = item

    gap_fields = {"obligation_id", "reason_code", "source_kind", "coverage"}
    for gap in gaps:
        if type(gap) is not dict or set(gap) != gap_fields:
            return False
        if type(gap.get("obligation_id")) is not str or not gap["obligation_id"]:
            return False
        if gap.get("reason_code") not in GAP_CODES:
            return False
        if gap.get("source_kind") not in {None, "R1", "R2", "R3"}:
            return False
        if gap.get("coverage") not in {None, "exact", "partial", "unknown", "none", "error"}:
            return False
    expected_degradation = None
    if gaps:
        expected_degradation = "no_eligible_coverage" if answer.state == "insufficient" else "insufficient_data"
    if answer.degradation != expected_degradation:
        return False

    template = metadata.get("evidence_free_template")
    if answer.state == "clarify" and template == "clarification":
        return (
            intent != "unsupported" and answer.text in CLARIFICATION_TEMPLATES
            and not obligations and not gaps and source_call_count == 0
        )
    if answer.state == "out_of_scope" and template == "out_of_scope":
        return (
            intent == "unsupported" and answer.text == OUT_OF_SCOPE_TEMPLATE
            and not obligations and not gaps and source_call_count == 0
        )
    if answer.state != "insufficient" or template != "all_source_gaps":
        return False
    source_obligations = [
        item for item in obligations
        if item["required"] is True and item["kind"] in {"metric", "document", "relationship"}
    ]
    if intent == "unsupported" or not source_obligations or answer.text != ALL_SOURCE_GAPS_TEMPLATE:
        return False
    source_by_id = {item["obligation_id"]: item for item in source_obligations}
    gapped_ids = {item["obligation_id"] for item in gaps}
    if not all(item["obligation_id"] in gapped_ids for item in source_obligations):
        return False
    for gap in gaps:
        obligation = source_by_id.get(gap["obligation_id"])
        if obligation is None:
            return False
        expected_kind = {"metric": "R1", "document": "R2", "relationship": "R3"}[obligation["kind"]]
        if gap["source_kind"] not in {None, expected_kind}:
            return False
    return True


def revalidate_answer(
    answer: Answer,
    authority: AuthorizationContext,
    source_authority: SourceAuthorityPort | None,
    *,
    now: datetime,
) -> bool:
    """Fail closed unless each stored complex receipt still has the same grant."""

    if type(answer) is not Answer or type(authority) is not AuthorizationContext:
        return False
    metadata = answer.routing_metadata.get("complex_chat", {}) if isinstance(answer.routing_metadata, dict) else {}
    if not isinstance(metadata, dict) or metadata.get("enabled") is not True:
        return False
    if not answer.evidence:
        return _safe_evidence_free_answer(answer, metadata)
    if source_authority is None or not callable(getattr(source_authority, "current_grant", None)):
        return False
    try:
        source_ids: set[str] = set()
        derived_links: list[tuple[str, ...]] = []
        for receipt in answer.evidence:
            if not isinstance(receipt.metadata, dict) or receipt.metadata.get("r4_complex_chat") is not True:
                return False
            if receipt.metadata.get("complex_derived") is True:
                operands = receipt.metadata.get("operand_evidence_ids")
                if not isinstance(operands, list) or not operands or not all(isinstance(item, str) for item in operands):
                    return False
                derived_links.append(tuple(operands))
                continue
            candidate = candidate_from_wire(receipt.metadata.get("complex_candidate"))
            previous = grant_from_wire(receipt.metadata.get("complex_grant"))
            if (receipt.evidence_id, receipt.source_type, receipt.source_ref, receipt.claim_scope) != (
                candidate.evidence_id, candidate.source_kind, candidate.locator, candidate.obligation_id,
            ):
                return False
            current = source_authority.current_grant(candidate, authority, now=now)
            validate_grant(candidate, current, authority, now=now, require_external_processing=False)
            if (
                current.source_epoch != previous.source_epoch
                or current.authorization_epoch != previous.authorization_epoch
                or current.policy_epoch != previous.policy_epoch
            ):
                return False
            if (current.release_id, current.release_sha256) != (previous.release_id, previous.release_sha256):
                return False
            if (current.anchor_source_id, current.anchor_source_version, current.anchor_source_sha256) != (
                previous.anchor_source_id, previous.anchor_source_version, previous.anchor_source_sha256,
            ):
                return False
            source_ids.add(receipt.evidence_id)
        for operands in derived_links:
            if any(operand not in source_ids for operand in operands):
                return False
        known_ids = source_ids | {receipt.evidence_id for receipt in answer.evidence if isinstance(receipt.metadata, dict) and receipt.metadata.get("complex_derived") is True}
        for claim in answer.claims:
            if not isinstance(claim, dict):
                return False
            ids = claim.get("evidence_ids")
            if not isinstance(ids, (tuple, list)) or not ids or any(item not in known_ids for item in ids):
                return False
    except Exception:
        return False
    return True
