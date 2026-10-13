"""Typed, bounded contracts for complex questions answered in Chat.

These records describe the R4 core only. They do not enable a runtime route,
grant source access, or authorize a model call. Source identity and current
rights are established by injected server-side ports at execution time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal


ComplexIntent = Literal[
    "comparison",
    "explanation",
    "relationship_analysis",
    "multi_source_synthesis",
    "unsupported",
]
ComplexDecision = Literal["simple", "complex", "clarify", "out_of_scope"]
ComplexObligationKind = Literal["metric", "document", "relationship", "calculation", "context"]
SourceKind = Literal["R1", "R2", "R3"]
Coverage = Literal["exact", "partial", "unknown", "none", "error"]
ClaimKind = Literal["source_fact", "calculation", "interpretation"]

MAX_QUESTION_CHARS = 4_000
MAX_OBLIGATIONS = 8
MAX_ENTITIES = 2
MAX_PERIODS = 2
MAX_SOURCE_CALLS = 12
MAX_EVIDENCE = 64
MAX_INPUT_TOKENS = 16_000
MAX_OUTPUT_TOKENS = 2_048
MAX_PLAN_SECONDS = 120
R1_METRIC_KEYS = frozenset({
    "operating_revenue", "net_revenue", "profit_before_tax", "net_income_after_tax",
    "operating_cash_flow", "short_term_receivables", "trade_receivables",
    "net_inventories", "gross_margin", "net_margin",
})

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SOURCE_GAP_CODES = frozenset({
    "source_identity_unavailable",
    "source_authority_unavailable",
    "source_constraints_unsupported",
    "graph_knowledge_cutoff_unsupported",
    "source_binding_mismatch",
    "source_rights_changed",
    "source_unavailable",
    "source_partial",
    "source_error",
    "no_evidence",
    "unsupported_obligation",
    "deadline_exceeded",
    "evidence_limit_exceeded",
    "external_processing_forbidden",
    "composition_unavailable",
    "composition_invalid",
})


def is_sha256(value: object) -> bool:
    return isinstance(value, str) and SHA256_RE.fullmatch(value) is not None


def _aware(value: datetime | None, field: str, *, optional: bool = True) -> None:
    if value is None and optional:
        return
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be an aware datetime")


@dataclass(frozen=True, kw_only=True)
class Classification:
    decision: ComplexDecision
    intent: ComplexIntent | None = None
    reason_code: str = ""


@dataclass(frozen=True, kw_only=True)
class ComplexObligation:
    obligation_id: str
    kind: ComplexObligationKind
    query_text: str
    entities: tuple[str, ...] = ()
    periods: tuple[str, ...] = ()
    metric_key: str | None = None
    depends_on: tuple[str, ...] = ()
    required: bool = True

    def __post_init__(self) -> None:
        if not self.obligation_id or len(self.obligation_id) > 96:
            raise ValueError("obligation_id must be bounded and non-empty")
        if self.kind not in {"metric", "document", "relationship", "calculation", "context"}:
            raise ValueError("unsupported complex obligation kind")
        if self.kind == "metric":
            if self.metric_key not in R1_METRIC_KEYS:
                raise ValueError("metric obligations require an allowlisted canonical R1 key")
        elif self.metric_key is not None:
            raise ValueError("only metric obligations may bind a canonical R1 key")
        if not self.query_text or len(self.query_text) > MAX_QUESTION_CHARS:
            raise ValueError("obligation query must be bounded and non-empty")
        if len(self.entities) > MAX_ENTITIES or len(self.periods) > MAX_PERIODS:
            raise ValueError("obligation exceeds entity or period bounds")
        if type(self.required) is not bool:
            raise ValueError("required must be a bool")


@dataclass(frozen=True, kw_only=True)
class ComplexChatPlan:
    plan_id: str
    request_hash: str
    intent: ComplexIntent
    question: str
    entities: tuple[str, ...] = ()
    periods: tuple[str, ...] = ()
    requested_as_of: date | None = None
    obligations: tuple[ComplexObligation, ...] = ()
    clarification: str | None = None
    unsupported_reason: str | None = None

    def __post_init__(self) -> None:
        if not self.plan_id or len(self.plan_id) > 128:
            raise ValueError("plan_id must be bounded and non-empty")
        if not is_sha256(self.request_hash):
            raise ValueError("request_hash must be a lowercase SHA-256 digest")
        if self.intent not in {
            "comparison", "explanation", "relationship_analysis",
            "multi_source_synthesis", "unsupported",
        }:
            raise ValueError("unsupported complex intent")
        if len(self.question) > MAX_QUESTION_CHARS:
            raise ValueError("question exceeds the bounded planner input")
        if len(self.entities) > MAX_ENTITIES or len(self.periods) > MAX_PERIODS:
            raise ValueError("plan exceeds entity or period bounds")
        if len(self.obligations) > MAX_OBLIGATIONS:
            raise ValueError("plan exceeds obligation bound")
        ids = [item.obligation_id for item in self.obligations]
        if len(ids) != len(set(ids)):
            raise ValueError("obligation ids must be unique")
        id_set = set(ids)
        if any(dep not in id_set for item in self.obligations for dep in item.depends_on):
            raise ValueError("obligation dependency is not present in plan")
        if self.clarification and self.obligations:
            raise ValueError("clarification plans cannot dispatch source obligations")


@dataclass(frozen=True, kw_only=True)
class SourceCandidate:
    """Raw source observation after trusted identity resolution, before grant admission."""

    evidence_id: str
    obligation_id: str
    source_kind: SourceKind
    source_id: str
    source_version: str
    source_sha256: str
    evidence_sha256: str
    text: str
    locator: str
    coverage: Literal["exact", "partial"]
    entity_id: str | None = None
    entity_role: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    known_as_of: datetime | None = None
    scope: str | None = None
    unit: str | None = None
    value: str | None = None
    release_id: str | None = None
    release_sha256: str | None = None
    graph_subject: str | None = None
    graph_predicate: str | None = None
    graph_object: str | None = None
    anchor_source_id: str | None = None
    anchor_source_version: str | None = None
    anchor_source_sha256: str | None = None
    anchor_evidence_id: str | None = None
    anchor_evidence_sha256: str | None = None

    def __post_init__(self) -> None:
        for name in ("evidence_id", "obligation_id", "source_id", "source_version", "text", "locator"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or len(value) > 8_192:
                raise ValueError(f"{name} must be non-empty and bounded")
        if self.source_kind not in {"R1", "R2", "R3"}:
            raise ValueError("unsupported source kind")
        if self.coverage not in {"exact", "partial"}:
            raise ValueError("candidate coverage must be exact or partial")
        for name in ("source_sha256", "evidence_sha256"):
            if not is_sha256(getattr(self, name)):
                raise ValueError(f"{name} must be a lowercase SHA-256 digest")
        if self.release_sha256 is not None and not is_sha256(self.release_sha256):
            raise ValueError("release_sha256 must be a lowercase SHA-256 digest")
        if (self.release_id is None) != (self.release_sha256 is None):
            raise ValueError("release identity requires both id and hash")
        if self.anchor_source_sha256 is not None and not is_sha256(self.anchor_source_sha256):
            raise ValueError("anchor_source_sha256 must be a lowercase SHA-256 digest")
        if self.anchor_evidence_sha256 is not None and not is_sha256(self.anchor_evidence_sha256):
            raise ValueError("anchor_evidence_sha256 must be a lowercase SHA-256 digest")
        if self.source_kind == "R3":
            required_graph = (
                self.release_id, self.release_sha256, self.graph_subject,
                self.graph_predicate, self.graph_object, self.anchor_source_id,
                self.anchor_source_version, self.anchor_source_sha256,
                self.anchor_evidence_id, self.anchor_evidence_sha256,
            )
            if any(not value for value in required_graph):
                raise ValueError("R3 evidence requires a release and source-anchor proof")
        if self.period_start and self.period_end and self.period_start > self.period_end:
            raise ValueError("period_start must not be after period_end")
        if self.valid_from and self.valid_to and self.valid_from > self.valid_to:
            raise ValueError("valid_from must not be after valid_to")
        _aware(self.known_as_of, "known_as_of")


@dataclass(frozen=True, kw_only=True)
class SourceBatch:
    obligation_id: str
    coverage: Coverage
    candidates: tuple[SourceCandidate, ...] = ()
    complete_set: bool = False
    reason_code: str = ""

    def __post_init__(self) -> None:
        if self.coverage not in {"exact", "partial", "unknown", "none", "error"}:
            raise ValueError("unsupported source batch coverage")
        if type(self.complete_set) is not bool:
            raise ValueError("complete_set must be a bool")
        if self.complete_set and self.coverage not in {"exact", "none"}:
            raise ValueError("only exact or exact-empty batches can prove a complete set")
        if len(self.candidates) > MAX_EVIDENCE:
            raise ValueError("source batch exceeds evidence bound")
        if any(candidate.obligation_id != self.obligation_id for candidate in self.candidates):
            raise ValueError("candidate is bound to a different obligation")
        ids = [candidate.evidence_id for candidate in self.candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("source batch contains duplicate evidence ids")


@dataclass(frozen=True, kw_only=True)
class SourceGrantProof:
    tenant_key: str
    principal_id: str
    authorization_epoch: str
    policy_epoch: str
    source_epoch: str
    source_id: str
    source_version: str
    source_sha256: str
    published: bool
    revoked: bool
    access: bool
    process: bool
    persist: bool
    display: bool
    external_processing: bool
    valid_until: datetime
    release_id: str | None = None
    release_sha256: str | None = None
    anchor_source_id: str | None = None
    anchor_source_version: str | None = None
    anchor_source_sha256: str | None = None
    anchor_published: bool | None = None
    anchor_revoked: bool | None = None
    anchor_access: bool | None = None
    anchor_process: bool | None = None
    anchor_persist: bool | None = None
    anchor_display: bool | None = None
    anchor_external_processing: bool | None = None
    anchor_valid_until: datetime | None = None

    def __post_init__(self) -> None:
        for name in (
            "tenant_key", "principal_id", "authorization_epoch", "policy_epoch",
            "source_epoch", "source_id", "source_version",
        ):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or len(value) > 256:
                raise ValueError(f"{name} must be non-empty and bounded")
        if not is_sha256(self.source_sha256):
            raise ValueError("source_sha256 must be a lowercase SHA-256 digest")
        for name in (
            "published", "revoked", "access", "process", "persist", "display", "external_processing",
        ):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be a bool")
        _aware(self.valid_until, "valid_until", optional=False)
        if self.release_sha256 is not None and not is_sha256(self.release_sha256):
            raise ValueError("release_sha256 must be a lowercase SHA-256 digest")
        if self.anchor_source_sha256 is not None and not is_sha256(self.anchor_source_sha256):
            raise ValueError("anchor_source_sha256 must be a lowercase SHA-256 digest")
        anchor_fields = (
            self.anchor_source_id, self.anchor_source_version, self.anchor_source_sha256,
            self.anchor_published, self.anchor_revoked, self.anchor_access, self.anchor_process,
            self.anchor_persist, self.anchor_display, self.anchor_external_processing,
            self.anchor_valid_until,
        )
        if any(value is not None for value in anchor_fields):
            if any(value is None for value in anchor_fields):
                raise ValueError("anchor grant proof must be complete")
            for name in (
                "anchor_published", "anchor_revoked", "anchor_access", "anchor_process",
                "anchor_persist", "anchor_display", "anchor_external_processing",
            ):
                if type(getattr(self, name)) is not bool:
                    raise ValueError(f"{name} must be a bool")
            _aware(self.anchor_valid_until, "anchor_valid_until", optional=False)


@dataclass(frozen=True, kw_only=True)
class AcceptedSourceEvidence:
    candidate: SourceCandidate
    grant: SourceGrantProof
    admitted_at: datetime

    def __post_init__(self) -> None:
        _aware(self.admitted_at, "admitted_at", optional=False)
        if (self.candidate.source_id, self.candidate.source_version, self.candidate.source_sha256) != (
            self.grant.source_id, self.grant.source_version, self.grant.source_sha256,
        ):
            raise ValueError("grant does not bind the exact source identity")


@dataclass(frozen=True, kw_only=True)
class DerivedEvidence:
    evidence_id: str
    obligation_id: str
    entity_id: str
    operation: Literal["delta", "percent_change", "ratio", "sum"]
    operand_evidence_ids: tuple[str, ...]
    formula: str
    value: str
    unit: str
    text: str

    def __post_init__(self) -> None:
        if self.operation not in {"delta", "percent_change", "ratio", "sum"}:
            raise ValueError("unsupported deterministic operation")
        if len(self.operand_evidence_ids) < 1 or len(self.operand_evidence_ids) > 16:
            raise ValueError("derived evidence requires bounded operands")
        if not all((self.evidence_id, self.obligation_id, self.entity_id, self.formula, self.value, self.text)):
            raise ValueError("derived evidence fields must be non-empty")


@dataclass(frozen=True, kw_only=True)
class SourceGap:
    obligation_id: str
    reason_code: str
    source_kind: SourceKind | None = None
    detail: str = ""
    coverage: Coverage = "unknown"

    def __post_init__(self) -> None:
        if self.reason_code not in _SOURCE_GAP_CODES:
            object.__setattr__(self, "reason_code", "source_error")
        if len(self.detail) > 256:
            object.__setattr__(self, "detail", self.detail[:256])


@dataclass(frozen=True, kw_only=True)
class ClaimDraft:
    claim_id: str
    obligation_id: str
    kind: ClaimKind
    text: str
    evidence_ids: tuple[str, ...]
    value: str | None = None
    unit: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in {"source_fact", "calculation", "interpretation"}:
            raise ValueError("unsupported claim kind")
        if not self.claim_id or not self.obligation_id or not self.text or len(self.text) > 4_000:
            raise ValueError("claim id, obligation id, and bounded text are required")
        if len(self.evidence_ids) > MAX_EVIDENCE or len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("claim evidence ids must be unique and bounded")
