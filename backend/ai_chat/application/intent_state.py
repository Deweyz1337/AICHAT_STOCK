"""Bounded conversation request state, independent of retrieved financial facts.

This module resolves explicit slot edits in follow-up questions. It never copies
values or claims from an earlier answer, and does not replace the query planner.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from dataclasses import replace
from datetime import date
from typing import Iterable

from ai_chat.domain.contracts import Obligation, TurnRequest
from ai_chat.domain.intent import reporting_scope_spans, reporting_scopes, resolve_temporal_intent, source_knowledge_cutoff


_SCOPE_RE = re.compile(
    r"hợp\s+nhất|hop\s+nhat|consolidated|riêng(?:\s+lẻ)?|rieng(?:\s+le)?|standalone|separate",
    re.IGNORECASE,
)
_UNIT_RE = re.compile(r"(?:tỷ|ty|triệu|trieu|nghìn|nghin|ngàn|ngan)\s*(?:đồng|dong|vnd)|(?:đồng|dong|vnd)", re.IGNORECASE)
_QUARTER_RE = re.compile(r"\b(?:quý|quy|q|quarter)\s*(IV|III|II|I|[1-4])\b(?:\s*(?:[/.-]\s*|(?:năm|nam|year)\s*)?(20\d{2}))?", re.IGNORECASE)
_YTD_RE = re.compile(r"(?:lũy\s+kế|luỹ\s+kế|luy\s+ke)\s*(\d{1,2})\s*tháng(?:\s*(?:năm|nam)?\s*(20\d{2}))?", re.IGNORECASE)
_PERIOD_RE = re.compile(
    r"(?:lũy\s+kế|luỹ\s+kế|luy\s+ke)\s*\d{1,2}\s*tháng(?:\s*(?:năm|nam)?\s*20\d{2})?"
    r"|(?:quý|quy|q|quarter)\s*(?:IV|III|II|I|[1-4])\b(?:\s*(?:[/.-]\s*|(?:năm|nam|year)\s*)?20\d{2})?"
    r"|\b20\d{2}-\d{1,2}-\d{1,2}\b|\b\d{1,2}[/.\-]\d{1,2}[/.\-]20\d{2}\b"
    r"|(?:năm|nam|year)\s*20\d{2}",
    re.IGNORECASE,
)
_TEXT_FIELDS = {
    "ticker": 12, "query_text": 6000, "period": 80, "scope": 24,
    "operation": 48, "operand_order": 24, "unit": 48, "known_as_of": 32, "source_turn_id": 64,
    "period_basis": 24, "period_kind": 24,
    "period_from": 80, "period_to": 80,
}


def _fold(value: str) -> str:
    value = str(value).translate({0x0110: "D", 0x0111: "d"})
    return "".join(c for c in unicodedata.normalize("NFD", value).casefold() if unicodedata.category(c) != "Mn")


def sanitize_intent_context(value: object, *, include_original: bool = True) -> dict:
    """Allow only request slots; arbitrary answer blobs never enter this state."""
    if not isinstance(value, dict):
        return {}
    clean = {
        key: value[key].strip()[:limit]
        for key, limit in _TEXT_FIELDS.items()
        if isinstance(value.get(key), str) and value[key].strip()
    }
    if clean.get("ticker"):
        ticker = clean["ticker"].upper()
        if re.fullmatch(r"[A-Z0-9]{2,8}", ticker):
            clean["ticker"] = ticker
        else:
            clean.pop("ticker")
    if clean.get("scope") not in {None, "consolidated", "separate", "both"}:
        clean.pop("scope")
    metrics = value.get("metric_keys")
    if isinstance(metrics, (list, tuple)):
        clean["metric_keys"] = list(dict.fromkeys(
            item for item in metrics[:24]
            if isinstance(item, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}", item)
        ))
    periods = value.get("periods")
    if isinstance(periods, (list, tuple)):
        clean["periods"] = list(dict.fromkeys(item for item in periods[:8] if isinstance(item, str) and re.fullmatch(r"20\d{2}-\d{2}-\d{2}", item)))
    if include_original:
        original = sanitize_intent_context(value.get("original_intent_context"), include_original=False)
        if original:
            clean["original_intent_context"] = original
    return clean


def _text_slots(text: str, *, previous_period: str = "") -> dict:
    slots: dict = {}
    # "Dùng báo cáo riêng thay cho hợp nhất" names the target first; the
    # discarded scope must not become a second requested operand.
    scope_text = re.split(r"thay\s+cho|instead\s+of", text, maxsplit=1, flags=re.IGNORECASE)[0]
    scopes = reporting_scopes(scope_text)
    consolidated = "consolidated" in scopes
    separate = "separate" in scopes
    if consolidated or separate:
        slots["scope"] = "both" if consolidated and separate else "consolidated" if consolidated else "separate"
    cutoff = source_knowledge_cutoff(text)
    if cutoff:
        slots["known_as_of"] = cutoff
    unit = _UNIT_RE.search(text)
    if unit:
        folded_unit = _fold(unit.group())
        slots["unit"] = "tỷ đồng" if folded_unit.startswith("ty") else "triệu đồng" if folded_unit.startswith("trieu") else "nghìn đồng" if folded_unit.startswith(("nghin", "ngan")) else "đồng"
    quarter = _QUARTER_RE.search(text)
    ytd = _YTD_RE.search(text)
    if quarter:
        number = quarter.group(1).upper()
        quarter_number = {"I": 1, "II": 2, "III": 3, "IV": 4}.get(number) or int(number)
        year_text = quarter.group(2) or (previous_period[:4] if re.match(r"20\d{2}", previous_period) else "")
        if year_text:
            month, year = quarter_number * 3, int(year_text)
            slots.update(period=date(year, month, calendar.monthrange(year, month)[1]).isoformat(), period_basis="quarter")
    elif ytd:
        year_text = ytd.group(2) or (previous_period[:4] if re.match(r"20\d{2}", previous_period) else "")
        month = int(ytd.group(1))
        if year_text and 1 <= month <= 12:
            year = int(year_text)
            slots.update(period=date(year, month, calendar.monthrange(year, month)[1]).isoformat(), period_basis="year_to_date")
    else:
        temporal = resolve_temporal_intent(text)
        if temporal.period_explicit:
            slots["period"] = temporal.requested_as_of
            slots["period_basis"] = "annual" if re.search(r"\b(?:năm|nam|year)\s*20\d{2}\b", text, re.IGNORECASE) else "instant"
    return slots


def _is_slot_followup(text: str) -> bool:
    folded = _fold(text).strip(" .?!")
    return bool(
        re.match(r"^(?:doi|chuyen|thay)\s+(?:sang|thanh|qua)\b", folded)
        or re.match(r"^(?:cua\s+[a-z]{2,5}\s+thi\s+sao|quay\s+lai\s+[a-z]{2,5})\b", folded)
        or re.match(r"^(?:con\s+)?(?:luy ke\s+\d+\s+thang|quy\s*(?:[1-4]|iv|iii|ii|i)\b|nam\s+20\d{2})", folded)
        or re.match(r"^(?:con\s+)?(?:(?:theo|dung)\s+)?(?:bao cao\s+|bctc\s+)?(?:rieng(?: le)?|hop nhat)\b", folded)
        or re.search(r"\b(?:cau|yeu cau)\s+(?:hoi\s+)?(?:ban dau|dau tien)\b", folded)
        or re.match(r"^(?:hay\s+)?(?:quy doi|doi don vi|tinh bang|chuyen don vi)\b", folded)
    )


def _replace_dimension(query: str, pattern: re.Pattern, replacement: str) -> str:
    if pattern.search(query):
        return pattern.sub(lambda _match: replacement, query)
    return f"{query.rstrip(' .?')}; {replacement}"


def resolve_conversation_request(request: TurnRequest, *, resolved_tickers: tuple[str, ...] = ()) -> TurnRequest:
    """Resolve supported slot edits without changing the original user message.

    Entity edits require symbols resolved by the upstream entity resolver.
    New independent questions and unsupported edits keep their own wording.
    """
    context = dict(request.context or {})
    previous = sanitize_intent_context(context.get("intent_context"))
    text = request.text.strip()
    from ai_chat.application.evidence_followup import is_evidence_followup
    if previous and is_evidence_followup(text):
        # Inspecting sources does not replace the financial request to which
        # later ticker/period edits refer. The answer ledger remains separate.
        context["resolved_query_text"] = text
        context["provenance_followup"] = True
        return replace(request, context=context)
    followup = bool(previous.get("query_text") and _is_slot_followup(text))
    original_reference = bool(re.search(r"\b(?:cau|yeu cau)\s+(?:hoi\s+)?(?:ban dau|dau tien)\b", _fold(text)) or (_fold(text).startswith("quay lai") and "ban dau" in _fold(text)))
    base = sanitize_intent_context(previous.get("original_intent_context"), include_original=False) if original_reference else previous
    if not base:
        base = previous
    overrides = _text_slots(text, previous_period=str(base.get("period") or ""))
    ticker = request.ticker
    explicit_change = re.search(r"(?:(?:đổi|doi|chuyển|chuyen|thay)\s+(?:sang|thành|thanh|qua)|của|cua|quay\s+lại|quay\s+lai)\s+([A-Za-z]{2,5})\b", text, re.IGNORECASE)
    if explicit_change and _fold(explicit_change.group(0)).split(maxsplit=1)[0] in {"cua", "quay"} and not _is_slot_followup(text):
        # "của FPT Telecom" in a fresh source question names an organization;
        # it is not a conversational ticker edit. Keep the short, explicit
        # follow-up forms ("Của FPT thì sao?" / "Quay lại FPT") available.
        explicit_change = None
    changed_ticker = None
    if explicit_change:
        candidate = explicit_change.group(1).upper()
        if candidate in {str(symbol).upper() for symbol in resolved_tickers}:
            changed_ticker = candidate
            ticker = changed_ticker
    from clawdata.financial_facts import resolve_metric_keys
    metric_change, _ = resolve_metric_keys(None, user_message=text)
    ticker_only_change = bool(explicit_change and not re.sub(r"\b(?:thi|sao)\b|[\s.?!,]", "", _fold(text[explicit_change.end():])))
    if followup and explicit_change and ticker_only_change and not metric_change and not changed_ticker and re.fullmatch(r"[A-Z]{2,5}", explicit_change.group(1)):
        # A symbol lacking catalog coverage must not silently target the old
        # company or overwrite the original request with a fragment.
        context["intent_context"] = previous
        context["intent_unresolved_entity"] = explicit_change.group(1)
        context["resolved_query_text"] = text
        context["intent_followup_resolved"] = False
        return replace(request, context=context)
    # A recognized prefix alone is not permission to ignore an unsupported
    # change such as "Đổi sang lợi nhuận". Keep that question for the planner.
    followup = followup and bool(overrides or changed_ticker or original_reference)
    if changed_ticker and explicit_change and not original_reference:
        remainder = text[explicit_change.end():]
        for pattern in (_PERIOD_RE, _SCOPE_RE, _UNIT_RE):
            remainder = pattern.sub(" ", remainder)
        # The entity edit can be composed with the supported slot edits. Any
        # other content (e.g. a new metric) belongs to the planner, not to a
        # silent rewrite of the preceding metric's query.
        words = set(re.findall(r"\w+", _fold(remainder)))
        if words - {"thi", "sao", "theo", "bao", "cao", "bctc", "nam", "ngay", "tai", "va", "don", "vi"}:
            followup = False
    current = dict(base) if followup else {}
    query = str(base.get("query_text") or text) if followup else text
    if original_reference and not explicit_change:
        ticker = base.get("ticker") or ticker
    if followup:
        prior_ticker = str(base.get("ticker") or "")
        ticker = ticker or prior_ticker
        if ticker and prior_ticker and ticker.upper() != prior_ticker.upper():
            query = re.sub(rf"(?<!\w){re.escape(prior_ticker)}(?!\w)", lambda _match: ticker.upper(), query, flags=re.IGNORECASE)
        if "scope" in overrides and overrides["scope"] != "both":
            replacement = "hợp nhất" if overrides["scope"] == "consolidated" else "riêng lẻ"
            matches = reporting_scope_spans(query)
            if matches:
                for start, end, _ in reversed(matches):
                    query = query[:start] + replacement + query[end:]
            else:
                query += f"; báo cáo {replacement}"
        if "period" in overrides:
            for key in ("periods", "period_from", "period_to", "period_kind"):
                current.pop(key, None)
            matched = _PERIOD_RE.search(text)
            period_phrase = matched.group() if matched else overrides["period"]
            if overrides.get("period_basis") in {"year_to_date", "quarter"} and not re.search(r"20\d{2}", period_phrase):
                period_phrase += f" năm {overrides['period'][:4]}"
            query = _replace_dimension(query, _PERIOD_RE, period_phrase)
        if "unit" in overrides:
            query = _replace_dimension(query, _UNIT_RE, overrides["unit"])
            extra_request = re.split(r"\s+và\s+|\s+va\s+", text, maxsplit=1, flags=re.IGNORECASE)
            if len(extra_request) == 2:
                query += f"; {extra_request[1]}"
    current.update(overrides)
    current["query_text"] = query[:6000]
    if ticker:
        current["ticker"] = str(ticker).upper()
    cutoff = source_knowledge_cutoff(text, request.known_as_of or current.get("known_as_of"))
    if cutoff:
        current["known_as_of"] = cutoff
    current = sanitize_intent_context(current)
    context["intent_context"] = current
    if previous:
        context["previous_intent_context"] = previous
    context["resolved_query_text"] = current["query_text"]
    context["intent_followup_resolved"] = followup
    if current.get("ticker"):
        context["ticker"] = current["ticker"]
    return replace(request, ticker=current.get("ticker") or request.ticker, known_as_of=cutoff, context=context)


def build_intent_context(request: TurnRequest, obligations: Iterable[Obligation] = (), *, source_turn_id: str = "") -> dict:
    """Snapshot normalized request slots after planning, before any retrieval."""
    context = request.context or {}
    intent = sanitize_intent_context(context.get("intent_context"))
    if context.get("provenance_followup") or context.get("intent_unresolved_entity"):
        return intent
    query = str(context.get("resolved_query_text") or request.text)
    intent.update(_text_slots(query, previous_period=str(intent.get("period") or "")))
    intent["query_text"] = query
    if request.ticker:
        intent["ticker"] = request.ticker
    if request.known_as_of:
        intent["known_as_of"] = request.known_as_of
    obligations = tuple(obligations)
    requirements = [obligation.requirements for obligation in obligations if obligation.requirements is not None]
    metrics = [metric for required in requirements for metric in required.metric_keys]
    if not metrics:
        metrics = [obligation.concept_id for obligation in obligations if obligation.concept_id]
    if metrics:
        intent["metric_keys"] = list(dict.fromkeys(metrics))
    if obligations:
        operations = list(dict.fromkeys(required.operation for required in requirements)) or list(dict.fromkeys(obligation.operation for obligation in obligations))
        intent["operation"] = operations[0] if len(operations) == 1 else "multi_lookup"
        periods = list(dict.fromkeys(obligation.period for obligation in obligations if obligation.period))
        if len(periods) == 1 and not intent.get("period"):
            intent["period"] = periods[0]
    for source, target in (
        ("requested_period", "period"), ("requested_period_from", "period_from"),
        ("requested_period_to", "period_to"), ("requested_scope", "scope"),
        ("requested_unit", "unit"), ("knowledge_as_of", "known_as_of"),
        ("period_kind", "period_kind"),
        ("operand_order", "operand_order"),
    ):
        values = list(dict.fromkeys(str(getattr(required, source)) for required in requirements if getattr(required, source, None) is not None))
        if len(values) == 1:
            intent[target] = values[0]
        elif target == "scope" and len(values) > 1:
            intent[target] = "both"
    periods = list(dict.fromkeys(str(period) for required in requirements for period in required.requested_periods))
    if periods:
        intent["periods"] = periods
    if source_turn_id:
        intent["source_turn_id"] = source_turn_id
    intent = sanitize_intent_context(intent)
    if not intent.get("original_intent_context"):
        intent["original_intent_context"] = sanitize_intent_context(intent, include_original=False)
    return intent
