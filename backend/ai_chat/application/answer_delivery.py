"""Independent post-compose acceptance for the user-visible answer.

The source validator and final authority decide whether claims are valid.  A
composer can still omit a requested component, however, so publication needs
one small check over the composed answer.  This module deliberately does not
call the renderer or reconstruct its canonical text; it inspects the output
text, accepted claims, and verified evidence directly.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
from typing import Any, Iterable

from ai_chat.domain.contracts import Answer, EvidenceReceipt, Obligation, OutputRequirement


_CALCULATION_OPERATIONS = frozenset({
    "difference", "percentage_change", "ratio", "sum", "aggregation",
    "period_comparison", "comparison",
})
_FORMULA_MARKERS = (
    "cong thuc", "formula", "cach tinh", "calculation", "phep tinh",
)
_ARITHMETIC_MARKERS = ("+", "-", "*", "/", "×", "÷", "−", "–")
_NUMERIC_CLAIM_TYPES = frozenset({"derived", "calculated", "source", "observed", "direct"})
_METRIC_TEXT_MARKERS = {
    "net_revenue": ("doanh thu thuan", "net revenue", "doanh thu"),
    "gross_revenue": ("doanh thu ban hang", "gross revenue"),
    "net_income_after_tax": ("loi nhuan sau thue", "net income", "profit after tax"),
    "gross_profit": ("loi nhuan gop", "gross profit"),
    "total_assets": ("tong tai san", "total assets"),
    "gross_margin": ("bien loi nhuan gop", "gross margin"),
}


def _fold(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    value = unicodedata.normalize("NFD", translated).casefold()
    value = "".join(character for character in value if unicodedata.category(character) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


_NUMBER_TOKEN_RE = re.compile(r"(?<![\w])[-−]?\d(?:[\d.,]*\d)?")
_ARITHMETIC_TOKEN_RE = re.compile(r"[+*/×÷−–-]")


def _decimal_candidates(value: object) -> tuple[Decimal, ...]:
    """Parse raw or localized number text without concatenating all answer digits."""
    raw = str(value or "").strip().replace("−", "-").replace(" ", "")
    if not raw or raw in {"-", "—"}:
        return ()
    sign = -1 if raw.startswith("-") else 1
    raw = raw.removeprefix("-").removeprefix("+")
    if not re.fullmatch(r"\d[\d.,]*", raw):
        try:
            return (Decimal(str(value)),)
        except (InvalidOperation, ValueError):
            return ()
    candidates: list[Decimal] = []
    separators = [index for index, char in enumerate(raw) if char in ".,"]
    if not separators:
        try:
            return (Decimal(sign) * Decimal(raw),)
        except InvalidOperation:
            return ()
    if "." in raw and "," in raw:
        decimal_index = max(index for index, char in enumerate(raw) if char in ".,")
        integer = re.sub(r"[.,]", "", raw[:decimal_index])
        fraction = re.sub(r"[.,]", "", raw[decimal_index + 1:])
        candidates.append(Decimal(sign) * Decimal(f"{integer}.{fraction}"))
    else:
        separator = "." if "." in raw else ","
        pieces = raw.split(separator)
        # Treat a three-digit suffix as a possible thousands grouping and as
        # a decimal.  Keeping both candidates handles 248.70 and 248.696.847
        # without relying on the renderer's locale implementation.
        try:
            candidates.append(Decimal(sign) * Decimal("".join(pieces)))
        except InvalidOperation:
            pass
        if len(pieces) == 2 and pieces[0] and pieces[1]:
            try:
                candidates.append(Decimal(sign) * Decimal(f"{pieces[0]}.{pieces[1]}"))
            except InvalidOperation:
                pass
    return tuple(dict.fromkeys(candidates))


def _display_scales(text: str, end: int) -> tuple[Decimal, ...]:
    suffix = _fold(str(text or "")[end:end + 18])
    scales: list[Decimal] = [Decimal(1)]
    if re.match(r"\s*(?:ty|billion|bn)\b", suffix):
        scales.append(Decimal("1e9"))
    if re.match(r"\s*(?:trieu|million|mn)\b", suffix):
        scales.append(Decimal("1e6"))
    if re.match(r"\s*(?:nghin|thousand|k)\b", suffix):
        scales.append(Decimal("1e3"))
    return tuple(scales)


def _unit_context_matches(text: str, start: int, end: int, unit: str | None) -> bool:
    """Require a compatible nearby unit when the accepted claim has one."""
    if not unit:
        return True
    raw_unit = str(unit).strip().casefold()
    normalized = _fold(unit) or raw_unit
    # Include a small amount of text on both sides: ``%`` and currency labels
    # are commonly placed after the number, while a unit label can precede it
    # in a table-style answer.
    raw_context = str(text or "")[max(0, start - 24):end + 32]
    context = _fold(raw_context)
    if normalized in {"%", "percent", "percentage"}:
        return "%" in str(text or "")[max(0, start - 18):end + 24] or any(
            marker in context for marker in ("percent", "percentage", "phan tram")
        )
    if normalized in {"percentage point", "percentage points", "pp", "diem phan tram", "diem %"}:
        return any(marker in context for marker in ("pp", "percentage point", "diem phan tram", "diem %"))
    # A scale token alone is insufficient: ``38 tỷ USD`` must not satisfy a
    # VND claim just because both displays use ``tỷ``.  Keep the scale-aware
    # numeric matching above, but require a nearby compatible currency for
    # recognized currency units.
    expected_currency: tuple[str, ...] = ()
    if "vnd" in normalized or "dong" in normalized:
        expected_currency = ("vnd", "dong")
    elif "usd" in normalized:
        expected_currency = ("usd",)
    elif "eur" in normalized:
        expected_currency = ("eur",)
    if expected_currency:
        return any(marker in context for marker in expected_currency)
    # Unknown units remain compatible with legacy text; the source validator
    # owns the closed unit vocabulary and this gate must not invent one.
    return True


def _number_visible(value: object, text: str, unit: str | None = None) -> bool:
    """Check a value using independent numeric tokens and display rounding."""
    targets = _decimal_candidates(value)
    if not targets:
        return False
    raw_text = str(text or "")
    for match in _NUMBER_TOKEN_RE.finditer(raw_text):
        if not _unit_context_matches(raw_text, match.start(), match.end(), unit):
            continue
        observed_values = _decimal_candidates(match.group(0))
        if not observed_values:
            continue
        scales = _display_scales(raw_text, match.end())
        for observed in observed_values:
            for scale in scales:
                for target in targets:
                    with localcontext() as context:
                        context.prec = max(40, len(str(target).replace(".", "")) + 12)
                        scaled = target / scale
                        if observed == scaled:
                            return True
                        # Displayers commonly round to two decimal places;
                        # accept exactly that rounded value without accepting
                        # arbitrary prefixes or concatenated answer digits.
                        fraction = str(match.group(0)).replace("−", "-").lstrip("+-").split(".")
                        if "," in match.group(0):
                            fraction = str(match.group(0)).replace("−", "-").lstrip("+-").split(",")
                        places = len(fraction[-1]) if len(fraction) == 2 else 0
                        # A scaled display such as ``99 tỷ`` is often rounded
                        # to an integer even when the source amount is
                        # 98.970808366 billion.  Permit that one extra case
                        # only when the explicit scale is present; an
                        # unscaled integer must still match exactly.
                        if (0 < places <= 2) or (places == 0 and scale != Decimal(1)):
                            quantized = scaled.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
                            if observed == quantized:
                                return True
    return False


def _raw_values(value: object) -> tuple[Any, ...]:
    if isinstance(value, dict):
        return tuple(value.values())
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return (value,) if value not in (None, "") else ()


def _claim_owners(claim: dict[str, Any]) -> tuple[str, ...]:
    values: list[str] = []
    for key in ("obligation_ids", "obligation_id", "goal_ids", "goal_id"):
        raw = claim.get(key)
        if isinstance(raw, dict):
            raw = raw.keys()
        if isinstance(raw, (list, tuple, set)):
            values.extend(str(value) for value in raw if value)
        elif raw:
            values.append(str(raw))
    return tuple(dict.fromkeys(values))


def _claim_is_derived(claim: dict[str, Any]) -> bool:
    claim_type = str(claim.get("claim_type") or "").casefold()
    operands = claim.get("operands")
    return bool(
        claim.get("formula")
        and isinstance(operands, (dict, list, tuple))
        and len(operands) >= 2
    ) or claim_type in {"derived", "calculated"} or bool(claim.get("operation") in _CALCULATION_OPERATIONS and operands)


def _claim_evidence_ids(claim: dict[str, Any]) -> tuple[str, ...]:
    values = claim.get("evidence_ids") or claim.get("source_evidence_ids") or ()
    if isinstance(values, str):
        values = (values,)
    return tuple(dict.fromkeys(str(value) for value in values if value))


def _claim_source_ready(claim: dict[str, Any], evidence: dict[str, EvidenceReceipt]) -> bool:
    """Require every provenance id on a claim to have a matching receipt."""
    evidence_ids = _claim_evidence_ids(claim)
    return bool(evidence_ids) and all(evidence_id in evidence for evidence_id in evidence_ids)


def _is_reference_claim(answer: Answer, index: int, claim: dict[str, Any]) -> bool:
    if claim.get("reference_only") is True or claim.get("related_only") is True:
        return True
    authority = answer.routing_metadata.get("answer_authority")
    if isinstance(authority, dict):
        raw = authority.get("reference_claim_indices") or ()
        try:
            if index in {int(value) for value in raw}:
                return True
        except (TypeError, ValueError):
            pass
    return False


def _claims_for_goal(
    answer: Answer,
    goal_id: str,
    obligations: dict[str, Obligation],
) -> tuple[tuple[int, dict[str, Any]], ...]:
    candidates: list[tuple[int, dict[str, Any]]] = []
    for index, claim in enumerate(answer.claims):
        owners = _claim_owners(claim)
        if owners:
            if goal_id not in owners:
                continue
        else:
            # Legacy adapters may omit an owner.  Assign an unowned claim only
            # when there is one possible direct goal; never let it discharge a
            # different goal in a mixed request.
            if len(obligations) != 1:
                continue
        candidates.append((index, claim))
    return tuple(candidates)


def _claim_numeric(claim: dict[str, Any]) -> bool:
    claim_type = str(claim.get("claim_type") or "").casefold()
    return bool(
        claim.get("value") is not None
        or any(claim.get(field) is not None for field in ("value_scaled", "amount", "numeric_value", "result", "contribution"))
        or claim_type in _NUMERIC_CLAIM_TYPES
    )


def _g2_reported_balance_visible(
    claim: dict[str, Any], text: str, receipts: tuple[EvidenceReceipt, ...] = (),
) -> bool:
    """Independently require a G2 balance's own amount and scope in one row."""
    if claim.get("test_business_code") == "CN04":
        from ai_chat.infrastructure.cn04_chat_adapter import verify_cn04_bound_claim

        if not verify_cn04_bound_claim(claim, receipts):
            return False
        amounts = claim.get("amounts")
        if not isinstance(amounts, (list, tuple)) or len(amounts) != 1 or not isinstance(amounts[0], dict):
            return False
        amount = amounts[0]
        raw_value = str(amount.get("raw_value") or "").strip()
        basis = str(amount.get("measurement_basis") or claim.get("measurement_basis") or "").strip()
        reporter = str(claim.get("reporting_entity_name") or "").strip()
        maturity = claim.get("maturity_bucket")
        tenor = "ngan han" if maturity == "current" else "dai han" if maturity == "non_current" else ""
        try:
            day_label = date.fromisoformat(str(claim.get("source_observed_as_of") or "")).strftime("%d/%m/%Y")
        except ValueError:
            return False
        if not raw_value or not basis or not reporter or not tenor:
            return False
        for line in (line for line in str(text or "").splitlines() if line.strip()):
            folded_line = _fold(line)
            if (
                "msn" in folded_line
                and _fold(reporter) in folded_line
                and "bctc hop nhat" in folded_line
                and "khoan muc" in folded_line
                and _fold(basis) in folded_line
                and "so du cuoi ky" in folded_line
                and tenor in folded_line
                and day_label in line
                and "doi tac cu the khong duoc neu" in folded_line
                and "khong xac nhan dong tien thuc te" in folded_line
                and "khong phai danh sach day du" in folded_line
                and _number_visible(raw_value, line, "triệu VND")
                and re.search(r"(?:^|\W)(?:usd|eur|dollars?|euros?)(?:$|\W)|\$|€", folded_line) is None
                and not ("ngan han" in folded_line and "dai han" in folded_line)
            ):
                return True
        return False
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
        or claim.get("source_time_basis") != "point_observation"
    ):
        return False
    scope = str(claim.get("reporting_scope") or "").casefold()
    if scope not in {"separate", "consolidated"} or str(claim.get("scope") or "").casefold() != scope:
        return False
    temporal = claim.get("temporal")
    if not isinstance(temporal, dict) or (
        temporal.get("validity_status") != "point_observation"
        or temporal.get("known_at") is not None
        or temporal.get("publication_at") is not None
        or temporal.get("valid_from") is not None
        or temporal.get("valid_to") is not None
        or temporal.get("observed_as_of_precision") != "day"
    ):
        return False
    source_day = str(claim.get("source_observed_as_of") or "")
    if source_day != str(temporal.get("observed_as_of") or ""):
        return False
    try:
        day_text = date.fromisoformat(source_day).strftime("%d/%m/%Y")
    except ValueError:
        return False
    amounts = claim.get("amounts")
    if not isinstance(amounts, (list, tuple)) or len(amounts) != 1 or not isinstance(amounts[0], dict):
        return False
    amount = amounts[0]
    raw_value = str(amount.get("raw_value") or "").strip()
    unit = str(amount.get("unit") or "").strip()
    basis = str(claim.get("measurement_basis") or "").strip()
    qualifiers = claim.get("qualifiers")
    counterparty = str(claim.get("counterparty_name") or "").strip()
    ticker = str(claim.get("ticker") or "").strip().upper()
    if not isinstance(qualifiers, dict) or (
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
        return False
    from ai_chat.application.financial_arithmetic import unit_spec

    unit_details = unit_spec(unit)
    try:
        multiplier = Decimal(str(amount.get("unit_multiplier")))
    except (InvalidOperation, ValueError):
        return False
    if not unit_details or unit_details[0] != "VND" or unit_details[1] != multiplier:
        return False
    unit_labels = {
        Decimal("1"): "VND",
        Decimal("1000"): "nghìn VND",
        Decimal("1000000"): "triệu VND",
        Decimal("1000000000"): "tỷ VND",
    }
    unit_label = unit_labels.get(multiplier)
    if not unit_label:
        return False
    try:
        source_value = Decimal(str(amount.get("value")))
    except (InvalidOperation, ValueError):
        return False
    if not source_value.is_finite() or source_value < 0:
        return False
    maturity = str(qualifiers.get("maturity_bucket") or "").casefold()
    if code == "TC01" and maturity not in {"current", "non_current"}:
        return False
    if maturity and maturity not in {"current", "non_current"}:
        return False
    required_terms = [
        ticker,
        counterparty,
        "BCTC riêng" if scope == "separate" else "BCTC hợp nhất",
        "số dư",
        "được báo cáo",
        f"ngày {day_text}",
    ]
    if code == "TC01":
        required_terms.append("cho vay")
        required_terms.append("ngắn hạn" if maturity == "current" else "dài hạn")
        nature_raw = str(qualifiers.get("loan_nature_raw") or "").casefold()
        if "unsecured" in nature_raw and "unsecured" in basis.casefold():
            required_terms.append("không có bảo đảm")
    elif code == "CN03":
        required_terms.extend(("ứng trước", "ngắn hạn"))
    else:
        required_terms.append("phải thu thương mại")
        if maturity:
            required_terms.append("ngắn hạn" if maturity == "current" else "dài hạn")
    return any(
        all(_fold(term) in _fold(line) for term in required_terms)
        and _number_visible(raw_value, line, unit_label)
        and _number_visible(source_value * multiplier, line, "VND")
        and _fold(unit_label) in _fold(line)
        and re.search(r"(?:^|\W)(?:usd|eur|dollars?|euros?)(?:$|\W)|\$|€", _fold(line)) is None
        for line in str(text or "").splitlines()
        if line.strip()
    )


def _g2_charter_representative_visible(claim: dict[str, Any], text: str) -> bool:
    """Require the charter role and person to be visible with its source proof."""
    role = str(claim.get("role") or "").strip()
    person = str(claim.get("object_name") or "").strip()
    evidence_ids = {str(value) for value in claim.get("evidence_ids", ()) if value}
    if (
        claim.get("g2_test_snapshot") is not True
        or claim.get("test_business_code") != "QT04"
        or not re.fullmatch(r"[0-9a-f]{64}", str(claim.get("test_manifest_sha256") or "").lower())
        or claim.get("ui_partition_ticker") != "HPG"
        or claim.get("native_source_ticker") is not None
        or claim.get("predicate") != "HAS_LEGAL_REPRESENTATIVE"
        or role != "người đại diện theo pháp luật"
        or not person
        or not claim.get("canonical_source_subject_id")
        or not claim.get("canonical_source_subject_name")
        or claim.get("period") is not None
        or claim.get("source_observed_as_of") is not None
        or claim.get("source_known_as_of") is not None
        or claim.get("publication_at") is not None
        or claim.get("valid_from") is not None
        or claim.get("valid_to") is not None
        or claim.get("validity_status") != "unknown"
        or not evidence_ids
    ):
        return False
    for key in (
        "representation_scope_evidence_ids",
        "role_evidence_ids",
        "source_charter_date_evidence_ids",
        "source_charter_title_evidence_ids",
    ):
        refs = claim.get(key)
        if not isinstance(refs, (list, tuple)) or not refs or not {str(value) for value in refs}.issubset(evidence_ids):
            return False
    folded = _fold(text)
    return all(
        _fold(value) in folded
        for value in (
            "HPG", person, role,
            "không xác định ngày bổ nhiệm",
            "thời hạn giữ chức vụ",
        )
    )


def _g2_transaction_result_visible(claim: dict[str, Any], text: str) -> bool:
    """Require the selected TC10 participant, amount, unit and event day on one line."""
    event_day = str(claim.get("event_date") or "")
    evidence_ids = {str(value) for value in claim.get("evidence_ids", ()) if value}
    if (
        claim.get("g2_test_snapshot") is not True
        or claim.get("test_business_code") != "TC10"
        or claim.get("concept_id") != "g2_source_disclosed_transaction"
        or claim.get("record_type") != "transaction"
        or claim.get("transaction_type") != "grant_or_other_funding"
        or claim.get("ui_partition_ticker") != "HPG"
        or claim.get("native_source_ticker") is not None
        or claim.get("source_time_basis") != "source_observed_event_date"
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", event_day)
        or claim.get("observed_as_of") != event_day
        or claim.get("as_of") is not None
        or claim.get("period") is not None
        or claim.get("source_known_as_of") is not None
        or claim.get("publication_at") is not None
        or claim.get("source_authority_status") != "NOT_VERIFIED"
        or claim.get("factual_authority_verified") is not False
        or claim.get("complete_source_coverage") is not False
        or claim.get("coverage_status") != "partial"
        or not evidence_ids
    ):
        return False
    participants = claim.get("participants")
    if not isinstance(participants, (list, tuple)) or len(participants) != 2:
        return False
    providers = [item for item in participants if isinstance(item, dict) and item.get("role") == "funding_provider"]
    recipients = [item for item in participants if isinstance(item, dict) and item.get("role") == "recipient"]
    if len(providers) != 1 or len(recipients) != 1:
        return False
    provider = str(providers[0].get("name") or "").strip()
    recipient = str(recipients[0].get("name") or "").strip()
    if not provider or not recipient or recipient != str(claim.get("object_name") or "").strip():
        return False
    for participant in (providers[0], recipients[0]):
        role_ids = participant.get("role_evidence_ids")
        if not isinstance(role_ids, (list, tuple)) or not role_ids or not {str(value) for value in role_ids}.issubset(evidence_ids):
            return False
    amounts = claim.get("amounts")
    if not isinstance(amounts, (list, tuple)) or len(amounts) != 1 or not isinstance(amounts[0], dict):
        return False
    amount = amounts[0]
    amount_ids = amount.get("evidence_ids")
    try:
        amount_value = Decimal(str(amount.get("value")))
        amount_raw_value = Decimal(str(amount.get("raw_value")))
        amount_multiplier = Decimal(str(amount.get("unit_multiplier")))
    except (InvalidOperation, ValueError):
        return False
    from ai_chat.application.financial_arithmetic import unit_spec

    unit_details = unit_spec(str(amount.get("unit") or ""))
    if (
        not isinstance(amount_ids, (list, tuple))
        or not amount_ids
        or not {str(value) for value in amount_ids}.issubset(evidence_ids)
        or amount.get("raw_status") != "reported_amount"
        or amount.get("value_status") != "reported_amount"
        or amount.get("currency") != "VND"
        or amount.get("value_semantics") != "source_unit"
        or amount.get("unit") != "tỷ đồng"
        or amount.get("value") is None
        or not amount.get("raw_value")
        or not unit_details
        or unit_details[0] != "VND"
        or unit_details[1] != amount_multiplier
        or amount_value != amount_raw_value
    ):
        return False
    try:
        day_text = date.fromisoformat(event_day).strftime("%d/%m/%Y")
    except ValueError:
        return False
    required = ("HPG", provider, recipient, f"ngày {day_text}", "đã chuyển", "phân bổ pháp lý")
    return any(
        all(_fold(value) in _fold(line) for value in required)
        and _fold("tỷ đồng") in _fold(line)
        and re.search(r"(?:^|\W)(?:usd|eur|dollars?|euros?)(?:$|\W)|\$|€", _fold(line)) is None
        and _number_visible(amount.get("raw_value"), line, "tỷ đồng")
        for line in str(text or "").splitlines()
        if line.strip()
    )


_FACT_LABEL_KEYS = (
    "industry",
    "asset_or_project",
    "lender",
    "borrower",
    "label",
    "subject",
    "name",
    "member_name",
)
_FACT_AMOUNT_KEYS = ("amount", "value", "value_scaled", "numeric_value", "result", "contribution")
_FACT_PERCENTAGE_KEYS = ("percentage", "percent", "ratio", "rate")


def _fact_numeric_field(fact: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = fact.get(key)
        if value is not None and value != "":
            return value
    return None


def _fact_label(fact: dict[str, Any]) -> str:
    for key in _FACT_LABEL_KEYS:
        value = str(fact.get(key) or "").strip()
        if value:
            return value
    return ""


def _fact_row_visible(fact: dict[str, Any], line: str) -> bool:
    """Check one rendered fact row, keeping labels and values co-located."""

    label = _fact_label(fact)
    folded_line = _fold(line)
    if len(_fold(label)) < 3 or _fold(label) not in folded_line:
        return False

    amount = _fact_numeric_field(fact, _FACT_AMOUNT_KEYS)
    amount_unit = str(fact.get("amount_unit") or fact.get("unit") or "").strip()
    if amount is not None:
        # A typed amount without a source/display unit cannot discharge a
        # numeric result requirement.  The value and compatible unit must be
        # visible on the same rendered row as its fact label.
        if not amount_unit or not _number_visible(amount, line, amount_unit):
            return False

    percentage = _fact_numeric_field(fact, _FACT_PERCENTAGE_KEYS)
    percentage_unit = str(fact.get("percentage_unit") or "").strip()
    if percentage is not None:
        if percentage_unit not in {"%", "percent", "percentage"}:
            return False
        if not _number_visible(percentage, line, "%"):
            return False

    return amount is not None or percentage is not None or bool(label)


def _fact_claim_visible(claim: dict[str, Any], text: str, item: Obligation) -> bool:
    """Accept a composed table/list when every typed fact row is shown.

    This deliberately does not search the whole answer for an arbitrary
    number.  Each fact's own label, amount/unit, and present percentage
    must occur on one rendered line, so a value copied from another row or a
    source quote cannot satisfy delivery by accident.
    """

    facts = claim.get("facts")
    if not isinstance(facts, (list, tuple)) or not facts:
        return False
    rows = tuple(line for line in str(text or "").splitlines() if line.strip())
    if not rows:
        return False
    typed_facts = tuple(fact for fact in facts if isinstance(fact, dict))
    if not typed_facts:
        return False
    # Every accepted typed fact must have its own rendered row.  If a source
    # fact lacks a field (for example VCB's amount-only table lacks a
    # percentage), the source/semantic validator owns that limitation; this
    # gate checks only fields that actually exist on the accepted fact.
    return all(
        any(_fact_row_visible(fact, line) for line in rows)
        for fact in typed_facts
    )


def _g2_ts05_policy_text_visible(
    claim: dict[str, Any], text: str, receipts: tuple[EvidenceReceipt, ...],
) -> bool:
    """Require the approved policy context and all bounded exclusions."""
    from ai_chat.application.answer_validation import _g2_ts05_policy_assertion_binding
    from ai_chat.infrastructure.ts05_policy_chat_contract import ts05_runtime_policy_rule_details

    details = ts05_runtime_policy_rule_details(claim.get("g2_ts05_policy_rule_binding"))
    if details is None or not _g2_ts05_policy_assertion_binding(claim, receipts):
        return False
    folded = _fold(text)
    try:
        document_day = date.fromisoformat(details["document_date_context"])
        approval_day = date.fromisoformat(details["board_policy_approval_date_context"])
    except ValueError:
        return False
    required_context = (
        details["document_number"],
        f"{document_day:%d/%m/%Y}",
        f"{approval_day:%d/%m/%Y}",
        details["subject_name"],
        details["object_name_vi"],
        "chinh sach dau tu duoc hoi dong quan tri thong qua",
        "nha dau tu",
    )
    required_exclusions = (
        "tai lieu khong chung minh",
        "da gop hoac chi tien",
        "duoc cap giay phep",
        "du an da trien khai",
        "nha dau tu duy nhat",
        "hieu luc lien tuc",
        "hien nay",
    )
    return bool(
        all(_fold(value) in folded for value in required_context if value)
        and all(value in folded for value in required_exclusions)
        and "nguon du lieu" in folded
    )


def _claim_visible(
    claim: dict[str, Any], text: str, item: Obligation,
    receipts: tuple[EvidenceReceipt, ...] = (),
) -> bool:
    if not str(text or "").strip():
        return False
    folded_text = _fold(text)
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC02":
        try:
            from ai_chat.infrastructure.tc02_bank_branch_chat_adapter import (
                _load_registered_packet,
                validate_chat_claim_and_receipts,
                validate_normalized_obligation,
            )

            rule, packet = _load_registered_packet()
            return bool(
                validate_normalized_obligation(
                    item,
                    text=str(item.query_text),
                    ticker=None,
                ) is not None
                and validate_chat_claim_and_receipts(
                    claim, receipts, rule=rule, packet=packet,
                )
                and text == str(packet.answer.get("text") or "")
            )
        except Exception:
            return False
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC03":
        try:
            from ai_chat.infrastructure.tc03_debt_holding_chat_adapter import (
                _load_registered_profile,
                validate_chat_claim_and_receipts,
                validate_normalized_obligation,
            )

            rule, profile = _load_registered_profile()
            return bool(
                validate_normalized_obligation(
                    item, text=str(item.query_text), ticker=None,
                ) is not None
                and validate_chat_claim_and_receipts(
                    claim, receipts, rule=rule, profile=profile,
                    expected_obligation_id=item.obligation_id,
                )
                and text == str(claim.get("g2_tc03_native_answer_text") or "")
            )
        except Exception:
            return False
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC08":
        try:
            from ai_chat.infrastructure.tc08_distribution_agency_chat_adapter import (
                _load_registered_profile,
                validate_chat_claim_and_receipts,
                validate_normalized_obligation,
            )

            rule, profile = _load_registered_profile()
            return bool(
                validate_normalized_obligation(
                    item, text=str(item.query_text), ticker=None,
                ) is not None
                and validate_chat_claim_and_receipts(
                    claim, receipts, rule=rule, profile=profile,
                    expected_obligation_id=item.obligation_id,
                )
                and text == str(claim.get("g2_tc08_native_answer_text") or "")
            )
        except Exception:
            return False
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC04":
        try:
            from ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter import (
                _load_registered_profile,
                validate_chat_claim_and_receipts,
                validate_normalized_obligation,
            )

            rule, profile = _load_registered_profile()
            return bool(
                validate_normalized_obligation(item, text=str(item.query_text), ticker=None) is not None
                and validate_chat_claim_and_receipts(
                    claim, receipts, rule=rule, profile=profile,
                    expected_obligation_id=item.obligation_id,
                )
                and text == str(claim.get("g2_medco_tc04_native_answer_text") or "")
            )
        except Exception:
            return False
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "CN02":
        from ai_chat.application.answer_validation import _g2_cn02_state_treasury_binding_valid

        return bool(
            _g2_cn02_state_treasury_binding_valid(claim, receipts, item)
            and text == str(claim.get("g2_cn02_native_answer_text") or "")
        )
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "CN06":
        from ai_chat.application.answer_validation import _g2_cn06_asset_allowance_binding_valid

        return bool(
            _g2_cn06_asset_allowance_binding_valid(claim, receipts, item)
            and text == str(claim.get("g2_cn06_native_answer_text") or "")
        )
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TS05":
        return _g2_ts05_policy_text_visible(claim, text, receipts)
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "QT06":
        from ai_chat.application.answer_validation import _g2_qt06_source_role_binding

        if not _g2_qt06_source_role_binding(claim, receipts):
            return False
        binding = claim.get("g2_qt06_source_role_binding") or {}
        details = binding.get("source_role_rule") or {}
        names = (
            details.get("reporter_name"), details.get("object_name"),
            details.get("subject_name"), details.get("role_raw"),
        )
        return bool(
            all(name and _fold(str(name)) in folded_text for name in names)
            and "theo bao cao cong bo" in folded_text
            and "duoc neu giu vai tro" in folded_text
            and "khong xac dinh thoi diem hieu luc" in folded_text
            and "khong xac nhan vai tro hien tai" in folded_text
            and "khong xac nhan vai tro hien tai hay toan bo lich su chuc vu" in folded_text
        )
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "QT07":
        from ai_chat.application.answer_validation import _g2_qt07_pair_binding

        role_rows = claim.get("source_role_pair")
        if not _g2_qt07_pair_binding(claim, receipts) or not isinstance(role_rows, (list, tuple)) or len(role_rows) != 2:
            return False
        person = str(claim.get("person_name") or "").strip()
        point = str(claim.get("intersection_point_date") or "")
        try:
            point_label = date.fromisoformat(point).strftime("%d/%m/%Y")
        except ValueError:
            return False
        role_mentions = []
        for role_row in role_rows:
            if not isinstance(role_row, dict):
                return False
            role = str(role_row.get("role_raw") or "").strip()
            issuer = str(role_row.get("source_issuer_name") or "").strip()
            if not role or not issuer:
                return False
            role_mentions.extend((role, issuer))
        return bool(
            person and _fold(person) in folded_text
            and all(_fold(value) in folded_text for value in role_mentions)
            and point_label in str(text)
            and "hai tai lieu nguon ghi nhan" in folded_text
            and "ngay bat dau vai tro ceo khong duoc xac dinh" in folded_text
            and "khong chung minh nhiem ky lien tuc" in folded_text
            and "hai pham vi nguon deu mot phan" in folded_text
            and "khong xac nhan vai tro hien tai hoac danh sach day du" in folded_text
            and "tham quyen du kien chua duoc xac minh" in folded_text
        )
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "SH04":
        from ai_chat.application.answer_validation import _g2_point_relation_binding

        subject_name = str(claim.get("subject_name") or "").strip()
        object_name = str(claim.get("object_name") or "").strip()
        percent = str(claim.get("equity_percent") or "").strip()
        entities = tuple(str(value).upper() for value in item.entities if value)
        return bool(
            entities == ("MHT",)
            and tuple(item.relation_predicates) == ("HOLDS_EQUITY_IN",)
            and _g2_point_relation_binding(claim, receipts)
            and subject_name and object_name and percent
            and _fold(subject_name) in folded_text
            and _fold(object_name) in folded_text
            and f"{percent}%" in str(text)
            and "31/12/2025" in str(text)
            and "so do so huu" in folded_text
            and "quan sat truc quan gioi han" in folded_text
            and "khong xac nhan duong so huu phap ly" in folded_text
            and re.search(
                r"khong xac nhan .{0,100}quyen kiem soat .{0,100}"
                r"hieu luc lien tuc .{0,100}danh sach co dong day du",
                folded_text,
            ) is not None
        )
    if claim.get("g2_test_snapshot") is True and claim.get("g2_source_table_coverage") is True:
        from ai_chat.application.answer_validation import _g2_sh01_closed_table_coverage_binding

        if not _g2_sh01_closed_table_coverage_binding(claim, receipts):
            return False
        scope = claim.get("g2_source_table_coverage_scope") or {}
        try:
            expected_day = date.fromisoformat(str(scope.get("observed_as_of") or "")).strftime("%d/%m/%Y")
        except ValueError:
            return False
        bounded_language = (
            "fox" in folded_text
            and "bang cong ty con" in folded_text
            and expected_day in str(text)
            and any(marker in folded_text for marker in (
                "pham vi day du chi ap dung",
                "danh sach day du chi ap dung",
            ))
            and "khong xac nhan hien trang hien nay" in folded_text
            and "toan bo tap doan" in folded_text
        )
        if not bounded_language:
            return False
        if claim.get("g2_source_table_coverage_operation") == "count":
            return claim.get("value") == 6 and re.search(r"(?<!\d)6(?!\d)", str(text)) is not None
        names = scope.get("selected_object_names")
        return (
            isinstance(names, list)
            and len(names) == 6
            and all(str(name).strip() and _fold(str(name)) in folded_text for name in names)
            and _fold(str(claim.get("object_name") or "")) in folded_text
        )
    entities = tuple(str(entity).upper() for entity in item.entities if entity)
    if entities and not any(re.search(rf"(?<![A-Z0-9]){re.escape(entity)}(?![A-Z0-9])", str(text).upper()) for entity in entities):
        return False
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "QT04":
        return _g2_charter_representative_visible(claim, text)
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "PT01":
        from ai_chat.application.answer_validation import _g2_pt01_common_control_binding

        if not _g2_pt01_common_control_binding(claim, receipts):
            return False
        scope = claim.get("g2_pt01_pair_scope") or {}
        names = (*tuple(scope.get("pair_entity_names") or ()), str(scope.get("controller_name") or ""))
        position = -1
        for name in names:
            if not name:
                return False
            position = folded_text.find(_fold(name), position + 1)
            if position < 0:
                return False
        return (
            "cung ben kiem soat" in folded_text
            and "tai ngay" in folded_text
            and "31/12/2025" in str(text)
            and "khong xac nhan hieu luc lien tuc" in folded_text
            and "hien trang" in folded_text
            and "toan bo cac cong ty" in folded_text
        )
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "SH05":
        from ai_chat.application.answer_validation import _g2_sh05_path_binding_valid

        if not _g2_sh05_path_binding_valid(claim, receipts):
            return False
        steps = claim.get("ordered_steps")
        if not isinstance(steps, list) or not steps:
            return False
        names = [str((step.get("from_entity") or {}).get("name") or "").strip() for step in steps]
        names.append(str((steps[-1].get("to_entity") or {}).get("name") or "").strip())
        try:
            day_text = date.fromisoformat(str(claim.get("source_observed_as_of") or "")).strftime("%d/%m/%Y")
        except ValueError:
            return False
        position = -1
        for name in names:
            if not name:
                return False
            next_position = folded_text.find(_fold(name), position + 1)
            if next_position < 0:
                return False
            position = next_position
        return (
            "fox" in folded_text
            and day_text in str(text)
            and "duong kiem soat co huong" in folded_text
            and "khong xac nhan ty le so huu" in folded_text
            and "khong xac nhan hieu luc lien tuc" in folded_text
            and "hien nay" in folded_text
            and "danh sach duong di day du" in folded_text
        )
    if claim.get("g2_test_snapshot") is True and claim.get("test_business_code") == "TC10":
        return _g2_transaction_result_visible(claim, text)
    if (
        claim.get("g2_test_snapshot") is True
        and claim.get("concept_id") == "g2_source_annual_total"
        and claim.get("test_business_code") in {"TC01", "CN05"}
    ):
        from ai_chat.application.answer_validation import _g2_msn_annual_total_binding_valid

        if not _g2_msn_annual_total_binding_valid(claim, receipts):
            return False
        projection = claim.get("g2_msn_annual_total_projection") or {}
        amounts = claim.get("amounts")
        if not isinstance(amounts, (list, tuple)) or len(amounts) != 1 or not isinstance(amounts[0], dict):
            return False
        amount = amounts[0]
        raw_value = amount.get("raw_value")
        unit_label = str(projection.get("source_unit_label") or "")
        reporter = str((projection.get("reporter") or {}).get("name") or "").strip()
        counterparty = str((projection.get("counterparty") or {}).get("name") or "").strip()
        source_label = str(projection.get("description_raw") or "").strip()
        for line in (line for line in str(text or "").splitlines() if line.strip()):
            folded_line = _fold(line)
            if (
                reporter and counterparty and source_label
                and _fold(reporter) in folded_line
                and _fold(counterparty) in folded_line
                and _fold(source_label) in folded_line
                and "bao cao hop nhat msn nam 2025" in folded_line
                and _number_visible(raw_value, line, unit_label)
                and re.search(r"(?:^|\W)(?:usd|eur|dollars?|euros?)(?:$|\W)|\$|€", folded_line) is None
            ):
                return True
        return False
    if claim.get("g2_test_snapshot") is True and claim.get("record_type") == "balance":
        return _g2_reported_balance_visible(claim, text, receipts)
    markers = _claim_markers(claim)
    if markers and not any(_fold(marker) in folded_text for marker in markers):
        return False
    if _fact_claim_visible(claim, text, item):
        return True
    # A claim carrying typed facts must be discharged through those facts.
    # Do not fall through to a legacy scalar/quote check when a composed table
    # omitted a row but happens to contain another number or source excerpt.
    facts = claim.get("facts")
    if isinstance(facts, (list, tuple)) and any(isinstance(fact, dict) for fact in facts):
        return False
    if _claim_numeric(claim):
        values = []
        for key in ("value", "value_scaled", "amount", "numeric_value", "result", "contribution"):
            if claim.get(key) is not None:
                values.append(claim.get(key))
        unit = str(claim.get("unit") or "") or None
        if values and any(_number_visible(value, text, unit) for value in values):
            return True
    for key in ("quote", "text", "object", "name", "member_name", "entity_name"):
        value = str(claim.get(key) or "").strip()
        if len(value) >= 4 and _fold(value) in folded_text:
            return True
    # A structured relation/list claim may carry identities in a collection.
    for key in ("members", "member_names", "identities"):
        values = claim.get(key)
        if isinstance(values, dict):
            values = values.values()
        if isinstance(values, (list, tuple, set)) and any(
            len(str(value or "").strip()) >= 3 and _fold(value) in folded_text
            for value in values
        ):
            return True
    # A nonnumeric claim must expose its own quote/identity.  Arbitrary text
    # from another goal cannot satisfy this component.
    return False


def _education_visible(claim: dict[str, Any], text: str) -> bool:
    topic = str(claim.get("topic_id") or claim.get("concept_id") or "").strip()
    if not topic or not str(text or "").strip():
        return False
    folded = _fold(text)
    try:
        from ai_chat.application.education import default_education_registry

        record = default_education_registry().topics.get(topic)
    except (ImportError, OSError, ValueError):
        record = None
    if record:
        labels = record.get("label") or {}
        content = record.get("definition") or {}
        if any(
            (
                str(value).casefold() in str(text or "").casefold()
                or _fold(value) in folded and len(_fold(value)) >= 8
            )
            for value in (*labels.values(), *content.values())
            if value
        ):
            return True
    # Keep the fallback bounded for old education fixtures that do not expose
    # a registry record in the test process.
    raw_lower = str(text or "").casefold()
    return any(marker in folded for marker in (
        "dinh nghia", "cong thuc", "formula", "definition", "interpretation",
    )) or any(marker in raw_lower for marker in ("定义", "公式", "定義"))


def _derived_claim_for_goal(
    answer: Answer,
    claims: tuple[tuple[int, dict[str, Any]], ...],
    item: Obligation | None = None,
) -> tuple[int, dict[str, Any]] | None:
    for index, claim in claims:
        if _is_reference_claim(answer, index, claim):
            continue
        if _claim_is_derived(claim):
            if item is not None and not _derived_claim_matches_item(claim, item):
                continue
            return index, claim
    return None


def _derived_claim_matches_item(claim: dict[str, Any], item: Obligation) -> bool:
    """Keep a derived claim bound to the operation and metric of its goal."""
    expected_operation = str(
        item.requirements.operation if item.requirements else item.operation or ""
    ).lower()
    actual_operation = str(claim.get("operation") or "").lower()
    if expected_operation in _CALCULATION_OPERATIONS and actual_operation != expected_operation:
        return False
    expected_metrics = set(item.requirements.metric_keys if item.requirements else ())
    if item.concept_id:
        expected_metrics.add(str(item.concept_id))
    actual_metric = str(claim.get("metric") or claim.get("metric_key") or "")
    if expected_metrics and actual_metric and actual_metric not in expected_metrics:
        return False
    if item.entities:
        ticker = str(claim.get("ticker") or "").upper()
        if ticker and ticker not in {str(entity).upper() for entity in item.entities}:
            return False
    return True


def _claim_markers(claim: dict[str, Any]) -> tuple[str, ...]:
    predicate = str(claim.get("predicate") or claim.get("relation_predicate") or "").upper()
    relation_claim = predicate in {
        "HAS_ASSOCIATE", "HAS_SUBSIDIARY", "HAS_BOARD_MEMBER",
        "HAS_EXECUTIVE", "HAS_CHIEF_ACCOUNTANT", "HAS_SHAREHOLDER",
    }
    metric = str(
        claim.get("metric")
        or claim.get("metric_key")
        or claim.get("concept_id")
        or ""
    ).strip()
    values = list(_METRIC_TEXT_MARKERS.get(metric, ()))
    # Keep the registry as the source of ordinary metric wording.  The small
    # local map above remains for special presentation markers, while labels
    # and aliases added to the canonical metric registry work automatically.
    if metric:
        try:
            from clawdata.financial_facts import METRICS

            registered = next((item for item in METRICS if item.key == metric), None)
        except (ImportError, OSError, RuntimeError):
            registered = None
        if registered is not None:
            values.extend((registered.label, *registered.aliases))
    marker_keys = ("label", "metric_label", "role") if relation_claim else ("label", "metric_label", "subject")
    for key in marker_keys:
        value = str(claim.get(key) or "").strip()
        if value and not re.fullmatch(r"[A-Za-z0-9_.:-]+", value):
            values.append(value)
    role = str(claim.get("role") or "").strip().casefold()
    if predicate == "HAS_CHIEF_ACCOUNTANT" or metric in {"chief_accountant", "chief_accountants"}:
        values.append("kế toán trưởng")
    elif predicate == "HAS_EXECUTIVE":
        if role in {"general director", "chief executive officer", "ceo"}:
            values.append("tổng giám đốc")
        elif role in {"deputy general director", "deputy chief executive", "deputy ceo"}:
            values.append("phó tổng giám đốc")
    return tuple(dict.fromkeys(_fold(value) for value in values if _fold(value)))


def _goal_windows(text: str) -> tuple[str, ...]:
    raw = str(text or "")
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    if not lines:
        return (raw,)
    windows: list[str] = []
    for index in range(len(lines)):
        windows.append("\n".join(lines[max(0, index - 2):index + 3]))
    return tuple(dict.fromkeys(windows))


def _numeric_tokens(value: object) -> tuple[str, ...]:
    return tuple(match.group(0) for match in _NUMBER_TOKEN_RE.finditer(str(value or "")))


def _sequence_matches(text: str, expected: tuple[str, ...]) -> bool:
    observed = _numeric_tokens(text)
    if not expected:
        return False
    cursor = 0
    for token in expected:
        found = False
        while cursor < len(observed):
            if _decimal_token_matches(observed[cursor], token):
                found = True
                cursor += 1
                break
            cursor += 1
        if not found:
            return False
    return True


def _expression_sequence_matches(
    text: str,
    expected: tuple[str, ...],
    operation: str,
    expected_formula: str = "",
) -> bool:
    """Match operands and operators in one bounded expression span."""
    if not expected:
        return False
    matches = tuple(_NUMBER_TOKEN_RE.finditer(str(text or "")))
    required = _formula_operation_markers(operation)
    for first_index, first in enumerate(matches):
        if not _decimal_token_matches(first.group(0), expected[0], str(text or ""), first.end()):
            continue
        cursor = first_index
        selected = [first]
        for expected_token in expected[1:]:
            found = None
            for index in range(cursor + 1, len(matches)):
                if _decimal_token_matches(
                    matches[index].group(0),
                    expected_token,
                    str(text or ""),
                    matches[index].end(),
                ):
                    found = matches[index]
                    cursor = index
                    break
            if found is None:
                break
            selected.append(found)
        if len(selected) != len(expected):
            continue
        span_start, span_end = _expand_expression_span(
            str(text or ""), selected[0].start(), selected[-1].end(),
        )
        span = str(text or "")[span_start:span_end]
        if len(span) > 360:
            continue
        observed_operators = _operators_between(selected, str(text or ""))
        if not _operator_sequence_matches(observed_operators, required):
            continue
        # The operator list alone cannot distinguish ``(A-B)/B`` from
        # ``A-B/B``.  Preserve the small amount of expression structure that
        # the verified claim provides: operands, arithmetic operators, and
        # parentheses.  This is a syntax check for the bounded expression,
        # not a general mathematical equivalence engine.
        if expected_formula and not _expression_structure_matches(span, expected_formula):
            continue
        if _operator_sequence_matches(observed_operators, required):
            return True
    return False


_EXPRESSION_TOKEN_RE = re.compile(r"(?<![\\w])[-−]?\d(?:[\d.,]*\d)?|[()+*/×÷−–-]")


def _expression_structure(value: str) -> tuple[str, ...]:
    """Return a compact canonical syntax signature for one numeric formula."""
    tokens: list[str] = []
    for match in _EXPRESSION_TOKEN_RE.finditer(str(value or "")):
        token = match.group(0)
        if token[0].isdigit() or (len(token) > 1 and token[0] in "-−" and token[1].isdigit()):
            tokens.append("N")
        else:
            tokens.append({"×": "*", "÷": "/", "−": "-", "–": "-"}.get(token, token))
    return tuple(tokens)


def _expand_expression_span(text: str, start: int, end: int) -> tuple[int, int]:
    """Include only parentheses directly wrapping the selected expression."""
    left = start
    while left:
        cursor = left
        while cursor and text[cursor - 1].isspace():
            cursor -= 1
        if cursor and text[cursor - 1] in "([":
            left = cursor - 1
            continue
        break
    right = end
    while right < len(text):
        cursor = right
        while cursor < len(text) and text[cursor].isspace():
            cursor += 1
        if cursor < len(text) and text[cursor] in ")]":
            right = cursor + 1
            continue
        break
    return left, right


def _expression_structure_matches(observed: str, expected: str) -> bool:
    expected_signature = _expression_structure(expected)
    observed_signature = _expression_structure(observed)
    return bool(expected_signature) and observed_signature == expected_signature


def _decimal_token_matches(
    observed: str,
    expected: str,
    text: str = "",
    end: int | None = None,
) -> bool:
    """Compare one expression token, retaining sign and display scale."""
    observed_values = _decimal_candidates(observed)
    expected_values = _decimal_candidates(expected)
    if not observed_values or not expected_values:
        return False
    scales = _display_scales(text, end or 0) if text else (Decimal(1),)
    for observed_value in observed_values:
        for scale in scales:
            for expected_value in expected_values:
                if observed_value * scale == expected_value:
                    return True
                # A localized formula may round a large amount after an
                # explicit ``tỷ``/``million`` suffix. Keep the same two-place
                # tolerance used by result visibility.
                if text and end is not None:
                    with localcontext() as context:
                        context.prec = max(40, len(str(expected_value).replace(".", "")) + 12)
                        if observed_value == expected_value / scale:
                            return True
                        for places in (1, 2):
                            if observed_value == (expected_value / scale).quantize(
                                Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN,
                            ):
                                return True
    return False


def _operators_between(
    selected: list[re.Match[str]] | tuple[re.Match[str], ...],
    text: str,
) -> tuple[str, ...]:
    operators: list[str] = []
    for previous, current in zip(selected, selected[1:]):
        gap = text[previous.end():current.start()]
        operators.extend(
            {"×": "*", "÷": "/", "−": "-", "–": "-"}.get(match.group(0), match.group(0))
            for match in _ARITHMETIC_TOKEN_RE.finditer(gap)
        )
    return tuple(operators)


def _operator_sequence_matches(
    observed: tuple[str, ...],
    expected: tuple[str, ...],
) -> bool:
    if len(observed) < len(expected):
        return False
    # The arithmetic operation is determined by the ordered operators between
    # the expected operands. Optional scaling (for example ``× 100``) is
    # allowed only after the core operation.
    return observed[:len(expected)] == expected


def _formula_operation_markers(operation: str) -> tuple[str, ...]:
    operation = str(operation or "").lower()
    if operation == "percentage_change":
        return ("-", "/")
    if operation == "difference":
        return ("-",)
    if operation == "ratio":
        return ("/",)
    if operation in {"sum", "aggregation"}:
        return ("+",)
    return _ARITHMETIC_MARKERS[:1]


def _formula_visible(claim: dict[str, Any], text: str, item: Obligation) -> bool:
    formula = str(claim.get("formula") or "").strip()
    operands = claim.get("operands")
    if not formula or not isinstance(operands, (dict, list, tuple)) or len(operands) < 2:
        return False
    expected_numbers = _numeric_tokens(formula)
    operation_markers = _formula_operation_markers(str(claim.get("operation") or ""))
    markers = _claim_markers(claim)
    entities = tuple(str(entity).upper() for entity in item.entities if entity)
    for window in _goal_windows(text):
        folded = _fold(window)
        marker = any(value in folded for value in _FORMULA_MARKERS)
        expression = _expression_sequence_matches(
            window,
            expected_numbers,
            str(claim.get("operation") or ""),
            formula,
        ) if expected_numbers else all(value in window for value in operation_markers)
        if not marker and not expression:
            continue
        if entities and not any(re.search(rf"(?<![A-Z0-9]){re.escape(entity)}(?![A-Z0-9])", window.upper()) for entity in entities):
            continue
        if markers and not any(marker_value in folded for marker_value in markers):
            continue
        if expected_numbers:
            if expression:
                return True
            continue
        formula_words = [word for word in _fold(formula).split() if len(word) >= 3]
        if formula_words and sum(word in folded for word in formula_words) >= min(2, len(formula_words)):
            return True
    return False


def _operands_visible(claim: dict[str, Any], text: str, item: Obligation) -> bool:
    operands = claim.get("operands")
    if not _claim_is_derived(claim) or not isinstance(operands, (dict, list, tuple)) or len(operands) < 2:
        return False
    values = []
    raw_operands = operands.values() if isinstance(operands, dict) else operands
    for operand in raw_operands:
        if isinstance(operand, dict):
            for key in ("value", "value_scaled", "amount", "numeric_value", "result"):
                if operand.get(key) is not None:
                    values.append((operand[key], str(operand.get("unit") or "") or None))
                    break
        elif operand is not None:
            values.append((operand, None))
    if not values:
        return False
    markers = _claim_markers(claim)
    entities = tuple(str(entity).upper() for entity in item.entities if entity)
    for window in _goal_windows(text):
        folded = _fold(window)
        if entities and not any(re.search(rf"(?<![A-Z0-9]){re.escape(entity)}(?![A-Z0-9])", window.upper()) for entity in entities):
            continue
        if markers and not any(marker in folded for marker in markers):
            continue
        if sum(_number_visible(value, window, unit) for value, unit in values) >= min(2, len(values)):
            return True
    return False


def _sources_complete(
    claims: tuple[tuple[int, dict[str, Any]], ...],
    evidence: dict[str, EvidenceReceipt],
) -> bool:
    claim_ids = [_claim_evidence_ids(claim) for _index, claim in claims if not claim.get("reference_only")]
    return bool(claim_ids) and all(ids and all(evidence_id in evidence for evidence_id in ids) for ids in claim_ids)


@dataclass(frozen=True)
class DeliveryAcceptance:
    """Result of the post-compose component check.

    ``source_missing_reasons`` and ``evidence_complete`` are deliberately
    separate from ``delivery_missing_reasons``.  A missing derived claim is a
    source/execution gap; a present, verified claim whose formula is absent
    from the final text is a delivery gap and may receive one bounded retry.
    """

    valid: bool
    missing_components: tuple[str, ...] = ()
    delivery_missing_reasons: tuple[str, ...] = ()
    evidence_complete: bool = True
    blocked_components: tuple[str, ...] = ()
    source_missing_reasons: tuple[str, ...] = ()
    checked_components: tuple[str, ...] = ()

    @property
    def publication_ready(self) -> bool:
        return self.valid

    @property
    def missing_component_ids(self) -> tuple[str, ...]:
        return self.missing_components

    @property
    def retryable(self) -> bool:
        return bool(self.delivery_missing_reasons) and not self.blocked_components and self.evidence_complete

    @property
    def source_ready(self) -> bool:
        return not self.blocked_components and self.evidence_complete

    def as_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "publication_ready": self.publication_ready,
            "missing_components": list(self.missing_components),
            "delivery_missing_reasons": list(self.delivery_missing_reasons),
            "evidence_complete": self.evidence_complete,
            "blocked_components": list(self.blocked_components),
            "source_missing_reasons": list(self.source_missing_reasons),
            "checked_components": list(self.checked_components),
            "retryable": self.retryable,
        }


PublicationAcceptance = DeliveryAcceptance


def validate_postcompose_delivery(
    answer: Answer,
    obligations: Iterable[Obligation] = (),
) -> DeliveryAcceptance:
    """Check required final components against their own goal and evidence.

    No component metadata produced by the renderer is treated as proof of
    delivery.  The check uses only normalized requirements, answer claims,
    evidence receipts, and the final text supplied to the user.
    """
    items = tuple(obligations)
    by_id = {item.obligation_id: item for item in items}
    requirements = tuple(
        requirement
        for item in items
        for requirement in (item.requirements.output_requirements if item.requirements else ())
        if requirement.required
    )
    if not requirements:
        return DeliveryAcceptance(True)
    evidence = {receipt.evidence_id: receipt for receipt in answer.evidence}
    missing: list[str] = []
    delivery_missing: list[str] = []
    blocked: list[str] = []
    source_missing: list[str] = []
    checked: list[str] = []
    evidence_complete = True
    for requirement in requirements:
        requirement_id = requirement.requirement_id
        checked.append(requirement_id)
        item = by_id.get(requirement.goal_id)
        if item is None:
            missing.append(requirement_id)
            blocked.append(requirement_id)
            source_missing.append("component_blocked_by_source")
            continue
        claims = _claims_for_goal(answer, requirement.goal_id, by_id)
        direct_claims = tuple(
            (index, claim) for index, claim in claims
            if not _is_reference_claim(answer, index, claim)
        )
        kind = requirement.component_kind
        component_ok = False
        source_ok = bool(direct_claims)
        if kind == "education":
            source_ok = any(
                claim.get("output_type") == "education"
                and _claim_source_ready(claim, evidence)
                for _index, claim in direct_claims
            )
            component_ok = any(_education_visible(claim, answer.text) for _index, claim in direct_claims)
            if direct_claims and not source_ok:
                evidence_complete = False
        elif kind == "sources":
            component_ok = _sources_complete(direct_claims, evidence)
            source_ok = component_ok
            if direct_claims and not component_ok:
                evidence_complete = False
        elif kind == "formula":
            derived = _derived_claim_for_goal(answer, claims, item)
            source_ok = bool(
                derived
                and str(derived[1].get("formula") or "").strip()
                and isinstance(derived[1].get("operands"), (dict, list, tuple))
                and len(derived[1].get("operands") or ()) >= 2
                and _claim_source_ready(derived[1], evidence)
            )
            component_ok = bool(derived and _formula_visible(derived[1], answer.text, item))
            if derived and not _claim_source_ready(derived[1], evidence):
                evidence_complete = False
        elif kind == "operands":
            derived = _derived_claim_for_goal(answer, claims, item)
            source_ok = bool(
                derived
                and isinstance(derived[1].get("operands"), (dict, list, tuple))
                and len(derived[1].get("operands") or ()) >= 2
                and _claim_source_ready(derived[1], evidence)
            )
            component_ok = bool(derived and _operands_visible(derived[1], answer.text, item))
            if derived and not _claim_source_ready(derived[1], evidence):
                evidence_complete = False
        elif kind == "result":
            def claim_receipts(claim):
                scope = str(claim.get("claim_scope") or claim.get("query_result_id") or "")
                scoped = tuple(receipt for receipt in evidence.values() if receipt.claim_scope == scope)
                if scoped or claim.get("g2_test_snapshot") is not True or claim.get("test_business_code") not in {"TC08", "TC04"}:
                    return scoped
                # The accepted TC08/TC04 assertion claims link directly to
                # their own Native citations and have no query_result_id.
                # Closed family validators check each complete source mapping.
                linked = {str(value) for value in claim.get("evidence_ids") or () if value}
                return tuple(receipt for evidence_id, receipt in evidence.items() if evidence_id in linked)

            operation = str(item.requirements.operation if item.requirements else item.operation or "").lower()
            if operation in _CALCULATION_OPERATIONS:
                derived = _derived_claim_for_goal(answer, claims, item)
                source_ok = bool(derived and _claim_source_ready(derived[1], evidence))
                component_ok = bool(derived and _claim_visible(
                    derived[1], answer.text, item, claim_receipts(derived[1]),
                ))
                if derived and not _claim_source_ready(derived[1], evidence):
                    evidence_complete = False
            else:
                component_ok = any(_claim_visible(
                    claim, answer.text, item, claim_receipts(claim),
                ) for _index, claim in direct_claims)
                source_ok = any(_claim_source_ready(claim, evidence) for _index, claim in direct_claims)
                if direct_claims and not source_ok:
                    evidence_complete = False
        else:
            # ``OutputRequirement`` validates this at construction time; keep
            # a fail-closed branch for deserialized legacy objects.
            source_ok = False
        if component_ok:
            continue
        missing.append(requirement_id)
        if source_ok:
            delivery_missing.append(f"delivery_missing_{kind}")
        else:
            blocked.append(requirement_id)
            source_missing.append("component_blocked_by_source")
            if kind == "sources":
                evidence_complete = False

    return DeliveryAcceptance(
        valid=not missing,
        missing_components=tuple(dict.fromkeys(missing)),
        delivery_missing_reasons=tuple(dict.fromkeys(delivery_missing)),
        evidence_complete=evidence_complete,
        blocked_components=tuple(dict.fromkeys(blocked)),
        source_missing_reasons=tuple(dict.fromkeys(source_missing)),
        checked_components=tuple(dict.fromkeys(checked)),
    )


def validate_answer_delivery(answer: Answer, obligations: Iterable[Obligation] = ()) -> DeliveryAcceptance:
    """Compatibility alias used by publication callers."""
    return validate_postcompose_delivery(answer, obligations)


__all__ = [
    "DeliveryAcceptance",
    "PublicationAcceptance",
    "validate_answer_delivery",
    "validate_postcompose_delivery",
]
