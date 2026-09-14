"""Independent source-aware scoring for saved Chat v2 answers.

The canonical catalog shape is ``case["gold"]["goals"]``.  Each goal is
matched to at most one accepted claim and each constrained field must agree.
Runtime coverage, planner output, and the answer's ``full`` label are never a
financial truth oracle.  The old ``expected_verified_value`` field is retained
as a weak value/unit baseline only.
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
import re
import sys
from pathlib import Path
import unicodedata
from typing import Any, Mapping, Sequence


try:
    from ai_chat.application.financial_arithmetic import canonical_unit
except Exception:  # pragma: no cover - direct script import before backend setup
    backend = str(Path(__file__).resolve().parents[1] / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    try:
        from ai_chat.application.financial_arithmetic import canonical_unit
    except Exception:  # pragma: no cover - helper unavailable outside the repo
        canonical_unit = None


FACT_FIELDS = (
    "issuer",
    "metric",
    "period",
    "period_end",
    "period_kind",
    "claim_kind",
    "operation",
    "scope",
    "basis",
    "unit",
    "value",
)

FACT_ALIASES: dict[str, tuple[str, ...]] = {
    "issuer": ("issuer", "ticker"),
    "metric": ("metric", "concept_id"),
    "period": ("period", "year"),
    "period_end": ("period_end", "end_date", "requested_period"),
    "period_kind": ("period_kind",),
    "claim_kind": ("claim_kind", "claim_type"),
    "operation": ("operation",),
    "scope": ("scope",),
    "basis": ("basis", "predicate"),
    "unit": ("unit",),
    "value": ("value", "value_scaled"),
}

SOURCE_ALIASES: dict[str, tuple[str, ...]] = {
    "evidence_id": ("evidence_id", "receipt_id"),
    "document_version_id": ("document_version_id", "document_version"),
    "source_file": ("source_file", "file", "document_name"),
    "table_id": ("table_id", "table_title"),
    "row_path": ("row_path", "row", "row_label"),
    "column_path": ("column_path", "column", "column_label"),
    "cell_id": ("cell_id", "cell", "source_cell_id"),
    "source_locator": ("source_locator", "locator", "source_ref", "source_uri"),
    "page_start": ("page_start", "page", "page_number"),
    "page_end": ("page_end",),
    "source_line": ("source_line", "line", "line_number"),
}

SOURCE_CONTAINERS = ("source", "source_coordinates", "source_coordinate")
SOURCE_ID_FIELDS = ("document_version_id", "source_file", "source_locator")
SOURCE_COORDINATE_FIELDS = (
    "cell_id",
    "row_path",
    "column_path",
    "table_id",
    "page_start",
    "source_line",
)
DERIVED_OPERATIONS = {
    "difference",
    "percentage_change",
    "ratio",
    "sum",
    "average",
}
METADATA_FIELDS = {"period_kind", "operation", "scope", "basis", "claim_kind"}
PERIOD_KINDS = {
    "annual": "annual",
    "year": "annual",
    "yearly": "annual",
    "fiscal_year": "annual",
    "fy": "annual",
    "quarter": "quarter",
    "quarterly": "quarter",
    "q1": "quarter",
    "q2": "quarter",
    "q3": "quarter",
    "q4": "quarter",
    "ytd": "ytd",
    "year_to_date": "ytd",
    "luy_ke": "ytd",
    "point_in_time": "point_in_time",
    "closing": "point_in_time",
}


def _fold(value: Any) -> str:
    text = str(value or "").translate({0x0111: "d", 0x0110: "D"})
    text = "".join(
        char
        for char in unicodedata.normalize("NFD", text)
        if unicodedata.category(char) != "Mn"
    ).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _identifier(value: Any) -> str:
    return re.sub(r"_+", "_", re.sub(r"[\s\-/]+", "_", _fold(value))).strip("_")


def _date_text(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text:
        return None
    if "T" in text:
        text = text.split("T", 1)[0]
    match = re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", text)
    if match:
        return f"{int(match.group(1)):04d}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"
    match = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", text)
    if match:
        return f"{int(match.group(3)):04d}-{int(match.group(2)):02d}-{int(match.group(1)):02d}"
    return _fold(text)


def _scope(value: Any) -> str | None:
    if value is None:
        return None
    return {
        "hop nhat": "consolidated",
        "consolidated": "consolidated",
        "group": "consolidated",
        "rieng le": "separate",
        "separate": "separate",
        "standalone": "separate",
        "solo": "separate",
    }.get(_fold(value), _identifier(value))


def _period_kind(value: Any) -> str | None:
    if value is None:
        return None
    identifier = _identifier(value)
    return PERIOD_KINDS.get(identifier, identifier)


def _unit(value: Any) -> str | None:
    if value is None:
        return None
    if canonical_unit is not None:
        try:
            result = canonical_unit(value)
        except Exception:  # pragma: no cover
            result = None
        if result:
            return result
    return _identifier(value)


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _path(value: Any) -> tuple[str, ...] | None:
    if value is None:
        return None
    items = value if isinstance(value, (list, tuple)) else [value]
    result = tuple(_fold(item) for item in items if item is not None)
    return result or None


def _first(value: Mapping[str, Any], keys: Sequence[str]) -> tuple[Any, bool]:
    for key in keys:
        if key in value and value[key] is not None:
            return value[key], True
    return None, False


def _json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, tuple):
        return [_json(item) for item in value]
    if isinstance(value, list):
        return [_json(item) for item in value]
    if isinstance(value, Mapping):
        return {str(key): _json(item) for key, item in value.items()}
    return value


def _source_spec(raw: Any) -> dict[str, Any] | list[dict[str, Any]] | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        return {"source_locator": _fold(raw)}
    if isinstance(raw, (list, tuple)):
        values = [_source_spec(item) for item in raw]
        return [item for item in values if isinstance(item, Mapping)] or None
    if not isinstance(raw, Mapping):
        return None
    for key in ("any_of", "alternatives"):
        if isinstance(raw.get(key), (list, tuple)):
            return _source_spec(raw[key])
    result: dict[str, Any] = {}
    for field, aliases in SOURCE_ALIASES.items():
        item, present = _first(raw, aliases)
        if not present:
            continue
        if field in {"row_path", "column_path"}:
            item = _path(item)
        elif field in {"page_start", "page_end", "source_line"}:
            try:
                item = int(item)
            except (TypeError, ValueError):
                item = str(item)
        else:
            item = _fold(item)
        if item is not None:
            result[field] = item
    if raw.get("exclusive") is True:
        result["exclusive"] = True
    return result or None


def _direct_source(value: Mapping[str, Any]) -> dict[str, Any] | None:
    raw: dict[str, Any] = {}
    for field, aliases in SOURCE_ALIASES.items():
        item, present = _first(value, aliases)
        if present:
            raw[field] = item
    return _source_spec(raw)


def _source_from(value: Mapping[str, Any]) -> dict[str, Any] | list[dict[str, Any]] | None:
    for key in SOURCE_CONTAINERS:
        if value.get(key) is not None:
            return _source_spec(value[key])
    return _direct_source(value)


def _concrete_source(source: Any) -> bool:
    """Whether gold names an independently reviewable source location.

    A receipt id by itself is runtime state and cannot make a gold source
    independently reviewable.  Gold must identify a document (or locator)
    and at least one coordinate that a reviewer can inspect.
    """

    if isinstance(source, list):
        return any(_concrete_source(item) for item in source)
    if not isinstance(source, Mapping):
        return False
    has_identity = any(source.get(field) not in (None, "") for field in SOURCE_ID_FIELDS)
    has_coordinate = any(source.get(field) not in (None, "") for field in SOURCE_COORDINATE_FIELDS)
    return has_identity and has_coordinate


def _source_identity(source: Mapping[str, Any]) -> set[str]:
    return {
        str(source[field])
        for field in SOURCE_ID_FIELDS
        if source.get(field) not in (None, "")
    }


def _source_has_fine_coordinate(source: Mapping[str, Any]) -> bool:
    return any(source.get(field) not in (None, "") for field in ("cell_id", "row_path", "column_path", "table_id", "source_line"))


def _fact_from(value: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    raw, present = _first(value, FACT_ALIASES["issuer"])
    if present:
        result["issuer"] = _fold(raw).upper()
    raw, present = _first(value, FACT_ALIASES["metric"])
    if present:
        result["metric"] = _identifier(raw)
    raw_period, has_period = _first(value, FACT_ALIASES["period"])
    if has_period:
        result["period"] = _date_text(raw_period)
    raw_end, has_end = _first(value, FACT_ALIASES["period_end"])
    if has_end:
        result["period_end"] = _date_text(raw_end)
    elif has_period and re.fullmatch(r"\d{4}", str(raw_period).strip()):
        result["period_end"] = f"{str(raw_period).strip()}-12-31"
    elif has_period and result.get("period") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", result["period"]):
        # Runtime point lookups may publish the end date under ``period``.
        # Preserve that period while making the equivalent end axis explicit.
        result["period_end"] = result["period"]
    raw, present = _first(value, FACT_ALIASES["period_kind"])
    if present:
        result["period_kind"] = _period_kind(raw)
    raw, present = _first(value, ("kind",))
    if present:
        if _identifier(raw) in PERIOD_KINDS and "period_kind" not in result:
            result["period_kind"] = _period_kind(raw)
        else:
            result["claim_kind"] = _identifier(raw)
    raw, present = _first(value, FACT_ALIASES["claim_kind"])
    if present:
        result["claim_kind"] = _identifier(raw)
    raw, present = _first(value, FACT_ALIASES["operation"])
    if present:
        result["operation"] = _identifier(raw)
    raw, present = _first(value, FACT_ALIASES["scope"])
    if present:
        result["scope"] = _scope(raw)
    raw, present = _first(value, FACT_ALIASES["basis"])
    if present:
        result["basis"] = _identifier(raw)
    raw, present = _first(value, FACT_ALIASES["unit"])
    if present:
        result["unit"] = _unit(raw)
    raw, present = _first(value, FACT_ALIASES["value"])
    if present:
        result["value"] = _decimal(raw)
    source = _source_from(value)
    if source is not None:
        result["source"] = source
    return result


def normalize_fact(value: Mapping[str, Any] | None) -> dict[str, Any]:
    """Normalize a gold goal or a claim without receipt augmentation."""

    return _fact_from(value if isinstance(value, Mapping) else {})


def _receipt_metadata(claim: Mapping[str, Any], evidence: Sequence[Mapping[str, Any]] | None) -> list[Mapping[str, Any]]:
    receipts = {
        str(item.get("evidence_id")): item
        for item in (evidence or ())
        if isinstance(item, Mapping) and item.get("evidence_id") is not None
    }
    ids = claim.get("evidence_ids")
    if not isinstance(ids, (list, tuple)):
        ids = [ids] if ids is not None else []
    metadata: list[Mapping[str, Any]] = []
    for raw_id in ids:
        receipt = receipts.get(str(raw_id))
        if isinstance(receipt, Mapping) and isinstance(receipt.get("metadata"), Mapping):
            metadata.append(receipt["metadata"])
    return metadata


def _unit_conversion_mismatches(claim: Mapping[str, Any], observed: Mapping[str, Any]) -> list[dict[str, Any]]:
    conversion = claim.get("unit_conversion")
    if conversion is None:
        return []
    if not isinstance(conversion, Mapping):
        return [{"field": "unit_conversion", "stage": "unit_conversion_unverified", "expected": None, "observed": _json(conversion)}]
    source_claim = conversion.get("source_claim")
    factor = _decimal(conversion.get("factor"))
    source_value = None
    source_unit = None
    if isinstance(source_claim, Mapping):
        source_value = _decimal(source_claim.get("value", source_claim.get("value_scaled")))
        source_unit = _unit(source_claim.get("unit"))
    target_unit = _unit(conversion.get("target_unit"))
    mismatches: list[dict[str, Any]] = []
    if source_value is None or source_unit is None or factor is None or target_unit is None:
        mismatches.append({"field": "unit_conversion", "stage": "unit_conversion_unverified", "expected": None, "observed": _json(conversion)})
        return mismatches
    if target_unit != observed.get("unit"):
        mismatches.append({"field": "unit", "stage": "unit_conversion_target_mismatch", "expected": target_unit, "observed": observed.get("unit")})
    declared_source_unit = _unit(conversion.get("source_unit"))
    if declared_source_unit != source_unit:
        mismatches.append({"field": "unit", "stage": "unit_conversion_source_mismatch", "expected": source_unit, "observed": declared_source_unit})
    converted = source_value * factor
    if observed.get("value") is None or converted != observed.get("value"):
        mismatches.append({"field": "value", "stage": "unit_conversion_value_mismatch", "expected": _json(converted), "observed": _json(observed.get("value"))})
    return mismatches


def _normalize_claim(claim: Mapping[str, Any], evidence: Sequence[Mapping[str, Any]] | None) -> tuple[dict[str, Any], list[str]]:
    """Augment missing semantic fields from bound receipts, never overwrite."""

    observed = _fact_from(claim)
    metadata = [_fact_from(item) for item in _receipt_metadata(claim, evidence)]
    conflicts: list[str] = []
    for field in FACT_FIELDS:
        if field in observed:
            values = [item[field] for item in metadata if field in item]
            if values and any(item != observed[field] for item in values) and not (
                field == "unit"
                and isinstance(claim.get("unit_conversion"), Mapping)
                and _unit(claim.get("unit_conversion", {}).get("target_unit")) == observed.get("unit")
            ):
                conflicts.append(field)
            continue
        values = [item[field] for item in metadata if field in item]
        if values and all(item == values[0] for item in values):
            observed[field] = values[0]
        elif len(set(map(repr, values))) > 1:
            conflicts.append(field)
    return observed, sorted(set(conflicts))


def _source_candidates(claim: Mapping[str, Any], evidence: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    receipts = {
        str(item.get("evidence_id")): item
        for item in (evidence or ())
        if isinstance(item, Mapping) and item.get("evidence_id") is not None
    }
    ids = claim.get("evidence_ids")
    if not isinstance(ids, (list, tuple)):
        ids = [ids] if ids is not None else []
    candidates: list[dict[str, Any]] = []
    for raw_id in ids:
        evidence_id = str(raw_id)
        receipt = receipts.get(evidence_id)
        if receipt is None:
            continue
        metadata = receipt.get("metadata") if isinstance(receipt, Mapping) else None
        if not isinstance(metadata, Mapping):
            continue
        # Source identity and coordinates come from the bound receipt only.
        # Claim-level source fields may be checked for consistency below, but
        # must never manufacture a reviewable source when the receipt omits it.
        receipt_source = _direct_source(metadata)
        if receipt_source:
            receipt_source["evidence_id"] = evidence_id
            candidates.append(receipt_source)
    return candidates


def _claim_source_consistent(claim: Mapping[str, Any], candidate: Mapping[str, Any]) -> bool:
    """Check optional claim source hints without treating them as evidence."""

    direct = _direct_source(claim)
    if not direct:
        return True
    return _source_matches(direct, candidate)


def _source_matches(expected: Mapping[str, Any], actual: Mapping[str, Any]) -> bool:
    for field, value in expected.items():
        if field == "exclusive":
            continue
        observed = actual.get(field)
        if field in {"row_path", "column_path"}:
            observed = _path(observed)
        elif field in {"page_start", "page_end", "source_line"}:
            try:
                observed = int(observed)
            except (TypeError, ValueError):
                pass
        elif observed is not None:
            observed = _fold(observed)
        if observed != value:
            return False
    return True


def _source_evaluate(
    goal_source: Any,
    claim: Mapping[str, Any],
    evidence: Sequence[Mapping[str, Any]] | None,
) -> tuple[bool, str, list[dict[str, Any]]]:
    """Return strict source match plus a reviewable source status.

    A source coordinate mismatch can still accompany a factually correct
    claim: the same statement may repeat in a note or another table.  Keep
    that case visible as ``needs_review`` so it is not silently converted to
    a financial failure.  A different document identity is also a review gap
    unless gold explicitly marks its source as exclusive.
    """

    if goal_source is None:
        return True, "unconstrained", []
    candidates = _source_candidates(claim, evidence)
    if not candidates:
        return False, "missing", []
    # A forged or stale claim-level coordinate cannot override the receipt.
    # Keep the bound receipt in the diagnostic candidates so callers can see
    # the source that needs adjudication.
    consistent_candidates = [candidate for candidate in candidates if _claim_source_consistent(claim, candidate)]
    if not consistent_candidates:
        return False, "mismatch", candidates
    candidates = consistent_candidates
    alternatives = goal_source if isinstance(goal_source, list) else [goal_source]
    expected_maps = [item for item in alternatives if isinstance(item, Mapping)]
    matching_expected = [
        expected
        for expected in expected_maps
        if any(_source_matches(expected, candidate) for candidate in candidates)
    ]
    if matching_expected:
        # A document/page anchor is useful for review, but it is not a
        # strict source grade when gold deliberately lacks a checked row,
        # column, table, line, or cell coordinate.
        if any(_source_has_fine_coordinate(expected) for expected in matching_expected):
            return True, "matched", candidates
        return False, "needs_review", candidates

    # When the receipt identifies the same document but a different row,
    # column, or repeated note, the fact remains eligible for manual source
    # adjudication.  Do not call it a wrong value or wrong metric.
    for expected in expected_maps:
        expected_ids = _source_identity(expected)
        if not expected_ids:
            continue
        if any(expected_ids & _source_identity(candidate) for candidate in candidates):
            return False, "needs_review", candidates
        # An independently reviewed PDF is often named by URL/file while the
        # corpus receipt exposes only its content-version id.  That mapping
        # is a source-review task, not evidence that the fact is wrong.
        if (
            "document_version_id" not in expected
            and (expected.get("source_file") or str(expected.get("source_locator", "")).startswith(("http://", "https://")))
        ):
            return False, "needs_review", candidates
        if expected.get("exclusive") is True:
            return False, "mismatch", candidates
    # A different corpus document may still be a legitimate independently
    # reviewed PDF/content mapping.  Unless gold explicitly marks its source
    # as exclusive, keep this as a source-review gap rather than a fact error.
    return False, "needs_review", candidates


def _source_match(goal_source: Any, claim: Mapping[str, Any], evidence: Sequence[Mapping[str, Any]] | None) -> tuple[bool, str]:
    """Compatibility wrapper for callers that only need the strict stage."""

    matched, status, _candidates = _source_evaluate(goal_source, claim, evidence)
    if matched:
        return True, ""
    return False, {"missing": "source_missing", "needs_review": "source_needs_review"}.get(status, "source_coordinate_mismatch")


def _period_year(value: Any) -> str | None:
    text = _date_text(value)
    match = re.match(r"^(\d{4})(?:-|$)", text or "")
    return match.group(1) if match else None


def _period_matches(expected: Any, observed: Any, observed_fact: Mapping[str, Any]) -> bool:
    if expected == observed:
        return True
    if expected is None or observed is None:
        return False
    expected_text, observed_text = str(expected), str(observed)
    if re.fullmatch(r"\d{4}", expected_text):
        return _period_year(observed_text) == expected_text or _period_year(observed_fact.get("period_end")) == expected_text
    if re.fullmatch(r"\d{4}", observed_text):
        return _period_year(expected_text) == observed_text or _period_year(observed_fact.get("period_end")) == observed_text
    if {expected_text, observed_text}.issubset({"fy", "annual", "year", "yearly"}):
        return True
    return False


def _operand_with_binding(
    operand: Mapping[str, Any],
    index: int,
    claim: Mapping[str, Any],
) -> dict[str, Any]:
    """Attach the corresponding top-level receipt when an operand omits ids.

    Published derived claims commonly keep the two operand facts inline while
    putting their receipt ids on the derived claim.  The positional fallback
    is deliberately narrow: an operand can inherit only its corresponding
    top-level id, and never a source coordinate from the claim itself.
    """

    result = dict(operand)
    own_ids = result.get("evidence_ids")
    if own_ids:
        return result
    claim_ids = claim.get("evidence_ids")
    if isinstance(claim_ids, (list, tuple)) and index < len(claim_ids):
        result["evidence_ids"] = [claim_ids[index]]
    return result


def _arithmetic_value(operation: str, values: Sequence[Decimal]) -> tuple[Decimal | None, str | None]:
    if len(values) != 2:
        return None, "operand_count"
    left, right = values
    if operation == "difference":
        return left - right, None
    if operation == "percentage_change":
        if right == 0:
            return None, "division_by_zero"
        return (left - right) / right * Decimal("100"), None
    if operation == "ratio":
        if right == 0:
            return None, "division_by_zero"
        return left / right, None
    if operation == "sum":
        return left + right, None
    if operation == "average":
        return (left + right) / Decimal("2"), None
    return None, "unsupported_operation"


def _derived_goal_check(
    goal: Mapping[str, Any],
    claim: Mapping[str, Any],
    evidence: Sequence[Mapping[str, Any]] | None,
) -> dict[str, Any]:
    """Validate an explicitly gold-described derived result and its inputs."""

    expected = _fact_from(goal)
    observed = _fact_from(claim)
    expected_operation = expected.get("operation")
    observed_operation = observed.get("operation")
    arithmetic_goal = expected_operation in DERIVED_OPERATIONS
    arithmetic_claim = observed_operation in DERIVED_OPERATIONS
    if not arithmetic_goal and not arithmetic_claim:
        return {"mismatches": [], "operand_results": [], "status": "not_applicable"}

    mismatches: list[dict[str, Any]] = []
    if arithmetic_claim and not arithmetic_goal:
        mismatches.append({
            "field": "operation",
            "stage": "derived_operation_unexpected",
            "expected": None,
            "observed": observed_operation,
        })
        return {"mismatches": mismatches, "operand_results": [], "status": "ungraded"}
    if not arithmetic_claim:
        # The normal FACT_FIELDS comparison reports operation_mismatch.  This
        # stage makes the arithmetic contract explicit for diagnostics.
        mismatches.append({
            "field": "operation",
            "stage": "derived_operation_missing",
            "expected": expected_operation,
            "observed": observed_operation,
        })
        return {"mismatches": mismatches, "operand_results": [], "status": "missing"}

    expected_operands = goal.get("operands") or goal.get("operand_goals")
    actual_operands = claim.get("operands")
    if not isinstance(expected_operands, (list, tuple)) or len(expected_operands) != 2:
        mismatches.append({
            "field": "operands",
            "stage": "derived_operands_ungraded",
            "expected": "two independently gold-described operands",
            "observed": _json(expected_operands),
        })
        return {"mismatches": mismatches, "operand_results": [], "status": "ungraded"}
    if not isinstance(actual_operands, (list, tuple)) or len(actual_operands) != 2 or not all(isinstance(item, Mapping) for item in actual_operands):
        mismatches.append({
            "field": "operands",
            "stage": "derived_operands_unverified",
            "expected": 2,
            "observed": _json(actual_operands),
        })
        return {"mismatches": mismatches, "operand_results": [], "status": "invalid"}

    operand_results: list[dict[str, Any]] = []
    values: list[Decimal] = []
    for index, (expected_operand, actual_operand) in enumerate(zip(expected_operands, actual_operands)):
        if not isinstance(expected_operand, Mapping):
            operand_result = {
                "matched": False,
                "stages": ["derived_operand_gold_incomplete"],
                "operand_index": index,
            }
        else:
            bound_operand = _operand_with_binding(actual_operand, index, claim)
            operand_result = match_goal(expected_operand, bound_operand, evidence)
            operand_result = dict(operand_result)
            operand_result["operand_index"] = index
            # An independently grounded calculation cannot use an operand
            # whose receipt is missing, repeated elsewhere, or source-ungraded.
            if not operand_result.get("matched"):
                for stage in operand_result.get("stages", []):
                    mismatches.append({
                        "field": "operands",
                        "stage": f"derived_operand_{stage}",
                        "operand_index": index,
                        "expected": operand_result.get("expected"),
                        "observed": operand_result.get("observed"),
                    })
        operand_results.append(operand_result)
        actual_value = _decimal(actual_operand.get("value"))
        if actual_value is None:
            mismatches.append({
                "field": "operands",
                "stage": "derived_operand_value_invalid",
                "operand_index": index,
                "expected": None,
                "observed": _json(actual_operand.get("value")),
            })
        else:
            values.append(actual_value)

    if len(values) == 2:
        calculated, error = _arithmetic_value(str(expected_operation), values)
        if error:
            mismatches.append({
                "field": "value",
                "stage": f"derived_arithmetic_{error}",
                "expected": _json(expected.get("value")),
                "observed": _json(observed.get("value")),
            })
        tolerance = _decimal(goal.get("value_tolerance") or goal.get("tolerance"))
        gold_value = expected.get("value")
        if gold_value is None or (tolerance is None and calculated != gold_value) or (tolerance is not None and abs(calculated - gold_value) > tolerance):
            mismatches.append({
                "field": "value",
                "stage": "derived_gold_value_mismatch",
                "expected": _json(gold_value),
                "observed": _json(calculated),
            })
        if (tolerance is None and calculated != observed.get("value")) or (tolerance is not None and (observed.get("value") is None or abs(calculated - observed.get("value")) > tolerance)):
            mismatches.append({
                "field": "value",
                "stage": "derived_calculated_value_mismatch",
                "expected": _json(calculated),
                "observed": _json(observed.get("value")),
            })
    return {
        "mismatches": mismatches,
        "operand_results": operand_results,
        "status": "matched" if not mismatches else "failed",
    }


def match_goal(goal: Mapping[str, Any], claim: Mapping[str, Any], evidence: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Compare one goal with one claim and return field-level stages."""

    expected = _fact_from(goal if isinstance(goal, Mapping) else {})
    observed, conflicts = _normalize_claim(claim if isinstance(claim, Mapping) else {}, evidence)
    fact_mismatches: list[dict[str, Any]] = []
    metadata_mismatches: list[dict[str, Any]] = []
    for field in FACT_FIELDS:
        if field not in expected:
            continue
        if field == "period":
            same = _period_matches(expected[field], observed.get(field), observed)
        elif field == "value":
            same = expected[field] is not None and expected[field] == observed.get(field)
        else:
            same = field in observed and expected[field] == observed[field]
        if not same:
            item = {"field": field, "stage": f"{field}_{'missing' if field not in observed else 'mismatch'}", "expected": _json(expected.get(field)), "observed": _json(observed.get(field))}
            (metadata_mismatches if field not in observed and field in METADATA_FIELDS else fact_mismatches).append(item)
    if conflicts:
        fact_mismatches.append({"field": "binding", "stage": "receipt_metadata_conflict", "expected": None, "observed": conflicts})
    reference_only = bool(claim.get("reference_only")) or _identifier(claim.get("answer_role")) in {"support", "supporting", "reference", "reference_only"} or _identifier(claim.get("claim_role")) in {"support", "supporting", "reference", "reference_only"}
    if reference_only and expected.get("claim_kind") not in {"support", "supporting", "reference", "reference_only"}:
        fact_mismatches.append({"field": "claim_role", "stage": "reference_only_claim", "expected": expected.get("claim_kind", "direct"), "observed": "reference_only"})
    derived = _derived_goal_check(goal if isinstance(goal, Mapping) else {}, claim if isinstance(claim, Mapping) else {}, evidence)
    fact_mismatches.extend(derived.get("mismatches", []))
    conversion_mismatches = _unit_conversion_mismatches(claim if isinstance(claim, Mapping) else {}, observed)
    fact_mismatches.extend(conversion_mismatches)
    source_ok, source_status, source_candidates = _source_evaluate(expected.get("source"), claim, evidence)
    source_mismatches: list[dict[str, Any]] = []
    if not source_ok:
        source_stage = {
            "missing": "source_missing",
            "needs_review": "source_needs_review",
            "mismatch": "source_coordinate_mismatch",
        }[source_status]
        source_mismatches.append({"field": "source", "stage": source_stage, "expected": _json(expected.get("source")), "observed": _json(source_candidates)})
    mismatches = fact_mismatches + metadata_mismatches + source_mismatches
    return {
        "matched": not mismatches,
        "fact_matched": not fact_mismatches,
        "source_matched": source_ok,
        "source_status": source_status,
        "source_grade": {
            "unconstrained": "not_applicable",
            "matched": "matched",
            "missing": "source_ungraded",
            "needs_review": "source_ungraded",
            "mismatch": "mismatch",
        }[source_status],
        "goal_id": goal.get("goal_id") or goal.get("id"),
        "mismatches": mismatches,
        "fact_mismatches": fact_mismatches,
        "metadata_mismatches": metadata_mismatches,
        "source_mismatches": source_mismatches,
        "derived_status": derived.get("status", "not_applicable"),
        "operand_results": derived.get("operand_results", []),
        "unit_conversion_mismatches": conversion_mismatches,
        "stages": [item["stage"] for item in mismatches],
        "fact_stages": [item["stage"] for item in fact_mismatches],
        "metadata_stages": [item["stage"] for item in metadata_mismatches],
        "expected": _json(expected),
        "observed": _json(observed),
    }


def _goal_key(goal: Mapping[str, Any]) -> str:
    return repr(_json(_fact_from(goal)))


def _specificity(goal: Mapping[str, Any]) -> int:
    normalized = _fact_from(goal)
    return sum(field in normalized for field in FACT_FIELDS) + (5 if "source" in normalized else 0)


def score_goals(goals: Sequence[Mapping[str, Any]] | None, claims: Sequence[Mapping[str, Any]] | None, evidence: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Score goals independently with one-to-one claim assignment."""

    goals = [dict(item) for item in (goals or ()) if isinstance(item, Mapping)]
    claims = [dict(item) for item in (claims or ()) if isinstance(item, Mapping)]
    accepted = [
        (index, item)
        for index, item in enumerate(claims)
        if _identifier(item.get("status") or "accepted") == "accepted"
    ]
    comparisons = {(goal_index, claim_index): match_goal(goal, claim, evidence) for goal_index, goal in enumerate(goals) for claim_index, claim in accepted}

    def assign(predicate) -> dict[int, int]:
        assigned: dict[int, int] = {}

        def augment(goal_index: int, visited: set[int]) -> bool:
            candidates = [
                claim_index
                for claim_index, _claim in accepted
                if predicate(comparisons[(goal_index, claim_index)])
            ]
            for claim_index in candidates:
                if claim_index in visited:
                    continue
                visited.add(claim_index)
                prior = assigned.get(claim_index)
                if prior is None or augment(prior, visited):
                    assigned[claim_index] = goal_index
                    return True
            return False

        for goal_index in sorted(range(len(goals)), key=lambda index: (-_specificity(goals[index]), index)):
            augment(goal_index, set())
        return {goal_index: claim_index for claim_index, goal_index in assigned.items()}

    strict_goal_to_claim = assign(lambda comparison: comparison["matched"])
    fact_goal_to_claim = assign(lambda comparison: comparison["fact_matched"])
    results: list[dict[str, Any]] = []
    stages: Counter[str] = Counter()
    for goal_index, goal in enumerate(goals):
        goal_id = str(goal.get("goal_id") or goal.get("id") or f"goal-{goal_index + 1}")
        claim_index = strict_goal_to_claim.get(goal_index)
        fact_claim_index = fact_goal_to_claim.get(goal_index)
        if claim_index is not None:
            result = dict(comparisons[(goal_index, claim_index)])
            result.update({"goal_id": goal_id, "goal_index": goal_index, "claim_index": claim_index, "status": "matched"})
        else:
            candidates = [comparisons[(goal_index, index)] for index, _claim in accepted]
            candidates.sort(key=lambda item: (len(item["mismatches"]), item["stages"]))
            nearest = candidates[0] if candidates else None
            mismatch_stages = list(nearest["stages"]) if nearest else ["claim_missing"]
            mismatches = list(nearest["mismatches"]) if nearest else [{"field": "claim", "stage": "claim_missing", "expected": _json(_fact_from(goal)), "observed": None}]
            if nearest is not None and not mismatch_stages:
                mismatch_stages = ["claim_reused_or_duplicate_goal"]
                mismatches = [{"field": "claim", "stage": mismatch_stages[0], "expected": _json(_fact_from(goal)), "observed": None}]
            for stage in mismatch_stages:
                stages[stage] += 1
            result = {
                "goal_id": goal_id,
                "goal_index": goal_index,
                "claim_index": None,
                "status": "unmatched",
                "mismatches": mismatches,
                "stages": mismatch_stages,
                "expected": _json(_fact_from(goal)),
                "observed": _json(nearest.get("observed") if nearest else None),
                "fact_matched": False,
                "source_matched": False,
                "source_status": nearest.get("source_status", "missing") if nearest else "missing",
                "source_grade": nearest.get("source_grade", "source_ungraded") if nearest else "source_ungraded",
                "metadata_mismatches": list(nearest.get("metadata_mismatches", [])) if nearest else [],
            }
        result["fact_claim_index"] = fact_claim_index
        result["fact_status"] = "matched" if fact_claim_index is not None else "unmatched"
        if fact_claim_index is not None:
            fact_comparison = comparisons[(goal_index, fact_claim_index)]
            result["fact_matched"] = True
            result["fact_mismatches"] = fact_comparison.get("fact_mismatches", [])
            result["metadata_mismatches"] = fact_comparison.get("metadata_mismatches", [])
            result["source_matched"] = fact_comparison.get("source_matched", False)
            result["source_status"] = fact_comparison.get("source_status", "missing")
            result["source_grade"] = fact_comparison.get("source_grade", "source_ungraded")
        elif "fact_mismatches" not in result:
            result["fact_mismatches"] = list(result.get("mismatches", []))
        if result.get("source_status") == "needs_review":
            stages["source_needs_review"] += 1
        elif result.get("source_status") == "missing":
            stages["source_missing"] += 1
        results.append(result)
    goal_ids = [str(goal.get("goal_id") or goal.get("id") or f"goal-{index + 1}") for index, goal in enumerate(goals)]
    duplicate_ids = sorted(item for item, count in Counter(goal_ids).items() if count > 1)
    duplicate_keys = [item for item, count in Counter(_goal_key(goal) for goal in goals).items() if count > 1]
    if duplicate_ids:
        stages["duplicate_goal_id"] += len(duplicate_ids)
    if duplicate_keys:
        stages["duplicate_goal"] += len(duplicate_keys)
    unmatched_claims = [index for index, _claim in accepted if index not in strict_goal_to_claim.values()]
    fact_unmatched_claims = [index for index, _claim in accepted if index not in fact_goal_to_claim.values()]
    strict_matched = sum(item["status"] == "matched" for item in results)
    fact_matched = sum(item.get("fact_status") == "matched" for item in results)
    source_matched = sum(item.get("fact_status") == "matched" and item.get("source_matched") for item in results)
    return {
        "goal_count": len(goals),
        "accepted_claim_count": len(accepted),
        "matched_goal_count": strict_matched,
        "unmatched_goal_count": len(goals) - strict_matched,
        "fact_matched_goal_count": fact_matched,
        "fact_unmatched_goal_count": len(goals) - fact_matched,
        "source_matched_goal_count": source_matched,
        "source_unmatched_goal_count": len(goals) - source_matched,
        "source_needs_review_goal_count": sum(item.get("source_status") == "needs_review" for item in results),
        "source_missing_goal_count": sum(item.get("source_status") == "missing" for item in results),
        "source_ungraded_goal_count": sum(item.get("source_status") in {"missing", "needs_review"} for item in results),
        "metadata_ungraded_goal_count": sum(bool(item.get("metadata_mismatches")) for item in results),
        "goal_results": results,
        "stage_counts": dict(sorted(stages.items())),
        "duplicate_goal_ids": duplicate_ids,
        "duplicate_goal_count": len(duplicate_ids),
        "duplicate_goal_keys": duplicate_keys,
        "unmatched_claim_indices": unmatched_claims,
        "unmatched_claim_count": len(unmatched_claims),
        "fact_unmatched_claim_indices": fact_unmatched_claims,
        "fact_unmatched_claim_count": len(fact_unmatched_claims),
        "all_goals_matched": bool(goals) and strict_matched == len(goals),
        "all_facts_matched": bool(goals) and fact_matched == len(goals),
    }


def _expected_operation(case: Mapping[str, Any]) -> str | None:
    raw = case.get("gold") if isinstance(case, Mapping) else None
    if isinstance(raw, Mapping) and raw.get("expected_operation") is not None:
        return _identifier(raw.get("expected_operation"))
    if isinstance(case, Mapping) and case.get("expected_operation") is not None:
        return _identifier(case.get("expected_operation"))
    return None


def _operation_contract(
    case: Mapping[str, Any],
    goals: Sequence[Mapping[str, Any]],
    scored: Mapping[str, Any],
) -> dict[str, Any]:
    """Check a gold-declared comparison/calculation obligation."""

    operation = _expected_operation(case)
    if operation is None:
        return {"expected_operation": None, "status": "not_applicable", "stages": []}
    results = scored.get("goal_results") or []
    if operation == "comparison":
        # A comparison is discharged by independently matched facts.  Two
        # arbitrary numeric claims cannot satisfy a one-goal or duplicate gold.
        if len(goals) < 2:
            return {
                "expected_operation": operation,
                "status": "ungraded",
                "stages": ["comparison_gold_incomplete"],
            }
        matched = sum(item.get("status") == "matched" for item in results)
        if matched < 2:
            return {
                "expected_operation": operation,
                "status": "failed",
                "stages": ["comparison_goals_unmatched"],
            }
        return {"expected_operation": operation, "status": "matched", "stages": []}

    derived_indices = {
        index
        for index, goal in enumerate(goals)
        if _fact_from(goal).get("operation") == operation
    }
    if operation in DERIVED_OPERATIONS and not derived_indices:
        return {
            "expected_operation": operation,
            "status": "ungraded",
            "stages": ["derived_gold_missing"],
        }
    if not derived_indices:
        return {
            "expected_operation": operation,
            "status": "ungraded",
            "stages": ["operation_gold_missing"],
        }
    if not any(
        item.get("goal_index") in derived_indices and item.get("status") == "matched"
        for item in results
    ):
        return {
            "expected_operation": operation,
            "status": "failed",
            "stages": ["derived_goal_unmatched"],
        }
    return {"expected_operation": operation, "status": "matched", "stages": []}


def _gold(case: Mapping[str, Any]) -> tuple[str, list[dict[str, Any]], bool | None, str | None, str | None]:
    case = case if isinstance(case, Mapping) else {}
    answerable = case.get("answerable") if isinstance(case.get("answerable"), bool) else None
    source_review = case.get("source_review")
    level = case.get("gold_level")
    raw = case.get("gold")
    if isinstance(raw, Mapping):
        answerable = raw.get("answerable") if isinstance(raw.get("answerable"), bool) else answerable
        source_review = raw.get("source_review") or source_review
        level = raw.get("level") or level
        raw = raw.get("goals")
        if raw is None:
            return ("graded" if answerable is False else "missing"), [], answerable, str(source_review) if source_review else None, str(level) if level else None
    elif raw is None:
        for key in ("goals", "expected_goals"):
            if key in case:
                raw = case[key]
                break
    if raw is not None:
        if not isinstance(raw, (list, tuple)):
            raw = [raw] if isinstance(raw, Mapping) else []
        goals = [dict(item) for item in raw if isinstance(item, Mapping)]
        return ("graded" if goals or answerable is False else "missing"), goals, answerable, str(source_review) if source_review else None, str(level) if level else None
    if case.get("expected_verified_value") is not None:
        return "weak_baseline", [], answerable, str(source_review) if source_review else None, str(level) if level else None
    return "ungraded", [], answerable, str(source_review) if source_review else None, str(level) if level else None


def _goal_answerable(goal: Mapping[str, Any], default: bool | None) -> bool:
    return goal["answerable"] if isinstance(goal.get("answerable"), bool) else (True if default is None else default)


def _legacy_unit(case: Mapping[str, Any]) -> str:
    if case.get("expected_unit") is not None:
        return str(case["expected_unit"])
    return {"Q011": "billion VND", "Q012": "million VND"}.get(str(case.get("id") or ""), "VND")


def score_legacy_value(case: Mapping[str, Any], claims: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    if case.get("expected_verified_value") is None:
        return None
    expected, expected_unit = _decimal(case.get("expected_verified_value")), _unit(_legacy_unit(case))
    candidates = []
    for index, claim in enumerate(claims or ()):
        if not isinstance(claim, Mapping) or str(claim.get("status") or "accepted") != "accepted":
            continue
        normalized = _fact_from(claim)
        candidates.append({"claim_index": index, "value": _json(normalized.get("value")), "unit": normalized.get("unit"), "matches_value": expected is not None and normalized.get("value") == expected, "matches_unit": normalized.get("unit") == expected_unit})
    matched = any(item["matches_value"] and item["matches_unit"] for item in candidates)
    return {"status": "pass" if matched else "fail", "expected_value": _json(expected), "expected_unit": expected_unit, "matched": matched, "candidates": candidates, "level": "weak_baseline", "limitation": "Value and unit only; issuer, metric, period, basis, scope, and source are not independently checked."}


def score_case_gold(case: Mapping[str, Any], answer: Mapping[str, Any] | None, evidence: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Score explicit gold and expose weak/ungraded status separately."""

    case = case if isinstance(case, Mapping) else {}
    answer = answer if isinstance(answer, Mapping) else {}
    claims = answer.get("claims") if isinstance(answer.get("claims"), list) else []
    status, goals, answerable, source_review, level = _gold(case)
    if status == "weak_baseline":
        legacy = score_legacy_value(case, claims)
        return {"gold_status": status, "gold_level": "weak_baseline", "gold_level_declared": level, "source_review": source_review, "answerable": answerable, "goal_count": 0, "matched_goal_count": 0, "unmatched_goal_count": 0, "strong_financial_pass": False, "legacy_baseline": legacy, "legacy_baseline_pass": bool(legacy and legacy["matched"]), "goal_results": [], "stage_counts": {}}
    if status in {"ungraded", "missing"}:
        return {"gold_status": status, "gold_level": "none" if status == "ungraded" else "missing", "gold_level_declared": level, "source_review": source_review, "answerable": answerable, "goal_count": 0, "matched_goal_count": 0, "unmatched_goal_count": 0, "strong_financial_pass": False, "legacy_baseline": None, "legacy_baseline_pass": None, "goal_results": [], "stage_counts": {"gold_missing": 1} if status == "missing" else {}}

    scored = score_goals(goals, claims, evidence)
    operation_contract = _operation_contract(case, goals, scored)
    operation_stages = operation_contract.get("stages") or []
    stage_counts = dict(scored.get("stage_counts") or {})
    for stage in operation_stages:
        stage_counts[stage] = stage_counts.get(stage, 0) + 1
    answerable_goals = [index for index, goal in enumerate(goals) if _goal_answerable(goal, answerable)]
    matched = {item["goal_index"] for item in scored["goal_results"] if item["status"] == "matched"}
    answerable_matched = sum(index in matched for index in answerable_goals)
    normalized_goals = [_fact_from(goal) for goal in goals]
    complete = all(
        {"issuer", "metric", "period_kind", "scope", "unit", "value", "source"}.issubset(item)
        and ("period" in item or "period_end" in item)
        and _concrete_source(item.get("source"))
        and (item.get("operation") is not None or item.get("claim_kind") not in {"derived", "calculation"})
        and (
            item.get("operation") not in DERIVED_OPERATIONS
            or isinstance(goals[index].get("operands") or goals[index].get("operand_goals"), (list, tuple))
            and len(goals[index].get("operands") or goals[index].get("operand_goals")) == 2
        )
        for index, item in enumerate(normalized_goals)
    )
    independent_level = _identifier(level) in {"independent", "strong", "reviewed"}
    independent_provenance = independent_level and bool(str(source_review or "").strip())
    strong = bool(
        goals
        and complete
        and independent_provenance
        and scored["all_goals_matched"]
        and operation_contract.get("status") in {"matched", "not_applicable"}
        and not scored["duplicate_goal_count"]
        and not scored["duplicate_goal_keys"]
        and answerable is not False
    )
    return {
        **scored,
        "gold_status": status,
        "gold_level": "independent" if complete and independent_provenance else "incomplete",
        "source_review": source_review,
        "gold_level_declared": level,
        "independent_provenance": independent_provenance,
        "expected_operation": operation_contract.get("expected_operation"),
        "operation_status": operation_contract.get("status"),
        "operation_stages": operation_stages,
        "stage_counts": stage_counts,
        "answerable": answerable,
        "answerable_goal_count": len(answerable_goals),
        "answerable_matched_goal_count": answerable_matched,
        "answerable_fact_matched_goal_count": sum(index in {item["goal_index"] for item in scored["goal_results"] if item.get("fact_status") == "matched"} for index in answerable_goals),
        "answerable_goal_completion": answerable_matched / len(answerable_goals) if answerable_goals else None,
        "answerable_fact_completion": (
            sum(index in {item["goal_index"] for item in scored["goal_results"] if item.get("fact_status") == "matched"} for index in answerable_goals) / len(answerable_goals)
            if answerable_goals else None
        ),
        "complete_gold": complete,
        "strong_financial_pass": strong,
        "legacy_baseline": None,
        "legacy_baseline_pass": None,
    }
