from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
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
from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt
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

    def answer(self, text: str, *, ticker: str, auth: AuthorizationContext, retrieval_filter: RetrievalFilter | None = None, concept_id: str | None = None) -> Answer:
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
    return is_supported_qualitative_request(text)


QUALITATIVE_ROUTE_MARKERS = tuple(
    dict.fromkeys(fold(alias) for intent in QUALITATIVE_INTENTS for alias in intent.aliases)
)


def qualitative_route_markers() -> tuple[str, ...]:
    return QUALITATIVE_ROUTE_MARKERS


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
