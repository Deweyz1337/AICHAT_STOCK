from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal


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


@dataclass(frozen=True)
class TurnRequest:
    text: str
    idempotency_key: str
    conversation_id: str | None = None
    capability_id: str | None = None
    ticker: str | None = None
    known_as_of: str | None = None
    locale: str | None = None


@dataclass(frozen=True)
class TurnSnapshot:
    turn_id: str
    status: str
    sequence: int
    capability_id: str
    answer: Answer | None = None
    error_code: str | None = None
