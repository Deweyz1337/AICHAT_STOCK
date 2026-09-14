"""Audit fresh investor-diagnostic turns against the frozen delivery fixture.

The ordinary delivery audit grades only the three historical turns whose
question text and recorded planner turn IDs are frozen in the fixture.  A
post-freeze runner gets new turn IDs, so reusing that exact-ID rule would make
fresh evidence permanently ungradable.  This companion report has a narrower
identity contract: the runner catalog ID must map to the catalog row and the
saved request text must equal that row byte-for-byte.  A fixture case is then
used only for its reviewed semantic/source gold; no old turn ID is treated as
the fresh turn's identity.

The script reads saved JSON/JSONL artifacts only.  It never starts a service,
sends a request, imports the product normalizer/renderer, or changes data.
Cases marked ``semantic_review`` are reported for human review and are kept
out of every numerical denominator.  In particular, the fresh Q306 gross
profit question is not compared with synthetic fixture values and Q308 is not
forced to produce a reference-only answer when its lookup is complete.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import audit_delivery_acceptance as base  # noqa: E402


DEFAULT_FIXTURE = ROOT / "scripts" / "fixtures" / "delivery_acceptance.v1.json"
DEFAULT_CATALOG = ROOT / "scripts" / "fixtures" / "delivery_acceptance_live_catalog.v1.jsonl"
DEFAULT_LIVE_DIR = ROOT / "output" / "delivery_contract_20260914" / "live"
DEFAULT_OUTPUT = ROOT / "output" / "delivery_contract_20260914" / "evaluation" / "live"


# These prompts deliberately need a reviewer or a post-freeze source-specific
# gold record.  Keeping this allowlist here prevents a synthetic source bundle
# from silently turning a live-only regression into a numerical pass/fail.
SEMANTIC_REVIEW_IDS = {
    "Q304",  # Formula is explicitly negated; inspect publication semantics.
    "Q303",  # "Doanh thu" omits "thuần"; the metric needs human adjudication.
    "Q323",  # No-cutoff alias of the same generic-metric prompt.
    "Q306",  # Gross-profit source values are not in the accepted Q207 bundle.
    "Q308",  # Reference role depends on exact live source completeness.
    "Q311",  # SSI source/period requires a matching post-freeze source record.
    "Q312",  # MSN relationship completeness requires a matching live record.
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_catalog(path: str | Path) -> list[dict[str, Any]]:
    catalog_path = Path(path)
    rows: list[dict[str, Any]] = []
    with catalog_path.open(encoding="utf-8-sig") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid catalog JSON at line {line_number}: {exc}") from exc
            if not isinstance(row, dict):
                raise ValueError(f"catalog line {line_number} is not an object")
            case_id = str(row.get("id") or "")
            question = str(row.get("question") or "")
            if not re.fullmatch(r"Q[0-9]+(?:_[0-9]+)?", case_id):
                raise ValueError(f"invalid catalog id {case_id!r} at line {line_number}")
            if not question:
                raise ValueError(f"empty question for {case_id}")
            if "known_as_of" not in row:
                raise ValueError(f"missing known_as_of for {case_id}")
            rows.append(dict(row))
    ids = [str(row["id"]) for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("catalog IDs must be unique")
    return rows


def _artifact_paths(directory: str | Path) -> list[Path]:
    root = Path(directory)
    if root.is_file() and root.suffix.casefold() in {".json", ".jsonl"}:
        return [root]
    if not root.is_dir():
        return []
    paths: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        suffix = path.suffix.casefold()
        # The diagnostics runner writes manifest/summary/preflight JSON next
        # to Q### answer snapshots.  Only Q### JSON is an answer candidate;
        # history traces remain eligible even when their filename is a UUID.
        if suffix == ".json" and not re.fullmatch(r"Q[0-9]+(?:_[0-9]+)?", path.stem):
            continue
        if suffix in {".json", ".jsonl"}:
            paths.append(path)
    return sorted(paths)


def _decode_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _snapshot_body(raw: dict[str, Any]) -> dict[str, Any]:
    snapshot = raw.get("snapshot")
    if not isinstance(snapshot, dict):
        return {}
    body = snapshot.get("body")
    if isinstance(body, dict):
        return body
    raw_body = snapshot.get("raw_body")
    if raw_body:
        try:
            decoded = json.loads(raw_body)
        except (TypeError, json.JSONDecodeError):
            decoded = None
        if isinstance(decoded, dict):
            return decoded
    return {}


def _declared_catalog_id(path: Path, raw: Any) -> str | None:
    """Read the runner's catalog identity, with a filename fallback.

    The filename fallback supports the current ``run_investor_diagnostics``
    output (Q301.json).  It is still subject to exact question equality below,
    so an unrelated historical Q207 artifact cannot be reused as Q301.
    """
    if isinstance(raw, dict):
        for key in ("catalog_id", "case_id", "id"):
            value = raw.get(key)
            if isinstance(value, str) and re.fullmatch(r"Q[0-9]+(?:_[0-9]+)?", value):
                return value
        request = raw.get("request")
        if isinstance(request, dict):
            for key in ("catalog_id", "case_id"):
                value = request.get(key)
                if isinstance(value, str) and re.fullmatch(r"Q[0-9]+(?:_[0-9]+)?", value):
                    return value
    stem = path.stem
    return stem if re.fullmatch(r"Q[0-9]+(?:_[0-9]+)?", stem) else None


def _raw_identity(path: Path, raw: Any, loaded: tuple[dict[str, Any], dict[str, Any]] | None) -> dict[str, Any]:
    observation, identity = loaded if loaded else ({}, {})
    identity = dict(identity or {})
    snapshot = _snapshot_body(raw) if isinstance(raw, dict) else {}
    request = raw.get("request") if isinstance(raw, dict) and isinstance(raw.get("request"), dict) else {}
    identity.setdefault("input_text", request.get("text") or snapshot.get("input_text"))
    identity.setdefault("turn_id", raw.get("turn_id") if isinstance(raw, dict) else None)
    identity.setdefault("conversation_id", raw.get("conversation_id") if isinstance(raw, dict) else None)
    if isinstance(request, dict) and "known_as_of" in request:
        identity["known_as_of"] = request.get("known_as_of")
    elif isinstance(raw, dict) and "known_as_of" in raw:
        identity["known_as_of"] = raw.get("known_as_of")
    elif isinstance(snapshot, dict) and "known_as_of" in snapshot:
        identity["known_as_of"] = snapshot.get("known_as_of")
    identity["catalog_id"] = _declared_catalog_id(path, raw)
    identity["path"] = str(path)
    identity["artifact_kind"] = identity.get("kind") or ("history_trace" if path.suffix.casefold() == ".jsonl" else "api_snapshot")
    identity["observation_loaded"] = loaded is not None and isinstance(observation, dict)
    return identity


def _raw_status(raw: Any, observation: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"execution": None, "answer_present": False, "state": None}
    answer = observation.get("answer") if isinstance(observation, dict) else None
    if not isinstance(answer, dict):
        answer = None
    snapshot = _snapshot_body(raw)
    execution = raw.get("execution")
    if not execution and isinstance(raw.get("snapshot"), dict):
        execution = raw["snapshot"].get("status")
    error_text = json.dumps(raw, ensure_ascii=False).casefold()
    source_error = any(
        token in error_text
        for token in (
            "source unavailable",
            "không tìm thấy nguồn",
            "không có dữ liệu nguồn",
            "retrieval_unavailable",
            "source_unavailable",
        )
    )
    return {
        "execution": execution,
        "answer_present": answer is not None,
        "state": answer.get("state") if answer else snapshot.get("state"),
        "answer_text_present": bool(answer and str(answer.get("text") or "").strip()),
        "source_error_signal": source_error,
    }


def _read_candidate(path: Path) -> dict[str, Any]:
    raw = _decode_json(path) if path.suffix.casefold() == ".json" else None
    loaded = base._load_saved_artifact(path)
    if loaded:
        observation, _identity = loaded
    else:
        observation = None
    identity = _raw_identity(path, raw, loaded)
    status = _raw_status(raw, observation)
    if loaded is None and path.suffix.casefold() == ".jsonl":
        # A trace can still carry a useful execution identity even when its
        # composition return is absent.  Its effective input is independent
        # of the old recorded turn ID and exact question matching still applies.
        try:
            effective = base._trace_effective_input(path)
        except (OSError, TypeError, ValueError):
            effective = {}
        identity.update(
            {
                key: effective.get(key)
                for key in ("turn_id", "conversation_id", "input_text")
                if effective.get(key) is not None
            }
        )
        # Effective-input summaries do not currently expose known_as_of, but
        # the trace request call does.  Preserve it for cutoff identity.
        try:
            events = base._trace_events(path)
            request_calls = [
                item
                for item in events
                if item.get("method") == "ai_chat.application.intent_state.resolve_conversation_request"
                and item.get("event") == "call"
            ]
            trace_request = (request_calls[-1].get("arguments") or {}).get("request") if request_calls else {}
            if isinstance(trace_request, dict) and "known_as_of" in trace_request:
                identity["known_as_of"] = trace_request.get("known_as_of")
        except (OSError, TypeError, ValueError):
            pass
        status["execution"] = status.get("execution") or "trace_incomplete"
        status["source_error_signal"] = False
    return {
        "path": str(path),
        "raw": raw,
        "observation": observation,
        "identity": identity,
        "status": status,
    }


def _match_candidates(catalog: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Map each catalog ID to at most one exact-identity candidate.

    A declared but unknown catalog ID is never rescued by a matching
    ``source_case_id`` or similar field.  Candidates without an ID may use
    exact question text only when that text identifies one catalog row.
    """
    by_id = {str(row["id"]): row for row in catalog}
    by_question: dict[str, list[dict[str, Any]]] = {}
    for row in catalog:
        by_question.setdefault(str(row["question"]), []).append(row)
    matches: dict[str, dict[str, Any]] = {}
    unmatched: list[dict[str, Any]] = []
    for candidate in candidates:
        identity = candidate.get("identity") or {}
        declared_id = identity.get("catalog_id")
        question = identity.get("input_text")
        target: dict[str, Any] | None = None
        mismatch_reason = None
        if declared_id:
            target = by_id.get(str(declared_id))
            if target is None:
                mismatch_reason = "unknown_catalog_id"
            elif str(question or "") != str(target.get("question") or ""):
                mismatch_reason = "catalog_id_question_mismatch"
            elif "known_as_of" not in identity:
                mismatch_reason = "known_as_of_missing"
            elif identity.get("known_as_of") != target.get("known_as_of"):
                mismatch_reason = "known_as_of_mismatch"
        else:
            exact = by_question.get(str(question or ""), [])
            if len(exact) == 1 and "known_as_of" in identity and identity.get("known_as_of") == exact[0].get("known_as_of"):
                target = exact[0]
            elif len(exact) == 1 and "known_as_of" not in identity:
                mismatch_reason = "known_as_of_missing"
            elif len(exact) == 1:
                mismatch_reason = "known_as_of_mismatch"
            else:
                mismatch_reason = "question_unmatched_or_ambiguous"
        if mismatch_reason or target is None:
            candidate["match_error"] = mismatch_reason or "unmatched"
            unmatched.append(candidate)
            continue
        target_id = str(target["id"])
        if target_id in matches:
            candidate["match_error"] = "duplicate_artifact_for_catalog_id"
            unmatched.append(candidate)
            continue
        candidate["matched_catalog_id"] = target_id
        candidate["identity_match"] = "catalog_id_and_exact_question" if declared_id else "exact_question"
        matches[target_id] = candidate
    return matches, unmatched


def _review_row(case: dict[str, Any], candidate: dict[str, Any] | None, reason: str | None = None) -> dict[str, Any]:
    identity = (candidate or {}).get("identity") or {}
    status = (candidate or {}).get("status") or {}
    return {
        "catalog_id": case.get("id"),
        "case_id": case.get("_fixture_case_id") or case.get("fixture_case_id"),
        "question": case.get("question"),
        "evaluation_class": "semantic_review",
        "grade_status": "semantic_review",
        "passed": None,
        "reason": reason or "review_only_not_numerically_gradable",
        "artifact": (candidate or {}).get("path"),
        "identity_match": (candidate or {}).get("identity_match") or identity.get("identity_match"),
        "fresh_turn_id": identity.get("turn_id"),
        "request_known_as_of": identity.get("known_as_of"),
        "execution": status.get("execution"),
        "observed_state": status.get("state"),
        "source_status": "review_only",
        "render_status": "published" if status.get("answer_text_present") else "unknown",
        "failures": [],
        "required_components": {"delivered": 0, "total": 0},
    }


def _review_checks(
    fixture: dict[str, Any],
    catalog_case: dict[str, Any],
    gold_case: dict[str, Any] | None,
    candidate: dict[str, Any] | None,
) -> dict[str, Any]:
    """Expose review dimensions without turning them into numeric gold.

    These checks let a reviewer inspect formula/operand visibility, source
    receipt presence, reference wording, and formula binding while a case is
    still under semantic adjudication.  They are observations, never pass or
    fail inputs for the numerical metrics.
    """
    observation = (candidate or {}).get("observation")
    answer, evidence, routing, text = base._answer_parts(observation)
    folded = base._fold(text)
    checks: dict[str, Any] = {
        "published_text": bool(text.strip()),
        "observed_state": answer.get("state"),
        "claim_count": len(base._claims(observation)),
        "source_evidence_count": len(base._evidence(observation)),
        "formula_visible": "công thức" in folded or "formula" in folded,
        "requested_formula_wording": any(
            token in base._fold(catalog_case.get("question"))
            for token in ("công thức", "cách tính", "thay số")
        ),
    }
    if gold_case and str(catalog_case.get("id")) not in {"Q306", "Q326"}:
        resolved = base.resolve_case(fixture, gold_case)
        source_data = resolved.get("source_data") or {}
        facts = {str(item.get("fact_id")): item for item in source_data.get("facts") or ()}
        operand_visibility: dict[str, bool] = {}
        for goal in (resolved.get("gold") or {}).get("goals") or ():
            for fact_id in goal.get("operand_fact_ids") or ():
                fact = facts.get(str(fact_id)) or {}
                operand_visibility[str(fact_id)] = base._contains_numeric(
                    text, fact.get("value"), fact.get("unit")
                )
        checks["accepted_operand_visibility"] = operand_visibility
    elif str(catalog_case.get("id")) in {"Q306", "Q326"}:
        checks["accepted_operand_visibility"] = "withheld_synthetic_not_compared"
    blocks = base._blocks(observation)
    checks["formula_block_goal_ids"] = [
        [str(value) for value in block.get("obligation_ids") or ()]
        for block in blocks
        if block.get("kind") == "formula"
        or "công thức" in base._fold(block.get("text"))
        or "formula" in base._fold(block.get("text"))
    ]
    if str(catalog_case.get("id")) in {"Q308", "Q328"}:
        checks["reference_wording_observed"] = base._reference_wording(text)
        checks["reference_block_count"] = sum(block.get("kind") == "reference" for block in blocks)
    if str(catalog_case.get("id")) in {"Q303", "Q323"}:
        checks["metric_adjudication_required"] = True
        checks["observed_requested_metrics"] = [
            str(value)
            for value in ((routing.get("semantic_validation") or {}).get("obligations") or ())
            if isinstance(value, dict)
            for value in (value.get("required_metrics") or value.get("matched_metrics") or ())
        ]
    return checks


def _not_gradable_row(
    case: dict[str, Any],
    candidate: dict[str, Any] | None,
    reason: str,
    *,
    failure_class: str | None = None,
) -> dict[str, Any]:
    identity = (candidate or {}).get("identity") or {}
    status = (candidate or {}).get("status") or {}
    source_signal = bool(status.get("source_error_signal"))
    classification = failure_class or ("source_unavailable" if source_signal else "not_gradable")
    if candidate and status.get("execution") == "completed" and not status.get("answer_present"):
        classification = "render_failure"
    return {
        "catalog_id": case.get("id"),
        "case_id": case.get("_fixture_case_id") or case.get("fixture_case_id"),
        "question": case.get("question"),
        "evaluation_class": "numeric_acceptance",
        "grade_status": "not_gradable",
        "passed": False if classification == "render_failure" else None,
        "reason": reason,
        "failure_class": classification,
        "artifact": (candidate or {}).get("path"),
        "identity_match": (candidate or {}).get("identity_match") or identity.get("identity_match"),
        "fresh_turn_id": identity.get("turn_id"),
        "request_known_as_of": identity.get("known_as_of"),
        "execution": status.get("execution"),
        "observed_state": status.get("state"),
        "expected_state": (case.get("gold") or {}).get("expected_state"),
        "source_status": "unavailable" if classification == "source_unavailable" else "unknown",
        "render_status": "missing" if classification == "render_failure" else "unknown",
        "failures": [],
        "required_components": {"delivered": 0, "total": len((case.get("gold") or {}).get("required_components") or ())},
    }


def _score_numeric(
    fixture: dict[str, Any], case: dict[str, Any], candidate: dict[str, Any]
) -> dict[str, Any]:
    observation = candidate.get("observation")
    status = candidate.get("status") or {}
    if not isinstance(observation, dict):
        return _not_gradable_row(case, candidate, "live_artifact_has_no_published_answer")
    answer = observation.get("answer")
    if not isinstance(answer, dict):
        return _not_gradable_row(case, candidate, "live_artifact_has_no_published_answer")
    resolved = base.resolve_case(fixture, case)
    source_ok, source_reason = base._source_available(
        observation,
        resolved.get("source_data"),
        (resolved.get("gold") or {}).get("goals") or (),
    )
    if not source_ok:
        row = _not_gradable_row(
            case,
            candidate,
            "live_answer_source_unavailable",
            failure_class="source_unavailable",
        )
        row["source_reason"] = source_reason
        row["render_status"] = "published" if status.get("answer_text_present") else "missing"
        return row
    scored = base.score_case(resolved, observation)
    _adjudicate_q203_limitations(scored, resolved, observation)
    scored.update(
        {
            "catalog_id": case.get("id"),
            "case_id": case.get("_fixture_case_id") or case.get("id"),
            "question": case.get("question"),
            "evaluation_class": "numeric_acceptance",
            "identity_match": candidate.get("identity_match") or (candidate.get("identity") or {}).get("identity_match"),
            "artifact": candidate.get("path"),
            "fresh_turn_id": (candidate.get("identity") or {}).get("turn_id"),
            "request_known_as_of": (candidate.get("identity") or {}).get("known_as_of"),
            "execution": status.get("execution"),
            "render_status": "published" if status.get("answer_text_present") else "missing",
            "failure_class": "pass" if scored.get("passed") else "contract_failure",
        }
    )
    return scored


def _adjudicate_q203_limitations(
    scored: dict[str, Any], case: dict[str, Any], observation: dict[str, Any]
) -> None:
    """Correct the Q203 saved-output matcher using explicit root-gap text.

    The frozen Q203 gold asks for a comparison limitation and an explanation
    limitation.  The historical scorer only attached limitation components to
    goals whose kind was ``missing_operation``/``missing_explanation``; the
    original recorded plan uses ``numeric_operation``/``issuer_explanation``.
    That shape mismatch made explicit Vietnamese limitation sentences appear
    missing.  This small post-score adjudication stays in the live audit path,
    records the evidence, and keeps an unrelated generic entity warning as a
    separate UX finding.
    """
    if str(case.get("source_case_id") or "") != "Q203":
        return
    gold = case.get("gold") or {}
    required = {
        str(item.get("goal_id")): str(item.get("component"))
        for item in gold.get("required_components") or ()
        if isinstance(item, dict)
    }
    if required.get("change") != "limitation" or required.get("explanation") != "limitation":
        return
    text = base._limitation_text(observation)
    folded = base._fold(text)
    sentences = [part for part in re.split(r"[.!?\n]+", folded) if part.strip()]

    def count(tokens: tuple[str, ...]) -> int:
        return sum(any(token in sentence for token in tokens) for sentence in sentences)

    comparison_count = count(("hai kỳ", "kỳ báo cáo", "chưa đủ kỳ"))
    calculation_count = count(("mức thay đổi", "phép tính", "tính toán", "so sánh"))
    explanation_count = count(("tuyên bố giải trình", "giải trình", "nguyên nhân"))
    comparison_delivered = comparison_count >= 1 and calculation_count >= 1
    explanation_delivered = explanation_count >= 1

    component_failures = list(scored.get("component_failures") or ())
    component_failures = [
        value
        for value in component_failures
        if value not in {"change:limitation", "explanation:limitation"}
    ]
    delivered = int((scored.get("required_components") or {}).get("delivered") or 0)
    for key, present in (
        ("change:limitation", comparison_delivered),
        ("explanation:limitation", explanation_delivered),
    ):
        was_missing = key in (scored.get("component_failures") or ())
        if present and was_missing:
            delivered += 1
        if not present and key not in component_failures:
            component_failures.append(key)
    scored["component_failures"] = component_failures
    required_total = int((scored.get("required_components") or {}).get("total") or 0)
    scored["required_components"] = {"delivered": delivered, "total": required_total}

    # One sentence carries both comparison and calculation signals, so it is
    # one root gap.  The explanation sentence is a second independent root
    # gap.  The scorer's lexical signal list does not include "mức thay đổi".
    gap_groups = gold.get("gap_groups") or ()
    missing_gaps: list[str] = []
    duplicate_gaps: list[str] = []
    for group in gap_groups:
        group_id = str(group.get("group_id") or "gap")
        signals = tuple(str(value) for value in group.get("signals") or ())
        if group_id == "missing-comparison":
            occurrences = min(comparison_count, calculation_count)
        elif group_id == "missing-explanation":
            occurrences = explanation_count
        else:
            occurrences = 0
        if not occurrences:
            missing_gaps.append(group_id)
        if occurrences > int(group.get("max_occurrences") or 1):
            duplicate_gaps.append(group_id)
    scored["missing_gaps"] = missing_gaps
    scored["duplicate_gaps"] = duplicate_gaps

    failures = [
        value
        for value in scored.get("failures") or ()
        if not (
            value.startswith("component:change:limitation")
            or value.startswith("component:explanation:limitation")
            or value == "missing_gap:missing-comparison"
            or value == "missing_gap:missing-explanation"
        )
    ]
    failures.extend(f"component:{value}" for value in component_failures if f"component:{value}" not in failures)
    failures.extend(f"missing_gap:{value}" for value in missing_gaps if f"missing_gap:{value}" not in failures)
    failures.extend(f"duplicate_gap:{value}" for value in duplicate_gaps if f"duplicate_gap:{value}" not in failures)

    # The third group is a generic entity/scope warning.  It is recorded as a
    # separate UX issue, rather than being misreported as another comparison
    # gap or as evidence that either root limitation was absent.
    reason_groups = [
        group
        for block in base._blocks(observation)
        if block.get("kind") == "limitation"
        for group in block.get("reason_groups") or ()
    ]
    extra_groups = [
        group
        for group in reason_groups
        if not str(group.get("group_id") or "").startswith(("comparison_period:", "company_explanation:"))
    ]
    scored["manual_adjudication"] = {
        "status": "matcher_corrected",
        "comparison_limitation_present": comparison_delivered,
        "explanation_limitation_present": explanation_delivered,
        "comparison_and_calculation_same_root_gap": min(comparison_count, calculation_count) == 1,
        "extra_unmapped_limitation_groups": [str(group.get("group_id")) for group in extra_groups],
        "note": "Explicit 'hai kỳ ... mức thay đổi' and 'tuyên bố giải trình' satisfy the two requested root limitations; the generic entity/scope notice is tracked separately.",
    }
    if extra_groups:
        failures.append(f"extra_unmapped_limitation:{len(extra_groups)}")
        scored["extra_unmapped_limitations"] = len(extra_groups)
    else:
        scored["extra_unmapped_limitations"] = 0
    scored["failures"] = list(dict.fromkeys(failures))
    scored["passed"] = not scored["failures"]
    scored["false_full"] = str(scored.get("observed_state") or "") == "full" and bool(scored["failures"])


def _metrics(
    fixture: dict[str, Any],
    catalog: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    unmatched: list[dict[str, Any]],
) -> dict[str, Any]:
    graded = [row for row in rows if row.get("grade_status") == "graded"]
    review = [row for row in rows if row.get("grade_status") == "semantic_review"]
    not_gradable = [row for row in rows if row.get("grade_status") == "not_gradable"]
    total_components = sum(int((row.get("required_components") or {}).get("total") or 0) for row in graded)
    delivered_components = sum(int((row.get("required_components") or {}).get("delivered") or 0) for row in graded)
    fixture_by_id = {str(item.get("id")): item for item in fixture.get("cases") or ()}
    distinct = [
        row
        for row in graded
        if (fixture_by_id.get(str(row.get("case_id")), {}).get("gold") or {}).get("distinct_fact_policy")
    ]
    duplicates = [
        row
        for row in graded
        if (fixture_by_id.get(str(row.get("case_id")), {}).get("gold") or {}).get("reference_fact_policy")
    ]
    gap_rows = [
        row
        for row in graded
        if (fixture_by_id.get(str(row.get("case_id")), {}).get("gold") or {}).get("gap_groups")
    ]
    return {
        "catalog_case_count": len(catalog),
        "artifact_matched_count": sum(row.get("artifact") is not None for row in rows),
        "artifact_unmatched_count": len(unmatched),
        "numerical_case_denominator": len(graded),
        "semantic_review_count": len(review),
        "not_gradable_count": len(not_gradable),
        "source_unavailable_count": sum(row.get("failure_class") == "source_unavailable" for row in not_gradable),
        "render_failure_count": sum(row.get("failure_class") == "render_failure" for row in not_gradable),
        "required_components_delivered": {
            "numerator": delivered_components,
            "denominator": total_components,
            "rate": delivered_components / total_components if total_components else None,
        },
        "false_full": {"numerator": sum(bool(row.get("false_full")) for row in graded), "denominator": len(graded)},
        "wrong_merge": {"numerator": sum(bool(row.get("wrong_merge")) for row in distinct), "denominator": len(distinct)},
        "duplicate_fact": {"numerator": sum(bool(row.get("duplicate_fact")) for row in duplicates), "denominator": len(duplicates)},
        "missing_gaps": {"numerator": sum(len(row.get("missing_gaps") or ()) for row in gap_rows), "denominator": len(gap_rows)},
        "duplicate_gaps": {"numerator": sum(len(row.get("duplicate_gaps") or ()) for row in gap_rows), "denominator": len(gap_rows)},
        "extra_unmapped_limitations": {
            "numerator": sum(int(row.get("extra_unmapped_limitations") or 0) for row in graded),
            "denominator": len(graded),
        },
    }


def audit_live(
    *,
    fixture_path: str | Path = DEFAULT_FIXTURE,
    catalog_path: str | Path = DEFAULT_CATALOG,
    live_dir: str | Path = DEFAULT_LIVE_DIR,
    output_dir: str | Path = DEFAULT_OUTPUT,
) -> dict[str, Any]:
    fixture = base.load_fixture(fixture_path)
    catalog = _load_catalog(catalog_path)
    candidates = [_read_candidate(path) for path in _artifact_paths(live_dir)]
    matches, unmatched = _match_candidates(catalog, candidates)
    fixture_cases = {str(item["id"]): item for item in fixture.get("cases") or ()}
    rows: list[dict[str, Any]] = []
    for catalog_case in catalog:
        catalog_id = str(catalog_case["id"])
        fixture_case_id = catalog_case.get("fixture_case_id")
        raw_case = fixture_cases.get(str(fixture_case_id)) if fixture_case_id else None
        candidate = matches.get(catalog_id)
        catalog_status = str(catalog_case.get("catalog_status") or "")
        fixture_review = str(fixture_case_id or "") in {
            "Q207-multigoal-binding",
            "Q203-r1r2-reference",
        }
        if (
            catalog_id in SEMANTIC_REVIEW_IDS
            or "review" in catalog_status
            or fixture_review
            or raw_case is None
        ):
            review_row = _review_row(catalog_case, candidate)
            review_row["review_checks"] = _review_checks(fixture, catalog_case, raw_case, candidate)
            if raw_case:
                review_row["gold_question"] = raw_case.get("question")
                review_row["expected_state"] = (raw_case.get("gold") or {}).get("expected_state")
            rows.append(review_row)
            continue
        if candidate is None:
            missing_case = dict(catalog_case)
            if raw_case:
                missing_case["gold"] = raw_case.get("gold")
            rows.append(_not_gradable_row(missing_case, None, "live_artifact_missing_or_identity_unmatched"))
            continue
        # score_numeric resolves the reviewed fixture case from its explicit
        # mapping.  The catalog ID remains the report identity and is never
        # substituted for the historical recorded planner turn ID.
        scored_row = _score_numeric(
            fixture,
            {
                **raw_case,
                "id": catalog_id,
                "_fixture_case_id": fixture_case_id,
            },
            candidate,
        )
        scored_row["question"] = catalog_case["question"]
        scored_row["gold_question"] = raw_case.get("question")
        rows.append(scored_row)
    report = {
        "schema": "delivery-acceptance-live-audit/v1",
        "evidence_class": (
            "candidate_runtime_snapshot"
            if "candidate" in f"{live_dir} {catalog_path}".casefold()
            else "fresh_live_saved_snapshot"
        ),
        "fixture": str(fixture_path),
        "fixture_sha256": _sha256(Path(fixture_path)),
        "catalog": {
            "path": str(catalog_path),
            "sha256": _sha256(Path(catalog_path)),
            "known_as_of": sorted({str(row.get("known_as_of")) for row in catalog}),
            "ids": [str(row["id"]) for row in catalog],
        },
        "live_dir": str(live_dir),
        "rows": rows,
        "unmatched_artifacts": [
            {
                "artifact": item.get("path"),
                "declared_catalog_id": (item.get("identity") or {}).get("catalog_id"),
                "question": (item.get("identity") or {}).get("input_text"),
                "reason": item.get("match_error") or "unmatched",
            }
            for item in unmatched
        ],
        "metrics": _metrics(fixture, catalog, rows, unmatched),
        "denominator_policy": [
            "Only rows with exact catalog identity and a reviewed fixture_case_id are numerical candidates.",
            "Fresh turn IDs are recorded as evidence and are never compared with historical recorded_plan.turn_id values.",
            "Q306, Q308, Q311, and Q312 remain semantic review; Q306 synthetic gross-profit values and Q308 reference-role completeness are not numerically scored.",
            "Source-unavailable and completed-without-published-answer are reported separately from graded contract failures.",
        ],
    }
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    (output_path / "acceptance_live.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    (output_path / "acceptance_live.md").write_text(render_markdown(report), encoding="utf-8")
    return report


def _md(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(report: dict[str, Any]) -> str:
    metrics = report.get("metrics") or {}
    lines = [
        "# Fresh live delivery acceptance audit",
        "",
        f"Fixture: `{report.get('fixture')}` (SHA-256 `{report.get('fixture_sha256')}`)",
        f"Catalog: `{(report.get('catalog') or {}).get('path')}` (SHA-256 `{(report.get('catalog') or {}).get('sha256')}`)",
        f"Evidence class: `{report.get('evidence_class')}`.",
        "",
        "Fresh identity requires the catalog ID mapping and exact saved request question. The new turn ID is evidence only; historical recorded-plan IDs are not reused.",
        "",
        "| Catalog | Fixture gold | Class | Status | Source | State | Components | Reason / failures |",
        "|---|---|---|---|---|---|---:|---|",
    ]
    for row in report.get("rows") or ():
        component = row.get("required_components") or {}
        lines.append(
            "| "
            + " | ".join(
                (
                    _md(row.get("catalog_id")),
                    _md(row.get("case_id")),
                    _md(row.get("evaluation_class")),
                    _md(row.get("grade_status")),
                    _md(row.get("source_status")),
                    _md(row.get("observed_state") or ""),
                    _md(f"{component.get('delivered', 0)}/{component.get('total', 0)}"),
                    _md("; ".join(row.get("failures") or ()) or row.get("reason") or ""),
                )
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Numerical denominators",
            "",
            f"- Numerical cases: `{metrics.get('numerical_case_denominator')}`; semantic review: `{metrics.get('semantic_review_count')}`; not gradable: `{metrics.get('not_gradable_count')}`.",
            f"- Required components delivered: `{metrics.get('required_components_delivered')}`.",
            f"- False full: `{metrics.get('false_full')}`.",
            f"- Wrong merge: `{metrics.get('wrong_merge')}`; duplicate same-fact: `{metrics.get('duplicate_fact')}`.",
            f"- Missing gaps: `{metrics.get('missing_gaps')}`; duplicate gaps: `{metrics.get('duplicate_gaps')}`.",
            f"- Extra unmapped limitation notices (separate UX finding): `{metrics.get('extra_unmapped_limitations')}`.",
            f"- Source unavailable: `{metrics.get('source_unavailable_count')}`; completed without published answer: `{metrics.get('render_failure_count')}`.",
            "",
            "Q306 is review-only and is never compared with synthetic gross-profit numbers. Q308 is review-only and is never failed for omitting a reference role when its exact live lookup is complete.",
            "",
            "## Re-run",
            "",
            "```text",
            "python scripts/audit_delivery_acceptance_live.py --catalog scripts/fixtures/delivery_acceptance_live_catalog.v1.jsonl --live-dir output/delivery_contract_20260914/live --output-dir output/delivery_contract_20260914/evaluation/live",
            "```",
        ]
    )
    unmatched = report.get("unmatched_artifacts") or []
    if unmatched:
        lines.extend(["", "## Unmatched artifacts", ""])
        for item in unmatched:
            lines.append(f"- `{_md(item.get('artifact'))}`: `{_md(item.get('reason'))}`.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--live-dir", type=Path, default=DEFAULT_LIVE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--fail-on-red", action="store_true", help="return 1 when a numerical case fails")
    args = parser.parse_args(argv)
    report = audit_live(
        fixture_path=args.fixture,
        catalog_path=args.catalog,
        live_dir=args.live_dir,
        output_dir=args.output_dir,
    )
    print(json.dumps({"metrics": report["metrics"], "output_dir": str(args.output_dir)}, ensure_ascii=False, indent=2))
    if args.fail_on_red:
        return 1 if any(row.get("grade_status") == "graded" and not row.get("passed") for row in report["rows"]) else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
