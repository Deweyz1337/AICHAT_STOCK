"""P0 obligation-level validation for published chat answers.

Evidence verification proves that a value exists in an admitted source.  It
does not prove that the value satisfies the user's question.  This module is a
second, fail-closed boundary shared by R1 and R2: it compiles the question into
business obligations and prevents an incomplete or semantically incompatible
claim from being labelled ``full``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import date
from typing import Iterable, Literal

from ai_chat.application.qualitative_documents import resolve_intent
from ai_chat.application.report_periods import resolve_qualitative_report_period
from ai_chat.domain.contracts import Answer, EvidenceReceipt, TurnRequest
from ai_chat.domain.intent import narrow_metric_obligations, resolve_temporal_intent
from clawdata.financial_facts import (
    METRICS,
    metric_descendant_keys,
    resolve_metric_keys,
)


_VALIDATION_VERSION = "answer-obligation-validator/v2"
_VALIDATABLE_STATES = {"full", "conditional", "partial"}


def _fold(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


@dataclass(frozen=True)
class RequiredFacet:
    facet_id: str
    aliases: tuple[str, ...]
    expected_unit: str | None = None


@dataclass(frozen=True)
class AnswerObligation:
    metric_keys: tuple[str, ...] = ()
    facets: tuple[RequiredFacet, ...] = ()
    required_concepts: tuple[str, ...] = ()
    operation: Literal[
        "lookup",
        "multi_lookup",
        "comparison",
        "period_comparison",
        "aggregation",
        "ranking",
        "breakdown",
        "list",
        "set_intersection",
        "set_difference",
        "source_arbitration",
    ] = "lookup"
    requested_period: date | None = None
    requested_period_from: date | None = None
    requested_period_to: date | None = None
    requested_scope: Literal["consolidated", "separate"] | None = None
    qualitative_concept: str | None = None
    completeness_required: bool = False

    @property
    def applicable(self) -> bool:
        return bool(
            self.metric_keys
            or self.facets
            or self.required_concepts
            or self.qualitative_concept
            or self.completeness_required
            or self.operation == "source_arbitration"
        )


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
    requested_scope = (
        "consolidated"
        if "hop nhat" in folded or "consolidated" in folded
        else "separate"
        if any(term in folded for term in ("rieng le", "bao cao rieng", "standalone", "separate"))
        else None
    )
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


def validate_answer_obligations(request: TurnRequest, answer: Answer) -> Answer:
    """Downgrade a publishable answer that does not satisfy its obligations.

    This function never upgrades an answer.  Source verification remains the
    responsibility of ``bind_verified_claims``; this validator decides only
    whether the verified claims are relevant and complete enough for ``full``.
    """
    previous = answer.routing_metadata.get("semantic_validation")
    if isinstance(previous, dict) and previous.get("version") == _VALIDATION_VERSION:
        return answer
    if answer.state not in _VALIDATABLE_STATES or not answer.claims:
        return answer
    if any(claim.get("output_type") == "education" for claim in answer.claims):
        non_education = tuple(
            claim for claim in answer.claims if claim.get("output_type") != "education"
        )
        if not non_education:
            return answer

    obligation = compile_answer_obligation(request)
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
            unit = answer.claims[index].get("unit")
            if expected and unit and not _unit_compatible(str(unit), expected):
                failures.append(metric)
    facets = {facet.facet_id: facet for facet in obligation.facets}
    for facet_id, indexes in facet_matches.items():
        expected = facets[facet_id].expected_unit
        for index in indexes:
            unit = answer.claims[index].get("unit")
            if expected and unit and not _unit_compatible(str(unit), expected):
                failures.append(facet_id)
    return tuple(dict.fromkeys(failures))


def _unit_compatible(actual: str, expected: str) -> bool:
    actual_folded, expected_folded = _fold(actual), _fold(expected)
    if expected_folded == "vnd":
        return any(token in actual_folded for token in ("vnd", "dong")) and "share" not in actual_folded
    if expected_folded == "vnd share":
        return any(token in actual_folded for token in ("share", "co phieu")) and any(
            token in actual_folded for token in ("vnd", "dong")
        )
    if expected_folded == "shares":
        return any(token in actual_folded for token in ("share", "co phieu"))
    if expected_folded == "days":
        return any(token in actual_folded for token in ("day", "ngay"))
    return actual_folded == expected_folded


def _claim_periods(answer: Answer) -> tuple[date, ...]:
    values: list[date] = []
    for claim in answer.claims:
        parsed = _parse_claim_period(claim)
        if parsed:
            values.append(parsed)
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
) -> str:
    if requested is None and (requested_from is None or requested_to is None):
        return "not_requested"
    periods = _claim_periods(answer)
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
    if operation == "aggregation":
        return any(_is_derived(claim) for claim in answer.claims) or any(
            str(evidence.metadata.get("operation") or "") == "aggregation"
            for evidence in answer.evidence
        )
    if operation == "ranking":
        return len(matched_indexes) >= 2 and any(
            term in _fold(answer.text) for term in ("lon nhat", "cao nhat", "thap nhat", "xep hang")
        )
    if operation in {"breakdown", "list"}:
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
    return True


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
    "period_mismatch": "kỳ của bằng chứng nằm sau kỳ người dùng yêu cầu",
    "period_not_exact": "chưa có đúng kỳ người dùng yêu cầu",
    "scope_mismatch": "phạm vi hợp nhất/riêng lẻ không khớp",
    "scope_unverified": "chưa xác minh được phạm vi hợp nhất/riêng lẻ",
    "operation_incomplete": "chưa thực hiện đủ phép tính, so sánh hoặc tổng hợp",
    "completeness_unverified": "chưa chứng minh được danh sách là đầy đủ",
    "source_arbitration_incomplete": "chưa có đủ nguồn và lý do để lựa chọn nguồn ưu tiên",
}


def _reason_text(reasons: Iterable[str]) -> str:
    return ", ".join(_REASON_TEXT.get(reason, reason) for reason in dict.fromkeys(reasons))
