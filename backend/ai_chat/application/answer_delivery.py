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


def _claim_visible(claim: dict[str, Any], text: str, item: Obligation) -> bool:
    if not str(text or "").strip():
        return False
    folded_text = _fold(text)
    entities = tuple(str(entity).upper() for entity in item.entities if entity)
    if entities and not any(re.search(rf"(?<![A-Z0-9]){re.escape(entity)}(?![A-Z0-9])", str(text).upper()) for entity in entities):
        return False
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
            operation = str(item.requirements.operation if item.requirements else item.operation or "").lower()
            if operation in _CALCULATION_OPERATIONS:
                derived = _derived_claim_for_goal(answer, claims, item)
                source_ok = bool(derived and _claim_source_ready(derived[1], evidence))
                component_ok = bool(derived and _claim_visible(derived[1], answer.text, item))
                if derived and not _claim_source_ready(derived[1], evidence):
                    evidence_complete = False
            else:
                component_ok = any(_claim_visible(claim, answer.text, item) for _index, claim in direct_claims)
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
