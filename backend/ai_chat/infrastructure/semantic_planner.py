from __future__ import annotations

import json
from typing import Any

import requests

from ai_chat.application.semantic_planning import (
    SemanticPlannerUnavailable,
    validate_semantic_plan,
)
from ai_chat.domain.contracts import TurnRequest


SYSTEM_PROMPT = """You are a semantic compiler for a Vietnamese financial chatbot.
Never answer the user's question and never select R1, R2, R3, or R4. Return one JSON object only:
{"confidence":0.0,"clarification":null,"obligations":[{"kind":"structured_fact","entities":["FPT"],"concept_id":"revenue","period":"2025","operation":"lookup","fetch_all":false,"action_types":[],"relation_predicates":[]}]}

Allowed kinds: education, structured_fact, document_fact, corporate_action, comparison, relationship, research.
Allowed operations: lookup, define, coordinate, history, complete_set, set_intersection, set_difference, count, count_compare, temporal_diff, comparison, period_comparison, percentage_change, ratio, difference, reconciliation, aggregation, ranking, breakdown, list, multi_lookup, source_arbitration, maximum, minimum.
Allowed relationship predicates: HAS_BOARD_MEMBER, HAS_EXECUTIVE, HAS_SUBSIDIARY, HAS_ASSOCIATE.

Rules:
- Use only ticker symbols supplied in resolved_tickers. Never invent an entity.
- A mention of BCTC is source context, not automatically a document_fact.
- Market facts, ratios and canonical statement metrics are structured_fact when a normalized value is requested.
- Notes, accounting policies and qualitative passages are document_fact.
- Boards, executives, subsidiaries and associates are relationship.
- Multi-company comparisons may contain several obligations.
- Use research only for open-ended, multi-step synthesis that R1-R3 cannot answer.
- Questions about the prior answer's source, period, scope, audit status or evidence are document_fact.
- Always return at least one obligation, including when clarification is requested.
- If the request is materially ambiguous, set clarification and lower confidence.
- concept_id must be lowercase snake_case, or null when unknown.
"""


class OpenAICompatibleSemanticPlanner:
    provider = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_sec: float = 30.0,
        max_output_tokens: int = 2048,
        reasoning_effort: str = "",
        session: Any | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_sec = timeout_sec
        self.max_output_tokens = max_output_tokens
        self.reasoning_effort = reasoning_effort.strip()
        self._session = session or requests.Session()

    def plan(self, request: TurnRequest, *, tickers: tuple[str, ...]):
        context = request.context if isinstance(request.context, dict) else {}
        compact_context = {
            key: context[key]
            for key in ("ticker", "capability_id", "relation_predicates", "subjects")
            if key in context
        }
        user_payload = {
            "query": request.text,
            "known_as_of": request.known_as_of,
            "locale": request.locale or "vi",
            "resolved_tickers": list(tickers),
            "conversation_context": compact_context,
        }
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0,
            "max_tokens": self.max_output_tokens,
            "stream": False,
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        try:
            response = self._session.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=self.timeout_sec,
            )
        except requests.Timeout as exc:
            raise SemanticPlannerUnavailable("request_timeout") from exc
        except requests.RequestException as exc:
            raise SemanticPlannerUnavailable("request_error") from exc
        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            suffix = str(status_code) if status_code is not None else "error"
            raise SemanticPlannerUnavailable(f"http_{suffix}") from exc
        try:
            envelope = response.json()
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise SemanticPlannerUnavailable("invalid_envelope_json") from exc
        try:
            content = envelope["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise SemanticPlannerUnavailable("invalid_envelope_shape") from exc
        if not isinstance(content, str) or not content.strip():
            finish_reason = _safe_finish_reason(envelope)
            raise SemanticPlannerUnavailable(f"empty_content_{finish_reason}")
        try:
            payload = json.loads(content)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            finish_reason = _safe_finish_reason(envelope)
            raise SemanticPlannerUnavailable(f"invalid_content_json_{finish_reason}") from exc
        raw_usage = envelope.get("usage") if isinstance(envelope, dict) else {}
        raw_usage = raw_usage if isinstance(raw_usage, dict) else {}
        usage = {
            "input_tokens": _optional_int(raw_usage.get("prompt_tokens", raw_usage.get("input_tokens"))),
            "output_tokens": _optional_int(raw_usage.get("completion_tokens", raw_usage.get("output_tokens"))),
        }
        return validate_semantic_plan(
            payload,
            query_text=request.text,
            resolved_tickers=tickers,
            provider=self.provider,
            model=self.model,
            usage=usage,
        )


def _optional_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _safe_finish_reason(envelope: Any) -> str:
    """Return a bounded provider status without exposing model output."""
    try:
        value = str(envelope["choices"][0].get("finish_reason") or "unknown")
    except (KeyError, IndexError, TypeError):
        return "unknown"
    normalized = "".join(character for character in value.lower() if character.isalnum() or character == "_")
    return normalized[:32] or "unknown"
