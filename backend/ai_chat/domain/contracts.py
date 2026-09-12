from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal


RouteId = Literal["R1", "R2", "R3", "R4"]
ObligationKind = Literal[
    "education", "structured_fact", "document_fact", "corporate_action",
    "comparison", "relationship", "research",
]
CoverageState = Literal["exact", "partial", "unknown", "none"]


@dataclass(frozen=True)
class RequiredFacet:
    facet_id: str
    aliases: tuple[str, ...]
    expected_unit: str | None = None


@dataclass(frozen=True)
class AnswerRequirements:
    """Resolved business constraints shared by execution and publication.

    Source-specific coordinates remain in each adapter's own query plan.
    An unresolved request is not equivalent to a request with no constraints.
    """

    metric_keys: tuple[str, ...] = ()
    facets: tuple[RequiredFacet, ...] = ()
    required_concepts: tuple[str, ...] = ()
    operation: str = "lookup"
    operand_order: Literal["as_requested", "latest_first"] = "as_requested"
    requested_period: date | None = None
    requested_period_from: date | None = None
    requested_period_to: date | None = None
    requested_periods: tuple[date, ...] = ()
    period_kind: str | None = None
    requested_scope: Literal["consolidated", "separate"] | None = None
    qualitative_concept: str | None = None
    completeness_required: bool = False
    knowledge_as_of: str | None = None
    requested_unit: str | None = None
    unresolved: tuple[str, ...] = ()

    @property
    def applicable(self) -> bool:
        return bool(
            self.metric_keys or self.facets or self.required_concepts
            or self.qualitative_concept or self.completeness_required
            or self.operation == "source_arbitration"
        )


@dataclass(frozen=True)
class Obligation:
    """A typed user request unit; one turn may contain several obligations."""

    obligation_id: str
    kind: ObligationKind
    entities: tuple[str, ...] = ()
    concept_id: str | None = None
    period: str | None = None
    operation: str = "lookup"
    evidence_requirement: Literal["any_authoritative", "structured", "document", "research"] = "any_authoritative"
    action_types: tuple[str, ...] = ()
    fetch_all: bool = False
    query_text: str = ""
    relation_predicates: tuple[str, ...] = ()
    requirements: AnswerRequirements | None = None


@dataclass(frozen=True)
class CandidateRoute:
    obligation_id: str
    route_id: RouteId
    capability_id: str | None
    coverage: CoverageState
    authority_score: float
    reason_code: str
    corpus_snapshot: str | None = None


@dataclass(frozen=True)
class ExecutionStep:
    step_id: str
    obligation_id: str
    route_id: RouteId
    capability_id: str | None
    depends_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExecutionPlan:
    version: str
    mode: Literal["automatic", "explicit_debug"]
    obligations: tuple[Obligation, ...]
    steps: tuple[ExecutionStep, ...]
    candidates: tuple[CandidateRoute, ...] = ()
    clarification: str | None = None
    confidence: float = 0.0
    policy_snapshot: str = "r1-r2-v1"
    corpus_snapshot: str | None = None


CapabilityStatus = Literal["enabled", "disabled", "gated"]
AnswerState = Literal[
    "full",
    "conditional",
    "partial",
    "clarify",
    "insufficient",
    "review_required",
    "out_of_scope",
    "failed",
]


@dataclass(frozen=True)
class AuthorizationContext:
    tenant_key: str
    principal_id: str
    service_plan: str = "free"
    locale: str = "vi"
    policy_version: str = "r1-v1"


@dataclass(frozen=True)
class CapabilityDescriptor:
    capability_id: str
    version: str
    title: str
    status: CapabilityStatus
    execution_mode: Literal["sync", "async"]
    source_class: str
    owner: str
    max_steps: int = 1
    max_llm_calls: int = 0
    release_train: str = "R1"


@dataclass(frozen=True)
class EvidenceReceipt:
    evidence_id: str
    source_type: str
    source_ref: str
    claim_scope: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Answer:
    state: AnswerState
    text: str
    capability_id: str
    claims: tuple[dict[str, Any], ...] = ()
    evidence: tuple[EvidenceReceipt, ...] = ()
    degradation: str | None = None
    routing_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TurnRequest:
    text: str
    idempotency_key: str
    conversation_id: str | None = None
    capability_id: str | None = None
    ticker: str | None = None
    known_as_of: str | None = None
    locale: str | None = None
    context: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TurnSnapshot:
    turn_id: str
    status: str
    sequence: int
    capability_id: str
    answer: Answer | None = None
    error_code: str | None = None
