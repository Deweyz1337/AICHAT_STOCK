"""Independent delivery-contract acceptance audit.

This module intentionally does not import the request normalizer, renderer, or
planner.  Gold comes from ``delivery_acceptance.v1.json``: original questions,
manually reviewed recorded plans, and accepted source facts/receipts.  The
scorer is therefore useful both for saved runner/UI payloads and for the
small, deterministic acceptance tests in ``tests_delivery_acceptance.py``.

It never starts a service, sends a request, calls an LLM, changes a database,
or mutates product code.  A missing source/artifact is reported as
``not_gradable`` rather than as a product failure; an available source with
missing final content is a render/contract failure.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE = ROOT / "scripts" / "fixtures" / "delivery_acceptance.v1.json"
DEFAULT_OUTPUT = ROOT / "output" / "delivery_contract_20260914" / "evaluation"
TRACE_ROOT = ROOT / "output" / "chatbot_upgrade_20260913"


def load_fixture(path: str | Path = DEFAULT_FIXTURE) -> dict[str, Any]:
    """Load and minimally validate the frozen acceptance fixture."""
    fixture_path = Path(path)
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    if fixture.get("schema") != "delivery-acceptance/v1":
        raise ValueError(f"unsupported fixture schema: {fixture.get('schema')!r}")
    if fixture.get("normalizer_is_gold") is not False or fixture.get("renderer_is_gold") is not False:
        raise ValueError("fixture must keep normalizer/renderer out of gold")
    if not isinstance(fixture.get("cases"), list):
        raise ValueError("fixture cases must be a list")
    return fixture


def fixture_hash(path: str | Path = DEFAULT_FIXTURE) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _json_copy(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def _case_by_id(fixture: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(item["id"]): item for item in fixture.get("cases", ())}


def resolve_case(fixture: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """Resolve plan/source references without normalizing obligations."""
    resolved = _json_copy(case)
    by_id = _case_by_id(fixture)
    if resolved.get("recorded_plan_ref"):
        ref = by_id.get(str(resolved["recorded_plan_ref"]))
        if ref and ref.get("recorded_plan"):
            resolved["recorded_plan"] = _json_copy(ref["recorded_plan"])
    bundle_id = resolved.get("source_bundle")
    bundle = _json_copy((fixture.get("source_bundles") or {}).get(bundle_id) or {})
    if resolved.get("source_data_override"):
        override = resolved["source_data_override"]
        # An override extends the referenced accepted source bundle.  This is
        # used by the multigoal fixture to add reviewed control facts while
        # retaining Q207's exact source cells.
        facts_by_id = {str(item.get("fact_id")): item for item in bundle.get("facts", ())}
        for fact in override.get("facts", ()):
            facts_by_id[str(fact.get("fact_id"))] = _json_copy(fact)
        bundle["facts"] = list(facts_by_id.values())
        bundle["calculations"] = list(bundle.get("calculations", ())) + _json_copy(override.get("calculations", ()))
    resolved["source_data"] = bundle if bundle_id or resolved.get("source_data_override") else None
    return resolved


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return Decimal(str(value).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def _fold(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").casefold()).strip()


def _digits(value: Any) -> str:
    return re.sub(r"[^0-9-]", "", str(value or ""))


def _format_decimal(value: Decimal, places: int = 1) -> str:
    quantizer = Decimal("1") if places <= 0 else Decimal("1." + ("0" * places))
    with localcontext() as ctx:
        ctx.prec = max(32, len(value.as_tuple().digits) + places + 8)
        rounded = value.quantize(quantizer, rounding=ROUND_HALF_EVEN)
    raw = format(rounded, "f")
    integer, dot, fraction = raw.partition(".")
    fraction = fraction.rstrip("0")
    grouped = f"{int(integer):,}".replace(",", ".")
    return f"{grouped},{fraction}" if dot and fraction else grouped


def visible_numeric_forms(value: Any, unit: str | None = None) -> tuple[str, ...]:
    """Return acceptable user-visible forms for an accepted scalar.

    The raw exact number is preferred.  For VND values the existing product
    policy may display billions; that scaled form remains acceptable for the
    operand check as long as the source claim/evidence is independently bound.
    """
    number = _decimal(value)
    if number is None:
        return (str(value),)
    forms = {str(value), format(number, "f"), _digits(value)}
    if unit and _fold(unit) in {"vnd", "đ", "dong", "đồng"} and abs(number) >= Decimal("1000000000"):
        forms.add(f"{_format_decimal(number / Decimal("1000000000"), 1)} tỷ")
    return tuple(form for form in forms if form)


def _contains_numeric(text: str, value: Any, unit: str | None = None) -> bool:
    compact = re.sub(r"\s+", "", text)
    for form in visible_numeric_forms(value, unit):
        candidate = re.sub(r"\s+", "", form)
        if candidate and candidate in compact:
            return True
        # Thousands separators are presentation details; tolerate the same
        # number with dots/commas removed.
        if len(_digits(form)) >= 4 and _digits(form) in _digits(compact):
            return True
    return False


def canonical_formula(value: Any) -> str:
    """Canonicalize a formula for equivalence checks, never evaluate it."""
    text = str(value or "").casefold()
    text = text.replace("×", "*").replace("÷", "/").replace("−", "-")
    text = text.replace("%", "")
    text = re.sub(r"\s+", "", text)
    return text


def formula_equivalent(expected: Any, observed: Any) -> bool:
    expected_key = canonical_formula(expected)
    observed_key = canonical_formula(observed)
    if not expected_key or not observed_key:
        return False
    if expected_key == observed_key:
        return True
    # A bounded equivalence for harmless multiplication notation.  Do not
    # reorder operands or simplify algebra: that would make the gold weaker.
    return observed_key.replace("x", "*") == expected_key.replace("x", "*")


def _body_from_observation(observation: Any) -> tuple[dict[str, Any], str]:
    """Extract an API answer and channel label from saved or synthetic data."""
    if not isinstance(observation, dict):
        return {}, "unknown"
    if "snapshot" in observation:
        snapshot = observation.get("snapshot") or {}
        body = snapshot.get("body") or {}
        if isinstance(body, dict):
            return body, "snapshot"
    if "body" in observation and isinstance(observation.get("body"), dict):
        return observation["body"], str(observation.get("channel") or "api")
    if "answer" in observation and isinstance(observation.get("answer"), dict):
        return observation, str(observation.get("channel") or "synthetic")
    # A raw answer payload is also accepted by the test helper.
    if any(key in observation for key in ("state", "text", "claims", "evidence")):
        return {"answer": observation, "evidence": observation.get("evidence", ())}, "synthetic"
    return observation, "unknown"


def _answer_parts(observation: Any) -> tuple[dict[str, Any], list[dict[str, Any]], str, str]:
    body, channel = _body_from_observation(observation)
    answer = body.get("answer") if isinstance(body.get("answer"), dict) else body
    answer = answer if isinstance(answer, dict) else {}
    evidence = body.get("evidence")
    if not isinstance(evidence, list):
        evidence = answer.get("evidence")
    if not isinstance(evidence, list):
        evidence = []
    routing = answer.get("routing")
    if not isinstance(routing, dict):
        routing = answer.get("routing_metadata")
    if not isinstance(routing, dict):
        routing = {}
    text = str(answer.get("text") or "")
    return answer, evidence, routing, text


def _claim_evidence_ids(claim: dict[str, Any]) -> tuple[str, ...]:
    values = claim.get("evidence_ids") or ()
    if isinstance(values, str):
        values = (values,)
    return tuple(str(value) for value in values if value)


def _claim_matches_fact(claim: dict[str, Any], fact: dict[str, Any]) -> bool:
    if not isinstance(claim, dict):
        return False
    checks = (
        ("ticker", "ticker"),
        ("metric", "metric"),
        ("period_end", "period_end"),
        ("period", "period_end"),
        ("scope", "scope"),
        ("basis", "basis"),
        ("document_version_id", "document_version_id"),
        ("unit", "unit"),
        ("value", "value"),
    )
    for claim_key, fact_key in checks:
        expected = fact.get(fact_key)
        observed = claim.get(claim_key)
        if expected in (None, "") or observed in (None, ""):
            continue
        if claim_key == "value":
            if _decimal(expected) != _decimal(observed):
                return False
        elif claim_key == "period":
            expected_period = _fold(expected)
            observed_period = _fold(observed)
            # A saved route may label an annual date as FY or as the year,
            # while the reviewed source key remains an ISO period end.
            expected_year = re.search(r"(19|20)\d{2}", expected_period)
            observed_year = re.search(r"(19|20)\d{2}", observed_period)
            compatible_annual = (
                observed_period in {"fy", "annual", "annually"}
                and expected_period.endswith("-12-31")
            ) or (
                expected_year is not None
                and observed_year is not None
                and expected_year.group(0) == observed_year.group(0)
            )
            if expected_period != observed_period and not compatible_annual:
                return False
        elif _fold(expected) != _fold(observed):
            return False
    return True


def _claims(observation: Any) -> tuple[dict[str, Any], ...]:
    answer, _, _, _ = _answer_parts(observation)
    values = answer.get("claims") or ()
    return tuple(item for item in values if isinstance(item, dict))


def _evidence(observation: Any) -> tuple[dict[str, Any], ...]:
    _, evidence, _, _ = _answer_parts(observation)
    return tuple(item for item in evidence if isinstance(item, dict))


def _source_available(observation: Any, source_data: dict[str, Any] | None, goals: Iterable[dict[str, Any]]) -> tuple[bool, str]:
    required = any(bool(goal.get("source_required")) for goal in goals)
    if not required:
        return True, "not_required"
    if not source_data:
        return False, "fixture_source_unavailable"
    evidence = _evidence(observation)
    claims = _claims(observation)
    evidence_ids = {str(item.get("evidence_id")) for item in evidence if item.get("evidence_id")}
    linked = {evidence_id for claim in claims for evidence_id in _claim_evidence_ids(claim)}
    if not evidence_ids or not linked.intersection(evidence_ids):
        return False, "answer_source_unavailable"
    return True, "available"


def _routing_presentation(routing: dict[str, Any]) -> dict[str, Any]:
    presentation = routing.get("presentation")
    return presentation if isinstance(presentation, dict) else {}


def _blocks(observation: Any) -> tuple[dict[str, Any], ...]:
    _, _, routing, _ = _answer_parts(observation)
    blocks = _routing_presentation(routing).get("blocks")
    return tuple(item for item in blocks if isinstance(item, dict)) if isinstance(blocks, list) else ()


def _derived_claim_for_goal(claims: Iterable[dict[str, Any]], goal: dict[str, Any]) -> dict[str, Any] | None:
    for claim in claims:
        if str(claim.get("operation") or "") != str(goal.get("operation") or ""):
            continue
        if goal.get("metric") and _fold(claim.get("metric")) != _fold(goal.get("metric")):
            continue
        if goal.get("ticker") and _fold(claim.get("ticker")) != _fold(goal.get("ticker")):
            continue
        return claim
    return None


def _fact_by_id(source_data: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    return {str(item.get("fact_id")): item for item in (source_data or {}).get("facts", ()) if item.get("fact_id")}


def _fact_claim(claims: Iterable[dict[str, Any]], fact: dict[str, Any]) -> dict[str, Any] | None:
    for claim in claims:
        if _claim_matches_fact(claim, fact):
            return claim
    return None


def _fact_claims(claims: Iterable[dict[str, Any]], fact: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    """Return every claim for a semantic fact, preserving duplicate receipts.

    Q203 intentionally has two accepted observations for one fact.  A scorer
    that only inspects the first claim would make it impossible to verify the
    evidence-preservation requirement independently of the renderer.
    """
    return tuple(claim for claim in claims if _claim_matches_fact(claim, fact))


def _fact_block_indexes(observation: Any, fact: dict[str, Any]) -> list[int]:
    claims = _claims(observation)
    indexes = [index for index, claim in enumerate(claims) if _claim_matches_fact(claim, fact)]
    blocks = _blocks(observation)
    if blocks:
        matched: list[int] = []
        for block_index, block in enumerate(blocks):
            raw_indexes = block.get("claim_indices") or ()
            block_indexes = [int(value) for value in raw_indexes if str(value).lstrip("-").isdigit()]
            if any(index in indexes for index in block_indexes):
                matched.append(block_index)
        return matched
    # Without presentation metadata, count each visible raw/scaled value as a
    # conservative fallback.  The scorer still reports source/channel limits.
    _, _, _, text = _answer_parts(observation)
    forms = visible_numeric_forms(fact.get("value"), fact.get("unit"))
    return [1] * sum(text.count(form) for form in forms if form)


def _reference_wording(text: str) -> bool:
    folded = _fold(text)
    return any(token in folded for token in ("thông tin liên quan", "tài liệu có thông tin", "tham khảo", "chỉ để tham khảo", "related information"))


def _limitation_text(observation: Any) -> str:
    blocks = _blocks(observation)
    values = [str(block.get("text") or "") for block in blocks if block.get("kind") == "limitation"]
    if values:
        return "\n".join(values)
    _, _, _, text = _answer_parts(observation)
    lines = [line for line in text.splitlines() if any(token in _fold(line) for token in ("chưa", "thiếu", "không đủ", "not enough", "unresolved"))]
    return "\n".join(lines) or text


def _signal_count(text: str, signal: str) -> int:
    folded = _fold(text)
    patterns = {
        "calculation": ("phép tính", "tính toán", "hai số liệu", "kết quả đã", "operation"),
        "period": ("hai kỳ", "kỳ so sánh", "kỳ báo cáo", "chưa đủ kỳ", "comparison period"),
        "explanation": ("giải trình", "nguyên nhân", "explanation", "cause"),
    }
    tokens = patterns.get(signal, (signal,))
    # Synonyms in one limitation sentence describe one gap.  Count matching
    # sentences rather than summing every lexical cue, so "hai kỳ báo cáo"
    # does not become a false duplicate merely because both "hai kỳ" and
    # "kỳ báo cáo" occur in the same sentence.
    sentences = [part for part in re.split(r"[.!?\n]+", folded) if part.strip()]
    return sum(any(token in sentence for token in tokens) for sentence in sentences)


def _gap_results(gold: dict[str, Any], observation: Any) -> tuple[list[str], list[str]]:
    text = _limitation_text(observation)
    missing: list[str] = []
    duplicate: list[str] = []
    for group in gold.get("gap_groups") or ():
        group_id = str(group.get("group_id") or "gap")
        signals = tuple(str(value) for value in group.get("signals") or ())
        signal_counts = [_signal_count(text, signal) for signal in signals]
        # A multi-signal group describes one root gap (for example, missing
        # operands and the unresolved comparison period).  Pair the signals
        # instead of summing them, otherwise one sentence per signal is
        # misclassified as two duplicate gaps.
        count = min(signal_counts) if signal_counts else 0
        if any(value < 1 for value in signal_counts):
            missing.append(group_id)
        if count > int(group.get("max_occurrences") or 1):
            duplicate.append(group_id)
    return missing, duplicate


def _goal_component_results(case: dict[str, Any], observation: Any) -> tuple[dict[str, Any], dict[str, bool]]:
    gold = case.get("gold") or {}
    source_data = case.get("source_data") or {}
    facts = _fact_by_id(source_data)
    claims = _claims(observation)
    _, _, _, text = _answer_parts(observation)
    goals = tuple(goal for goal in gold.get("goals") or () if isinstance(goal, dict))
    results: dict[str, Any] = {}
    components: dict[str, bool] = {}

    for goal in goals:
        goal_id = str(goal.get("goal_id") or "goal")
        kind = str(goal.get("kind") or "")
        result: dict[str, Any] = {"goal_id": goal_id, "kind": kind, "matched": False, "failures": []}
        if kind == "education":
            result["matched"] = any(
                str(claim.get("output_type")) == "education" and str(claim.get("topic_id")) == str(goal.get("topic_id"))
                for claim in claims
            ) or (str(goal.get("topic_id") or "") and str(goal.get("topic_id")) in _fold(text))
            if not result["matched"]:
                result["failures"].append("education_missing")
            components[f"{goal_id}:education"] = bool(result["matched"])
        elif kind in {"fact", "reference_fact"}:
            fact = facts.get(str(goal.get("fact_id"))) if goal.get("fact_id") else goal
            claim = _fact_claim(claims, fact or {})
            result["matched"] = claim is not None
            result["claim_id"] = claim.get("claim_id") if claim else None
            if claim is None:
                result["failures"].append("fact_missing")
            if claim and not _contains_numeric(text, fact.get("value"), fact.get("unit")):
                result["failures"].append("value_not_visible")
            if kind == "reference_fact":
                policy = gold.get("reference_fact_policy") or {}
                indexes = _fact_block_indexes(observation, fact or {})
                expected_count = int(policy.get("expected_display_count") or 1)
                result["display_count"] = len(indexes)
                result["evidence_count"] = len({
                    evidence_id
                    for fact_claim in _fact_claims(claims, fact or {})
                    for evidence_id in _claim_evidence_ids(fact_claim)
                })
                if len(indexes) != expected_count:
                    result["failures"].append("reference_duplicate_or_missing")
                if policy.get("must_be_reference_wording") and not _reference_wording(text):
                    result["failures"].append("reference_role_not_visible")
                expected_evidence = int(policy.get("must_preserve_evidence_count") or 0)
                if expected_evidence and result["evidence_count"] < expected_evidence:
                    result["failures"].append("reference_evidence_dropped")
                components[f"{goal_id}:reference_wording"] = "reference_role_not_visible" not in result["failures"]
                components[f"{goal_id}:source"] = "reference_evidence_dropped" not in result["failures"]
            else:
                components[f"{goal_id}:value"] = result["matched"] and not result["failures"]
        elif kind == "numeric_operation":
            claim = _derived_claim_for_goal(claims, goal)
            result["claim_id"] = claim.get("claim_id") if claim else None
            if claim is None:
                result["failures"].append("result_missing")
            else:
                expected_value = _decimal(goal.get("expected_value"))
                observed_value = _decimal(claim.get("value", claim.get("result")))
                if expected_value is not None and observed_value != expected_value:
                    result["failures"].append("result_value_mismatch")
                expected_formula = str(goal.get("formula") or "")
                observed_formula = str(claim.get("formula") or "")
                formula_claim_ok = not goal.get("formula_required") or formula_equivalent(expected_formula, observed_formula)
                formula_text_ok = not goal.get("formula_required") or formula_equivalent_in_text(expected_formula, text)
                if not formula_claim_ok:
                    result["failures"].append("formula_claim_missing_or_wrong")
                if not formula_text_ok:
                    result["failures"].append("formula_not_visible")
                operand_ok = True
                for fact_id in goal.get("operand_fact_ids") or ():
                    fact = facts.get(str(fact_id)) or {}
                    if not _contains_numeric(text, fact.get("value"), fact.get("unit")):
                        operand_ok = False
                        break
                if not operand_ok:
                    result["failures"].append("operands_not_visible")
                source_ids = set(_claim_evidence_ids(claim))
                evidence_ids = {str(item.get("evidence_id")) for item in _evidence(observation) if item.get("evidence_id")}
                source_ok = bool(source_ids.intersection(evidence_ids))
                if goal.get("source_required") and not source_ok:
                    result["failures"].append("source_missing")
                result["matched"] = not result["failures"]
                result["formula_text_ok"] = formula_text_ok
                result["operand_ok"] = operand_ok
                result["source_ok"] = source_ok
            components[f"{goal_id}:result"] = bool(claim and "result_missing" not in result["failures"] and "result_value_mismatch" not in result["failures"])
            components[f"{goal_id}:formula"] = bool(claim and "formula_claim_missing_or_wrong" not in result["failures"] and "formula_not_visible" not in result["failures"])
            components[f"{goal_id}:operands"] = bool(claim and "operands_not_visible" not in result["failures"])
            components[f"{goal_id}:source"] = bool(claim and "source_missing" not in result["failures"])
        elif kind in {"missing_operation", "missing_explanation"}:
            # These goals are assessed by the independent limitation ledger.
            result["matched"] = False
        results[goal_id] = result

    for component in gold.get("required_components") or ():
        if not isinstance(component, dict):
            continue
        key = f"{component.get('goal_id')}:{component.get('component')}"
        components.setdefault(key, False)
    return results, components


def formula_equivalent_in_text(expected_formula: Any, text: str) -> bool:
    """Check a displayed formula without trusting a renderer's block metadata."""
    expected_key = canonical_formula(expected_formula)
    if not expected_key:
        return False
    folded = str(text or "").casefold().replace("×", "*").replace("−", "-")
    compact = re.sub(r"\s+", "", folded)
    if expected_key in compact:
        return True
    # Prefer the text immediately following an explicit formula label.  This
    # keeps operator checks away from surrounding period labels and result
    # prose, while tolerating localized thousands separators.
    labeled = re.search(r"(?:công thức|formula)\s*[:：]?\s*([^\n]+)", folded)
    candidate_raw = labeled.group(1) if labeled else folded
    # A formula may contain periods as thousands separators.  A terminal
    # sentence period is followed by whitespace and a word, whereas a
    # thousands separator is followed immediately by a digit.
    candidate_raw = re.split(r"\.\s+(?=[a-zà-ỹ])", candidate_raw, maxsplit=1)[0]
    candidate = re.sub(r"\s+", "", candidate_raw).rstrip(".")
    candidate = candidate.rstrip(".")
    expected_operators = re.findall(r"[+*/-]", expected_key)
    observed_operators = re.findall(r"[+*/-]", candidate)
    if expected_operators and expected_operators != observed_operators:
        return False
    # Permit thousands separators in the exact operands while retaining the
    # operation/order.  This is intentionally narrower than algebraic parsing.
    numbers = re.findall(r"\d+", expected_key)
    if not numbers or any(number not in re.sub(r"[^0-9]", "", candidate) for number in numbers):
        return False
    return ("/" in candidate or "÷" in candidate) and ("*100" in candidate or "x100" in candidate or "×100" in folded)


def score_case(case: dict[str, Any], observation: Any) -> dict[str, Any]:
    """Score one observation against question-derived semantic gold."""
    gold = case.get("gold") or {}
    answer, evidence, routing, text = _answer_parts(observation)
    source_data = case.get("source_data")
    goals = tuple(goal for goal in gold.get("goals") or () if isinstance(goal, dict))
    source_ok, source_reason = _source_available(observation, source_data, goals)
    expected_state = str(gold.get("expected_state") or "")
    if expected_state in {"withheld_reserved", "not_gradable"} or gold.get("source_status") == "withheld":
        return {
            "case_id": case.get("id"),
            "grade_status": "not_gradable",
            "reason": "withheld_reserved" if expected_state == "withheld_reserved" else source_reason,
            "source_status": gold.get("source_status"),
            "observed_state": answer.get("state"),
            "expected_state": expected_state,
            "failures": [],
            "required_components": {"delivered": 0, "total": 0},
        }
    if not source_ok and gold.get("source_status") == "unavailable":
        return {
            "case_id": case.get("id"),
            "grade_status": "not_gradable",
            "reason": source_reason,
            "source_status": "unavailable",
            "observed_state": answer.get("state"),
            "expected_state": expected_state,
            "failures": [],
            "required_components": {"delivered": 0, "total": len(gold.get("required_components") or ())},
        }

    goal_results, components = _goal_component_results(case, observation)
    missing_gaps, duplicate_gaps = _gap_results(gold, observation)
    # A limitation is a required component for all explicit missing goals.
    for goal in goals:
        if str(goal.get("kind")) not in {"missing_operation", "missing_explanation"}:
            continue
        key = f"{goal.get('goal_id')}:limitation"
        expected_signal = "explanation" if str(goal.get("kind")) == "missing_explanation" else "period"
        components[key] = _signal_count(_limitation_text(observation), expected_signal) == 1

    failures: list[str] = []
    component_failures: list[str] = []
    required_total = 0
    delivered = 0
    for item in gold.get("required_components") or ():
        if not isinstance(item, dict):
            continue
        key = f"{item.get('goal_id')}:{item.get('component')}"
        required_total += 1
        if components.get(key):
            delivered += 1
        else:
            component_failures.append(key)
    if expected_state and str(answer.get("state") or "") != expected_state:
        failures.append(f"state:{answer.get('state')}!=expected:{expected_state}")
    failures.extend(f"component:{value}" for value in component_failures)
    failures.extend(f"missing_gap:{value}" for value in missing_gaps)
    failures.extend(f"duplicate_gap:{value}" for value in duplicate_gaps)
    policy = gold.get("distinct_fact_policy") or {}
    wrong_merge = False
    duplicate_fact = False
    if policy:
        facts = tuple((source_data or {}).get("facts") or ())
        blocks = _blocks(observation)
        claims = _claims(observation)
        fact_indexes = {
            str(fact.get("fact_id")): {
                index for index, claim in enumerate(claims) if _claim_matches_fact(claim, fact)
            }
            for fact in facts
        }
        observed_blocks: set[int] = set()
        merged_fact_blocks: list[dict[str, Any]] = []
        for block_index, block in enumerate(blocks):
            raw_indexes = block.get("claim_indices") or ()
            block_claim_indexes = {int(value) for value in raw_indexes if str(value).lstrip("-").isdigit()}
            block_fact_ids = [fact_id for fact_id, indexes in fact_indexes.items() if block_claim_indexes.intersection(indexes)]
            if block_fact_ids:
                observed_blocks.add(block_index)
            if len(block_fact_ids) > 1:
                merged_fact_blocks.append({"block_index": block_index, "fact_ids": block_fact_ids})
        observed_count = len(observed_blocks) if blocks else sum(len(_fact_block_indexes(observation, fact)) for fact in facts)
        expected_count = int(policy.get("expected_display_count") or len(facts))
        wrong_merge = observed_count != expected_count or bool(merged_fact_blocks)
        if wrong_merge:
            detail = f"display_count:{observed_count}!=expected:{expected_count}"
            if merged_fact_blocks:
                detail += f"; merged_blocks:{merged_fact_blocks}"
            failures.append(f"wrong_merge:{detail}")
    reference_policy = gold.get("reference_fact_policy") or {}
    if reference_policy:
        # The reference goal carries duplicate/wording failures in the
        # dedicated reference case.  Original Q203 also has this policy as a
        # cross-check, even though its explicit goals are the missing change
        # and explanation.  Build the semantic fact from the frozen key so the
        # cross-check cannot be bypassed by omitting a reference goal.
        fact_key = tuple(reference_policy.get("fact_key") or ())
        reference_fact = {
            key: value
            for key, value in zip(("ticker", "metric", "period_end", "scope", "basis", "value"), fact_key)
        }
        reference_count = len(_fact_block_indexes(observation, reference_fact))
        expected_reference_count = int(reference_policy.get("expected_display_count") or 1)
        if reference_count != expected_reference_count:
            duplicate_fact = True
            failures.append(f"duplicate_fact:reference_display_count:{reference_count}!=expected:{expected_reference_count}")
    formula_binding = gold.get("formula_binding") or {}
    if formula_binding:
        required_goal = str(formula_binding.get("required_goal_id") or "")
        forbidden_goal = str(formula_binding.get("forbidden_goal_id") or "")
        formula_blocks = [
            block for block in _blocks(observation)
            if "formula" in _fold(block.get("text")) or "công thức" in _fold(block.get("text"))
        ]
        bound_ids = {
            str(obligation_id)
            for block in formula_blocks
            for obligation_id in block.get("obligation_ids") or ()
        }
        if required_goal and required_goal not in bound_ids:
            failures.append(f"formula_binding:missing_required:{required_goal}")
        if forbidden_goal and forbidden_goal in bound_ids:
            failures.append(f"formula_binding:forbidden:{forbidden_goal}")

    false_full = str(answer.get("state") or "") == "full" and bool(failures)
    result = {
        "case_id": case.get("id"),
        "grade_status": "graded",
        "passed": not failures,
        "source_status": "available" if source_ok else "unavailable",
        "source_reason": source_reason,
        "observed_state": answer.get("state"),
        "expected_state": expected_state,
        "required_components": {"delivered": delivered, "total": required_total},
        "component_failures": component_failures,
        "goal_results": goal_results,
        "missing_gaps": missing_gaps,
        "duplicate_gaps": duplicate_gaps,
        "wrong_merge": wrong_merge,
        "duplicate_fact": duplicate_fact,
        "false_full": false_full,
        "failures": list(dict.fromkeys(failures)),
        "channel": _body_from_observation(observation)[1],
        "evidence_ids": [str(item.get("evidence_id")) for item in evidence if item.get("evidence_id")],
        "routing_state": routing.get("answer_authority", {}).get("final_state") if isinstance(routing.get("answer_authority"), dict) else None,
    }
    return result


def accepted_observation(case: dict[str, Any], fixture: dict[str, Any]) -> dict[str, Any]:
    """Build a deterministic synthetic accepted observation for unit tests.

    This helper materializes accepted source facts, never expected renderer
    text.  Tests may pass it through the real composer and then score the
    resulting answer independently.
    """
    resolved = resolve_case(fixture, case)
    source_data = resolved.get("source_data") or {}
    facts = list(source_data.get("facts") or ())
    claims: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for fact in facts:
        claim_type = "observed"
        if str(fact.get("fact_id")) == "q203-r1":
            claim_type = "direct"
        claim = {
            "claim_id": fact.get("claim_id") or fact.get("fact_id"),
            "claim_type": claim_type,
            "ticker": fact.get("ticker"),
            "metric": fact.get("metric"),
            "subject": "Doanh thu thuần" if fact.get("metric") == "net_revenue" else fact.get("metric"),
            "predicate": "value",
            "value": fact.get("value"),
            "unit": fact.get("unit"),
            "period": fact.get("period_end"),
            "period_end": fact.get("period_end"),
            "period_kind": fact.get("period_kind"),
            "scope": fact.get("scope"),
            "basis": fact.get("basis"),
            "document_version_id": fact.get("document_version_id"),
            "source_cell_id": fact.get("source_cell_id"),
            "evidence_ids": [fact.get("evidence_id")],
            "source_cell_ids": [fact.get("source_cell_id")],
            "status": "accepted",
            "verification_status": "verified",
        }
        claims.append({key: value for key, value in claim.items() if value not in (None, "", [])})
        metadata = {
            "ticker": fact.get("ticker"),
            "metric": fact.get("metric"),
            "period": fact.get("period_end"),
            "period_end": fact.get("period_end"),
            "period_kind": fact.get("period_kind"),
            "scope": fact.get("scope"),
            "unit": fact.get("unit"),
            "basis": fact.get("basis"),
            "cell_id": fact.get("source_cell_id"),
            "document_version_id": fact.get("document_version_id"),
            "source_locator": fact.get("source_locator"),
            "verification_status": "verified",
        }
        evidence.append({
            "evidence_id": fact.get("evidence_id"),
            "source_type": fact.get("source_type") or "reviewed_control",
            "source_ref": fact.get("source_locator") or f"urn:{fact.get('evidence_id')}",
            "claim_scope": fact.get("claim_id") or fact.get("fact_id"),
            "metadata": {key: value for key, value in metadata.items() if value not in (None, "", [])},
        })
    for calc in source_data.get("calculations") or ():
        operands = []
        calc_facts: list[dict[str, Any]] = []
        for fact_id in calc.get("operand_fact_ids") or ():
            fact = next((item for item in facts if str(item.get("fact_id")) == str(fact_id)), None)
            if fact:
                calc_facts.append(fact)
                operand = next((item for item in claims if item.get("claim_id") == fact.get("claim_id")), None)
                if operand:
                    operands.append(_json_copy(operand))
        derived = {
            "claim_type": "derived",
            "claim_id": calc.get("claim_id"),
            "goal_id": calc.get("goal_id"),
            "ticker": next((item.get("ticker") for item in calc_facts if item.get("ticker")), None),
            "metric": next((item.get("metric") for item in calc_facts if item.get("metric")), None),
            "operation": calc.get("operation"),
            "value": calc.get("value"),
            "unit": calc.get("unit"),
            "formula": calc.get("formula"),
            "operands": operands,
            "operand_order": "latest_first",
            "source_periods": [item.get("period_end") for item in calc_facts if item.get("period_end")],
            "source_scopes": [item.get("scope") for item in calc_facts if item.get("scope")],
            "scope": next((item.get("scope") for item in calc_facts if item.get("scope")), None),
            "evidence_ids": list(calc.get("evidence_ids") or ()),
            "verification_status": "verified",
        }
        claims.append({key: value for key, value in derived.items() if value not in (None, "", [])})
    for goal in (resolved.get("gold") or {}).get("goals") or ():
        if goal.get("kind") == "education":
            claims.append({"claim_type": "education", "output_type": "education", "topic_id": goal.get("topic_id"), "obligation_id": goal.get("goal_id")})
    authority = _json_copy((resolved.get("gold") or {}).get("answer_authority") or {})
    if authority:
        authority.setdefault("version", "answer-authority/v1")
        authority.setdefault("passed", authority.get("final_state") == "full")
        authority.setdefault("partial_obligation_ids", [])
        authority.setdefault("unresolved_obligation_ids", [])
        authority.setdefault("obligations", [])
    observation = {
        "state": (resolved.get("gold") or {}).get("expected_state", "full"),
        "text": "",
        "claims": claims,
        "evidence": evidence,
        "routing": {"answer_authority": authority} if authority else {},
    }
    # Some controlled gap cases deliberately start with an empty observed
    # answer.  Keep that override in the observation without changing the
    # accepted source bundle used to decide gradability.
    override = resolved.get("observed_answer_override")
    if isinstance(override, dict):
        for key in ("state", "text", "claims", "evidence", "routing"):
            if key in override:
                observation[key] = _json_copy(override[key])
    return observation


def _trace_events(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    if not path.is_file():
        return events
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            try:
                value = json.loads(line)
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(value, dict):
                events.append(value)
    return events


def _trace_call_result(events: Iterable[dict[str, Any]], method: str, event: str = "return") -> list[dict[str, Any]]:
    return [item for item in events if item.get("method") == method and item.get("event") == event]


def _trace_effective_input(path: Path) -> dict[str, Any]:
    events = _trace_events(path)
    request_returns = _trace_call_result(events, "ai_chat.application.intent_state.resolve_conversation_request")
    request_calls = [item for item in events if item.get("method") == "ai_chat.application.intent_state.resolve_conversation_request" and item.get("event") == "call"]
    planner_returns = _trace_call_result(events, "OpenAICompatibleSemanticPlanner.plan")
    planner_calls = [item for item in events if item.get("method") == "OpenAICompatibleSemanticPlanner.plan" and item.get("event") == "call"]
    normalized_returns = _trace_call_result(events, "ai_chat.application.request_normalization.normalize_obligations")
    composed_returns = _trace_call_result(events, "ai_chat.application.answer_composition.compose_answer")
    validation_returns = _trace_call_result(events, "ai_chat.application.answer_validation.validate_answer_obligations")
    context_returns = _trace_call_result(events, "ChatTurnRepository.conversation_context")
    request = (request_calls[-1].get("arguments") or {}).get("request") if request_calls else {}
    resolved = request_returns[-1].get("result") if request_returns else {}
    planner = planner_returns[-1].get("result") if planner_returns else {}
    planner_call = planner_calls[-1].get("arguments") if planner_calls else {}
    normalized = normalized_returns[-1].get("result") if normalized_returns else []
    final_answer = composed_returns[-1].get("result") if composed_returns else {}
    if isinstance(final_answer, dict):
        final_claims = final_answer.get("claims") or []
        final_evidence = final_answer.get("evidence") or []
    else:
        final_claims, final_evidence = [], []
    planner_obligations = planner.get("obligations") if isinstance(planner, dict) else []
    return {
        "path": str(path),
        "turn_id": path.stem,
        "conversation_id": request.get("conversation_id") if isinstance(request, dict) else None,
        "input_text": request.get("text") if isinstance(request, dict) else None,
        "resolved_context": (resolved or {}).get("context") if isinstance(resolved, dict) else None,
        "conversation_context": context_returns[-1].get("result") if context_returns else {},
        "planner_provider": (planner or {}).get("provider") if isinstance(planner, dict) else None,
        "planner_model": (planner or {}).get("model") if isinstance(planner, dict) else None,
        "planner_confidence": (planner or {}).get("confidence") if isinstance(planner, dict) else None,
        "planner_obligation_count": len(planner_obligations or ()),
        "planner_obligations": planner_obligations,
        "planner_call_request_context": planner_call.get("request", {}).get("context") if isinstance(planner_call, dict) else None,
        "normalized_obligation_count": len(normalized) if isinstance(normalized, list) else None,
        "normalized_obligations": normalized,
        "validation_return_count": len(validation_returns),
        "final_state": final_answer.get("state") if isinstance(final_answer, dict) else None,
        "final_text": final_answer.get("text") if isinstance(final_answer, dict) else None,
        "final_formula_visible": bool(final_answer.get("text") and ("công thức" in str(final_answer.get("text")).casefold() or "formula" in str(final_answer.get("text")).casefold())) if isinstance(final_answer, dict) else False,
        "final_claim_count": len(final_claims),
        "final_evidence_count": len(final_evidence),
        "final_evidence_ids": [item.get("evidence_id") for item in final_evidence if isinstance(item, dict)],
    }


def compare_q207_inputs(
    auto_trace: str | Path = TRACE_ROOT / "traces_release" / "170b0294-4d59-4187-b175-31743341cc5e.jsonl",
    ui_trace: str | Path = TRACE_ROOT / "traces_release" / "731d7ded-5459-4a4b-83e2-191484569c4e.jsonl",
) -> dict[str, Any]:
    """Compare actual trace inputs and provenance for the two Q207 turns."""
    auto = _trace_effective_input(Path(auto_trace))
    ui = _trace_effective_input(Path(ui_trace))
    numeric_signature = lambda item: [
        (
            str(obligation.get("kind")),
            str(obligation.get("concept_id")),
            str(obligation.get("period")),
            str(obligation.get("operation")),
        )
        for obligation in item.get("planner_obligations") or ()
        if isinstance(obligation, dict) and str(obligation.get("kind")) == "structured_fact"
    ]
    return {
        "schema": "delivery-q207-input-comparison/v1",
        "auto": auto,
        "ui": ui,
        "equivalence": {
            "same_user_text": auto.get("input_text") == ui.get("input_text"),
            "same_ticker_and_locale": (
                ((auto.get("resolved_context") or {}).get("intent_context") or {}).get("ticker")
                == ((ui.get("resolved_context") or {}).get("intent_context") or {}).get("ticker")
                and ((auto.get("resolved_context") or {}).get("intent_context") or {}).get("locale", "vi")
                == ((ui.get("resolved_context") or {}).get("intent_context") or {}).get("locale", "vi")
            ),
            "same_conversation_history": auto.get("conversation_context") == ui.get("conversation_context"),
            "same_planner_provider": auto.get("planner_provider") == ui.get("planner_provider"),
            "same_planner_model": auto.get("planner_model") == ui.get("planner_model"),
            "same_numeric_planner_signature": numeric_signature(auto) == numeric_signature(ui),
            "ui_has_extra_education_obligation": ui.get("planner_obligation_count", 0) > auto.get("planner_obligation_count", 0),
            "numeric_goal_is_semantically_equivalent": numeric_signature(auto) == numeric_signature(ui) and bool(numeric_signature(auto)),
            "state_diff_explained_by_obligation_shape": auto.get("final_state") != ui.get("final_state") and auto.get("planner_obligation_count") != ui.get("planner_obligation_count"),
        },
        "acceptance_constraints": [
            "Same question, resolved ticker/locale, provider, model, and equivalent numeric evidence require the numeric result/formula obligations to survive either planner decomposition.",
            "An extra education-shaped node must not erase or downgrade the direct numeric goal when the user's wording requests the calculation formula itself.",
            "The state difference is evidence of non-equivalent planner obligations; it is not evidence that the user input or conversation context differed.",
            "Source evidence is judged from structured receipt IDs/cells and rendered refs; a missing source URL in main text is not a failure when structured evidence is present.",
        ],
    }


def _default_saved_artifacts() -> dict[str, Path]:
    """Return only the three exact recorded turns that are gradable today.

    The two Q207 turns have the same question text, so their turn IDs are part
    of the identity match.  Variants and synthetic controls deliberately have
    no saved artifact until they are run after code freeze.
    """
    return {
        "Q207-plan-a": TRACE_ROOT / "release_additional_live" / "Q207.json",
        "Q207-plan-b": TRACE_ROOT / "traces_release" / "731d7ded-5459-4a4b-83e2-191484569c4e.jsonl",
        "Q203-original": TRACE_ROOT / "release_explanation_live" / "Q203.json",
    }


def _trace_observation(path: Path) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Read the final composition return from a saved JSONL history trace."""
    events = _trace_events(path)
    returns = _trace_call_result(events, "ai_chat.application.answer_composition.compose_answer")
    if not returns:
        return None
    answer = returns[-1].get("result")
    if not isinstance(answer, dict):
        return None
    effective = _trace_effective_input(path)
    observation = {
        "answer": _json_copy(answer),
        "evidence": _json_copy(answer.get("evidence") or []),
        "channel": "history",
    }
    identity = {
        "turn_id": effective.get("turn_id"),
        "input_text": effective.get("input_text"),
        "conversation_id": effective.get("conversation_id"),
        "kind": "history_trace",
    }
    return observation, identity


def _load_saved_artifact(path: Path) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Load an API snapshot or history trace without importing product code."""
    if path.suffix.casefold() == ".jsonl":
        return _trace_observation(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict):
        return None

    body: dict[str, Any] = raw
    snapshot = raw.get("snapshot")
    if isinstance(snapshot, dict):
        if isinstance(snapshot.get("body"), dict):
            body = snapshot["body"]
        elif snapshot.get("raw_body"):
            try:
                decoded = json.loads(snapshot["raw_body"])
            except (TypeError, json.JSONDecodeError):
                decoded = None
            if isinstance(decoded, dict):
                body = decoded
    if not isinstance(body.get("answer"), dict) and any(key in body for key in ("state", "text", "claims")):
        body = {"answer": body, "evidence": body.get("evidence") or []}
    if not isinstance(body.get("answer"), dict):
        return None
    request = raw.get("request") if isinstance(raw.get("request"), dict) else {}
    snapshot_dict = snapshot if isinstance(snapshot, dict) else {}
    identity = {
        "turn_id": raw.get("turn_id") or snapshot_dict.get("turn_id"),
        "input_text": request.get("text") or snapshot_dict.get("input_text") or raw.get("question") or body.get("input_text"),
        "conversation_id": raw.get("conversation_id") or snapshot_dict.get("conversation_id"),
        "kind": "api_snapshot",
    }
    return _json_copy(body), identity


def _case_matches_artifact(case: dict[str, Any], identity: dict[str, Any]) -> bool:
    """Require exact question text and, for recorded plans, exact turn ID."""
    if str(case.get("question") or "") != str(identity.get("input_text") or ""):
        return False
    recorded_plan = case.get("recorded_plan") or {}
    expected_turn = recorded_plan.get("turn_id")
    # Cases without a recorded turn are controlled replays.  They become
    # gradable only when a post-freeze runner explicitly records their turn.
    if not expected_turn:
        return False
    return str(expected_turn) == str(identity.get("turn_id") or "")


def _artifact_paths_from_directory(directory: str | Path) -> dict[str, Path]:
    root = Path(directory)
    if not root.is_dir():
        return {}
    paths: dict[str, Path] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.casefold() in {".json", ".jsonl"}:
            paths[str(path)] = path
    return paths


def audit_saved_outputs(
    fixture: dict[str, Any],
    *,
    saved_artifacts: dict[str, Path] | None = None,
    include_withheld: bool = False,
) -> dict[str, Any]:
    artifacts = saved_artifacts or _default_saved_artifacts()
    # Index each candidate once.  Identity is derived from the payload, never
    # from a filename or source_case_id, because one question can have two
    # planner turns and a source case can have many semantic variants.
    artifact_records: list[dict[str, Any]] = []
    for path in dict.fromkeys(Path(value) for value in artifacts.values()):
        loaded = _load_saved_artifact(path)
        if loaded is None:
            artifact_records.append({"path": str(path), "observation": None, "identity": {}, "load_error": True})
        else:
            observation, identity = loaded
            artifact_records.append({"path": str(path), "observation": observation, "identity": identity, "load_error": False})
    rows: list[dict[str, Any]] = []
    for raw_case in fixture.get("cases", ()):
        case = resolve_case(fixture, raw_case)
        if case.get("status") == "withheld" and not include_withheld:
            rows.append(score_case(case, {}))
            continue
        matches = [record for record in artifact_records if not record.get("load_error") and _case_matches_artifact(case, record.get("identity") or {})]
        if not matches:
            rows.append({
                "case_id": case.get("id"),
                "grade_status": "not_gradable",
                "reason": "saved_artifact_unmatched_identity",
                "source_status": (case.get("gold") or {}).get("source_status"),
                "expected_state": (case.get("gold") or {}).get("expected_state"),
                "observed_state": None,
                "failures": [],
                "required_components": {"delivered": 0, "total": len((case.get("gold") or {}).get("required_components") or ())},
                "artifact": None,
            })
            continue
        record = matches[0]
        observation = record.get("observation")
        if not isinstance(observation, dict):
            rows.append({
                "case_id": case.get("id"),
                "grade_status": "not_gradable",
                "reason": "saved_artifact_invalid",
                "source_status": "unavailable",
                "expected_state": (case.get("gold") or {}).get("expected_state"),
                "observed_state": None,
                "failures": [],
                "required_components": {"delivered": 0, "total": len((case.get("gold") or {}).get("required_components") or ())},
                "artifact": record.get("path"),
            })
            continue
        scored = score_case(case, observation)
        scored["artifact"] = record.get("path")
        scored["artifact_identity"] = record.get("identity")
        rows.append(scored)
    gradable = [row for row in rows if row.get("grade_status") == "graded"]
    component_total = sum(int((row.get("required_components") or {}).get("total") or 0) for row in gradable)
    component_delivered = sum(int((row.get("required_components") or {}).get("delivered") or 0) for row in gradable)
    case_index = _case_by_id(fixture)
    merge_cases = [
        row for row in gradable
        if (case_index.get(str(row.get("case_id")), {}).get("gold") or {}).get("distinct_fact_policy")
    ]
    duplicate_cases = [
        row for row in gradable
        if (case_index.get(str(row.get("case_id")), {}).get("gold") or {}).get("reference_fact_policy")
    ]
    gap_cases = [row for row in gradable if row.get("missing_gaps") or row.get("duplicate_gaps") or "gap_groups" in (next((item.get("gold") or {} for item in fixture.get("cases", ()) if item.get("id") == row.get("case_id")), {}))]
    metrics = {
        "case_denominator": len(gradable),
        "catalog_case_count": len(fixture.get("cases") or ()),
        "not_gradable_count": len(rows) - len(gradable),
        "required_components_delivered": {"numerator": component_delivered, "denominator": component_total, "rate": (component_delivered / component_total if component_total else None)},
        "false_full": {"numerator": sum(bool(row.get("false_full")) for row in gradable), "denominator": len(gradable)},
        "wrong_merge": {"numerator": sum(bool(row.get("wrong_merge")) for row in merge_cases), "denominator": len(merge_cases)},
        "duplicate_fact": {"numerator": sum(bool(row.get("duplicate_fact")) for row in duplicate_cases), "denominator": len(duplicate_cases)},
        "missing_gaps": {"numerator": sum(len(row.get("missing_gaps") or ()) for row in gap_cases), "denominator": len(gap_cases)},
        "duplicate_gaps": {"numerator": sum(len(row.get("duplicate_gaps") or ()) for row in gap_cases), "denominator": len(gap_cases)},
    }
    return {"rows": rows, "metrics": metrics}


def _md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(report: dict[str, Any], comparison: dict[str, Any], fixture_path: Path) -> str:
    metrics = report.get("metrics") or {}
    lines = [
        "# Delivery acceptance audit",
        "",
        f"Fixture: `{fixture_path}` (SHA-256 `{fixture_hash(fixture_path)}`)",
        "",
        "Gold is question-derived from the frozen questions, recorded planner payloads, and accepted source receipts. Normalizer output and renderer output are observations.",
        "",
        "## Saved output results",
        "",
        "| Case | Grade | Source | State | Components | Failure / reason |",
        "|---|---|---|---|---:|---|",
    ]
    for row in report.get("rows") or ():
        component = row.get("required_components") or {}
        lines.append("| " + " | ".join([
            _md_cell(row.get("case_id")),
            _md_cell(row.get("grade_status")),
            _md_cell(row.get("source_status")),
            _md_cell(row.get("observed_state") or row.get("reason")),
            _md_cell(f"{component.get('delivered', 0)}/{component.get('total', 0)}"),
            _md_cell("; ".join(row.get("failures") or ()) or row.get("reason") or ""),
        ]) + " |")
    lines.extend([
        "",
        "## Metrics and denominators",
        "",
        f"- Required components delivered: `{metrics.get('required_components_delivered')}`.",
        f"- False full: `{metrics.get('false_full')}`.",
        f"- Wrong merge: `{metrics.get('wrong_merge')}`.",
        f"- Duplicate same-fact displays: `{metrics.get('duplicate_fact')}`.",
        f"- Missing gaps: `{metrics.get('missing_gaps')}`.",
        f"- Duplicate gaps: `{metrics.get('duplicate_gaps')}`.",
        f"- Graded case denominator: `{metrics.get('case_denominator')}`; not gradable: `{metrics.get('not_gradable_count')}`; catalog cases including reserved slots: `{metrics.get('catalog_case_count')}`.",
        "",
        "## Q207 effective-input comparison",
        "",
        "| Constraint | Result |",
        "|---|---|",
    ])
    for key, value in (comparison.get("equivalence") or {}).items():
        lines.append(f"| `{key}` | `{value}` |")
    lines.extend([
        "",
        "The saved traces have the same user text, resolved ticker/locale, provider, model, and numeric planner signature. Their conversation IDs are different and both contexts are empty. The UI planner adds an education-shaped obligation; that obligation shape explains the state difference but cannot be allowed to erase the direct formula deliverable.",
        "",
        "## First red evidence",
        "",
        "- Q207 has accepted source evidence and a verified derived claim containing the formula, while the published text omits the formula. This is a render/contract failure and a false `full`, not source unavailability.",
        "- Q203 has source evidence for the same DGW fact in both routes, but the saved text repeats the value and emits overlapping missing-operation notices. This is a duplicate same-fact/gap-composition failure, not a missing-source verdict.",
        "",
        "## Re-run",
        "",
        "```text",
        "python scripts/audit_delivery_acceptance.py",
        "python backend/manage.py test ai_chat.tests_delivery_acceptance --settings=config.test_sqlite_settings",
        "```",
    ])
    return "\n".join(lines) + "\n"


def run_audit(
    *,
    fixture_path: str | Path = DEFAULT_FIXTURE,
    output_dir: str | Path = DEFAULT_OUTPUT,
    include_withheld: bool = False,
    saved_artifacts: dict[str, Path] | None = None,
    artifacts_dir: str | Path | None = None,
) -> dict[str, Any]:
    fixture_path = Path(fixture_path)
    fixture = load_fixture(fixture_path)
    if artifacts_dir is not None:
        saved_artifacts = _artifact_paths_from_directory(artifacts_dir)
    report = audit_saved_outputs(fixture, saved_artifacts=saved_artifacts, include_withheld=include_withheld)
    comparison = compare_q207_inputs()
    result = {
        "schema": "delivery-acceptance-audit/v1",
        "fixture": str(fixture_path),
        "fixture_sha256": fixture_hash(fixture_path),
        "catalog": {
            "total": len(fixture.get("cases") or ()),
            "active": sum(item.get("status") == "active" for item in fixture.get("cases") or ()),
            "withheld_reserved": sum(item.get("status") == "withheld" for item in fixture.get("cases") or ()),
        },
        "saved": report,
        "q207_input_comparison": comparison,
        "negative_controls": fixture.get("negative_controls") or [],
    }
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    (output_path / "acceptance_audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    (output_path / "q207_input_context_matrix.json").write_text(json.dumps(comparison, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    (output_path / "acceptance_audit.md").write_text(render_markdown(report, comparison, fixture_path), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--include-withheld", action="store_true")
    parser.add_argument(
        "--live-dir", "--artifacts-dir", dest="artifacts_dir",
        help="recursively inspect saved .json/.jsonl outputs and grade only exact question/turn matches",
    )
    parser.add_argument(
        "--artifact-map", type=str,
        help="JSON object mapping optional labels to saved .json/.jsonl paths; identity is still checked",
    )
    parser.add_argument("--fail-on-red", action="store_true", help="return 1 when a gradable saved case fails")
    args = parser.parse_args(argv)
    saved_artifacts = None
    if args.artifact_map:
        map_path = Path(args.artifact_map)
        decoded = json.loads(map_path.read_text(encoding="utf-8"))
        if not isinstance(decoded, dict):
            raise SystemExit("--artifact-map must contain a JSON object")
        saved_artifacts = {str(key): Path(str(value)) for key, value in decoded.items()}
    result = run_audit(
        fixture_path=args.fixture,
        output_dir=args.output_dir,
        include_withheld=args.include_withheld,
        saved_artifacts=saved_artifacts,
        artifacts_dir=args.artifacts_dir,
    )
    print(json.dumps({"metrics": result["saved"]["metrics"], "output_dir": args.output_dir}, ensure_ascii=False, indent=2))
    if args.fail_on_red:
        return 1 if any(not row.get("passed", False) for row in result["saved"]["rows"] if row.get("grade_status") == "graded") else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
