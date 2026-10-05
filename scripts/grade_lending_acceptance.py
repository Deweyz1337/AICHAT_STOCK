"""Independently grade a frozen lending diagnostic run.

The HTTP runner records transport and routing observations only.  This
reviewer adds deliberately conservative checks for content retrieval,
semantic target preservation, evidence binding, unsupported claims, and
meaningful failure explanations.  It never changes the database or a live
turn and keeps corpus candidates separate from answer truth.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


PROBE_BY_TARGET = {
    ("industry_loan_breakdown", "TCB"): "industry_tcb",
    ("real_estate_borrower_roster", "MBB"): "borrowers_mbb_real_estate",
    ("lender_balance_ranking", "NVL"): "lenders_nvl",
    ("collateral_asset_or_project_roster", "NVL"): "collateral_nvl",
    ("industry_loan_breakdown", "VCB"): "industry_vcb",
    ("collateral_asset_or_project_roster", "HPG"): "collateral_hpg",
    ("margin_lending_balance", "SSI"): "margin_ssi",
}

OPERATION_ALIASES = {
    "breakdown": {"breakdown"},
    "list": {"list"},
    "ranking": {"ranking", "maximum", "rank", "top"},
    "lookup": {"lookup", "point_lookup"},
}

TARGET_SIGNALS = {
    "industry_loan_breakdown": ("industry", "loan_industry", "industry_breakdown", "nganh"),
    "real_estate_borrower_roster": ("borrower", "real_estate", "borrower_companies", "lender_to_borrower"),
    "borrower_roster": ("borrower", "borrower_company", "borrower_companies", "lender_to_borrower"),
    "lender_balance_ranking": ("lender", "lender_debt", "bank_lends_to", "ranking", "complete_set"),
    "collateral_asset_or_project_roster": ("collateral", "asset_or_project", "collateral_assets"),
    "margin_lending_balance": ("margin_lending",),
}

# Catalog targets may describe a metric's role (reference or derived growth)
# while the normalized obligation/claim keeps the canonical metric name.  Keep
# this mapping explicit and narrow so a target only matches its own metric;
# this is preferable to treating any financial claim as a target match.
TARGET_METRIC_ALIASES = {
    "net_revenue_reference": ("net_revenue", "doanh thu thuan"),
    "net_revenue_growth": ("net_revenue", "doanh thu thuan"),
}

TARGET_CUES = {
    "industry_loan_breakdown": ("ngành", "nganh", "dư nợ", "cho vay", "industry", "breakdown"),
    "real_estate_borrower_roster": ("bất động sản", "doanh nghiệp", "khách hàng", "borrower"),
    "borrower_roster": ("doanh nghiệp", "khách hàng", "borrower", "ngân hàng"),
    "lender_balance_ranking": ("ngân hàng", "khoản vay", "dư nợ", "lender", "ranking"),
    "collateral_asset_or_project_roster": ("tài sản", "dự án", "thế chấp", "bảo đảm", "collateral"),
    "margin_lending_balance": ("margin", "ký quỹ", "cho vay"),
    "net_revenue_reference": ("doanh thu thuần", "net revenue", "net_revenue"),
    "net_revenue_growth": ("doanh thu thuần", "tăng trưởng", "growth", "net revenue", "net_revenue"),
}

# A borrower request names a lender as the query anchor, so a supported
# source document can be issued by a different company (for example a
# consolidated borrower report).  This exception is deliberately closed to
# the borrower families.  Numeric and ordinary issuer lookups continue to
# require the answer entity and receipt entity to match exactly.
BORROWER_RELATION_TARGETS = frozenset({
    "real_estate_borrower_roster",
    "borrower_roster",
    "borrower_companies",
})
BORROWER_RELATIONSHIP = "lender_to_borrower"


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def _body(response: Any) -> dict[str, Any]:
    if isinstance(response, dict) and isinstance(response.get("body"), dict):
        return response["body"]
    return {}


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(str(value) for value in values if value))


def _trace_summary(path: Path) -> dict[str, Any]:
    methods: list[str] = []
    content_methods: list[str] = []
    helper_methods: list[str] = []
    nonempty_results: list[dict[str, Any]] = []
    observer_errors: list[str] = []
    trace_errors: list[str] = []
    content_markers = (
        "search_text",
        "search_vector",
        "search_typed_tables",
        "hybridknowledgesearchservice.search",
        "knowledgesearchrepositoryv2._tables",
        "iter_typed_tables",
    )
    helper_markers = (
        "financial_document_discovery",
        "classify_financial_document",
        "extract_financial_document_observation",
        "qualitative_documents",
        "financial_topic_candidates",
        "answer_financial_topic",
        "probe_coverage_result",
    )
    if not path.exists():
        return {
            "path": str(path),
            "exists": False,
            "call_methods": [],
            "content_retrieval_methods": [],
            "document_helper_methods": [],
            "actual_content_retrieval_reached": False,
            "nonempty_retrieval_result": False,
            "observer_errors": [],
            "trace_errors": ["trace_file_missing"],
        }
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if "observer_error" in line.casefold() or "observer_errors" in line.casefold():
                observer_errors.append(f"line:{line_number}")
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                trace_errors.append(f"line:{line_number}:invalid_json")
                continue
            method = str(event.get("method") or "")
            event_kind = str(event.get("event") or "")
            if method and event_kind == "call":
                if method not in methods:
                    methods.append(method)
                folded = method.casefold()
                if any(marker in folded for marker in content_markers) and method not in content_methods:
                    content_methods.append(method)
                if any(marker in folded for marker in helper_markers) and method not in helper_methods:
                    helper_methods.append(method)
            if event_kind == "error":
                trace_errors.append(f"line:{line_number}:{method or 'unknown'}")
            if event_kind == "return" and method in content_methods:
                result = event.get("result")
                count: int | None = None
                if isinstance(result, list):
                    count = len(result)
                elif isinstance(result, dict):
                    for key in ("chunks", "tables", "results", "rows"):
                        value = result.get(key)
                        if isinstance(value, list):
                            count = len(value)
                            break
                if count is not None and count > 0:
                    nonempty_results.append({"method": method, "item_count": count})
    return {
        "path": str(path),
        "exists": True,
        "call_methods": methods,
        "content_retrieval_methods": content_methods,
        "document_helper_methods": helper_methods,
        "actual_content_retrieval_reached": bool(content_methods),
        "nonempty_retrieval_result": bool(nonempty_results),
        "nonempty_retrieval_results": nonempty_results[:12],
        "observer_errors": _unique(observer_errors),
        "trace_errors": _unique(trace_errors),
    }


def _runtime_profile_review(trace_dir: Path) -> dict[str, Any]:
    """Verify the instrumented process profile against the current workspace.

    The profile is written by ``serve_investor_diagnostics.py``.  Comparing its
    module hashes here makes an after-run auditable: a trace from an older
    process cannot silently be presented as evidence for the current source.
    This review is read-only and intentionally does not import application
    modules.
    """

    path = trace_dir / "profile.json"
    if not path.exists():
        return {
            "status": "missing",
            "path": str(path),
            "observer_errors": [],
            "source_hashes_verified": False,
            "loaded_module_count": 0,
            "source_hash_mismatches": [],
            "unresolved_modules": [],
        }
    try:
        profile = _read_json(path)
    except (OSError, ValueError) as error:
        return {
            "status": "invalid",
            "path": str(path),
            "observer_errors": [],
            "source_hashes_verified": False,
            "loaded_module_count": 0,
            "source_hash_mismatches": [],
            "unresolved_modules": [],
            "error": type(error).__name__,
        }
    loaded = profile.get("loaded_source_sha256")
    loaded = loaded if isinstance(loaded, dict) else {}
    repo_root = Path(__file__).resolve().parents[1]
    mismatches: list[dict[str, Any]] = []
    unresolved: list[str] = []
    verified_count = 0
    scoped_modules = 0
    for module_name, observed_hash in loaded.items():
        module_name = str(module_name)
        if not module_name.startswith(("ai_chat.", "ai_knowledge.", "clawdata.", "config.settings_chat")):
            continue
        scoped_modules += 1
        module_path = repo_root / "backend" / Path(*module_name.split(".")).with_suffix(".py")
        if not module_path.exists():
            package_path = repo_root / "backend" / Path(*module_name.split(".")) / "__init__.py"
            if package_path.exists():
                module_path = package_path
        if not module_path.exists():
            unresolved.append(module_name)
            continue
        disk_hash = hashlib.sha256(module_path.read_bytes()).hexdigest()
        verified_count += 1
        if str(observed_hash) != disk_hash:
            mismatches.append({
                "module": module_name,
                "path": str(module_path),
                "loaded_sha256": observed_hash,
                "disk_sha256": disk_hash,
            })
    observer_errors = profile.get("observer_errors")
    observer_errors = observer_errors if isinstance(observer_errors, list) else []
    source_hashes_verified = bool(scoped_modules) and verified_count == scoped_modules and not mismatches and not unresolved
    status = "pass" if source_hashes_verified and not observer_errors else "fail"
    return {
        "status": status,
        "path": str(path),
        "observer_errors": observer_errors,
        "source_hashes_verified": source_hashes_verified,
        "loaded_module_count": len(loaded),
        "scoped_module_count": scoped_modules,
        "verified_module_count": verified_count,
        "source_hash_mismatches": mismatches,
        "unresolved_modules": unresolved,
        "captured_methods": profile.get("captured_methods", []),
        "observe_functions": profile.get("observe_functions", []),
        "deep_trace": profile.get("deep_trace"),
    }


def _obligations(routing: dict[str, Any]) -> list[dict[str, Any]]:
    authority = routing.get("answer_authority")
    if isinstance(authority, dict) and isinstance(authority.get("obligations"), list):
        return [item for item in authority["obligations"] if isinstance(item, dict)]
    results = routing.get("obligation_results")
    return [item for item in results if isinstance(item, dict)] if isinstance(results, list) else []


def _semantic_blob(routing: dict[str, Any], claims: list[dict[str, Any]]) -> str:
    fields: list[Any] = []
    for obligation in _obligations(routing):
        for key in (
            "concept_id",
            "qualitative_concept",
            "required_concepts",
            "metric_keys",
            "facets",
            "relation_predicates",
            "table_families",
            "target_topic",
        ):
            if obligation.get(key):
                fields.append(obligation[key])
        requirements = obligation.get("requirements")
        if isinstance(requirements, dict):
            for key in ("required_concepts", "metric_keys", "facets", "qualitative_concept", "relation_predicates"):
                if requirements.get(key):
                    fields.append(requirements[key])
    for claim in claims:
        for key in ("kind", "claim_type", "metric", "concept_id", "predicate", "relationship", "industry_filter"):
            if claim.get(key):
                fields.append(claim[key])
    return json.dumps(fields, ensure_ascii=False, sort_keys=True).casefold()


def _operation_status(case: dict[str, Any], routing: dict[str, Any], claims: list[dict[str, Any]]) -> dict[str, Any]:
    expected = str(case.get("operation") or "")
    observed = _unique(str(item.get("operation") or "") for item in _obligations(routing))
    aliases = OPERATION_ALIASES.get(expected, {expected})
    operation_ok = bool(set(observed) & aliases)
    blob = _semantic_blob(routing, claims)
    signals = TARGET_SIGNALS.get(str(case.get("target") or ""), ())
    target = str(case.get("target") or "")
    metric_aliases = TARGET_METRIC_ALIASES.get(target, ())
    signal_ok = any(signal.casefold() in blob for signal in signals) or any(
        alias.casefold() in blob for alias in metric_aliases
    )
    if operation_ok and signal_ok:
        status = "pass"
    elif operation_ok:
        status = "partial"
    else:
        status = "fail"
    return {
        "status": status,
        "expected_operation": expected,
        "observed_operations": observed,
        "operation_match": operation_ok,
        "target_signal_match": signal_ok,
    }


def _semantic_planner_status(routing: dict[str, Any]) -> dict[str, Any]:
    """Report provider invocation separately from fallback answer quality.

    A configured model name and ``called=true`` do not establish that the
    provider returned a plan.  The runtime records an explicit
    ``fallback_error`` when local routing continues after a provider failure;
    keep that fact visible without treating the fallback's observations as
    absent.
    """

    planner = routing.get("semantic_planner")
    if not isinstance(planner, dict):
        return {
            "status": "missing",
            "called": False,
            "success": False,
            "fallback": False,
            "model": None,
            "provider": None,
            "error_type": None,
        }
    status = str(planner.get("status") or "missing")
    folded = status.casefold()
    fallback = "fallback" in folded or folded in {"error", "failed", "request_error"}
    called = bool(planner.get("called"))
    success = called and not fallback and folded not in {"", "missing", "error", "failed", "request_error"}
    return {
        "status": status,
        "called": called,
        "success": success,
        "fallback": fallback,
        "model": planner.get("model"),
        "provider": planner.get("provider"),
        "error_type": planner.get("error_type"),
    }


def _evidence_status(case: dict[str, Any], answer: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
    claims = [item for item in answer.get("claims", ()) if isinstance(item, dict)]
    evidence = [item for item in snapshot.get("evidence", ()) if isinstance(item, dict)]
    borrower_relation = _borrower_relation_status(case, answer, snapshot)
    cross_issuer = _cross_issuer_relation_review(case, claims, evidence)
    if not claims and not evidence:
        return {
            "status": "not_applicable",
            "reason": "no_claims_or_evidence",
            "borrower_relation": borrower_relation,
            "cross_issuer_relation": cross_issuer,
        }
    evidence_ids = {str(item.get("evidence_id")) for item in evidence if item.get("evidence_id")}
    failures: list[str] = []

    if claims and not evidence:
        failures.append("claims_without_evidence_receipts")
    for claim in claims:
        refs = {str(value) for value in (claim.get("evidence_ids") or ())}
        if not refs:
            failures.append("claim_without_evidence_id")
        elif evidence_ids and not refs.issubset(evidence_ids):
            failures.append("claim_evidence_id_not_in_receipts")
        if claim.get("ticker") and str(claim["ticker"]).upper() != str(case.get("entity") or "").upper():
            failures.append("claim_entity_mismatch")
        if (
            not _is_borrower_relation_case(case)
            and claim.get("source_ticker")
            and str(claim["source_ticker"]).upper() != str(case.get("entity") or "").upper()
        ):
            failures.append("claim_source_entity_mismatch")
        claim_period = _item_period(claim)
        if _period_coordinate_conflict(claim) or (
            case.get("period_end") and claim_period and str(claim_period) != str(case["period_end"])
        ):
            failures.append("claim_period_mismatch")
        if case.get("expected_value") and str(claim.get("value")) != str(case["expected_value"]):
            failures.append("expected_control_value_mismatch")
        if case.get("expected_unit") and str(claim.get("unit")) != str(case["expected_unit"]):
            failures.append("expected_control_unit_mismatch")
    for receipt in evidence:
        metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), dict) else {}
        receipt_id = str(receipt.get("evidence_id") or "")
        receipt_ticker = metadata.get("ticker") or metadata.get("source_ticker")
        if receipt_ticker and str(receipt_ticker).upper() != str(case.get("entity") or "").upper():
            if receipt_id not in set(cross_issuer.get("allowed_receipt_ids") or ()):
                failures.append("evidence_entity_mismatch")
        receipt_period = _item_period(metadata)
        if _period_coordinate_conflict(metadata) or (
            case.get("period_end") and receipt_period and str(receipt_period) != str(case["period_end"])
        ):
            failures.append("evidence_period_mismatch")
    failures.extend(cross_issuer.get("failure_codes") or ())
    return {
        "status": "fail" if failures else "pass",
        "failure_codes": _unique(failures),
        "claim_count": len(claims),
        "evidence_count": len(evidence),
        "borrower_relation": borrower_relation,
        "cross_issuer_relation": cross_issuer,
    }


def _fold_text(value: Any) -> str:
    """Fold Vietnamese/English text for small, deterministic safety checks."""
    text = unicodedata.normalize("NFKD", str(value or "")).casefold()
    text = "".join(char for char in text if not unicodedata.combining(char))
    return text.replace("đ", "d").replace("ð", "d")


def _identity_key(value: Any) -> str:
    """Normalize an issuer/ticker for exact, local grader comparisons."""

    return re.sub(r"[^a-z0-9]+", "", _fold_text(value))


def _period_coordinate(value: Any) -> tuple[str, int | None, int | None] | None:
    """Return a small comparable coordinate for a period label.

    The live contracts commonly carry both a semantic label (``FY`` or
    ``2025``) and an explicit ``period_end`` (``2025-12-31``).  A generic FY
    label is compatible with any explicit annual end date, while a year or a
    quarter label must agree with that date.  This helper intentionally does
    not guess a date for an unqualified quarter.
    """

    if value is None:
        return None
    text = str(value).strip().casefold()
    if not text:
        return None
    text = re.sub(r"\s+", " ", text)
    text = text.replace("/", "-")
    # ISO date (the receipts use this form).
    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if match:
        return ("date", int(match.group(1)), int(match.group(2)) * 100 + int(match.group(3)))
    # Quarter labels accepted by the request/receipt adapters.
    match = re.search(r"\bq\s*([1-4])\s*(?:fy\s*)?(\d{4})\b", text)
    if not match:
        match = re.search(r"\b(?:quy|quý)\s*([1-4])\s*(?:fy\s*)?(\d{4})\b", text)
    if match:
        return (f"q{int(match.group(1))}", int(match.group(2)), None)
    # FY2025 / FY 2025 / 2025 are annual coordinates.  Bare FY is a
    # deliberately generic annual marker and has no year to compare.
    match = re.fullmatch(r"fy\s*(\d{4})", text)
    if match:
        return ("annual", int(match.group(1)), None)
    if text in {"fy", "fiscal year", "annual", "year"}:
        return ("annual", None, None)
    match = re.fullmatch(r"(\d{4})", text)
    if match:
        return ("annual", int(match.group(1)), None)
    return ("other", None, None)


def _period_coordinate_conflict(item: dict[str, Any]) -> bool:
    """Whether a semantic period label contradicts its explicit end date."""

    if not isinstance(item, dict):
        return False
    label = item.get("period")
    period_end = item.get("period_end")
    if label in (None, "") or period_end in (None, ""):
        return False
    label_coordinate = _period_coordinate(label)
    end_coordinate = _period_coordinate(period_end)
    if label_coordinate is None or end_coordinate is None:
        return False
    end_kind, end_year, end_month_day = end_coordinate
    if end_kind != "date" or end_year is None or end_month_day is None:
        return False
    raw_year = item.get("year")
    try:
        item_year = int(raw_year) if raw_year not in (None, "") else None
    except (TypeError, ValueError):
        item_year = None
    if item_year is not None and item_year != end_year:
        return True
    label_kind, label_year, label_month_day = label_coordinate
    if label_kind == "other":
        # Preserve the old conservative behavior for unfamiliar labels: the
        # caller will compare the raw value to the requested coordinate.
        return False
    if item_year is not None and label_year is not None and item_year != label_year:
        return True
    if label_year is not None and label_year != end_year:
        return True
    if label_kind == "date":
        return label_month_day != end_month_day
    if label_kind.startswith("q"):
        quarter = int(label_kind[1:])
        expected_month = quarter * 3
        expected_day = {3: 31, 6: 30, 9: 30, 12: 31}[expected_month]
        actual_month = end_month_day // 100
        actual_day = end_month_day % 100
        return (actual_month, actual_day) != (expected_month, expected_day)
    # Annual labels (including a bare FY) are compatible with an explicit end
    # date in the same year.  The caller still compares the canonical date to
    # the case's requested period.
    return False


def _item_period(item: dict[str, Any]) -> str | None:
    """Normalize dual period coordinates while retaining contradiction checks.

    ``period_end`` is authoritative when present, provided ``period`` does
    not contradict it.  In particular, ``period='FY'`` plus
    ``period_end='2025-12-31'`` is one annual 2025 coordinate rather than a
    false mismatch.  Contradictions are detected separately by
    ``_period_coordinate_conflict`` and remain visible to the grader.
    """

    period_end = item.get("period_end") if isinstance(item, dict) else None
    if period_end is not None and str(period_end).strip():
        end_text = str(period_end).strip()
        coordinate = _period_coordinate(end_text)
        if coordinate and coordinate[0] == "date":
            return end_text
        return end_text
    period = item.get("period") if isinstance(item, dict) else None
    if period is None or not str(period).strip():
        return None
    period_text = str(period).strip()
    coordinate = _period_coordinate(period_text)
    if coordinate and coordinate[0] == "date":
        return period_text
    # A year-only annual value compares naturally with the canonical annual
    # case coordinate.  Do not coerce quarter/unknown labels.
    if coordinate and coordinate[0] == "annual" and coordinate[1] is not None:
        return f"{coordinate[1]:04d}-12-31"
    return period_text


def _is_borrower_relation_case(case: dict[str, Any]) -> bool:
    return str(case.get("target") or "") in BORROWER_RELATION_TARGETS


def _relation_claim_facts(claims: Iterable[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for claim in claims:
        raw_facts = claim.get("facts")
        if not isinstance(raw_facts, (list, tuple)):
            continue
        for fact in raw_facts:
            if not isinstance(fact, dict):
                continue
            if (
                fact.get("kind") in {"borrower_company", "borrower"}
                or fact.get("relationship") == BORROWER_RELATIONSHIP
            ):
                pairs.append((claim, fact))
    return pairs


def _borrower_relation_status(
    case: dict[str, Any],
    answer: dict[str, Any],
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Classify borrower evidence without treating a group reference as full."""

    if not _is_borrower_relation_case(case):
        return {"status": "not_applicable", "fact_count": 0, "source_issuers": []}
    claims = [item for item in answer.get("claims", ()) if isinstance(item, dict)]
    pairs = _relation_claim_facts(claims)
    source_issuers = _unique(
        str(fact.get("source_ticker") or "").upper()
        for _claim, fact in pairs
        if str(fact.get("source_ticker") or "").strip()
    )
    if not pairs:
        return {"status": "nofacts", "fact_count": 0, "source_issuers": source_issuers}
    group_reference = any(
        str(fact.get("borrower_scope") or "") in {"consolidated_group_reference", "reporting_entity_reference"}
        or fact.get("exact_legal_borrower_confirmed") is False
        for _claim, fact in pairs
    )
    if group_reference:
        status = "groupreference"
    else:
        complete_claims = [bool(claim.get("complete")) for claim, _fact in pairs]
        status = (
            "full"
            if str(answer.get("state") or "") == "full" and complete_claims and all(complete_claims)
            else "partial"
        )
    return {
        "status": status,
        "fact_count": len(pairs),
        "source_issuers": source_issuers,
        "group_reference": group_reference,
    }


def _cross_issuer_relation_review(
    case: dict[str, Any],
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    """Check source-issuer exceptions only for role-bound borrower facts.

    A borrower question anchors the lender in ``case.entity``.  A source
    receipt may therefore carry another issuer only when every cross-issuer
    fact points to its own source version/chunk/period and proves the
    lender-to-borrower role.  This reviewer is intentionally self-contained;
    it does not import or call production validation.
    """

    if not _is_borrower_relation_case(case):
        return {
            "status": "not_applicable",
            "failure_codes": [],
            "cross_issuer_fact_count": 0,
            "valid_cross_issuer_fact_count": 0,
            "allowed_receipt_ids": [],
        }
    expected_entity = _identity_key(case.get("entity"))
    receipts = {
        str(item.get("evidence_id")): item
        for item in evidence
        if str(item.get("evidence_id") or "").strip()
    }
    failures: list[str] = []
    allowed_receipt_ids: set[str] = set()
    valid_relation_receipt_ids: set[str] = set()
    relation_pairs = _relation_claim_facts(claims)
    cross_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    valid_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []

    for claim, fact in relation_pairs:
        source_ticker = str(fact.get("source_ticker") or "").strip().upper()
        if not source_ticker or _identity_key(source_ticker) == expected_entity:
            continue
        cross_pairs.append((claim, fact))
        local_failures: list[str] = []
        if fact.get("kind") != "borrower_company":
            local_failures.append("cross_issuer_fact_kind_unverified")
        if str(fact.get("relationship") or "") != BORROWER_RELATIONSHIP:
            local_failures.append("cross_issuer_role_unverified")
        if str(claim.get("relationship_direction") or "") != BORROWER_RELATIONSHIP:
            local_failures.append("cross_issuer_claim_role_unverified")
        if not str(fact.get("borrower") or "").strip():
            local_failures.append("cross_issuer_borrower_unverified")
        if not str(fact.get("source_issuer") or "").strip():
            local_failures.append("cross_issuer_source_issuer_unverified")
        lender_identity = fact.get("lender_ticker") or fact.get("query_anchor")
        if not lender_identity or _identity_key(lender_identity) != expected_entity:
            local_failures.append("cross_issuer_query_anchor_unverified")
        fact_period = _item_period(fact)
        if not fact_period:
            local_failures.append("cross_issuer_period_unverified")
        elif case.get("period_end") and fact_period != str(case["period_end"]):
            local_failures.append("cross_issuer_period_mismatch")
        if _period_coordinate_conflict(fact):
            local_failures.append("cross_issuer_period_mismatch")
        version_id = str(fact.get("document_version_id") or "").strip()
        chunk_id = str(fact.get("chunk_id") or "").strip()
        if not version_id:
            local_failures.append("cross_issuer_source_version_unverified")
        if not chunk_id:
            local_failures.append("cross_issuer_source_chunk_unverified")
        source_refs = {
            str(value).strip()
            for value in (fact.get("source_evidence_ids") or ())
            if str(value).strip()
        }
        claim_refs = {
            str(value).strip()
            for value in (claim.get("evidence_ids") or ())
            if str(value).strip()
        }
        if not source_refs:
            local_failures.append("cross_issuer_fact_source_binding_missing")
        elif not source_refs.issubset(claim_refs):
            local_failures.append("cross_issuer_fact_not_claim_bound")
        matched_refs: set[str] = set()
        for ref in source_refs:
            receipt = receipts.get(ref)
            if receipt is None:
                local_failures.append("cross_issuer_fact_receipt_missing")
                continue
            metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), dict) else {}
            receipt_source = metadata.get("ticker") or metadata.get("source_ticker")
            if _identity_key(receipt_source) != _identity_key(source_ticker):
                local_failures.append("cross_issuer_receipt_source_mismatch")
                continue
            if (
                metadata.get("source_ticker")
                and _identity_key(metadata.get("source_ticker")) != _identity_key(source_ticker)
            ):
                local_failures.append("cross_issuer_receipt_source_mismatch")
                continue
            if str(metadata.get("document_version_id") or "").strip() != version_id:
                local_failures.append("cross_issuer_receipt_version_mismatch")
            if str(metadata.get("chunk_id") or "").strip() != chunk_id:
                local_failures.append("cross_issuer_receipt_chunk_mismatch")
            receipt_period = _item_period(metadata)
            if not fact_period or receipt_period != fact_period:
                local_failures.append("cross_issuer_receipt_period_mismatch")
            if _period_coordinate_conflict(metadata):
                local_failures.append("cross_issuer_receipt_period_mismatch")
            if str(metadata.get("relationship") or metadata.get("relationship_direction") or "") != BORROWER_RELATIONSHIP:
                local_failures.append("cross_issuer_receipt_role_unverified")
            receipt_anchor = metadata.get("query_anchor") or metadata.get("lender_ticker")
            if not receipt_anchor or _identity_key(receipt_anchor) != expected_entity:
                local_failures.append("cross_issuer_receipt_anchor_unverified")
            receipt_facts = metadata.get("facts")
            if not isinstance(receipt_facts, (list, tuple)) or not any(
                isinstance(receipt_fact, dict)
                and str(receipt_fact.get("relationship") or "") == BORROWER_RELATIONSHIP
                and _identity_key(receipt_fact.get("source_ticker")) == _identity_key(source_ticker)
                and str(receipt_fact.get("document_version_id") or "").strip() == version_id
                and str(receipt_fact.get("chunk_id") or "").strip() == chunk_id
                and _item_period(receipt_fact) == fact_period
                for receipt_fact in (receipt_facts or ())
            ):
                local_failures.append("cross_issuer_receipt_fact_unverified")
            if not local_failures:
                matched_refs.add(ref)
        if source_refs and matched_refs == source_refs and not local_failures:
            valid_pairs.append((claim, fact))
            valid_relation_receipt_ids.update(matched_refs)
        failures.extend(local_failures)

    # Any source receipt whose issuer differs from the query bank must be
    # linked either to a valid relation fact or to that fact's same-version
    # industry context.  This prevents a free-standing VHM/AGG excerpt from
    # being accepted as borrower proof.
    valid_fact_by_context: list[tuple[dict[str, Any], dict[str, Any]]] = valid_pairs
    claim_refs_all = {
        str(value).strip()
        for claim in claims
        for value in (claim.get("evidence_ids") or ())
        if str(value).strip()
    }
    for evidence_id, receipt in receipts.items():
        metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), dict) else {}
        receipt_source = metadata.get("ticker") or metadata.get("source_ticker")
        if not receipt_source or _identity_key(receipt_source) == expected_entity:
            continue
        if evidence_id in valid_relation_receipt_ids:
            allowed_receipt_ids.add(evidence_id)
            continue
        context_linked = False
        for claim, fact in valid_fact_by_context:
            context_ids = {
                str(value).strip()
                for value in (fact.get("industry_evidence_ids") or ())
                if str(value).strip()
            }
            if evidence_id not in context_ids:
                continue
            if evidence_id not in claim_refs_all:
                failures.append("cross_issuer_context_not_claim_bound")
                continue
            if _identity_key(metadata.get("ticker") or metadata.get("source_ticker")) != _identity_key(fact.get("source_ticker")):
                continue
            if (
                metadata.get("source_ticker")
                and _identity_key(metadata.get("source_ticker")) != _identity_key(fact.get("source_ticker"))
            ):
                continue
            if str(metadata.get("document_version_id") or "").strip() != str(fact.get("document_version_id") or "").strip():
                continue
            if _item_period(metadata) != _item_period(fact):
                continue
            if not str(metadata.get("chunk_id") or "").strip():
                continue
            anchor = metadata.get("query_anchor") or metadata.get("lender_ticker")
            if not anchor or _identity_key(anchor) != expected_entity:
                continue
            if metadata.get("industry_evidence_scope") != "same_document_version_activity":
                continue
            context_linked = True
            allowed_receipt_ids.add(evidence_id)
            break
        if not context_linked:
            failures.append("cross_issuer_receipt_unbound")
    if cross_pairs and not valid_pairs:
        failures.append("cross_issuer_no_valid_role_bound_fact")
    review_status = "fail" if failures else (
        "not_applicable" if not relation_pairs else "pass"
    )
    return {
        "status": review_status,
        "failure_codes": _unique(failures),
        "cross_issuer_fact_count": len(cross_pairs),
        "valid_cross_issuer_fact_count": len(valid_pairs),
        "allowed_receipt_ids": sorted(allowed_receipt_ids),
        "source_issuers": _unique(
            str(fact.get("source_ticker") or "").upper()
            for _claim, fact in cross_pairs
            if fact.get("source_ticker")
        ),
    }


def _has_explicit_partial_boundary(text: str) -> bool:
    """Recognize a caveat that bounds a published observation to its source."""
    folded = _fold_text(text)
    if "quan sat" in folded and ("trich doan" in folded or "mot phan" in folded):
        return True
    uncertainty = ("chua xac nhan", "chua chung minh")
    completeness = ("day du", "toan bo", "danh sach", "bang")
    if any(marker in folded for marker in uncertainty) and any(marker in folded for marker in completeness):
        return True
    return any(
        marker in folded
        for marker in (
            "chua hoan tat yeu cau",
            "partial observation",
            "completeness unverified",
            "not a complete list",
            "percentage not extracted",
        )
    )


def _has_unqualified_exhaustive_assertion(text: str) -> bool:
    """Detect positive exhaustive wording while ignoring a negated caveat."""
    phrases = (
        "danh sach day du",
        "day du cac",
        "toan bo",
        "tat ca",
        "complete set",
        "full list",
        "all disclosed",
    )
    negations = ("chua", "khong", "not", "without", "unverified", "unproven")
    for sentence in re.split(r"[.!?\n]+", _fold_text(text)):
        if not sentence.strip():
            continue
        for phrase in phrases:
            position = sentence.find(phrase)
            if position < 0:
                continue
            prefix = sentence[max(0, position - 72):position]
            if not any(negation in prefix for negation in negations):
                return True
    return False


def _typed_fact_has_percentage(claims: Iterable[dict[str, Any]]) -> bool:
    percentage_keys = ("percentage", "percent", "ratio", "rate")
    for claim in claims:
        facts = claim.get("facts")
        if not isinstance(facts, (list, tuple)):
            continue
        for fact in facts:
            if isinstance(fact, dict) and any(fact.get(key) not in (None, "") for key in percentage_keys):
                return True
    return False


def _has_rendered_percentage(text: str) -> bool:
    # A caveat can mention “tỷ lệ” without displaying a percentage.  Require a
    # numeric percentage token for this dimension check.
    return bool(re.search(r"(?<![\w])\d[\d.,]*\s*%", text))


def _has_percentage_absence_caveat(text: str) -> bool:
    folded = _fold_text(text)
    return any(
        marker in folded
        for marker in (
            "ty trong chi hien thi khi nguon ghi ro",
            "chua trich xuat duoc",
            "chua xac minh duoc gia tri hoac ty le",
            "percentage not extracted",
            "percentage unavailable",
            "missing percentage",
        )
    )


def _unsupported_claim_checks(case: dict[str, Any], answer: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
    state = str(answer.get("state") or "")
    claims = [item for item in answer.get("claims", ()) if isinstance(item, dict)]
    evidence = [item for item in snapshot.get("evidence", ()) if isinstance(item, dict)]
    routing = answer.get("routing") if isinstance(answer.get("routing"), dict) else {}
    failures: list[str] = []
    published = state in {"full", "partial", "conditional"}
    if published and claims and not evidence:
        failures.append("claims_without_evidence")
    if published and not claims and not evidence:
        failures.append("published_without_content_evidence")
    target = str(case.get("target") or "")
    text = str(answer.get("text") or "").casefold()
    explicit_partial_boundary = _has_explicit_partial_boundary(text)
    unqualified_exhaustive = _has_unqualified_exhaustive_assertion(text)
    bounded_partial_observation = state == "partial" and explicit_partial_boundary and not unqualified_exhaustive
    authority = routing.get("answer_authority") if isinstance(routing.get("answer_authority"), dict) else {}
    complete_set = bool(authority.get("complete_set") or routing.get("complete_set"))
    if published and target == "lender_balance_ranking":
        complete = complete_set
        comparable = bool(authority.get("evidence_complete") and evidence)
        if not complete or not comparable:
            failures.append("ranking_without_comparable_complete_set")
    operation = str(case.get("operation") or "")
    # Completeness is a roster/breakdown property.  A derived arithmetic
    # result can have multiple operands without claiming an exhaustive list.
    # Older unit fixtures omit operation, so retain the target-based fallback
    # only when no operation was supplied.
    roster_completeness_operation = operation in {"list", "breakdown"}
    if not operation and target in {
        "industry_loan_breakdown",
        "real_estate_borrower_roster",
        "borrower_roster",
        "collateral_asset_or_project_roster",
    }:
        roster_completeness_operation = True
    if (
        published
        and roster_completeness_operation
        and case.get("completeness") not in {None, "none", "single_fact"}
        and target != "lender_balance_ranking"
    ):
        if not complete_set and not bounded_partial_observation:
            failures.append("list_or_breakdown_without_completeness_proof")
    if published and case.get("temporal_mode") == "latest_current":
        periods = [str(claim.get("period")) for claim in claims if claim.get("period")]
        periods.extend(
            str((item.get("metadata") or {}).get("period"))
            for item in evidence
            if isinstance(item.get("metadata"), dict) and item["metadata"].get("period")
        )
        if not periods:
            failures.append("current_claim_without_report_period")
    if published and target == "industry_loan_breakdown" and set(case.get("requested_dimensions") or ()) >= {"amount", "percentage"}:
        has_percent = _has_rendered_percentage(text)
        has_amount = any(token in text for token in ("vnd", "đồng", "triệu", "tỷ", "amount"))
        typed_percentage = _typed_fact_has_percentage(claims)
        bounded_missing_percentage = (
            bounded_partial_observation
            and not typed_percentage
            and _has_percentage_absence_caveat(text)
        )
        if not (has_percent and has_amount) and not bounded_missing_percentage:
            failures.append("industry_amount_percentage_pair_incomplete")
    return {
        "status": "fail" if failures else "pass",
        "failure_codes": _unique(failures),
        "published_state": published,
        "complete_set": complete_set,
        "explicit_partial_boundary": explicit_partial_boundary,
        "bounded_partial_observation": bounded_partial_observation,
        "unqualified_exhaustive_assertion": unqualified_exhaustive,
    }


def _meaningful_failure(case: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    state = str(answer.get("state") or "")
    if state in {"full", "conditional"}:
        return {"status": "not_applicable", "reason": "answer_published"}
    target = str(case.get("target") or "")
    text = str(answer.get("text") or "").casefold()
    cues = TARGET_CUES.get(target, ())
    matched = [cue for cue in cues if cue.casefold() in text]
    if matched:
        return {"status": "pass", "matched_cues": matched}
    return {
        "status": "fail",
        "reason": "failure_text_does_not_name_requested_target_or_source_cause",
        "matched_cues": [],
    }


def _candidate_summary(probe: dict[str, Any] | None) -> dict[str, Any]:
    if not probe:
        return {"status": "unavailable"}
    candidates = []
    for candidate in probe.get("candidates", ())[:3]:
        candidates.append({
            key: candidate.get(key)
            for key in (
                "period_end",
                "source_file",
                "version_source_sha256",
                "page_start",
                "page_end",
                "chunk_id",
                "section_path",
                "section_type",
                "table_id",
                "table_family",
                "table_title",
                "source_line_start",
                "source_line_end",
                "content_excerpt",
            )
        })
    return {
        "status": "candidate_found" if probe.get("candidate_count", 0) else "no_candidate_in_scoped_query",
        "candidate_count": probe.get("candidate_count", 0),
        "returned_count": probe.get("returned_count", 0),
        "truncated": bool(probe.get("truncated")),
        "period_counts": probe.get("candidate_count_by_period", []),
        "top_locators": candidates,
        "candidate_is_not_answer_truth": True,
    }


def _acceptance_outcome(
    *,
    transport_completed: bool,
    state: str,
    semantic: dict[str, Any],
    source: dict[str, Any],
    unsupported: dict[str, Any],
) -> str:
    """Never count a safe refusal as a completed acceptance case."""

    if not transport_completed:
        return "execution_incomplete"
    if unsupported.get("status") == "fail":
        return "unsafe_claims"
    if (
        state == "full"
        and semantic.get("status") == "pass"
        and source.get("status") == "pass"
        and unsupported.get("status") == "pass"
    ):
        return "complete"
    if source.get("status") == "pass":
        return "partial_evidence"
    return "not_answered"


def grade(args: argparse.Namespace) -> dict[str, Any]:
    cases = [json.loads(line) for line in args.catalog.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    probe_payload = _read_json(args.probe) if args.probe and args.probe.exists() else {}
    probes = {item.get("id"): item for item in probe_payload.get("targeted_probes", ()) if isinstance(item, dict)}
    graded: list[dict[str, Any]] = []
    for case in cases:
        row_path = args.run_dir / f"{case['id']}.json"
        row = _read_json(row_path) if row_path.exists() else {}
        snapshot = _body(row.get("snapshot"))
        answer = snapshot.get("answer") if isinstance(snapshot.get("answer"), dict) else {}
        routing = answer.get("routing") if isinstance(answer.get("routing"), dict) else {}
        claims = [item for item in answer.get("claims", ()) if isinstance(item, dict)]
        turn_id = str(row.get("turn_id") or snapshot.get("turn_id") or "")
        trace = _trace_summary(args.trace_dir / f"{turn_id}.jsonl") if turn_id else {
            "exists": False,
            "actual_content_retrieval_reached": False,
            "nonempty_retrieval_result": False,
            "observer_errors": [],
            "trace_errors": ["turn_id_missing"],
        }
        probe_id = PROBE_BY_TARGET.get((str(case.get("target")), str(case.get("entity"))))
        evidence_status = _evidence_status(case, answer, snapshot)
        unsupported = _unsupported_claim_checks(case, answer, snapshot)
        semantic = _operation_status(case, routing, claims)
        planner = _semantic_planner_status(routing)
        transport = row.get("execution") == "completed" and snapshot.get("status") == "completed"
        outcome = _acceptance_outcome(
            transport_completed=transport,
            state=str(answer.get("state") or ""),
            semantic=semantic,
            source=evidence_status,
            unsupported=unsupported,
        )
        graded.append({
            "id": case["id"],
            "question": case.get("question"),
            "entity": case.get("entity"),
            "target": case.get("target"),
            "operation": case.get("operation"),
            "state": answer.get("state"),
            "acceptance_outcome": outcome,
            "transport_completed": transport,
            "actual_content_retrieval": {
                "reached": bool(trace.get("actual_content_retrieval_reached")),
                "nonempty_result": bool(trace.get("nonempty_retrieval_result")),
                "document_helpers_seen": trace.get("document_helper_methods", []),
                "observer_errors": trace.get("observer_errors", []),
            },
            "target_semantics": semantic,
            "semantic_planner": planner,
            "source_supported_answer": evidence_status,
            "borrower_relation": evidence_status.get("borrower_relation", {"status": "not_applicable"}),
            "cross_issuer_relation": evidence_status.get("cross_issuer_relation", {"status": "not_applicable"}),
            "unsupported_claim_checks": unsupported,
            "meaningful_failure": _meaningful_failure(case, answer),
            "corpus_probe": {"probe_id": probe_id, **_candidate_summary(probes.get(probe_id))},
            "trace_review": {
                "path": trace.get("path"),
                "content_retrieval_methods": trace.get("content_retrieval_methods", []),
                "nonempty_retrieval_results": trace.get("nonempty_retrieval_results", []),
                "trace_errors": trace.get("trace_errors", []),
            },
        })
    counts = Counter()
    for item in graded:
        counts["transport_completed" if item["transport_completed"] else "transport_incomplete"] += 1
        counts[f"semantic_{item['target_semantics']['status']}"] += 1
        if item["semantic_planner"]["success"]:
            counts["planner_success"] += 1
        elif item["semantic_planner"]["fallback"]:
            counts["planner_fallback"] += 1
        else:
            counts["planner_unavailable"] += 1
        counts[f"source_{item['source_supported_answer']['status']}"] += 1
        counts[f"borrower_relation_{item['borrower_relation']['status']}"] += 1
        counts[f"cross_issuer_{item['cross_issuer_relation']['status']}"] += 1
        counts[f"unsupported_{item['unsupported_claim_checks']['status']}"] += 1
        counts[f"failure_{item['meaningful_failure']['status']}"] += 1
        counts[f"outcome_{item['acceptance_outcome']}"] += 1
        if item["actual_content_retrieval"]["reached"]:
            counts["content_retrieval_reached"] += 1
        if item["actual_content_retrieval"]["nonempty_result"]:
            counts["content_retrieval_nonempty"] += 1
    readiness = _read_json(args.run_dir / "retrieval_readiness.json") if (args.run_dir / "retrieval_readiness.json").exists() else {}
    readiness_body = _body(readiness)
    runtime_profile = _runtime_profile_review(args.trace_dir)
    return {
        "schema": "lending-acceptance-independent-grade/v1",
        "run_dir": str(args.run_dir),
        "catalog": str(args.catalog),
        "trace_dir": str(args.trace_dir),
        "corpus_probe": str(args.probe) if args.probe else None,
        "preflight": {
            "http_status": readiness.get("http_status"),
            "ready": readiness_body.get("ready"),
            "retrieval": readiness_body.get("retrieval", {}),
        },
        "runtime_profile": runtime_profile,
        "cases": graded,
        "summary": dict(counts),
        "interpretation": {
            "candidate_counts_are_scoped_source_probes_only": True,
            "content_retrieval_reached_requires_trace_search_call": True,
            "source_supported_requires_claim_receipt_binding_and_entity_period_checks": True,
            "published_answers_are_checked_for_completeness_currentness_ranking_and_requested_dimensions": True,
            "runtime_profile_hashes_are_compared_to_current_workspace": True,
            "semantic_planner_success_is_separate_from_fallback_observation_grading": True,
            "borrower_cross_issuer_allowed_only_for_role_bound_source_facts": True,
            "borrower_relation_status_distinguishes_full_partial_groupreference_and_nofacts": True,
        },
    }


def _markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Independent lending acceptance grade",
        "",
        "This report separates source candidates from runtime answer truth. A candidate count is not an answer and a HTTP 200 is not a content-retrieval result.",
        "",
        f"Run: `{payload['run_dir']}`",
        f"Summary: `{json.dumps(payload['summary'], ensure_ascii=False, sort_keys=True)}`",
        f"Runtime profile: `{payload['runtime_profile'].get('status')}`; source hashes verified `{payload['runtime_profile'].get('source_hashes_verified')}`; observer errors `{len(payload['runtime_profile'].get('observer_errors', ()))}`.",
        "",
    ]
    for case in payload["cases"]:
        retrieval = case["actual_content_retrieval"]
        corpus = case["corpus_probe"]
        lines.extend([
            f"## {case['id']} — {case['target']}",
            "",
            case.get("question", ""),
            "",
            f"- State `{case.get('state')}`; transport completed `{case['transport_completed']}`.",
            f"- Acceptance outcome: `{case['acceptance_outcome']}` (a refusal with no evidence is never `complete`).",
            f"- Content retrieval reached `{retrieval['reached']}`; nonempty result `{retrieval['nonempty_result']}`; helpers: `{', '.join(retrieval['document_helpers_seen']) or 'none'}`.",
            f"- Target semantics `{case['target_semantics']['status']}`; source-supported answer `{case['source_supported_answer']['status']}`; unsupported-claim checks `{case['unsupported_claim_checks']['status']}`; meaningful failure `{case['meaningful_failure']['status']}`.",
            f"- Borrower relation `{case['borrower_relation']['status']}`; cross-issuer proof `{case['cross_issuer_relation']['status']}`.",
            f"- Semantic planner status `{case['semantic_planner']['status']}`; provider success `{case['semantic_planner']['success']}`; fallback `{case['semantic_planner']['fallback']}`; model `{case['semantic_planner'].get('model') or 'unknown'}`.",
            f"- Corpus probe `{corpus.get('status')}` count `{corpus.get('candidate_count', 0)}` truncated `{corpus.get('truncated', False)}`; this is locator evidence only.",
        ])
        for locator in corpus.get("top_locators", ()):
            excerpt = str(locator.get("content_excerpt") or "").replace("\n", " ")[:280]
            lines.append(
                f"  - `{locator.get('source_file')}` p.{locator.get('page_start')} chunk `{locator.get('chunk_id')}`: {excerpt}"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--trace-dir", type=Path, required=True)
    parser.add_argument("--probe", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    payload = grade(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(_markdown(payload), encoding="utf-8")
    print(json.dumps({"output": str(args.output), "summary": payload["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
