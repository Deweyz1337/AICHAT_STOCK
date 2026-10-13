"""Deterministic classification and bounded planning for complex Chat turns."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date
from typing import Any

from ...domain.complex_chat import (
    Classification,
    ComplexChatPlan,
    ComplexObligation,
    MAX_ENTITIES,
    MAX_OBLIGATIONS,
    MAX_PERIODS,
    MAX_QUESTION_CHARS,
)
from ...domain.contracts import TurnRequest


_COMPLEX_MARKERS = (
    "vi sao", "tai sao", "giai thich", "yeu to nao", "nguyen nhan",
    "phan tich", "danh gia", "phan bien", "chat luong tang truong",
    "tong hop", "ket hop", "co di cung", "moi lien he", "lien quan den",
    "why did", "why has", "explain", "which factors",
    "critique", "quality of growth", "relationship between", "correlate",
    "assess the evidence", "across the two years", "over the period",
)
_EXPLANATION_MARKERS = (
    "vi sao", "tai sao", "giai thich", "yeu to nao", "nguyen nhan",
    "why did", "why has", "explain", "which factors", "evidence says",
)
_COMPARE_MARKERS = (
    "so sanh", "doi chieu", "compare", "contrast",
    "chat luong tang truong", "quality of growth",
    "across the two years", "over the period",
)
_ANALYSIS_MARKERS = (
    "phan tich", "danh gia", "phan bien", "chat luong tang truong",
    "quality of growth", "critique", "assess the evidence",
)
_RELATION_MARKERS = (
    "co di cung", "moi lien he", "lien quan den", "quan he voi", "related party",
    "relationship between", "correlate", "associated with",
)
_OUT_OF_SCOPE_MARKERS = (
    "du bao", "du doan", "trien vong", "gia muc tieu", "nen mua", "nen ban",
    "tin moi nhat", "tin hom nay", "current news", "latest news", "forecast",
    "price target", "should i buy", "should i sell", "recommend a stock",
)
_QUALITY_GROWTH_MARKERS = ("chat luong tang truong", "quality of growth")

# These fixed, non-factual messages may be retained without source receipts.
# Keep the allowlist shared with the persisted-answer revalidator.
OUT_OF_SCOPE_TEMPLATE = "Yêu cầu này cần một capability riêng chưa được mở trong Chat."
ALL_SOURCE_GAPS_TEMPLATE = "Chưa đủ bằng chứng có quyền để tổng hợp câu trả lời."
CLARIFICATION_TEMPLATES = frozenset({
    "Vui lòng rút gọn câu hỏi để tôi xác định đúng phạm vi cần kiểm tra.",
    "Phạm vi vượt giới hạn hai doanh nghiệp hoặc hai kỳ. Vui lòng thu hẹp phạm vi.",
    "Bạn muốn phân tích doanh nghiệp nào? Hãy nêu mã hoặc tên doanh nghiệp.",
    "Để so sánh hoặc kiểm tra quan hệ, vui lòng nêu doanh nghiệp còn lại hoặc hai kỳ cần đối chiếu.",
    "Vui lòng nêu kỳ báo cáo cần kiểm tra.",
    "Bạn muốn kiểm tra chỉ tiêu hoặc khía cạnh nào? Hãy nêu rõ để tôi chọn nguồn phù hợp.",
    "Vui lòng nêu kỳ báo cáo để tôi truy vấn đúng dữ liệu.",
    "Vui lòng dùng cùng loại kỳ báo cáo (năm hoặc quý) để đối chiếu.",
    "Câu hỏi cần nhiều bước vượt giới hạn hiện tại. Vui lòng nêu tối đa hai chỉ tiêu cần đối chiếu.",
    "Vui lòng nêu kỳ báo cáo theo năm hoặc quý; ngày quan sát cụ thể chưa được hỗ trợ.",
})

_METRIC_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("net_revenue", ("doanh thu thuan", "net revenue")),
    ("operating_revenue", ("doanh thu hoat dong", "doanh thu", "operating revenue", "revenue", "sales")),
    ("profit_before_tax", ("loi nhuan truoc thue", "profit before tax", "pbt")),
    ("net_income_after_tax", ("loi nhuan sau thue", "net income", "net profit", "profit after tax", "lnst")),
    ("operating_cash_flow", ("dong tien tu hoat dong kinh doanh", "dong tien kinh doanh", "operating cash flow", "cash flow from operations", "cfo")),
    ("short_term_receivables", ("cac khoan phai thu ngan han", "phai thu", "receivables")),
    ("trade_receivables", ("phai thu khach hang", "trade receivables")),
    ("net_inventories", ("hang ton kho", "net inventories", "inventory")),
    ("gross_margin", ("bien loi nhuan gop", "gross margin")),
    ("net_margin", ("bien loi nhuan rong", "net margin")),
)
_SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9.]{1,9}$")
_YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")
_QUARTER_RE = re.compile(r"\b(?:q|quy\s*)([1-4])\s*(?:nam\s*)?((?:19|20)\d{2})\b", re.IGNORECASE)
_ISO_OBSERVATION_DATE_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}-\d{2}-\d{2}(?!\d)")
_IGNORED_SYMBOLS = frozenset({"API", "R1", "R2", "R3", "R4", "USD", "VND", "Q1", "Q2", "Q3", "Q4"})


def _fold(value: str) -> str:
    value = value.lower().replace("đ", "d")
    return "".join(
        char for char in unicodedata.normalize("NFD", value)
        if unicodedata.category(char) != "Mn"
    )


def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def classify(request: TurnRequest) -> Classification:
    """Classify only explicit cross-source/analysis work as complex.

    Request length alone, multiple lookup words, or a list of tickers never
    upgrades a normal lookup to this route.
    """

    if not isinstance(request, TurnRequest):
        raise TypeError("request must be TurnRequest")
    text = _fold(request.text.strip())
    if not text:
        return Classification(decision="simple", reason_code="simple_lookup")
    if _contains_any(text, _OUT_OF_SCOPE_MARKERS):
        return Classification(decision="out_of_scope", intent="unsupported", reason_code="separate_capability_required")
    # A plain numeric comparison is an existing R1 lookup. R4 only takes a
    # comparison when the user explicitly asks for analysis of evidence or a
    # qualitative explanation, such as growth quality.
    has_compare = _contains_any(text, _COMPARE_MARKERS)
    has_complex_intent = _contains_any(text, _COMPLEX_MARKERS)
    if has_compare and not has_complex_intent:
        return Classification(decision="simple", reason_code="simple_numeric_comparison")
    if not has_complex_intent:
        return Classification(decision="simple", reason_code="simple_lookup")
    if _contains_any(text, _RELATION_MARKERS):
        return Classification(decision="complex", intent="relationship_analysis", reason_code="cross_source_relation")
    if _contains_any(text, _EXPLANATION_MARKERS):
        return Classification(decision="complex", intent="explanation", reason_code="evidence_based_explanation")
    if has_compare and _contains_any(text, _ANALYSIS_MARKERS):
        return Classification(decision="complex", intent="comparison", reason_code="bounded_comparison")
    return Classification(decision="complex", intent="multi_source_synthesis", reason_code="cross_source_synthesis")


def should_handle(request: TurnRequest) -> bool:
    """Return whether the question belongs to this finite complex-question route."""

    return classify(request).decision != "simple"


def _valid_symbol(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().upper()
    if normalized in _IGNORED_SYMBOLS or not _SYMBOL_RE.fullmatch(normalized):
        return None
    return normalized


def _entities(request: TurnRequest) -> tuple[str, ...]:
    values: list[str] = []
    context = request.context if isinstance(request.context, dict) else {}
    for source in (request.ticker, context.get("ticker"), context.get("symbol")):
        symbol = _valid_symbol(source)
        if symbol and symbol not in values:
            values.append(symbol)
    for key in ("complex_entities", "entity_ids", "entities"):
        raw = context.get(key)
        if isinstance(raw, str):
            raw = (raw,)
        if isinstance(raw, (list, tuple)):
            for item in raw:
                if isinstance(item, dict):
                    item = item.get("symbol") or item.get("ticker") or item.get("entity_id")
                symbol = _valid_symbol(item)
                if symbol and symbol not in values:
                    values.append(symbol)
    for symbol in re.findall(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9.]{1,9}(?![A-Za-z0-9])", request.text):
        normalized = _valid_symbol(symbol)
        if normalized and normalized not in values:
            values.append(normalized)
    return tuple(values[: MAX_ENTITIES + 1])


def _periods(request: TurnRequest) -> tuple[str, ...]:
    found: list[str] = []
    folded = _fold(request.text)
    # Do not reinterpret the year portion of an observation date as an annual
    # reporting period. The caller will return a fixed clarification for it.
    period_text = _ISO_OBSERVATION_DATE_RE.sub(" ", folded)
    for quarter, year in _QUARTER_RE.findall(period_text):
        value = f"{year}-Q{quarter}"
        if value not in found:
            found.append(value)
    quarter_years = {value[:4] for value in found}
    for year in _YEAR_RE.findall(period_text):
        if year not in quarter_years and year not in found:
            found.append(year)
    context = request.context if isinstance(request.context, dict) else {}
    raw = context.get("complex_periods", context.get("periods"))
    if isinstance(raw, str):
        raw = (raw,)
    if isinstance(raw, (tuple, list)):
        for item in raw:
            if isinstance(item, str) and re.fullmatch(r"(?:19|20)\d{2}(?:-Q[1-4])?", item.strip().upper()):
                period = item.strip().upper()
                if period not in found:
                    found.append(period)
    return tuple(found[: MAX_PERIODS + 1])


def _as_of(request: TurnRequest) -> date | None:
    value = request.known_as_of
    if not value and isinstance(request.context, dict):
        value = request.context.get("known_as_of")
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def _metrics(text: str) -> tuple[str, ...]:
    found = [metric for metric, aliases in _METRIC_ALIASES if _contains_any(text, aliases)]
    if _contains_any(text, ("doanh thu thuan", "net revenue")):
        found = [metric for metric in found if metric != "operating_revenue"]
    if _contains_any(text, ("phai thu khach hang", "trade receivables")):
        found = [metric for metric in found if metric != "short_term_receivables"]
    if not found and _contains_any(text, _QUALITY_GROWTH_MARKERS):
        found = ["net_revenue", "net_income_after_tax", "operating_cash_flow"]
    return tuple(found)


def _canonical_request_hash(request: TurnRequest, entities: tuple[str, ...], periods: tuple[str, ...]) -> str:
    payload = {
        "text": request.text.strip(),
        "ticker": request.ticker,
        "known_as_of": _as_of(request).isoformat() if _as_of(request) else None,
        "entities": entities,
        "periods": periods,
        "capability_id": request.capability_id,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_plan(request: TurnRequest, *, now: Any = None) -> ComplexChatPlan:
    """Build a closed plan; unresolved scope produces a no-dispatch clarification."""

    if not isinstance(request, TurnRequest):
        raise TypeError("request must be TurnRequest")
    classification = classify(request)
    entities = _entities(request)
    periods = _periods(request)
    request_hash = _canonical_request_hash(request, entities, periods)
    plan_id = f"complex:{request_hash[:24]}"
    question = request.text.strip()
    intent = classification.intent or "unsupported"
    if classification.decision == "out_of_scope":
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent="unsupported", question=question,
            entities=entities[:MAX_ENTITIES], periods=periods[:MAX_PERIODS], requested_as_of=_as_of(request),
            unsupported_reason=classification.reason_code,
        )
    if _ISO_OBSERVATION_DATE_RE.search(question):
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent=intent, question=question,
            entities=entities[:MAX_ENTITIES], periods=(), requested_as_of=_as_of(request),
            clarification="Vui lòng nêu kỳ báo cáo theo năm hoặc quý; ngày quan sát cụ thể chưa được hỗ trợ.",
        )
    if len(question) > MAX_QUESTION_CHARS:
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent=intent, question=question[:MAX_QUESTION_CHARS],
            entities=entities[:MAX_ENTITIES], periods=periods[:MAX_PERIODS], requested_as_of=_as_of(request),
            clarification="Vui lòng rút gọn câu hỏi để tôi xác định đúng phạm vi cần kiểm tra.",
        )
    if len(entities) > MAX_ENTITIES or len(periods) > MAX_PERIODS:
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent=intent, question=question,
            entities=entities[:MAX_ENTITIES], periods=periods[:MAX_PERIODS], requested_as_of=_as_of(request),
            clarification="Phạm vi vượt giới hạn hai doanh nghiệp hoặc hai kỳ. Vui lòng thu hẹp phạm vi.",
        )

    folded = _fold(question)
    metrics = _metrics(folded)
    relation_needed = intent == "relationship_analysis"
    compare_needed = intent == "comparison"
    document_needed = _contains_any(folded, _EXPLANATION_MARKERS) or any(
        token in folded for token in ("tai lieu", "thuyet minh", "document", "filing")
    )
    if not entities:
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent=intent, question=question,
            periods=periods, requested_as_of=_as_of(request),
            clarification="Bạn muốn phân tích doanh nghiệp nào? Hãy nêu mã hoặc tên doanh nghiệp.",
        )
    if compare_needed and len(entities) < 2 and len(periods) < 2:
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent=intent, question=question,
            entities=entities, periods=periods, requested_as_of=_as_of(request),
            clarification="Để so sánh hoặc kiểm tra quan hệ, vui lòng nêu doanh nghiệp còn lại hoặc hai kỳ cần đối chiếu.",
        )
    if (compare_needed or (intent == "explanation" and metrics)) and not periods:
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent=intent, question=question,
            entities=entities, periods=periods, requested_as_of=_as_of(request),
            clarification="Vui lòng nêu kỳ báo cáo cần kiểm tra.",
        )
    if not metrics and not relation_needed and not document_needed:
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent=intent, question=question,
            entities=entities, periods=periods, requested_as_of=_as_of(request),
            clarification="Bạn muốn kiểm tra chỉ tiêu hoặc khía cạnh nào? Hãy nêu rõ để tôi chọn nguồn phù hợp.",
        )
    if metrics and not periods:
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent=intent, question=question,
            entities=entities, requested_as_of=_as_of(request),
            clarification="Vui lòng nêu kỳ báo cáo để tôi truy vấn đúng dữ liệu.",
        )

    obligations: list[ComplexObligation] = []
    metric_axis_ids: dict[tuple[str, str], list[tuple[str, str]]] = {}
    source_periods = tuple(sorted(periods)) if periods else ("—",)
    if periods and any("-Q" in item for item in periods) and any("-Q" not in item for item in periods):
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent=intent, question=question,
            entities=entities, periods=periods, requested_as_of=_as_of(request),
            clarification="Vui lòng dùng cùng loại kỳ báo cáo (năm hoặc quý) để đối chiếu.",
        )
    for metric in metrics:
        for entity in entities:
            axis_ids: list[tuple[str, str]] = []
            for period in source_periods:
                period_part = period if period != "—" else "unspecified"
                obligation_id = f"metric:{metric}:{entity}:{period_part}"
                obligations.append(ComplexObligation(
                    obligation_id=obligation_id,
                    kind="metric",
                    query_text=question,
                    entities=(entity,),
                    periods=(period,) if period != "—" else (),
                    metric_key=metric,
                ))
                axis_ids.append((period, obligation_id))
            metric_axis_ids[(metric, entity)] = axis_ids
    if len(periods) == 2:
        for metric in metrics:
            for entity in entities:
                axis_ids = metric_axis_ids[(metric, entity)]
                ordered_ids = tuple(item_id for _, item_id in sorted(axis_ids, key=lambda item: item[0]))
                obligations.append(ComplexObligation(
                    obligation_id=f"calc:{metric}:{entity}", kind="calculation",
                    query_text=f"Compare {metric} across requested periods for {entity}",
                    entities=(entity,), periods=tuple(sorted(periods)), depends_on=ordered_ids,
                ))
    if document_needed:
        for entity in entities:
            for period in source_periods:
                period_part = period if period != "—" else "unspecified"
                obligations.append(ComplexObligation(
                    obligation_id=f"document:explanation:{entity}:{period_part}",
                    kind="document", query_text=question, entities=(entity,),
                    periods=(period,) if period != "—" else (),
                ))
    if relation_needed:
        relation_periods = source_periods if periods else ("—",)
        for entity in entities:
            for period in relation_periods:
                period_part = period if period != "—" else "unspecified"
                obligations.append(ComplexObligation(
                    obligation_id=f"relationship:requested:{entity}:{period_part}",
                    kind="relationship", query_text=question, entities=(entity,),
                    periods=(period,) if period != "—" else (),
                ))
    if len(obligations) > MAX_OBLIGATIONS:
        return ComplexChatPlan(
            plan_id=plan_id, request_hash=request_hash, intent=intent, question=question,
            entities=entities, periods=periods, requested_as_of=_as_of(request),
            clarification="Câu hỏi cần nhiều bước vượt giới hạn hiện tại. Vui lòng nêu tối đa hai chỉ tiêu cần đối chiếu.",
        )
    return ComplexChatPlan(
        plan_id=plan_id, request_hash=request_hash, intent=intent, question=question,
        entities=entities, periods=periods, requested_as_of=_as_of(request),
        obligations=tuple(obligations),
    )
