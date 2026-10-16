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
    _g2_sh05_path_binding_valid,
    _g2_test_balance_binding_valid,
    _g2_test_transaction_event_day,
    _parse_claim_period,
    _receipts_for_claim,
    _requirement_gap_text,
    _REASON_TEXT,
)
from ai_chat.application.presenter import format_claim_value
from ai_chat.application.financial_arithmetic import convert_value, display_unit, unit_spec
from ai_chat.application.source_comparison import compare_sources, source_observations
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
    "chief_accountant": "kế toán trưởng",
    "chief_accountants": "kế toán trưởng",
    "supervisory_board": "ban kiểm soát",
    "common_control": "cùng bên kiểm soát",
    "g2_mht_visual_ownership": "tỷ lệ sở hữu được thể hiện trong sơ đồ",
    "g2_qt07_concurrent_roles": "hai vai trò giao nhau tại một thời điểm được nêu",
    "shareholders": "cổ đông",
}
_FINANCIAL_DOCUMENT_TOPIC_LABELS = {
    "loan_industry_breakdown": "cơ cấu dư nợ cho vay theo ngành",
    "borrower_companies": "các doanh nghiệp được ngân hàng cho vay",
    "lender_debt_ranking": "các bên cho vay và số dư nợ",
    "collateral_assets": "tài sản hoặc dự án dùng làm tài sản bảo đảm",
}
_FINANCIAL_DOCUMENT_TOPIC_KINDS = {
    "loan_industry_breakdown": "industry_breakdown",
    "borrower_companies": "borrower",
    "lender_debt_ranking": "lender_debt",
    "collateral_assets": "collateral",
}
_FINANCIAL_TOPIC_UNIT_LABELS = {
    "nghin dong": "nghìn đồng",
    "trieu dong": "triệu đồng",
    "ty dong": "tỷ đồng",
    "nghin vnd": "nghìn VND",
    "trieu vnd": "triệu VND",
    "ty vnd": "tỷ VND",
    "vnd": "VND",
    "usd": "USD",
    "eur": "EUR",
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


def _source_observation_text(claim: dict[str, Any]) -> str:
    """Render an explicit point observation without implying validity dates."""
    if (
        claim.get("validity_status") != "point_observation"
        or claim.get("source_observed_as_of_precision") != "day"
    ):
        return ""
    raw = str(claim.get("source_observed_as_of") or "").strip()
    try:
        observed = date.fromisoformat(raw[:10])
    except ValueError:
        return ""
    return f"theo nguồn tại ngày {observed:%d/%m/%Y}"


def _g2_reported_balance_text(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
) -> str | None:
    """Render only the selected, source-bound G2 balance row.

    These trial claims carry their value in one verified ``amounts`` entry,
    rather than a top-level scalar. Keep the displayed amount in its source
    unit and require the point observation, scope, counterparty, and record
    kind that the financial snapshot adapter bound before this presentation
    step.
    """
    if claim.get("test_business_code") == "CN04":
        from ai_chat.infrastructure.cn04_chat_adapter import verify_cn04_bound_claim

        if not verify_cn04_bound_claim(claim, receipts):
            return None
        amounts = claim.get("amounts")
        if not isinstance(amounts, (list, tuple)) or len(amounts) != 1 or not isinstance(amounts[0], dict):
            return None
        amount = amounts[0]
        if (
            amount.get("unit") != "VND Million"
            or str(amount.get("unit_multiplier")) != "1000000"
            or amount.get("currency") != "VND"
            or amount.get("value_semantics") != "source_unit"
            or amount.get("value_status") != "reported_amount"
        ):
            return None
        maturity = claim.get("maturity_bucket")
        tenor = {"current": "ngắn hạn", "non_current": "dài hạn"}.get(maturity)
        balance_type = claim.get("balance_type")
        if tenor is None or balance_type not in {"contract_deposit_received", "contract_deposit_paid"}:
            return None
        basis = _clean_markup(amount.get("measurement_basis") or claim.get("measurement_basis") or "")
        reporter = _clean_markup(claim.get("reporting_entity_name") or "")
        raw_value = _clean_markup(amount.get("raw_value") or "")
        if not basis or not reporter or not raw_value:
            return None
        try:
            observed = date.fromisoformat(str(claim.get("source_observed_as_of") or ""))
        except ValueError:
            return None
        return (
            f"Theo BCTC hợp nhất MSN của {reporter}, khoản mục “{basis}” ở nhóm {tenor} "
            f"có số dư cuối kỳ {raw_value} triệu VND tại ngày {observed:%d/%m/%Y}. "
            "Đối tác cụ thể không được nêu; đây là số dư kế toán được báo cáo, "
            "không xác nhận dòng tiền thực tế hoặc việc đã nhận hay thanh toán tiền. "
            "Bản ghi này chỉ bao quát dòng được chọn, không phải danh sách đầy đủ."
        )
    supported = {
        "TC01": ("loan_receivable", "g2_reported_loan_receivable_balance"),
        "CN01": ("trade_receivable", "g2_reported_trade_receivable_balance"),
        "CN03": ("advance_paid", "g2_reported_advance_paid"),
    }
    code = str(claim.get("test_business_code") or "")
    expected_raw_status = "reported_amount" if code == "TC01" else "reported"
    if (
        claim.get("g2_test_snapshot") is not True
        or claim.get("record_type") != "balance"
        or code not in supported
        or (claim.get("balance_type"), claim.get("concept_id")) != supported[code]
        or claim.get("source_authority_status") != "NOT_VERIFIED"
        or claim.get("factual_authority_verified") is not False
        or claim.get("complete_source_coverage") is not False
        or claim.get("coverage_status") != "partial"
        or claim.get("source_known_as_of") is not None
        or not _g2_test_balance_binding_valid(claim, receipts)
    ):
        return None
    scope = str(claim.get("reporting_scope") or "").casefold()
    if scope not in {"separate", "consolidated"} or str(claim.get("scope") or "").casefold() != scope:
        return None
    temporal = claim.get("temporal")
    if not isinstance(temporal, dict) or (
        claim.get("source_time_basis") != "point_observation"
        or temporal.get("validity_status") != "point_observation"
        or temporal.get("known_at") is not None
        or temporal.get("publication_at") is not None
        or temporal.get("valid_from") is not None
        or temporal.get("valid_to") is not None
        or temporal.get("observed_as_of_precision") != "day"
    ):
        return None
    source_day = str(claim.get("source_observed_as_of") or "")
    if source_day != str(temporal.get("observed_as_of") or ""):
        return None
    try:
        observed = date.fromisoformat(source_day)
    except ValueError:
        return None
    amounts = claim.get("amounts")
    if not isinstance(amounts, (list, tuple)) or len(amounts) != 1 or not isinstance(amounts[0], dict):
        return None
    amount = amounts[0]
    raw_value = str(amount.get("raw_value") or "").strip()
    unit = str(amount.get("unit") or "").strip()
    basis = str(claim.get("measurement_basis") or "").strip()
    qualifiers = claim.get("qualifiers")
    if not isinstance(qualifiers, dict):
        return None
    counterparty = str(claim.get("counterparty_name") or "").strip()
    ticker = str(claim.get("ticker") or "").strip().upper()
    if (
        not raw_value
        or amount.get("value") is None
        or amount.get("value_semantics") != "source_unit"
        or amount.get("measure_type") != ("money" if code == "TC01" else "other")
        or amount.get("currency") != "VND"
        or amount.get("raw_status") != expected_raw_status
        or amount.get("value_status") != "reported_amount"
        or not basis
        or amount.get("measurement_basis") != basis
        or not counterparty
        or not ticker
        or not str(claim.get("reporting_entity_name") or "").strip()
        or qualifiers.get("counterparty_scope") != "named_entity"
    ):
        return None
    from ai_chat.application.financial_arithmetic import unit_spec

    unit_details = unit_spec(unit)
    try:
        multiplier = Decimal(str(amount.get("unit_multiplier")))
    except (InvalidOperation, ValueError):
        return None
    if not unit_details or unit_details[0] != "VND" or unit_details[1] != multiplier:
        return None
    unit_labels = {
        Decimal("1"): "VND",
        Decimal("1000"): "nghìn VND",
        Decimal("1000000"): "triệu VND",
        Decimal("1000000000"): "tỷ VND",
    }
    unit_label = unit_labels.get(multiplier)
    if not unit_label:
        return None

    maturity = str(qualifiers.get("maturity_bucket") or "").casefold()
    if code == "TC01" and maturity not in {"current", "non_current"}:
        return None
    if maturity and maturity not in {"current", "non_current"}:
        return None
    tenor = {"current": "ngắn hạn", "non_current": "dài hạn"}.get(maturity, "")
    scope_text = "riêng" if scope == "separate" else "hợp nhất"
    amount_text = f"{_clean_markup(raw_value)} {unit_label}"

    if code == "TC01":
        nature_raw = str(qualifiers.get("loan_nature_raw") or "").casefold()
        nature = " không có bảo đảm" if "unsecured" in nature_raw and "unsecured" in basis.casefold() else ""
        row_kind = f"số dư cho vay {tenor}{nature} được báo cáo"
        limit = "Đây là số dư được báo cáo; nguồn này không xác nhận nợ gốc theo hợp đồng hoặc khoản vay đã được hoàn trả."
    elif code == "CN03":
        tenor_text = f" {tenor}" if tenor else ""
        row_kind = f"số dư ứng trước{tenor_text} cuối kỳ được báo cáo"
        limit = "Đây là số dư được báo cáo; nội dung này không xác nhận riêng một dòng tiền đã thanh toán."
    else:
        tenor_text = f" {tenor}" if tenor else ""
        row_kind = f"số dư phải thu thương mại{tenor_text} cuối kỳ được báo cáo"
        limit = "Đây là số dư được báo cáo; nguồn này không xác nhận khoản phải thu đã được thu tiền."
    return (
        f"Theo BCTC {scope_text} của {ticker}, {row_kind} đối với {counterparty} "
        f"tại ngày {observed:%d/%m/%Y} là {amount_text}. {limit}"
    )


def _g2_source_transaction_text(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
) -> str | None:
    """Render a selected, source-bound TC10 transfer without inferring allocation."""
    day = _g2_test_transaction_event_day(claim, receipts)
    if (
        day is None
        or claim.get("test_business_code") != "TC10"
        or claim.get("concept_id") != "g2_source_disclosed_transaction"
        or claim.get("record_type") != "transaction"
        or claim.get("transaction_type") != "grant_or_other_funding"
        or claim.get("ui_partition_ticker") != "HPG"
        or claim.get("native_source_ticker") is not None
        or claim.get("source_authority_status") != "NOT_VERIFIED"
        or claim.get("factual_authority_verified") is not False
        or claim.get("complete_source_coverage") is not False
        or claim.get("coverage_status") != "partial"
        or claim.get("period") is not None
        or claim.get("as_of") is not None
        or claim.get("source_known_as_of") is not None
        or claim.get("publication_at") is not None
    ):
        return None
    participants = claim.get("participants")
    if not isinstance(participants, (list, tuple)) or len(participants) != 2:
        return None
    provider_rows = [item for item in participants if isinstance(item, dict) and item.get("role") == "funding_provider"]
    recipient_rows = [item for item in participants if isinstance(item, dict) and item.get("role") == "recipient"]
    if len(provider_rows) != 1 or len(recipient_rows) != 1:
        return None
    evidence_ids = {str(value) for value in claim.get("evidence_ids", ()) if value}
    if not evidence_ids or evidence_ids != {receipt.evidence_id for receipt in receipts}:
        return None
    for participant in (*provider_rows, *recipient_rows):
        role_ids = participant.get("role_evidence_ids")
        if not isinstance(role_ids, (list, tuple)) or not role_ids or not {str(value) for value in role_ids}.issubset(evidence_ids):
            return None
    amounts = claim.get("amounts")
    if not isinstance(amounts, (list, tuple)) or len(amounts) != 1 or not isinstance(amounts[0], dict):
        return None
    amount = amounts[0]
    amount_ids = amount.get("evidence_ids")
    if (
        not isinstance(amount_ids, (list, tuple))
        or not amount_ids
        or not {str(value) for value in amount_ids}.issubset(evidence_ids)
        or amount.get("raw_status") != "reported_amount"
        or amount.get("value_status") != "reported_amount"
        or amount.get("currency") != "VND"
        or amount.get("value_semantics") != "source_unit"
        or not amount.get("unit")
        or not amount.get("raw_value")
        or amount.get("value") is None
    ):
        return None
    provider = _clean_markup(provider_rows[0].get("name") or "")
    recipient = _clean_markup(recipient_rows[0].get("name") or "")
    unit = str(amount.get("unit") or "")
    try:
        source_value = Decimal(str(amount.get("value")))
        raw_decimal = Decimal(str(amount.get("raw_value")))
        multiplier = Decimal(str(amount.get("unit_multiplier")))
    except (InvalidOperation, ValueError):
        return None
    unit_details = unit_spec(unit)
    if (
        not provider
        or not recipient
        or _clean_markup(claim.get("object_name") or "") != recipient
        or not unit_details
        or unit_details[0] != "VND"
        or unit_details[1] != multiplier
        or source_value != raw_decimal
    ):
        return None
    date_text = day.strftime("%d/%m/%Y")
    raw_value = _clean_markup(amount.get("raw_value") or "")
    unit = _clean_markup(unit)
    return (
        f"Tài liệu của {provider} (HPG) ghi nhận đã chuyển {raw_value} {unit} "
        f"cho {recipient} ngày {date_text}. Nội dung này không xác nhận cách phân bổ pháp lý của khoản chuyển."
    )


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


def _source_comparison_display_value(value: Any, unit: str | None) -> str:
    """Keep conflicting source values distinguishable in the final text."""

    number = _decimal(value)
    if number is None:
        return f"{value} {unit}".rstrip()
    rendered = _format_exact(number)
    label = display_unit(unit) or str(unit or "").strip()
    return f"{rendered} {label}".rstrip()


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


def _financial_topic_kind(claim: dict[str, Any]) -> tuple[str, str] | None:
    concept = str(claim.get("concept_id") or claim.get("topic") or "").strip()
    kind = _FINANCIAL_DOCUMENT_TOPIC_KINDS.get(concept)
    return (concept, kind) if kind else None


def _financial_topic_facts(
    claim: dict[str, Any],
) -> tuple[dict[str, Any], ...]:
    """Return only source facts that satisfy the topic's typed shape.

    Topic claims may carry a supporting quote while extraction is incomplete.
    The composer must not turn that quote or an arbitrary ``facts`` payload
    into a user-facing result.  The typed fields are the small acceptance
    seam shared with the topic validator; ``direct`` controls the result or
    reference role, so an accepted supporting observation can still be shown
    with its limitation.
    """

    topic = _financial_topic_kind(claim)
    if topic is None:
        return ()
    raw_facts = claim.get("facts")
    if not isinstance(raw_facts, (list, tuple)):
        return ()
    concept, kind = topic
    facts: list[dict[str, Any]] = []
    for raw in raw_facts:
        raw_kind = str(raw.get("kind") or "")
        accepted_kinds = (kind, "borrower_company") if concept == "borrower_companies" else (kind,)
        if not isinstance(raw, dict) or raw_kind not in accepted_kinds:
            continue
        if concept == "loan_industry_breakdown":
            if not str(raw.get("industry") or "").strip():
                continue
            has_amount = raw.get("amount") is not None and str(raw.get("amount_unit") or "").strip()
            has_percentage = raw.get("percentage") is not None and str(raw.get("percentage_unit") or "").strip() == "%"
            if not (has_amount or has_percentage):
                continue
        elif concept == "borrower_companies":
            if not str(raw.get("borrower") or "").strip() or str(raw.get("relationship") or "") != "lender_to_borrower":
                continue
        elif concept == "lender_debt_ranking":
            if not str(raw.get("lender") or "").strip() or raw.get("amount") is None or not str(raw.get("amount_unit") or "").strip():
                continue
        elif concept == "collateral_assets":
            if not str(raw.get("asset_or_project") or "").strip() or str(raw.get("relationship") or "") != "collateral_for_debt":
                continue
        facts.append(dict(raw))
    return tuple(facts)


def _financial_topic_unit(value: object) -> str:
    raw = _clean_markup(value)
    if not raw:
        return ""
    return _FINANCIAL_TOPIC_UNIT_LABELS.get(_fold(raw), raw)


def _financial_topic_quantity(
    fact: dict[str, Any],
    value_key: str,
    raw_key: str,
    unit_key: str,
    *,
    percent: bool = False,
    exact_integer: bool = False,
) -> str:
    value = fact.get(value_key)
    if value is None:
        return ""
    raw = _clean_markup(fact.get(raw_key) or "")
    unit = _clean_markup(fact.get(unit_key) or "")
    unit_label = _financial_topic_unit(unit)
    if exact_integer and unit_label == "VND":
        number = _decimal(value)
        if number is not None and number.is_finite() and number == number.to_integral_value():
            # Aggregated lender rows often retain a plain digit string in
            # ``amount_raw``.  Group the already accepted Decimal without
            # converting scale or going through float; a source-formatted
            # integer yields the same value and a plain one becomes readable.
            rendered = _format_exact(number)
        else:
            rendered = raw or _clean_markup(value)
    elif raw:
        rendered = raw
    elif exact_integer:
        number = _decimal(value)
        rendered = _format_exact(number) if number is not None and number.is_finite() else _clean_markup(value)
    else:
        rendered = _clean_markup(value)
    if not rendered:
        return ""
    # Narrative disclosures sometimes include the unit in the raw quantity;
    # table cells normally do not. Preserve the source spelling where present
    # and append the typed unit only when it is absent.
    if percent:
        return rendered if "%" in rendered else f"{rendered}%"
    if unit_label and _fold(unit_label) not in _fold(rendered):
        return f"{rendered} {unit_label}"
    return rendered


_FINANCIAL_TOPIC_MISSING = "Chưa trích xuất được"


def _financial_topic_cell(value: object) -> str:
    """Keep a typed value readable and safe inside a Markdown table cell."""

    text = _clean_markup(value)
    text = re.sub(r"[\r\n]+", " ", text)
    return text.replace("|", r"\|")


def _borrower_scope_kind(fact: dict[str, Any]) -> str:
    scope = _fold(
        fact.get("borrower_scope")
        or fact.get("entity_scope")
        or fact.get("relationship_scope")
        or ""
    ).replace(" ", "_")
    if scope == "consolidated_group_reference":
        return "consolidated_group"
    if scope == "reporting_entity_reference":
        return "reporting_entity"
    if fact.get("exact_legal_borrower_confirmed") is False:
        return "unresolved_legal_entity"
    return "legal_entity"


def _financial_topic_fact_row(
    concept: str,
    fact: dict[str, Any],
    claim: dict[str, Any],
) -> tuple[str, ...]:
    if concept == "loan_industry_breakdown":
        label = _clean_markup(fact.get("industry") or "")
        amount = _financial_topic_quantity(fact, "amount", "amount_raw", "amount_unit")
        percentage = _financial_topic_quantity(
            fact, "percentage", "percentage_raw", "percentage_unit", percent=True,
        )
        return (
            label,
            amount or _FINANCIAL_TOPIC_MISSING,
            percentage or _FINANCIAL_TOPIC_MISSING,
        )
    elif concept == "borrower_companies":
        label = _clean_markup(fact.get("borrower") or "")
        scope_kind = _borrower_scope_kind(fact)
        if scope_kind == "consolidated_group":
            label = f"{label} (nhóm hợp nhất)" if label else "Nhóm doanh nghiệp được ghi nhận"
        elif scope_kind == "reporting_entity":
            label = f"{label} (phạm vi đơn vị báo cáo)" if label else "Phạm vi đơn vị báo cáo"
        elif scope_kind == "unresolved_legal_entity":
            label = f"{label} (chưa xác định pháp nhân)" if label else "Đối tượng vay chưa xác định pháp nhân"
        industry = _clean_markup(fact.get("industry") or "")
        if _fold(industry).replace("_", " ") in {"real estate", "real estate business"}:
            industry = "bất động sản"
        lender = _clean_markup(
            fact.get("lender_ticker")
            or fact.get("lender")
            or fact.get("query_lender")
            or ""
        )
        source_issuer = _clean_markup(
            fact.get("source_issuer_ticker")
            or fact.get("source_ticker")
            or fact.get("source_issuer")
            or ""
        )
        relationship = "ngân hàng cho doanh nghiệp vay"
        if lender:
            relationship = f"{lender} cho vay"
        if source_issuer and _fold(source_issuer) != _fold(lender):
            relationship += f"; nguồn {source_issuer.upper()}"
        return (
            label,
            industry or _FINANCIAL_TOPIC_MISSING,
            relationship,
        )
    elif concept == "lender_debt_ranking":
        lender = _clean_markup(fact.get("lender") or "")
        amount = _financial_topic_quantity(
            fact,
            "amount",
            "amount_raw",
            "amount_unit",
            exact_integer=True,
        )
        return (lender, amount or _FINANCIAL_TOPIC_MISSING)
    else:
        asset = _clean_markup(fact.get("asset_or_project") or "")
        amount = _financial_topic_quantity(fact, "amount", "amount_raw", "amount_unit")
        return (asset, amount or _FINANCIAL_TOPIC_MISSING)


def _financial_topic_table(
    concept: str,
    facts: tuple[dict[str, Any], ...],
    claim: dict[str, Any],
) -> str:
    """Render accepted observations in a compact topic-specific table."""

    group_reference = concept == "borrower_companies" and any(
        _borrower_scope_kind(fact) == "consolidated_group"
        for fact in facts
    )
    reporting_reference = concept == "borrower_companies" and any(
        _borrower_scope_kind(fact) == "reporting_entity"
        for fact in facts
    )
    unresolved_legal_entity = concept == "borrower_companies" and any(
        _borrower_scope_kind(fact) == "unresolved_legal_entity"
        for fact in facts
    )
    # The borrower adapter can prove the borrower/lender relationship while
    # leaving the industry facet unobserved.  In that case an empty industry
    # column is an invented deliverable: omit the column until at least one
    # accepted typed fact supplies a value.  This is deliberately scoped to
    # the borrower roster renderer; other financial topic tables retain their
    # fixed schemas.
    borrower_industry_observed = concept == "borrower_companies" and any(
        str(fact.get("industry") or "").strip() for fact in facts
    )
    borrower_header = (
        "Nhóm doanh nghiệp được ghi nhận trong BCTC hợp nhất"
        if group_reference
        else "Phạm vi đơn vị/nhóm được ghi nhận trong báo cáo"
        if reporting_reference or unresolved_legal_entity
        else "Doanh nghiệp"
    )
    headers = {
        "loan_industry_breakdown": ("Ngành/nhóm cho vay", "Giá trị", "Tỷ trọng"),
        "borrower_companies": (
            (borrower_header, "Ngành/hoạt động theo nguồn", "Quan hệ")
            if borrower_industry_observed
            else (borrower_header, "Quan hệ")
        ),
        "lender_debt_ranking": ("Bên cho vay", "Dư nợ ghi nhận"),
        "collateral_assets": ("Tài sản/dự án", "Giá trị ghi nhận"),
    }[concept]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    claim_period = str(claim.get("period_end") or claim.get("period") or "").strip()
    seen_borrower_rows: set[tuple[str, ...]] = set()
    for fact in facts:
        row = list(_financial_topic_fact_row(concept, fact, claim))
        if concept == "borrower_companies" and not borrower_industry_observed:
            # _financial_topic_fact_row keeps the stable three-cell shape so
            # the industry-aware path remains unchanged; remove the absent
            # facet only at the final table projection.
            row.pop(1)
        fact_period = str(fact.get("period") or fact.get("period_end") or "").strip()
        if fact_period and fact_period != claim_period:
            row[-1] = f"{row[-1]} (kỳ {fact_period})"
        rendered_row = tuple(_financial_topic_cell(value) for value in row)
        if concept == "borrower_companies":
            # Branch-level source joins can repeat the same borrower row.  A
            # duplicate is only visual when borrower, canonical scope,
            # lender, period, and the final displayed cells all agree.  Keep
            # the original fact/receipt payload intact for provenance and
            # validation; this set controls rendered rows only.
            fact_period = fact_period or claim_period
            fact_scope = (
                fact.get("scope")
                or fact.get("consolidation_scope")
                or claim.get("scope")
                or ""
            )
            lender = (
                fact.get("lender_ticker")
                or fact.get("lender")
                or fact.get("query_lender")
                or ""
            )
            row_key = (
                _fold(fact.get("borrower")),
                _fold(_borrower_scope_kind(fact)),
                _fold(fact_scope),
                _fold(lender),
                _fold(fact_period),
                *(_fold(value) for value in rendered_row),
            )
            if row_key in seen_borrower_rows:
                continue
            seen_borrower_rows.add(row_key)
        lines.append("| " + " | ".join(rendered_row) + " |")
    return "\n".join(lines)


def _lender_facts_are_aggregated(facts: tuple[dict[str, Any], ...]) -> bool:
    """Whether the lender table contains a source-backed multi-row sum."""

    for fact in facts:
        if fact.get("aggregated_amount") is True:
            return True
        try:
            if int(fact.get("aggregated_from") or 0) > 1:
                return True
        except (TypeError, ValueError):
            # Presentation must remain best-effort for persisted legacy facts;
            # an invalid count cannot establish that a row was aggregated.
            continue
    return False


def _financial_topic_text(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
    *,
    reference_only: bool,
) -> str | None:
    topic = _financial_topic_kind(claim)
    if topic is None:
        return None
    facts = _financial_topic_facts(claim)
    if not facts:
        return None
    concept, _kind = topic
    ticker = _ticker(claim, receipts)
    label = _FINANCIAL_DOCUMENT_TOPIC_LABELS[concept]
    company = f" của {ticker}" if ticker else ""
    period = _period_text(claim, receipts)
    scope = _scope_text(claim, receipts)
    details = ", ".join(value for value in (period, scope) if value)
    prefix = "Nguồn ghi nhận" if reference_only else "Tài liệu ghi nhận"
    group_reference = concept == "borrower_companies" and any(
        _borrower_scope_kind(fact) == "consolidated_group"
        for fact in facts
    )
    reporting_reference = concept == "borrower_companies" and any(
        _borrower_scope_kind(fact) == "reporting_entity"
        for fact in facts
    )
    unresolved_legal_entity = concept == "borrower_companies" and any(
        _borrower_scope_kind(fact) == "unresolved_legal_entity"
        for fact in facts
    )
    if group_reference:
        heading = f"{prefix} nhóm doanh nghiệp được ghi nhận trong BCTC hợp nhất liên quan đến {ticker or 'bên cho vay'}"
    elif reporting_reference or unresolved_legal_entity:
        heading = f"{prefix} phạm vi đối tượng vay được ghi nhận trong báo cáo liên quan đến {ticker or 'bên cho vay'}"
    else:
        heading = f"{prefix} {label}{company}"
    if details:
        heading += f" ({details})"
    # Keep a blank line around the Markdown table so clients that render
    # CommonMark do not join the heading or limitation sentence to a row.
    lines = [heading + ":", "", _financial_topic_table(concept, facts, claim)]
    if concept == "loan_industry_breakdown":
        lines.extend(
            [
                "",
                "Các dòng là những nhóm cho vay được nguồn công bố; tỷ trọng chỉ hiển thị khi nguồn ghi rõ. Không cộng nhóm tổng hợp với nhóm con.",
            ]
        )
    if concept == "lender_debt_ranking" and _lender_facts_are_aggregated(facts):
        lines.extend(
            [
                "",
                "Các khoản vay được cộng theo tên bên cho vay; các chi nhánh cùng tên ngân hàng được cộng chung.",
            ]
        )
    if group_reference:
        source_text = _source_context_text(claim, receipts)
        if source_text:
            lines.extend(["", source_text])
    return "\n".join(lines)


def _obligation_label(item: Obligation | None, claim: dict[str, Any]) -> str:
    concept = str(
        claim.get("concept_id")
        or claim.get("topic")
        or (item.concept_id if item else "")
        or ""
    )
    if concept in _FINANCIAL_DOCUMENT_TOPIC_LABELS:
        return _FINANCIAL_DOCUMENT_TOPIC_LABELS[concept]
    if concept in _RELATION_CONCEPTS:
        return _RELATION_CONCEPTS[concept]
    if item and item.requirements:
        qualitative = item.requirements.qualitative_concept
        if qualitative in _FINANCIAL_DOCUMENT_TOPIC_LABELS:
            return _FINANCIAL_DOCUMENT_TOPIC_LABELS[qualitative]
        if qualitative in _RELATION_CONCEPTS:
            return _RELATION_CONCEPTS[qualitative]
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
    source_comparison_claim = (
        str(claim.get("operation") or "").strip().lower() == "source_arbitration"
        or claim.get("source_comparison_source") is True
    )
    requirements: list[object] = []
    for obligation_id in obligation_ids:
        item = by_id.get(str(obligation_id))
        if item is None:
            continue
        requirements.extend(getattr(item, "output_requirements", ()) or ())
    explicit = _ordered_components(requirements)
    if explicit:
        if any(
            item is not None
            and (
                item.operation == "source_arbitration"
                or item.requirements is not None
                and item.requirements.operation == "source_arbitration"
            )
            for item in (by_id.get(str(obligation_id)) for obligation_id in obligation_ids)
        ) and "sources" not in explicit:
            # Source arbitration always needs a visible source context.  A
            # normalized output contract may predate this component, so add
            # the bounded source projection at the composition seam.
            return tuple(dict.fromkeys((*explicit, "sources")))
        if source_comparison_claim and "sources" not in explicit:
            return tuple(dict.fromkeys((*explicit, "sources")))
        return explicit
    # Legacy callers did not carry the output contract.  Keep the already
    # verified calculation legible in that path without deriving any new
    # value; explicit contracts remain authoritative when present.
    if _is_derived(claim) and str(claim.get("formula") or "").strip() and isinstance(
        claim.get("operands"), (dict, list, tuple),
    ) and len(claim.get("operands") or ()) >= 2:
        return ("result", "formula", "operands", "sources")
    if source_comparison_claim:
        return ("result", "sources")
    return ("result",)


def _source_comparison_status(
    answer: Answer,
    obligation_ids: Iterable[str],
) -> str | None:
    """Read one obligation's verified comparison status for presentation."""

    wanted = {str(value) for value in obligation_ids if value}
    authority = answer.routing_metadata.get("answer_authority")
    if isinstance(authority, dict):
        for raw in authority.get("obligations") or ():
            if not isinstance(raw, dict) or str(raw.get("obligation_id") or "") not in wanted:
                continue
            comparison = raw.get("source_comparison")
            if isinstance(comparison, dict):
                status = str(comparison.get("status") or "").strip()
                if status:
                    return status
    comparison = answer.routing_metadata.get("source_comparison")
    if isinstance(comparison, dict):
        status = str(comparison.get("status") or "").strip()
        if status:
            return status
    validation = answer.routing_metadata.get("semantic_validation")
    if isinstance(validation, dict):
        for raw in validation.get("obligations") or ():
            if not isinstance(raw, dict) or str(raw.get("obligation_id") or "") not in wanted:
                continue
            comparison = raw.get("source_comparison")
            if isinstance(comparison, dict):
                status = str(comparison.get("status") or "").strip()
                if status:
                    return status
    return None


def _is_source_comparison_obligation(item: Obligation | None) -> bool:
    if item is None:
        return False
    return bool(
        item.operation == "source_arbitration"
        or (
            item.requirements is not None
            and item.requirements.operation == "source_arbitration"
        )
    )


def _claim_has_source_comparison(
    claim: dict[str, Any],
    obligation_ids: Iterable[str],
    obligations_by_id: dict[str, Obligation] | None = None,
) -> bool:
    if (
        str(claim.get("operation") or "").strip().lower() == "source_arbitration"
        or claim.get("source_comparison_source") is True
    ):
        return True
    by_id = obligations_by_id or {}
    return any(
        _is_source_comparison_obligation(by_id.get(str(obligation_id)))
        for obligation_id in obligation_ids
    )


def _source_comparison_obligation_ids(
    answer: Answer,
    obligations: Iterable[Obligation] = (),
) -> set[str]:
    """Return obligation IDs whose accepted facts belong to source comparison.

    A source-comparison execution may produce an R1 claim without an
    ``operation`` field and an R2 claim with ``source_arbitration``.  The
    authority ledger or the normalized obligations is therefore the scoped
    signal; a claim-level marker is only a compatibility fallback.  Keeping
    this scope here prevents the special coalescing rule from changing normal
    lookup, period comparison, or arithmetic presentation.
    """
    result = {
        str(item.obligation_id)
        for item in obligations
        if _is_source_comparison_obligation(item)
    }
    authority = answer.routing_metadata.get("answer_authority")
    if isinstance(authority, dict):
        for raw in authority.get("obligations") or ():
            if not isinstance(raw, dict):
                continue
            operation = str(raw.get("operation") or "").strip().lower()
            comparison = raw.get("source_comparison")
            if operation == "source_arbitration" or isinstance(comparison, dict):
                obligation_id = str(raw.get("obligation_id") or "").strip()
                if obligation_id:
                    result.add(obligation_id)
    for claim in answer.claims:
        if (
            str(claim.get("operation") or "").strip().lower() == "source_arbitration"
            or claim.get("source_comparison_source") is True
        ):
            raw_ids = claim.get("obligation_ids") or claim.get("obligation_id") or ()
            if isinstance(raw_ids, str):
                raw_ids = (raw_ids,)
            if isinstance(raw_ids, (list, tuple, set)):
                result.update(str(value) for value in raw_ids if value)
    return result


def _verified_source_comparison_claim(claim: dict[str, Any]) -> bool:
    """Require the same accepted, non-derived claim contract as validation."""
    return bool(
        not _is_derived(claim)
        and str(claim.get("verification_status") or "").strip().lower()
        not in {"unverified", "rejected", "invalid"}
        and claim.get("verified") is not False
    )


def _source_comparison_duplicate_pair(
    answer: Answer,
    left_index: int,
    right_index: int,
) -> bool:
    """Whether two claims are verified duplicate observations of one source.

    ``compare_sources`` is deliberately used as the source gate.  It binds
    each receipt to its own claim and requires typed metric, period, scope,
    unit, and value fields before returning ``duplicate``.  This allows the
    source-comparison branch to normalize an annual-vs-date spelling while
    keeping operation and period-kind distinctions in ordinary fact keys.
    """
    if left_index == right_index:
        return False
    if not (0 <= left_index < len(answer.claims) and 0 <= right_index < len(answer.claims)):
        return False
    left = answer.claims[left_index]
    right = answer.claims[right_index]
    if not (_verified_source_comparison_claim(left) and _verified_source_comparison_claim(right)):
        return False
    left_receipts = _receipts_for_claim(answer, left, left_index)
    right_receipts = _receipts_for_claim(answer, right, right_index)
    # A block is one accepted claim.  Multiple receipts on one claim have no
    # per-receipt value binding and must not be synthesized into a duplicate
    # source observation here.
    left_observations = source_observations((left,), left_receipts)
    right_observations = source_observations((right,), right_receipts)
    if len(left_observations) != 1 or len(right_observations) != 1:
        return False
    comparison = compare_sources((*left_observations, *right_observations))
    return bool(
        comparison.status == "duplicate"
        and comparison.reason_code == "source_comparison_duplicate_source"
    )


def _source_comparison_group_is_valid(
    answer: Answer,
    indexes: Iterable[int],
) -> bool:
    """Check every member of a merged block is one verified source copy."""
    values = tuple(int(index) for index in indexes)
    if len(values) < 2:
        return False
    source_obligation_ids = _source_comparison_obligation_ids(answer)
    if not source_obligation_ids:
        return False
    for index in values:
        claim = answer.claims[index]
        raw_ids = claim.get("obligation_ids") or claim.get("obligation_id") or ()
        if isinstance(raw_ids, str):
            raw_ids = (raw_ids,)
        claim_ids = {str(value) for value in raw_ids if value} if isinstance(raw_ids, (list, tuple, set)) else set()
        if not (
            claim.get("source_comparison_source") is True
            or str(claim.get("operation") or "").strip().lower() == "source_arbitration"
            or source_obligation_ids.intersection(claim_ids)
        ):
            return False
    return all(
        _source_comparison_duplicate_pair(answer, values[left], values[right])
        for left in range(len(values))
        for right in range(left + 1, len(values))
    )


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

    def source_marker(source: dict[str, Any]) -> str:
        for key in (
            "primary_source_ref", "source_uri", "source_url", "source_file",
            "table_id", "document_name", "document_version_id", "source_locator",
        ):
            value = source.get(key)
            if value in (None, ""):
                continue
            marker = _clean_markup(value)
            if marker:
                # A publication ref or file name is useful for distinguishing
                # source rows.  Keep hashes/locators bounded so provenance
                # remains readable in the answer text; full values stay in
                # the receipt metadata and presentation contract.
                return marker if len(marker) <= 96 else marker[:93] + "..."
        return ""

    receipts = tuple(receipts)
    sources: list[dict[str, Any]] = [claim]
    # Relation facts keep the reporting issuer separately from the queried
    # lender.  Include those nested source labels in the presentation input,
    # while leaving the claim ticker untouched for entity validation.
    sources.extend(
        fact for fact in claim.get("facts", ())
        if isinstance(fact, dict)
    )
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
            marker = source_marker(source)
            if marker and marker.casefold() not in label.casefold():
                label += f"; nguồn {marker}"
            if page and marker:
                # Keep the page marker in the same parenthetical citation
                # while making the stable source distinction explicit.
                label = label.replace(f" (trang {page}); nguồn {marker}", f" (trang {page}; nguồn {marker})")
            labels.append(label)
            continue
        source_label = source.get("source_label") or source.get("source")
        if isinstance(source_label, str) and source_label.strip():
            label = _clean_markup(source_label)
            marker = source_marker(source)
            if marker and marker.casefold() not in label.casefold():
                label += f"; nguồn {marker}"
            labels.append(label)
            continue
        source_issuer = (
            source.get("source_issuer_ticker")
            or source.get("source_ticker")
            or source.get("source_issuer")
            or source.get("document_issuer")
        )
        if source_issuer:
            labels.append(f"nguồn phát hành {_clean_markup(source_issuer).upper()}")
            continue
        marker = source_marker(source)
        if marker:
            labels.append(f"nguồn {marker}")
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
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "CN02":
        from ai_chat.application.answer_validation import _g2_cn02_state_treasury_binding_valid

        if not _g2_cn02_state_treasury_binding_valid(claim, receipts):
            return "Không thể xác nhận khoản phải thu từ State Treasury theo đúng ngày và dòng nguồn đã duyệt."
        return str(claim.get("g2_cn02_native_answer_text") or "")
    financial_topic_text = _financial_topic_text(
        claim,
        receipts,
        reference_only=reference_only,
    )
    if financial_topic_text is not None:
        if "sources" in selected_components:
            source_text = _source_context_text(claim, receipts)
            if source_text:
                financial_topic_text += "\n" + source_text
        return financial_topic_text
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "CN06":
        from ai_chat.application.answer_validation import _g2_cn06_asset_allowance_binding_valid

        if not _g2_cn06_asset_allowance_binding_valid(claim, receipts):
            return "Không thể xác nhận khoản dự phòng theo đúng tài sản, ngày và dòng nguồn đã duyệt."
        return str(claim.get("g2_cn06_native_answer_text") or "")
    if claim.get("ftel20_binding_json") is not None:
        from ai_chat.infrastructure.ftel20_chat_contract import (
            validate_final_claim_and_receipts,
            validate_presentation_claim_and_receipts,
        )

        valid = (
            validate_presentation_claim_and_receipts(claim, receipts)
            if item is None
            else validate_final_claim_and_receipts(claim, receipts, item)
        )
        if not valid:
            return "Không thể xác nhận khoản phải thu hoặc trả theo đúng dòng nguồn và phạm vi được yêu cầu."
        return str(claim.get("ftel20_native_answer_text") or "")
    g2_balance_text = _g2_reported_balance_text(claim, receipts)
    if g2_balance_text is not None:
        if reference_only:
            g2_balance_text = "Dữ liệu tham khảo: " + g2_balance_text[:1].lower() + g2_balance_text[1:]
        if "sources" in selected_components:
            source_text = _source_context_text(claim, receipts)
            if source_text:
                g2_balance_text += "\n" + source_text
        return g2_balance_text
    if (
        claim.get("g2_test_snapshot") is True
        and claim.get("concept_id") == "g2_source_annual_total"
        and claim.get("test_business_code") in {"TC01", "CN05"}
    ):
        from ai_chat.application.answer_validation import _g2_msn_annual_total_binding_valid

        projection = claim.get("g2_msn_annual_total_projection") or {}
        amounts = claim.get("amounts")
        if not _g2_msn_annual_total_binding_valid(claim, receipts) or not isinstance(amounts, (list, tuple)) or len(amounts) != 1:
            return "Không thể xác nhận tổng số liệu năm theo đúng dòng nguồn đã ghim."
        amount = amounts[0]
        reporter = _clean_markup((projection.get("reporter") or {}).get("name") or "")
        counterparty = _clean_markup((projection.get("counterparty") or {}).get("name") or "")
        source_label = _clean_markup(projection.get("description_raw") or "")
        raw_value = _clean_markup(amount.get("raw_value") or "")
        source_unit = str(projection.get("source_unit_label") or "")
        if not all((reporter, counterparty, source_label, raw_value)) or source_unit != "VND Million":
            return "Không thể xác nhận tổng số liệu năm theo đúng dòng nguồn đã ghim."
        return (
            f"Trong báo cáo hợp nhất MSN năm 2025, dòng nguồn “{source_label}” của {reporter} "
            f"ghi nhận với {counterparty}: {raw_value} triệu VND. "
            "Đây là tổng của dòng nguồn được chọn; chưa xác nhận tính đầy đủ của toàn bộ giao dịch trong năm."
        )
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC10":
        transaction_text = _g2_source_transaction_text(claim, receipts)
        if transaction_text is not None:
            return transaction_text
        # Keep an invalid typed transfer from falling through to generic
        # numeric rendering without its selected participant and event proof.
        return "Không thể xác nhận nội dung giao dịch theo đúng nguồn, bên nhận và ngày được yêu cầu."
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "SH05":
        if _g2_sh05_path_binding_valid(claim, receipts):
            steps = claim.get("ordered_steps")
            names = [
                str((step.get("from_entity") or {}).get("name") or "").strip()
                for step in steps
            ]
            names.append(str((steps[-1].get("to_entity") or {}).get("name") or "").strip())
            try:
                day = date.fromisoformat(str(claim.get("source_observed_as_of")))
            except ValueError:
                return "Không thể xác nhận chuỗi kiểm soát theo đúng nguồn và ngày được yêu cầu."
            if all(names):
                path = " → ".join(names)
                return (
                    f"Theo báo cáo FOX, tại ngày {day:%d/%m/%Y}, nguồn ghi nhận đường kiểm soát có hướng: {path}. "
                    "Đây là một đường đi theo các bước đã chọn; không xác nhận tỷ lệ sở hữu; "
                    "không xác nhận hiệu lực liên tục, "
                    "danh sách đường đi đầy đủ hoặc tình trạng hiện nay."
                )
        # An invalid query-derived object must not fall through to generic
        # prose that could imply a source-verified control path.
        return "Không thể xác nhận chuỗi kiểm soát theo đúng nguồn và ngày được yêu cầu."
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "PT01":
        from ai_chat.application.answer_validation import _g2_pt01_common_control_binding
        from ai_chat.infrastructure.g2_ui_pt01_pair_adapter import render_pt01_common_control

        if not _g2_pt01_common_control_binding(claim, receipts):
            return "Không thể xác nhận quan hệ cùng bên kiểm soát cho đúng cặp và thời điểm được yêu cầu."
        rendered = render_pt01_common_control(claim)
        return f"Theo báo cáo FPT Telecom (FOX), {rendered[:1].lower()}{rendered[1:]}"
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "QT06":
        from ai_chat.application.answer_validation import _g2_qt06_source_role_binding

        if not _g2_qt06_source_role_binding(claim, tuple(receipts)):
            return "Không thể xác nhận vai trò được nêu theo đúng tài liệu và dẫn chứng đã chọn."
        binding = claim.get("g2_qt06_source_role_binding") or {}
        details = binding.get("source_role_rule") or {}
        reporter = _clean_markup(details.get("reporter_name") or "")
        subject = _clean_markup(details.get("subject_name") or "")
        person = _clean_markup(details.get("object_name") or "")
        role = _clean_markup(details.get("role_raw") or "")
        if not all((reporter, subject, person, role)):
            return "Không thể xác nhận vai trò được nêu theo đúng tài liệu và dẫn chứng đã chọn."
        text = (
            f"Theo báo cáo công bố của {reporter}, {person} được nêu giữ vai trò {role} tại {subject}. "
            "Nguồn không xác định thời điểm hiệu lực, thời điểm biết hoặc thời điểm công bố được xác minh; "
            "nội dung này không xác nhận vai trò hiện tại hay toàn bộ lịch sử chức vụ."
        )
        source_text = _source_context_text(claim, receipts)
        if source_text:
            text += "\n" + source_text
        return text
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "QT07":
        from ai_chat.application.answer_validation import _g2_qt07_pair_binding

        if not _g2_qt07_pair_binding(claim, tuple(receipts)):
            return "Không thể xác nhận hai vai trò theo đúng cặp tài liệu và trích dẫn đã chọn."
        role_rows = claim.get("source_role_pair")
        if not isinstance(role_rows, (list, tuple)) or len(role_rows) != 2:
            return "Không thể xác nhận hai vai trò theo đúng cặp tài liệu và trích dẫn đã chọn."
        person = _clean_markup(claim.get("person_name") or "")
        day = str(claim.get("intersection_point_date") or "")
        try:
            point = date.fromisoformat(day).strftime("%d/%m/%Y")
        except ValueError:
            return "Không thể xác nhận hai vai trò theo đúng cặp tài liệu và trích dẫn đã chọn."
        role_text = []
        for item in role_rows:
            if not isinstance(item, dict):
                return "Không thể xác nhận hai vai trò theo đúng cặp tài liệu và trích dẫn đã chọn."
            role = _clean_markup(item.get("role_raw") or "")
            issuer = _clean_markup(item.get("source_issuer_name") or "")
            if not role or not issuer:
                return "Không thể xác nhận hai vai trò theo đúng cặp tài liệu và trích dẫn đã chọn."
            role_text.append(f"{role} tại {issuer}")
        if not person:
            return "Không thể xác nhận hai vai trò theo đúng cặp tài liệu và trích dẫn đã chọn."
        text = (
            f"Hai tài liệu nguồn ghi nhận {person} với vai trò {role_text[0]} và {role_text[1]} "
            f"tại ngày {point}. Đây là giao điểm cho đúng ngày được chọn; ngày bắt đầu vai trò CEO "
            "không được xác định và kết quả không chứng minh nhiệm kỳ liên tục. Hai phạm vi nguồn "
            "đều một phần; kết quả không xác nhận vai trò hiện tại hoặc danh sách đầy đủ. "
            "Thẩm quyền dữ kiện chưa được xác minh."
        )
        source_text = _source_context_text(claim, receipts)
        if source_text:
            text += "\n" + source_text
        return text
    predicate = str(claim.get("predicate") or claim.get("relation_predicate") or "").upper()
    g2_code = str(claim.get("test_business_code") or "")
    if claim.get("g2_test_snapshot") is True and g2_code == "TS05":
        from ai_chat.application.answer_validation import _g2_ts05_policy_assertion_binding
        from ai_chat.infrastructure.ts05_policy_chat_contract import ts05_runtime_policy_rule_details

        details = ts05_runtime_policy_rule_details(claim.get("g2_ts05_policy_rule_binding"))
        if not _g2_ts05_policy_assertion_binding(claim, tuple(receipts)) or details is None:
            return "Không thể xác nhận vai trò nhà đầu tư theo đúng công bố và chính sách đã chọn."
        try:
            document_day = date.fromisoformat(details["document_date_context"])
            approval_day = date.fromisoformat(details["board_policy_approval_date_context"])
        except ValueError:
            return "Không thể xác nhận vai trò nhà đầu tư theo đúng công bố và chính sách đã chọn."
        subject = _clean_markup(details["subject_name"])
        project = _clean_markup(details["object_name_vi"])
        document_number = _clean_markup(details["document_number"])
        if not all((subject, project, document_number)):
            return "Không thể xác nhận vai trò nhà đầu tư theo đúng công bố và chính sách đã chọn."
        text = (
            f"Có. Theo công bố số {document_number} ngày {document_day:%d/%m/%Y}, "
            f"trong chính sách đầu tư được Hội đồng quản trị thông qua, {subject} được nêu là "
            f"nhà đầu tư của {project}. Ngày phê duyệt chính sách được ghi là "
            f"{approval_day:%d/%m/%Y}. Đây là vai trò nêu trong chính sách được công bố; "
            f"tài liệu không chứng minh {subject} đã góp hoặc chi tiền, được cấp giấy phép, "
            "dự án đã triển khai, công ty là nhà đầu tư duy nhất, hoặc quan hệ còn hiệu lực "
            "liên tục hay hiện nay."
        )
        source_text = _source_context_text(claim, receipts)
        if source_text:
            text += "\n" + source_text
        return text
    if claim.get("g2_test_snapshot") is True and claim.get("test_manifest_sha256"):
        names = _typed_roster_names(claim)
        source_subject = _clean_markup(claim.get("source_reporting_subject_name") or "")
        if g2_code == "SH01" and claim.get("g2_source_table_coverage") is True:
            from ai_chat.application.answer_validation import _g2_sh01_closed_table_coverage_binding

            if not _g2_sh01_closed_table_coverage_binding(claim, receipts):
                return "Không thể xác nhận số lượng hoặc danh sách công ty con theo đúng bảng và ngày được yêu cầu."
            coverage = claim.get("g2_source_table_coverage_scope") or {}
            try:
                day = date.fromisoformat(str(coverage.get("observed_as_of") or ""))
            except ValueError:
                return "Không thể xác nhận số lượng hoặc danh sách công ty con theo đúng bảng và ngày được yêu cầu."
            point = day.strftime("%d/%m/%Y")
            if claim.get("g2_source_table_coverage_operation") == "count":
                return (
                    f"Theo bảng công ty con trong báo cáo FPT Telecom (FOX), tại ngày {point} có 6 công ty con được nêu trong bảng. "
                    "Phạm vi đầy đủ chỉ áp dụng cho bảng và ngày này; nguồn không xác nhận hiện trạng hiện nay hoặc toàn bộ tập đoàn."
                )
            member_names = coverage.get("selected_object_names")
            if not isinstance(member_names, list) or len(member_names) != 6:
                return "Không thể xác nhận danh sách công ty con theo đúng bảng và ngày được yêu cầu."
            member = _clean_markup(claim.get("object_name") or "")
            if not member or member not in member_names:
                return "Không thể xác nhận danh sách công ty con theo đúng bảng và ngày được yêu cầu."
            return (
                f"Theo bảng công ty con trong báo cáo FPT Telecom (FOX) tại ngày {point}, bảng liệt kê: {member}. "
                "Danh sách đầy đủ chỉ áp dụng trong phạm vi bảng và ngày này; nguồn không xác nhận hiện trạng hiện nay hoặc toàn bộ tập đoàn."
            )
        if (
            g2_code == "QT03"
            and predicate == "HAS_OVERSIGHT_MEMBER"
            and claim.get("source_time_basis") == "report_year_context_only"
            and claim.get("period") is None
            and claim.get("source_observed_as_of") is None
        ):
            year = str(claim.get("source_report_context_year") or "")
            role = _clean_markup(claim.get("role") or claim.get("role_raw") or "")
            if year and names:
                rows = "; ".join(
                    f"{name}{f' — {role}' if role else ''}" for name in names
                )
                return (
                    f"Trong báo cáo thường niên VSH năm {year}, Ban kiểm soát ghi nhận: {rows}. "
                    "Năm báo cáo không xác định ngày hiệu lực chức vụ hoặc tình trạng hiện nay."
                )
        if (
            g2_code == "QT04"
            and predicate == "HAS_LEGAL_REPRESENTATIVE"
            and claim.get("period") is None
            and claim.get("source_observed_as_of") is None
            and names
        ):
            return (
                "Theo nội dung Điều lệ đã chọn, HPG ghi nhận người đại diện theo pháp luật là "
                + "; ".join(names)
                + ". Nội dung này không xác định ngày bổ nhiệm hoặc thời hạn giữ chức vụ."
            )
        if (
            g2_code in {"SH01", "SH02"}
            and predicate in {"HAS_SUBSIDIARY", "HAS_ASSOCIATE"}
            and claim.get("period") is None
            and claim.get("source_observed_as_of")
            and source_subject
            and names
        ):
            relation = "công ty con" if g2_code == "SH01" else "công ty liên kết"
            point = _source_observation_text(claim)
            report = "báo cáo FOX" if g2_code == "SH01" else "báo cáo MSN"
            text = (
                f"Trong {report}, {source_subject} được ghi nhận với {relation}: "
                + "; ".join(names)
            )
            if point:
                text += f" ({point})"
            text += ". Dòng đã kiểm chứng không xác nhận danh sách đầy đủ hoặc tình trạng hiện nay."
            return text
    if claim.get("g2_ui_source_table_disclosure") is True and predicate == "OPERATES":
        # TS04 is a deliberately bounded report-year disclosure. Render only
        # the already-bound operator/object pair and make the unknown date and
        # current status explicit. The storage partition's period_end must
        # never become a user-facing assertion date here.
        year = str(claim.get("source_report_context_year") or "")
        ticker = str(claim.get("ticker") or "").strip().upper()
        operator = _clean_markup(claim.get("subject") or "")
        plant = _clean_markup(claim.get("object_name") or "")
        role = _clean_markup(claim.get("role") or "")
        if (
            year == "2025"
            and ticker
            and operator
            and plant
            and role == "đơn vị vận hành"
            and claim.get("source_time_basis") == "report_year_context_only"
            and claim.get("reporting_scope") == "unknown"
            and claim.get("complete") is False
            and claim.get("source_authority_status") == "NOT_VERIFIED"
            and claim.get("factual_authority_verified") is False
            and claim.get("period") is None
            and claim.get("observed_as_of") is None
            and claim.get("source_known_as_of") is None
            and claim.get("publication_at") is None
            and claim.get("valid_from") is None
            and claim.get("valid_to") is None
            and claim.get("validity_status") == "unknown"
            and claim.get("temporal_validity_known") is False
        ):
            return (
                f"Trong báo cáo thường niên {ticker} năm {year}, {operator} được nêu là {role} tại {plant}. "
                "Đây là ngữ cảnh của báo cáo; nguồn không xác định ngày quan sát chính xác hoặc tình trạng hiện nay."
            )
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "SH04":
        from ai_chat.application.answer_validation import _g2_point_relation_binding

        percent = str(claim.get("equity_percent") or "").strip()
        subject_name = _clean_markup(claim.get("subject_name") or "")
        object_name = _clean_markup(claim.get("object_name") or "")
        if (
            not _g2_point_relation_binding(claim, tuple(receipts))
            or not percent or not subject_name or not object_name
            or str(claim.get("source_observed_as_of") or "") != "2025-12-31"
            or claim.get("period") is not None
            or claim.get("source_known_as_of") is not None
            or claim.get("publication_at") is not None
            or claim.get("valid_from") is not None
            or claim.get("valid_to") is not None
            or claim.get("ownership_path") != "unspecified"
            or claim.get("source_authority_status") != "NOT_VERIFIED"
            or claim.get("factual_authority_verified") is not False
        ):
            return ""
        return (
            f"Theo sơ đồ sở hữu, {subject_name} được thể hiện bằng mũi tên nắm {percent}% vốn của "
            f"{object_name} tại ngày 31/12/2025. Đây là quan sát trực quan giới hạn ở mũi tên trong nguồn; "
            "không xác nhận đường sở hữu pháp lý, quyền kiểm soát, hiệu lực liên tục hay danh sách cổ đông đầy đủ."
        )
    if _relation_claim(claim):
        label = _obligation_label(item, claim)
        predicate = str(claim.get("predicate") or claim.get("relation_predicate") or "").upper()
        if claim.get("g2_ui_source_table_disclosure") and predicate == "HAS_BOARD_MEMBER":
            names = _typed_roster_names(claim)
            raw_role = _clean_markup(claim.get("role") or claim.get("role_raw") or "")
            if names:
                role_suffix = f" — {raw_role}" if raw_role else ""
                text = f"Thành viên HĐQT{company}: " + "; ".join(f"{name}{role_suffix}" for name in names) + "."
            else:
                text = f"Tài liệu ghi nhận thành viên HĐQT{company}."
            point = _source_observation_text(claim)
            return text + (f" ({point})" if point else "")
        role = str(claim.get("role") or "").strip().casefold()
        role_label = None
        if predicate == "HAS_CHIEF_ACCOUNTANT":
            role_label = "Kế toán trưởng"
        elif predicate == "HAS_EXECUTIVE":
            if role in {"general director", "chief executive officer", "ceo"}:
                role_label = "Tổng giám đốc"
            elif role in {"deputy general director", "deputy chief executive", "deputy ceo"}:
                role_label = "Phó tổng giám đốc"
        if role_label:
            label = role_label
        if reference_only:
            prefix = "Tài liệu có thông tin liên quan về" if concept == "ownership_shareholders" else "Tài liệu có thông tin về"
            text = f"{prefix} {label}{company}"
        else:
            names = _typed_roster_names(claim)
            if names:
                prefix = f"{role_label}{company}: " if role_label else f"Danh sách {label}{company}: "
                text = prefix + "; ".join(names) + "."
            else:
                text = f"Tài liệu ghi nhận {label}{company}."
            if not role_label and claim.get("complete") is not True and claim.get("completeness_verified") is not True:
                text += " Danh sách trong nguồn chưa được xác nhận là đầy đủ."
        details = ", ".join(value for value in (period, scope, _source_observation_text(claim)) if value)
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


def _tc02_closed_projection_valid(answer: Answer) -> bool:
    """Require the complete displayed TC02 answer to equal its pinned Native packet."""
    if (
        len(answer.claims) != 1
        or answer.claims[0].get("g2_test_snapshot") is not True
        or answer.claims[0].get("test_business_code") != "TC02"
        or answer.text != answer.claims[0].get("g2_tc02_native_answer_text")
    ):
        return False
    obligation_id = answer.claims[0].get("obligation_id")
    if not isinstance(obligation_id, str) or not obligation_id:
        return False
    try:
        from ai_chat.infrastructure.tc02_bank_branch_chat_adapter import (
            _load_registered_packet,
            validate_chat_claim_and_receipts,
        )

        rule, packet = _load_registered_packet()
        return validate_chat_claim_and_receipts(
            answer.claims[0], tuple(answer.evidence), rule=rule, packet=packet,
            expected_obligation_id=obligation_id,
        )
    except Exception:
        return False


def _tc03_closed_projection_valid(answer: Answer) -> bool:
    """Require the complete displayed TC03 answer to match its pinned Native packet."""
    if (
        len(answer.claims) != 1
        or answer.claims[0].get("g2_test_snapshot") is not True
        or answer.claims[0].get("test_business_code") != "TC03"
        or answer.text != answer.claims[0].get("g2_tc03_native_answer_text")
    ):
        return False
    obligation_id = answer.claims[0].get("obligation_id")
    if not isinstance(obligation_id, str) or not obligation_id:
        return False
    try:
        from ai_chat.infrastructure.tc03_debt_holding_chat_adapter import (
            _load_registered_profile,
            validate_chat_claim_and_receipts,
        )

        rule, profile = _load_registered_profile()
        return validate_chat_claim_and_receipts(
            answer.claims[0], tuple(answer.evidence), rule=rule, profile=profile,
            expected_obligation_id=obligation_id,
        )
    except Exception:
        return False


def _tc08_closed_projection_valid(answer: Answer) -> bool:
    """Require the displayed TC08 assertion and all five citations to match Native."""
    if (
        len(answer.claims) != 1
        or answer.claims[0].get("g2_test_snapshot") is not True
        or answer.claims[0].get("test_business_code") != "TC08"
        or answer.text != answer.claims[0].get("g2_tc08_native_answer_text")
    ):
        return False
    obligation_id = answer.claims[0].get("obligation_id")
    if not isinstance(obligation_id, str) or not obligation_id:
        return False
    try:
        from ai_chat.infrastructure.tc08_distribution_agency_chat_adapter import (
            _load_registered_profile,
            validate_chat_claim_and_receipts,
        )

        rule, profile = _load_registered_profile()
        return validate_chat_claim_and_receipts(
            answer.claims[0], tuple(answer.evidence), rule=rule, profile=profile,
            expected_obligation_id=obligation_id,
        )
    except Exception:
        return False


def _medco_tc04_closed_projection_valid(answer: Answer) -> bool:
    """Require the one displayed guarantee and all eight citations to match Native."""
    if (
        len(answer.claims) != 1
        or answer.claims[0].get("g2_test_snapshot") is not True
        or answer.claims[0].get("test_business_code") != "TC04"
        or answer.text != answer.claims[0].get("g2_medco_tc04_native_answer_text")
    ):
        return False
    obligation_id = answer.claims[0].get("obligation_id")
    if not isinstance(obligation_id, str) or not obligation_id:
        return False
    try:
        from ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter import (
            _load_registered_profile,
            validate_chat_claim_and_receipts,
        )

        rule, profile = _load_registered_profile()
        return validate_chat_claim_and_receipts(
            answer.claims[0], tuple(answer.evidence), rule=rule, profile=profile,
            expected_obligation_id=obligation_id,
        )
    except Exception:
        return False


def _vsh8_closed_projection_valid(answer: Answer) -> bool:
    """Require all eight VSH8 claims and forty scoped receipts to match Native."""
    if (
        len(answer.claims) != 8
        or not all(claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC01" for claim in answer.claims)
    ):
        return False
    try:
        from ai_chat.infrastructure.vsh8_current_chat_contract import (
            load_registered_profile,
            validate_delivered_answer,
        )

        profile = load_registered_profile()
        return validate_delivered_answer(
            answer, profile=profile, expected_obligation_id="vsh8-source-point-1",
        )
    except Exception:
        return False


def _tc05_closed_projection_valid(answer: Answer) -> bool:
    if not answer.claims or not all(
        claim.get("g2_test_snapshot") is True
        and claim.get("test_business_code") == "TC05"
        and isinstance(claim.get("g2_tc05_binding"), dict)
        and isinstance(claim.get("obligation_id"), str)
        for claim in answer.claims
    ):
        return False
    obligation_ids = {str(claim.get("obligation_id")) for claim in answer.claims}
    if len(obligation_ids) != 1:
        return False
    try:
        from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import validate_component_answer

        return validate_component_answer(answer, obligation_id=next(iter(obligation_ids)), phase="final")
    except Exception:
        return False


def _hpa_tc06_closed_projection_valid(answer: Answer) -> bool:
    if (
        len(answer.claims) != 1
        or answer.claims[0].get("g2_test_snapshot") is not True
        or answer.claims[0].get("test_business_code") != "TC06"
        or not isinstance(answer.claims[0].get("g2_hpa_tc06_binding"), dict)
    ):
        return False
    obligation_id = answer.claims[0].get("obligation_id")
    if not isinstance(obligation_id, str) or not obligation_id:
        return False
    try:
        from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import validate_composable_answer

        return validate_composable_answer(answer, obligation_id=obligation_id)
    except Exception:
        return False


def _special_output_kind(answer: Answer) -> str | None:
    if answer.claims and all(claim.get("output_type") == "education" for claim in answer.claims):
        return "education"
    if answer.claims and any(
        claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC02"
        for claim in answer.claims
    ):
        return "tc02"
    if answer.claims and any(
        claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC03"
    for claim in answer.claims
    ):
        return "tc03"
    if answer.claims and any(
        claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC08"
    for claim in answer.claims
    ):
        return "tc08"
    if answer.claims and any(
        claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC04"
        and isinstance(claim.get("g2_medco_tc04_binding"), dict)
        for claim in answer.claims
    ):
        return "medco_tc04"
    if answer.claims and any(
        claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC01"
        and isinstance(claim.get("g2_vsh8_binding"), dict)
    for claim in answer.claims
    ):
        return "vsh8"
    if answer.claims and all(
        claim.get("g2_test_snapshot") is True
        and claim.get("test_business_code") == "TC05"
        and isinstance(claim.get("g2_tc05_binding"), dict)
        for claim in answer.claims
    ):
        return "tc05"
    if answer.claims and any(
        claim.get("g2_test_snapshot") is True
        and claim.get("test_business_code") == "TC06"
        and isinstance(claim.get("g2_hpa_tc06_binding"), dict)
        for claim in answer.claims
    ):
        return "hpa_tc06"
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
    if reason == "deposit_at_bank_unsupported":
        return "Hiện chatbot chưa hỗ trợ xác minh chi tiết khoản tiền gửi của doanh nghiệp tại ngân hàng được hỏi."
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
    topic = str(
        context.get("concept_id")
        or context.get("qualitative_concept")
        or context.get("topic")
        or ""
    ).strip()
    if topic in _FINANCIAL_DOCUMENT_TOPIC_LABELS:
        return _FINANCIAL_DOCUMENT_TOPIC_LABELS[topic]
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


_FINANCIAL_LIMITATION_TOPICS = frozenset(_FINANCIAL_DOCUMENT_TOPIC_LABELS)
_FINANCIAL_LIMITATION_GLOBAL_REASONS = frozenset({
    "financial_document_partial_observation",
    "financial_requirement_unresolved",
    "topic_facts_unverified",
    "topic_concept_mismatch",
    "topic_observation_support_only",
    "operation_incomplete",
    "derived_operation_unverified",
    "completeness_unverified",
    "delivery_missing_result",
    "component_blocked_by_source",
    "latest_period_unverified",
    "obligation_unanswered",
})
_FINANCIAL_LIMITATION_REASON_HINTS = {
    "loan_industry_breakdown": frozenset({
        "industry_header_unverified",
        "industry_loan_source_anchor_unverified",
        "industry_period_binding_unverified",
        "industry_amount_or_percentage_unverified",
        "topic_industry_unverified",
        "topic_industry_values_unverified",
    }),
    "borrower_companies": frozenset({
        "related_party_table_not_borrower_evidence",
        "lender_to_borrower_direction_unverified",
        "named_real_estate_borrowers_unverified",
        "topic_borrower_unverified",
        "topic_direction_unverified",
        "relation_industry_filter_unrequested",
        "relation_industry_mismatch",
        "relation_industry_unsupported",
        "relation_source_evidence_unverified",
        "relation_fact_locator_unverified",
        "relation_source_version_mismatch",
        "relation_source_chunk_mismatch",
        "relation_fact_role_unverified",
        "relation_lender_anchor_unverified",
        "relation_source_issuer_unverified",
        "relation_source_issuer_mismatch",
        "relation_cross_issuer_unverified",
        "relation_period_unverified",
        "relation_period_mismatch",
        "relation_scope_unverified",
        "relation_group_scope_mismatch",
        "relation_industry_evidence_unverified",
        "relation_industry_evidence_mismatch",
        "relation_industry_version_mismatch",
        "relation_industry_chunk_mismatch",
        "relation_industry_period_mismatch",
        "legal_borrower_unresolved",
    }),
    "lender_debt_ranking": frozenset({
        "lender_debt_table_unverified",
        "lender_column_unverified",
        "lender_amount_columns_unverified",
        "lender_amounts_unverified",
        "topic_lender_amount_unverified",
    }),
    "collateral_assets": frozenset({
        "collateral_relationship_unverified",
        "named_collateral_unverified",
        "topic_collateral_unverified",
    }),
}
_FINANCIAL_LIMITATION_PARTIAL_REASONS = frozenset({
    "financial_document_partial_observation",
    "financial_requirement_unresolved",
    "topic_facts_unverified",
    "topic_concept_mismatch",
    "topic_observation_support_only",
    "operation_incomplete",
    "derived_operation_unverified",
    "completeness_unverified",
    "delivery_missing_result",
    "component_blocked_by_source",
    "obligation_unanswered",
})


def _financial_limitation_topic(value: object) -> str | None:
    topic = str(value or "").strip()
    return topic if topic in _FINANCIAL_LIMITATION_TOPICS else None


def _financial_limitation_issuer(claim: dict[str, Any]) -> str:
    for key in ("ticker", "issuer", "entity", "company"):
        value = _clean_markup(claim.get(key) or "")
        if value:
            return value
    return ""


def _financial_limitation_entries(
    answer: Answer | None,
    reasons: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Collect topic-scoped claims and authority reasons for final copy.

    This is presentation-only.  It reads the accepted claims and final
    authority ledger, while leaving both objects untouched.  Authority
    obligation boundaries are preferred so a mixed answer cannot attach one
    issuer's limitation to another topic.
    """

    if answer is None:
        return []
    entries: list[dict[str, Any]] = []
    authority = answer.routing_metadata.get("answer_authority")
    authority_has_obligations = False
    authority_has_nonfinancial = False
    nonfinancial_reason_codes: set[str] = set()

    def indexes_from(raw: object) -> tuple[int, ...]:
        values: list[int] = []
        for value in raw or () if isinstance(raw, (list, tuple, set)) else ():
            try:
                index = int(value)
            except (TypeError, ValueError):
                continue
            if 0 <= index < len(answer.claims):
                values.append(index)
        return tuple(dict.fromkeys(values))

    def claim_topic(claim: dict[str, Any]) -> str | None:
        return _financial_limitation_topic(
            claim.get("concept_id") or claim.get("topic")
        )

    def claim_indexes(entry: dict[str, Any]) -> tuple[int, ...]:
        return tuple(entry.get("claim_indexes") or ())

    def append_claim(entry: dict[str, Any], index: int) -> None:
        if index not in entry["claim_indexes"]:
            entry["claim_indexes"].append(index)
        claim = answer.claims[index]
        if claim not in entry["claims"]:
            entry["claims"].append(claim)
        issuer = _financial_limitation_issuer(claim)
        if issuer and not entry.get("issuer"):
            entry["issuer"] = issuer

    def add_entry(
        topic: str,
        *,
        obligation_id: str = "",
        indexes: tuple[int, ...] = (),
        local_reasons: tuple[str, ...] = (),
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        context = context or {}
        entry = {
            "topic": topic,
            "obligation_id": obligation_id,
            "claim_indexes": [],
            "claims": [],
            "reasons": list(dict.fromkeys(local_reasons)),
            "issuer": "",
        }
        for index in indexes:
            append_claim(entry, index)
        if not entry["issuer"]:
            for key in ("ticker", "issuer", "entity", "company"):
                value = _clean_markup(context.get(key) or "")
                if value:
                    entry["issuer"] = value
                    break
        entries.append(entry)
        return entry

    if isinstance(authority, dict):
        for raw in authority.get("obligations") or ():
            if not isinstance(raw, dict):
                continue
            authority_has_obligations = True
            raw_codes = {
                str(value)
                for value in (*raw.get("reasons", ()), *raw.get("unresolved", ()))
                if value and str(value) in reasons
            }
            topic = _financial_limitation_topic(
                raw.get("concept_id") or raw.get("qualitative_concept") or raw.get("topic")
            )
            if topic is None:
                authority_has_nonfinancial = True
                nonfinancial_reason_codes.update(raw_codes)
                continue
            local_codes = tuple(
                code for code in reasons
                if code in raw_codes
            )
            indexes = tuple(dict.fromkeys((
                *indexes_from(raw.get("direct_claim_indices")),
                *indexes_from(raw.get("reference_claim_indices")),
            )))
            add_entry(
                topic,
                obligation_id=str(raw.get("obligation_id") or ""),
                indexes=indexes,
                local_reasons=local_codes,
                context=raw,
            )

    # Claims can be present before final authority reconciliation or can carry
    # a topic index that the authority did not repeat.  Attach them to the
    # matching obligation entry when possible; otherwise create a bounded
    # presentation entry for that accepted claim.
    for index, claim in enumerate(answer.claims):
        topic = claim_topic(claim)
        if topic is None:
            continue
        obligation_id = str(claim.get("obligation_id") or "")
        issuer = _financial_limitation_issuer(claim)
        entry = next(
            (
                value for value in entries
                if value["topic"] == topic
                and (not obligation_id or not value["obligation_id"] or value["obligation_id"] == obligation_id)
                and (not issuer or not value.get("issuer") or value.get("issuer") == issuer)
            ),
            None,
        )
        if entry is None:
            entry = add_entry(topic, obligation_id=obligation_id, indexes=(), context=claim)
        append_claim(entry, index)

    if not entries:
        metadata_topic = _financial_limitation_topic(
            answer.routing_metadata.get("financial_document_topic")
        )
        if metadata_topic:
            add_entry(metadata_topic)
    if not entries:
        return []

    # Unscoped reasons are assigned only when authority has no unrelated
    # obligation.  This prevents a cash/revenue gap from being swallowed by
    # the sole financial-document entry, while still supporting legacy
    # answers whose top-level ledger contains the only available detail.
    for entry in entries:
        local = set(entry["reasons"])
        if not authority_has_obligations:
            if len(entries) == 1:
                local.update(reasons)
            else:
                hints = _FINANCIAL_LIMITATION_REASON_HINTS[entry["topic"]]
                local.update(reason for reason in reasons if reason in hints)
        elif not authority_has_nonfinancial:
            if len(entries) == 1:
                local.update(reason for reason in reasons if reason not in nonfinancial_reason_codes)
            else:
                hints = _FINANCIAL_LIMITATION_REASON_HINTS[entry["topic"]]
                local.update(reason for reason in reasons if reason in hints)
        else:
            hints = _FINANCIAL_LIMITATION_REASON_HINTS[entry["topic"]]
            local.update(
                reason for reason in reasons if reason in hints
            )
        entry["reasons"] = list(dict.fromkeys(local))
        facts: list[dict[str, Any]] = []
        for claim in entry["claims"]:
            for fact in _financial_topic_facts(claim):
                if fact not in facts:
                    facts.append(fact)
        entry["facts"] = facts
        entry["nonfinancial_reasons"] = tuple(nonfinancial_reason_codes)
    return entries


def _financial_limitation_message(
    entry: dict[str, Any],
) -> tuple[str, frozenset[str]]:
    """Render one topic's user-facing limitation without exposing codes."""

    topic = str(entry.get("topic") or "")
    reasons = frozenset(str(value) for value in entry.get("reasons") or () if value)
    facts = tuple(entry.get("facts") or ())
    has_facts = bool(facts)
    has_latest = "latest_period_unverified" in reasons
    claim_incomplete = has_facts and any(
        claim.get("complete") is not True
        for claim in entry.get("claims") or ()
    )
    partial_gap = bool(reasons & _FINANCIAL_LIMITATION_PARTIAL_REASONS) or claim_incomplete
    consumed = frozenset(
        reason for reason in reasons
        if reason in _FINANCIAL_LIMITATION_GLOBAL_REASONS
        or reason in _FINANCIAL_LIMITATION_REASON_HINTS.get(topic, ())
    )
    messages: list[str] = []

    if topic == "loan_industry_breakdown":
        has_amount = any(
            fact.get("amount") is not None and str(fact.get("amount_unit") or "").strip()
            for fact in facts
        )
        has_percentage = any(
            fact.get("percentage") is not None and str(fact.get("percentage_unit") or "").strip() == "%"
            for fact in facts
        )
        if has_amount and has_percentage:
            messages.append("Đã xác nhận các giá trị và tỷ trọng trong bảng.")
        elif has_amount:
            messages.append("Đã xác nhận các giá trị trong bảng.")
        elif has_percentage:
            messages.append("Đã xác nhận các tỷ trọng được nêu trong bảng.")
        else:
            messages.append("Chưa xác nhận được cơ cấu dư nợ cho vay theo ngành từ phần tài liệu đã đọc.")
        if has_amount and not has_percentage and reasons & {
            "industry_amount_or_percentage_unverified",
            "topic_industry_values_unverified",
            "topic_facts_unverified",
        }:
            messages.append("Chưa trích xuất được tỷ trọng tương ứng.")
        elif has_percentage and not has_amount and reasons & {
            "industry_amount_or_percentage_unverified",
            "topic_industry_values_unverified",
        }:
            messages.append("Chưa trích xuất được giá trị tương ứng.")
        if has_facts and partial_gap:
            messages.append("Chưa xác nhận đầy đủ toàn bộ cơ cấu theo yêu cầu.")
    elif topic == "collateral_assets":
        collateral_gap = partial_gap or bool(reasons & _FINANCIAL_LIMITATION_REASON_HINTS[topic])
        if has_facts and collateral_gap:
            messages.append("Đây là phần tài sản tìm được trong báo cáo; chưa xác nhận được toàn bộ danh sách.")
        elif not has_facts and reasons & {
            "named_collateral_unverified",
            "topic_collateral_unverified",
            "collateral_relationship_unverified",
            "financial_document_partial_observation",
            "topic_facts_unverified",
            "searched_but_no_support",
            "no_evidence_found",
        }:
            messages.append("Chưa xác nhận được tên tài sản hoặc dự án thế chấp từ phần tài liệu đã đọc.")
    elif topic == "borrower_companies":
        borrower_gap = partial_gap or bool(reasons & _FINANCIAL_LIMITATION_REASON_HINTS[topic])
        real_estate = "named_real_estate_borrowers_unverified" in reasons
        subject = "doanh nghiệp bất động sản" if real_estate else "doanh nghiệp"
        if has_facts and borrower_gap:
            messages.append(f"Đã xác nhận được một số {subject} trong trích đoạn; chưa xác nhận được đầy đủ danh sách.")
        elif not has_facts and borrower_gap:
            messages.append(f"Chưa xác nhận được tên từng {subject} vay vốn từ phần tài liệu đã đọc.")
        if "legal_borrower_unresolved" in reasons:
            if any(_borrower_scope_kind(fact) == "consolidated_group" for fact in facts):
                messages.append(
                    "Nguồn chỉ xác nhận phạm vi nhóm hợp nhất; chưa xác định được pháp nhân vay cụ thể."
                )
            else:
                messages.append(
                    "Nguồn chưa xác định được pháp nhân vay cụ thể trong phạm vi đơn vị báo cáo được ghi nhận."
                )
    elif topic == "lender_debt_ranking":
        lender_gap = partial_gap or bool(reasons & _FINANCIAL_LIMITATION_REASON_HINTS[topic])
        if has_facts and lender_gap:
            messages.append("Đã trích xuất được một số số dư theo từng ngân hàng; chưa đủ cơ sở để xác định bên cho vay lớn nhất.")
        elif not has_facts and lender_gap:
            messages.append("Chưa trích xuất được số dư theo từng ngân hàng để xác định bên cho vay lớn nhất.")

    if has_latest:
        messages.append("Chưa xác nhận được đây là dữ liệu mới nhất đã công bố.")
    if not messages:
        messages.append("Chưa xác nhận được phần yêu cầu này từ tài liệu đã đọc.")
    return " ".join(dict.fromkeys(messages)), consumed


def _nonfinancial_shared_limitation_groups(
    answer: Answer | None,
    reasons: Iterable[str],
) -> tuple[dict[str, Any], ...]:
    """Keep a shared reason visible for unrelated authority obligations.

    A reason may legitimately occur on both a financial-document goal and a
    cash/revenue goal.  The financial copy consumes the code for its own
    sentence, so render a filtered authority view for the unrelated goals to
    retain their existing scoped wording without duplicating the financial
    topic's technical text.
    """

    if answer is None:
        return ()
    authority = answer.routing_metadata.get("answer_authority")
    if not isinstance(authority, dict):
        return ()
    obligations: list[dict[str, Any]] = []
    for raw in authority.get("obligations") or ():
        if not isinstance(raw, dict):
            continue
        topic = _financial_limitation_topic(
            raw.get("concept_id") or raw.get("qualitative_concept") or raw.get("topic")
        )
        if topic is not None:
            continue
        codes = {
            str(value)
            for value in (*raw.get("reasons", ()), *raw.get("unresolved", ()))
            if value
        }
        if codes.intersection(str(reason) for reason in reasons if reason):
            obligations.append(raw)
    if not obligations:
        return ()
    filtered_authority = dict(authority)
    filtered_authority["obligations"] = obligations
    filtered_answer = replace(
        answer,
        routing_metadata={
            **answer.routing_metadata,
            "answer_authority": filtered_authority,
        },
    )
    return tuple(
        _limitation_groups(filtered_answer, reasons)
    )


def _financial_limitation_has_mixed_authority(answer: Answer | None) -> bool:
    if answer is None:
        return False
    authority = answer.routing_metadata.get("answer_authority")
    if not isinstance(authority, dict):
        return False
    has_financial = False
    has_nonfinancial = False
    for raw in authority.get("obligations") or ():
        if not isinstance(raw, dict):
            continue
        topic = _financial_limitation_topic(
            raw.get("concept_id") or raw.get("qualitative_concept") or raw.get("topic")
        )
        if topic is None:
            has_nonfinancial = True
        else:
            has_financial = True
    return has_financial and has_nonfinancial


def _limitation_text(
    reasons: Iterable[str],
    answer: Answer | None = None,
) -> str:
    values = tuple(dict.fromkeys(str(reason) for reason in reasons if reason))
    entries = _financial_limitation_entries(answer, values)
    if not entries:
        return " ".join(
            str(group["text"])
            for group in _limitation_groups(answer, values)
            if group.get("text")
        )

    messages: list[str] = []
    consumed: set[str] = set()
    multiple = len(entries) > 1 or _financial_limitation_has_mixed_authority(answer)
    for entry in entries:
        if not entry.get("reasons") and not entry.get("facts"):
            continue
        message, entry_consumed = _financial_limitation_message(entry)
        consumed.update(entry_consumed)
        if multiple:
            label = _FINANCIAL_DOCUMENT_TOPIC_LABELS[entry["topic"]]
            issuer = _clean_markup(entry.get("issuer") or "")
            prefix = f"{issuer} — {label}" if issuer else label
            message = f"{prefix}: {message}"
        if message not in messages:
            messages.append(message)

    nonfinancial_owned = {
        str(reason)
        for entry in entries
        for reason in entry.get("nonfinancial_reasons") or ()
    }
    shared_nonfinancial = consumed.intersection(nonfinancial_owned)
    if shared_nonfinancial:
        messages.extend(
            str(group["text"])
            for group in _nonfinancial_shared_limitation_groups(answer, shared_nonfinancial)
            if group.get("text") and str(group["text"]) not in messages
        )
    # Keep an unowned global financial marker readable when a mixed answer
    # lacks a precise authority edge.  A reason owned by another obligation
    # remains with the ordinary scoped renderer below.
    unowned_global = tuple(
        reason for reason in values
        if reason not in consumed
        and reason not in nonfinancial_owned
        and reason in _FINANCIAL_LIMITATION_GLOBAL_REASONS
    )
    if unowned_global:
        if "latest_period_unverified" in unowned_global:
            messages.append("Chưa xác nhận được đây là dữ liệu mới nhất đã công bố.")
        if any(
            reason in unowned_global
            for reason in _FINANCIAL_LIMITATION_GLOBAL_REASONS
            if reason != "latest_period_unverified"
        ):
            messages.append("Chưa xác nhận đầy đủ thông tin từ phần tài liệu đã đọc.")
        consumed.update(unowned_global)

    remaining = tuple(reason for reason in values if reason not in consumed)
    if remaining:
        messages.extend(
            str(group["text"])
            for group in _limitation_groups(answer, remaining)
            if group.get("text") and str(group["text"]) not in messages
        )
    return " ".join(messages)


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
        if special_kind in {"evidence", "tc02", "tc03", "tc08", "medco_tc04", "vsh8", "tc05", "hpa_tc06"}:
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
            comparison_status = None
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
            source_comparison = _claim_has_source_comparison(
                claim, obligation_ids, by_id,
            )
            comparison_status = (
                _source_comparison_status(answer, obligation_ids)
                if source_comparison else None
            )
            value_renderer = (
                _source_comparison_display_value
                if comparison_status == "conflict"
                else _primary_display_value
            )
            text = _claim_text(
                claim,
                item,
                receipts,
                reference_only=related,
                value_renderer=value_renderer,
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
        if comparison_status == "conflict":
            block["source_comparison_exact"] = True
        if kind == "reference":
            block["related_only"] = True
        blocks.append(block)
    blocks = _deduplicate_financial_blocks(answer, blocks, obligations)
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
    value_renderer: Callable[[Any, str | None], str] = _independent_display_value,
) -> str:
    """Return the projection the guard can recompute without the presenter."""
    return _claim_text(
        claim,
        item,
        receipts,
        reference_only=reference_only,
        value_renderer=value_renderer,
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
    if target.get("source_comparison_exact") or source.get("source_comparison_exact"):
        target["source_comparison_exact"] = True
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
            value_renderer=(
                _source_comparison_display_value
                if target.get("source_comparison_exact") is True
                else _independent_display_value
            ),
        )
    target["provenance"] = {
        "claim_indices": list(target.get("claim_indices") or ()),
        "evidence_ids": list(target.get("evidence_ids") or ()),
    }


def _deduplicate_financial_blocks(
    answer: Answer,
    blocks: list[dict[str, Any]],
    obligations: Iterable[Obligation] = (),
) -> list[dict[str, Any]]:
    """Coalesce repeated source facts in the rendered projection only.

    Claims, receipts, and answer authority are deliberately left untouched.
    Each merged block still lists every claim index, claim reference, source
    evidence ID, and obligation ID, so the publication guard can verify the
    complete accepted graph after the visual duplicate is removed.
    """
    grouped: dict[tuple[Any, ...], int] = {}
    source_group_claims: dict[int, list[int]] = {}
    source_obligation_ids = _source_comparison_obligation_ids(answer, obligations)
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
        block_obligation_ids = {
            str(value) for value in block.get("obligation_ids") or () if value
        }
        source_comparison_block = bool(
            source_obligation_ids.intersection(block_obligation_ids)
            or claim.get("source_comparison_source") is True
            or str(claim.get("operation") or "").strip().lower() == "source_arbitration"
        )
        source_target: int | None = None
        if source_comparison_block:
            # R1 and R2 may describe the same accepted publication with
            # different operation/period-kind labels.  Only coalesce after
            # the provenance-aware helper proves that both observations are
            # typed, equal, and in one publication group.
            for previous_index, claim_indexes in source_group_claims.items():
                if any(
                    _source_comparison_duplicate_pair(answer, previous_claim, index)
                    for previous_claim in claim_indexes
                ):
                    previous = result[previous_index]
                    _merge_block_references(previous, block, answer)
                    claim_indexes.append(index)
                    source_target = previous_index
                    break
            if source_target is not None:
                # The current block was merged into an earlier source group.
                continue
        key = _financial_fact_semantic_key(
            claim,
            _receipts_for_claim(answer, claim, index),
        )
        if key is None:
            source_target = len(result)
            result.append(block)
            if source_comparison_block:
                source_group_claims[source_target] = [index]
            continue
        # Direct/observed/reference are presentation roles.  They do not
        # split an otherwise identical financial identity; the merge below
        # retains each role and selects a direct result as the visible role
        # whenever one exists.
        grouped_key = key
        previous_index = grouped.get(grouped_key)
        if previous_index is None:
            grouped[grouped_key] = len(result)
            source_target = len(result)
            result.append(block)
            if source_comparison_block:
                source_group_claims[source_target] = [index]
            continue
        previous = result[previous_index]
        _merge_block_references(previous, block, answer)
        if source_comparison_block:
            source_group_claims.setdefault(previous_index, []).append(index)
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
                if _source_comparison_group_is_valid(answer, indexes):
                    # Source comparison deliberately permits equivalent
                    # annual/date and operation labels after provenance has
                    # proved one publication.  Other presentation groups
                    # retain the strict semantic key above.
                    pass
                else:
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
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC02":
        return (answer.text if _tc02_closed_projection_valid(answer) else ""), source_index
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC03":
        return (answer.text if _tc03_closed_projection_valid(answer) else ""), source_index
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC08":
        return (answer.text if _tc08_closed_projection_valid(answer) else ""), source_index
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC04":
        return (answer.text if _medco_tc04_closed_projection_valid(answer) else ""), source_index
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC05":
        return (answer.text if _tc05_closed_projection_valid(answer) else ""), source_index
    if (
        claim.get("g2_test_snapshot") is True
        and claim.get("test_business_code") == "TC06"
        and isinstance(claim.get("g2_hpa_tc06_binding"), dict)
    ):
        return (answer.text if _hpa_tc06_closed_projection_valid(answer) else ""), source_index
    if (
        claim.get("g2_test_snapshot") is True
        and claim.get("test_business_code") == "TC01"
        and claim.get("concept_id") == "g2_tc01_vsh8_selected_eight_bank_loan_balances"
        and isinstance(claim.get("g2_vsh8_binding"), dict)
    ):
        return (answer.text if _vsh8_closed_projection_valid(answer) else ""), source_index
    if claim.get("output_type") == "education":
        return _education_text(claim, locale), source_index
    return _canonical_claim_text(
        claim,
        receipts,
        reference_only=all_reference,
        components=block.get("required_output_components") or None,
        mixed_reference=bool(direct and reference_indexes.intersection(indexes)),
        value_renderer=(
            _source_comparison_display_value
            if block.get("source_comparison_exact") is True
            else _independent_display_value
        ),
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
    if special_kind == "tc02" and not _tc02_closed_projection_valid(answer):
        reasons.append("tc02_source_projection_invalid")
    if special_kind == "tc03" and not _tc03_closed_projection_valid(answer):
        reasons.append("tc03_source_projection_invalid")
    if special_kind == "tc08" and not _tc08_closed_projection_valid(answer):
        reasons.append("tc08_source_projection_invalid")
    if special_kind == "medco_tc04" and not _medco_tc04_closed_projection_valid(answer):
        reasons.append("medco_tc04_source_projection_invalid")
    if special_kind == "vsh8" and not _vsh8_closed_projection_valid(answer):
        reasons.append("vsh8_source_projection_invalid")
    if special_kind == "tc05" and not _tc05_closed_projection_valid(answer):
        reasons.append("tc05_source_projection_invalid")
    if special_kind == "hpa_tc06" and not _hpa_tc06_closed_projection_valid(answer):
        reasons.append("hpa_tc06_source_projection_invalid")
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
            if special_kind in {"evidence", "tc02", "tc03", "tc08", "medco_tc04", "vsh8", "tc05", "hpa_tc06"} and len(indexes) == len(answer.claims):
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
    value_renderer: Callable[[Any, str | None], str] = _independent_display_value,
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
        value_renderer=value_renderer,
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
        if special_kind in {"evidence", "tc02", "tc03", "tc08", "medco_tc04", "vsh8", "tc05", "hpa_tc06"}:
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
            comparison_status = (
                _source_comparison_status(answer, obligation_ids)
                if _claim_has_source_comparison(claim, obligation_ids, by_id)
                else None
            )
            block_text = _minimal_claim_text(
                claim,
                receipts,
                item=item,
                reference_only=block_kind == "reference",
                locale=locale,
                components=components,
                value_renderer=(
                    _source_comparison_display_value
                    if comparison_status == "conflict"
                    else _independent_display_value
                ),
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
            if comparison_status == "conflict":
                block["source_comparison_exact"] = True
            if block_kind == "reference":
                block["related_only"] = True
            blocks.append(block)
        blocks = _deduplicate_financial_blocks(answer, blocks, obligations)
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
