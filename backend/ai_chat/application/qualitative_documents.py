from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from ai_chat.application.evidence_operations import (
    NumericOperand,
    OperationStatus,
    SetOperand,
    execute_numeric_operation,
    execute_set_intersection,
)
from ai_chat.application.report_periods import resolve_qualitative_report_period
from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, ProbeResult
from ai_chat.application.financial_document_discovery import (
    FinancialDocumentObservation,
    FinancialDocumentTopic,
    classify_financial_document_request,
    classify_financial_document_topics,
    extract_financial_document_observation,
    extract_financial_document_relation_observation,
    extract_relation_industry_evidence,
    is_financial_document_request,
    relation_lender_aliases,
    relation_lender_canonical_name,
    relation_lender_key,
    topic_search_aliases,
    topic_spec,
)
from ai_chat.application.relationship_roles import (
    is_role_lookup_query,
    resolve_relationship_role,
)
from ai_knowledge.application.ports import RetrievalFilter


def fold(value: str) -> str:
    value = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        c for c in unicodedata.normalize("NFD", value).casefold()
        if unicodedata.category(c) != "Mn"
    )


_RELATION_REAL_ESTATE_TERMS = (
    "bat dong san",
    "bds",
    "real estate",
    "property developer",
)

# Cross-issuer borrower discovery can return several distinct reporting
# issuers in one bounded hybrid pass.  Keep a small presentation budget so a
# lower-scored but source-distinct observation is not hidden by the old
# six-item cap, while retaining an explicit truncation signal and the normal
# incomplete-list caveat.
_BORROWER_OBSERVATION_BUDGET = 12
_RELATION_CROSS_QUERY_BUDGET = 60
_RELATION_SAME_ISSUER_BUDGET = 20


def _relation_requests_real_estate(text: str) -> bool:
    folded = fold(text)
    return any(term in folded for term in _RELATION_REAL_ESTATE_TERMS)


def _relation_fact_has_real_estate_evidence(fact: dict[str, Any]) -> bool:
    """Keep only facts with an explicit requested industry qualification."""

    industry = fold(str(fact.get("industry") or fact.get("industry_label") or ""))
    return "real_estate" in industry or any(
        term in industry for term in _RELATION_REAL_ESTATE_TERMS
    )


@dataclass(frozen=True)
class QualitativeIntent:
    concept_id: str
    aliases: tuple[str, ...]
    headings: tuple[str, ...]
    exclusions: tuple[str, ...] = ()
    document_aliases: tuple[str, ...] = ()


EXPLANATION_CONCEPT_ID = "issuer_performance_explanation"
EXPLANATION_CLAIM_TYPE = "company_published_explanation"

# The explanation adapter deliberately accepts only the two statement metrics
# for which the current corpus has an issuer-written performance narrative.
# Generic ``doanh thu``/``profit`` wording is left unresolved so an incidental
# line cannot be promoted into a claim about a different measure.
_EXPLANATION_REVENUE_TERMS = (
    "doanh thu thuần",
    "doanh thu thuần hợp nhất",
    "net revenue",
)
_EXPLANATION_REVENUE_EVIDENCE_TERMS = (
    "doanh thu thuần",
    "doanh thu hợp nhất",
    "net revenue",
)
_EXPLANATION_PROFIT_TERMS = (
    "lợi nhuận sau thuế",
    "lợi nhuận sau thuế tndn",
    "lợi nhuận hợp nhất sau thuế",
    "lnst",
    "net income after tax",
    "profit after tax",
    "net profit",
)
_EXPLANATION_CAUSE_TERMS = (
    "nguyên nhân",
    "chủ yếu do",
    "tăng mạnh do",
    "giảm do",
    "phản ánh",
    "do",
    "because",
    "due to",
    "reflects",
    "resulting from",
)
_EXPLANATION_REQUEST_TERMS = (
    "giải trình",
    "nguyên nhân",
    "vì sao",
    "why",
    "explain",
    "explanation",
    "reason",
    "driver",
)
_EXPLANATION_ADJUSTED_SOURCE_TERMS = (
    "thay đổi phương pháp hợp nhất",
    "thay đổi phương pháp kế toán",
    "điều chỉnh lại số liệu cùng kỳ",
    "theo cùng một phương pháp kế toán",
    "adjusted comparative",
    "restated comparative",
    "consolidation method",
)
_EXPLANATION_ADJUSTED_REQUEST_TERMS = (
    "điều chỉnh",
    "điều chỉnh lại",
    "trình bày lại",
    "restated",
    "adjusted",
    "cùng một phương pháp",
    "same accounting method",
)


# This is deliberately a closed registry.  It prevents an arbitrary question
# (especially live-price/recommendation questions) from being sent to BCTC.
QUALITATIVE_INTENTS: tuple[QualitativeIntent, ...] = (
    QualitativeIntent("board_of_directors", ("hội đồng quản trị", "hoi dong quan tri", "hđqt", "hdqt", "board of directors"), ("hoi dong quan tri",)),
    QualitativeIntent("executive_management", ("ban tổng giám đốc", "ban tong giam doc", "ban điều hành", "ban dieu hanh", "tổng giám đốc", "tong giam doc", "executive management"), ("ban tong giam doc", "ban dieu hanh"), ("hoi dong quan tri",)),
    QualitativeIntent("supervisory_board", ("ban kiểm soát", "ban kiem soat", "bks", "supervisory board"), ("ban kiem soat",), ("hoi dong quan tri",)),
    QualitativeIntent("legal_representative", ("người đại diện theo pháp luật", "nguoi dai dien theo phap luat", "người đại diện pháp luật", "nguoi dai dien phap luat", "legal representative"), ("nguoi dai dien",)),
    QualitativeIntent("auditor", ("đơn vị kiểm toán", "don vi kiem toan", "công ty kiểm toán", "cong ty kiem toan", "kiểm toán viên", "kiem toan vien", "auditor"), ("kiem toan",), document_aliases=("đơn vị kiểm toán", "don vi kiem toan", "công ty kiểm toán", "cong ty kiem toan", "kiểm toán viên", "kiem toan vien")),
    QualitativeIntent("audit_opinion", ("ý kiến của kiểm toán viên", "y kien cua kiem toan vien", "ý kiến kiểm toán", "y kien kiem toan", "audit opinion"), ("y kien kiem toan", "y kien cua kiem toan vien")),
    QualitativeIntent("subsidiaries", ("công ty con", "cong ty con", "subsidiaries", "subsidiary"), ("cong ty con",), document_aliases=("công ty con sở hữu trực tiếp", "cong ty con so huu truc tiep", "công ty con sở hữu gián tiếp", "cong ty con so huu gian tiep", "có các công ty con sau", "co cac cong ty con sau", "danh sách công ty con", "danh sach cong ty con", "subsidiaries owned directly", "list of subsidiaries")),
    QualitativeIntent("associates", ("công ty liên kết", "cong ty lien ket", "associates", "associated companies"), ("cong ty lien ket",), document_aliases=("công ty liên kết sở hữu trực tiếp", "cong ty lien ket so huu truc tiep", "công ty liên kết sở hữu gián tiếp", "cong ty lien ket so huu gian tiep", "đầu tư vào các công ty liên kết", "dau tu vao cac cong ty lien ket", "có các công ty liên kết sau", "co cac cong ty lien ket sau", "danh sách công ty liên kết", "danh sach cong ty lien ket", "list of associates")),
    QualitativeIntent("ownership_shareholders", ("cổ đông", "co dong", "cơ cấu cổ đông", "co cau co dong", "ownership", "shareholders"), ("co dong",), document_aliases=("cơ cấu cổ đông", "co cau co dong", "cổ đông lớn", "co dong lon", "danh sách cổ đông", "danh sach co dong", "tỷ lệ sở hữu", "ty le so huu", "shareholder structure", "major shareholders")),
    QualitativeIntent("registered_office", ("địa chỉ", "dia chi", "trụ sở", "tru so", "registered office", "head office"), ("dia chi",), document_aliases=("trụ sở chính", "tru so chinh", "địa chỉ trụ sở", "dia chi tru so", "địa chỉ đăng ký", "dia chi dang ky", "địa chỉ công ty", "dia chi cong ty")),
    QualitativeIntent("operating_licence", ("giấy phép", "giay phep", "giấy phép hoạt động", "giay phep hoat dong", "licence", "license"), ("giay phep",), document_aliases=("giấy phép hoạt động", "giay phep hoat dong", "giấy phép kinh doanh", "giay phep kinh doanh")),
    QualitativeIntent("company_information", ("thông tin chung", "thong tin chung", "company information"), ("thong tin chung",)),
    QualitativeIntent("accounting_policy", ("chính sách kế toán", "chinh sach ke toan", "phương pháp kế toán", "phuong phap ke toan", "accounting policy"), ("chinh sach ke toan",)),
    QualitativeIntent("related_parties", ("bên liên quan", "ben lien quan", "giao dịch với bên liên quan", "giao dich voi ben lien quan", "related parties"), ("ben lien quan",)),
    QualitativeIntent(
        EXPLANATION_CONCEPT_ID,
        (
            "giải trình tăng giảm doanh thu - lợi nhuận",
            "giải trình tăng giảm doanh thu lợi nhuận",
            "giải trình biến động kết quả kinh doanh",
            "giải trình kết quả kinh doanh",
            "giải trình nguyên nhân",
            "issuer performance explanation",
            "company-published explanation",
        ),
        (
            "giải trình tăng giảm doanh thu - lợi nhuận",
            "giải trình biến động kết quả kinh doanh",
            "giải trình nguyên nhân",
        ),
        document_aliases=(
            "giải trình tăng giảm doanh thu - lợi nhuận",
            "giải trình tăng giảm doanh thu lợi nhuận",
            "giải trình biến động kết quả kinh doanh",
            "giải trình kết quả kinh doanh",
            "giải trình nguyên nhân",
            "issuer performance explanation",
            "company-published explanation",
        ),
    ),
)


def _contains_folded_term(value: str, term: str) -> bool:
    pattern = re.escape(fold(term)).replace(r"\ ", r"\s+")
    return bool(re.search(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", value))


def _has_folded_term(value: str, terms: tuple[str, ...]) -> bool:
    return any(_contains_folded_term(value, term) for term in terms)


def resolve_explanation_metric(text: str) -> str | None:
    """Resolve one explicit statement metric for an issuer explanation.

    The helper is intentionally public for normalization and validation.  It
    returns ``None`` for generic or multi-metric wording; callers must not
    choose a metric merely because a source paragraph happens to mention it.
    """

    value = fold(text)
    metrics: list[str] = []
    if _has_folded_term(value, _EXPLANATION_REVENUE_TERMS):
        metrics.append("net_revenue")
    if _has_folded_term(value, _EXPLANATION_PROFIT_TERMS):
        metrics.append("net_income_after_tax")
    return metrics[0] if len(metrics) == 1 else None


def _explanation_metric_in_quote(quote: str, preferred: str | None = None) -> str | None:
    value = fold(quote)
    available: list[str] = []
    if _has_folded_term(value, _EXPLANATION_REVENUE_EVIDENCE_TERMS):
        available.append("net_revenue")
    if _has_folded_term(value, _EXPLANATION_PROFIT_TERMS):
        available.append("net_income_after_tax")
    if preferred and preferred in available:
        return preferred
    return available[0] if len(available) == 1 else None


def _explanation_has_cause(quote: str) -> bool:
    return _has_folded_term(fold(quote), _EXPLANATION_CAUSE_TERMS)


def _explanation_metric_cause_supported(quote: str, metric: str) -> bool:
    """Require a cause tied to the requested metric, not an adjacent row."""

    value = fold(quote)
    if not _explanation_has_cause(value):
        return False
    if metric == "net_revenue":
        target_terms = _EXPLANATION_REVENUE_EVIDENCE_TERMS
        other_terms = _EXPLANATION_PROFIT_TERMS
    else:
        target_terms = _EXPLANATION_PROFIT_TERMS
        other_terms = _EXPLANATION_REVENUE_EVIDENCE_TERMS
    shared_cause = False
    shared_markers = ("nguyên nhân", "phản ánh", "reflects", "resulting from")

    def _cause_lead(value_after_marker: str) -> str:
        """Keep only the clause immediately introduced by a cause marker."""

        return re.split(r"[.!?;]", value_after_marker, maxsplit=1)[0]

    def _shared_cause_sentence_supported() -> bool:
        """Accept one cause only when it follows both metrics in one sentence.

        A generic marker such as ``nguyên nhân`` is not enough on its own:
        ``Doanh thu ... . Nguyên nhân lợi nhuận ...`` must not answer a
        revenue question.  The source may still use one shared attribution
        after two metrics, as the HDC disclosure does, so require both metric
        mentions before the marker and no metric-specific lead after it.
        """

        all_metric_terms = (*target_terms, *other_terms)
        sentence_breaks = ".!?"
        shared_connectors = ("và", "and", "cùng", "đồng thời", "both")
        for shared in shared_markers:
            marker = fold(shared)
            search_from = 0
            while True:
                marker_start = value.find(marker, search_from)
                if marker_start < 0:
                    break
                sentence_start = max(
                    (value.rfind(boundary, 0, marker_start) for boundary in sentence_breaks),
                    default=-1,
                ) + 1
                before = value[sentence_start:marker_start]
                after_raw = value[marker_start + len(marker): marker_start + len(marker) + 180]
                after = _cause_lead(after_raw)
                if (
                    _has_folded_term(before, target_terms)
                    and _has_folded_term(before, other_terms)
                    and (
                        re.match(r"\s*:", after_raw) is not None
                        or _has_folded_term(before, shared_connectors)
                    )
                    and not _has_folded_term(after, all_metric_terms)
                ):
                    return True
                search_from = marker_start + max(len(marker), 1)
        return False

    shared_cause = _shared_cause_sentence_supported()
    cause_terms = (
        "do",
        "because",
        "due to",
        "phản ánh",
        "reflects",
        "resulting from",
    )
    for target in target_terms:
        start = value.find(fold(target))
        while start >= 0:
            tail = value[start : start + 180]
            for cause in cause_terms:
                marker = fold(cause)
                # Do not treat the ``do`` in ``doanh`` as a cause and do not
                # cross a second metric when deciding which row the cause
                # belongs to.
                if cause == "do":
                    match = re.search(r"(?<![a-z0-9])do(?![a-z0-9])", tail)
                    if match is None:
                        continue
                    cause_start = match.start()
                else:
                    cause_start = tail.find(marker)
                if cause_start < 0:
                    continue
                segment = tail[:cause_start]
                if _has_folded_term(segment, other_terms):
                    continue
                # A generic marker can introduce a second metric's cause
                # (``nguyên nhân lợi nhuận ...``).  Do not let that marker
                # discharge the requested metric merely because it is nearby.
                if _has_folded_term(_cause_lead(tail[cause_start:]), other_terms):
                    continue
                return True
            next_start = value.find(fold(target), start + 1)
            if next_start < 0:
                break
            start = next_start
    # A sentence-level explanation can intentionally place the cause after
    # two metrics (as HDC does). Keep it only when the language explicitly
    # makes that shared attribution clear.
    return shared_cause


def _explanation_quote(content: str, metric: str) -> str | None:
    """Return one literal narrative line with the requested metric and cause."""

    revenue = metric == "net_revenue"
    for line in str(content or "").splitlines():
        folded = fold(line)
        if revenue:
            # ``doanh thu từ chuyển nhượng`` in a profit explanation is not a
            # net-revenue statement.  A consolidated revenue phrase is valid.
            metric_present = _has_folded_term(folded, _EXPLANATION_REVENUE_EVIDENCE_TERMS)
            metric_present = metric_present and not (
                "doanh thu tu" in folded
                and not _has_folded_term(folded, _EXPLANATION_REVENUE_TERMS)
            )
        else:
            metric_present = _has_folded_term(folded, _EXPLANATION_PROFIT_TERMS)
        if metric_present and _explanation_metric_cause_supported(line, metric):
            return line
    return None


def _explanation_scope(chunk: Any) -> str | None:
    value = getattr(chunk, "consolidated", None)
    if value is True:
        return "consolidated"
    if value is False:
        return "separate"
    return None


def _explanation_basis(text: str, content: str) -> str | None:
    """Return the comparable basis, or reject a source with an unrequested one."""

    source = fold(content)
    if _has_folded_term(source, _EXPLANATION_ADJUSTED_SOURCE_TERMS):
        if not _has_folded_term(fold(text), _EXPLANATION_ADJUSTED_REQUEST_TERMS):
            return None
        return "adjusted"
    return "reported"


def _explanation_source_features(
    text: str,
    chunk: Any,
    quote: str,
    *,
    requested_ticker: str | None = None,
) -> dict[str, object]:
    metric = resolve_explanation_metric(text)
    if metric is None:
        return {"supported": False, "explanation_rejection_reason": "explanation_metric_unresolved"}
    source_metric = _explanation_metric_in_quote(quote, preferred=metric)
    if source_metric != metric:
        return {
            "supported": False,
            "explanation_metric": metric,
            "explanation_rejection_reason": "explanation_metric_mismatch",
        }
    if not _explanation_metric_cause_supported(quote, metric):
        return {
            "supported": False,
            "explanation_metric": metric,
            "explanation_rejection_reason": "explanation_cause_unverified",
        }
    chunk_ticker = str(getattr(chunk, "ticker", "") or "").upper()
    if not chunk_ticker:
        return {
            "supported": False,
            "explanation_metric": metric,
            "explanation_rejection_reason": "explanation_issuer_unverified",
        }
    if requested_ticker and chunk_ticker != str(requested_ticker).upper():
        return {
            "supported": False,
            "explanation_metric": metric,
            "explanation_rejection_reason": "explanation_issuer_mismatch",
        }
    period_end = str(getattr(chunk, "period_end", "") or "")
    if not period_end:
        return {
            "supported": False,
            "explanation_metric": metric,
            "explanation_rejection_reason": "explanation_period_unverified",
        }
    scope = _explanation_scope(chunk)
    if scope is None:
        return {
            "supported": False,
            "explanation_metric": metric,
            "explanation_rejection_reason": "explanation_scope_unverified",
        }
    basis = _explanation_basis(text, getattr(chunk, "content", ""))
    if basis is None:
        return {
            "supported": False,
            "explanation_metric": metric,
            "explanation_rejection_reason": "explanation_basis_unverified",
        }
    issuer = chunk_ticker
    return {
        "supported": True,
        "explanation_metric": metric,
        "source_metric": source_metric,
        "source_kind": "company_published",
        "claim_type": EXPLANATION_CLAIM_TYPE,
        "attribution": f"{issuer} công bố trong BCTC {'hợp nhất' if scope == 'consolidated' else 'riêng'}",
        "scope": scope,
        "period_end": period_end,
        "comparability_basis": basis,
    }


def resolve_intent(text: str) -> QualitativeIntent | None:
    value = fold(text)
    candidates = [
        (len(fold(alias)), intent)
        for intent in QUALITATIVE_INTENTS
        for alias in intent.aliases
        if fold(alias) in value
    ]
    if candidates:
        return max(candidates, key=lambda item: item[0])[1]
    role = resolve_relationship_role(value)
    if role is None or not is_role_lookup_query(value):
        return None
    concept_by_predicate = {
        "HAS_BOARD_MEMBER": "board_of_directors",
        "HAS_EXECUTIVE": "executive_management",
    }
    concepts = {
        concept_by_predicate[predicate]
        for predicate in role.predicates
        if predicate in concept_by_predicate
    }
    if len(concepts) != 1:
        return None
    concept_id = concepts.pop()
    return next(
        (intent for intent in QUALITATIVE_INTENTS if intent.concept_id == concept_id),
        None,
    )


def _role_filtered_quote(text: str, quote: str) -> str:
    """Narrow a role lookup to its evidence-bearing row when possible.

    Returning a literal substring preserves the document offset/evidence
    contract. If the source layout separates names and roles across lines, the
    adapter keeps the verified block instead of manufacturing a joined quote.
    """

    role = resolve_relationship_role(text)
    if role is None or not is_role_lookup_query(text):
        return quote
    matches = [line.strip() for line in quote.splitlines() if role.matches_evidence(line)]
    if len(matches) != 1:
        return quote
    return matches[0]


_IDENTITY_CONFLICT_PREDICATES = (
    "luong",
    "thu lao",
    "remuneration",
    "compensation",
    "so huu bao nhieu co phieu",
    "shareholding amount",
    "giao dich",
    "transaction",
    "trach nhiem",
    "responsibility",
    "phat bieu",
    "tai sao",
    "why",
    "khi nao",
    "when",
    "thay doi",
    "bo nhiem",
    "mien nhiem",
    "tu chuc",
)


def is_supported_qualitative_request(
    text: str,
    *,
    concept_id: str | None = None,
) -> bool:
    financial_topic = topic_spec(concept_id) if concept_id else classify_financial_document_request(text)
    if financial_topic is not None:
        return True
    intent = (
        next(
            (item for item in QUALITATIVE_INTENTS if item.concept_id == concept_id),
            None,
        )
        if concept_id
        else resolve_intent(text)
    )
    if intent is None:
        return False
    value = fold(text)
    if intent.concept_id == EXPLANATION_CONCEPT_ID:
        return bool(
            resolve_explanation_metric(text)
            and _has_folded_term(value, _EXPLANATION_REQUEST_TERMS)
        )
    roster = {"board_of_directors", "executive_management", "supervisory_board"}
    roster_shape = ("ai", "gom", "thanh phan", "danh sach", "who", "members")
    if intent.concept_id in roster:
        if _has_any_phrase(value, _IDENTITY_CONFLICT_PREDICATES):
            return False
        return _has_any_phrase(value, roster_shape) or _is_bare_lookup(text, intent)
    if intent.concept_id in {"subsidiaries", "associates", "ownership_shareholders"}:
        if intent.concept_id == "ownership_shareholders" and any(
            term in value
            for term in (
                "co dong khong kiem soat",
                "loi ich co dong thieu so",
                "non controlling interest",
            )
        ):
            return False
        return True
    if intent.concept_id in {"accounting_policy", "related_parties", "company_information"}:
        return True
    if intent.concept_id in {"auditor", "legal_representative", "registered_office", "operating_licence"}:
        if _has_any_phrase(value, _IDENTITY_CONFLICT_PREDICATES):
            return False
        shape = ("ai", "la ai", "o dau", "where", "which", "don vi nao", "cong ty nao")
        return _has_any_phrase(value, shape) or _is_bare_lookup(text, intent)
    return _has_any_phrase(
        value,
        ("ai", "la ai", "o dau", "where", "which", "la gi", "what", "noi dung", "chinh sach", "y kien", "gồm", "gom"),
    )


def _has_any_phrase(value: str, phrases: tuple[str, ...]) -> bool:
    for phrase in phrases:
        pattern = re.escape(fold(phrase)).replace(r"\ ", r"\s+")
        if re.search(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", value):
            return True
    return False


def _is_bare_lookup(text: str, intent: QualitativeIntent) -> bool:
    without_ticker = re.sub(r"(?<!\w)[A-Z]{2,5}(?!\w)", " ", str(text or ""))
    value = fold(without_ticker)
    for alias in sorted(intent.aliases, key=lambda item: -len(fold(item))):
        value = value.replace(fold(alias), " ")
    value = re.sub(
        r"\b(?:cua|cho|ma|co phieu|cong ty|theo|bctc|bao cao|tai chinh|"
        r"hop nhat|rieng le|nam|quy)\b",
        " ",
        value,
    )
    value = re.sub(r"\b20\d{2}\b", " ", value)
    remainder = re.sub(r"[^a-z0-9]+", " ", value).strip()
    return not remainder or bool(re.fullmatch(r"[a-z]{2,5}", remainder))


def _qualitative_evidence_matches_request(
    text: str,
    intent: QualitativeIntent,
    quote: str,
) -> bool:
    """Require the excerpt to contain the role/subtype actually requested."""
    requested = fold(text)
    evidence = fold(quote)
    if intent.concept_id == EXPLANATION_CONCEPT_ID:
        metric = resolve_explanation_metric(text)
        return bool(
            metric
            and _explanation_metric_in_quote(quote, preferred=metric) == metric
            and _explanation_has_cause(quote)
        )
    board_requested = any(
        term in requested
        for term in ("hoi dong quan tri", "hdqt", "board of directors")
    )
    executives_requested = any(
        term in requested
        for term in ("ban dieu hanh", "ban tong giam doc", "executive management")
    )
    if board_requested and executives_requested:
        if not (
            any(
                term in evidence
                for term in ("hoi dong quan tri", "hdqt", "board of directors")
            )
            and any(
                term in evidence
                for term in ("ban dieu hanh", "ban tong giam doc", "executive management")
            )
        ):
            return False
    if intent.concept_id == "board_of_directors" and "chu tich" in requested:
        return "chu tich" in evidence
    if intent.concept_id == "board_of_directors" and "doc lap" in requested:
        return "doc lap" in evidence or "independent" in evidence
    if intent.concept_id == "executive_management" and "tong giam doc" in requested:
        return "tong giam doc" in evidence
    if intent.concept_id != "ownership_shareholders":
        return True
    subtype_requirements = (
        (("co dong lon", "major shareholder"), ("co dong lon", "major shareholder")),
        (("nuoc ngoai", "foreign"), ("nuoc ngoai", "foreign")),
        (("nha nuoc", "state ownership"), ("nha nuoc", "state ownership")),
    )
    for request_terms, evidence_terms in subtype_requirements:
        if any(term in requested for term in request_terms) and not any(
            term in evidence for term in evidence_terms
        ):
            return False
    # Ownership percentages of subsidiaries/associates are not shareholder
    # structure evidence for the reporting company.
    if any(term in evidence for term in ("ten cong ty con", "cong ty lien ket")) and not any(
        term in evidence for term in ("co dong", "shareholder")
    ):
        return False
    return True


def _bounded_quote(content: str, intent: QualitativeIntent, preferred_aliases: tuple[str, ...] = (), fallback_aliases: tuple[str, ...] = ()) -> str | None:
    lines = content.splitlines()
    folded_lines = [fold(line) for line in lines]
    aliases = tuple(fold(alias) for alias in (fallback_aliases or intent.document_aliases or intent.aliases))
    preferred = tuple(fold(alias) for alias in preferred_aliases if fold(alias))
    def find_hits(targets):
        return [i for i, line in enumerate(folded_lines) if any(a in line for a in targets)]
    hit_candidates = find_hits(preferred) if preferred else []
    if intent.document_aliases:
        hit_candidates = [i for i in hit_candidates if _safe_document_anchor(folded_lines[i], intent)]
    if intent.concept_id == "registered_office":
        hit_candidates = [i for i in hit_candidates if _safe_office_anchor(folded_lines[i])]
    if not hit_candidates:
        hit_candidates = find_hits(aliases)
        if intent.document_aliases:
            hit_candidates = [i for i in hit_candidates if _safe_document_anchor(folded_lines[i], intent)]
        if intent.concept_id == "registered_office":
            hit_candidates = [i for i in hit_candidates if _safe_office_anchor(folded_lines[i])]
    # TOC/contents pages mention every heading but do not contain evidence.
    hit_candidates = [i for i in hit_candidates if not any(marker in folded_lines[i] for marker in ("muc luc", "noi dung", "table of contents"))]
    def anchor_score(index: int) -> tuple[int, int]:
        line = folded_lines[index]
        normalized_heading = re.sub(
            r"^[#*|\s\d.)-]+|[#*|\s-]+$",
            "",
            line,
        ).strip()
        exact_heading = any(
            normalized_heading == fold(alias)
            for alias in (*intent.aliases, *intent.headings)
        )
        following = lines[index + 1 : index + 12]
        structured_following = sum(
            bool(
                "|" in candidate
                or re.match(r"\s*(?:[-*•]|\d+[.)])\s+", candidate)
            )
            for candidate in following
        )
        return (
            (40 if exact_heading else 0)
            + (10 if lines[index].lstrip().startswith("#") else 0)
            + min(structured_following, 8),
            -index,
        )

    hit = max(hit_candidates, key=anchor_score) if hit_candidates else None
    if hit is None:
        return None
    start = hit
    # Include a preceding Markdown/numbered heading when it identifies the
    # block, but do not quote an unrelated paragraph.
    if hit and (lines[hit - 1].lstrip().startswith("#") or re.match(r"^\s*\d+(?:\.\d+)*[.)]", lines[hit - 1])):
        start = hit - 1
    # When an anchor lands on a data row, retain the genuine table header and
    # separator immediately above it. This keeps bounded evidence interpretable
    # without inventing a header in the final composer.
    if "|" in lines[hit]:
        separator = None
        cursor = hit - 1
        while cursor >= 0 and "|" in lines[cursor] and lines[cursor].strip():
            if re.match(r"^\s*\|?\s*:?-{2,}", lines[cursor]):
                separator = cursor
                break
            cursor -= 1
        if separator is not None and separator > 0:
            header = separator - 1
            header_folded = folded_lines[header]
            header_tokens = (
                "ten", "name", "company", "ownership", "so huu", "ty le",
                "gia tri", "value", "don vi", "unit", "vnd", "nam", "year",
            )
            if "|" in lines[header] and any(token in header_folded for token in header_tokens):
                start = min(start, header)
    end = min(len(lines), hit + 1)
    in_table = "|" in lines[hit]
    table_boundaries = ("ban kiem soat", "ban tong giam doc", "ban dieu hanh", "hoi dong quan tri")
    for i in range(hit + 1, len(lines)):
        folded = folded_lines[i]
        if in_table and "|" not in lines[i]:
            break
        if (lines[i].lstrip().startswith("#") or re.match(r"^\s*\d+(?:\.\d+)*[.)]", lines[i])) and i > hit + 1:
            break
        if any(ex in folded for ex in intent.exclusions) and i > hit:
            break
        if in_table and any(boundary in folded for boundary in table_boundaries):
            break
        # Annual reports use bold first-cell labels for every new group
        # (licence, board, legal representative, auditor, address, ...).
        if (
            in_table
            and re.match(r"^\s*\|\s*\*\*[^|]+\*\*\s*\|", lines[i])
            and not _safe_document_anchor(folded, intent)
        ):
            break
        if not lines[i].strip() and not in_table:
            if end > hit + 1:
                break
            continue
        # A new section can be represented as a table row in annual reports.
        end = i + 1
    quote = "\n".join(lines[start:end]).strip()
    return quote or None


def _requests_set_intersection(text: str) -> bool:
    value = fold(text)
    board = any(term in value for term in ("hoi dong quan tri", "hdqt", "board of directors"))
    executives = any(term in value for term in ("ban dieu hanh", "ban tong giam doc", "executive management"))
    return board and executives and any(
        term in value for term in ("dong thoi", "vua", "giao nhau", "both")
    )


def _requested_extreme(text: str) -> str | None:
    value = fold(text)
    if any(term in value for term in ("lon nhat", "cao nhat", "maximum", "max")):
        return "maximum"
    if any(term in value for term in ("nho nhat", "thap nhat", "minimum", "min")):
        return "minimum"
    return None


def _markdown_rows(quote: str) -> tuple[tuple[str, ...], ...]:
    rows = []
    for line in quote.splitlines():
        if "|" not in line:
            continue
        cells = tuple(
            cell.strip().strip("*").strip()
            for cell in line.strip().strip("|").split("|")
        )
        if not cells or all(not cell for cell in cells):
            continue
        if all(re.fullmatch(r"\s*:?-{3,}:?\s*", cell or "---") for cell in cells):
            continue
        rows.append(cells)
    return tuple(rows)


def _percentage(value: str) -> Decimal | None:
    surface = re.sub(r"[^0-9,.-]", "", str(value or ""))
    if not surface:
        return None
    if "," in surface:
        surface = surface.replace(".", "").replace(",", ".")
    try:
        return Decimal(surface)
    except InvalidOperation:
        return None


def _ranking_operands(
    quote: str,
    *,
    period: str,
    evidence_id: str,
) -> tuple[tuple[NumericOperand, ...], bool]:
    rows = _markdown_rows(quote)
    header_index = next(
        (
            index
            for index, row in enumerate(rows)
            if any(
                term in fold(cell)
                for cell in row
                for term in ("ty le so huu", "ownership percentage", "ownership %")
            )
        ),
        None,
    )
    if header_index is None:
        return (), False
    header = rows[header_index]
    percentage_index = next(
        index
        for index, cell in enumerate(header)
        if any(term in fold(cell) for term in ("ty le so huu", "ownership percentage", "ownership %"))
    )
    name_index = next(
        (
            index
            for index, cell in enumerate(header)
            if any(term in fold(cell) for term in ("ten", "cong ty", "company", "associate", "subsidiary"))
        ),
        0,
    )
    operands = []
    has_total = False
    for row in rows[header_index + 1 :]:
        if max(name_index, percentage_index) >= len(row):
            continue
        label = re.sub(
            r"^\s*\d+[.)]\s*",
            "",
            row[name_index],
        ).strip()
        folded_label = fold(label)
        if folded_label in {"tong", "tong cong", "total"}:
            has_total = True
            continue
        value = _percentage(row[percentage_index])
        if not label or value is None:
            continue
        operands.append(
            NumericOperand.create(
                f"row-{len(operands) + 1}",
                label,
                value,
                unit="percentage",
                period=period,
                evidence_ids=(evidence_id,),
            )
        )
    return tuple(operands), has_total


def _roster_members(quote: str, intent: QualitativeIntent) -> tuple[str, ...]:
    role_pattern = re.compile(
        r"\b(?:ong|ba|mr|mrs|ms|chu tich|pho chu tich|thanh vien|"
        r"tong giam doc|pho tong giam doc|giam doc|truong ban)\b"
    )
    members = []
    organisation_terms = ("cong ty", "company", "corporation", "tnhh", "jsc", "ltd")
    role_terms = ("chu tich", "pho chu tich", "thanh vien", "tong giam doc", "giam doc", "truong ban")
    for line in quote.splitlines():
        folded_line = fold(line)
        if not _person_bearing_roster_row(line, folded_line, role_pattern, intent):
            continue
        if "|" in line:
            cells = [
                cell.strip(" *")
                for cell in line.strip().strip("|").split("|")
            ]
        else:
            bullet = re.sub(
                r"^\s*(?:[-*•]|\d+[.)])\s+",
                "",
                line,
            )
            cells = [re.split(r"\s+(?:[-–—])\s+", bullet, maxsplit=1)[0]]
        for cell in cells:
            candidate = re.sub(
                r"^(?:ông|bà|mr\.?|mrs\.?|ms\.?)\s+",
                "",
                cell,
                flags=re.IGNORECASE,
            ).strip()
            folded_candidate = fold(candidate)
            words = re.findall(r"[^\W\d_]+", candidate, flags=re.UNICODE)
            if not 2 <= len(words) <= 7:
                continue
            if any(term in folded_candidate for term in organisation_terms):
                continue
            if any(
                fold(alias) in folded_candidate
                for alias in intent.aliases
            ):
                continue
            if any(
                term == folded_candidate or folded_candidate.startswith(term + " ")
                for term in role_terms
            ):
                continue
            if candidate not in members:
                members.append(candidate)
            break
    return tuple(members)


class ExtractiveDocumentAdapter:
    """Deterministic qualitative retrieval over eligible page chunks."""

    def __init__(self, repository: Any, *, corpus_id: str):
        self.repository = repository
        self.corpus_id = corpus_id
        # Coverage-first routing and execution share one adapter for a turn.
        # Keep a tiny request-local candidate cache so a typed probe does not
        # repeat the same hybrid scan immediately before answer composition.
        # The filter (including tenant/cutoff/scope) is part of the key; this
        # cache is never process-global and cannot cross the adapter's source
        # authorization boundary.
        self._financial_candidate_cache: dict[tuple[Any, ...], tuple[RetrievalFilter, tuple[tuple[Any, FinancialDocumentObservation], ...], bool]] = {}

    def answer(
        self,
        text: str,
        *,
        ticker: str,
        auth: AuthorizationContext,
        retrieval_filter: RetrievalFilter | None = None,
        concept_id: str | None = None,
        operation: str | None = None,
    ) -> Answer:
        topic_specification = topic_spec(concept_id) if concept_id else None
        financial_topic = (
            topic_specification.topic
            if topic_specification is not None
            else classify_financial_document_request(text)
        )
        if financial_topic is not None:
            return self._answer_financial_topic(
                text,
                topic=financial_topic,
                ticker=ticker,
                auth=auth,
                retrieval_filter=retrieval_filter,
                operation=operation,
            )
        if concept_id is None and _requests_set_intersection(text):
            return self._answer_set_intersection(
                text,
                ticker=ticker,
                auth=auth,
                retrieval_filter=retrieval_filter,
            )
        intent = next((item for item in QUALITATIVE_INTENTS if item.concept_id == concept_id), None) if concept_id else resolve_intent(text)
        if intent is None:
            return Answer("insufficient", "Chưa xác định được loại thông tin định tính cần tra cứu trong BCTC.", "document_explanation", degradation="qualitative_intent_unknown")
        if not is_supported_qualitative_request(
            text,
            concept_id=intent.concept_id,
        ):
            return Answer(
                "insufficient",
                "Loại phép hỏi này chưa được hỗ trợ bởi bộ trích xuất BCTC định tính.",
                "document_explanation",
                degradation="qualitative_operation_unsupported",
            )
        # The caller supplies a canonical period parser through this small
        # local import to avoid coupling the registry to the V2 planner.
        from ai_chat.infrastructure.knowledge import _requested_consolidation, _requested_report_type

        selection = resolve_qualitative_report_period(text)
        period = selection.exact
        period_from = selection.period_from
        period_to = selection.period_to
        filters = RetrievalFilter(
            tenant_key=auth.tenant_key, corpus_id=self.corpus_id, ticker=ticker,
            period_end=period, report_type=_requested_report_type(text),
            period_end_from=period_from, period_end_to=period_to,
            consolidated=_requested_consolidation(text), answer_eligible_only=True,
        )
        if retrieval_filter is not None:
            filters = retrieval_filter
        chunks = []
        seen = set()
        search = getattr(self.repository, "search_text", None)
        if not callable(search):
            return Answer("insufficient", "Chưa có bộ tìm kiếm tài liệu đủ điều kiện cho yêu cầu này.", "document_explanation", degradation="qualitative_search_unavailable")
        requested = fold(text)
        requested_aliases = tuple(sorted((alias for alias in intent.aliases if fold(alias) in requested), key=lambda a: -len(fold(a))))
        ordered_aliases = tuple(sorted(intent.aliases, key=lambda a: (fold(a) not in requested, -len(a))))
        for alias in ordered_aliases:
            for chunk in search(alias, filters, limit=20):
                if chunk.chunk_id not in seen:
                    seen.add(chunk.chunk_id)
                    chunks.append(chunk)
        candidates = []
        explanation_rejections: list[str] = []
        excerpt_only = {
            "subsidiaries",
            "associates",
            "ownership_shareholders",
            "accounting_policy",
            "related_parties",
            "company_information",
        }
        for chunk in chunks:
            fallback_aliases = _fallback_aliases(intent, requested_aliases)
            quote = _bounded_quote(chunk.content, intent, requested_aliases, fallback_aliases)
            if quote and not _is_toc(chunk.content, quote):
                candidate_quote = quote
                features = _extractor_features(chunk.content, quote, intent)
                if intent.concept_id == EXPLANATION_CONCEPT_ID:
                    target_metric = resolve_explanation_metric(text)
                    source_quote = (
                        # The section anchor may be followed by a markdown
                        # table and a blank line before the issuer's narrative
                        # (the HDC filing does this). Search the same admitted
                        # chunk for the literal line, then retain its exact
                        # source offset in the receipt.
                        _explanation_quote(chunk.content, target_metric)
                        if target_metric
                        else None
                    )
                    if source_quote is None:
                        # Keep the rejection typed so a revenue request cannot
                        # be discharged by an adjacent profit explanation.
                        source_metric = _explanation_metric_in_quote(quote)
                        explanation_rejections.append(
                            "explanation_metric_mismatch"
                            if source_metric and target_metric and source_metric != target_metric
                            else "explanation_cause_unverified"
                        )
                        continue
                    candidate_quote = source_quote
                    features = {
                        **features,
                        **_explanation_source_features(
                            text,
                            chunk,
                            source_quote,
                            requested_ticker=ticker,
                        ),
                    }
                    if not features.get("supported"):
                        reason = features.get("explanation_rejection_reason")
                        if reason:
                            explanation_rejections.append(str(reason))
                        continue
                offset = chunk.content.find(candidate_quote)
                if (
                    offset < 0
                    or not features["supported"]
                    or not _qualitative_evidence_matches_request(text, intent, candidate_quote)
                ):
                    continue
                state = "full"
                if intent.concept_id in excerpt_only or (
                    intent.concept_id
                    in {"board_of_directors", "executive_management", "supervisory_board"}
                    and not features["closed"]
                ):
                    state = "partial"
                candidates.append(
                    (
                        chunk,
                        candidate_quote,
                        _candidate_quality(chunk.content, candidate_quote, intent, features),
                        features,
                        state,
                    )
                )
        if period_from is not None and period_to is not None:
            candidates = [
                item
                for item in candidates
                if period_from <= date.fromisoformat(str(item[0].period_end)) <= period_to
            ]
        if not candidates:
            degradation = (
                next(iter(dict.fromkeys(explanation_rejections)), "qualitative_no_evidence")
                if intent.concept_id == EXPLANATION_CONCEPT_ID
                else "qualitative_no_evidence"
            )
            return Answer("insufficient", "Chưa tìm thấy bằng chứng phù hợp trong các BCTC đã được publish và kiểm chứng.", "document_explanation", degradation=degradation)
        if period is None:
            newest = max(str(item[0].period_end) for item in candidates)
            candidates = [item for item in candidates if str(item[0].period_end) == newest]
        candidates.sort(key=lambda item: item[2], reverse=True)
        # One best structured block keeps narrative mentions and TOC hits
        # from being mixed into a supposedly authoritative answer.
        chunk, quote, _score, features, state = candidates[0]
        extreme = _requested_extreme(text)
        if extreme and intent.concept_id in {"associates", "subsidiaries"}:
            return _compose_ranking_answer(
                intent,
                ticker,
                chunk,
                quote,
                features,
                operation=extreme,
            )
        narrowed_quote = _role_filtered_quote(text, quote)
        narrowed_features = (
            _extractor_features(chunk.content, narrowed_quote, intent)
            if narrowed_quote != quote
            else features
        )
        return _compose_extractive_answer(
            intent,
            ticker,
            chunk,
            narrowed_quote,
            narrowed_features,
            state="full" if narrowed_quote != quote else state,
        )

    def _financial_topic_filters(
        self,
        text: str,
        *,
        topic: FinancialDocumentTopic | None = None,
        ticker: str,
        auth: AuthorizationContext,
        retrieval_filter: RetrievalFilter | None,
    ) -> RetrievalFilter:
        if retrieval_filter is not None:
            # A borrower-company question names the lender, while the
            # requested companies may be reported by many issuers.  Keep the
            # canonical tenant/corpus/period/scope/cutoff constraints and
            # relax only the issuer ticker for this one bounded discovery
            # family.  Other document topics remain issuer-scoped.
            retrieval_filter = replace(retrieval_filter, answer_eligible_only=True)
            if (topic or classify_financial_document_request(text)) == FinancialDocumentTopic.BORROWER_COMPANIES:
                return replace(retrieval_filter, ticker=None)
            return retrieval_filter
        from ai_chat.infrastructure.knowledge import _requested_consolidation, _requested_report_type

        selection = resolve_qualitative_report_period(text)
        topic = topic or classify_financial_document_request(text)
        return RetrievalFilter(
            tenant_key=auth.tenant_key,
            corpus_id=self.corpus_id,
            ticker=(
                None
                if topic == FinancialDocumentTopic.BORROWER_COMPANIES
                else str(ticker or "").upper() or None
            ),
            period_end=selection.exact,
            period_end_from=selection.period_from,
            period_end_to=selection.period_to,
            report_type=_requested_report_type(text),
            consolidated=_requested_consolidation(text),
            answer_eligible_only=True,
        )

    def _relation_industry_evidence(
        self,
        chunk: Any,
        *,
        filters: RetrievalFilter,
        borrower_names: tuple[str, ...] = (),
    ) -> tuple[Any, dict[str, Any]] | None:
        """Find activity evidence in the same admitted document version.

        The lookup is deliberately small and post-filters the immutable
        version id.  Matching only ticker/date would allow a duplicate or a
        different report to lend an industry label to a relation.
        """

        search = getattr(self.repository, "search_text", None)
        if not callable(search):
            return None
        version_id = str(getattr(chunk, "document_version_id", "") or "")
        if not version_id:
            return None
        source_ticker = str(getattr(chunk, "ticker", "") or "").upper() or None
        period = self._topic_period(chunk)
        try:
            period_end = date.fromisoformat(period) if period else None
        except ValueError:
            period_end = None
        context_filters = replace(
            filters,
            ticker=source_ticker,
            period_end=period_end,
            required_text_anchors=(),
            excluded_tickers=(),
        )
        # This is a bounded same-version enrichment lookup.  The extractor
        # still validates the activity predicate in the returned chunk; one
        # folded anchor is sufficient and avoids four identical hybrid
        # vector scans for the same document version.
        # Prefer principal-activity wording so the bounded result window is
        # less likely to be filled by subsidiary or investment rows.  The
        # deterministic extractor still applies the entity-bound guard; this
        # query is only a retrieval hint.
        aliases = ("hoạt động kinh doanh chính lĩnh vực kinh doanh bất động sản",)
        seen: set[str] = set()
        for alias in aliases:
            for context_chunk in search(alias, context_filters, limit=8) or ():
                context_id = str(getattr(context_chunk, "chunk_id", "") or id(context_chunk))
                if context_id in seen:
                    continue
                seen.add(context_id)
                if str(getattr(context_chunk, "document_version_id", "") or "") != version_id:
                    continue
                evidence = extract_relation_industry_evidence(
                    str(getattr(context_chunk, "content", "") or ""),
                    entity_names=borrower_names,
                )
                if evidence is not None:
                    evidence = dict(evidence)
                    evidence.update(
                        {
                            "document_version_id": version_id,
                            "chunk_id": context_id,
                            "source_ticker": source_ticker,
                            "period_end": self._topic_period(context_chunk),
                            "source_file": getattr(context_chunk, "source_file", ""),
                            "source_uri": getattr(context_chunk, "source_uri", ""),
                            "page_start": getattr(context_chunk, "page_start", None),
                            "page_end": getattr(context_chunk, "page_end", None),
                        }
                    )
                    return context_chunk, evidence
        return None

    def _attach_relation_context(
        self,
        chunk: Any,
        observation: FinancialDocumentObservation,
        *,
        filters: RetrievalFilter,
        industry_context: tuple[Any, dict[str, Any]] | None = None,
    ) -> tuple[FinancialDocumentObservation, tuple[tuple[Any, dict[str, Any]], ...]]:
        """Attach only same-version activity evidence to relation facts."""

        context = industry_context
        if context is None:
            facts = tuple(dict(fact) for fact in observation.facts)
            for fact in facts:
                fact.setdefault("industry_evidence_status", "unverified")
            return replace(
                observation,
                facts=facts,
                supports_requested_fields=False,
                reason=observation.reason or "industry_evidence_unverified",
            ), ()
        context_chunk, evidence = context
        evidence_id = f"financial-document:borrower-industry:{getattr(context_chunk, 'chunk_id', '')}"
        evidence = {
            **evidence,
            "source_issuer": next(
                (
                    str(fact.get("source_issuer") or "").strip()
                    for fact in observation.facts
                    if str(fact.get("source_issuer") or "").strip()
                ),
                None,
            ),
            "scope": self._topic_scope(context_chunk),
        }
        matched_entity = str(evidence.get("matched_entity") or "").strip()
        facts: list[dict[str, Any]] = []
        for original in observation.facts:
            fact = dict(original)
            if matched_entity:
                borrower = fold(str(fact.get("borrower") or "").strip())
                matched = fold(matched_entity)
                # Entity-specific activity rows are attached only to the
                # exact named borrower.  A short ticker cannot stand in for
                # that legal-name proof.
                if not borrower or not matched or borrower != matched:
                    continue
            fact.update(
                {
                    "industry": "real_estate",
                    "industry_evidence_ids": [evidence_id],
                    "industry_evidence_status": "same_document_version_activity",
                    "industry_evidence": {
                        "evidence_id": evidence_id,
                        **evidence,
                    },
                }
            )
            facts.append(fact)
        return (
            replace(
                observation,
                facts=tuple(facts),
                supports_requested_fields=bool(facts),
                reason="" if facts else "industry_evidence_unverified",
            ),
            ((context_chunk, {**evidence, "evidence_id": evidence_id}),),
        )

    @staticmethod
    def _topic_period(chunk: Any) -> str:
        return str(getattr(chunk, "period_end", "") or "").strip()

    @staticmethod
    def _topic_scope(chunk: Any) -> str | None:
        consolidated = getattr(chunk, "consolidated", None)
        if consolidated is True:
            return "consolidated"
        if consolidated is False:
            return "separate"
        metadata = dict(getattr(chunk, "metadata", None) or {})
        raw = metadata.get("scope") or metadata.get("reporting_scope")
        return str(raw).strip() if raw else None

    def _financial_topic_candidates(
        self,
        text: str,
        *,
        topic: FinancialDocumentTopic,
        ticker: str,
        auth: AuthorizationContext,
        retrieval_filter: RetrievalFilter | None = None,
    ) -> tuple[RetrievalFilter, tuple[tuple[Any, FinancialDocumentObservation], ...], bool]:
        """Run one bounded lexical discovery pass and guarded extraction.

        The search is deliberately finite: a small alias registry, deduped
        chunks, and one source-shaped observation per chunk.  The method keeps
        unsupported observations so callers can explain a searched-but-
        unverified result without converting it to a corpus miss.
        """

        filters = self._financial_topic_filters(
            text,
            topic=topic,
            ticker=ticker,
            auth=auth,
            retrieval_filter=retrieval_filter,
        )
        cache_key = (
            str(text),
            topic.value if isinstance(topic, FinancialDocumentTopic) else str(topic),
            str(ticker or "").upper(),
            filters,
        )
        cached = self._financial_candidate_cache.get(cache_key)
        if cached is not None:
            return cached
        search = getattr(self.repository, "search_text", None)
        if not callable(search):
            raise LookupError("financial_discovery_search_unavailable")
        requested = fold(text)
        relation_topic = topic == FinancialDocumentTopic.BORROWER_COMPANIES
        relation_aliases = relation_lender_aliases(text, ticker) if relation_topic else ()
        # A relation request is anchored by the named lender.  Generic loan
        # aliases remain a small fallback for an explicit lender name that a
        # backend tokenizer does not index as one phrase, but no unbounded
        # bank scan is introduced.
        if relation_topic and not relation_aliases:
            # Unknown lenders are not allowed to fall back to a generic bank
            # or loan scan.  The finite alias registry is an identity guard,
            # not a hardcoded ticker success path.
            return filters, (), False
        relation_key_value = relation_lender_key(text, ticker) if relation_topic else None
        if relation_topic:
            # The bank name is a source predicate for this cross-issuer lane,
            # not merely a ranking hint.  The repository applies each safe
            # alias as a phrase before both hybrid channels rank candidates.
            # Keep all resolved aliases so reports using ``MB Bank`` or the
            # legal Vietnamese name remain eligible.
            filters = replace(
                filters,
                required_text_anchors=relation_aliases,
                excluded_tickers=((relation_key_value,) if relation_key_value else ()),
                issuer_diversity=True,
            )
        aliases = tuple(relation_aliases) if relation_topic else tuple(topic_search_aliases(topic))
        ordered_aliases = tuple(
            sorted(
                aliases,
                key=lambda alias: (fold(alias) not in requested, -len(fold(alias))),
            )
        )
        if not ordered_aliases:
            ordered_aliases = (text,)
        chunks: list[Any] = []
        seen: set[str] = set()
        searched = False
        # A relation alias set is one lender identity, not four independent
        # retrieval intents.  Use at most two source-shaped forms so a table
        # whose lender column is headed ``Bên cho vay`` is not evicted by
        # repeated bank mentions in other report pages.  Each form still
        # goes through the same hard alias predicate in both hybrid channels;
        # this is a bounded complement, not a generic bank scan.
        search_aliases = ordered_aliases
        if relation_topic:
            canonical_name = relation_lender_canonical_name(text, ticker)
            if canonical_name:
                # The lender phrase remains a hard source predicate in
                # ``required_text_anchors``.  The first form preserves the
                # proven legal-name recall; the second targets an explicit
                # lender-column heading found in borrower loan tables.  Do
                # not add an unrelated bank name or an unbounded loan scan.
                # These are the two bounded cross-issuer passes; only the
                # canonical form is reused for the issuer-scoped compatibility
                # lane below.
                search_aliases = (
                    canonical_name,
                    f"{canonical_name} Bên cho vay",
                )
            else:
                search_aliases = ordered_aliases[:1]
        search_lanes = ((filters, search_aliases),)
        if relation_topic and relation_key_value:
            # The issuer's own report is a separate compatibility lane for
            # bank-side customer tables.  It is ticker-scoped and has no
            # phrase gate because typed table chunks may omit the report
            # heading; the cross-issuer lane remains issuer-excluded.
            same_issuer_filters = replace(
                filters,
                ticker=relation_key_value,
                required_text_anchors=(),
                excluded_tickers=(),
                issuer_diversity=False,
            )
            search_lanes = (
                (filters, search_aliases),
                (same_issuer_filters, search_aliases[:1]),
            )
        for lane_index, (lane_filters, lane_aliases) in enumerate(search_lanes):
            # Keep the cross-issuer complement and the issuer-scoped
            # compatibility lane independently bounded.  A full first lane
            # must not suppress the bank-side query, and a second source form
            # must receive a fair slice of the existing 80-chunk envelope.
            lane_budget = (
                _RELATION_CROSS_QUERY_BUDGET
                if relation_topic and lane_index == 0
                else _RELATION_SAME_ISSUER_BUDGET
                if relation_topic
                else 80
            )
            lane_results: list[tuple[Any, ...]] = []
            for alias in lane_aliases:
                searched = True
                results = search(alias, lane_filters, limit=50 if relation_topic else 20)
                unique_results: list[Any] = []
                local_seen: set[str] = set()
                for chunk in results or ():
                    chunk_id = str(getattr(chunk, "chunk_id", "") or id(chunk))
                    if chunk_id in local_seen:
                        continue
                    local_seen.add(chunk_id)
                    unique_results.append(chunk)
                lane_results.append(tuple(unique_results))
            if not lane_results:
                continue
            # For the two cross-issuer forms, reserve an equal bounded slice
            # before filling remaining capacity by original result order.
            # This lets the source-heading complement contribute a table even
            # when the legal-name form returns many repeated bank-report
            # pages.  The issuer lane receives the remainder afterwards.
            per_alias_budget = max(1, lane_budget // len(lane_results))
            selected_lane: list[Any] = []
            lane_seen: set[str] = set()
            for result_rows in lane_results:
                for chunk in result_rows[:per_alias_budget]:
                    chunk_id = str(getattr(chunk, "chunk_id", "") or id(chunk))
                    if chunk_id in lane_seen:
                        continue
                    lane_seen.add(chunk_id)
                    selected_lane.append(chunk)
            if len(selected_lane) < lane_budget:
                for result_rows in lane_results:
                    for chunk in result_rows[per_alias_budget:]:
                        chunk_id = str(getattr(chunk, "chunk_id", "") or id(chunk))
                        if chunk_id in lane_seen:
                            continue
                        lane_seen.add(chunk_id)
                        selected_lane.append(chunk)
                        if len(selected_lane) >= lane_budget:
                            break
                    if len(selected_lane) >= lane_budget:
                        break
            for chunk in selected_lane:
                chunk_id = str(getattr(chunk, "chunk_id", "") or id(chunk))
                if chunk_id in seen:
                    continue
                seen.add(chunk_id)
                chunks.append(chunk)

        observations: list[tuple[Any, FinancialDocumentObservation]] = []
        industry_cache: dict[tuple[str, tuple[str, ...]], tuple[Any, dict[str, Any]] | None] = {}
        exact_period = filters.period_end.isoformat() if filters.period_end is not None else None
        for chunk in chunks:
            chunk_ticker = str(getattr(chunk, "ticker", "") or "").upper()
            if not relation_topic and ticker and chunk_ticker and chunk_ticker != str(ticker).upper():
                continue
            period = self._topic_period(chunk)
            if not period:
                continue
            if exact_period and period != exact_period:
                continue
            try:
                period_date = date.fromisoformat(period)
            except ValueError:
                continue
            if filters.period_end_from and period_date < filters.period_end_from:
                continue
            if filters.period_end_to and period_date > filters.period_end_to:
                continue
            content = str(getattr(chunk, "content", "") or "")
            if relation_topic:
                observation = extract_financial_document_relation_observation(
                    content,
                    lender_aliases=relation_aliases,
                    requested_text=text,
                    source_issuer=chunk_ticker or None,
                    source_ticker=chunk_ticker or None,
                    consolidated=getattr(chunk, "consolidated", None),
                    period_end=period,
                    lender_ticker=ticker or None,
                )
                if observation is not None and observation.facts:
                    # Generic borrower lists already satisfy their requested
                    # fields from the relation row.  Activity enrichment is
                    # required only when the user asks for real-estate
                    # borrowers; skipping it for a generic list avoids an
                    # unnecessary hybrid lookup per source version.
                    requests_real_estate = _relation_requests_real_estate(text)
                    if requests_real_estate:
                        version_id = str(getattr(chunk, "document_version_id", "") or "")
                        borrower_names = tuple(
                            dict.fromkeys(
                                str(fact.get("borrower") or "").strip()
                                for fact in observation.facts
                                if str(fact.get("borrower") or "").strip()
                            )
                        )
                        industry_cache_key = (version_id, tuple(sorted(borrower_names)))
                        if industry_cache_key not in industry_cache:
                            industry_cache[industry_cache_key] = (
                                self._relation_industry_evidence(
                                    chunk,
                                    filters=filters,
                                    borrower_names=borrower_names,
                                )
                                if len(industry_cache) < _BORROWER_OBSERVATION_BUDGET
                                else None
                            )
                        observation, _industry_context = self._attach_relation_context(
                            chunk,
                            observation,
                            filters=filters,
                            industry_context=industry_cache.get(industry_cache_key),
                        )
                # Keep the established bank-side borrower roster path when a
                # source explicitly provides named customers and a local
                # lender-to-borrower direction.  It is narrower than a
                # generic table fallback and does not inherit the new
                # cross-issuer activity lookup.
                bank_side_source = bool(
                    chunk_ticker
                    and relation_lender_key("", chunk_ticker)
                    and relation_lender_key("", chunk_ticker)
                    == relation_lender_key(text, ticker)
                )
                if bank_side_source and (observation is None or not observation.facts):
                    legacy_observation = extract_financial_document_observation(
                        content,
                        topic,
                        requested_text=text,
                    )
                    if legacy_observation is not None and legacy_observation.facts:
                        legacy_facts: list[dict[str, Any]] = []
                        for original_fact in legacy_observation.facts:
                            legacy_fact = dict(original_fact)
                            # This is the established bank-side roster shape:
                            # the issuer itself is the lender and each row is
                            # a named customer with an industry cell.
                            legacy_fact.update(
                                {
                                    "lender_ticker": ticker or chunk_ticker or None,
                                    "query_lender": ticker or chunk_ticker or None,
                                    "source_ticker": chunk_ticker or ticker or None,
                                    "source_issuer": chunk_ticker or ticker or None,
                                    "borrower_scope": "legal_entity",
                                    "exact_legal_borrower_confirmed": True,
                                    "industry_evidence_scope": "borrower_row",
                                    "document_version_id": str(getattr(chunk, "document_version_id", "") or "") or None,
                                    "chunk_id": str(getattr(chunk, "chunk_id", "") or "") or None,
                                }
                            )
                            legacy_facts.append(legacy_fact)
                        observation = replace(legacy_observation, facts=tuple(legacy_facts))
            else:
                observation = extract_financial_document_observation(
                    content,
                    topic,
                    requested_text=text,
                )
            if observation is not None:
                observations.append((chunk, observation))
        result = (filters, tuple(observations), searched)
        # One turn normally needs at most a probe and an execution.  Keep a
        # few entries for multi-obligation requests while bounding retained
        # source objects if an adapter is reused by an embedding host.
        if len(self._financial_candidate_cache) >= 8:
            self._financial_candidate_cache.pop(next(iter(self._financial_candidate_cache)))
        self._financial_candidate_cache[cache_key] = result
        return result

    @staticmethod
    def _topic_fact_text(fact: dict[str, Any]) -> str:
        def unit_label(value: object) -> str:
            raw = str(value or "").strip()
            return {
                "trieu dong": "triệu đồng",
                "nghin dong": "nghìn đồng",
                "ty dong": "tỷ đồng",
                "vnd": "VND",
                "usd": "USD",
                "eur": "EUR",
            }.get(fold(raw), raw)

        kind = str(fact.get("kind") or "")
        if kind == "industry_breakdown":
            label = str(fact.get("industry") or "").strip()
            parts: list[str] = []
            if fact.get("amount") is not None and fact.get("amount_unit"):
                parts.append(f"giá trị {fact['amount']} {unit_label(fact['amount_unit'])}")
            if fact.get("percentage") is not None and fact.get("percentage_unit") == "%":
                parts.append(f"tỷ lệ {fact['percentage']}%")
            period = fact.get("period")
            if period:
                parts.append(f"cột {period}")
            return f"{label}: {', '.join(parts)}" if parts else label
        if kind in {"borrower", "borrower_company"}:
            details: list[str] = []
            industry = str(fact.get("industry") or "").strip()
            if industry:
                details.append(f"ngành {industry}")
            if kind == "borrower_company" and fact.get("borrower_scope") == "consolidated_group_reference":
                details.append("tham chiếu nhóm hợp nhất; chưa xác định pháp nhân vay")
            relationship = str(fact.get("relationship") or "").strip()
            relationship_label = {
                "lender_to_borrower": "ngân hàng cho doanh nghiệp vay",
                "borrower_to_lender": "doanh nghiệp vay ngân hàng",
            }.get(relationship)
            if relationship_label:
                details.append(relationship_label)
            if fact.get("amount") is not None and fact.get("amount_unit"):
                details.append(f"{fact['amount']} {unit_label(fact['amount_unit'])}")
            if fact.get("period_end"):
                details.append(f"kỳ {fact['period_end']}")
            return (
                f"{fact.get('borrower')} ({'; '.join(details)})"
                if details
                else str(fact.get("borrower") or "")
            )
        if kind == "lender_debt":
            display_value = fact.get("amount")
            raw_value = str(fact.get("amount_raw") or "").strip()
            unit = fold(str(fact.get("amount_unit") or ""))
            # Keep source decimals/literal grouping intact.  Aggregated VND
            # rows and narrative integers may be ungrouped, so format only
            # an unambiguous integer amount for readable presentation.
            if not raw_value and display_value is not None and unit in {"vnd", "dong"}:
                raw_value = str(display_value).strip()
            if raw_value.isdigit() and len(raw_value) > 3 and unit in {"vnd", "dong"}:
                digits = raw_value
                groups: list[str] = []
                while digits:
                    groups.insert(0, digits[-3:])
                    digits = digits[:-3]
                raw_value = ".".join(groups)
            amount = (
                f"{raw_value or fact.get('amount')} {fact.get('amount_unit')}"
                if fact.get("amount") is not None and fact.get("amount_unit")
                else "giá trị chưa có đơn vị nguồn"
            )
            if fact.get("amount") is not None and fact.get("amount_unit"):
                amount = f"{raw_value or fact.get('amount')} {unit_label(fact.get('amount_unit'))}"
            return f"{fact.get('lender')}: {amount}"
        if kind == "collateral":
            amount = (
                f"; {fact.get('amount')} {unit_label(fact.get('amount_unit'))}"
                if fact.get("amount") is not None and fact.get("amount_unit")
                else ""
            )
            return f"{fact.get('asset_or_project')}{amount}"
        return str(fact.get("label") or fact)

    @staticmethod
    def _topic_numeric(fact: dict[str, Any]) -> Decimal | None:
        raw = fact.get("amount")
        if raw is None or not fact.get("amount_unit"):
            return None
        try:
            return Decimal(str(raw))
        except (InvalidOperation, ValueError):
            return None

    @staticmethod
    def _lender_group_key(value: object) -> str:
        """Normalize only obvious branch suffixes for lender aggregation."""

        folded = fold(str(value or "")).strip()
        folded = re.sub(r"\s*\([^)]*\)\s*$", "", folded)
        folded = re.sub(r"\b(?:chi nhanh|branch|filiale|cn)\b.*$", "", folded).strip(" -")
        return folded

    @staticmethod
    def _lender_fact_coordinate(fact: dict[str, Any]) -> tuple[str, ...]:
        """Return the bounded source coordinate for one lender observation.

        ``source_line`` is local to a retrieved chunk and is therefore not a
        sufficient identity by itself.  Keep the document/chunk, table
        header, row, amount column, and debt section together.  This removes
        repeated reads of one cell while retaining equal amounts from
        different chunks, columns, or short/long-term sections.
        """

        evidence_ids = tuple(str(value) for value in (fact.get("source_evidence_ids") or ()) if value)
        source_version = str(fact.get("document_version_id") or "")
        source_chunk = str(fact.get("chunk_id") or "")
        source_table = fact.get("source_table_line")
        if source_table is None:
            source_table = fact.get("source_table_id")
        source_line = fact.get("source_line")
        source_column = fact.get("source_column")
        has_explicit_coordinate = bool(
            source_version
            or source_chunk
            or source_table is not None
            or source_line is not None
            or source_column is not None
        )
        return (
            source_version,
            source_chunk,
            str(source_table if source_table is not None else ""),
            str(source_line if source_line is not None else ""),
            str(source_column if source_column is not None else ""),
            str(fact.get("debt_type") or ""),
            str(fact.get("source_shape") or ""),
            # Receipt IDs are aliases rather than source identity.  Use them
            # only as a last-resort coordinate when the producer supplied no
            # document/chunk/table/row information.
            "|".join(evidence_ids) if not has_explicit_coordinate else "",
        )

    @classmethod
    def _aggregate_lender_facts(cls, source_facts: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
        """Aggregate compatible same-bank rows while retaining source links.

        The parser marks an explicit narrative ``tổng dư nợ`` as ``total``.
        Such a fact wins over facility rows for the same bank/period/unit;
        ordinary rows are summed only when the lender identity and unit match.
        Distinct total values remain visible as a conflict and can never feed
        a derived ranking.
        """

        groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for original in source_facts:
            fact = dict(original)
            lender_group = cls._lender_group_key(fact.get("lender"))
            period = str(fact.get("period") or fact.get("period_end") or "")
            unit = fold(str(fact.get("amount_unit") or ""))
            if not lender_group or not unit:
                continue
            fact["lender_group"] = lender_group
            groups.setdefault((lender_group, period, unit), []).append(fact)

        aggregated: list[dict[str, Any]] = []
        for (_group_key, _period, _unit), entries in groups.items():
            # Identical observations are often returned once per lexical
            # alias.  Merge their receipt links before any numeric operation.
            deduped: list[dict[str, Any]] = []
            seen_rows: dict[tuple[str, ...], dict[str, Any]] = {}
            for fact in entries:
                row_key = (
                    cls._lender_group_key(fact.get("lender")),
                    str(fact.get("balance_role") or "row"),
                    *cls._lender_fact_coordinate(fact),
                )
                previous = seen_rows.get(row_key)
                if previous is None:
                    seen_rows[row_key] = fact
                    deduped.append(fact)
                    continue
                previous_amount = str(previous.get("amount") or "")
                current_amount = str(fact.get("amount") or "")
                if previous_amount and current_amount and previous_amount != current_amount:
                    # Conflicting values bound to one cell are not two
                    # facilities.  Keep both for an honest partial result;
                    # the ranking path excludes conflict-marked facts.
                    previous["balance_conflict"] = True
                    fact["balance_conflict"] = True
                    deduped.append(fact)
                    continue
                evidence_ids = list(previous.get("source_evidence_ids") or ())
                for evidence_id in fact.get("source_evidence_ids") or ():
                    if evidence_id not in evidence_ids:
                        evidence_ids.append(evidence_id)
                if evidence_ids:
                    previous["source_evidence_ids"] = evidence_ids

            totals = [fact for fact in deduped if fact.get("balance_role") == "total"]
            if totals:
                amounts = {str(fact.get("amount") or "") for fact in totals}
                if len(amounts) > 1:
                    for fact in totals:
                        fact["balance_conflict"] = True
                aggregated.extend(totals)
                continue
            conflicting = [fact for fact in deduped if fact.get("balance_conflict")]
            if conflicting:
                # Keep disputed source values visible, but never include them
                # in a same-bank facility sum.
                aggregated.extend(conflicting)
            numeric = [
                (fact, cls._topic_numeric(fact))
                for fact in deduped
                if not fact.get("balance_conflict")
            ]
            numeric = [(fact, value) for fact, value in numeric if value is not None]
            if not numeric:
                # Conflicting rows were already retained above.  Add only
                # any remaining non-conflicting, non-numeric observations so
                # the same disputed row is not emitted twice.
                aggregated.extend(
                    fact for fact in deduped if not fact.get("balance_conflict")
                )
                continue
            if len(numeric) == 1:
                fact = numeric[0][0]
                fact.setdefault("lender_group", _group_key)
                aggregated.append(fact)
                continue
            first = dict(numeric[0][0])
            total = sum((value for _fact, value in numeric), Decimal("0"))
            first["amount"] = format(total, "f")
            first["amount_raw"] = None
            first["aggregated_amount"] = True
            first["aggregated_from"] = len(numeric)
            evidence_ids: list[str] = []
            for fact, _value in numeric:
                for evidence_id in fact.get("source_evidence_ids") or ():
                    if evidence_id not in evidence_ids:
                        evidence_ids.append(evidence_id)
            if evidence_ids:
                first["source_evidence_ids"] = evidence_ids
            aggregated.append(first)
        return tuple(aggregated)

    @staticmethod
    def _lender_display_facts(source_facts: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
        """Add readable grouping while retaining the typed numeric amount."""

        displayed: list[dict[str, Any]] = []
        for original in source_facts:
            fact = dict(original)
            unit = fold(str(fact.get("amount_unit") or ""))
            raw = str(fact.get("amount_raw") or fact.get("amount") or "").strip()
            if raw.isdigit() and len(raw) > 3 and unit in {"vnd", "dong"}:
                fact.setdefault("source_amount_raw", raw)
                digits = raw
                groups: list[str] = []
                while digits:
                    groups.insert(0, digits[-3:])
                    digits = digits[:-3]
                fact["amount_raw"] = ".".join(groups)
            displayed.append(fact)
        return tuple(displayed)

    def _answer_financial_topic(
        self,
        text: str,
        *,
        topic: FinancialDocumentTopic,
        ticker: str,
        auth: AuthorizationContext,
        retrieval_filter: RetrievalFilter | None = None,
        operation: str | None = None,
    ) -> Answer:
        try:
            filters, observations, searched = self._financial_topic_candidates(
                text,
                topic=topic,
                ticker=ticker,
                auth=auth,
                retrieval_filter=retrieval_filter,
            )
        except LookupError:
            return Answer(
                "insufficient",
                "Chưa có bộ tìm kiếm tài liệu đủ điều kiện cho yêu cầu này.",
                "document_explanation",
                degradation="coverage_unavailable",
            )
        except Exception as error:
            return Answer(
                "failed",
                "Không thể hoàn tất bước tìm kiếm tài liệu có kiểm chứng.",
                "document_explanation",
                degradation="coverage_probe_error",
                routing_metadata={"financial_discovery_error": type(error).__name__},
            )
        if not observations:
            if topic == FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN:
                issuer = str(ticker or "").strip().upper()
                if searched:
                    text_answer = (
                        f"Trong kho tài liệu đủ điều kiện hiện dùng, chưa tìm thấy bảng cơ cấu dư nợ theo ngành của {issuer}. "
                        "Vì vậy, chưa thể xác nhận cả giá trị dư nợ lẫn tỷ lệ, hoặc xác minh đây là số liệu mới nhất."
                    )
                    reason = "searched_but_no_support"
                else:
                    text_answer = (
                        f"Chưa thể xác nhận cơ cấu dư nợ theo ngành của {issuer}: chưa có nguồn đủ điều kiện để kiểm tra cả giá trị và tỷ lệ."
                    )
                    reason = "discovery_not_run"
                return Answer(
                    "insufficient",
                    text_answer,
                    "document_explanation",
                    degradation=reason,
                    routing_metadata={
                        "financial_document_topic": topic.value,
                        "discovery_attempted": searched,
                        "eligible_source_found": False,
                        "required_source_fields": ["industry", "amount", "percentage"],
                        "latest_period_verified": False,
                    },
                )
            return Answer(
                "insufficient",
                "Đã tìm trong các BCTC đủ điều kiện nhưng chưa tìm thấy trích đoạn chứng minh đúng yêu cầu.",
                "document_explanation",
                degradation="searched_but_no_support" if searched else "discovery_not_run",
                routing_metadata={"financial_document_topic": topic.value, "discovery_attempted": searched},
            )

        # Prefer supported evidence, then the newest document period and the
        # extractor's bounded source score.  Never merge unrelated chunks into
        # an apparently complete list.
        observations = tuple(
            sorted(
                observations,
                key=lambda item: (
                    # For borrower requests the industry qualifier is part
                    # of the requested evidence.  A newer relation mention
                    # without same-version activity proof must not hide an
                    # older supported source.
                    bool(item[1].supports_requested_fields)
                    if topic == FinancialDocumentTopic.BORROWER_COMPANIES
                    else bool(item[1].direct),
                    bool(item[1].direct),
                    bool(item[1].facts),
                    self._topic_period(item[0]),
                    item[1].score,
                    float(getattr(item[0], "rank", 0.0) or 0.0),
                ),
                reverse=True,
            )
        )
        # A real-estate borrower request has two evidence predicates: the
        # source must show the lender relation and the same fact must carry
        # the requested industry qualification.  Retrieval can return both
        # qualifying and merely related loan rows.  Keep the latter in the
        # probe/candidate path for diagnostics, but never aggregate their
        # names into the published relation claim alongside valid rows.
        if topic == FinancialDocumentTopic.BORROWER_COMPANIES and _relation_requests_real_estate(text):
            qualified_observations: list[tuple[Any, FinancialDocumentObservation]] = []
            for candidate_chunk, candidate_observation in observations:
                if not candidate_observation.supports_requested_fields:
                    continue
                qualified_facts = tuple(
                    fact
                    for fact in candidate_observation.facts
                    if _relation_fact_has_real_estate_evidence(fact)
                )
                if not qualified_facts:
                    continue
                if len(qualified_facts) != len(candidate_observation.facts):
                    candidate_observation = replace(
                        candidate_observation,
                        facts=qualified_facts,
                        complete=False,
                        supports_requested_fields=True,
                        reason="industry_evidence_partial",
                    )
                qualified_observations.append((candidate_chunk, candidate_observation))
            if not qualified_observations:
                return Answer(
                    "insufficient",
                    "Đã tìm thấy ghi nhận khoản vay, nhưng chưa xác minh được doanh nghiệp thuộc ngành bất động sản từ nguồn cùng phiên bản.",
                    "document_explanation",
                    degradation="searched_but_no_support" if searched else "discovery_not_run",
                    routing_metadata={
                        "financial_document_topic": topic.value,
                        "discovery_attempted": searched,
                        "observation_status": "supporting",
                        "observation_reason": "industry_evidence_unverified",
                    },
                )
            observations = tuple(qualified_observations)
        selected_observations: tuple[tuple[Any, FinancialDocumentObservation], ...] = (observations[0],)
        borrower_selection_metadata: dict[str, Any] = {}
        if topic == FinancialDocumentTopic.BORROWER_COMPANIES:
            # Keep a small, source-distinct result set.  It remains bounded
            # and incomplete; observations from the same issuer/version are
            # represented once so a repeated chunk cannot look like a roster.
            selected: list[tuple[Any, FinancialDocumentObservation]] = []
            seen_relation_keys: set[tuple[str, str, str]] = set()
            eligible_observations = 0
            for candidate in observations:
                candidate_facts = candidate[1].facts
                if not candidate_facts:
                    continue
                first_fact = candidate_facts[0]
                relation_key = (
                    str(first_fact.get("borrower") or ""),
                    self._topic_period(candidate[0]),
                    str(
                        first_fact.get("lender_canonical")
                        or first_fact.get("lender_ticker")
                        or relation_lender_key(text, ticker)
                        or first_fact.get("lender")
                        or ""
                    ).upper(),
                )
                if relation_key in seen_relation_keys:
                    continue
                seen_relation_keys.add(relation_key)
                eligible_observations += 1
                if len(selected) < _BORROWER_OBSERVATION_BUDGET:
                    selected.append(candidate)
            if selected:
                selected_observations = tuple(selected)
            borrower_selection_metadata = {
                "eligible_observation_count": eligible_observations,
                "selected_observation_count": len(selected_observations),
                "selected_observation_truncated": eligible_observations > len(selected_observations),
                "selection_budget": _BORROWER_OBSERVATION_BUDGET,
            }
        elif topic == FinancialDocumentTopic.LENDER_DEBT_RANKING:
            # Continuation pages frequently hold one explicit bank total per
            # chunk.  Keep one bounded document-version/period group so those
            # rows can contribute to a useful partial table without mixing
            # unrelated reports or periods.
            grouped: dict[tuple[str, str, str | None], list[tuple[Any, FinancialDocumentObservation]]] = {}
            for candidate in observations:
                candidate_chunk, candidate_observation = candidate
                if not candidate_observation.direct or not candidate_observation.facts:
                    continue
                version = str(getattr(candidate_chunk, "document_version_id", "") or "")
                source = str(
                    getattr(candidate_chunk, "source_uri", "")
                    or getattr(candidate_chunk, "source_file", "")
                    or getattr(candidate_chunk, "ticker", "")
                    or ""
                )
                identity = version or source
                if not identity:
                    continue
                grouped.setdefault(
                    (identity, self._topic_period(candidate_chunk), self._topic_scope(candidate_chunk)),
                    [],
                ).append(candidate)
            if grouped:
                best_group = max(
                    grouped.values(),
                    key=lambda group: (
                        sum(len(item[1].facts) for item in group),
                        any(item[1].complete for item in group),
                        self._topic_period(group[0][0]),
                    ),
                )
                selected: list[tuple[Any, FinancialDocumentObservation]] = []
                seen_chunks: set[str] = set()
                for candidate in best_group:
                    chunk_id = str(getattr(candidate[0], "chunk_id", "") or id(candidate[0]))
                    if chunk_id in seen_chunks:
                        continue
                    seen_chunks.add(chunk_id)
                    selected.append(candidate)
                    if len(selected) >= 16:
                        break
                if selected:
                    table_selected = [
                        candidate
                        for candidate in selected
                        if any(
                            str(fact.get("source_shape") or "") == "table"
                            for fact in candidate[1].facts
                        )
                    ]
                    if table_selected:
                        # A verified lender table is the authoritative
                        # bounded shape for this ranking.  Do not mix a
                        # neighbouring rate/arranger narrative into it;
                        # narrative totals remain a fallback when no table
                        # row is available in the selected source version.
                        selected = table_selected
                    selected_observations = tuple(selected)
        chunk, observation = selected_observations[0]
        period_end = self._topic_period(chunk)
        scope = self._topic_scope(chunk)
        facts_list: list[dict[str, Any]] = []
        seen_fact_keys: set[tuple[str, ...]] = set()
        for source_chunk, source_observation in selected_observations:
            source_evidence_id = f"financial-document:{topic.value}:{getattr(source_chunk, 'chunk_id', '')}"
            for original in source_observation.facts:
                fact = dict(original)
                chunk_period = self._topic_period(source_chunk)
                fact_period = str(fact.get("period") or chunk_period)
                fact.setdefault("period_end", fact_period)
                fact.setdefault("period", fact_period)
                if topic in {
                    FinancialDocumentTopic.BORROWER_COMPANIES,
                    FinancialDocumentTopic.LENDER_DEBT_RANKING,
                }:
                    fact["source_evidence_ids"] = [source_evidence_id]
                    fact.setdefault(
                        "document_version_id",
                        str(getattr(source_chunk, "document_version_id", "") or "") or None,
                    )
                    fact.setdefault(
                        "chunk_id",
                        str(getattr(source_chunk, "chunk_id", "") or "") or None,
                    )
                if topic == FinancialDocumentTopic.LENDER_DEBT_RANKING:
                    # Bind the local fact coordinate after attaching the
                    # source identity.  A repeated line number in another
                    # chunk/table is a separate observation and must remain
                    # available for bounded same-bank aggregation.
                    fact["source_table_line"] = fact.get("source_table_line")
                    fact["source_column"] = fact.get("source_column")
                    fact_key = (
                        "lender",
                        self._lender_group_key(fact.get("lender")),
                        str(fact.get("amount") or ""),
                        fold(str(fact.get("amount_unit") or "")),
                        str(fact_period),
                        str(fact.get("balance_role") or "row"),
                        *self._lender_fact_coordinate(fact),
                    )
                else:
                    fact_key = (
                        str(fact.get("source_ticker") or getattr(source_chunk, "ticker", "") or "").upper(),
                        str(fact.get("source_issuer") or fact.get("borrower") or ""),
                        str(fact.get("borrower") or ""),
                        str(fact.get("lender") or ""),
                        str(fact.get("amount") or ""),
                        str(chunk_period),
                    )
                if fact_key in seen_fact_keys:
                    continue
                seen_fact_keys.add(fact_key)
                facts_list.append(fact)
        facts = tuple(facts_list)
        if topic == FinancialDocumentTopic.LENDER_DEBT_RANKING:
            facts = self._aggregate_lender_facts(facts)
            facts = self._lender_display_facts(facts)
        observation_direct = any(item[1].direct for item in selected_observations)
        observation_complete = bool(selected_observations) and all(
            (not item[1].facts) or item[1].complete for item in selected_observations
        )
        has_balance_conflict = bool(
            topic == FinancialDocumentTopic.LENDER_DEBT_RANKING
            and any(fact.get("balance_conflict") for fact in facts)
        )
        if has_balance_conflict:
            # A source-level conflict invalidates the complete universe for a
            # lender ranking even when the extractor's coverage marker says
            # the table is complete.  Keep the observed rows available as a
            # partial answer, but do not let the remaining banks produce a
            # fabricated winner.
            observation_complete = False
        observation_reason = next(
            (item[1].reason for item in selected_observations if item[1].reason),
            "",
        )
        primary_evidence_id = f"financial-document:{topic.value}:{getattr(chunk, 'chunk_id', '')}"
        evidence_ids: list[str] = []
        receipts: list[EvidenceReceipt] = []
        for source_chunk, source_observation in selected_observations:
            source_evidence_id = f"financial-document:{topic.value}:{getattr(source_chunk, 'chunk_id', '')}"
            if source_evidence_id in evidence_ids:
                continue
            evidence_ids.append(source_evidence_id)
            source_facts = tuple(
                fact
                for fact in facts
                if (
                    source_evidence_id in (fact.get("source_evidence_ids") or ())
                    if topic in {
                        FinancialDocumentTopic.BORROWER_COMPANIES,
                        FinancialDocumentTopic.LENDER_DEBT_RANKING,
                    }
                    else (
                        str(fact.get("source_ticker") or getattr(source_chunk, "ticker", "") or "").upper()
                        == str(getattr(source_chunk, "ticker", "") or "").upper()
                        and str(fact.get("period_end") or "") == self._topic_period(source_chunk)
                    )
                )
            )
            receipts.append(
                _financial_topic_receipt(
                    topic,
                    ticker,
                    source_chunk,
                    source_observation.quote,
                    evidence_id=source_evidence_id,
                    facts=source_facts,
                )
            )
        evidence_id = primary_evidence_id
        if not receipts:
            receipts.append(
                _financial_topic_receipt(
                    topic,
                    ticker,
                    chunk,
                    observation.quote,
                    evidence_id=evidence_id,
                    facts=facts,
                )
            )
        if topic == FinancialDocumentTopic.BORROWER_COMPANIES:
            for fact in facts:
                industry_evidence = fact.get("industry_evidence")
                if not isinstance(industry_evidence, dict):
                    continue
                industry_receipt = _financial_relation_industry_receipt(
                    ticker,
                    topic,
                    industry_evidence,
                )
                if industry_receipt is not None and all(
                    item.evidence_id != industry_receipt.evidence_id for item in receipts
                ):
                    receipts.append(industry_receipt)
        claim = {
            "claim_type": "observed",
            "concept_id": topic.value,
            "topic": topic.value,
            "ticker": str(ticker).upper(),
            "period_end": period_end,
            "scope": scope,
            "facts": list(facts),
            "quote": observation.quote,
            "complete": bool(observation_complete if topic == FinancialDocumentTopic.LENDER_DEBT_RANKING else observation.complete),
            "direct": bool(observation_direct if topic == FinancialDocumentTopic.LENDER_DEBT_RANKING else observation.direct),
            "relationship_direction": observation.relationship_direction,
            "evidence_ids": list(evidence_ids or [evidence_id]),
        }
        if topic == FinancialDocumentTopic.BORROWER_COMPANIES and facts:
            first_relation = facts[0]
            for key in (
                "source_issuer",
                "source_ticker",
                "borrower_scope",
                "exact_legal_borrower_confirmed",
                "lender_canonical",
            ):
                if first_relation.get(key) is not None:
                    claim[key] = first_relation[key]
            claim["query_anchor"] = str(ticker).upper()
            claim["source_evidence_ids"] = list(evidence_ids or [evidence_id])
            claim["evidence_ids"] = list(
                dict.fromkeys(
                    [*(evidence_ids or [evidence_id]), *(
                        evidence_id
                        for fact in facts
                        for evidence_id in (fact.get("industry_evidence_ids") or ())
                    )]
                )
            )
        scope_label = {
            "consolidated": "hợp nhất",
            "separate": "riêng lẻ",
        }.get(str(scope or ""), scope)
        lines = [f"Kỳ báo cáo {period_end}{f' ({scope_label})' if scope_label else ''}:"]
        rendered_facts = [self._topic_fact_text(fact) for fact in facts if self._topic_fact_text(fact)]
        if rendered_facts:
            lines.extend(f"- {line}" for line in rendered_facts)
        else:
            lines.append("- Nguồn có nhắc đến chủ đề nhưng chưa xác minh được giá trị hoặc tên thực thể cần trả lời.")

        derived: dict[str, Any] | None = None
        if topic == FinancialDocumentTopic.LENDER_DEBT_RANKING:
            if observation_complete and observation_direct and not has_balance_conflict:
                numeric = [
                    (fact, self._topic_numeric(fact))
                    for fact in facts
                    if self._topic_numeric(fact) is not None and not fact.get("balance_conflict")
                ]
                units = {
                    fold(str(fact.get("amount_unit") or ""))
                    for fact, _value in numeric
                    if str(fact.get("amount_unit") or "").strip()
                }
                if numeric and len(units) == 1:
                    selected_fact, selected_value = max(numeric, key=lambda item: item[1])
                    derived = {
                        "claim_type": "derived",
                        "concept_id": topic.value,
                        "ticker": str(ticker).upper(),
                        "period_end": period_end,
                        "scope": scope,
                        "subject": selected_fact.get("lender"),
                        "value": format(selected_value, "f"),
                        "unit": selected_fact.get("amount_unit"),
                        "operation": operation if operation in {"ranking", "maximum"} else "ranking",
                        "formula": "max(complete lender debt observations)",
                        "operands": [
                            {
                                "claim_type": "observed",
                                "concept_id": topic.value,
                                "ticker": str(ticker).upper(),
                                "subject": fact.get("lender"),
                                "value": fact.get("amount"),
                                "unit": fact.get("amount_unit"),
                                "period_end": period_end,
                                "scope": scope,
                                "quote": observation.quote,
                                "evidence_ids": [evidence_id],
                            }
                            for fact, _value in numeric
                        ],
                        "winner": selected_fact.get("lender"),
                        "winner_name": selected_fact.get("lender"),
                        "ranking_result": selected_fact.get("lender"),
                        "complete": True,
                        "evidence_ids": [evidence_id],
                    }
                    lines.append(
                        f"Ngân hàng có dư nợ lớn nhất trong tập nguồn được đánh dấu đầy đủ: "
                        f"{selected_fact.get('lender')} ({selected_fact.get('amount')} {selected_fact.get('amount_unit')})."
                    )
                else:
                    lines.append(
                        "Nguồn không cung cấp một đơn vị tiền tệ thống nhất đủ rõ để xếp hạng."
                    )
            elif has_balance_conflict:
                lines.append(
                    "Chưa thể kết luận ngân hàng nào lớn nhất vì nguồn có số dư mâu thuẫn tại cùng vị trí chứng từ."
                )
            else:
                lines.append("Chưa thể kết luận ngân hàng nào lớn nhất vì trích đoạn không chứng minh tập người cho vay đầy đủ.")
        elif topic == FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN:
            if not observation.direct:
                lines.append("Chỉ ghi nhận được một phần bảng; nguồn chưa chứng minh đủ cả giá trị và tỷ lệ theo yêu cầu.")
        elif topic == FinancialDocumentTopic.BORROWER_COMPANIES:
            if not observation.complete:
                if any(fact.get("borrower_scope") == "consolidated_group_reference" for fact in facts):
                    lines.append(
                        "Bảng xác nhận khoản vay của nhóm hợp nhất; nguồn chưa xác định từng pháp nhân vay và chưa xác nhận toàn bộ danh sách doanh nghiệp."
                    )
                else:
                    lines.append("Đây là các doanh nghiệp quan sát được trong trích đoạn; nguồn chưa xác nhận danh sách đầy đủ.")
        elif topic == FinancialDocumentTopic.COLLATERAL_ASSETS:
            if not observation.complete:
                lines.append("Đây là tài sản/dự án được nêu trong trích đoạn; nguồn chưa xác nhận toàn bộ danh sách tài sản thế chấp.")

        state = "full" if (
            (observation_direct if topic == FinancialDocumentTopic.LENDER_DEBT_RANKING else observation.direct)
            and (observation_complete if topic == FinancialDocumentTopic.LENDER_DEBT_RANKING else observation.complete)
            and (
                derived is not None
                or topic != FinancialDocumentTopic.LENDER_DEBT_RANKING
            )
        ) else "partial"
        claims = (claim, derived) if derived is not None else (claim,)
        return Answer(
            state,
            "\n".join(lines),
            "document_explanation",
            claims=tuple(item for item in claims if item is not None),
            evidence=tuple(receipts),
            # Keep the detailed extractor reason in metadata.  The public
            # degradation is a closed source-status code consumed by the
            # validator/composer, so a local parser detail cannot turn into a
            # second, incompatible contract vocabulary.
            degradation=None if state == "full" else "partial_evidence_found",
            routing_metadata={
                "financial_document_topic": topic.value,
                "extractor": "financial-document-discovery/v1",
                "discovery_attempted": searched,
                "observation_status": "direct" if (observation_direct if topic == FinancialDocumentTopic.LENDER_DEBT_RANKING else observation.direct) else "supporting",
                "complete": bool(observation_complete if topic == FinancialDocumentTopic.LENDER_DEBT_RANKING else observation.complete),
                "observation_reason": observation_reason or observation.reason or None,
                "source_period_end": period_end,
                "source_scope": scope,
                "candidate_count": len(observations),
                "filter_period_end": filters.period_end.isoformat() if filters.period_end else None,
                **borrower_selection_metadata,
            },
        )

    def probe_coverage_result(
        self,
        obligation: Any,
        *,
        tenant_key: str = "public",
        retrieval_filter: RetrievalFilter | None = None,
    ) -> ProbeResult:
        """Probe bounded document coverage while preserving failure causes."""

        ticker = str((getattr(obligation, "entities", ()) or ("",))[0] or "").upper()
        query = str(getattr(obligation, "query_text", "") or "").strip()
        requirements = getattr(obligation, "requirements", None)
        concept_id = str(getattr(obligation, "concept_id", "") or "")
        if not query and requirements is not None:
            concept_id = concept_id or str(getattr(requirements, "qualitative_concept", "") or "")
            query = str(getattr(requirements, "qualitative_concept", "") or "")
        topic_specification = topic_spec(concept_id) if concept_id else None
        topic = topic_specification.topic if topic_specification is not None else classify_financial_document_request(query)
        if topic is None:
            return ProbeResult("unknown", "financial_topic_unrecognized", discovery_attempted=False)
        if not ticker and not (
            topic == FinancialDocumentTopic.BORROWER_COMPANIES
            and relation_lender_aliases(query)
        ):
            return ProbeResult("none", "missing_input_entity", discovery_attempted=False, candidates_found=0)
        auth = AuthorizationContext(tenant_key, "coverage-probe")
        try:
            _filters, observations, searched = self._financial_topic_candidates(
                query,
                topic=topic,
                ticker=ticker,
                auth=auth,
                retrieval_filter=retrieval_filter,
            )
        except LookupError:
            return ProbeResult("unknown", "financial_discovery_search_unavailable", discovery_attempted=False)
        except Exception as error:
            return ProbeResult("error", f"financial_discovery_error:{type(error).__name__}", discovery_attempted=searched if "searched" in locals() else False)
        direct = tuple(item for item in observations if item[1].direct)
        if any(item[1].complete for item in direct):
            return ProbeResult("exact", "financial_document_complete_observation", discovery_attempted=searched, candidates_found=len(observations), corpus_snapshot=self.corpus_id)
        if direct or any(item[1].facts for item in observations):
            return ProbeResult("partial", "financial_document_partial_observation", discovery_attempted=searched, candidates_found=len(observations), corpus_snapshot=self.corpus_id)
        if observations:
            # A topic anchor with an unverified layout is a source
            # observation, not an empty corpus.  Preserve its candidate count
            # and typed limitation for routing and final explanation.
            return ProbeResult(
                "partial",
                "financial_document_partial_observation",
                discovery_attempted=searched,
                candidates_found=len(observations),
                corpus_snapshot=self.corpus_id,
            )
        return ProbeResult("none", "searched_but_no_support", discovery_attempted=searched, candidates_found=0, corpus_snapshot=self.corpus_id)

    def _answer_set_intersection(
        self,
        text: str,
        *,
        ticker: str,
        auth: AuthorizationContext,
        retrieval_filter: RetrievalFilter | None = None,
    ) -> Answer:
        intents = {
            intent.concept_id: intent for intent in QUALITATIVE_INTENTS
        }
        candidate_sets = {}
        for concept_id in ("board_of_directors", "executive_management"):
            intent = intents[concept_id]
            candidates = self._candidates_for_intent(
                text,
                intent,
                ticker=ticker,
                auth=auth,
                retrieval_filter=retrieval_filter,
            )
            if not candidates:
                return Answer(
                    "insufficient",
                    "Thiếu một trong hai danh sách HĐQT hoặc ban điều hành đã được kiểm chứng.",
                    "document_explanation",
                    degradation="missing_operand",
                    routing_metadata={
                        "operation": "set_intersection",
                        "missing_concept": concept_id,
                    },
                )
            candidate_sets[concept_id] = candidates

        periods = set(
            str(item[0].period_end)
            for candidates in candidate_sets.values()
            for item in candidates
        )
        common_periods = tuple(
            sorted(
                period
                for period in periods
                if all(
                    any(str(item[0].period_end) == period for item in candidates)
                    for candidates in candidate_sets.values()
                )
            )
        )
        if not common_periods:
            return Answer(
                "insufficient",
                "Hai danh sách được tìm thấy nhưng không cùng kỳ báo cáo.",
                "document_explanation",
                degradation="ambiguous_period",
                routing_metadata={"operation": "set_intersection"},
            )
        selected_period = common_periods[-1]
        selected = {}
        for concept_id, candidates in candidate_sets.items():
            same_period = [
                item
                for item in candidates
                if str(item[0].period_end) == selected_period
            ]
            same_period.sort(key=lambda item: item[2], reverse=True)
            selected[concept_id] = same_period[0]

        operands = []
        claims = []
        receipts = []
        for concept_id, (chunk, quote, _score, features, _state) in selected.items():
            intent = intents[concept_id]
            evidence_id = f"qualitative:{intent.concept_id}:{chunk.chunk_id}"
            members = _roster_members(quote, intent)
            complete = bool(features.get("closed"))
            operands.append(
                SetOperand(
                    operand_id=concept_id,
                    label=concept_id,
                    members=members,
                    period=selected_period,
                    evidence_ids=(evidence_id,),
                    complete=complete,
                )
            )
            claims.append(
                {
                    "claim_type": "observed",
                    "concept_id": concept_id,
                    "ticker": ticker.upper(),
                    "period": selected_period,
                    "members": list(members),
                    "quote": quote,
                    "complete": complete,
                    "evidence_ids": [evidence_id],
                }
            )
            receipts.append(
                _qualitative_receipt(
                    intent,
                    ticker,
                    chunk,
                    quote,
                )
            )
        result = execute_set_intersection(operands)
        if not result.ready:
            return Answer(
                "partial" if result.status == OperationStatus.INCOMPLETE_SET else "insufficient",
                (
                    "Đã tìm thấy dữ liệu liên quan nhưng chưa chứng minh được cả hai "
                    "danh sách là đầy đủ tại cùng kỳ."
                ),
                "document_explanation",
                claims=tuple(claims),
                evidence=tuple(receipts),
                degradation=result.reason,
                routing_metadata={
                    "operation": "set_intersection",
                    "operation_status": result.status.value,
                    "complete": False,
                },
            )
        claims.append(
            {
                "claim_type": "derived",
                "concept_id": "set_intersection",
                "ticker": ticker.upper(),
                "period": result.period,
                "operation": result.operation,
                "formula": result.formula,
                "operands": list(result.source_operand_ids),
                "members": list(result.members),
                "complete": True,
                "evidence_ids": list(result.evidence_ids),
            }
        )
        names = ", ".join(result.members) if result.members else "không có thành viên trùng"
        return Answer(
            "full",
            f"Thành viên đồng thời thuộc HĐQT và ban điều hành của {ticker.upper()} tại kỳ {result.period}: {names}.",
            "document_explanation",
            claims=tuple(claims),
            evidence=tuple(receipts),
            routing_metadata={
                "operation": "set_intersection",
                "operation_status": result.status.value,
                "complete": True,
                "extractor": "qualitative-operation/v1",
            },
        )

    def _candidates_for_intent(
        self,
        text: str,
        intent: QualitativeIntent,
        *,
        ticker: str,
        auth: AuthorizationContext,
        retrieval_filter: RetrievalFilter | None = None,
    ) -> list[tuple]:
        from ai_chat.infrastructure.knowledge import (
            _requested_consolidation,
            _requested_document_period,
            _requested_report_type,
        )

        period = _requested_document_period(text)
        filters = RetrievalFilter(
            tenant_key=auth.tenant_key,
            corpus_id=self.corpus_id,
            ticker=ticker,
            period_end=period,
            report_type=_requested_report_type(text),
            consolidated=_requested_consolidation(text),
            answer_eligible_only=True,
        )
        if retrieval_filter is not None:
            filters = retrieval_filter
        search = getattr(self.repository, "search_text", None)
        if not callable(search):
            return []
        chunks = []
        seen = set()
        for alias in sorted(intent.aliases, key=lambda item: -len(item)):
            for chunk in search(alias, filters, limit=20):
                if chunk.chunk_id not in seen:
                    seen.add(chunk.chunk_id)
                    chunks.append(chunk)
        candidates = []
        direct_request = f"{intent.aliases[0]} gồm những ai"
        for chunk in chunks:
            quote = _bounded_quote(
                chunk.content,
                intent,
                (),
                _fallback_aliases(intent, ()),
            )
            if not quote or _is_toc(chunk.content, quote):
                continue
            features = _extractor_features(chunk.content, quote, intent)
            if (
                not features["supported"]
                or not _qualitative_evidence_matches_request(
                    direct_request,
                    intent,
                    quote,
                )
            ):
                continue
            state = "full" if features["closed"] else "partial"
            candidates.append(
                (
                    chunk,
                    quote,
                    _candidate_quality(chunk.content, quote, intent, features),
                    features,
                    state,
                )
            )
        return candidates


def _compose_ranking_answer(
    intent,
    ticker,
    chunk,
    quote,
    features,
    *,
    operation,
):
    evidence_id = f"qualitative:{intent.concept_id}:{chunk.chunk_id}"
    operands, has_total = _ranking_operands(
        quote,
        period=str(chunk.period_end),
        evidence_id=evidence_id,
    )
    complete = bool(features.get("closed")) or has_total
    if not complete:
        base = _compose_extractive_answer(
            intent,
            ticker,
            chunk,
            quote,
            features,
            state="partial",
        )
        return Answer(
            base.state,
            base.text,
            base.capability_id,
            base.claims,
            base.evidence,
            degradation="incomplete_set",
            routing_metadata={
                **base.routing_metadata,
                "operation": operation,
                "operation_status": OperationStatus.INCOMPLETE_SET.value,
                "complete": False,
            },
        )
    result = execute_numeric_operation(operation, operands)
    if not result.ready:
        base = _compose_extractive_answer(
            intent,
            ticker,
            chunk,
            quote,
            features,
            state="partial",
        )
        return Answer(
            "partial",
            base.text,
            base.capability_id,
            base.claims,
            base.evidence,
            degradation=result.reason,
            routing_metadata={
                **base.routing_metadata,
                "operation": operation,
                "operation_status": result.status.value,
                "complete": complete,
            },
        )
    selected = tuple(
        operand for operand in operands
        if operand.operand_id in result.selected_operand_ids
    )
    observed_claims = tuple(
        {
            "claim_type": "observed",
            "concept_id": intent.concept_id,
            "ticker": ticker.upper(),
            "subject": operand.label,
            "value": str(operand.value),
            "unit": operand.unit,
            "period": operand.period,
            "complete": complete,
            "quote": quote,
        }
        for operand in operands
    )
    derived = {
        "claim_type": "derived",
        "concept_id": intent.concept_id,
        "ticker": ticker.upper(),
        "subject": ", ".join(operand.label for operand in selected),
        "value": str(result.value),
        "unit": result.unit,
        "period": result.period,
        "operation": result.operation,
        "formula": result.formula,
        "operands": list(result.source_operand_ids),
        "complete": True,
    }
    direction = "lớn nhất" if operation == "maximum" else "nhỏ nhất"
    names = ", ".join(operand.label for operand in selected)
    rendered_value = format(result.value, "f").replace(".", ",")
    return Answer(
        "full",
        (
            f"Công ty có tỷ lệ sở hữu {direction} của {ticker.upper()} tại kỳ "
            f"{result.period}: {names} ({rendered_value}%)."
        ),
        "document_explanation",
        claims=(*observed_claims, derived),
        evidence=(
            _qualitative_receipt(intent, ticker, chunk, quote),
        ),
        routing_metadata={
            "document_intent": intent.concept_id,
            "extractor": "qualitative-operation/v1",
            "operation": result.operation,
            "operation_status": result.status.value,
            "complete": True,
            **features,
        },
    )


def _qualitative_receipt(intent, ticker, chunk, quote, *, extra_metadata=None):
    offset_start = chunk.content.find(quote)
    evidence_id = f"qualitative:{intent.concept_id}:{chunk.chunk_id}"
    chunk_metadata = dict(getattr(chunk, "metadata", None) or {})
    metadata = {
        "ticker": ticker.upper(),
        "concept_id": intent.concept_id,
        "document_version_id": chunk.document_version_id,
        "period_end": chunk.period_end,
        "report_type": getattr(chunk, "report_type", ""),
        "scope": (
            "consolidated"
            if getattr(chunk, "consolidated", None) is True
            else "separate" if getattr(chunk, "consolidated", None) is False else None
        ),
        "source_uri": getattr(chunk, "source_uri", ""),
        "source_file": getattr(chunk, "source_file", ""),
        "audit_status": chunk_metadata.get("audit_status") or chunk_metadata.get("assurance_status"),
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "section_path": getattr(chunk, "section_path", ""),
        "offset_start": offset_start,
        "offset_end": offset_start + len(quote),
        "extractor": "qualitative-extractive/v1",
        "quote": quote,
    }
    # Preserve source locators supplied by typed table/page contracts without
    # making the qualitative adapter depend on one parser implementation.
    for key in ("source_locator", "table_id", "table_family", "typed_table_contract"):
        if chunk_metadata.get(key) is not None:
            metadata[key] = chunk_metadata[key]
    if extra_metadata:
        metadata.update({key: value for key, value in dict(extra_metadata).items() if value is not None})
    return EvidenceReceipt(evidence_id, "document_chunk", chunk.chunk_id, intent.concept_id, metadata)


def _financial_topic_receipt(
    topic: FinancialDocumentTopic,
    ticker: str,
    chunk: Any,
    quote: str,
    *,
    evidence_id: str,
    facts: tuple[dict[str, Any], ...] = (),
) -> EvidenceReceipt:
    """Build the same source locator contract for bounded topic evidence."""

    offset_start = str(getattr(chunk, "content", "") or "").find(quote)
    chunk_metadata = dict(getattr(chunk, "metadata", None) or {})
    scope = (
        "consolidated"
        if getattr(chunk, "consolidated", None) is True
        else "separate"
        if getattr(chunk, "consolidated", None) is False
        else chunk_metadata.get("scope") or chunk_metadata.get("reporting_scope")
    )
    period_end = str(getattr(chunk, "period_end", "") or "")
    metadata: dict[str, Any] = {
        "ticker": str(ticker).upper(),
        "topic": topic.value,
        "concept_id": topic.value,
        "document_version_id": getattr(chunk, "document_version_id", ""),
        "chunk_id": getattr(chunk, "chunk_id", ""),
        "period_end": period_end,
        "report_type": getattr(chunk, "report_type", ""),
        "scope": scope,
        "source_uri": getattr(chunk, "source_uri", ""),
        "source_file": getattr(chunk, "source_file", ""),
        "audit_status": chunk_metadata.get("audit_status") or chunk_metadata.get("assurance_status"),
        "page_start": getattr(chunk, "page_start", None),
        "page_end": getattr(chunk, "page_end", None),
        "section_path": getattr(chunk, "section_path", ""),
        "offset_start": offset_start,
        "offset_end": offset_start + len(quote) if offset_start >= 0 else None,
        "extractor": "financial-document-discovery/v1",
        "quote": quote,
        "source_periods": [fact.get("period") for fact in facts if fact.get("period")],
        "facts": [dict(fact) for fact in facts],
    }
    if topic == FinancialDocumentTopic.BORROWER_COMPANIES and facts:
        relation = facts[0]
        source_ticker = str(relation.get("source_ticker") or "").upper()
        if source_ticker:
            metadata["ticker"] = source_ticker
            metadata["query_anchor"] = str(ticker or "").upper()
        for key in (
            "lender_ticker",
            "lender_canonical",
            "source_issuer",
            "source_ticker",
            "borrower_scope",
            "exact_legal_borrower_confirmed",
            "relationship",
            "industry_evidence_ids",
        ):
            if relation.get(key) is not None:
                metadata[key] = relation[key]
        metadata.setdefault("query_anchor", str(ticker or "").upper())
    for key in ("source_locator", "table_id", "table_family", "typed_table_contract"):
        if chunk_metadata.get(key) is not None:
            metadata[key] = chunk_metadata[key]
    return EvidenceReceipt(evidence_id, "document_chunk", getattr(chunk, "chunk_id", ""), topic.value, metadata)


def _financial_relation_industry_receipt(
    ticker: str,
    topic: FinancialDocumentTopic,
    evidence: dict[str, Any],
) -> EvidenceReceipt | None:
    """Turn a same-version industry context into an auditable receipt."""

    evidence_id = str(evidence.get("evidence_id") or "").strip()
    source_ref = str(evidence.get("chunk_id") or "").strip()
    if not evidence_id or not source_ref:
        return None
    source_ticker = str(evidence.get("source_ticker") or ticker or "").upper()
    metadata = {
        "ticker": source_ticker,
        "query_anchor": str(ticker or "").upper(),
        "topic": topic.value,
        "concept_id": topic.value,
        "document_version_id": evidence.get("document_version_id"),
        "period_end": evidence.get("period_end"),
        "source_ticker": evidence.get("source_ticker"),
        "source_issuer": evidence.get("source_issuer"),
        "chunk_id": source_ref,
        "source_file": evidence.get("source_file"),
        "source_uri": evidence.get("source_uri"),
        "page_start": evidence.get("page_start"),
        "page_end": evidence.get("page_end"),
        "quote": evidence.get("quote"),
        "industry": evidence.get("industry"),
        "scope": evidence.get("scope"),
        "industry_evidence_scope": "same_document_version_activity",
        "extractor": "financial-document-discovery/v1",
    }
    return EvidenceReceipt(evidence_id, "document_chunk", source_ref, topic.value, metadata)


def _compose_extractive_answer(intent, ticker, chunk, quote, features, *, state="full"):
    offset_start = chunk.content.find(quote)
    if offset_start < 0:
        return Answer("insufficient", "Không xác định được vị trí bằng chứng trong chunk.", "document_explanation", degradation="invalid_evidence_offset")
    # The evidence table caps IDs at 160 characters. A SHA-256 version ID and
    # SHA-256 chunk ID cannot both fit alongside the intent; the full version
    # remains in immutable metadata while this stable key uses the bounded
    # concept and chunk identity.
    claim = {"concept_id": intent.concept_id, "ticker": ticker.upper(), "quote": quote, "document_version_id": chunk.document_version_id, "page_start": chunk.page_start, "page_end": chunk.page_end}
    extra_metadata = None
    if intent.concept_id == EXPLANATION_CONCEPT_ID:
        explanation_fields = {
            "claim_type": EXPLANATION_CLAIM_TYPE,
            "metric": features.get("explanation_metric"),
            "subject": features.get("explanation_metric"),
            "period_end": str(chunk.period_end),
            "scope": features.get("scope"),
            "source_kind": "company_published",
            "attribution": features.get("attribution"),
            "comparability_basis": features.get("comparability_basis"),
        }
        claim.update({key: value for key, value in explanation_fields.items() if value is not None})
        extra_metadata = explanation_fields
    receipt = _qualitative_receipt(
        intent,
        ticker,
        chunk,
        quote,
        extra_metadata=extra_metadata,
    )
    if intent.concept_id == EXPLANATION_CONCEPT_ID:
        attribution = str(features.get("attribution") or "").strip()
        source_text = f"{attribution}: {quote}" if attribution else quote
        text_answer = f"Kỳ báo cáo {chunk.period_end}:\n\n{source_text}"
    else:
        text_answer = f"Kỳ báo cáo {chunk.period_end}:\n\n{quote}"
    return Answer(state, text_answer, "document_explanation", (claim,), (receipt,), degradation=("partial_structured_block" if state == "partial" else None), routing_metadata={"document_intent": intent.concept_id, "extractor": "qualitative-extractive/v1", **features})


def is_qualitative_request(text: str) -> bool:
    return is_supported_qualitative_request(text) or classify_financial_document_request(text) is not None


QUALITATIVE_ROUTE_MARKERS = tuple(
    dict.fromkeys(
        fold(alias)
        for alias in (
            *(alias for intent in QUALITATIVE_INTENTS for alias in intent.aliases),
            *(alias for topic in FinancialDocumentTopic for alias in topic_search_aliases(topic)),
        )
    )
)


def qualitative_route_markers() -> tuple[str, ...]:
    return QUALITATIVE_ROUTE_MARKERS


def financial_document_topics(text: str) -> tuple[FinancialDocumentTopic, ...]:
    """Expose the multi-topic classifier to normalization/routing callers."""

    return classify_financial_document_topics(text)


def _is_toc(content: str, quote: str) -> bool:
    quote_start = content.find(quote)
    folded = fold(content[: max(0, quote_start)])
    toc_header = bool(re.search(r"\|\s*(?:noi dung|contents?)\s*\|\s*(?:trang|page)\s*\|", folded))
    # A real evidence block may share a page/chunk after the TOC; only reject
    # a target that is itself inside the TOC table near its header.
    toc_header = toc_header and quote_start >= 0 and quote_start < 250
    return toc_header or (quote_start >= 0 and quote_start < 250 and ("muc luc" in folded or "table of contents" in folded))


def _quality(content: str, quote: str) -> int:
    lines = quote.splitlines()
    score = min(len(lines), 20) * 2
    score += sum(1 for line in lines if "|" in line or re.match(r"\s*[-*•]", line)) * 3
    score += 4 if any(line.lstrip().startswith("#") for line in lines) else 0
    score -= 20 if "muc luc" in fold(content[:300]) else 0
    return score


def _candidate_quality(
    content: str,
    quote: str,
    intent: QualitativeIntent,
    features: dict[str, object],
) -> int:
    """Prefer direct identity rosters over incidental compensation tables."""

    score = _quality(content, quote)
    roster_intents = {
        "board_of_directors",
        "executive_management",
        "supervisory_board",
    }
    if intent.concept_id not in roster_intents:
        return score

    quote_start = content.find(quote)
    context = content[
        max(0, quote_start - 320) : quote_start + len(quote) + 120
    ]
    folded_quote = fold(context)
    incidental_roster_context = (
        "thu lao",
        "luong",
        "remuneration",
        "compensation",
        "giao dich",
        "transaction",
        "so huu co phieu",
        "shareholding",
    )
    if any(marker in folded_quote for marker in incidental_roster_context):
        score -= 100
    if features.get("closed"):
        score += 25
    return score


def _extractor_features(content: str, quote: str, intent: QualitativeIntent) -> dict[str, object]:
    lines = quote.splitlines()
    table = any("|" in line for line in lines)
    bullets = any(re.match(r"\s*(?:[-*•]|\d+[.)])\s+", line) for line in lines)
    key_value = any(":" in line or "|" in line for line in lines)
    structured = table or bullets or key_value
    folded_lines = [fold(line) for line in lines]
    person_or_role = re.compile(
        r"\b(?:ong|ba|mr|mrs|ms|chu tich|pho chu tich|thanh vien|"
        r"tong giam doc|pho tong giam doc|truong ban)\b"
    )
    member_rows = sum(
        1
        for line, folded_line in zip(lines, folded_lines)
        if _person_bearing_roster_row(line, folded_line, person_or_role, intent)
    )
    end = content.find(quote) + len(quote)
    remainder = fold(content[end:])
    closed = bool(remainder.strip()) and bool(
        re.search(r"\n\s*(?:#|\d+(?:\.\d+)*[.)]|\|\s*\*\*[^|]+\*\*\s*\||\|\s*(?:ban kiem soat|ban tong giam doc|ban dieu hanh)\b)", remainder)
    )
    concept = intent.concept_id
    singleton_value_rows = _singleton_value_rows(lines, intent)
    opinion_supported = concept == "audit_opinion" and any(
        token in fold(quote)
        for token in ("theo y kien cua chung toi", "in our opinion")
    )
    heading_excerpt = any(line.lstrip().startswith("#") for line in lines) and len(lines) > 1
    if concept in {"board_of_directors", "executive_management", "supervisory_board"}:
        supported = member_rows > 0
    elif concept in {"auditor", "legal_representative", "registered_office", "operating_licence"}:
        supported = singleton_value_rows > 0
    elif concept == "audit_opinion":
        supported = opinion_supported
    elif concept in {
        "subsidiaries",
        "associates",
        "ownership_shareholders",
        "accounting_policy",
        "related_parties",
        "company_information",
    }:
        supported = structured or heading_excerpt
    elif concept == EXPLANATION_CONCEPT_ID:
        supported = bool(
            _has_folded_term(fold(quote), _EXPLANATION_REVENUE_EVIDENCE_TERMS)
            or _has_folded_term(fold(quote), _EXPLANATION_PROFIT_TERMS)
        ) and _explanation_has_cause(quote)
    else:
        supported = False
    return {
        "anchor_kind": (
            "table"
            if table
            else "bullet"
            if bullets
            else "key_value"
            if key_value
            else "narrative"
        ),
        "structured": structured,
        "member_rows": member_rows,
        "value_rows": singleton_value_rows,
        "closed": closed,
        "supported": supported,
    }


def _person_bearing_roster_row(
    line: str,
    folded_line: str,
    role_pattern: re.Pattern[str],
    intent: QualitativeIntent,
) -> bool:
    is_row = (
        "|" in line and line.count("|") >= 2 and not re.search(r"---+", line)
    ) or bool(re.match(r"\s*(?:[-*•]|\d+[.)])\s+", line))
    if not is_row or not role_pattern.search(folded_line):
        return False
    if any(
        header in folded_line
        for header in ("ho va ten", "chuc vu", "thanh phan hoi dong")
    ):
        return False
    if re.search(r"\b(?:ong|ba|mr|mrs|ms)\b", folded_line):
        return True
    if "|" not in line:
        return False
    aliases = tuple(fold(alias) for alias in intent.aliases)
    role_terms = (
        "chu tich",
        "pho chu tich",
        "thanh vien",
        "tong giam doc",
        "pho tong giam doc",
        "truong ban",
    )
    for cell in (cell.strip(" *") for cell in line.strip().strip("|").split("|")):
        folded_cell = fold(cell).strip()
        if not folded_cell or any(alias in folded_cell for alias in aliases):
            continue
        if any(term in folded_cell for term in role_terms):
            continue
        words = re.findall(r"[^\W\d_]+", cell, flags=re.UNICODE)
        organisation_terms = (
            "cong ty",
            "corporation",
            "company",
            "inc",
            "ltd",
            "limited",
            "jsc",
            "tnhh",
        )
        if any(
            re.search(rf"\b{re.escape(term)}\b", folded_cell)
            for term in organisation_terms
        ):
            continue
        description_terms = (
            "trach nhiem",
            "giam sat",
            "hoat dong",
            "quan ly",
            "bao cao",
            "thuc hien",
            "nhiem vu",
        )
        title_cased_name = 2 <= len(words) <= 7 and all(
            word[:1].isupper() for word in words
        )
        if title_cased_name and not any(
            term in folded_cell for term in description_terms
        ):
            return True
    return False


def _singleton_value_rows(lines: list[str], intent: QualitativeIntent) -> int:
    anchors = tuple(
        fold(alias) for alias in (intent.document_aliases or intent.aliases)
    )
    count = 0
    for line in lines:
        folded_line = fold(line)
        if not any(anchor in folded_line for anchor in anchors):
            continue
        values: list[str] = []
        if "|" in line:
            cells = [cell.strip(" *") for cell in line.strip().strip("|").split("|")]
            values = [cell for cell in cells[1:] if cell]
        elif ":" in line:
            values = [line.split(":", 1)[1].strip()]
        if not values:
            continue
        value = fold(" ".join(values))
        if intent.concept_id == "auditor" and not any(
            token in value
            for token in (
                "cong ty",
                "tnhh",
                "kpmg",
                "pwc",
                "deloitte",
                "ernst",
                "audit",
                "kiem toan",
            )
        ):
            continue
        if intent.concept_id == "legal_representative" and not re.search(
            r"\b(?:ong|ba|mr|mrs|ms)\b", value
        ):
            continue
        if intent.concept_id == "operating_licence" and not re.search(
            r"\d|\bgp\b|licen[cs]e", value
        ):
            continue
        if intent.concept_id == "registered_office" and len(value) < 5:
            continue
        count += 1
    return count


def _fallback_aliases(intent: QualitativeIntent, requested_aliases: tuple[str, ...]) -> tuple[str, ...]:
    if intent.concept_id == "registered_office" and requested_aliases:
        requested = fold(requested_aliases[0])
        if requested in {"dia chi", "address"}:
            return ("trụ sở", "tru so")
        if requested in {"tru so", "head office"}:
            return ("địa chỉ", "dia chi")
        if requested in {"giay phep", "license", "licence"}:
            return ("giấy phép", "giay phep")
    return intent.document_aliases or intent.aliases


def _safe_office_anchor(line: str) -> bool:
    return any(anchor in line for anchor in (
        "tru so chinh", "dia chi tru so", "dia chi dang ky", "dia chi cong ty",
        "registered office", "head office",
    ))


def _safe_document_anchor(line: str, intent: QualitativeIntent) -> bool:
    line = line.replace("*", "")
    anchors = tuple(fold(alias) for alias in intent.document_aliases)
    if any(anchor in line for anchor in anchors):
        return True
    if intent.concept_id == "subsidiaries":
        return bool(re.search(r"^\s*(?:#+\s*|\(?[a-z]\)?\s+)cong ty con\b", line))
    if intent.concept_id == "associates":
        return bool(re.search(r"^\s*(?:#+\s*|\(?[a-z]\)?\s+)cong ty lien ket\b", line))
    return False
