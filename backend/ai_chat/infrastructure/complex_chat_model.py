"""Structured provider adapter for R4 Chat composition.

The adapter has no network client and reads no environment or key files. A
server integration must inject a transport already bound to its credential
manager; tests inject an offline fake transport. Preflight token counting is
local and happens before a worker's dispatch fence.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from ..application.complex_chat.composer import (
    COMPOSER_CONTRACT,
    ComposerDraft,
    PreparedComposition,
)
from ..domain.complex_chat import (
    AcceptedSourceEvidence,
    ClaimDraft,
    ComplexChatPlan,
    DerivedEvidence,
    MAX_INPUT_TOKENS,
    MAX_OUTPUT_TOKENS,
    SourceGap,
)


class ComposerUnavailable(RuntimeError):
    """Provider mode is not explicitly configured or cannot be preflighted."""


@dataclass(frozen=True, kw_only=True)
class ProviderComposerConfig:
    enabled: bool = False
    provider_id: str = ""
    model: str = ""
    credential_ref: str = ""
    max_input_tokens: int = MAX_INPUT_TOKENS
    max_output_tokens: int = MAX_OUTPUT_TOKENS

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("enabled must be an exact bool")
        if (type(self.max_input_tokens) is not int or self.max_input_tokens <= 0
                or self.max_input_tokens > MAX_INPUT_TOKENS):
            raise ValueError("input token limit is outside the R4 cap")
        if (type(self.max_output_tokens) is not int or self.max_output_tokens <= 0
                or self.max_output_tokens > MAX_OUTPUT_TOKENS):
            raise ValueError("output token limit is outside the R4 cap")
        for name in ("provider_id", "model", "credential_ref"):
            value = getattr(self, name)
            if not isinstance(value, str) or len(value) > 256:
                raise ValueError(f"{name} must be a bounded string")


@dataclass(frozen=True, kw_only=True)
class ProviderRequest:
    provider_id: str
    model: str
    credential_ref: str
    system_prompt: str
    payload: dict[str, object]
    max_input_tokens: int
    max_output_tokens: int
    deadline: datetime


@dataclass(frozen=True, kw_only=True)
class ProviderResponse:
    structured: dict[str, Any]
    input_tokens: int | None
    output_tokens: int | None
    fixture: bool = False


class StructuredChatTransport(Protocol):
    """Local token-counting plus one structured dispatch; implementations own credentials."""

    def count_tokens(self, model: str, system_prompt: str, payload: dict[str, object]) -> int: ...

    def dispatch_json(self, request: ProviderRequest) -> ProviderResponse: ...


def _evidence_payload(item: AcceptedSourceEvidence | DerivedEvidence) -> dict[str, object]:
    if isinstance(item, AcceptedSourceEvidence):
        candidate = item.candidate
        return {
            "evidence_id": candidate.evidence_id,
            "obligation_id": candidate.obligation_id,
            "source_kind": candidate.source_kind,
            "entity_id": candidate.entity_id,
            "entity_role": candidate.entity_role,
            "period_start": candidate.period_start.isoformat() if candidate.period_start else None,
            "period_end": candidate.period_end.isoformat() if candidate.period_end else None,
            "valid_from": candidate.valid_from.isoformat() if candidate.valid_from else None,
            "valid_to": candidate.valid_to.isoformat() if candidate.valid_to else None,
            "known_as_of": candidate.known_as_of.isoformat() if candidate.known_as_of else None,
            "scope": candidate.scope,
            "unit": candidate.unit,
            "value": candidate.value,
            "text": candidate.text,
            "locator": candidate.locator,
            "coverage": candidate.coverage,
            "release_id": candidate.release_id,
            "graph_subject": candidate.graph_subject,
            "graph_predicate": candidate.graph_predicate,
            "graph_object": candidate.graph_object,
        }
    return {
        "evidence_id": item.evidence_id,
        "obligation_id": item.obligation_id,
        "entity_id": item.entity_id,
        "source_kind": "calculation",
        "operation": item.operation,
        "operand_evidence_ids": list(item.operand_evidence_ids),
        "formula": item.formula,
        "value": item.value,
        "unit": item.unit,
        "text": item.text,
    }


def _payload(
    plan: ComplexChatPlan,
    evidence: tuple[AcceptedSourceEvidence | DerivedEvidence, ...],
    gaps: tuple[SourceGap, ...],
) -> dict[str, object]:
    return {
        "contract": "r4-complex-chat-composer/v1",
        "request_hash": plan.request_hash,
        "intent": plan.intent,
        "question": plan.question,
        "entities": list(plan.entities),
        "periods": list(plan.periods),
        "requested_as_of": plan.requested_as_of.isoformat() if plan.requested_as_of else None,
        "obligations": [
            {"obligation_id": item.obligation_id, "kind": item.kind,
             "metric_key": item.metric_key,
             "query_text": item.query_text, "entities": list(item.entities),
             "periods": list(item.periods), "depends_on": list(item.depends_on),
             "required": item.required}
            for item in plan.obligations
        ],
        "evidence": [_evidence_payload(item) for item in evidence],
        "gaps": [
            {"obligation_id": item.obligation_id, "reason_code": item.reason_code,
             "source_kind": item.source_kind, "coverage": item.coverage}
            for item in gaps
        ],
    }


def _parse_draft(response: ProviderResponse, *, max_input_tokens: int, max_output_tokens: int) -> ComposerDraft:
    if type(response) is not ProviderResponse or not isinstance(response.structured, dict):
        raise ValueError("provider returned an invalid structured response")
    if set(response.structured) != {"claims", "limitations"}:
        raise ValueError("provider response must contain only claims and limitations fields")
    raw_claims = response.structured.get("claims")
    raw_limitations = response.structured.get("limitations", [])
    if not isinstance(raw_claims, list) or len(raw_claims) > 64 or not isinstance(raw_limitations, list):
        raise ValueError("provider response has invalid claims or limitations")
    claims: list[ClaimDraft] = []
    for raw in raw_claims:
        if not isinstance(raw, dict):
            raise ValueError("provider claim must be an object")
        allowed = {"claim_id", "obligation_id", "kind", "text", "evidence_ids", "value", "unit"}
        if set(raw) - allowed:
            raise ValueError("provider claim has unsupported fields")
        ids = raw.get("evidence_ids")
        if (not isinstance(ids, list) or len(ids) > 64
                or not all(isinstance(item, str) and 0 < len(item) <= 256 for item in ids)):
            raise ValueError("provider citations must be a list of strings")
        for name in ("claim_id", "obligation_id", "kind", "text"):
            limit = {"claim_id": 128, "obligation_id": 96, "kind": 32, "text": 4_000}[name]
            if not isinstance(raw.get(name), str) or not raw[name] or len(raw[name]) > limit:
                raise ValueError("provider claim is missing a required string")
        if raw.get("value") is not None and (
            not isinstance(raw.get("value"), str) or len(raw["value"]) > 128
        ):
            raise ValueError("claim value must be a string")
        if raw.get("unit") is not None and (
            not isinstance(raw.get("unit"), str) or len(raw["unit"]) > 128
        ):
            raise ValueError("claim unit must be a string")
        claims.append(ClaimDraft(
            claim_id=raw["claim_id"], obligation_id=raw["obligation_id"],
            kind=raw["kind"], text=raw["text"], evidence_ids=tuple(ids),
            value=raw.get("value"), unit=raw.get("unit"),
        ))
    if not all(isinstance(item, str) and len(item) <= 1_000 for item in raw_limitations):
        raise ValueError("provider limitations must be strings")
    input_tokens, output_tokens = response.input_tokens, response.output_tokens
    usage_confirmed = (
        type(input_tokens) is int and type(output_tokens) is int
        and 0 <= input_tokens <= max_input_tokens and 0 <= output_tokens <= max_output_tokens
    )
    return ComposerDraft(
        claims=tuple(claims), limitations=tuple(raw_limitations),
        usage_status="confirmed" if usage_confirmed else "unknown",
        input_tokens=input_tokens if usage_confirmed else None,
        output_tokens=output_tokens if usage_confirmed else None,
        fixture=response.fixture,
    )


class ProviderComposer:
    """Default-off adapter that accepts only an injected non-retrying transport."""

    def __init__(self, config: ProviderComposerConfig, transport: StructuredChatTransport | None = None):
        self.config = config
        self.transport = transport

    def prepare(
        self,
        plan: ComplexChatPlan,
        evidence: tuple[AcceptedSourceEvidence | DerivedEvidence, ...],
        gaps: tuple[SourceGap, ...],
        *,
        deadline: datetime,
        max_input_tokens: int = MAX_INPUT_TOKENS,
        max_output_tokens: int = MAX_OUTPUT_TOKENS,
    ) -> PreparedComposition:
        if self.config.enabled is not True or not self.config.provider_id or not self.config.model or not self.config.credential_ref:
            raise ComposerUnavailable("provider composition is not explicitly configured")
        if self.transport is None or not callable(getattr(self.transport, "count_tokens", None)) or not callable(getattr(self.transport, "dispatch_json", None)):
            raise ComposerUnavailable("structured provider transport is unavailable")
        if deadline.tzinfo is None or deadline.utcoffset() is None:
            raise ComposerUnavailable("composition deadline is invalid")
        input_cap = min(max_input_tokens, self.config.max_input_tokens)
        output_cap = min(max_output_tokens, self.config.max_output_tokens)
        payload = _payload(plan, evidence, gaps)
        try:
            count = self.transport.count_tokens(self.config.model, COMPOSER_CONTRACT, payload)
        except Exception as exc:
            raise ComposerUnavailable("local token preflight failed") from exc
        if type(count) is not int or count < 0 or count > input_cap:
            raise ComposerUnavailable("composition input exceeds the configured token cap")
        return PreparedComposition(
            plan=plan, evidence=evidence, gaps=gaps, deadline=deadline,
            max_input_tokens=input_cap, max_output_tokens=output_cap,
            payload=payload, preflight_input_tokens=count,
        )

    def dispatch(self, prepared: PreparedComposition) -> ComposerDraft:
        if type(prepared) is not PreparedComposition:
            raise ComposerUnavailable("prepared composition is invalid")
        if self.transport is None:
            raise ComposerUnavailable("structured provider transport is unavailable")
        request = ProviderRequest(
            provider_id=self.config.provider_id,
            model=self.config.model,
            credential_ref=self.config.credential_ref,
            system_prompt=COMPOSER_CONTRACT,
            payload=prepared.payload,
            max_input_tokens=prepared.max_input_tokens,
            max_output_tokens=prepared.max_output_tokens,
            deadline=prepared.deadline,
        )
        # One call by contract. This adapter has no retry loop or source fetch.
        response = self.transport.dispatch_json(request)
        return _parse_draft(response, max_input_tokens=prepared.max_input_tokens,
                            max_output_tokens=prepared.max_output_tokens)
