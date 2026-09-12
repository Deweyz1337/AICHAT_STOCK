"""P0 obligation-level validation for published chat answers.

Evidence verification proves that a value exists in an admitted source.  It
does not prove that the value satisfies the user's question.  This module is a
second, fail-closed boundary shared by R1 and R2: it compiles the question into
business obligations and prevents an incomplete or semantically incompatible
claim from being labelled ``full``.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, replace
from datetime import date
from typing import Iterable

from ai_chat.application.qualitative_documents import resolve_intent
from ai_chat.application.financial_arithmetic import (
    ArithmeticError as FinancialArithmeticError, convert_value, decimal_value, evaluate_binary,
)
from ai_chat.application.report_periods import resolve_qualitative_report_period
from ai_chat.domain.contracts import (
    Answer, AnswerRequirements as AnswerObligation, EvidenceReceipt,
    Obligation, RequiredFacet, TurnRequest,
)
from ai_chat.domain.intent import narrow_metric_obligations, resolve_temporal_intent
from clawdata.financial_facts import (
    METRICS,
    metric_descendant_keys,
    resolve_metric_keys,
)


_VALIDATION_VERSION = "answer-obligation-validator/v4"
_VALIDATABLE_STATES = {"full", "conditional", "partial"}


def _fold(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


_METRICS_BY_KEY = {item.key: item for item in METRICS}


def compile_answer_obligation(request: TurnRequest) -> AnswerObligation:
    text = request.text
    folded = _fold(text)
    metrics, _unknown = resolve_metric_keys(None, user_message=text)
    metrics = narrow_metric_obligations(text, metrics)
    facets: list[RequiredFacet] = []
    required_concepts: list[str] = []

    if (
        any(term in folded for term in ("vay ngan hang", "short term bank borrowings"))
        and any(term in folded for term in ("ngan han", "short term"))
    ):
        facets.append(RequiredFacet(
            "short_term_bank_borrowings",
            ("vay ngan hang", "short term bank borrowings"),
            "VND",
        ))

    # The question asks for the EPS denominator, not EPS itself.  Treat the
    # denominator as a typed facet with a share-count unit contract.
    if "co phieu" in folded and "binh quan" in folded:
        metrics = [metric for metric in metrics if metric not in {"basic_eps", "diluted_eps"}]
        facets.append(RequiredFacet(
            "weighted_average_shares",
            (
                "so luong co phieu pho thong luu hanh binh quan",
                "so co phieu luu hanh binh quan",
                "weighted average shares",
            ),
            "shares",
        ))

    # Some required operands do not yet have canonical R1 metric keys.  They
    # still form explicit business obligations and must not disappear merely
    # because the metric registry cannot retrieve them yet.
    if "vay ngan han" in folded and "dai han" in folded:
        facets.extend((
            RequiredFacet("short_term_borrowings", ("vay ngan han", "short term borrowings"), "VND"),
            RequiredFacet("long_term_borrowings", ("vay dai han", "long term borrowings"), "VND"),
        ))
    if "no ngan han" in folded and "dai han" in folded:
        metrics = [*metrics, "non_current_liabilities"]
    if "tai san co dinh" in folded:
        cash_purchase = bool(re.search(r"\bchi\b.{0,35}\b(?:mua|mua sam)\b", folded))
        cash_disposal = "thanh ly" in folded and any(
            term in folded for term in ("tien thu", "thu bao nhieu", "thu tu")
        )
        if cash_purchase or cash_disposal:
            metrics = [metric for metric in metrics if metric != "fixed_assets"]
        if cash_purchase:
            metrics.append("capital_expenditure_cash_outflow")
        if cash_disposal:
            metrics.append("proceeds_from_fixed_asset_disposals")
    if "trong nuoc" in folded and "xuat khau" in folded:
        facets.extend((
            RequiredFacet("domestic", ("trong nuoc", "noi dia", "domestic")),
            RequiredFacet("export", ("xuat khau", "export")),
        ))
    if any(term in folded for term in ("van de kiem toan trong yeu", "key audit matter", "kam")):
        facets.append(RequiredFacet(
            "key_audit_matters",
            ("van de kiem toan trong yeu", "cac van de kiem toan trong yeu", "key audit matter"),
        ))
    if "y kien kiem toan" in folded or "audit opinion" in folded:
        facets.append(RequiredFacet(
            "audit_opinion",
            ("y kien cua kiem toan vien", "y kien kiem toan", "audit opinion"),
        ))
    if "chu tich" in folded:
        facets.append(RequiredFacet("chairman", ("chu tich", "chairman")))
    if "tong giam doc" in folded:
        facets.append(RequiredFacet(
            "chief_executive",
            ("tong giam doc", "chief executive", "ceo"),
        ))
    if any(term in folded for term in ("doanh thu ban hang va cung cap dich vu", "doanh thu ban hang cung cap dich vu", "gross revenue")):
        facets.append(RequiredFacet("gross_revenue", ("doanh thu ban hang va cung cap dich vu", "doanh thu ban hang cung cap dich vu", "gross revenue"), "VND"))
    if any(term in folded for term in ("giam tru doanh thu", "revenue deductions")):
        facets.append(RequiredFacet("revenue_deductions", ("cac khoan giam tru doanh thu", "giam tru doanh thu", "revenue deductions"), "VND"))
    if any(term in folded for term in ("phai thu", "receivable")):
        # A balance alone cannot answer a question about debtor identities
        # and credit quality. Keep these independently checkable requirements.
        for facet_id, cues, aliases in (
            ("receivable_counterparties", ("doi tac nao", "khach hang nao", "doi tuong nao", "counterparties"), ("doi tac", "khach hang", "doi tuong phai thu", "counterparties")),
            ("receivable_overdue", ("qua han", "overdue"), ("qua han", "overdue")),
            ("receivable_unsecured", ("khong co tai san bao dam", "unsecured"), ("khong co tai san bao dam", "khong co tai san dam bao", "unsecured")),
            ("receivable_extended", ("gia han", "extended"), ("gia han", "extended")),
            ("receivable_provision", ("trich lap du phong", "provision"), ("trich lap du phong", "du phong phai thu", "provision")),
        ):
            if any(cue in folded for cue in cues):
                facets.append(RequiredFacet(facet_id, aliases))

    if any(
        term in folded
        for term in (
            "thanh vien hdqt doc lap",
            "thanh vien doc lap",
            "independent director",
            "independent board member",
        )
    ):
        facets.append(RequiredFacet(
            "independent_board_member",
            (
                "thanh vien hdqt doc lap",
                "thanh vien hoi dong quan tri doc lap",
                "thanh vien doc lap",
                "independent director",
                "independent board member",
            ),
        ))

    qualitative = resolve_intent(text)
    if qualitative:
        required_concepts.append(qualitative.concept_id)

    board_requested = any(
        term in folded
        for term in ("hoi dong quan tri", "hdqt", "board of directors")
    )
    executives_requested = any(
        term in folded
        for term in ("ban dieu hanh", "ban tong giam doc", "executive management")
    )
    difference_membership = board_requested and executives_requested and any(
        term in folded for term in ("khong dong thoi", "ngoai", "tru", "set difference")
    )
    simultaneous_membership = not difference_membership and board_requested and executives_requested and any(
        term in folded for term in ("dong thoi", "vua", "both", "giao nhau")
    )
    if simultaneous_membership or difference_membership:
        required_concepts.extend(("board_of_directors", "executive_management"))
    if qualitative and qualitative.concept_id == "board_of_directors" and any(
        phrase in folded for phrase in ("gom nhung ai", "danh sach", "thanh phan", "members")
    ):
        # A supposedly complete board roster without its chair is not complete.
        facets.append(RequiredFacet("chairman", ("chu tich", "chairman")))

    operation = (
        "set_difference" if difference_membership
        else "set_intersection" if simultaneous_membership
        else _operation(folded, metrics)
    )
    roster_concepts = {"board_of_directors", "executive_management", "supervisory_board"}
    explicit_completeness = any(
        phrase in folded
        for phrase in (
            "chi khi co bang chung cho thay danh sach la day du",
            "danh sach day du",
            "day du tat ca",
            "complete list",
            "only if complete",
        )
    )
    roster_list = bool(set(required_concepts) & roster_concepts) and operation == "list"
    temporal = resolve_temporal_intent(text, request.known_as_of)
    requested_period = None
    requested_period_from = None
    requested_period_to = None
    qualitative_period = (
        resolve_qualitative_report_period(text)
        if qualitative is not None
        else None
    )
    if qualitative_period is not None and qualitative_period.mode == "year_window":
        requested_period_from = qualitative_period.period_from
        requested_period_to = qualitative_period.period_to
    elif temporal.period_explicit:
        requested_period = date.fromisoformat(temporal.requested_as_of)
    elif bare_year := re.search(r"(?<!\d)(20\d{2})(?!\d)", folded):
        requested_period = date(int(bare_year.group(1)), 12, 31)
    from ai_chat.domain.intent import reporting_scopes
    scopes = reporting_scopes(text)
    requested_scope = scopes[0] if len(scopes) == 1 else None
    return AnswerObligation(
        metric_keys=tuple(dict.fromkeys(metrics)),
        facets=tuple(_deduplicate_facets(facets)),
        required_concepts=tuple(dict.fromkeys(required_concepts)),
        operation=operation,
        requested_period=requested_period,
        requested_period_from=requested_period_from,
        requested_period_to=requested_period_to,
        requested_scope=requested_scope,
        qualitative_concept=qualitative.concept_id if qualitative else None,
        completeness_required=explicit_completeness or roster_list,
    )


def _operation(folded: str, metrics: list[str]) -> str:
    if any(phrase in folded for phrase in ("neu co nhieu nguon", "hai tai lieu", "nguon nao nen duoc uu tien")):
        return "source_arbitration"
    if any(phrase in folded for phrase in ("lon nhat", "cao nhat", "thap nhat", "xep hang", "ranking")):
        return "ranking"
    if any(phrase in folded for phrase in ("phan tram thay doi", "ty le tang truong", "tang bao nhieu phan tram", "percentage change")):
        return "percentage_change"
    if "chenh lech" in folded or "difference" in folded or re.search(r"(?:rieng(?: le)?|hop nhat)\s+tru\s+(?:rieng(?: le)?|hop nhat)", folded) or re.search(r"\b20\d{2}\s+tru\s+(?:nam\s+)?20\d{2}\b", folded):
        return "difference"
    if any(phrase in folded for phrase in ("co thay doi", "bien dong", "toc do tang", "tang hay giam", "thay doi ra sao")):
        return "period_comparison"
    if any(phrase in folded for phrase in ("tinh tong", "cong lai", "tong vay ngan han va dai han")):
        return "aggregation"
    if any(phrase in folded for phrase in (
        "ty trong tung",
        "ty trong doanh thu tung",
        "phan khuc kinh doanh",
        "theo phan khuc",
        "theo mang",
        "theo thi truong",
        "co cau",
    )):
        return "breakdown"
    if any(phrase in folded for phrase in ("gom nhung ai", "danh sach", "liet ke")):
        return "list"
    if "so sanh" in folded or "compare" in folded:
        return "comparison"
    if len(metrics) > 1 or re.search(r"\bgom\b.+\bva\b", folded):
        return "multi_lookup"
    return "lookup"


def _deduplicate_facets(facets: Iterable[RequiredFacet]) -> list[RequiredFacet]:
    output: list[RequiredFacet] = []
    seen: set[str] = set()
    for facet in facets:
        if facet.facet_id not in seen:
            seen.add(facet.facet_id)
            output.append(facet)
    return output


_FINANCIAL_ANSWER_CAPABILITIES = {
    "financial_fact", "financial_ratio", "cash_flow", "document_explanation", "comparison",
}


def calculation_gap_text(claims: tuple[dict, ...], obligations: tuple[Obligation, ...], failures=()) -> str:
    """Describe absent operands from accepted requirements and validated claims.

    This does not relax source validation or infer a value. It also runs after
    publication re-renders retained claims, so a partial answer keeps the
    explanation of which input still needs verified evidence.
    """
    missing = []
    for item in obligations:
        req = item.requirements
        if req is None or req.operation not in {"difference", "percentage_change", "ratio"}:
            continue
        periods = req.requested_periods or ((req.requested_period,) if req.requested_period else ())
        for ticker in item.entities:
            for metric in req.metric_keys:
                for period in periods:
                    available = any(
                        claim.get("claim_type") not in {"derived", "calculated"}
                        and str(claim.get("ticker") or "").upper() == ticker.upper()
                        and _claim_matches_metric(claim, _claim_subjects(claim), metric)
                        and _parse_claim_period(claim) == period
                        and (not req.requested_scope or _scope_from_claim(claim) == req.requested_scope)
                        for claim in claims
                    )
                    if not available:
                        spec = _METRICS_BY_KEY.get(metric)
                        parts = [ticker, spec.label if spec else metric, str(period)]
                        if req.requested_scope:
                            parts.append({"consolidated": "hợp nhất", "separate": "riêng"}.get(req.requested_scope, req.requested_scope))
                        if req.period_kind:
                            parts.append({"annual": "cả năm", "quarter": "riêng quý", "year_to_date": "lũy kế"}.get(req.period_kind, req.period_kind))
                        if req.knowledge_as_of:
                            parts.append(f"nguồn công bố đến {req.knowledge_as_of}")
                        missing.append("- " + " · ".join(parts))
    if missing:
        return "Chưa thể tính kết quả vì còn thiếu số liệu đã kiểm chứng:\n" + "\n".join(dict.fromkeys(missing))
    if any(failure.startswith("zero_denominator:") for failure in failures):
        return "Chưa thể tính tỷ lệ vì số ở mẫu số bằng 0."
    return ""


def validate_answer_obligations(
    request: TurnRequest,
    answer: Answer,
    *,
    obligations: tuple[Obligation, ...] | None = None,
) -> Answer:
    """Validate against accepted requirements; legacy callers compile once.

    Canonical callers never reinterpret request.text here. Source verification
    remains upstream; this boundary rejects source-backed but irrelevant claims.
    """
    constraint_gaps = tuple(dict.fromkeys(
        reason for item in (obligations or ()) if item.requirements
        for reason in item.requirements.unresolved
    ))
    if answer.state == "insufficient" and constraint_gaps:
        return replace(answer, text=_requirement_gap_text(constraint_gaps),
            routing_metadata={**answer.routing_metadata, "requirement_gaps": list(constraint_gaps)})
    if answer.state not in _VALIDATABLE_STATES:
        return answer
    if obligations is None:
        requirement = compile_answer_obligation(request)
        return _validate_requirement(answer, requirement)
    fingerprint = hashlib.sha256(json.dumps(
        [asdict(item) for item in obligations], default=str, sort_keys=True,
        ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    content_fingerprint = _answer_fingerprint(answer)
    previous = answer.routing_metadata.get("semantic_validation")
    if (isinstance(previous, dict) and previous.get("version") == _VALIDATION_VERSION
            and previous.get("requirements_fingerprint") == fingerprint
            and previous.get("content_fingerprint") == content_fingerprint):
        return answer
    relevant = tuple(item for item in obligations if item.kind != "education")
    requirements = tuple(item for item in relevant if item.requirements and item.requirements.applicable)
    if not requirements and not constraint_gaps and answer.capability_id not in _FINANCIAL_ANSWER_CAPABILITIES:
        return answer
    unknown = tuple(item.obligation_id for item in relevant
                    if item.requirements is None or item.requirements.unresolved
                    or not item.requirements.applicable)
    kept: list[dict] = []
    kept_receipts: dict[str, EvidenceReceipt] = {}
    rejections: list[dict] = []
    assigned: dict[str, list[int]] = {item.obligation_id: [] for item in requirements}
    for index, claim in enumerate(answer.claims):
        receipts = _receipts_for_claim(answer, claim, index)
        if claim.get("output_type") == "education" and any(item.kind == "education" for item in obligations):
            kept.append(claim)
            kept_receipts.update((item.evidence_id, item) for item in receipts)
            continue
        reasons: set[str] = set()
        matches: list[Obligation] = []
        for item in requirements:
            rejected = _claim_rejections(claim, receipts, item, requirements)
            if not rejected:
                matches.append(item)
            reasons.update(rejected)
        if not matches:
            rejections.append({"claim_index": index, "claim_id": str(claim.get("claim_id") or ""),
                               "reasons": sorted(reasons or {"financial_requirement_unresolved"})})
            continue
        accepted_index = len(kept)
        kept.append(_canonical_claim(claim, receipts))
        kept_receipts.update((item.evidence_id, item) for item in receipts)
        for item in matches:
            assigned[item.obligation_id].append(accepted_index)
    safe = replace(answer, claims=tuple(kept), evidence=tuple(kept_receipts.values()))
    if rejections or _has_financial_values(safe.claims):
        safe = replace(safe, text=_render_kept_claims(safe.claims, locale=request.locale or "vi"))
    evaluations: list[dict] = []
    failures: list[str] = []
    if unknown:
        failures.append("financial_requirement_unresolved")
    if rejections:
        failures.append("claims_rejected")
    for item in requirements:
        indexes = assigned[item.obligation_id]
        scoped_claims = tuple(safe.claims[index] for index in indexes)
        scoped_receipts: dict[str, EvidenceReceipt] = {}
        for index in indexes:
            scoped_receipts.update((receipt.evidence_id, receipt) for receipt in _receipts_for_claim(safe, safe.claims[index], index))
        scoped = replace(safe, claims=scoped_claims, evidence=tuple(scoped_receipts.values()))
        # Scope and source compatibility were checked per claim (including
        # every operand of a cross-scope calculation), not across an answer's
        # union of evidence from several legitimate scopes.
        result = _validate_requirement(scoped, replace(item.requirements, requested_scope=None))
        detail = dict(result.routing_metadata.get("semantic_validation") or {})
        detail["obligation_id"] = item.obligation_id
        detail["requested_scope"] = item.requirements.requested_scope
        detail["knowledge_as_of"] = item.requirements.knowledge_as_of
        detail["requested_unit"] = item.requirements.requested_unit
        if not scoped_claims:
            detail.update(passed=False, failures=["obligation_unanswered"])
        if item.requirements.unresolved:
            detail.update(passed=False, unresolved=list(item.requirements.unresolved))
            detail["failures"] = [*detail.get("failures", ()), "financial_requirement_unresolved"]
        observed_entities = {str(claim.get("ticker") or "").upper() for claim in scoped_claims}
        observed_entities.update(str(receipt.metadata.get("ticker") or "").upper() for receipt in scoped_receipts.values())
        missing_entities = sorted(set(item.entities) - observed_entities)
        if missing_entities:
            detail.update(passed=False, missing_entities=missing_entities)
            detail["failures"] = [*detail.get("failures", ()), "entities_incomplete"]
        evaluations.append(detail)
        failures.extend(detail.get("failures", ()))
    if not kept:
        failures.append("no_valid_claims")
    validation = {
        "version": _VALIDATION_VERSION,
        "requirements_fingerprint": fingerprint,
        "passed": not failures,
        "failures": list(dict.fromkeys(failures)),
        "obligations": evaluations,
        "unresolved_obligations": list(unknown),
        "rejected_claims": rejections,
    }
    # Do not retain pre-validation prose after rejecting a claim: it may still
    # contain the rejected number even when answer.claims has been filtered.
    text = safe.text
    if not kept:
        safe = replace(safe, state="insufficient", text="Chưa có bằng chứng đúng với yêu cầu để đưa ra câu trả lời.",
                       degradation="semantic_validation_failed")
    elif failures:
        prefix = "Chỉ xác nhận được các phần có bằng chứng phù hợp; yêu cầu chưa được đáp ứng đầy đủ.\n"
        safe = replace(safe, state="partial", text=text if text.startswith(prefix) else prefix + text,
                       degradation="semantic_validation_partial")
    else:
        safe = replace(safe, text=text)
        if safe.state == "partial":
            safe = replace(safe, text="Yêu cầu mới được đáp ứng một phần; chưa đủ bằng chứng để kết luận toàn bộ.\n" + text)
    if constraint_gaps:
        safe = replace(safe, text=safe.text + "\n\n" + _requirement_gap_text(constraint_gaps))
    missing = sorted({entity for detail in evaluations for entity in detail.get("missing_entities", ())})
    if missing:
        safe = replace(safe, text=safe.text + "\n\nChưa có bằng chứng đáp ứng yêu cầu cho: " + ", ".join(missing) + ".")
    if failures:
        gap = calculation_gap_text(safe.claims, obligations, answer.routing_metadata.get("operation_failures", ()))
        if gap:
            safe = replace(safe, text=safe.text + "\n\n" + gap)
    validation["content_fingerprint"] = _answer_fingerprint(safe)
    return replace(safe, routing_metadata={**answer.routing_metadata, "semantic_validation": validation})


def _answer_fingerprint(answer: Answer) -> str:
    return hashlib.sha256(json.dumps({"text": answer.text, "claims": answer.claims,
        "evidence": [asdict(item) for item in answer.evidence]}, sort_keys=True,
        default=str, ensure_ascii=False).encode("utf-8")).hexdigest()


def _receipts_for_claim(answer: Answer, claim: dict, index: int) -> tuple[EvidenceReceipt, ...]:
    ids = set(str(value) for value in claim.get("evidence_ids", ()))
    if ids:
        return tuple(item for item in answer.evidence if item.evidence_id in ids)
    claim_id = str(claim.get("claim_id") or "")
    linked = tuple(item for item in answer.evidence if claim_id and item.claim_scope == claim_id)
    if linked:
        return linked
    if len(answer.evidence) == 1:
        return answer.evidence
    if len(answer.evidence) == len(answer.claims):
        return (answer.evidence[index],)
    return ()


def _claim_rejections(
    claim: dict,
    receipts: tuple[EvidenceReceipt, ...],
    obligation: Obligation,
    all_obligations: tuple[Obligation, ...] = (),
) -> tuple[str, ...]:
    req = obligation.requirements
    if req.unresolved:
        # Claims for a weaker surrogate requirement cannot stand in for an
        # unsupported original request, even when the source itself is valid.
        return tuple(req.unresolved)
    if _is_derived(claim) and str(claim.get("operation") or "") in {
        "difference", "percentage_change", "ratio", "sum", "aggregation", "comparison", "period_comparison",
    }:
        return _derived_claim_rejections(claim, receipts, obligation, all_obligations or (obligation,))
    subjects = _claim_subjects(claim)
    metrics = {metric: (0,) for metric in req.metric_keys if _claim_matches_metric(claim, subjects, metric)}
    # An explicit incompatible metric id is stronger than a coincidental alias
    # in a copied row path or quote.
    if claim.get("metric") and req.metric_keys and claim["metric"] not in req.metric_keys:
        metrics = {}
    facets = {facet.facet_id: (0,) for facet in req.facets
              if any(_contains_phrase(subject, alias) for subject in subjects for alias in facet.aliases)}
    concept_match = str(claim.get("concept_id") or "") in {*req.required_concepts, req.qualitative_concept}
    reasons: list[str] = []
    if concept_match and claim.get("concept_id") == "related_parties" and not facets and any(
        facet.facet_id == "receivable_counterparties" for facet in req.facets
    ):
        reasons.append("dependent_subject_unverified")
    if not metrics and not facets and not concept_match and req.operation != "source_arbitration":
        reasons.append("metric_mismatch" if req.metric_keys else "facet_mismatch")
    numeric = bool(metrics) or any(facet.expected_unit and facet.facet_id in facets for facet in req.facets)
    if numeric and _claim_numeric_value(claim, tuple(metrics)) is None:
        reasons.append("numeric_value_unverified")
    one = Answer("full", "", "document_explanation", (claim,), receipts)
    tickers = {str(value).upper() for value in (claim.get("ticker"), *(receipt.metadata.get("ticker") for receipt in receipts)) if value}
    if obligation.entities and tickers and not tickers.issubset({value.upper() for value in obligation.entities}):
        reasons.append("entity_mismatch")
    elif obligation.entities and not tickers:
        reasons.append("entity_unverified")
    scope = _scope_result(one, req.requested_scope)
    if scope == "mismatch":
        reasons.append("scope_mismatch")
    elif scope == "unknown":
        reasons.append("scope_unverified")
    periods = _claim_periods(one)
    if numeric and _parse_claim_period(claim) is None:
        # A report's date is not the date of every numeric cell it contains.
        # Qualitative document statements may still use document period_end.
        periods = tuple(value for receipt in receipts for value in (
            _parse_date(receipt.metadata.get("cell_period")) or _parse_claim_period(receipt.metadata),
        ) if value is not None)
    expected_periods = getattr(req, "requested_periods", ())
    if expected_periods:
        if any(value not in expected_periods for value in periods):
            reasons.append("period_mismatch")
        if not periods:
            reasons.append("period_unverified")
    else:
        period_result = _period_result(one, req.requested_period, req.requested_period_from, req.requested_period_to, observed_periods=periods)
        if period_result in {"prior", "future"}:
            reasons.append("period_mismatch")
        elif period_result == "unknown":
            reasons.append("period_unverified")
    if req.period_kind in {"quarter", "year_to_date", "annual"} and _needs_period_kind(req):
        kinds = tuple(_fold(value) for value in (
            claim.get("period_kind") or claim.get("period_basis"),
            *(receipt.metadata.get("period_kind") or receipt.metadata.get("period_basis") for receipt in receipts),
        ) if value)
        expected = _fold(req.period_kind)
        aliases = {"ytd": "year to date", "quarter only": "quarter", "standalone quarter": "quarter", "fy": "annual", "full year": "annual"}
        if not kinds:
            reasons.append("period_kind_unverified")
        elif any(aliases.get(value, value) != expected for value in kinds):
            reasons.append("period_kind_mismatch")
    if _unit_failures(one, req, metrics, facets):
        reasons.append("unit_mismatch")
    if req.requested_unit and not _requested_unit_matches(str(claim.get("unit") or ""), req.requested_unit):
        reasons.append("requested_unit_mismatch")
    if _hierarchy_failures(one, req, metrics):
        reasons.append("metric_hierarchy_mismatch")
    reasons.extend(_source_consistency_rejections(claim, receipts, req, metrics, facets))
    if claim.get("unit_conversion") is not None:
        reasons.extend(_conversion_rejections(claim, receipts, obligation, all_obligations or (obligation,)))
    cutoff = _parse_date(req.knowledge_as_of)
    if cutoff:
        published = tuple(_parse_date(receipt.metadata.get("official_published_at")
                          or receipt.metadata.get("source_publication_date"))
                          for receipt in receipts)
        # available_at/ingested_at is an ingestion timestamp, not proof that a
        # public disclosure existed by the user's knowledge cutoff.
        if not published or any(value is None for value in published):
            reasons.append("knowledge_cutoff_unverified")
        if any(value is not None and value > cutoff for value in published):
            reasons.append("knowledge_cutoff_mismatch")
    return tuple(dict.fromkeys(reasons))


def _claim_numeric_value(claim: dict, metrics: tuple[str, ...]):
    values = [claim.get("value"), claim.get("value_scaled")]
    values.extend(claim.get(field) for metric in metrics for field in _STRUCTURED_CLAIM_FIELDS.get(metric, (metric,)))
    for value in values:
        if value is not None:
            return decimal_value(value)
    return None


def _needs_period_kind(requirement: AnswerObligation) -> bool:
    metrics = set(requirement.metric_keys)
    for key in tuple(metrics):
        spec = _METRICS_BY_KEY.get(key)
        if spec is not None:
            metrics.update(spec.operand_keys)
    return any(_METRICS_BY_KEY.get(key) is not None and _METRICS_BY_KEY[key].statement_type in {"income_statement", "cash_flow"}
               for key in metrics) or any(facet.facet_id in {"gross_revenue", "revenue_deductions"} for facet in requirement.facets)


def _source_consistency_rejections(claim: dict, receipts: tuple[EvidenceReceipt, ...], req: AnswerObligation,
                                  metrics: dict, facets: dict) -> tuple[str, ...]:
    """Check explicit cell attributes, without confusing document and cell time."""
    failures: list[str] = []
    claimed_period = _parse_claim_period(claim)
    claimed_metric = str(claim.get("metric") or "")
    expected_units = {
        _METRICS_BY_KEY[metric].unit for metric in metrics if metric in _METRICS_BY_KEY
    } | {facet.expected_unit for facet in req.facets if facet.facet_id in facets and facet.expected_unit}
    for receipt in receipts:
        metadata = receipt.metadata
        # period_end on document evidence can be 2025 while its comparative
        # cell is 2024. Only an explicit cell period / period+year is binding.
        source_period = _parse_date(metadata.get("cell_period")) or _parse_claim_period(metadata)
        if claimed_period and source_period and claimed_period != source_period:
            failures.append("source_period_mismatch")
        source_unit = metadata.get("unit")
        if source_unit and expected_units and not any(_unit_compatible(str(source_unit), expected) for expected in expected_units):
            failures.append("source_unit_mismatch")
        source_metric = str(metadata.get("metric") or metadata.get("metric_key") or "")
        if claimed_metric and source_metric in _METRICS_BY_KEY and source_metric != claimed_metric:
            failures.append("source_metric_mismatch")
        field_code = metadata.get("field_code")
        if claimed_metric in _METRICS_BY_KEY and field_code:
            expected_code = _METRICS_BY_KEY[claimed_metric].field_code
            if expected_code and str(field_code) != expected_code:
                failures.append("source_metric_mismatch")
        row_path = metadata.get("row_path")
        if metrics and isinstance(row_path, (list, tuple)) and row_path:
            leaf = str(row_path[-1] or "").strip(" ▪•-\t")
            source_matches = {
                key for key in _METRICS_BY_KEY
                if _claim_matches_metric({"subject": leaf}, (_fold(leaf),), key)
            }
            if source_matches and not source_matches.intersection(metrics):
                failures.append("source_metric_mismatch")
    return tuple(dict.fromkeys(failures))


def _derived_claim_rejections(claim: dict, receipts: tuple[EvidenceReceipt, ...], obligation: Obligation,
                              obligations: tuple[Obligation, ...]) -> tuple[str, ...]:
    req = obligation.requirements
    operation = str(claim.get("operation") or "")
    if req.metric_keys and claim.get("metric") not in req.metric_keys:
        return ("metric_mismatch",)
    equivalent = {"sum": "aggregation", "comparison": "period_comparison"}
    if equivalent.get(operation, operation) != equivalent.get(req.operation, req.operation):
        return ("operation_mismatch",)
    operands = claim.get("operands")
    if not isinstance(operands, (list, tuple)) or len(operands) < 2 or not all(isinstance(value, dict) for value in operands):
        return ("operands_unverified",)
    matched_current = False
    for operand in operands:
        if _is_derived(operand):
            return ("nested_operands_unverified",)
        ids = set(operand.get("evidence_ids") or ())
        sources = tuple(receipt for receipt in receipts if receipt.evidence_id in ids)
        if not sources:
            return ("operands_unverified",)
        matches = []
        for candidate in obligations:
            if candidate.requirements is None or not candidate.requirements.applicable:
                continue
            source_requirement = replace(candidate.requirements, requested_unit=None)
            if not _claim_rejections(operand, sources, replace(candidate, requirements=source_requirement)):
                matches.append(candidate.obligation_id)
        if not matches:
            return ("operand_requirement_mismatch",)
        matched_current = matched_current or obligation.obligation_id in matches
    if not matched_current:
        return ("metric_mismatch",)
    operand_dates = tuple(_parse_claim_period(operand) for operand in operands)
    if operation in {"difference", "percentage_change", "ratio"} and len({
        (operand.get("ticker"), _scope_from_claim(operand), when)
        for operand, when in zip(operands, operand_dates)
    }) != len(operands):
        return ("duplicate_operand_coordinates",)
    if all(operand_dates) and len(set(operand_dates)) == 2:
        if req.operand_order == "latest_first":
            expected_dates = tuple(sorted(operand_dates, reverse=True))
        else:
            expected_dates = req.requested_periods
            if len(expected_dates) != 2:
                expected_dates = tuple(dict.fromkeys(
                    required.requested_period for candidate in obligations
                    if (required := candidate.requirements) is not None
                    and required.requested_period is not None
                    and set(required.metric_keys).intersection(req.metric_keys)
                ))
        if len(expected_dates) == 2 and operand_dates != expected_dates:
            return ("operand_order_mismatch",)
    operand_scopes = tuple(_scope_from_claim(operand) for operand in operands)
    expected_scopes = tuple(dict.fromkeys(candidate.requirements.requested_scope for candidate in obligations
        if candidate.requirements and candidate.requirements.requested_scope
        and set(candidate.requirements.metric_keys).intersection(req.metric_keys)))
    if len(expected_scopes) == 2 and all(operand_scopes) and len(set(operand_scopes)) == 2 and operand_scopes != expected_scopes:
        return ("operand_order_mismatch",)
    if operation in {"percentage_change", "ratio"}:
        if str(claim.get("unit") or "").strip() not in {"%", "ratio", "x", "times"}:
            return ("unit_mismatch",)
    elif req.requested_unit and not _requested_unit_matches(str(claim.get("unit") or ""), req.requested_unit):
        return ("requested_unit_mismatch",)
    if operation in {"difference", "percentage_change", "ratio"}:
        try:
            calculated = evaluate_binary(operation, operands, target_unit=str(claim.get("unit") or ""))
        except FinancialArithmeticError as exc:
            return (f"arithmetic_{exc.reason}",)
        if decimal_value(claim.get("value")) != calculated.value:
            return ("calculated_value_mismatch",)
    if claim.get("unit_conversion") is not None:
        return _conversion_rejections(claim, receipts, obligation, obligations)
    return ()


def _scope_from_claim(claim: dict) -> str | None:
    value = _fold(claim.get("scope"))
    return "consolidated" if value in {"consolidated", "hop nhat"} else "separate" if value in {"separate", "standalone", "rieng le"} else None


def _conversion_rejections(claim: dict, receipts: tuple[EvidenceReceipt, ...], obligation: Obligation,
                           obligations: tuple[Obligation, ...]) -> tuple[str, ...]:
    conversion = claim.get("unit_conversion")
    if not isinstance(conversion, dict):
        return ("unit_conversion_unverified",)
    source = conversion.get("source_claim")
    if not isinstance(source, dict) or source.get("unit_conversion") is not None:
        return ("unit_conversion_unverified",)
    source_value = source.get("value") if source.get("value") is not None else source.get("value_scaled")
    if decimal_value(conversion.get("source_value")) != decimal_value(source_value) or conversion.get("source_unit") != source.get("unit"):
        return ("unit_conversion_source_mismatch",)
    if not _requested_unit_matches(str(conversion.get("target_unit") or ""), str(claim.get("unit") or "")):
        return ("unit_conversion_target_mismatch",)
    try:
        result = convert_value(source_value, str(source.get("unit") or ""), str(claim.get("unit") or ""))
    except FinancialArithmeticError as exc:
        return (f"conversion_{exc.reason}",)
    if decimal_value(claim.get("value")) != result.value or decimal_value(conversion.get("factor")) != result.factor:
        return ("unit_conversion_value_mismatch",)
    source_obligation = replace(obligation, requirements=replace(obligation.requirements, requested_unit=None))
    return _claim_rejections(source, receipts, source_obligation, obligations)


def _canonical_claim(claim: dict, receipts: tuple[EvidenceReceipt, ...] = ()) -> dict:
    if _is_derived(claim) and claim.get("operation") in {"difference", "percentage_change", "ratio"}:
        result = evaluate_binary(claim["operation"], claim["operands"], target_unit=claim["unit"])
        return {**claim, "formula": result.formula}
    if _parse_claim_period(claim) is None:
        periods = {value for receipt in receipts for value in (
            _parse_date(receipt.metadata.get("cell_period")) or _parse_claim_period(receipt.metadata),
        ) if value is not None}
        if len(periods) == 1:
            return {**claim, "period": next(iter(periods)).isoformat()}
    return claim


def _has_financial_values(claims: tuple[dict, ...]) -> bool:
    return any(claim.get("output_type") != "education" and (
        claim.get("value") is not None or claim.get("value_scaled") is not None
        or claim.get("metric") in _METRICS_BY_KEY
    ) for claim in claims)


def _requested_unit_matches(actual: str, requested: str) -> bool:
    units = {"ty dong": "billion vnd", "trieu dong": "million vnd", "dong": "vnd"}
    return units.get(_fold(actual), _fold(actual)) == units.get(_fold(requested), _fold(requested))


def _render_kept_claims(claims: tuple[dict, ...], *, locale: str = "vi") -> str:
    lines: list[str] = []
    for claim in claims:
        if claim.get("output_type") == "education":
            # The education claim identifies immutable reviewed registry
            # content. Re-render that content, never the mixed numeric draft.
            from ai_chat.application.education import default_education_resolver
            resolver = default_education_resolver()
            topic = str(claim.get("topic_id") or "")
            if topic in resolver.registry.topics:
                selected = locale if locale in {"vi", "en", "zh-CN", "zh-TW"} else "vi"
                lines.append(resolver._render((topic,), ("definition", "formula", "interpretation", "caveats"), False, selected))
            continue
        label = str(claim.get("label") or claim.get("subject") or claim.get("metric") or claim.get("concept_id") or "Kết quả")
        value = claim.get("value") if claim.get("value") is not None else claim.get("value_scaled")
        if value is None and claim.get("metric"):
            value = claim.get(claim["metric"])
        if value is None:
            value = claim.get("quote") or claim.get("object") or claim.get("text") or "Đã có bằng chứng phù hợp"
        period = str(claim.get("period") or "")
        if claim.get("year") and period.upper() in {"FY", "Y", "ANNUAL", "Q1", "Q2", "Q3", "Q4"}:
            period = f"{period}/{claim['year']}"
        elif not period:
            period = str(claim.get("period_end") or claim.get("date") or "")
        details = " · ".join(str(value) for value in (claim.get("ticker"), period, claim.get("scope")) if value)
        lines.append(f"- {label}: {value} {claim.get('unit') or ''}".rstrip() + (f" ({details})" if details else ""))
        if claim.get("formula") and _is_derived(claim):
            lines.append(f"  Công thức: {claim['formula']}.")
    if any(claim.get("period_fallback_applied") is True for claim in claims):
        lines.append("Lưu ý: số liệu được lấy từ kỳ gần nhất có dữ liệu.")
    return "\n".join(lines)


def _validate_requirement(answer: Answer, obligation: AnswerObligation) -> Answer:
    """Downgrade a publishable answer that does not satisfy its obligations.

    This function never upgrades an answer.  Source verification remains the
    responsibility of ``bind_verified_claims``; this validator decides only
    whether the verified claims are relevant and complete enough for ``full``.
    """
    if answer.state not in _VALIDATABLE_STATES or not answer.claims:
        return answer
    if any(claim.get("output_type") == "education" for claim in answer.claims):
        non_education = tuple(
            claim for claim in answer.claims if claim.get("output_type") != "education"
        )
        if not non_education:
            return answer

    if not obligation.applicable:
        return answer

    claim_texts = tuple(_claim_subjects(claim) for claim in answer.claims)
    metric_matches: dict[str, tuple[int, ...]] = {}
    for metric in obligation.metric_keys:
        metric_matches[metric] = tuple(
            index
            for index, (claim, subjects) in enumerate(zip(answer.claims, claim_texts))
            if _claim_matches_metric(claim, subjects, metric)
        )
    facet_matches: dict[str, tuple[int, ...]] = {}
    for facet in obligation.facets:
        facet_matches[facet.facet_id] = tuple(
            index
            for index, subjects in enumerate(claim_texts)
            if any(_contains_phrase(subject, alias) for subject in subjects for alias in facet.aliases)
        )
    concept_matches: dict[str, tuple[int, ...]] = {}
    for concept in obligation.required_concepts:
        concept_matches[concept] = tuple(
            index
            for index, claim in enumerate(answer.claims)
            if str(claim.get("concept_id") or "") == concept
        )

    missing_metrics = tuple(metric for metric, matches in metric_matches.items() if not matches)
    missing_facets = tuple(facet for facet, matches in facet_matches.items() if not matches)
    missing_concepts = tuple(
        concept for concept, matches in concept_matches.items() if not matches
    )
    matched_indexes = {
        index
        for matches in (
            *metric_matches.values(),
            *facet_matches.values(),
            *concept_matches.values(),
        )
        for index in matches
    }
    if obligation.qualitative_concept:
        qualitative_matches = {
            index
            for index, claim in enumerate(answer.claims)
            if str(claim.get("concept_id") or "") == obligation.qualitative_concept
        }
        matched_indexes.update(qualitative_matches)

    failures: list[str] = []
    fatal: list[str] = []
    if obligation.metric_keys and not any(metric_matches.values()):
        fatal.append("metric_mismatch")
    elif missing_metrics:
        failures.append("missing_metrics")
    if obligation.facets and not any(facet_matches.values()):
        # A matched canonical metric may still be useful when an auxiliary
        # operand/facet is absent, so only reject if nothing relevant matched.
        if not matched_indexes:
            fatal.append("facet_mismatch")
        else:
            failures.append("missing_facets")
    elif missing_facets:
        failures.append("missing_facets")
    if obligation.required_concepts and not any(concept_matches.values()):
        fatal.append("concept_mismatch")
    elif missing_concepts:
        failures.append("missing_concepts")

    hierarchy_failures = _hierarchy_failures(answer, obligation, metric_matches)
    if hierarchy_failures:
        fatal.append("metric_hierarchy_mismatch")

    unit_failures = _unit_failures(
        answer,
        obligation,
        metric_matches,
        facet_matches,
    )
    if unit_failures:
        fatal.append("unit_mismatch")

    if obligation.requested_periods:
        observed = set(_claim_periods(answer))
        period_result = "exact" if set(obligation.requested_periods).issubset(observed) else "unknown"
    else:
        period_result = _period_result(
            answer,
            obligation.requested_period,
            obligation.requested_period_from,
            obligation.requested_period_to,
        )
    if period_result == "future":
        fatal.append("period_mismatch")
    elif period_result in {"prior", "unknown"}:
        failures.append("period_not_exact")

    scope_result = _scope_result(answer, obligation.requested_scope)
    if scope_result == "mismatch":
        fatal.append("scope_mismatch")
    elif scope_result == "unknown":
        failures.append("scope_unverified")

    if not _operation_satisfied(obligation, answer, metric_matches, matched_indexes):
        failures.append("operation_incomplete")

    if obligation.completeness_required and not _completeness_satisfied(answer):
        failures.append("completeness_unverified")

    if obligation.operation == "source_arbitration" and len(answer.evidence) < 2:
        failures.append("source_arbitration_incomplete")

    failures = list(dict.fromkeys(failures))
    fatal = list(dict.fromkeys(fatal))
    validation = {
        "version": _VALIDATION_VERSION,
        "passed": not failures and not fatal,
        "operation": obligation.operation,
        "required_metrics": list(obligation.metric_keys),
        "matched_metrics": [key for key, matches in metric_matches.items() if matches],
        "missing_metrics": list(missing_metrics),
        "required_facets": [facet.facet_id for facet in obligation.facets],
        "missing_facets": list(missing_facets),
        "required_concepts": list(obligation.required_concepts),
        "missing_concepts": list(missing_concepts),
        "completeness_required": obligation.completeness_required,
        "required_periods": [value.isoformat() for value in obligation.requested_periods],
        "requested_scope": obligation.requested_scope,
        "failures": [*fatal, *failures],
    }
    metadata = {**answer.routing_metadata, "semantic_validation": validation}
    if fatal:
        return Answer(
            state="insufficient",
            capability_id=answer.capability_id,
            text=(
                "Kết quả truy xuất đã bị bộ kiểm tra nghiệp vụ P0 loại bỏ vì "
                f"{_reason_text([*fatal, *failures])}. "
                "Chưa có bằng chứng đúng và đủ để trả lời yêu cầu này."
            ),
            degradation="semantic_validation_failed",
            routing_metadata=metadata,
        )
    if failures:
        safe_text = re.sub(
            r"(?m)^-\s*Đã xác minh\s*[—-]\s*",
            "- Bằng chứng mới đáp ứng một phần — ",
            answer.text,
        )
        return replace(
            answer,
            state="partial",
            text=(
                "Chưa thể xác nhận đây là câu trả lời đầy đủ vì "
                f"{_reason_text(failures)}.\n{safe_text}"
            ),
            degradation="semantic_validation_partial",
            routing_metadata=metadata,
        )
    return replace(answer, routing_metadata=metadata)


def _claim_subjects(claim: dict) -> tuple[str, ...]:
    values: list[str] = []
    for key in ("metric", "label", "subject", "predicate", "quote"):
        value = claim.get(key)
        if value:
            values.append(_fold(value))
    return tuple(dict.fromkeys(value for value in values if value))


def _contains_phrase(subject: str, alias: str) -> bool:
    folded_alias = _fold(alias)
    return bool(
        folded_alias
        and re.search(
            rf"(?<![a-z0-9]){re.escape(folded_alias)}(?![a-z0-9])",
            subject,
        )
    )


_STRICT_SUBJECT_METRICS: dict[str, tuple[str, ...]] = {
    "total_assets": ("tong tai san", "total assets"),
    "total_liabilities": ("tong no phai tra", "tong no", "total liabilities"),
    "financial_expenses": ("chi phi tai chinh", "financial expenses", "finance costs"),
    "selling_expenses": ("chi phi ban hang", "selling expenses"),
    "corporate_operating_profit": (
        "loi nhuan tu hoat dong kinh doanh",
        "loi nhuan thuan tu hoat dong kinh doanh",
        "corporate operating profit",
    ),
    "fixed_assets": ("tai san co dinh", "fixed assets"),
    "operating_revenue": ("doanh thu hoat dong", "operating revenue", "doanh thu"),
}

_STRUCTURED_CLAIM_FIELDS: dict[str, tuple[str, ...]] = {
    "pe": ("pe", "pe_ttm", "pe_ratio"),
    "pb": ("pb", "pb_ratio"),
}

_FORBIDDEN_QUALIFIERS: dict[str, tuple[str, ...]] = {
    "financial_expenses": ("chi phi tai chinh khac",),
    "operating_revenue": (
        "doanh thu khac",
        "doanh thu tai chinh",
        "doanh thu chua thuc hien",
        "doanh thu noi bo",
    ),
    "fixed_assets": (
        "hao mon",
        "khau hao",
        "nguyen gia",
        "thanh ly",
        "nhuong ban",
    ),
}

_HIERARCHY_LEAF_FORBIDDEN: dict[str, tuple[str, ...]] = {
    "cost_of_goods_sold": (
        "gia von khac",
        "gia von hang hoa da ban",
        "gia von thanh pham da ban",
        "gia von dich vu da cung cap",
    ),
}


def _hierarchy_failures(
    answer: Answer,
    obligation: AnswerObligation,
    metric_matches: dict[str, tuple[int, ...]],
) -> tuple[str, ...]:
    """Reject a child cell that only matched the requested parent label."""
    evidence_by_id = {item.evidence_id: item for item in answer.evidence}
    failures: list[str] = []
    for metric, indexes in metric_matches.items():
        for index in indexes:
            claim = answer.claims[index]
            explicit_ids = tuple(str(value) for value in claim.get("evidence_ids", ()))
            receipts = [
                evidence_by_id[evidence_id]
                for evidence_id in explicit_ids
                if evidence_id in evidence_by_id
            ]
            if not receipts and claim.get("claim_id"):
                claim_id = str(claim["claim_id"])
                receipts = [
                    receipt
                    for receipt in answer.evidence
                    if receipt.claim_scope == claim_id
                ]
            if not receipts and len(answer.evidence) == 1:
                receipts = [answer.evidence[0]]
            if not receipts and len(answer.evidence) == len(answer.claims):
                receipts = [answer.evidence[index]]
            for receipt in receipts:
                row_path = receipt.metadata.get("row_path")
                if not isinstance(row_path, (list, tuple)) or len(row_path) < 2:
                    continue
                leaf = str(row_path[-1] or "").strip(" ▪•-\t")
                leaf_subjects = (_fold(leaf),) if leaf else ()
                governed_descendant = any(
                    _claim_matches_metric(
                        {"subject": leaf},
                        leaf_subjects,
                        descendant_key,
                    )
                    for descendant_key in metric_descendant_keys(metric)
                )
                legacy_unregistered_child = any(
                    phrase in _fold(leaf)
                    for phrase in _HIERARCHY_LEAF_FORBIDDEN.get(metric, ())
                )
                if governed_descendant or legacy_unregistered_child or not leaf_subjects or not _claim_matches_metric(
                    {"subject": leaf}, leaf_subjects, metric
                ):
                    failures.append(metric)
    return tuple(dict.fromkeys(failures))


def _claim_matches_metric(claim: dict, subjects: tuple[str, ...], metric_key: str) -> bool:
    if str(claim.get("metric") or "") == metric_key:
        return True
    claim_fields = _STRUCTURED_CLAIM_FIELDS.get(metric_key, (metric_key,))
    if any(field in claim and claim.get(field) is not None for field in claim_fields):
        return True
    spec = _METRICS_BY_KEY.get(metric_key)
    if spec is None:
        return False
    aliases = _STRICT_SUBJECT_METRICS.get(metric_key) or (spec.label, *spec.aliases)
    for subject in subjects:
        if any(phrase in subject for phrase in _FORBIDDEN_QUALIFIERS.get(metric_key, ())):
            continue
        if any(_contains_phrase(subject, alias) for alias in aliases):
            return True
    return False


def _unit_failures(
    answer: Answer,
    obligation: AnswerObligation,
    metric_matches: dict[str, tuple[int, ...]],
    facet_matches: dict[str, tuple[int, ...]],
) -> tuple[str, ...]:
    failures: list[str] = []
    for metric, indexes in metric_matches.items():
        expected = getattr(_METRICS_BY_KEY.get(metric), "unit", None)
        for index in indexes:
            if _is_derived(answer.claims[index]) and answer.claims[index].get("operation") in {"percentage_change", "ratio"}:
                # The result has a dimensionless unit; its financial operand
                # units are checked separately against their source metrics.
                continue
            unit = answer.claims[index].get("unit")
            if expected and unit and not _unit_compatible(str(unit), expected):
                failures.append(metric)
    facets = {facet.facet_id: facet for facet in obligation.facets}
    for facet_id, indexes in facet_matches.items():
        expected = facets[facet_id].expected_unit
        for index in indexes:
            if _is_derived(answer.claims[index]) and answer.claims[index].get("operation") in {"percentage_change", "ratio"}:
                continue
            unit = answer.claims[index].get("unit")
            if expected and unit and not _unit_compatible(str(unit), expected):
                failures.append(facet_id)
    return tuple(dict.fromkeys(failures))


def _unit_compatible(actual: str, expected: str) -> bool:
    actual_folded, expected_folded = _fold(actual), _fold(expected)
    if expected_folded == "vnd":
        return any(token in actual_folded for token in ("vnd", "dong")) and not any(token in actual_folded for token in ("share", "co phieu"))
    if expected_folded == "vnd share":
        return any(token in actual_folded for token in ("share", "co phieu")) and any(
            token in actual_folded for token in ("vnd", "dong")
        )
    if expected_folded == "shares":
        return any(token in actual_folded for token in ("share", "co phieu")) and not any(token in actual_folded for token in ("vnd", "dong"))
    if expected_folded == "days":
        return any(token in actual_folded for token in ("day", "ngay"))
    return actual_folded == expected_folded


def _claim_periods(answer: Answer) -> tuple[date, ...]:
    values: list[date] = []
    for claim in answer.claims:
        parsed = _parse_claim_period(claim)
        if parsed:
            values.append(parsed)
        if _is_derived(claim):
            for operand in claim.get("operands") or ():
                if isinstance(operand, dict):
                    operand_period = _parse_claim_period(operand)
                    if operand_period:
                        values.append(operand_period)
    if not values:
        for evidence in answer.evidence:
            raw = evidence.metadata.get("period") or evidence.metadata.get("period_end")
            parsed = _parse_date(raw)
            if parsed:
                values.append(parsed)
    return tuple(values)


def _parse_claim_period(claim: dict) -> date | None:
    period = str(claim.get("period") or "")
    year = claim.get("year")
    direct = _parse_date(period)
    if direct:
        return direct
    if year is None:
        return None
    match = re.fullmatch(r"Q([1-4])", period, re.IGNORECASE)
    if match:
        month = int(match.group(1)) * 3
        day = {3: 31, 6: 30, 9: 30, 12: 31}[month]
        return date(int(year), month, day)
    if period.upper() in {"FY", "Y", "ANNUAL"}:
        return date(int(year), 12, 31)
    return None


def _parse_date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _period_result(
    answer: Answer,
    requested: date | None,
    requested_from: date | None = None,
    requested_to: date | None = None,
    *,
    observed_periods: tuple[date, ...] | None = None,
) -> str:
    if requested is None and (requested_from is None or requested_to is None):
        return "not_requested"
    periods = _claim_periods(answer) if observed_periods is None else observed_periods
    if not periods:
        return "unknown"
    if requested_from is not None and requested_to is not None:
        if all(requested_from <= period <= requested_to for period in periods):
            return "exact"
        if any(period > requested_to for period in periods):
            return "future"
        return "prior"
    if all(period == requested for period in periods):
        return "exact"
    if any(period > requested for period in periods):
        return "future"
    return "prior"


def _scope_result(answer: Answer, requested: str | None) -> str:
    if requested is None:
        return "not_requested"
    scopes: list[str] = []
    for claim in answer.claims:
        scope = _fold(claim.get("scope"))
        if scope:
            scopes.append("consolidated" if scope in {"consolidated", "hop nhat"} else "separate" if scope in {"separate", "standalone", "rieng le"} else scope)
    for evidence in answer.evidence:
        metadata = evidence.metadata
        raw = metadata.get("scope") or metadata.get("consolidation_scope")
        if raw is None and metadata.get("consolidated") is not None:
            raw = "consolidated" if metadata.get("consolidated") else "separate"
        scope = _fold(raw)
        if scope:
            scopes.append("consolidated" if scope in {"consolidated", "hop nhat"} else "separate" if scope in {"separate", "standalone", "rieng le"} else scope)
    if not scopes:
        return "unknown"
    return "exact" if all(scope == requested for scope in scopes) else "mismatch"


def _operation_satisfied(
    obligation: AnswerObligation,
    answer: Answer,
    metric_matches: dict[str, tuple[int, ...]],
    matched_indexes: set[int],
) -> bool:
    operation = obligation.operation
    if operation in {"lookup", "multi_lookup"}:
        return True
    if operation == "source_arbitration":
        return len(answer.evidence) >= 2 and any(
            term in _fold(answer.text) for term in ("uu tien", "ly do", "vi")
        )
    if operation == "period_comparison":
        periods = set(_claim_periods(answer))
        return len(periods) >= 2 or any(_is_derived(claim) for claim in answer.claims)
    if operation == "comparison":
        matched_metrics = sum(bool(matches) for matches in metric_matches.values())
        return matched_metrics >= 2 or len(matched_indexes) >= 2
    if operation in {"set_intersection", "set_difference"}:
        required = set(obligation.required_concepts)
        observed = {
            str(claim.get("concept_id") or "")
            for claim in answer.claims
            if claim.get("concept_id")
        }
        return required.issubset(observed) and any(
            _is_derived(claim) or str(claim.get("operation") or "") == operation
            for claim in answer.claims
        )
    if operation in {"difference", "percentage_change", "ratio"}:
        return any(
            str(claim.get("operation") or "") == operation
            and _is_derived(claim)
            and isinstance(claim.get("operands"), (list, tuple, dict))
            and len(claim["operands"]) >= 2
            for claim in answer.claims
        )
    if operation in {"aggregation", "sum"}:
        return any(_is_derived(claim) for claim in answer.claims) or any(
            str(evidence.metadata.get("operation") or "") == "aggregation"
            for evidence in answer.evidence
        )
    if operation == "ranking":
        return len(matched_indexes) >= 2 and any(
            term in _fold(answer.text) for term in ("lon nhat", "cao nhat", "thap nhat", "xep hang")
        )
    if operation in {"breakdown", "list"}:
        if operation == "breakdown" and not _completeness_satisfied(answer):
            # Two observations (e.g. the same expense in two years) are not
            # proof of a complete decomposition. Require declared components
            # or an upstream completeness receipt.
            represented_facets = {
                facet.facet_id for facet in obligation.facets
                if any(any(_contains_phrase(subject, alias) for subject in _claim_subjects(claim) for alias in facet.aliases)
                       for claim in answer.claims)
            }
            if len(represented_facets) < 2:
                return False
        if operation == "list" and answer.routing_metadata.get("complete") is True and matched_indexes:
            return True
        if len(matched_indexes) >= 2:
            return True
        quote = "\n".join(str(claim.get("quote") or "") for claim in answer.claims)
        structured_rows = sum(
            bool(line.strip()) and "---" not in line
            for line in quote.splitlines()
            if "|" in line or re.match(r"\s*(?:[-*]|\d+[.)])\s+", line)
        )
        return structured_rows >= 2
    return False


def _completeness_satisfied(answer: Answer) -> bool:
    if answer.routing_metadata.get("closed") is True:
        return True
    if answer.routing_metadata.get("complete") is True:
        return True
    return any(
        claim.get("complete") is True or claim.get("completeness_verified") is True
        for claim in answer.claims
    )


def _is_derived(claim: dict) -> bool:
    operands = claim.get("operands")
    return bool(
        claim.get("formula")
        and isinstance(operands, (dict, list, tuple))
        and len(operands) >= 2
    ) or str(claim.get("claim_type") or "") in {"derived", "calculated"}


_REASON_TEXT = {
    "metric_mismatch": "bằng chứng không khớp chỉ tiêu được hỏi",
    "facet_mismatch": "bằng chứng không khớp thành phần nghiệp vụ được hỏi",
    "concept_mismatch": "bằng chứng không khớp loại quan hệ hoặc thực thể nghiệp vụ được hỏi",
    "missing_metrics": "còn thiếu một hoặc nhiều chỉ tiêu bắt buộc",
    "missing_facets": "còn thiếu một hoặc nhiều thành phần bắt buộc",
    "missing_concepts": "còn thiếu một hoặc nhiều tập dữ liệu quan hệ bắt buộc",
    "metric_hierarchy_mismatch": "ô được chọn là dòng con, không phải đúng dòng tổng được hỏi",
    "unit_mismatch": "đơn vị không phù hợp với loại chỉ tiêu",
    "period_mismatch": "kỳ của bằng chứng không khớp kỳ người dùng yêu cầu",
    "period_not_exact": "chưa có đúng kỳ người dùng yêu cầu",
    "scope_mismatch": "phạm vi hợp nhất/riêng lẻ không khớp",
    "scope_unverified": "chưa xác minh được phạm vi hợp nhất/riêng lẻ",
    "operation_incomplete": "chưa thực hiện đủ phép tính, so sánh hoặc tổng hợp",
    "completeness_unverified": "chưa chứng minh được danh sách là đầy đủ",
    "source_arbitration_incomplete": "chưa có đủ nguồn và lý do để lựa chọn nguồn ưu tiên",
}


def _requirement_gap_text(reasons: Iterable[str]) -> str:
    messages = {
        "unsupported_concept": "Hệ thống chưa hỗ trợ đầy đủ loại phân tích được hỏi; chưa thể dùng một chỉ tiêu đơn lẻ để thay cho kết luận đó.",
        "causal_analysis_unsupported": "Chưa có phép phân tích nguyên nhân được kiểm chứng cho yêu cầu này; các số liệu riêng lẻ chưa đủ để xác định yếu tố đóng góp chính.",
        "relationship_path_unsupported": "Hệ thống chưa hỗ trợ kiểm chứng toàn bộ chuỗi quan hệ được hỏi; bảng bên liên quan riêng lẻ chưa đủ để dựng chuỗi này.",
        "latest_period_unverified": "Chưa xác minh được kỳ công bố mới nhất cho phần yêu cầu hiện tại; không thể dùng năm được nhắc trong câu để thay thế.",
        "margin_fair_value_measure_unsupported": "Chỉ tiêu cho vay ký quỹ hiện được kiểm chứng theo giá trị ghi sổ. Chưa hỗ trợ kiểm chứng riêng giá trị hợp lý cho yêu cầu này, nên chưa thể dùng số ghi sổ để trả lời hoặc tính chênh lệch giữa hai giá trị.",
        "entity_requirement_unassigned": "Chưa xử lý đủ các doanh nghiệp được yêu cầu; cần giữ nguyên phạm vi trước khi đưa ra kết luận.",
        "financial_requirement_unresolved": "Chưa xác định được chỉ tiêu hoặc phép xử lý phù hợp với yêu cầu; chưa thể kết luận rằng nguồn không có dữ liệu.",
    }
    return "\n".join(dict.fromkeys(messages.get(reason,
        "Chưa thống nhất được các ràng buộc của yêu cầu để thực hiện và kiểm chứng kết quả.") for reason in reasons))


def _reason_text(reasons: Iterable[str]) -> str:
    return ", ".join(_REASON_TEXT.get(reason, reason) for reason in dict.fromkeys(reasons))
