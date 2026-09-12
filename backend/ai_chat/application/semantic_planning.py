from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ai_chat.domain.contracts import Obligation, ObligationKind


ALLOWED_KINDS: frozenset[str] = frozenset({
    "education",
    "structured_fact",
    "document_fact",
    "corporate_action",
    "comparison",
    "relationship",
    "research",
})
ALLOWED_OPERATIONS: frozenset[str] = frozenset({
    "lookup",
    "define",
    "coordinate",
    "history",
    "complete_set",
    "set_intersection",
    "set_difference",
    "count",
    "count_compare",
    "temporal_diff",
    "comparison",
    "period_comparison",
    "percentage_change",
    "ratio",
    "difference",
    "reconciliation",
    "aggregation",
    "ranking",
    "breakdown",
    "list",
    "multi_lookup",
    "source_arbitration",
    "maximum",
    "minimum",
})
ALLOWED_RELATION_PREDICATES: frozenset[str] = frozenset({
    "HAS_BOARD_MEMBER",
    "HAS_EXECUTIVE",
    "HAS_SUBSIDIARY",
    "HAS_ASSOCIATE",
})
_CONCEPT_RE = re.compile(r"^[a-z0-9_]{1,64}$")
_TICKER_RE = re.compile(r"^[A-Z]{2,5}$")
_EVIDENCE_BY_KIND = {
    "education": "any_authoritative",
    "structured_fact": "structured",
    "document_fact": "document",
    "corporate_action": "structured",
    "comparison": "structured",
    "relationship": "any_authoritative",
    "research": "research",
}


class SemanticPlanValidationError(ValueError):
    pass


class SemanticPlannerUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class SemanticPlanResult:
    obligations: tuple[Obligation, ...]
    confidence: float
    clarification: str | None = None
    provider: str = "openai_compatible"
    model: str = ""
    usage: dict[str, int | None] = field(default_factory=dict)


def validate_semantic_plan(
    payload: Any,
    *,
    query_text: str,
    resolved_tickers: tuple[str, ...],
    provider: str = "openai_compatible",
    model: str = "",
    usage: dict[str, int | None] | None = None,
) -> SemanticPlanResult:
    """Convert untrusted provider JSON into a small, governed domain object."""
    if not isinstance(payload, dict):
        raise SemanticPlanValidationError("semantic_plan_must_be_object")
    try:
        confidence = float(payload.get("confidence"))
    except (TypeError, ValueError) as exc:
        raise SemanticPlanValidationError("invalid_confidence") from exc
    if not 0.0 <= confidence <= 1.0:
        raise SemanticPlanValidationError("invalid_confidence")

    clarification_value = payload.get("clarification")
    if clarification_value is not None and not isinstance(clarification_value, str):
        raise SemanticPlanValidationError("invalid_clarification")
    clarification = clarification_value.strip()[:500] if clarification_value else None
    if clarification:
        # Clarification is non-executable. Discard placeholder obligations so
        # an unresolved name cannot turn a valid question into planner failure.
        return SemanticPlanResult(obligations=(), confidence=confidence,
            clarification=clarification, provider=provider, model=model, usage=usage or {})

    raw_obligations = payload.get("obligations")
    if not isinstance(raw_obligations, list) or not 1 <= len(raw_obligations) <= 4:
        raise SemanticPlanValidationError("invalid_obligation_count")
    known_tickers = {str(value).upper() for value in resolved_tickers}
    obligations: list[Obligation] = []
    for index, raw in enumerate(raw_obligations, 1):
        if not isinstance(raw, dict):
            raise SemanticPlanValidationError("invalid_obligation")
        kind = str(raw.get("kind") or "")
        operation = str(raw.get("operation") or "lookup")
        if kind not in ALLOWED_KINDS:
            raise SemanticPlanValidationError("unsupported_kind")
        if operation not in ALLOWED_OPERATIONS:
            raise SemanticPlanValidationError("unsupported_operation")

        raw_entities = raw.get("entities") or []
        if not isinstance(raw_entities, list):
            raise SemanticPlanValidationError("invalid_entities")
        entities = tuple(dict.fromkeys(str(value).upper() for value in raw_entities))
        if any(not _TICKER_RE.fullmatch(value) or value not in known_tickers for value in entities):
            raise SemanticPlanValidationError("unresolved_entity")

        concept_value = raw.get("concept_id")
        concept_id = str(concept_value) if concept_value is not None else None
        if concept_id and not _CONCEPT_RE.fullmatch(concept_id):
            raise SemanticPlanValidationError("invalid_concept_id")

        raw_predicates = raw.get("relation_predicates") or []
        if not isinstance(raw_predicates, list):
            raise SemanticPlanValidationError("invalid_relation_predicates")
        predicates = tuple(dict.fromkeys(str(value) for value in raw_predicates))
        if any(value not in ALLOWED_RELATION_PREDICATES for value in predicates):
            raise SemanticPlanValidationError("unsupported_relation_predicate")
        if kind == "relationship" and not predicates:
            raise SemanticPlanValidationError("relationship_predicate_required")

        raw_actions = raw.get("action_types") or []
        if not isinstance(raw_actions, list):
            raise SemanticPlanValidationError("invalid_action_types")
        action_types = tuple(dict.fromkeys(str(value)[:64] for value in raw_actions if value))
        period_value = raw.get("period")
        period = str(period_value).strip()[:32] if period_value else None
        obligations.append(Obligation(
            obligation_id=f"semantic-{index}",
            kind=kind,  # type: ignore[arg-type]
            entities=entities,
            concept_id=concept_id,
            period=period,
            operation=operation,
            evidence_requirement=_EVIDENCE_BY_KIND[kind],  # type: ignore[arg-type]
            action_types=action_types,
            fetch_all=bool(raw.get("fetch_all", False)),
            query_text=query_text,
            relation_predicates=predicates,
        ))
    return SemanticPlanResult(
        obligations=tuple(obligations),
        confidence=confidence,
        clarification=clarification,
        provider=provider,
        model=model,
        usage=usage or {},
    )
