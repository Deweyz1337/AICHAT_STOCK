from __future__ import annotations

import json
import time
from dataclasses import replace
from typing import Any

import requests

from ai_chat.application.intent_state import sanitize_intent_context
from ai_chat.application.semantic_planning import (
    SemanticPlannerUnavailable,
    validate_semantic_plan,
)
from ai_chat.domain.contracts import TurnRequest
from clawdata.financial_facts import METRICS
from ai_chat.application.operation_contract import ALLOWED_OPERATIONS


SYSTEM_PROMPT = """You are a semantic compiler for a Vietnamese financial chatbot.
Never answer the user's question and never select R1, R2, R3, or R4. Return one JSON object only:
{"confidence":0.0,"clarification":null,"obligations":[{"kind":"structured_fact","entities":["FPT"],"concept_id":"net_revenue","period":"2025","operation":"lookup","fetch_all":false,"action_types":[],"relation_predicates":[]}]}

Allowed kinds: education, structured_fact, document_fact, corporate_action, comparison, relationship, research.
Allowed operations: {allowed_operations}.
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
- conversation_context.intent_context contains request slots, never proven financial values. Preserve unchanged slots in follow-ups, and honor explicit current changes.
- Return at least one obligation for an executable plan. When clarification is needed, return obligations=[].
- If the request is materially ambiguous, set clarification and lower confidence.
- concept_id must be lowercase snake_case, or null when unknown.
- For a canonical financial metric, use its exact ID from canonical_metric_ids. Do not rename IDs or replace a broader analysis with one matching metric.
- Preserve every explicitly requested ticker, including symbols whose data may be unavailable. Do not treat exchange names as companies.
- Preserve separate observation periods for separate lookups. Use period="latest" for a latest observation; do not replace it with another year named in the query.
- Set period=null when neither the user nor resolved follow-up context requests a period. Never invent latest as a default.
- A question combining current/latest and named historical years needs separate obligations. Do not apply current/latest to the historical comparison.
- For numeric change over two periods use difference (currency change), percentage_change (growth percent), or period_comparison (two observations). temporal_diff is for changes in relationship membership, not financial amounts.
- A request to cite a reference or label a result as tham khảo is still a lookup/source requirement; it is not source_arbitration by itself. Use source_arbitration only for explicit cross-source language such as hai nguồn, hai tài liệu, giữa các nguồn, or source A/source B. Preserve the requested metric and period, and do not turn this relation into numeric comparison.
- Source comparison does not require choosing a preferred source unless the user explicitly asks which source to prefer, select, or use to resolve a conflict. Retain both source observations when they disagree and do not invent a change rate.
- Count and set operations describe entities or membership; they are not aliases for comparing numeric values. Maximum/minimum require a defined comparison set; never replace counterparty detail with a company's aggregate metric.
- Debt group balances (nhóm 2, 3, 4, 5) are document amounts, not npl_ratio. npl_ratio is a percentage and cannot answer a currency amount or each debt group. Keep detail as document_fact with concept_id=null if no canonical metric exists.
- Bounded financial-document topics use only these finite concept IDs: loan_industry_breakdown (a lender's loan balance by borrower industry), borrower_companies (named companies in the lender-to-borrower direction), lender_debt_ranking (banks/lenders ranked by debt owed by the issuer), and collateral_assets (assets or projects explicitly pledged for the issuer's debt). Use document_fact for these topics and preserve the direction; do not replace one with aggregate loans or a related-party table.
- A definition such as "thế chấp là gì" is education and does not enter these document topics. If one request contains multiple independent document topics, emit separate document_fact obligations when possible instead of collapsing them into the first topic.
- A lookup plus causal explanation are separate obligations. Preserve the lookup even when the explanation needs research.
- A comparison of concepts without requested company values is education; a mixed education-and-values request has separate obligations.
- A causal attribution or a multi-hop relation path is not a single metric or a single ownership predicate. Use research when no supported operation expresses the request.
- Write clarification in the user's locale and ask only for the missing information.
"""
SYSTEM_PROMPT = SYSTEM_PROMPT.replace('{allowed_operations}', ', '.join(sorted(ALLOWED_OPERATIONS)))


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
            key: context[key][:80]
            for key in ("ticker", "capability_id")
            if isinstance(context.get(key), str)
        }
        for key in ("relation_predicates", "subjects"):
            values = context.get(key)
            if isinstance(values, (list, tuple)):
                compact_context[key] = [value[:160] for value in values[:12] if isinstance(value, str)]
        for key in ("intent_context", "previous_intent_context"):
            intent = sanitize_intent_context(context.get(key))
            if intent:
                compact_context[key] = intent
        query_text = context.get("resolved_query_text")
        query_text = query_text[:6000] if isinstance(query_text, str) and query_text.strip() else request.text
        user_payload = {
            "query": query_text,
            "original_query": request.text,
            "known_as_of": request.known_as_of,
            "locale": request.locale or "vi",
            "resolved_tickers": list(tickers),
            "canonical_metric_ids": [metric.key for metric in METRICS],
            "financial_document_topic_ids": [
                "loan_industry_breakdown",
                "borrower_companies",
                "lender_debt_ranking",
                "collateral_assets",
            ],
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
        attempts = []
        try:
            response = self._post_completion(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=self.timeout_sec,
                attempts=attempts,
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
        result = validate_semantic_plan(
            payload,
            query_text=query_text,
            resolved_tickers=tickers,
            provider=self.provider,
            model=self.model,
            usage=usage,
        )
        return replace(result, diagnostics={'provider_attempts': attempts})

    def _post_completion(self, url, *, attempts=None, **kwargs):
        """One bounded retry for transient HTTP failures within the same budget."""
        deadline = time.monotonic() + self.timeout_sec
        attempts = attempts if attempts is not None else []
        def send(options):
            started = time.perf_counter()
            observation = {'attempt': len(attempts) + 1}
            try:
                result = self._session.post(url, **options)
                observation['http_status'] = getattr(result, 'status_code', None)
                return result
            except requests.RequestException as exc:
                observation['error_type'] = type(exc).__name__
                raise
            finally:
                observation['elapsed_ms'] = round((time.perf_counter() - started) * 1000)
                attempts.append(observation)
        response = send(kwargs)
        if getattr(response, "status_code", None) not in {429, 502, 503, 504}:
            return response
        try:
            error = response.json().get("error", {})
            code = error.get("code", "") if isinstance(error, dict) else ""
        except (ValueError, AttributeError):
            code = ""
        if code in {"insufficient_quota", "quota_exceeded", "billing_hard_limit_reached"}:
            return response
        retry_after = (getattr(response, "headers", {}) or {}).get("Retry-After", "0.5")
        try:
            delay = float(retry_after)
        except (TypeError, ValueError):
            # Unknown server deadline: do not retry earlier than requested.
            return response
        if not 0 <= delay <= 2 or deadline - time.monotonic() <= delay + 1:
            return response
        response.close()
        time.sleep(delay)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise requests.Timeout("semantic planner budget exhausted")
        return send({**kwargs, "timeout": remaining})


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
