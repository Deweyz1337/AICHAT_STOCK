"""Strict offline comparison for immutable, recorded R4 research results.

This module deliberately does not call a model, open source packages, re-check
source rights, or assess prose.  It compares a recorded structured result to a
provenance-bearing gold case and keeps those limits explicit in every report.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re


GOLD_CASE_SCHEMA = "r4-evaluation-gold/v1"
RECORDED_CASE_SCHEMA = "r4-recorded-result/v1"
GOLD_SET_SCHEMA = "r4-evaluation-gold-set/v1"
RECORDED_SET_SCHEMA = "r4-recorded-result-set/v1"
REPORT_SCHEMA = "r4-recorded-evaluation-report/v1"
OBJECTIVES = frozenset({
    "dividends_paid",
    "repayments_of_borrowings",
    "margin_lending",
    "net_revenue",
    "total_assets",
})
PERIOD_KIND_BY_OBJECTIVE = {
    "dividends_paid": "year",
    "repayments_of_borrowings": "year",
    "margin_lending": "instant",
    "net_revenue": "year",
    "total_assets": "instant",
}
MAX_CASES = 256
MAX_CLAIMS = 64
MAX_EVIDENCE_REFS = 128
MAX_INPUT_BYTES = 4 * 1024 * 1024
PROVENANCE_CLASSES = frozenset({
    "diagnostic_exposed",
    "independent_holdout_self_declared",
    "fixture_self_check",
})
QUALITY_LIMITS = {
    "model_quality": "NOT_RUN",
    "independent_holdout_acceptance": "NOT_RUN",
    "rights_current": "NOT_RUN",
}
UNSUPPORTED_FEATURES = {
    "prose": "NOT_RUN",
    "causal": "NOT_RUN",
    "outlook": "NOT_RUN",
    "provider": "NOT_RUN",
    "latency": "NOT_RUN",
}


class EvaluationInputError(ValueError):
    """An input does not match the strict offline-evaluation contract."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvaluationInputError(message)


def _object(value, label: str) -> dict:
    _require(type(value) is dict, f"{label} must be an object")
    return value


def _keys(value: dict, expected: set[str], label: str) -> None:
    actual = set(value)
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    _require(not missing and not extra,
             f"{label} keys invalid; missing={missing}, extra={extra}")


def _string(value, label: str, *, pattern: str | None = None) -> str:
    _require(type(value) is str and bool(value) and value == value.strip(),
             f"{label} must be a non-empty trimmed string")
    if pattern is not None:
        _require(re.fullmatch(pattern, value) is not None, f"{label} has invalid format")
    return value


def _iso_date(value, label: str) -> str:
    value = _string(value, label, pattern=r"\d{4}-\d{2}-\d{2}")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise EvaluationInputError(f"{label} is not a calendar date") from exc
    _require(parsed.isoformat() == value, f"{label} is not canonical ISO date")
    return value


def _decimal(value, label: str) -> Decimal:
    value = _string(value, label, pattern=r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise EvaluationInputError(f"{label} is not a decimal string") from exc
    _require(number.is_finite(), f"{label} must be finite")
    return number


def _unique_strings(value, label: str, *, pattern: str | None = None) -> list[str]:
    _require(type(value) is list, f"{label} must be an array")
    strings = [_string(item, f"{label}[{index}]", pattern=pattern)
               for index, item in enumerate(value)]
    _require(len(strings) == len(set(strings)), f"{label} contains duplicates")
    return strings


def _context(value, label: str, *, strict_source_axes: bool = True) -> dict:
    fields = {
        "objective_id", "entity_id", "period_start", "period_end",
        "period_kind", "as_of", "scope", "unit", "metric_semantics",
    }
    context = _object(value, label)
    _keys(context, fields, label)
    objective = _string(context["objective_id"], f"{label}.objective_id")
    _require(objective in OBJECTIVES, f"{label}.objective_id is unsupported")
    entity = _string(context["entity_id"], f"{label}.entity_id",
                      pattern=r"[A-Z0-9][A-Z0-9.-]{0,15}")
    start = _iso_date(context["period_start"], f"{label}.period_start")
    end = _iso_date(context["period_end"], f"{label}.period_end")
    kind = _string(context["period_kind"], f"{label}.period_kind")
    if kind == "year":
        _require(start[:4] == end[:4] and start.endswith("-01-01") and end.endswith("-12-31"),
                 f"{label} annual period must span one calendar year")
    elif kind == "instant":
        _require(start == end, f"{label} instant period must have identical endpoints")
    else:
        raise EvaluationInputError(f"{label}.period_kind is unsupported")
    as_of = _iso_date(context["as_of"], f"{label}.as_of")
    scope = _string(context["scope"], f"{label}.scope")
    unit = _string(context["unit"], f"{label}.unit")
    _require(scope in {"consolidated", "parent"}, f"{label}.scope is unsupported")
    _require(re.fullmatch(r"[A-Z][A-Z0-9._/-]{0,15}", unit) is not None,
             f"{label}.unit has invalid format")
    semantics = _string(context["metric_semantics"], f"{label}.metric_semantics")
    if strict_source_axes:
        _require(kind == PERIOD_KIND_BY_OBJECTIVE[objective],
                 f"{label}.period_kind does not match the objective contract")
        _require(as_of >= end, f"{label}.as_of precedes the end of its period")
        if kind == "instant":
            _require(end.endswith("-12-31"), f"{label} instant period must be a December 31 close")
        _require(scope == "consolidated", f"{label}.scope is outside the v1 source contract")
        _require(unit == "VND", f"{label}.unit is outside the v1 source contract")
        _require(semantics == _semantics_for(objective),
                 f"{label}.metric_semantics does not match the objective contract")
    return context


def _semantics_for(objective: str) -> str:
    return {
        "dividends_paid": "cash_dividends_and_profit_paid_to_owners",
        "repayments_of_borrowings": "loan_principal_repayments",
        "margin_lending": "carrying_amount",
        "net_revenue": "definition_unresolved",
        "total_assets": "closing_total_assets",
    }[objective]


def _evidence(value, label: str) -> dict:
    evidence = _object(value, label)
    _keys(evidence, {"evidence_id", "locator", "source_hash"}, label)
    _string(evidence["evidence_id"], f"{label}.evidence_id",
            pattern=r"[A-Za-z0-9][A-Za-z0-9._:-]{0,159}")
    _string(evidence["locator"], f"{label}.locator")
    _string(evidence["source_hash"], f"{label}.source_hash", pattern=r"[0-9a-f]{64}")
    return evidence


def _evidence_key(evidence: dict) -> tuple[str, str, str]:
    return evidence["evidence_id"], evidence["locator"], evidence["source_hash"]


def _obligations(value, label: str) -> list[str]:
    pattern = r"(?:metric|excerpt):[A-Z0-9][A-Z0-9.-]{0,15}:[a-z0-9_]+"
    return _unique_strings(value, label, pattern=pattern)


def _validate_provenance(value, label: str) -> dict:
    provenance = _object(value, label)
    fields = {
        "classification", "label_basis", "exposure", "preparation_id",
        "preparation_content_hash", "request_hash", "source_policy_hash",
        "preparation_expires_at", "receipt_path", "receipt_sha256",
    }
    _keys(provenance, fields, label)
    classification = _string(provenance["classification"], f"{label}.classification")
    _require(classification in PROVENANCE_CLASSES, f"{label}.classification is unsupported")
    basis = _string(provenance["label_basis"], f"{label}.label_basis")
    _require(basis in {"accepted_receipt", "human_review_self_declared", "synthetic_fixture"},
             f"{label}.label_basis is unsupported")
    exposure = _string(provenance["exposure"], f"{label}.exposure")
    _require(exposure in {"already_exposed", "claimed_independent", "fixture"},
             f"{label}.exposure is unsupported")
    _string(provenance["preparation_id"], f"{label}.preparation_id",
            pattern=r"[A-Za-z0-9][A-Za-z0-9._:-]{0,95}")
    for key in ("preparation_content_hash", "request_hash", "source_policy_hash", "receipt_sha256"):
        _string(provenance[key], f"{label}.{key}", pattern=r"[0-9a-f]{64}")
    _string(provenance["preparation_expires_at"], f"{label}.preparation_expires_at",
            pattern=r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z")
    _string(provenance["receipt_path"], f"{label}.receipt_path")
    return provenance


def _gold_case(value) -> dict:
    gold = _object(value, "gold case")
    _keys(gold, {"schema_version", "case_id", "provenance", "context", "expected"}, "gold case")
    _require(gold["schema_version"] == GOLD_CASE_SCHEMA, "gold case schema_version is unsupported")
    _string(gold["case_id"], "gold case.case_id", pattern=r"[a-z0-9][a-z0-9._-]{0,63}")
    provenance = _validate_provenance(gold["provenance"], "gold case.provenance")
    context = _context(gold["context"], "gold case.context")
    expected = _object(gold["expected"], "gold case.expected")
    _keys(expected, {"state", "required_missing_obligations", "claims"}, "gold case.expected")
    state = _string(expected["state"], "gold case.expected.state")
    _require(state in {"ready", "partial", "empty"}, "gold case.expected.state is unsupported")
    missing = _obligations(expected["required_missing_obligations"],
                           "gold case.expected.required_missing_obligations")
    _require(type(expected["claims"]) is list, "gold case.expected.claims must be an array")
    claims = []
    for index, raw_claim in enumerate(expected["claims"]):
        label = f"gold case.expected.claims[{index}]"
        claim = _object(raw_claim, label)
        _keys(claim, {"value", "unit", "allowed_evidence"}, label)
        _decimal(claim["value"], f"{label}.value")
        _require(_string(claim["unit"], f"{label}.unit") == context["unit"],
                 f"{label}.unit must equal context.unit")
        _require(type(claim["allowed_evidence"]) is list and bool(claim["allowed_evidence"]),
                 f"{label}.allowed_evidence must be a non-empty array")
        evidence = [_evidence(item, f"{label}.allowed_evidence[{evidence_index}]")
                    for evidence_index, item in enumerate(claim["allowed_evidence"])]
        _require(len(evidence) <= MAX_EVIDENCE_REFS,
                 f"{label}.allowed_evidence exceeds the limit")
        keys = [_evidence_key(item) for item in evidence]
        _require(len(keys) == len(set(keys)), f"{label}.allowed_evidence contains duplicates")
        claims.append(claim)
    _require(len(claims) <= 1, "gold case supports one scalar claim per objective")
    _require(len(claims) <= MAX_CLAIMS, "gold case claims exceed the limit")
    if context["metric_semantics"] == "definition_unresolved":
        _require(state == "empty" and not claims,
                 "unresolved metric semantics cannot support ready or scalar gold")
    expected_roots = {
        f"metric:{context['entity_id']}:{context['objective_id']}",
        f"excerpt:{context['entity_id']}:{context['objective_id']}",
    }
    _require(set(missing).issubset(expected_roots),
             "gold missing obligations must match the case objective and entity")
    _validate_expected_shape(state, missing, claims, "gold case.expected")
    # The provenance fields are parsed and checked here even though every
    # assertion they contain remains self-declared to this offline tool.
    return gold


def _validate_expected_shape(state: str, missing: list[str], claims: list[dict], label: str) -> None:
    if state == "ready":
        _require(bool(claims) and not missing, f"{label} ready state requires claims and no gaps")
    elif state == "partial":
        _require(len(missing) == 1, f"{label} partial state requires exactly one missing obligation")
        missing_kind = missing[0].split(":", 1)[0]
        _require(not (missing_kind == "metric" and claims),
                 f"{label} cannot have a scalar claim when the metric obligation is missing")
    else:
        kinds = {obligation.split(":", 1)[0] for obligation in missing}
        roots = {obligation.split(":", 1)[1] for obligation in missing}
        _require(not claims and kinds == {"metric", "excerpt"} and len(roots) == 1,
                 f"{label} empty state requires metric and excerpt gaps and no claims")


def _recorded_case(value) -> dict:
    recorded = _object(value, "recorded result")
    _keys(recorded, {
        "schema_version", "case_id", "preparation_id", "preparation_content_hash",
        "context", "state", "required_missing_obligations", "claims",
    }, "recorded result")
    _require(recorded["schema_version"] == RECORDED_CASE_SCHEMA,
             "recorded result schema_version is unsupported")
    _string(recorded["case_id"], "recorded result.case_id",
            pattern=r"[a-z0-9][a-z0-9._-]{0,63}")
    _string(recorded["preparation_id"], "recorded result.preparation_id",
            pattern=r"[A-Za-z0-9][A-Za-z0-9._:-]{0,95}")
    _string(recorded["preparation_content_hash"], "recorded result.preparation_content_hash",
            pattern=r"[0-9a-f]{64}")
    _context(recorded["context"], "recorded result.context", strict_source_axes=False)
    state = _string(recorded["state"], "recorded result.state")
    _require(state in {"ready", "partial", "empty"}, "recorded result.state is unsupported")
    missing = _obligations(recorded["required_missing_obligations"],
                           "recorded result.required_missing_obligations")
    _require(type(recorded["claims"]) is list, "recorded result.claims must be an array")
    _require(len(recorded["claims"]) <= MAX_CLAIMS, "recorded result has too many claims")
    for index, raw_claim in enumerate(recorded["claims"]):
        label = f"recorded result.claims[{index}]"
        claim = _object(raw_claim, label)
        _keys(claim, {
            "objective_id", "entity_id", "period_start", "period_end", "period_kind",
            "scope", "unit", "value", "citations",
        }, label)
        claim_context = {
            "objective_id": claim["objective_id"],
            "entity_id": claim["entity_id"],
            "period_start": claim["period_start"],
            "period_end": claim["period_end"],
            "period_kind": claim["period_kind"],
            "as_of": recorded["context"]["as_of"],
            "scope": claim["scope"],
            "unit": claim["unit"],
            "metric_semantics": recorded["context"]["metric_semantics"],
        }
        _context(claim_context, f"{label}.axes", strict_source_axes=False)
        _decimal(claim["value"], f"{label}.value")
        _require(type(claim["citations"]) is list, f"{label}.citations must be an array")
        citations = [_evidence(item, f"{label}.citations[{citation_index}]")
                    for citation_index, item in enumerate(claim["citations"])]
        _require(len(citations) <= MAX_EVIDENCE_REFS,
                 f"{label}.citations exceeds the limit")
        citation_keys = [_evidence_key(item) for item in citations]
        _require(len(citation_keys) == len(set(citation_keys)), f"{label}.citations contains duplicates")
    return recorded


def _claim_axis_key(claim: dict) -> tuple[str, str, str, str, str, str]:
    return (
        claim["objective_id"], claim["entity_id"], claim["period_start"],
        claim["period_end"], claim["period_kind"], claim["scope"],
    )


def _expected_axis_key(context: dict) -> tuple[str, str, str, str, str, str]:
    return (
        context["objective_id"], context["entity_id"], context["period_start"],
        context["period_end"], context["period_kind"], context["scope"],
    )


def _metric(status: bool) -> str:
    return "MATCH" if status else "MISMATCH"


def _result_base(case_id: str, classification: str) -> dict:
    return {
        "case_id": case_id,
        "provenance_classification": classification,
        "provenance_assurance": "self_declared_unverified",
        "model_quality": "NOT_RUN",
        "independent_holdout_acceptance": "NOT_RUN",
        "rights_current": "NOT_RUN",
        "unsupported_features": dict(UNSUPPORTED_FEATURES),
    }


def evaluate_recorded(gold: dict, recorded: dict) -> dict:
    """Compare one normalized result to one strict gold case.

    The returned MATCH is only a structured comparison.  Model quality,
    source-rights currency, and holdout acceptance remain NOT_RUN unconditionally.
    """
    gold = _gold_case(gold)
    recorded = _recorded_case(recorded)
    provenance = gold["provenance"]
    context = gold["context"]
    expected = gold["expected"]
    diagnostics: list[str] = []

    binding_match = (
        recorded["case_id"] == gold["case_id"]
        and recorded["preparation_id"] == provenance["preparation_id"]
        and recorded["preparation_content_hash"] == provenance["preparation_content_hash"]
    )
    if recorded["case_id"] != gold["case_id"]:
        diagnostics.append("CASE_ID_MISMATCH")
    if (recorded["preparation_id"] != provenance["preparation_id"]
            or recorded["preparation_content_hash"] != provenance["preparation_content_hash"]):
        diagnostics.append("PREPARATION_BINDING_MISMATCH")
    context_match = recorded["context"] == context
    if not context_match:
        diagnostics.append("CASE_CONTEXT_MISMATCH")
    state_match = recorded["state"] == expected["state"]
    if not state_match:
        diagnostics.append("STATE_MISMATCH")
    missing_expected = set(expected["required_missing_obligations"])
    missing_actual = set(recorded["required_missing_obligations"])
    missing_match = missing_expected == missing_actual
    if not missing_match:
        diagnostics.append("MISSING_OBLIGATIONS_MISMATCH")

    expected_claims = expected["claims"]
    recorded_claims = recorded["claims"]
    expected_axis = _expected_axis_key(context)
    valid_claims = [claim for claim in recorded_claims if _claim_axis_key(claim) == expected_axis]
    extra_claims = [claim for claim in recorded_claims if _claim_axis_key(claim) != expected_axis]
    if extra_claims:
        diagnostics.append("EXTRA_OR_WRONG_AXIS_CLAIM")
    if len(valid_claims) < len(expected_claims):
        diagnostics.append("CLAIM_OMITTED")
    if len(recorded_claims) > len(expected_claims):
        diagnostics.append("EXTRA_CLAIM")

    claim_axes_match = not extra_claims and len(valid_claims) == len(expected_claims)
    claim_values_match = claim_axes_match
    claim_units_match = claim_axes_match
    citations_match = claim_axes_match
    if expected_claims and valid_claims:
        expected_claim = expected_claims[0]
        recorded_claim = valid_claims[0]
        if _decimal(recorded_claim["value"], "recorded claim.value") != _decimal(expected_claim["value"], "gold claim.value"):
            claim_values_match = False
            diagnostics.append("CLAIM_VALUE_MISMATCH")
        if recorded_claim["unit"] != expected_claim["unit"] or recorded_claim["unit"] != context["unit"]:
            claim_units_match = False
            diagnostics.append("CLAIM_UNIT_MISMATCH")
        allowed = {_evidence_key(ref) for ref in expected_claim["allowed_evidence"]}
        citations = {_evidence_key(ref) for ref in recorded_claim["citations"]}
        if not citations:
            citations_match = False
            diagnostics.append("CLAIM_HAS_NO_SOURCE")
        elif not citations.issubset(allowed):
            citations_match = False
            diagnostics.append("CLAIM_CITATION_NOT_ALLOWED")
    elif expected_claims:
        claim_values_match = claim_units_match = citations_match = False

    claim_count_match = len(recorded_claims) == len(expected_claims)
    if expected["state"] == "empty" and recorded_claims:
        diagnostics.append("CLAIM_PRESENT_FOR_EMPTY_GOLD")

    metrics = {
        "preparation_binding": _metric(binding_match),
        "case_context": _metric(context_match),
        "state": _metric(state_match),
        "required_missing_obligations": _metric(missing_match),
        "claim_count": _metric(claim_count_match),
        "claim_axes": _metric(claim_axes_match),
        "claim_values": _metric(claim_values_match),
        "claim_units": _metric(claim_units_match),
        "citations": _metric(citations_match),
    }
    status = "MATCH" if all(value == "MATCH" for value in metrics.values()) else "MISMATCH"
    if status == "MISMATCH" and not diagnostics:
        diagnostics.append("STRUCTURED_COMPARISON_MISMATCH")
    result = _result_base(gold["case_id"], provenance["classification"])
    result.update({
        "comparison_status": status,
        "comparison_metrics": metrics,
        "diagnostics": sorted(set(diagnostics)),
    })
    return result


def _gold_set(value) -> dict:
    gold_set = _object(value, "gold set")
    _keys(gold_set, {"schema_version", "dataset_id", "cases"}, "gold set")
    _require(gold_set["schema_version"] == GOLD_SET_SCHEMA, "gold set schema_version is unsupported")
    _string(gold_set["dataset_id"], "gold set.dataset_id",
            pattern=r"[a-z0-9][a-z0-9._-]{0,95}")
    _require(type(gold_set["cases"]) is list and bool(gold_set["cases"]),
             "gold set.cases must be a non-empty array")
    _require(len(gold_set["cases"]) <= MAX_CASES, "gold set has too many cases")
    cases = [_gold_case(case) for case in gold_set["cases"]]
    ids = [case["case_id"] for case in cases]
    _require(len(ids) == len(set(ids)), "gold set has duplicate case IDs")
    return gold_set


def _recorded_set(value) -> dict:
    recorded_set = _object(value, "recorded result set")
    _keys(recorded_set, {"schema_version", "results"}, "recorded result set")
    _require(recorded_set["schema_version"] == RECORDED_SET_SCHEMA,
             "recorded result set schema_version is unsupported")
    _require(type(recorded_set["results"]) is list, "recorded result set.results must be an array")
    _require(len(recorded_set["results"]) <= MAX_CASES, "recorded result set has too many cases")
    results = [_recorded_case(result) for result in recorded_set["results"]]
    ids = [result["case_id"] for result in results]
    _require(len(ids) == len(set(ids)), "recorded result set has duplicate case IDs")
    return recorded_set


def evaluate_recorded_set(gold_set: dict, recorded_set: dict) -> dict:
    """Compare a complete or partial set; missing/extra result cases are mismatches."""
    gold_set = _gold_set(gold_set)
    recorded_set = _recorded_set(recorded_set)
    gold_by_id = {case["case_id"]: case for case in gold_set["cases"]}
    recorded_by_id = {result["case_id"]: result for result in recorded_set["results"]}
    results = []
    for case_id in sorted(gold_by_id):
        gold = gold_by_id[case_id]
        recorded = recorded_by_id.get(case_id)
        if recorded is None:
            result = _result_base(case_id, gold["provenance"]["classification"])
            result.update({
                "comparison_status": "MISMATCH",
                "comparison_metrics": {"recorded_case_presence": "MISMATCH"},
                "diagnostics": ["RECORDED_CASE_OMITTED"],
            })
        else:
            result = evaluate_recorded(gold, recorded)
        results.append(result)
    extra_ids = sorted(set(recorded_by_id) - set(gold_by_id))
    diagnostics = [f"RECORDED_CASE_EXTRA:{case_id}" for case_id in extra_ids]
    match = not diagnostics and all(result["comparison_status"] == "MATCH" for result in results)
    report = {
        "schema_version": REPORT_SCHEMA,
        "dataset_id": gold_set["dataset_id"],
        "comparison_status": "MATCH" if match else "MISMATCH",
        "provenance_classification": sorted({case["provenance"]["classification"]
                                              for case in gold_set["cases"]}),
        "provenance_assurance": "self_declared_unverified",
        "case_results": results,
        "diagnostics": diagnostics,
        **QUALITY_LIMITS,
        "unsupported_features": dict(UNSUPPORTED_FEATURES),
    }
    return report


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise EvaluationInputError(f"JSON contains duplicate key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str):
    raise EvaluationInputError(f"JSON constant is not allowed: {value}")


def load_json_strict(path: str | Path) -> dict:
    """Load UTF-8 JSON while rejecting duplicate object keys and non-JSON constants."""
    try:
        with Path(path).open("rb") as source:
            data = source.read(MAX_INPUT_BYTES + 1)
        _require(len(data) <= MAX_INPUT_BYTES, "JSON input exceeds the size limit")
        text = data.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise EvaluationInputError(f"cannot read JSON input: {Path(path)}") from exc
    try:
        value = json.loads(text, object_pairs_hook=_reject_duplicate_keys,
                           parse_constant=_reject_constant)
    except EvaluationInputError:
        raise
    except (json.JSONDecodeError, RecursionError) as exc:
        if not isinstance(exc, json.JSONDecodeError):
            raise EvaluationInputError("JSON input nesting exceeds the parser limit") from exc
        raise EvaluationInputError(f"invalid JSON at line {exc.lineno}, column {exc.colno}") from exc
    return _object(value, "JSON input")


def render_report(report: dict) -> str:
    """Render stable UTF-8 JSON suitable for a retained comparison receipt."""
    return json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
