"""Deterministic final answer composition and publication guard.

The executor and source adapters own facts, calculations, and evidence.  This
module only turns the already accepted claim set into compact user content and
an explicit block/provenance contract.  It deliberately has no model, search,
document parser, or arithmetic capability.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date
from decimal import Context, Decimal, DecimalException, InvalidOperation, ROUND_HALF_EVEN, localcontext
from typing import Any, Callable, Iterable

from ai_chat.application.answer_validation import (
    _claim_obligation_ids,
    _is_derived,
    _parse_claim_period,
    _receipts_for_claim,
    _requirement_gap_text,
    _REASON_TEXT,
)
from ai_chat.application.presenter import format_claim_value
from ai_chat.application.financial_arithmetic import convert_value, display_unit, unit_spec
from ai_chat.domain.contracts import Answer, EvidenceReceipt, Obligation
from clawdata.financial_facts import METRICS


PRESENTATION_VERSION = "answer-content-v1"
PRESENTATION_POLICY_VERSION = "answer-content-v1"
_METRICS_BY_KEY = {item.key: item for item in METRICS}
_RELATION_CONCEPTS = {
    "subsidiaries": "công ty con",
    "associates": "công ty liên kết",
    "ownership_shareholders": "cổ đông",
    "board_of_directors": "hội đồng quản trị",
    "executive_management": "ban điều hành",
    "supervisory_board": "ban kiểm soát",
    "shareholders": "cổ đông",
}
_NUMERIC_FIELDS = {
    "value", "value_scaled", "amount", "numeric_value", "result", "contribution",
}
_KNOWN_PREFIXES = (
    "Chỉ xác nhận được các phần có bằng chứng phù hợp; yêu cầu chưa được đáp ứng đầy đủ.",
    "Yêu cầu mới được đáp ứng một phần; chưa đủ bằng chứng để kết luận toàn bộ.",
)

# Output requirements are attached to normalized goals by
# ``output_requirements.py``.  Keep the renderer's vocabulary local so this
# module remains a pure projection layer and can still read legacy dict
# representations from persisted turns.
_OUTPUT_COMPONENT_ALIASES = {
    "result": "result",
    "answer": "result",
    "value": "result",
    "formula": "formula",
    "calculation": "formula",
    "operands": "operands",
    "inputs": "operands",
    "input": "operands",
    "sources": "sources",
    "source": "sources",
    "source_context": "sources",
    "citation": "sources",
    "education": "education",
}
_OUTPUT_COMPONENT_ORDER = ("result", "formula", "operands", "sources", "education")
_PERIOD_KIND_ALIASES = {
    "annual": "annual",
    "annually": "annual",
    "year": "annual",
    "yearly": "annual",
    "fy": "annual",
    "y": "annual",
    "quarter": "quarter",
    "quarterly": "quarter",
    "q": "quarter",
    "month": "month",
    "monthly": "month",
    "m": "month",
    "half year": "half_year",
    "halfyear": "half_year",
    "h1": "half_year",
    "h2": "half_year",
}


class PresentationGuardError(ValueError):
    """Raised by an integration caller when a block is not traceable."""


def _claim_refs(answer: Answer) -> tuple[dict[str, Any], ...]:
    refs: list[dict[str, Any]] = []
    used: set[str] = set()
    for index, claim in enumerate(answer.claims):
        source_id = str(claim.get("claim_id") or "")
        ref_id = f"claim:{source_id}" if source_id else f"claim:index:{index}"
        if ref_id in used:
            ref_id = f"{ref_id}:{index}"
        used.add(ref_id)
        receipts = _receipts_for_claim(answer, claim, index)
        evidence_ids = tuple(dict.fromkeys(
            str(value) for value in claim.get("evidence_ids", ()) if value
        )) or tuple(receipt.evidence_id for receipt in receipts)
        refs.append({
            "ref_id": ref_id,
            "index": index,
            "claim_id": source_id or None,
            "obligation_ids": list(_claim_obligation_ids(claim)),
            "evidence_ids": list(dict.fromkeys(evidence_ids)),
        })
    return tuple(refs)


def _fold(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "").casefold()).strip()


def _clean_markup(value: object) -> str:
    text = str(value or "").strip()
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"__([^_]+)__", r"\1", text)
    return text.strip()


def _claim_unit(claim: dict[str, Any]) -> str:
    return str(claim.get("unit") or "").strip()


def _metric_label(claim: dict[str, Any]) -> str:
    metric = str(claim.get("metric") or "")
    if metric in _METRICS_BY_KEY:
        return _METRICS_BY_KEY[metric].label
    label = _clean_markup(claim.get("label") or claim.get("subject") or "")
    if label and not re.fullmatch(r"[A-Za-z0-9_.:-]+", label):
        return label
    concept = str(claim.get("concept_id") or "")
    if concept in _RELATION_CONCEPTS:
        return _RELATION_CONCEPTS[concept]
    return label or "Kết quả"


def _ticker(claim: dict[str, Any], receipts: Iterable[EvidenceReceipt] = ()) -> str:
    ticker = str(claim.get("ticker") or "").strip().upper()
    if ticker:
        return ticker
    for receipt in receipts:
        value = receipt.metadata.get("ticker")
        if value:
            return str(value).strip().upper()
    return ""


def _period_text(claim: dict[str, Any], receipts: Iterable[EvidenceReceipt] = ()) -> str:
    # A derived result's top-level ``FY``/``Q`` marker is often only a
    # shorthand.  Its operands carry the actual input periods and both must
    # survive the final projection (for example 2025 versus 2024 growth).
    if _is_derived(claim):
        derived_periods: list[str] = []
        operands = claim.get("operands") or ()
        operands = operands.values() if isinstance(operands, dict) else operands
        for operand in operands:
            if isinstance(operand, dict):
                period = _period_text(operand)
                if period:
                    derived_periods.append(period.removeprefix("kỳ "))
        if not derived_periods:
            source_periods = claim.get("source_periods") or claim.get("input_periods") or ()
            if isinstance(source_periods, dict):
                source_periods = source_periods.values()
            if isinstance(source_periods, str):
                source_periods = (source_periods,)
            derived_periods.extend(str(value).strip() for value in source_periods if value)
        if derived_periods:
            unique = tuple(dict.fromkeys(derived_periods))
            return "các kỳ " + " và ".join(unique)
    raw = claim.get("period") or claim.get("period_end") or claim.get("date")
    year = claim.get("year")
    if raw:
        raw_text = str(raw)
        if year and raw_text.upper() in {"FY", "Y", "ANNUAL"}:
            return f"năm {year}"
        if year and re.fullmatch(r"Q[1-4]", raw_text, re.I):
            return f"quý {raw_text[1]}/{year}"
        if raw_text.upper() in {"FY", "Y", "ANNUAL"}:
            return "kỳ báo cáo"
        if re.fullmatch(r"Q[1-4]", raw_text, re.I):
            return f"quý {raw_text[1]}"
        parsed = _parse_claim_period(claim)
        if parsed and re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_text[:10]):
            return f"kỳ {raw_text[:10]}"
        return f"kỳ {raw_text}"
    operand_periods: list[str] = []
    operands = claim.get("operands") or ()
    operands = operands.values() if isinstance(operands, dict) else operands
    for operand in operands:
        if isinstance(operand, dict):
            period = _period_text(operand)
            if period:
                operand_periods.append(period.removeprefix("kỳ "))
    if operand_periods:
        unique = tuple(dict.fromkeys(operand_periods))
        return "các kỳ " + " và ".join(unique)
    for receipt in receipts:
        raw = receipt.metadata.get("cell_period") or receipt.metadata.get("period_end") or receipt.metadata.get("period")
        if raw:
            return f"kỳ {str(raw)[:10]}"
    return ""


def _scope_text(claim: dict[str, Any], receipts: Iterable[EvidenceReceipt] = ()) -> str:
    raw = _fold(claim.get("scope"))
    if not raw:
        for receipt in receipts:
            raw = _fold(receipt.metadata.get("scope") or receipt.metadata.get("consolidation_scope"))
            if raw:
                break
    if raw in {"consolidated", "hop nhat", "hợp nhất"}:
        return "hợp nhất"
    if raw in {"separate", "standalone", "rieng le", "riêng lẻ", "riêng"}:
        return "riêng lẻ"
    # Unknown scope identifiers are useful in provenance metadata but are not
    # safe user-facing labels.  The UI follows the same known-label policy.
    return ""


def _value_from_claim(claim: dict[str, Any]) -> Any:
    for key in ("value", "value_scaled", "amount", "numeric_value", "result"):
        if claim.get(key) is not None:
            return claim[key]
    metric = str(claim.get("metric") or "")
    if metric and claim.get(metric) is not None:
        return claim[metric]
    return None


def _numeric_claim(claim: dict[str, Any]) -> bool:
    return _value_from_claim(claim) is not None or any(claim.get(key) is not None for key in _NUMERIC_FIELDS)


def _coordinate_values(value: object) -> tuple[str, ...]:
    """Normalize a source coordinate without using evidence IDs as identity."""
    if isinstance(value, dict):
        value = value.values()
    elif isinstance(value, str):
        value = (value,)
    if not isinstance(value, (list, tuple, set)):
        value = (value,) if value else ()
    return tuple(sorted(dict.fromkeys(
        _fold(item) for item in value if _fold(item)
    )))


def _source_coordinate(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> tuple[Any, ...] | None:
    """Return the most specific immutable source coordinate available.

    Planner executions can emit separate evidence receipts for one source
    cell.  Those receipts must not make an identical fact look different, but
    a formatted value from another source must not be merged by accident.
    Source cell IDs are the preferred coordinate; a document locator is the
    bounded fallback when the claim has no cell ID.
    """
    sources: list[dict[str, Any]] = [claim]
    sources.extend(
        receipt.metadata for receipt in receipts
        if isinstance(receipt.metadata, dict)
    )
    cell_ids: set[str] = set()
    documents: set[str] = set()
    locators: set[str] = set()
    row_paths: set[str] = set()
    column_paths: set[str] = set()
    for source in sources:
        cell_values = _coordinate_values(source.get("source_cell_ids"))
        if not cell_values:
            cell_values = _coordinate_values(source.get("source_cell_id"))
        if not cell_values:
            cell_values = _coordinate_values(source.get("cell_ids"))
        if not cell_values:
            cell_values = _coordinate_values(source.get("cell_id"))
        cell_ids.update(cell_values)
        document = _fold(source.get("document_version_id"))
        locator = _fold(source.get("source_locator"))
        if document:
            documents.add(document)
        if locator:
            locators.add(locator)
        row_path = _coordinate_values(source.get("row_path"))
        column_path = _coordinate_values(source.get("column_path"))
        if row_path:
            row_paths.add("/".join(row_path))
        if column_path:
            column_paths.add("/".join(column_path))
    if cell_ids:
        return (
            "source_cells",
            tuple(sorted(cell_ids)),
            tuple(sorted(documents)),
            tuple(sorted(locators)),
        )
    if documents and locators:
        return (
            "document_locator",
            tuple(sorted(documents)),
            tuple(sorted(locators)),
            tuple(sorted(row_paths)),
            tuple(sorted(column_paths)),
        )
    return None


def _canonical_decimal(value: Decimal) -> str:
    if value.is_zero():
        return "0"
    return format(value.normalize(), "f")


def _basis_key(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> tuple[tuple[str, str], ...]:
    values: list[tuple[str, str]] = []
    keys = (
        "comparability_basis",
        "basis",
        "accounting_basis",
        "presentation_basis",
        "adjusted_basis",
        "reported_basis",
        "restated",
        "is_restated",
    )
    sources: list[dict[str, Any]] = [claim]
    sources.extend(
        receipt.metadata for receipt in receipts
        if isinstance(receipt.metadata, dict)
    )
    for source in sources:
        for key in keys:
            if source.get(key) is not None:
                values.append((key, _fold(source[key])))
    # Receipt order reflects execution order, not financial meaning.  A
    # stable sorted set prevents the same basis from acquiring two keys when
    # R1 and R2 return their receipts in opposite order.
    return tuple(sorted(dict.fromkeys(values)))


def _source_dicts(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> tuple[dict[str, Any], ...]:
    return (
        claim,
        *tuple(
            receipt.metadata for receipt in receipts
            if isinstance(receipt.metadata, dict)
        ),
    )


def _period_kind(value: object) -> str:
    folded = _fold(value).replace("_", " ")
    if folded in _PERIOD_KIND_ALIASES:
        return _PERIOD_KIND_ALIASES[folded]
    if re.fullmatch(r"q[1-4]", folded):
        return "quarter"
    if re.fullmatch(r"h[12]", folded):
        return "half_year"
    return folded


def _period_kind_identity(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> tuple[str, ...]:
    receipts = tuple(receipts)
    receipt_values = tuple(
        _period_kind(source.get(key))
        for source in _source_dicts(claim, receipts)[1:]
        for key in ("period_kind", "report_period_kind", "frequency")
        if source.get(key) is not None and _period_kind(source.get(key))
    )
    claim_values = tuple(
        _period_kind(claim.get(key))
        for key in ("period_kind", "report_period_kind", "frequency")
        if claim.get(key) is not None and _period_kind(claim.get(key))
    )
    # Receipts fill missing claim fields, while an explicit disagreement is
    # retained as two identity values.  This prevents a malformed claim from
    # being silently repaired into an apparently identical fact.
    if receipt_values or claim_values:
        return tuple(sorted(dict.fromkeys((*claim_values, *receipt_values))))
    operands = claim.get("operands") or ()
    operands = operands.values() if isinstance(operands, dict) else operands
    operand_values = tuple(
        _period_kind(operand.get(key))
        for operand in operands
        if isinstance(operand, dict)
        for key in ("period_kind", "report_period_kind", "frequency")
        if operand.get(key) is not None and _period_kind(operand.get(key))
    )
    return tuple(sorted(dict.fromkeys(operand_values)))


def _parse_source_period(source: dict[str, Any]) -> date | None:
    if not isinstance(source, dict):
        return None
    parsed = _parse_claim_period({
        "period": source.get("period") or source.get("cell_period"),
        "year": source.get("year"),
    })
    if parsed:
        return parsed
    for key in ("period_end", "date", "period", "cell_period"):
        raw = source.get(key)
        if isinstance(raw, date):
            return raw
        try:
            parsed = date.fromisoformat(str(raw or "")[:10])
        except ValueError:
            parsed = None
        if parsed:
            return parsed
    return None


def _period_identity(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> tuple[str, ...]:
    receipts = tuple(receipts)
    receipt_periods = tuple(
        period
        for source in _source_dicts(claim, receipts)[1:]
        for period in (_parse_source_period(source),)
        if period is not None
    )
    claim_periods = tuple(
        period
        for period in (_parse_source_period(claim),)
        if period is not None
    )
    periods = tuple(dict.fromkeys((*claim_periods, *receipt_periods)))
    if not periods:
        operands = claim.get("operands") or ()
        operands = operands.values() if isinstance(operands, dict) else operands
        periods = tuple(
            period
            for operand in operands
            if isinstance(operand, dict)
            for period in (_parse_source_period(operand),)
            if period is not None
        )
    return tuple(sorted(dict.fromkeys(period.isoformat() for period in periods)))


def _identity_values(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt],
    keys: tuple[str, ...],
    *,
    normalize: Callable[[object], str] = _fold,
) -> tuple[str, ...]:
    receipts = tuple(receipts)
    receipt_values = tuple(
        normalize(source.get(key))
        for source in _source_dicts(claim, receipts)[1:]
        for key in keys
        if source.get(key) is not None and normalize(source.get(key))
    )
    claim_values = tuple(
        normalize(claim.get(key))
        for key in keys
        if claim.get(key) is not None and normalize(claim.get(key))
    )
    return tuple(sorted(dict.fromkeys((*claim_values, *receipt_values))))


def _scope_identity(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> tuple[str, ...]:
    receipts = tuple(receipts)
    values: list[str] = []
    for source in _source_dicts(claim, receipts)[1:]:
        raw = source.get("scope") or source.get("consolidation_scope")
        if raw is None and source.get("consolidated") is not None:
            raw = "consolidated" if source.get("consolidated") else "separate"
        if raw is not None and _fold(raw):
            values.append(_fold(raw))
    raw = claim.get("scope") or claim.get("consolidation_scope")
    if raw is not None and _fold(raw):
        values.append(_fold(raw))
    return tuple(sorted(dict.fromkeys(values)))


def _unit_identity(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> tuple[str, ...]:
    return _identity_values(claim, tuple(receipts), ("unit", "currency"))


def _metric_identity(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> str:
    receipts = tuple(receipts)
    values: list[str] = []
    for source in _source_dicts(claim, receipts):
        value = source.get("metric") or source.get("metric_key")
        if value and _fold(value):
            values.append(_fold(value))
    if values:
        return "|".join(sorted(dict.fromkeys(values)))
    for key in ("concept_id", "label"):
        value = claim.get(key)
        if value and _fold(value):
            return _fold(value)
    return ""


def _formula_identity(value: object) -> str:
    """Normalize spacing only; arithmetic operators remain semantic data."""
    return re.sub(r"\s+", " ", str(value or "").strip()).casefold()


def _claim_operation_identity(claim: dict[str, Any]) -> str:
    operation = _fold(claim.get("operation"))
    if operation in {"", "lookup", "coordinate", "value", "observed", "direct"}:
        return ""
    return operation


def _financial_fact_semantic_key(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> tuple[Any, ...] | None:
    """Identify one accepted numeric fact for presentation-only coalescing.

    This intentionally requires a canonical metric, finite scalar, and a
    source coordinate.  Evidence IDs and obligation IDs stay out of the key:
    the same fact may be returned by several planner obligations, and their
    provenance is merged into the single rendered block below.
    """
    if (
        not _numeric_claim(claim)
        or _relation_claim(claim)
        or str(claim.get("claim_type") or "").casefold() == "company_published_explanation"
    ):
        return None
    raw_value = _value_from_claim(claim)
    value = _decimal(raw_value)
    if value is None or not value.is_finite():
        return None
    metric = _metric_identity(claim, receipts)
    if not metric:
        return None
    receipts = tuple(receipts)
    coordinate = _source_coordinate(claim, receipts)
    if coordinate is None:
        return None
    derived = _is_derived(claim)
    operation = _claim_operation_identity(claim)
    formula = _formula_identity(claim.get("formula")) if derived else ""
    period = _period_identity(claim, receipts)
    period_kind = _period_kind_identity(claim, receipts)
    scope = _scope_identity(claim, receipts)
    unit = _unit_identity(claim, receipts)
    return (
        "financial-fact-v2",
        "derived" if derived else "fact",
        _ticker(claim, receipts),
        metric,
        _canonical_decimal(value),
        period,
        period_kind,
        scope,
        unit,
        operation,
        formula,
        _basis_key(claim, receipts),
        coordinate,
    )


def _format_exact(value: Decimal) -> str:
    """Render a finite Decimal without consulting the caller's context."""
    if value.is_zero():
        return "0"
    rendered = format(value.copy_abs(), "f")
    integer, dot, fraction = rendered.partition(".")
    grouped = format(int(integer), ",").replace(",", ".")
    fraction = fraction.rstrip("0")
    body = f"{grouped},{fraction}" if dot and fraction else grouped
    return f"-{body}" if value.is_signed() else body


def _round_display(value: Decimal, places: int) -> str:
    """Mirror the bounded display rounding without calling the presenter."""
    if not value.is_finite():
        return str(value)
    places = max(0, int(places))
    digits = max(1, len(value.as_tuple().digits))
    integer_digits = max(0, value.copy_abs().adjusted() + 1)
    precision = max(28, digits + 8, integer_digits + places + 8)
    quantizer = Decimal((0, (1,), -places))
    try:
        with localcontext(Context(
            prec=precision,
            rounding=ROUND_HALF_EVEN,
            Emin=-999_999_999,
            Emax=999_999_999,
            capitals=1,
            clamp=0,
        )):
            rounded = value.quantize(quantizer, rounding=ROUND_HALF_EVEN)
    except DecimalException:
        return _format_exact(value)
    if not value.is_zero() and rounded.is_zero():
        return _format_exact(value)
    return _format_exact(rounded)


def _independent_display_value(value: Any, unit: str | None, *, preserve_raw: bool = False) -> str:
    """Render a claim without the primary presenter or any new calculation.

    This is deliberately a small local projection of the already accepted
    scalar.  It exists for the formatter-failure path and for the publication
    guard, so a presenter exception can never bypass the invariant check.
    """
    number = _decimal(value)
    if number is None:
        return f"{value} {unit}".rstrip()
    if preserve_raw:
        return f"{value} {unit}".rstrip()
    details = unit_spec(unit)
    if details and details[0] == "VND" and details[1] == Decimal(1) and number.copy_abs() >= Decimal("1000000000"):
        try:
            scaled = convert_value(number, "VND", "billion VND").value
            return f"{_round_display(scaled, 1)} tỷ VND"
        except Exception:
            return f"{_format_exact(number)} {unit}".rstrip()
    rendered = _round_display(number, 2)
    label = display_unit(unit)
    return f"{rendered}{(' ' + label) if label else ''}"


def _primary_display_value(value: Any, unit: str | None) -> str:
    rendered = format_claim_value(value, unit)
    canonical = display_unit(unit)
    if canonical == "điểm phần trăm":
        rendered = rendered.replace("percentage points", canonical)
    return rendered


def _relation_claim(claim: dict[str, Any]) -> bool:
    return str(claim.get("concept_id") or "") in _RELATION_CONCEPTS


def _quote_is_table(quote: str) -> bool:
    return any("|" in line for line in quote.splitlines())


def _typed_roster_names(claim: dict[str, Any]) -> tuple[str, ...]:
    """Read names only when the source adapter supplied typed roster data."""
    for key in ("members", "member_names", "entities", "companies"):
        raw = claim.get(key)
        if isinstance(raw, (list, tuple)):
            names = tuple(str(value).strip() for value in raw if str(value).strip())
            if names:
                return names
    return ()


def _obligation_label(item: Obligation | None, claim: dict[str, Any]) -> str:
    concept = str(claim.get("concept_id") or (item.concept_id if item else "") or "")
    if concept in _RELATION_CONCEPTS:
        return _RELATION_CONCEPTS[concept]
    if item and item.requirements and item.requirements.qualitative_concept in _RELATION_CONCEPTS:
        return _RELATION_CONCEPTS[item.requirements.qualitative_concept]
    return _metric_label(claim)


def _claim_obligation_map(
    answer: Answer,
    obligations: tuple[Obligation, ...],
    refs: tuple[dict[str, Any], ...],
) -> dict[int, tuple[str, ...]]:
    by_id = {item.obligation_id: item for item in obligations}
    authority = answer.routing_metadata.get("answer_authority")
    result: dict[int, list[str]] = {index: list(ref.get("obligation_ids") or ()) for index, ref in enumerate(refs)}
    if isinstance(authority, dict):
        for item in authority.get("obligations") or ():
            if not isinstance(item, dict):
                continue
            for key in ("direct_claim_indices", "reference_claim_indices"):
                for index in item.get(key) or ():
                    try:
                        index = int(index)
                    except (TypeError, ValueError):
                        continue
                    if 0 <= index < len(refs):
                        result.setdefault(index, []).append(str(item.get("obligation_id")))
    if len(obligations) == 1:
        for index in result:
            if not result[index]:
                result[index].append(obligations[0].obligation_id)
    return {
        index: tuple(dict.fromkeys(value for value in values if value in by_id))
        for index, values in result.items()
    }


def _authority_reference_indexes(answer: Answer) -> set[int]:
    authority = answer.routing_metadata.get("answer_authority")
    if not isinstance(authority, dict):
        return set()
    return {int(index) for index in authority.get("reference_claim_indices") or () if str(index).isdigit()}


def _component_kind(value: object) -> str:
    if isinstance(value, dict):
        value = value.get("component_kind") or value.get("component_type") or value.get("kind")
    elif isinstance(value, str):
        pass
    else:
        value = getattr(value, "component_kind", None) or getattr(value, "component_type", None)
    return _OUTPUT_COMPONENT_ALIASES.get(_fold(value), "")


def _ordered_components(values: Iterable[object]) -> tuple[str, ...]:
    found = {
        kind for value in values
        if (kind := _component_kind(value))
    }
    return tuple(kind for kind in _OUTPUT_COMPONENT_ORDER if kind in found)


def _claim_output_components(
    claim: dict[str, Any],
    obligation_ids: Iterable[str] = (),
    obligations_by_id: dict[str, Obligation] | None = None,
) -> tuple[str, ...]:
    """Resolve components for the goals that own one claim.

    The goal mapping is deliberately supplied by the caller.  Looking at a
    claim's metric alone would let a formula required for one goal leak into a
    neighboring lookup goal in a mixed request.
    """
    by_id = obligations_by_id or {}
    requirements: list[object] = []
    for obligation_id in obligation_ids:
        item = by_id.get(str(obligation_id))
        if item is None:
            continue
        requirements.extend(getattr(item, "output_requirements", ()) or ())
    explicit = _ordered_components(requirements)
    if explicit:
        return explicit
    # Legacy callers did not carry the output contract.  Keep the already
    # verified calculation legible in that path without deriving any new
    # value; explicit contracts remain authoritative when present.
    if _is_derived(claim) and str(claim.get("formula") or "").strip() and isinstance(
        claim.get("operands"), (dict, list, tuple),
    ) and len(claim.get("operands") or ()) >= 2:
        return ("result", "formula", "operands", "sources")
    return ("result",)


def _iter_operands(claim: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    raw = claim.get("operands") or ()
    if isinstance(raw, dict):
        raw = raw.values()
    if not isinstance(raw, (list, tuple, set)):
        return ()
    return tuple(value for value in raw if isinstance(value, dict))


def _claim_source_values(claim: dict[str, Any]) -> tuple[str, ...]:
    values: list[str] = []
    for key in ("evidence_ids", "source_cell_ids", "source_evidence_ids"):
        raw = claim.get(key) or ()
        if isinstance(raw, str):
            raw = (raw,)
        if isinstance(raw, (list, tuple, set)):
            values.extend(str(value) for value in raw if value)
    return tuple(dict.fromkeys(values))


def _operand_matches_claim(
    operand: dict[str, Any],
    candidate: dict[str, Any],
    candidate_receipts: tuple[EvidenceReceipt, ...],
) -> bool:
    operand_sources = set(_claim_source_values(operand))
    candidate_sources = set(_claim_source_values(candidate))
    if operand_sources and candidate_sources.intersection(operand_sources):
        return True

    operand_value = _decimal(_value_from_claim(operand))
    candidate_value = _decimal(_value_from_claim(candidate))
    if operand_value is None or candidate_value is None or operand_value != candidate_value:
        return False
    operand_metric = _metric_identity(operand)
    candidate_metric = _metric_identity(candidate, candidate_receipts)
    if operand_metric and candidate_metric and operand_metric != candidate_metric:
        return False
    operand_ticker = _fold(operand.get("ticker"))
    candidate_ticker = _fold(_ticker(candidate, candidate_receipts))
    if operand_ticker and candidate_ticker and operand_ticker != candidate_ticker:
        return False
    operand_periods = set(_period_identity(operand))
    candidate_periods = set(_period_identity(candidate, candidate_receipts))
    if operand_periods and candidate_periods and not operand_periods.intersection(candidate_periods):
        return False
    operand_scopes = set(_scope_identity(operand))
    candidate_scopes = set(_scope_identity(candidate, candidate_receipts))
    if operand_scopes and candidate_scopes and not operand_scopes.intersection(candidate_scopes):
        return False
    return bool(operand_metric or operand_ticker or operand_periods or operand_scopes)


def _derived_operands_have_direct_blocks(
    answer: Answer,
    claim: dict[str, Any],
    index: int,
    obligation_ids: Iterable[str],
    mapping: dict[int, tuple[str, ...]],
    reference_indexes: set[int],
) -> bool:
    """Return true when each derived input is already rendered as a fact.

    A calculation-only claim has to keep its inline inputs.  When the source
    execution also returned one accepted fact claim per operand, those fact
    blocks are the readable input list and repeating it in the derived block
    adds no information.  Obligation and reference-role checks keep an
    unrelated lookup from being consumed as calculation support.
    """
    operands = _iter_operands(claim)
    if not _is_derived(claim) or not operands:
        return False
    owner_ids = set(str(value) for value in obligation_ids if value)
    if not owner_ids:
        owner_ids = set(str(value) for value in _claim_obligation_ids(claim) if value)
    if not owner_ids:
        return False
    used: set[int] = set()
    for operand in operands:
        matched = False
        for candidate_index, candidate in enumerate(answer.claims):
            if candidate_index == index or candidate_index in used:
                continue
            if candidate_index in reference_indexes or _is_derived(candidate):
                continue
            candidate_ids = set(str(value) for value in mapping.get(candidate_index, ()) if value)
            if not candidate_ids:
                candidate_ids = set(str(value) for value in _claim_obligation_ids(candidate) if value)
            if not candidate_ids.intersection(owner_ids):
                continue
            receipts = _receipts_for_claim(answer, candidate, candidate_index)
            if _operand_matches_claim(operand, candidate, receipts):
                used.add(candidate_index)
                matched = True
                break
        if not matched:
            return False
    return True


def _render_components_for_claim(
    answer: Answer,
    claim: dict[str, Any],
    index: int,
    components: tuple[str, ...],
    obligation_ids: Iterable[str],
    mapping: dict[int, tuple[str, ...]],
    reference_indexes: set[int],
) -> tuple[str, ...]:
    if "operands" not in components:
        return components
    if not _derived_operands_have_direct_blocks(
        answer,
        claim,
        index,
        obligation_ids,
        mapping,
        reference_indexes,
    ):
        return components
    return tuple(component for component in components if component != "operands")


def _source_context_labels(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> tuple[str, ...]:
    """Return short human source labels while leaving technical IDs in metadata."""
    receipts = tuple(receipts)
    sources: list[dict[str, Any]] = [claim]
    sources.extend(
        receipt.metadata for receipt in receipts
        if isinstance(receipt.metadata, dict)
    )
    sources.extend(_iter_operands(claim))
    labels: list[str] = []
    for source in sources:
        context = source.get("source_context") or source.get("citation")
        if isinstance(context, dict):
            context = context.get("title") or context.get("document") or context.get("label")
        if isinstance(context, str) and context.strip():
            labels.append(_clean_markup(context))
            continue
        title = (
            source.get("table_title")
            or source.get("document_title")
            or source.get("document_name")
            or source.get("source_name")
            or source.get("report_title")
        )
        page = source.get("page_start") or source.get("page")
        if title:
            label = _clean_markup(title)
            if page:
                label += f" (trang {page})"
            labels.append(label)
            continue
        source_label = source.get("source_label") or source.get("source")
        if isinstance(source_label, str) and source_label.strip():
            labels.append(_clean_markup(source_label))
    labels = list(dict.fromkeys(label for label in labels if label))
    if labels:
        return tuple(labels)
    if receipts or claim.get("evidence_ids"):
        return ("bằng chứng đã kiểm chứng",)
    return ()


def _source_context_text(
    claim: dict[str, Any],
    receipts: Iterable[EvidenceReceipt] = (),
) -> str:
    labels = _source_context_labels(claim, receipts)
    if not labels:
        return ""
    return "Nguồn dữ liệu: " + "; ".join(labels) + "."


def _operand_text(
    operand: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
    value_renderer: Callable[[Any, str | None], str],
) -> str:
    value = _value_from_claim(operand)
    if value is None:
        return _metric_label(operand)
    rendered = value_renderer(value, _claim_unit(operand) or None)
    details = ", ".join(
        detail for detail in (_period_text(operand), _scope_text(operand, receipts)) if detail
    )
    label = _metric_label(operand)
    result = f"{label}: {rendered}"
    return result + (f" ({details})" if details else "")


def _calculation_component_text(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
    components: tuple[str, ...],
    value_renderer: Callable[[Any, str | None], str],
) -> tuple[str, ...]:
    if not _is_derived(claim):
        return ()
    details: list[str] = []
    formula = _clean_markup(claim.get("formula") or "")
    if "formula" in components and formula:
        details.append(f"Công thức: {formula}.")
    operands = _iter_operands(claim)
    if "operands" in components and operands:
        rendered = tuple(_operand_text(operand, (), value_renderer) for operand in operands)
        rendered = tuple(value for value in rendered if value)
        if rendered:
            details.append("Số liệu đầu vào: " + "; ".join(rendered) + ".")
    return tuple(details)


def _claim_text(
    claim: dict[str, Any],
    item: Obligation | None,
    receipts: tuple[EvidenceReceipt, ...],
    *,
    reference_only: bool = False,
    value_renderer: Callable[[Any, str | None], str] = _primary_display_value,
    components: Iterable[str] | None = None,
    mixed_reference: bool = False,
) -> str:
    selected_components = _ordered_components(components or ("result",))
    if components is None:
        selected_components = (
            "result", "formula", "operands", "sources"
        ) if _is_derived(claim) else ("result",)
    concept = str(claim.get("concept_id") or "")
    ticker = _ticker(claim, receipts)
    period = _period_text(claim, receipts)
    scope = _scope_text(claim, receipts)
    company = f" của {ticker}" if ticker else ""
    if _relation_claim(claim):
        label = _obligation_label(item, claim)
        if reference_only:
            prefix = "Tài liệu có thông tin liên quan về" if concept == "ownership_shareholders" else "Tài liệu có thông tin về"
            text = f"{prefix} {label}{company}"
        else:
            names = _typed_roster_names(claim)
            if names:
                text = f"Danh sách {label}{company}: " + "; ".join(names) + "."
            else:
                text = f"Tài liệu ghi nhận {label}{company}."
            if claim.get("complete") is not True and claim.get("completeness_verified") is not True:
                text += " Danh sách trong nguồn chưa được xác nhận là đầy đủ."
        details = ", ".join(value for value in (period, scope) if value)
        return text + (f" ({details})" if details else "")

    # An issuer-written explanation is a source claim with its own provenance
    # contract. Keep it separate from a computed difference or percentage;
    # this branch renders only the accepted literal quote and its source
    # context, without treating the prose as an inferred causal result.
    if str(claim.get("claim_type") or "").lower() == "company_published_explanation":
        quote = _clean_markup(claim.get("quote") or claim.get("text") or "")
        if quote and not _quote_is_table(quote):
            if reference_only:
                label = _obligation_label(item, claim)
                if label == "Kết quả":
                    label = "nội dung liên quan"
                text = f"Tài liệu có thông tin liên quan về {label}{company}"
                details = ", ".join(value for value in (period, scope) if value)
                return text + (f" ({details})" if details else "")
            attribution = _clean_markup(claim.get("attribution") or "")
            if attribution and attribution.casefold() not in quote.casefold():
                quote = f"{attribution}: {quote}"
            details = ", ".join(value for value in (period, scope) if value)
            return quote + (f" ({details})" if details else "")

    if _numeric_claim(claim):
        label = _metric_label(claim)
        raw_value = _value_from_claim(claim)
        value = value_renderer(raw_value, _claim_unit(claim) or None) if raw_value is not None else ""
        operation = str(claim.get("operation") or "")
        if operation in {"difference", "percentage_change", "ratio", "sum", "aggregation", "comparison"}:
            prefix = {
                "difference": "Chênh lệch",
                "percentage_change": "Mức thay đổi",
                "ratio": "Tỷ lệ",
                "sum": "Tổng",
                "aggregation": "Tổng hợp",
                "comparison": "Kết quả so sánh",
            }[operation]
            body = f"{prefix} {label.lower()}{company} là {value}."
        else:
            body = f"{label}{company} là {value}."
        if reference_only:
            text = "Dữ liệu tham khảo: " + body[:1].lower() + body[1:]
        else:
            text = body
        details = ", ".join(value for value in (period, scope) if value)
        text += f" ({details})" if details else ""
        if not reference_only and mixed_reference:
            text += " Số liệu này là kết quả của mục tiêu trực tiếp; trong mục tiêu so sánh, nó chỉ dùng để tham khảo."
        if "sources" in selected_components and (
            _is_derived(claim) or not {"formula", "operands"}.intersection(selected_components)
        ):
            source_text = _source_context_text(claim, receipts)
            if source_text:
                text += " " + source_text
        calculation_details = _calculation_component_text(
            claim, receipts, selected_components, value_renderer,
        )
        if calculation_details:
            text += " " + " ".join(calculation_details)
        return text.strip()

    quote = _clean_markup(claim.get("quote") or claim.get("text") or claim.get("object") or "")
    if quote and not _quote_is_table(quote):
        if reference_only:
            label = _obligation_label(item, claim)
            if label == "Kết quả":
                label = "nội dung liên quan"
            text = f"Tài liệu có thông tin liên quan về {label}{company}"
            details = ", ".join(value for value in (period, scope) if value)
            return text + (f" ({details})" if details else "")
        attribution = _clean_markup(claim.get("attribution") or "")
        if attribution and attribution.casefold() not in quote.casefold():
            quote = f"{attribution}: {quote}"
        return quote
    label = _obligation_label(item, claim)
    if quote:
        return f"Đã đối chiếu thông tin về {label}{company} trong tài liệu nguồn."
    return f"Đã có bằng chứng phù hợp cho {label}{company}."


def _education_text(claim: dict[str, Any], locale: str) -> str:
    from ai_chat.application.education import default_education_resolver

    topic = str(claim.get("topic_id") or "")
    resolver = default_education_resolver()
    selected_locale = locale if locale in {"vi", "en", "zh-CN", "zh-TW"} else "vi"
    if topic not in resolver.registry.topics:
        return ""
    return resolver._render(
        (topic,), ("definition", "formula", "interpretation", "caveats"), False, selected_locale,
    )


def _special_output_kind(answer: Answer) -> str | None:
    if answer.claims and all(claim.get("output_type") == "education" for claim in answer.claims):
        return "education"
    if answer.routing_metadata.get("provenance_followup") or (
        answer.claims and all(claim.get("output_type") == "provenance_followup" for claim in answer.claims)
    ):
        return "evidence"
    return None


def _reason_text(reason: str) -> str:
    if reason.startswith("calculation_requires_two_operands"):
        return "Chưa đủ hai số liệu đã kiểm chứng để thực hiện phép tính theo yêu cầu."
    if reason in {"operation_incomplete", "derived_operation_unverified"}:
        return "Chưa có kết quả đã được kiểm chứng cho phần yêu cầu này."
    if reason.startswith("zero_denominator"):
        return "Chưa thể tính tỷ lệ vì số ở mẫu số bằng 0."
    if reason == "entity_contribution_analysis_unsupported":
        return "Chưa kiểm chứng đầy đủ mức đóng góp vào kết quả kinh doanh của các công ty con và công ty liên kết; danh sách hoặc giá trị khoản đầu tư chưa đủ để xếp hạng mức đóng góp."
    if reason == "explanation_metric_mismatch":
        return "Nguồn giải trình được tìm thấy không nói về đúng chỉ tiêu mà câu hỏi yêu cầu."
    if reason == "explanation_cause_unverified":
        return "Nguồn có chỉ tiêu nhưng chưa có câu giải trình nguyên nhân đủ rõ để trích dẫn."
    if reason == "explanation_basis_unverified":
        return "Cơ sở so sánh của nguồn giải trình chưa được xác minh theo đúng yêu cầu."
    if reason in {"explanation_issuer_unverified", "explanation_issuer_mismatch"}:
        return "Chưa xác minh được nguồn giải trình thuộc đúng công ty được hỏi."
    if reason == "explanation_period_unverified":
        return "Chưa xác minh được kỳ báo cáo của nguồn giải trình."
    if reason == "explanation_scope_unverified":
        return "Chưa xác minh được phạm vi hợp nhất hoặc riêng lẻ của nguồn giải trình."
    if reason == "explanation_source_unavailable":
        return "Chưa tìm thấy nguồn giải trình do công ty công bố phù hợp với chỉ tiêu được hỏi."
    if reason in _REASON_TEXT:
        return f"Chưa hoàn tất yêu cầu vì {_REASON_TEXT[reason]}."
    if reason == "obligation_unanswered":
        return "Chưa có kết quả đã kiểm chứng cho một phần yêu cầu."
    if reason == "financial_requirement_unresolved":
        return "Chưa xác định được chỉ tiêu hoặc phép xử lý phù hợp để kết luận."
    if reason == "claims_rejected":
        return "Các bằng chứng không phù hợp đã được loại khỏi kết luận."
    if reason == "latest_period_unverified":
        return "Chưa xác minh được dữ liệu mới nhất tại thời điểm hiện tại; cần xác định kỳ báo cáo trước khi kết luận."
    if reason in {
        "missing_known_period_value", "known_period_value_missing",
        "missing_period_value", "period_value_missing",
        "missing_comparison_period_value",
    }:
        return "Chưa có giá trị đã kiểm chứng cho kỳ báo cáo đã xác định."
    if reason in {
        "missing_company_explanation", "company_explanation_missing",
        "explanation_missing", "explanation_claim_missing",
    }:
        return "Chưa có giải trình nguyên nhân do công ty công bố phù hợp với chỉ tiêu được hỏi."
    if reason in {"entities_incomplete", "missing_entities", "entity_unverified"}:
        return "Chưa đủ bằng chứng đã kiểm chứng cho doanh nghiệp hoặc phạm vi được yêu cầu."
    if reason in {
        "unsupported_concept", "causal_analysis_unsupported", "relationship_path_unsupported",
        "shareholder_relation_unsupported", "operation_unrecognized",
        "operation_not_supported_for_financial_request", "semantic_metric_conflict",
        "semantic_concept_conflict", "semantic_concept_unassigned", "metric_requirement_conflict",
        "requirement_assignment_uncertain", "margin_fair_value_measure_unsupported",
        "sale_proceeds_advances_operand_unsupported", "entity_requirement_unassigned",
        "period_requirement_unassigned", "cross_metric_growth_analysis_unsupported",
    }:
        # These requirement-level reasons already have scoped, localized
        # wording in the validation boundary.  Reuse that wording instead of
        # reducing a fresh gap to a generic notice.
        return _requirement_gap_text((reason,))
    return "Một phần yêu cầu chưa có kết quả đủ điều kiện để kết luận."


def _residual_reasons(answer: Answer) -> tuple[str, ...]:
    """Return the final gap ledger without inventing a new business state."""
    authority = answer.routing_metadata.get("answer_authority")
    if isinstance(authority, dict):
        # Reconciliation is the final business authority.  A stale validator
        # failure must not reappear as a new limitation after fallback.
        return tuple(dict.fromkeys(
            str(value) for value in authority.get("residual_reasons") or () if value
        ))
    reasons: list[str] = []
    validation = answer.routing_metadata.get("semantic_validation")
    if isinstance(validation, dict):
        reasons.extend(str(value) for value in validation.get("failures") or () if value)
    reasons.extend(str(value) for value in answer.routing_metadata.get("requirement_gaps") or () if value)
    return tuple(dict.fromkeys(reasons))


_GENERIC_RESIDUAL_REASONS = {
    "obligation_unanswered",
}


def _authority_reason_contexts(answer: Answer | None) -> dict[str, tuple[dict[str, Any], ...]]:
    """Index final-authority reason entries by code for presentation grouping."""
    if answer is None:
        return {}
    authority = answer.routing_metadata.get("answer_authority")
    if not isinstance(authority, dict):
        return {}
    contexts: dict[str, list[dict[str, Any]]] = {}
    for raw in authority.get("obligations") or ():
        if not isinstance(raw, dict):
            continue
        obligation_id = str(raw.get("obligation_id") or "")
        if not obligation_id:
            continue
        context = dict(raw)
        context["obligation_id"] = obligation_id
        values: list[object] = []
        values.extend(raw.get("reasons") or ())
        values.extend(raw.get("unresolved") or ())
        for value in values:
            reason = str(value or "")
            if reason:
                contexts.setdefault(reason, []).append(context)
    return {key: tuple(value) for key, value in contexts.items()}


def _reason_contexts_for(
    reason: str,
    contexts: dict[str, tuple[dict[str, Any], ...]],
) -> tuple[dict[str, Any], ...]:
    exact = contexts.get(reason)
    if exact:
        return exact
    values: list[dict[str, Any]] = []
    for code, entries in contexts.items():
        if reason.startswith(code + ":") or code.startswith(reason + ":"):
            values.extend(entries)
    return tuple(values)


def _reason_is_period_value(reason: str) -> bool:
    folded = _fold(reason).replace("-", "_")
    return folded in {
        "missing_known_period_value", "known_period_value_missing",
        "missing_period_value", "period_value_missing",
        "missing_comparison_period_value",
    }


def _reason_is_company_explanation(reason: str) -> bool:
    folded = _fold(reason).replace("-", "_")
    return folded in {
        "missing_company_explanation", "company_explanation_missing",
        "explanation_missing", "explanation_claim_missing",
        "explanation_source_unavailable",
    }


_REASON_DEPENDENCY_KEYS = (
    "dependency_id", "dependency", "failure_group", "reason_group",
    "group_id", "root_reason",
)
_REASON_GOAL_KEYS = (
    "goal_id", "goal", "goal_key", "request_goal_id", "answer_goal_id",
)


def _context_value(context: dict[str, Any], keys: Iterable[str]) -> str:
    for key in keys:
        value = context.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _context_scope(context: dict[str, Any]) -> tuple[str, str]:
    dependency = _context_value(context, _REASON_DEPENDENCY_KEYS)
    if dependency:
        return "dependency", _fold(dependency)
    goal = _context_value(context, _REASON_GOAL_KEYS)
    if goal:
        return "goal", _fold(goal)
    obligation = str(context.get("obligation_id") or "").strip()
    if obligation:
        return "obligation", obligation
    return "unscoped", ""


def _context_goal_id(context: dict[str, Any]) -> str:
    value = _context_value(context, _REASON_GOAL_KEYS)
    return value or str(context.get("obligation_id") or "").strip()


def _context_goal_label(context: dict[str, Any]) -> str:
    label = _context_value(context, (
        "goal_label", "goal_name", "goal_title", "display_label",
    ))
    if label:
        return re.sub(r"\s+", " ", label).strip()[:120]
    operation = _fold(context.get("operation"))
    labels = {
        "period_comparison": "so sánh giữa các kỳ",
        "comparison": "so sánh giữa các kỳ",
        "percentage_change": "tính tỷ lệ thay đổi",
        "difference": "tính chênh lệch",
        "ratio": "tính tỷ lệ",
        "aggregation": "tổng hợp số liệu",
        "lookup": "tra cứu số liệu",
    }
    if operation in labels:
        return labels[operation]
    kind = _fold(context.get("kind"))
    kind_labels = {
        "document_fact": "phần tài liệu",
        "company_published_explanation": "phần giải trình của công ty",
        "issuer_performance_explanation": "phần giải trình của công ty",
        "relationship": "quan hệ doanh nghiệp",
        "relationship_graph": "quan hệ doanh nghiệp",
        "structured_fact": "phần số liệu",
        "education": "phần giải thích",
    }
    return kind_labels.get(kind, "phần yêu cầu")


def _context_is_explanation_goal(context: dict[str, Any]) -> bool:
    values = {
        _fold(context.get("concept_id")),
        _fold(context.get("qualitative_concept")),
    }
    return bool(values & {
        "company_explanation",
        "company_published_explanation",
        "issuer_performance_explanation",
    })


def _context_matches_scope(context: dict[str, Any], scope: tuple[str, str]) -> bool:
    return _context_scope(context) == scope


def _related_reason_contexts(
    all_contexts: dict[str, tuple[dict[str, Any], ...]],
    scope: tuple[str, str],
) -> tuple[tuple[str, dict[str, Any]], ...]:
    values: list[tuple[str, dict[str, Any]]] = []
    for code, entries in all_contexts.items():
        for entry in entries:
            if _context_matches_scope(entry, scope):
                values.append((code, entry))
    return tuple(values)


def _reason_kind(reason: str) -> str:
    if _reason_is_period_value(reason):
        return "period_value"
    if reason == "comparison_period_unresolved":
        return "comparison_period"
    if _reason_is_company_explanation(reason):
        return "company_explanation"
    if _reason_has_calculation_meaning(reason):
        return "calculation"
    if reason in {"entities_incomplete", "missing_entities", "entity_unverified"}:
        return "entities"
    return "reason"


def _comparison_reason_can_share_scope(
    reason: str,
    context: dict[str, Any],
    all_contexts: dict[str, tuple[dict[str, Any], ...]],
) -> bool:
    kind = _reason_kind(reason)
    if kind not in {"calculation", "comparison_period"} and reason not in _GENERIC_RESIDUAL_REASONS:
        return False
    scope = _context_scope(context)
    if scope[0] == "unscoped":
        return False
    related = _related_reason_contexts(all_contexts, scope)
    related_kinds = {_reason_kind(code) for code, _ in related}
    if kind in {"calculation", "comparison_period"}:
        return bool(related_kinds & {"calculation", "comparison_period"})
    return bool(related_kinds & {"calculation", "comparison_period"})


def _reason_has_calculation_meaning(reason: str) -> bool:
    return reason.startswith("calculation_requires_two_operands:") or reason in {
        "operation_incomplete", "derived_operation_unverified",
    }


def _reason_group_id(
    reason: str,
    contexts: tuple[dict[str, Any], ...],
    all_contexts: dict[str, tuple[dict[str, Any], ...]],
) -> tuple[str, str]:
    context = contexts[0] if contexts else {}
    obligation_id = str(context.get("obligation_id") or "").strip()
    scope_kind, scope_value = _context_scope(context)
    scoped_value = (
        f"{scope_kind}:{scope_value}" if scope_value else obligation_id
    )
    related = _related_reason_contexts(all_contexts, (scope_kind, scope_value))
    related_codes = tuple(code for code, _ in related)
    related_kinds = {_reason_kind(code) for code in related_codes}
    explanation_goal = any(_context_is_explanation_goal(entry) for _, entry in related)
    kind = _reason_kind(reason)

    # A final-authority dependency or shared goal is the only evidence that
    # lets a missing calculation result and a missing comparison period be
    # presented as one user-facing comparison gap.  Without that edge, keep
    # their obligation scopes separate rather than guessing equivalence.
    if (
        scope_kind in {"dependency", "goal"}
        and _comparison_reason_can_share_scope(reason, context, all_contexts)
    ):
        return (scope_kind, scope_value)

    # Within one obligation, a period-comparison result is the owning gap for
    # its generic operation failure.  This retains the previous scoped
    # behavior while avoiding a global text-level merge.
    if (
        scope_kind == "obligation"
        and kind == "calculation"
        and any(
            entry.get("obligation_id") == obligation_id
            and entry.get("operation") == "period_comparison"
            for entry in all_contexts.get("comparison_period_unresolved", ())
        )
    ):
        return ("comparison_period", scoped_value)

    if kind == "period_value":
        return ("period_value", scoped_value)
    if kind == "comparison_period":
        return ("comparison_period", scoped_value)
    if kind == "company_explanation":
        return ("company_explanation", scoped_value)
    if kind == "calculation":
        return ("calculation", scoped_value)
    if kind == "entities":
        if "company_explanation" in related_kinds or explanation_goal:
            return ("company_explanation", scoped_value)
        return ("entities", scoped_value)
    if reason in _GENERIC_RESIDUAL_REASONS:
        if "company_explanation" in related_kinds or explanation_goal:
            return ("company_explanation", scoped_value)
        if related_kinds & {"calculation", "comparison_period"}:
            return (scope_kind, scope_value) if scope_value else ("calculation", scoped_value)
    return ("reason", scoped_value + ":" + reason if scoped_value else reason)


def _group_reason_text(
    codes: tuple[str, ...],
    group_id: tuple[str, str],
    goal_labels: Iterable[str] = (),
) -> str:
    # Dependency/goal groups may contain an operation failure and its
    # comparison-period consequence.  Pick one bounded explanation for that
    # group; the raw reason codes remain available in the metadata.
    group_kinds = {_reason_kind(reason) for reason in codes}
    if group_id[0] in {"dependency", "goal"} or group_id[1].endswith(":comparison"):
        if "period_value" in group_kinds:
            text = _reason_text(next((reason for reason in codes if _reason_is_period_value(reason)), codes[0]))
        elif "company_explanation" in group_kinds:
            text = _reason_text(next((reason for reason in codes if _reason_is_company_explanation(reason)), "explanation_claim_missing"))
        elif "comparison_period" in group_kinds:
            text = _reason_text("comparison_period_unresolved")
        elif "calculation" in group_kinds:
            calculation = next(
                (reason for reason in codes if reason.startswith("calculation_requires_two_operands:")),
                None,
            )
            text = _reason_text(calculation or "operation_incomplete")
        else:
            selected = tuple(reason for reason in codes if reason not in _GENERIC_RESIDUAL_REASONS) or codes
            text = " ".join(dict.fromkeys(_reason_text(reason) for reason in selected))
    elif group_id[0] == "calculation":
        calculation = next(
            (reason for reason in codes if reason.startswith("calculation_requires_two_operands:")),
            None,
        )
        text = _reason_text(calculation or "operation_incomplete")
    elif group_id[0] == "comparison_period":
        text = _reason_text("comparison_period_unresolved")
    elif group_id[0] == "period_value":
        text = _reason_text(next((reason for reason in codes if _reason_is_period_value(reason)), codes[0]))
    elif group_id[0] == "company_explanation":
        explanation = next((reason for reason in codes if _reason_is_company_explanation(reason)), None)
        text = _reason_text(explanation or "explanation_claim_missing")
    else:
        selected = tuple(reason for reason in codes if reason not in _GENERIC_RESIDUAL_REASONS) or codes
        text = " ".join(dict.fromkeys(_reason_text(reason) for reason in selected))
    labels = tuple(dict.fromkeys(str(label).strip() for label in goal_labels if str(label).strip()))
    if not labels:
        return text
    suffix = labels[0] if len(labels) == 1 else "; ".join(labels)
    return f"{text.rstrip('.')} (mục tiêu: {suffix})."


def _limitation_groups(
    answer: Answer | None,
    reasons: Iterable[str],
) -> list[dict[str, Any]]:
    values = tuple(dict.fromkeys(str(reason) for reason in reasons if reason))
    contexts = _authority_reason_contexts(answer)
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for reason in values:
        reason_contexts = _reason_contexts_for(reason, contexts)
        # A legacy flat ledger has no goal/dependency edge for the generic
        # umbrella.  Preserve the previous bounded behavior there by omitting
        # that umbrella when a scoped reason already names the gap.  Once the
        # final authority supplies contexts, the generic code is folded into
        # its owning dependency instead of being dropped blindly.
        if reason in _GENERIC_RESIDUAL_REASONS and not reason_contexts and any(
            value not in _GENERIC_RESIDUAL_REASONS for value in values
        ):
            continue
        scoped_contexts = reason_contexts or ({},)
        for context in scoped_contexts:
            group_id = _reason_group_id(reason, (context,) if context else (), contexts)
            group = grouped.setdefault(group_id, {
                "group_id": f"{group_id[0]}:{group_id[1]}",
                "reason_codes": [],
                "obligation_ids": [],
                "goal_ids": [],
                "goal_labels": [],
            })
            group["reason_codes"].append(reason)
            obligation_id = str(context.get("obligation_id") or "").strip()
            if obligation_id:
                group["obligation_ids"].append(obligation_id)
            goal_id = _context_goal_id(context)
            if goal_id:
                group["goal_ids"].append(goal_id)
            goal_label = _context_goal_label(context)
            if goal_label:
                group["goal_labels"].append(goal_label)
    output: list[dict[str, Any]] = []
    for group_id, group in grouped.items():
        codes = tuple(dict.fromkeys(group["reason_codes"]))
        obligations = list(dict.fromkeys(group["obligation_ids"]))
        goal_ids = list(dict.fromkeys(group["goal_ids"]))
        goal_labels = list(dict.fromkeys(group["goal_labels"]))
        group = {
            "group_id": group["group_id"],
            "reason_codes": list(codes),
            "obligation_ids": obligations,
            "goal_ids": goal_ids,
            "goal_labels": goal_labels,
            "text": _group_reason_text(codes, group_id, goal_labels),
        }
        output.append(group)
    return output


def _limitation_text(
    reasons: Iterable[str],
    answer: Answer | None = None,
) -> str:
    return " ".join(
        str(group["text"])
        for group in _limitation_groups(answer, reasons)
        if group.get("text")
    )


def _safe_existing_text(answer: Answer) -> str:
    text = str(answer.text or "").strip()
    for prefix in _KNOWN_PREFIXES:
        while text.startswith(prefix):
            text = text[len(prefix):].lstrip("\n ")
    text = re.sub(r"(?m)^Chưa hoàn thành:\s*[^\n]+\.?\s*", "", text).strip()
    text = re.sub(r"(?m)^Bộ phân tích yêu cầu gặp lỗi; câu trả lời này dùng luồng dự phòng\.?\s*", "", text).strip()
    return text


def _presentation_blocks(
    answer: Answer,
    obligations: tuple[Obligation, ...],
    refs: tuple[dict[str, Any], ...],
    mapping: dict[int, tuple[str, ...]],
    *,
    minimal: bool = False,
    locale: str = "vi",
) -> tuple[list[dict[str, Any]], str]:
    reference_indexes = _authority_reference_indexes(answer)
    by_id = {item.obligation_id: item for item in obligations}
    blocks: list[dict[str, Any]] = []
    special_kind = _special_output_kind(answer)
    if special_kind:
        if special_kind == "evidence":
            kind = special_kind
            all_claim_ids = [ref["ref_id"] for ref in refs]
            all_indexes = list(range(len(answer.claims)))
            all_evidence_ids = list(dict.fromkeys(
                evidence_id for ref in refs for evidence_id in ref.get("evidence_ids") or ()
            ))
            all_obligation_ids = list(dict.fromkeys(
                obligation_id for values in mapping.values() for obligation_id in values
            ))
            blocks.append({
                "kind": kind,
                "text": answer.text,
                "claim_ids": all_claim_ids,
                "claim_indices": all_indexes,
                "evidence_ids": all_evidence_ids,
                "obligation_ids": all_obligation_ids,
                "provenance": {"claim_indices": all_indexes, "evidence_ids": all_evidence_ids},
            })
            return blocks, answer.text

        # Education content is canonical registry text.  Render it per claim
        # so an unresolved neighboring goal can receive its own limitation
        # block without copying adapter notices into the definition block.
        claim_order = range(len(answer.claims))
    else:
        claim_order = sorted(
            range(len(answer.claims)),
            key=lambda index: (not _is_derived(answer.claims[index]), index),
        )
    for index in claim_order:
        claim = answer.claims[index]
        ref = refs[index]
        evidence_ids = list(ref.get("evidence_ids") or ())
        obligation_ids = list(mapping.get(index) or ())
        item = by_id.get(obligation_ids[0]) if obligation_ids else None
        receipts = _receipts_for_claim(answer, claim, index)
        if claim.get("output_type") == "education":
            text = _education_text(claim, locale)
            kind = "education"
            related = False
            components = ("education",)
        else:
            related = index in reference_indexes
            components = _claim_output_components(claim, obligation_ids, by_id)
            components = _render_components_for_claim(
                answer,
                claim,
                index,
                components,
                obligation_ids,
                mapping,
                reference_indexes,
            )
            text = _claim_text(
                claim,
                item,
                receipts,
                reference_only=related,
                components=components,
            )
            kind = "reference" if related else "result"
        if not text:
            continue
        block = {
            "kind": kind,
            "text": text,
            "claim_ids": [ref["ref_id"]],
            "claim_indices": [index],
            "evidence_ids": evidence_ids,
            "obligation_ids": obligation_ids,
            "provenance": {
                "claim_indices": [index],
                "evidence_ids": evidence_ids,
            },
            "required_output_components": list(components),
            "text_source_index": index,
            "reference_claim_indices": [index] if related else [],
        }
        if kind == "reference":
            block["related_only"] = True
        blocks.append(block)
    blocks = _deduplicate_financial_blocks(answer, blocks)
    authority = answer.routing_metadata.get("answer_authority") or {}
    reasons = list(_residual_reasons(answer))
    if reasons and answer.state in {"partial", "insufficient"}:
        reason_values = list(dict.fromkeys(reasons))
        if reason_values:
            limitation = _limitation_text(reason_values, answer)
            if limitation:
                block = {
                    "kind": "limitation",
                    "text": limitation,
                    "claim_ids": [],
                    "claim_indices": [],
                    "evidence_ids": [],
                    "obligation_ids": list((authority.get("unresolved_obligation_ids") or ()) if isinstance(authority, dict) else ()),
                    "reason_codes": reason_values,
                    "reason_groups": _limitation_groups(answer, reason_values),
                    "provenance": {"claim_indices": [], "evidence_ids": []},
                }
                blocks.append(block)
    if not blocks:
        text = _safe_existing_text(answer)
        if not text:
            text = "Chưa có đủ bằng chứng đã kiểm chứng để trả lời yêu cầu này."
        blocks.append({
            "kind": "notice",
            "text": text,
            "claim_ids": [],
            "claim_indices": [],
            "evidence_ids": [],
            "obligation_ids": [],
            "provenance": {"claim_indices": [], "evidence_ids": []},
        })
    text = "\n\n".join(block["text"] for block in blocks if block.get("text"))
    return blocks, text


def _build_presentation(
    answer: Answer,
    obligations: tuple[Obligation, ...],
    *,
    minimal: bool = False,
    locale: str = "vi",
) -> tuple[dict[str, Any], str]:
    refs = _claim_refs(answer)
    mapping = _claim_obligation_map(answer, obligations, refs)
    blocks, text = _presentation_blocks(answer, obligations, refs, mapping, minimal=minimal, locale=locale)
    authority = answer.routing_metadata.get("answer_authority")
    presentation: dict[str, Any] = {
        "version": PRESENTATION_VERSION,
        "policy_version": PRESENTATION_POLICY_VERSION,
        "locale": locale,
        "blocks": blocks,
        "claim_refs": list(refs),
        "state": answer.state,
        "claim_count": len(answer.claims),
        "evidence_ids": list(dict.fromkeys(receipt.evidence_id for receipt in answer.evidence)),
    }
    if isinstance(authority, dict):
        for key in (
            "direct_obligation_ids", "partial_obligation_ids", "unresolved_obligation_ids",
            "reference_claim_indices", "residual_reasons",
        ):
            presentation[key] = authority.get(key, [])
    return presentation, text


def _decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError):
        return None


def _canonical_claim_text(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
    *,
    reference_only: bool = False,
    item: Obligation | None = None,
    components: Iterable[str] | None = None,
    mixed_reference: bool = False,
) -> str:
    """Return the projection the guard can recompute without the presenter."""
    return _claim_text(
        claim,
        item,
        receipts,
        reference_only=reference_only,
        value_renderer=_independent_display_value,
        components=components,
        mixed_reference=mixed_reference,
    )


def _merge_block_references(
    target: dict[str, Any],
    source: dict[str, Any],
    answer: Answer | None = None,
) -> None:
    """Union provenance and retain the direct/reference role of each claim."""
    for field in ("claim_ids", "claim_indices", "evidence_ids", "obligation_ids"):
        target[field] = list(dict.fromkeys(
            (*target.get(field, ()), *source.get(field, ()))
        ))
    target["reference_claim_indices"] = list(dict.fromkeys(
        (*target.get("reference_claim_indices", ()), *source.get("reference_claim_indices", ()))
    ))
    target["required_output_components"] = list(_ordered_components(
        (*target.get("required_output_components", ()), *source.get("required_output_components", ()))
    ))
    indexes = [int(value) for value in target.get("claim_indices") or () if str(value).lstrip("-").isdigit()]
    reference_indexes = set(int(value) for value in target.get("reference_claim_indices") or () if str(value).lstrip("-").isdigit())
    direct_indexes = [index for index in indexes if index not in reference_indexes]
    source_index = (direct_indexes or indexes or [None])[0]
    target["text_source_index"] = source_index
    target["kind"] = "result" if direct_indexes else "reference"
    if target["kind"] == "reference":
        target["related_only"] = True
    else:
        target.pop("related_only", None)
    if answer is not None and source_index is not None and 0 <= source_index < len(answer.claims):
        source_claim = answer.claims[source_index]
        source_receipts = _receipts_for_claim(answer, source_claim, source_index)
        target["text"] = _canonical_claim_text(
            source_claim,
            source_receipts,
            reference_only=not direct_indexes,
            components=target.get("required_output_components") or None,
            mixed_reference=bool(direct_indexes and reference_indexes),
        )
    target["provenance"] = {
        "claim_indices": list(target.get("claim_indices") or ()),
        "evidence_ids": list(target.get("evidence_ids") or ()),
    }


def _deduplicate_financial_blocks(
    answer: Answer,
    blocks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Coalesce repeated source facts in the rendered projection only.

    Claims, receipts, and answer authority are deliberately left untouched.
    Each merged block still lists every claim index, claim reference, source
    evidence ID, and obligation ID, so the publication guard can verify the
    complete accepted graph after the visual duplicate is removed.
    """
    grouped: dict[tuple[Any, ...], int] = {}
    result: list[dict[str, Any]] = []
    for block in blocks:
        if block.get("kind") not in {"result", "reference"}:
            result.append(block)
            continue
        indexes = block.get("claim_indices") or ()
        if len(indexes) != 1:
            result.append(block)
            continue
        try:
            index = int(indexes[0])
        except (TypeError, ValueError):
            result.append(block)
            continue
        if not 0 <= index < len(answer.claims):
            result.append(block)
            continue
        claim = answer.claims[index]
        key = _financial_fact_semantic_key(
            claim,
            _receipts_for_claim(answer, claim, index),
        )
        if key is None:
            result.append(block)
            continue
        # Direct/observed/reference are presentation roles.  They do not
        # split an otherwise identical financial identity; the merge below
        # retains each role and selects a direct result as the visible role
        # whenever one exists.
        grouped_key = key
        previous_index = grouped.get(grouped_key)
        if previous_index is None:
            grouped[grouped_key] = len(result)
            result.append(block)
            continue
        previous = result[previous_index]
        _merge_block_references(previous, block, answer)
    return result


def _expected_claim_order(answer: Answer) -> list[int]:
    return sorted(
        range(len(answer.claims)),
        key=lambda index: (not _is_derived(answer.claims[index]), index),
    )


def _authority_obligation_ids(answer: Answer, key: str) -> tuple[str, ...]:
    authority = answer.routing_metadata.get("answer_authority")
    if not isinstance(authority, dict):
        return ()
    return tuple(str(value) for value in authority.get(key) or () if value)


def _expected_kind(answer: Answer, index: int) -> str:
    claim = answer.claims[index]
    if claim.get("output_type") == "education":
        return "education"
    if claim.get("output_type") == "provenance_followup":
        return "evidence"
    return "reference" if index in _authority_reference_indexes(answer) else "result"


def _expected_block_evidence_list(refs: list[dict[str, Any]], indexes: list[int]) -> list[str]:
    values: list[str] = []
    for index in indexes:
        if not 0 <= index < len(refs):
            continue
        values.extend(str(value) for value in refs[index].get("evidence_ids") or () if value)
    return list(dict.fromkeys(values))


def _expected_block_obligations(answer: Answer, refs: list[dict[str, Any]], indexes: list[int]) -> list[str]:
    values: list[str] = []
    for index in indexes:
        if 0 <= index < len(refs):
            values.extend(str(value) for value in refs[index].get("obligation_ids") or () if value)
    authority = answer.routing_metadata.get("answer_authority")
    if isinstance(authority, dict):
        for item in authority.get("obligations") or ():
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("obligation_id") or "")
            if not item_id:
                continue
            if any(index in {int(value) for value in item.get(key) or () if str(value).lstrip("-").isdigit()}
                   for key in ("direct_claim_indices", "reference_claim_indices")
                   for index in indexes):
                values.append(item_id)
    return list(dict.fromkeys(values))


def _grouped_claim_order_is_valid(
    answer: Answer,
    blocks: Iterable[dict[str, Any]],
) -> bool:
    """Allow only source-order-preserving groups of identical fact claims."""
    expected = _expected_claim_order(answer)
    if not expected:
        return True
    rank = {index: position for position, index in enumerate(expected)}
    first_positions: list[int] = []
    represented: list[int] = []
    for block in blocks:
        raw_indexes = block.get("claim_indices") or ()
        indexes: list[int] = []
        for value in raw_indexes:
            try:
                index = int(value)
            except (TypeError, ValueError):
                return False
            if index not in rank:
                return False
            indexes.append(index)
        if not indexes:
            continue
        positions = [rank[index] for index in indexes]
        if positions != sorted(positions):
            return False
        if len(indexes) > 1:
            if block.get("kind") not in {"result", "reference"}:
                return False
            keys = [
                _financial_fact_semantic_key(
                    answer.claims[index],
                    _receipts_for_claim(answer, answer.claims[index], index),
                )
                for index in indexes
            ]
            if keys[0] is None or any(key != keys[0] for key in keys[1:]):
                return False
            reference_indexes = _authority_reference_indexes(answer)
            expected_group_kind = "result" if any(index not in reference_indexes for index in indexes) else "reference"
            if block.get("kind") != expected_group_kind:
                return False
        first_positions.append(positions[0])
        represented.extend(indexes)
    return (
        first_positions == sorted(first_positions)
        and sorted(represented) == sorted(expected)
        and len(represented) == len(set(represented))
    )


def _canonical_limitation_reasons(answer: Answer) -> tuple[str, ...]:
    if answer.state not in {"partial", "insufficient"}:
        return ()
    return _residual_reasons(answer)


def _block_text_source_index(
    answer: Answer,
    block: dict[str, Any],
    indexes: list[int],
    reference_indexes: set[int],
) -> int | None:
    direct = [index for index in indexes if index not in reference_indexes]
    expected = (direct or indexes or [None])[0]
    raw = block.get("text_source_index")
    if raw is None:
        return expected
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _canonical_block_text(
    answer: Answer,
    block: dict[str, Any],
    indexes: list[int],
    reference_indexes: set[int],
    locale: str,
) -> tuple[str, int | None]:
    source_index = _block_text_source_index(answer, block, indexes, reference_indexes)
    direct = [index for index in indexes if index not in reference_indexes]
    all_reference = not direct
    if source_index is None or source_index not in indexes:
        return "", source_index
    claim = answer.claims[source_index]
    receipts = _receipts_for_claim(answer, claim, source_index)
    if claim.get("output_type") == "education":
        return _education_text(claim, locale), source_index
    return _canonical_claim_text(
        claim,
        receipts,
        reference_only=all_reference,
        components=block.get("required_output_components") or None,
        mixed_reference=bool(direct and reference_indexes.intersection(indexes)),
    ), source_index


def _check_block_traceability(answer: Answer, presentation: dict[str, Any]) -> tuple[str, ...]:
    """Verify the exact deterministic projection of accepted answer data."""
    if not isinstance(presentation, dict):
        return ("presentation_missing",)
    if presentation.get("version") != PRESENTATION_VERSION:
        return ("presentation_version",)
    blocks = presentation.get("blocks")
    refs = presentation.get("claim_refs")
    if not isinstance(blocks, list) or not isinstance(refs, list):
        return ("presentation_shape",)

    reasons: list[str] = []
    expected_refs = list(_claim_refs(answer))
    if refs != expected_refs:
        reasons.append("claim_refs_changed")
    if presentation.get("claim_count") != len(answer.claims):
        reasons.append("claim_count_changed")
    source_evidence = {receipt.evidence_id for receipt in answer.evidence}
    presented_evidence = {str(value) for value in presentation.get("evidence_ids") or ()}
    if presented_evidence != source_evidence:
        reasons.append("presentation_evidence_changed")
    refs_by_id = {
        str(ref.get("ref_id")): ref
        for ref in refs
        if isinstance(ref, dict) and ref.get("ref_id")
    }
    if len(refs_by_id) != len(answer.claims) or len(refs_by_id) != len(refs):
        reasons.append("claim_ref_count")
    for ref in refs:
        if (
            not isinstance(ref, dict)
            or not isinstance(ref.get("index"), int)
            or ref["index"] < 0
            or ref["index"] >= len(answer.claims)
        ):
            reasons.append("claim_ref_index")
    represented: list[int] = []
    actual_claim_order: list[int] = []
    special_kind = _special_output_kind(answer)
    reference_indexes = _authority_reference_indexes(answer)
    for block in blocks:
        if not isinstance(block, dict) or not str(block.get("text") or "").strip():
            reasons.append("empty_block")
            continue
        claim_ids = [str(value) for value in block.get("claim_ids") or ()]
        raw_indexes = block.get("claim_indices") or ()
        indexes: list[int] = []
        for value in raw_indexes:
            if isinstance(value, bool) or not str(value).lstrip("-").isdigit():
                reasons.append("unknown_claim_index")
                continue
            indexes.append(int(value))
        raw_evidence_ids = [str(value) for value in block.get("evidence_ids") or ()]
        evidence_ids = set(raw_evidence_ids)
        if any(ref_id not in refs_by_id for ref_id in claim_ids):
            reasons.append("unknown_claim_ref")
        if any(index < 0 or index >= len(answer.claims) for index in indexes):
            reasons.append("unknown_claim_index")
        if len(set(indexes)) != len(indexes) or len(set(claim_ids)) != len(claim_ids):
            reasons.append("duplicate_block_ref")
        if claim_ids:
            expected_indexes = [
                int(refs_by_id[ref_id]["index"])
                for ref_id in claim_ids
                if ref_id in refs_by_id
            ]
            if expected_indexes != indexes:
                reasons.append("claim_ref_index_mismatch")
            represented.extend(indexes)
            actual_claim_order.extend(indexes)
            expected_evidence_list = _expected_block_evidence_list(expected_refs, indexes)
            expected_evidence = set(expected_evidence_list)
            if raw_evidence_ids != expected_evidence_list:
                reasons.append("claim_evidence_changed")
            if not evidence_ids.issubset(source_evidence):
                reasons.append("unknown_evidence_ref")
            expected_obligations = _expected_block_obligations(answer, expected_refs, indexes)
            actual_obligations = [str(value) for value in block.get("obligation_ids") or ()]
            if actual_obligations != expected_obligations:
                reasons.append("obligation_mapping_changed")
            expected_provenance = {
                "claim_indices": indexes,
                "evidence_ids": expected_evidence_list,
            }
            if block.get("provenance") != expected_provenance:
                reasons.append("provenance_mapping_changed")
            expected_kind = special_kind
            if expected_kind is None:
                direct_indexes = [index for index in indexes if index not in reference_indexes]
                expected_kind = "result" if direct_indexes else "reference"
                if len(indexes) == 1:
                    expected_kind = _expected_kind(answer, indexes[0])
            if expected_kind and block.get("kind") != expected_kind:
                reasons.append("block_kind_changed")
            if block.get("kind") not in {"education", "evidence"}:
                expected_reference_indexes = [index for index in indexes if index in reference_indexes]
                actual_reference_indexes = [
                    int(value) for value in block.get("reference_claim_indices") or ()
                    if str(value).lstrip("-").isdigit()
                ]
                if actual_reference_indexes != expected_reference_indexes:
                    reasons.append("claim_role_mapping_changed")
                if expected_kind == "reference" and block.get("related_only") is not True:
                    reasons.append("reference_role_changed")
                if expected_kind == "result" and block.get("related_only"):
                    reasons.append("result_role_changed")
            if special_kind == "evidence" and len(indexes) == len(answer.claims):
                canonical_text = answer.text
                source_index = (indexes or [None])[0]
            else:
                canonical_text, source_index = _canonical_block_text(
                    answer,
                    block,
                    indexes,
                    reference_indexes,
                    str(presentation.get("locale") or "vi"),
                )
            if source_index is None or source_index not in indexes:
                reasons.append("text_source_changed")
            elif block.get("text_source_index") is not None:
                try:
                    if int(block.get("text_source_index")) != source_index:
                        reasons.append("text_source_changed")
                except (TypeError, ValueError):
                    reasons.append("text_source_changed")
            if canonical_text and block.get("text") != canonical_text:
                reasons.append("claim_text_changed")
            for index in indexes:
                if index < 0 or index >= len(answer.claims):
                    continue
                source_claim = answer.claims[index]
                # Education blocks are deterministic registry content and may
                # legitimately have no source receipt.  Financial and
                # document claims still require an accepted receipt below.
                if source_claim.get("output_type") == "education":
                    continue
                claim_evidence = {str(value) for value in source_claim.get("evidence_ids", ()) if value}
                if claim_evidence and not claim_evidence.issubset(evidence_ids):
                    reasons.append("claim_evidence_dropped")
                receipts = _receipts_for_claim(answer, source_claim, index)
                if not evidence_ids.intersection(receipt.evidence_id for receipt in receipts):
                    reasons.append("claim_provenance_missing")
                # A merged block has one canonical text source.  The other
                # claims intentionally retain their own representation tags;
                # requiring each spelling to equal the first would defeat
                # R1/R2 coalescing.
        elif block.get("kind") == "limitation":
            expected_reasons = _canonical_limitation_reasons(answer)
            actual_reasons = tuple(str(value) for value in block.get("reason_codes") or () if value)
            if actual_reasons != expected_reasons:
                reasons.append("limitation_reasons_changed")
            if block.get("text") != _limitation_text(actual_reasons, answer):
                reasons.append("limitation_text_changed")
            expected_groups = _limitation_groups(answer, actual_reasons)
            if block.get("reason_groups") != expected_groups:
                reasons.append("limitation_groups_changed")
            expected_obligations = list(_authority_obligation_ids(answer, "unresolved_obligation_ids"))
            if [str(value) for value in block.get("obligation_ids") or ()] != expected_obligations:
                reasons.append("limitation_mapping_changed")
            if block.get("claim_ids") or block.get("claim_indices") or block.get("evidence_ids"):
                reasons.append("limitation_provenance_changed")
            if block.get("provenance") != {"claim_indices": [], "evidence_ids": []}:
                reasons.append("limitation_provenance_changed")
        elif block.get("kind") == "notice":
            if block.get("text") != (_safe_existing_text(answer) or "Chưa có đủ bằng chứng đã kiểm chứng để trả lời yêu cầu này."):
                reasons.append("notice_text_changed")
            if block.get("claim_ids") or block.get("claim_indices") or block.get("evidence_ids") or block.get("obligation_ids"):
                reasons.append("notice_mapping_changed")
            if block.get("provenance") != {"claim_indices": [], "evidence_ids": []}:
                reasons.append("notice_provenance_changed")
        else:
            reasons.append("unmapped_block")
    if not special_kind and actual_claim_order != _expected_claim_order(answer):
        # A presentation block may contain non-contiguous indexes when two
        # planner obligations returned the same source fact.  Permit that
        # shape only after checking each group has one semantic key and the
        # groups themselves retain source order.
        if not _grouped_claim_order_is_valid(answer, blocks):
            reasons.append("claim_order_changed")
    if sorted(set(represented)) != list(range(len(answer.claims))):
        reasons.append("claim_dropped")
    expected_reasons = _canonical_limitation_reasons(answer)
    limitation_blocks = [block for block in blocks if isinstance(block, dict) and block.get("kind") == "limitation"]
    if expected_reasons and not limitation_blocks:
        reasons.append("limitation_dropped")
    if not expected_reasons and limitation_blocks:
        reasons.append("unexpected_limitation")
    authority = answer.routing_metadata.get("answer_authority")
    if isinstance(authority, dict):
        for key in (
            "direct_obligation_ids", "partial_obligation_ids", "unresolved_obligation_ids",
            "reference_claim_indices", "residual_reasons",
        ):
            if presentation.get(key) != authority.get(key, []):
                reasons.append(f"presentation_{key}_changed")
    return tuple(dict.fromkeys(reasons))


def guard_presentation(
    answer: Answer,
    rendered: Answer | dict[str, Any] | None = None,
    *,
    raise_on_error: bool = False,
) -> bool:
    """Check block provenance and source-preserving numeric rendering."""
    presentation = rendered.routing_metadata.get("presentation") if isinstance(rendered, Answer) else rendered
    reasons = _check_block_traceability(answer, presentation or {})
    if isinstance(rendered, Answer):
        if rendered.state != answer.state:
            reasons = (*reasons, "state_changed")
        if rendered.claims != answer.claims:
            reasons = (*reasons, "claims_changed")
        if rendered.evidence != answer.evidence:
            reasons = (*reasons, "evidence_changed")
        if rendered.degradation != answer.degradation:
            reasons = (*reasons, "degradation_changed")
        source_routing = {key: value for key, value in answer.routing_metadata.items() if key != "presentation"}
        rendered_routing = {key: value for key, value in rendered.routing_metadata.items() if key != "presentation"}
        if rendered_routing != source_routing:
            reasons = (*reasons, "routing_metadata_changed")
        blocks = (presentation or {}).get("blocks") if isinstance(presentation, dict) else ()
        expected_text = "\n\n".join(
            str(block.get("text") or "") for block in blocks or ()
            if isinstance(block, dict) and block.get("text")
        )
        if rendered.text != expected_text:
            reasons = (*reasons, "text_block_mismatch")
        if isinstance(presentation, dict) and presentation.get("state") != answer.state:
            reasons = (*reasons, "presentation_state_changed")
    if reasons and raise_on_error:
        raise PresentationGuardError(", ".join(reasons))
    return not reasons


def _minimal_claim_text(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
    *,
    item: Obligation | None = None,
    reference_only: bool = False,
    locale: str = "vi",
    components: Iterable[str] | None = None,
    mixed_reference: bool = False,
) -> str:
    """Render accepted fields without extraction or list inference."""
    if claim.get("output_type") == "education":
        return _education_text(claim, locale)
    if claim.get("output_type") == "provenance_followup":
        return _clean_markup(claim.get("quote") or claim.get("text") or "Đã đối chiếu bằng chứng nguồn.")
    return _canonical_claim_text(
        claim,
        receipts,
        item=item,
        reference_only=reference_only,
        components=components,
        mixed_reference=mixed_reference,
    )


def _build_minimal_presentation(
    answer: Answer,
    obligations: tuple[Obligation, ...],
    *,
    locale: str = "vi",
) -> tuple[dict[str, Any], str]:
    """Build an independent source-preserving fallback projection."""
    refs = _claim_refs(answer)
    mapping = _claim_obligation_map(answer, obligations, refs)
    by_id = {item.obligation_id: item for item in obligations}
    blocks: list[dict[str, Any]] = []
    special_kind = _special_output_kind(answer)
    if special_kind:
        if special_kind == "evidence":
            all_claim_ids = [ref["ref_id"] for ref in refs]
            all_indexes = list(range(len(answer.claims)))
            all_evidence_ids = list(dict.fromkeys(
                evidence_id for ref in refs for evidence_id in ref.get("evidence_ids") or ()
            ))
            all_obligation_ids = list(dict.fromkeys(
                obligation_id for values in mapping.values() for obligation_id in values
            ))
            blocks.append({
                "kind": special_kind,
                "text": answer.text,
                "claim_ids": all_claim_ids,
                "claim_indices": all_indexes,
                "evidence_ids": all_evidence_ids,
                "obligation_ids": all_obligation_ids,
                "provenance": {"claim_indices": all_indexes, "evidence_ids": all_evidence_ids},
            })
        else:
            for index in range(len(answer.claims)):
                claim = answer.claims[index]
                ref = refs[index]
                obligation_ids = list(mapping.get(index) or ())
                block_text = _minimal_claim_text(
                    claim,
                    _receipts_for_claim(answer, claim, index),
                    item=by_id.get(obligation_ids[0]) if obligation_ids else None,
                    locale=locale,
                    components=("education",),
                )
                if not block_text:
                    continue
                evidence_ids = list(ref.get("evidence_ids") or ())
                blocks.append({
                    "kind": "education",
                    "text": block_text,
                    "claim_ids": [ref["ref_id"]],
                    "claim_indices": [index],
                    "evidence_ids": evidence_ids,
                    "obligation_ids": obligation_ids,
                    "provenance": {"claim_indices": [index], "evidence_ids": evidence_ids},
                    "required_output_components": ["education"],
                    "text_source_index": index,
                    "reference_claim_indices": [],
                })
    else:
        for index in _expected_claim_order(answer):
            claim = answer.claims[index]
            receipts = _receipts_for_claim(answer, claim, index)
            ref = refs[index]
            obligation_ids = list(mapping.get(index) or ())
            item = by_id.get(obligation_ids[0]) if obligation_ids else None
            block_kind = _expected_kind(answer, index)
            components = _claim_output_components(claim, obligation_ids, by_id)
            components = _render_components_for_claim(
                answer,
                claim,
                index,
                components,
                obligation_ids,
                mapping,
                _authority_reference_indexes(answer),
            )
            block_text = _minimal_claim_text(
                claim,
                receipts,
                item=item,
                reference_only=block_kind == "reference",
                locale=locale,
                components=components,
            )
            block = {
                "kind": block_kind,
                "text": block_text,
                "claim_ids": [ref["ref_id"]],
                "claim_indices": [index],
                "evidence_ids": list(ref.get("evidence_ids") or ()),
                "obligation_ids": obligation_ids,
                "provenance": {
                    "claim_indices": [index],
                    "evidence_ids": list(ref.get("evidence_ids") or ()),
                },
                "required_output_components": list(components),
                "text_source_index": index,
                "reference_claim_indices": [index] if block_kind == "reference" else [],
            }
            if block_kind == "reference":
                block["related_only"] = True
            blocks.append(block)
        blocks = _deduplicate_financial_blocks(answer, blocks)
    authority = answer.routing_metadata.get("answer_authority") or {}
    reasons = list(_residual_reasons(answer))
    if reasons and answer.state in {"partial", "insufficient"}:
        blocks.append({
            "kind": "limitation",
            "text": _limitation_text(reasons, answer),
            "claim_ids": [], "claim_indices": [], "evidence_ids": [],
            "obligation_ids": list(authority.get("unresolved_obligation_ids") or ()) if isinstance(authority, dict) else [],
            "reason_codes": reasons,
            "reason_groups": _limitation_groups(answer, reasons),
            "provenance": {"claim_indices": [], "evidence_ids": []},
        })
    if not blocks:
        blocks.append({
            "kind": "notice",
            "text": _safe_existing_text(answer) or "Chưa có đủ bằng chứng đã kiểm chứng để trả lời yêu cầu này.",
            "claim_ids": [], "claim_indices": [], "evidence_ids": [], "obligation_ids": [],
            "provenance": {"claim_indices": [], "evidence_ids": []},
        })
    text = "\n\n".join(block["text"] for block in blocks if block.get("text"))
    presentation = {
        "version": PRESENTATION_VERSION,
        "policy_version": PRESENTATION_POLICY_VERSION,
        "locale": locale,
        "blocks": blocks,
        "claim_refs": list(refs),
        "state": answer.state,
        "claim_count": len(answer.claims),
        "evidence_ids": list(dict.fromkeys(receipt.evidence_id for receipt in answer.evidence)),
        "guard_fallback": True,
    }
    if isinstance(authority, dict):
        for key in (
            "direct_obligation_ids", "partial_obligation_ids", "unresolved_obligation_ids",
            "reference_claim_indices", "residual_reasons",
        ):
            presentation[key] = authority.get(key, [])
    elif reasons:
        presentation["residual_reasons"] = reasons
    return presentation, text


def safe_minimal_answer(answer: Answer, obligations: tuple[Obligation, ...] = (), *, locale: str | None = None) -> Answer:
    presentation, text = _build_minimal_presentation(answer, obligations, locale=locale or "vi")
    rendered = replace(answer, text=text, routing_metadata={**answer.routing_metadata, "presentation": presentation})
    if not guard_presentation(answer, rendered):
        # A fallback that still fails the independent guard must not be
        # published as a financial answer.  The service maps this typed
        # failure to its internal error path while retaining the accepted
        # answer inputs for diagnostics.
        raise PresentationGuardError("minimal presentation failed publication guard")
    presentation["guard"] = {"status": "passed", "version": PRESENTATION_VERSION}
    return replace(rendered, routing_metadata={**rendered.routing_metadata, "presentation": presentation})


def compose_answer(
    answer: Answer,
    obligations: tuple[Obligation, ...] | None = None,
    *,
    locale: str | None = None,
) -> Answer:
    """Compose final text and presentation metadata from accepted claims."""
    obligations = tuple(obligations or ())
    # Education uses canonical registry blocks; evidence follow-ups preserve
    # their adapter text. Financial and relation claims use deterministic
    # blocks below.
    try:
        presentation, text = _build_presentation(answer, obligations, locale=locale or "vi")
    except Exception:
        return safe_minimal_answer(answer, obligations, locale=locale)
    rendered = replace(answer, text=text, routing_metadata={**answer.routing_metadata, "presentation": presentation})
    if guard_presentation(answer, rendered):
        presentation["guard"] = {"status": "passed", "version": PRESENTATION_VERSION}
        return replace(rendered, routing_metadata={**rendered.routing_metadata, "presentation": presentation})
    return safe_minimal_answer(answer, obligations, locale=locale)


__all__ = [
    "PRESENTATION_VERSION", "PresentationGuardError", "compose_answer",
    "guard_presentation", "safe_minimal_answer",
]
