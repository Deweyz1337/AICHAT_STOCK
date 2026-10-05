from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal


RouteId = Literal["R1", "R2", "R3", "R4"]
ObligationKind = Literal[
    "education", "structured_fact", "document_fact", "corporate_action",
    "comparison", "relationship", "research",
]
CoverageState = Literal["exact", "partial", "unknown", "none", "error"]
OutputComponentKind = Literal["result", "formula", "operands", "sources", "education"]

# Probe adapters may add a bounded detail after the stable prefix (for
# example ``financial_discovery_error:TimeoutError``).  Keep the shared
# vocabulary here so validation and presentation do not accidentally turn a
# typed source failure into an unqualified "no evidence" result.
PROBE_REASON_CODES = frozenset({
    "requirements_unresolved",
    "unsupported_plan",
    "discovery_not_run",
    "no_evidence_found",
    "partial_evidence_found",
    "planning_error",
    "coverage_probe_error",
    "coverage_unavailable",
    "source_probe_negative",
    "financial_topic_unrecognized",
    "financial_discovery_search_unavailable",
    "financial_document_complete_observation",
    "financial_document_partial_observation",
    "searched_but_no_support",
    "financial_discovery_not_attempted",
    "missing_input_entity",
    # Bounded financial-document extraction details.  These remain scoped
    # observations; they never imply that a topic is fully answered.
    "industry_header_unverified",
    "industry_loan_source_anchor_unverified",
    "industry_period_binding_unverified",
    "industry_amount_or_percentage_unverified",
    "related_party_table_not_borrower_evidence",
    "lender_to_borrower_direction_unverified",
    "named_real_estate_borrowers_unverified",
    "lender_debt_table_unverified",
    "lender_column_unverified",
    "lender_amount_columns_unverified",
    "lender_amounts_unverified",
    "collateral_relationship_unverified",
    "named_collateral_unverified",
})


def is_probe_reason_code(value: object) -> bool:
    """Return whether a probe reason belongs to the shared status contract."""

    reason = str(value or "").strip()
    return reason in PROBE_REASON_CODES or reason.startswith("financial_discovery_error:")


@dataclass(frozen=True)
class ProbeResult:
    """Typed outcome of a bounded source-coverage probe.

    A boolean probe cannot distinguish an adapter that was never called from a
    searched corpus with no matching evidence, or from a source planner that
    failed.  Keeping this small result in the shared domain contract lets
    routing retain that distinction without coupling it to a repository.
    Existing adapters may continue returning ``True``/``False``/``None``;
    routing converts those legacy values at the boundary.
    """

    status: CoverageState
    reason_code: str = ""
    discovery_attempted: bool = False
    candidates_found: int | None = None
    corpus_snapshot: str | None = None

    def __post_init__(self) -> None:
        if self.status not in {"exact", "partial", "unknown", "none", "error"}:
            raise ValueError(f"unsupported probe status: {self.status!r}")
        if self.candidates_found is not None and self.candidates_found < 0:
            raise ValueError("probe candidate count must not be negative")


@dataclass(frozen=True)
class OutputRequirement:
    """One user-visible component required for a normalized goal.

    This is deliberately a small closed vocabulary.  It records the clause
    that caused the component to be required so a provider cannot make a
    prompt-level request disappear by choosing a different plan shape.
    """

    requirement_id: str
    goal_id: str
    component_kind: OutputComponentKind
    originating_clause: str
    required: bool = True
    concept_id: str | None = None

    def __post_init__(self) -> None:
        if self.component_kind not in {"result", "formula", "operands", "sources", "education"}:
            raise ValueError(f"unsupported output component: {self.component_kind!r}")
        if not str(self.requirement_id).strip():
            raise ValueError("output requirement id must not be empty")
        if not str(self.goal_id).strip():
            raise ValueError("output requirement goal id must not be empty")
        if not str(self.originating_clause).strip():
            raise ValueError("output requirement originating clause must not be empty")

    @property
    def component_type(self) -> OutputComponentKind:
        """Compatibility name for callers that use component_type."""
        return self.component_kind


# The two names describe the same contract.  Keep the alias so adapters and
# focused tests can use the more natural term without creating a second type.
OutputComponent = OutputRequirement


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
    output_requirements: tuple[OutputRequirement, ...] = ()

    @property
    def applicable(self) -> bool:
        # Completeness is a constraint on an identified result.  It cannot
        # supply the semantic identity that tells routing and validation what
        # the user asked for; a ``complete_set``/roster flag alone therefore
        # remains an unresolved request.
        return bool(
            self.metric_keys or self.facets or self.required_concepts
            or self.qualitative_concept
            or self.operation == "source_arbitration"
        )

    @property
    def output_components(self) -> tuple[OutputRequirement, ...]:
        """Read-only compatibility alias for the output contract."""
        return self.output_requirements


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
    # Normalization records whether a relation result is an explicit user
    # deliverable or supporting context for a separate analysis obligation.
    answer_role: Literal["direct", "support"] = "direct"

    @property
    def output_requirements(self) -> tuple[OutputRequirement, ...]:
        return self.requirements.output_requirements if self.requirements else ()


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
