from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import date
from typing import Callable, Literal

from ai_chat.application.catalog import get_capability
from ai_chat.application.business_semantics import policy_for_concept, resolve_business_concept
from ai_chat.application.qualitative_documents import qualitative_route_markers, is_supported_qualitative_request
from ai_chat.application.relationship_roles import is_role_lookup_query, resolve_relationship_role
from ai_chat.application.education import looks_like_education_request, resolve_education
from ai_chat.domain.contracts import (
    CandidateRoute,
    ExecutionPlan,
    ExecutionStep,
    Obligation,
    ProbeResult,
    RouteId,
    TurnRequest,
)
from ai_chat.domain.intent import is_valuation_snapshot_request
from clawdata.financial_facts import METRICS, resolve_metric_keys

DOCUMENT_MARKERS = ("thuyết minh", "thuyet minh", "báo cáo tài chính", "bao cao tai chinh", "bctc", "financial statements", "notes to")
DOCUMENT_COORDINATE_MARKERS = ("dư nợ", "du no", "cho vay", "tiền mặt", "tien mat", "khoản phải thu", "khoan phai thu", "hàng tồn kho", "hang ton kho", "nợ xấu", "no xau", "dự phòng", "du phong", "tài sản cố định", "tai san co dinh", "vốn chủ sở hữu", "von chu so huu", "doanh thu thuần", "doanh thu thuan")
DOCUMENT_QUALITATIVE_MARKERS = qualitative_route_markers()
_FINANCIAL_DOCUMENT_TOPIC_IDS = frozenset({
    "loan_industry_breakdown", "borrower_companies",
    "lender_debt_ranking", "collateral_assets",
})
_TICKER_RE = re.compile(r"(?<!\w)([A-Za-z]{2,5})(?!\w)")
_NON_ISSUER_SYMBOLS = frozenset({
    "HOSE", "HNX", "UPCOM", "VNINDEX", "BCTC", "ROE", "ROA", "EPS", "EBIT",
    "EBITDA", "NIM", "NPL", "FVTPL", "OCI", "CEO", "CFO", "USD", "VND",
    "GDP", "CPI", "ETF", "NAV", "YTD", "FY", "PDF", "CAPEX", "OCF", "FCF",
})
_REGISTERED_METRIC_KEYS = frozenset(metric.key for metric in METRICS)

# A latest/current request is still semantically meaningful when it has a
# governed metric, facet, or qualitative topic.  The source adapter may make a
# bounded observation of the dated corpus in that case, but the freshness
# obligation stays unresolved until the publication date is proved.
_DISCOVERY_ALLOWED_UNRESOLVED = frozenset({"latest_period_unverified"})


def coerce_probe_result(
    value: object,
    *,
    exact_reason: str,
    none_reason: str = "no_evidence_found",
    unknown_reason: str = "discovery_not_run",
) -> ProbeResult:
    """Normalize legacy repository probe values at the routing boundary.

    Document and graph adapters historically returned ``bool | None``.  New
    bounded discovery adapters return :class:`ProbeResult`; accepting a small
    mapping as well keeps test doubles and integration adapters independent of
    dataclass construction while retaining a single status vocabulary.
    """
    if isinstance(value, ProbeResult):
        return value
    if isinstance(value, dict):
        raw_status = value.get("status")
        status = getattr(raw_status, "value", raw_status)
        if status in {"exact", "partial", "unknown", "none", "error"}:
            try:
                count = value.get("candidates_found")
                count = int(count) if count is not None else None
            except (TypeError, ValueError):
                count = None
            return ProbeResult(
                status=status,
                reason_code=str(value.get("reason_code") or "").strip(),
                discovery_attempted=bool(value.get("discovery_attempted", False)),
                candidates_found=count,
                corpus_snapshot=(
                    str(value.get("corpus_snapshot")).strip()
                    if value.get("corpus_snapshot") is not None
                    else None
                ),
            )
    # Legacy probes predate the typed discovery contract.  Their boolean
    # result is enough to preserve the old route state, but it does not prove
    # that a corpus search happened or that exactly one candidate was found.
    # Keep those fields empty so callers cannot publish a false search/count
    # assertion from an adapter that may only have checked capability.
    if value is True:
        return ProbeResult("exact", exact_reason, discovery_attempted=False)
    if value is False:
        return ProbeResult("none", "source_probe_negative", discovery_attempted=False)
    return ProbeResult("unknown", unknown_reason, discovery_attempted=False)


def _probe(
    callback: Callable[[Obligation], object] | None,
    obligation: Obligation,
    *,
    exact_reason: str,
    none_reason: str = "no_evidence_found",
    unknown_reason: str = "discovery_not_run",
) -> ProbeResult:
    if not callable(callback):
        return ProbeResult("unknown", unknown_reason, discovery_attempted=False)
    try:
        value = callback(obligation)
    except Exception:
        # A coverage probe is an observability boundary.  A source planner
        # failure must not be reported as an empty corpus or trigger an
        # unguarded document execution.
        return ProbeResult("error", "coverage_probe_error", discovery_attempted=False)
    result = coerce_probe_result(
        value,
        exact_reason=exact_reason,
        none_reason=none_reason,
        unknown_reason=unknown_reason,
    )
    if not result.reason_code:
        fallback = {
            "exact": exact_reason,
            "partial": "partial_evidence_found",
            "none": none_reason,
            "unknown": unknown_reason,
            "error": "coverage_probe_error",
        }[result.status]
        result = replace(result, reason_code=fallback)
    return result


def _requirements_block_routing(obligation: Obligation) -> bool:
    """Whether unresolved requirements make source discovery unsafe.

    Latest freshness is a publication constraint and may coexist with a
    bounded dated-corpus observation. All other unresolved identity or plan
    constraints remain a pre-retrieval stop.
    """
    requirements = obligation.requirements
    if requirements is None or not requirements.unresolved:
        return False
    if not requirements.applicable:
        return True
    return not set(requirements.unresolved).issubset(_DISCOVERY_ALLOWED_UNRESOLVED)


def _fold(value: str) -> str:
    translated = str(value).translate({0x0110: "D", 0x0111: "d"})
    return "".join(c for c in unicodedata.normalize("NFD", translated).casefold() if unicodedata.category(c) != "Mn")


def _financial_document_topics(text: str) -> tuple[str, ...]:
    """Read every closed document topic without making it a routing policy."""
    try:
        from ai_chat.application.financial_document_discovery import (
            classify_financial_document_topics,
        )
        raw_topics = classify_financial_document_topics(str(text or ""))
    except (ImportError, AttributeError, TypeError, ValueError):
        try:
            from ai_chat.application.financial_document_discovery import (
                classify_financial_document_request,
            )
            raw_topics = (classify_financial_document_request(str(text or "")),)
        except (ImportError, AttributeError, TypeError, ValueError):
            return ()
    if raw_topics is None or isinstance(raw_topics, (str, bytes)):
        raw_topics = (raw_topics,)
    values: list[str] = []
    for topic in raw_topics:
        value = getattr(topic, "value", topic)
        value = str(value or "").strip().casefold()
        if value in _FINANCIAL_DOCUMENT_TOPIC_IDS and value not in values:
            values.append(value)
    return tuple(values)


def _financial_document_topic(text: str) -> str | None:
    """Return one topic only; mixed clauses must be split before routing."""

    topics = _financial_document_topics(text)
    return topics[0] if len(topics) == 1 else None


def _financial_document_operation(topic: str | None) -> str:
    if not topic:
        return "coordinate"
    try:
        from ai_chat.application.financial_document_discovery import topic_spec
        spec = topic_spec(topic)
        if spec is not None:
            return str(spec.operation)
    except (ImportError, AttributeError, TypeError, ValueError):
        pass
    return {
        "loan_industry_breakdown": "breakdown",
        "borrower_companies": "list",
        "lender_debt_ranking": "ranking",
        "collateral_assets": "list",
    }.get(topic, "coordinate")


class InputNormalizer:
    def __init__(self, universe: Callable[[], set[str]] | set[str] | None = None, *, legacy_uppercase: bool = False, preserve_uncovered: bool = False):
        # Production must inject the live company universe.  An empty fallback
        # intentionally resolves only explicit request.ticker values and does
        # not guess lowercase words from a hardcoded symbol list.
        self._universe = universe or ()
        self._legacy_uppercase = legacy_uppercase
        self._preserve_uncovered = preserve_uncovered

    def text(self, value: str) -> str:
        return " ".join(str(value or "").strip().split())

    def tickers(self, value: str) -> tuple[str, ...]:
        text = self.text(value)
        uncovered = set()
        if self._preserve_uncovered:
            for match in _TICKER_RE.finditer(text):
                token = match.group(1)
                prefix = _fold(text[:match.start()])
                suffix = _fold(text[match.end():])
                explicit_position = (
                    match.start() == 0 and not text.isupper()
                    or re.search(r"\b(?:cua|ma|phieu|ctck|ty)\s+$", prefix)
                    or re.search(r"(?:,|\bva)\s*$", prefix)
                    or re.match(r"\s*(?:,|va\b)", suffix)
                )
                if token.isupper() and len(token) == 3 and explicit_position:
                    uncovered.add(token)
        matches = tuple(dict.fromkeys(
            m.group(1) for m in _TICKER_RE.finditer(text)
            # TRA is a valid symbol, but the verb phrase "tra cứu" is not an
            # issuer mention. Filter the occurrence, never the whole symbol.
            if not (m.group(1).casefold() == "tra" and re.match(r"\s+(?:cứu|cuu)\b", text[m.end():], re.IGNORECASE))
        ))
        universe = self._known_universe()
        return tuple(dict.fromkeys(token.upper() for token in matches
            if token.upper() not in _NON_ISSUER_SYMBOLS and (
                token.upper() in universe or (self._legacy_uppercase and token.isupper())
                # Retain explicitly written symbol candidates as requested
                # entities, not as proof that a company or its data exists.
                or token in uncovered)))

    def _known_universe(self) -> set[str]:
        try:
            source = self._universe() if callable(self._universe) else self._universe
        except Exception:
            # Universe lookup is an optional enrichment; never turn a normal
            # chat request into a 500 when the backing symbol DB is unavailable.
            source = ()
        return {str(item).upper() for item in (source or ())}


class EntityResolver:
    def __init__(self, universe: Callable[[], set[str]] | set[str] | None = None, *, legacy_uppercase: bool = False, preserve_uncovered: bool = False):
        self.normalizer = InputNormalizer(universe, legacy_uppercase=legacy_uppercase, preserve_uncovered=preserve_uncovered)

    def resolve_tickers(self, text: str, explicit: str | None = None) -> tuple[str, ...]:
        values = ((explicit,) if explicit else ()) + self.normalizer.tickers(text)
        return tuple(dict.fromkeys(str(value).upper() for value in values if value and str(value).upper() not in _NON_ISSUER_SYMBOLS))


class ObligationCompiler:
    @staticmethod
    def _g2_two_role_lookup(text: str, tickers: tuple[str, ...], predicates: tuple[str, ...], operation: str) -> bool:
        """Gate the one supported same-issuer, point-dated two-role lookup.

        This compiler repair is available only in the disposable G2 UI profile.
        It deliberately declines broad rosters, counts, current-role claims,
        multiple issuers, and ambiguous/multiple dates.
        """
        try:
            from django.conf import settings

            if not getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                return False
        except Exception:
            return False
        if set(predicates) != {"HAS_EXECUTIVE", "HAS_CHIEF_ACCOUNTANT"} or operation != "lookup":
            return False
        if len(tuple(dict.fromkeys(str(ticker).upper() for ticker in tickers if ticker))) != 1:
            return False

        folded = _fold(text)
        # Require an explicit observation-day frame. A publication/knowledge
        # cutoff or an undated/current query is not interchangeable with it.
        if not any(marker in folded for marker in ("tai ngay", "vao ngay", "as of", "on date")):
            return False
        if any(marker in folded for marker in (
            "hien tai", "hien nay", "bay gio", "moi nhat", "current", "today", "currently",
            "known as of", "as known", "duoc biet den", "cong bo den", "published as of",
        )):
            return False
        if not re.search(r"\b(?:va|and)\b", folded) or not re.search(r"\b(?:ai|who)\b", folded):
            return False

        # This slice supports a general-director title plus chief accountant,
        # not deputy/director variants or a third relation hidden in the text.
        if not any(term in folded for term in ("tong giam doc", "general director", "chief executive", "ceo")):
            return False
        if any(term in folded for term in ("pho tong giam doc", "pho tgd", "pho ceo", "deputy general director", "deputy ceo")):
            return False
        if not any(term in folded for term in ("ke toan truong", "chief accountant")):
            return False

        day_patterns = (
            r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)",
            r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)",
        )
        matches = [match for pattern in day_patterns for match in re.finditer(pattern, text)]
        if len(matches) != 1:
            return False
        match = matches[0]
        try:
            if match.re.pattern == day_patterns[0]:
                date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            else:
                date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
        except ValueError:
            return False
        return True

    def compile(self, request: TurnRequest, *, tickers: tuple[str, ...] = ()) -> tuple[Obligation, ...]:
        text, lowered = request.text.strip(), _fold(request.text)
        obligations: list[Obligation] = []
        relation_predicates = self._relationship_predicates(lowered)
        if not relation_predicates:
            relation_predicates = self._context_relationship_predicates(request)
        curated_education = bool(looks_like_education_request(text) and resolve_education(text, request.locale).topic_ids)
        if not relation_predicates and (curated_education or any(
            token in lowered for token in ("la gi", "what is", "define", "dinh nghia")
        )):
            obligations.append(Obligation("education-1", "education", concept_id=self._concept(lowered), operation="define", query_text=text))
            if curated_education and not tickers and not self._looks_document(lowered):
                return tuple(obligations)
        corporate = any(token in lowered for token in ("co tuc", "cổ tức", "corporate action", "chia co tuc", "quyen mua", "phat hanh"))
        if corporate and 'dividends_paid' in resolve_metric_keys(None, user_message=text)[0] and any(
            marker in lowered for marker in ('bao cao', 'bctc', 'luu chuyen tien', 'cash flow', 'financial statement')
        ):
            corporate = False
        if corporate:
            actions = ("cash_dividend", "stock_dividend") if any(token in lowered for token in ("co tuc", "cổ tức")) else ()
            obligations.append(Obligation("corporate-action-1", "corporate_action", tickers, operation="history", evidence_requirement="structured", action_types=actions, fetch_all=any(token in lowered for token in ("toan bo", "toàn bộ", "lich su", "lịch sử")), query_text=text))
        document_topics = _financial_document_topics(text)
        document_topic = document_topics[0] if len(document_topics) == 1 else None
        # A bounded document topic is a stronger identity than the broad
        # ``loans`` business alias.  Retain the finite topic id so the source
        # adapter can choose the correct table/direction and validation can
        # reject an unrelated aggregate loan value.
        concept = document_topic or (None if document_topics else self._concept(lowered))
        # Source words express user context, not an unconditional route.  The
        # governed concept policy decides whether a BCTC can directly answer
        # the concept or is only supporting evidence.
        policy = policy_for_concept(concept)
        document_obligation = (bool(document_topics) or self._looks_document(lowered)) and (
            policy is None or policy.document_answer_supported
        )
        margin_fact = (
            resolve_metric_keys(None, user_message=text)[0] == ["margin_lending"]
            and not is_supported_qualitative_request(text)
            and not any(cue in lowered for cue in ("gia tri hop ly", "fair value", "chinh sach", "tai san dam bao", "tai san bao dam"))
        )
        if margin_fact:
            concept = "margin_lending"
            document_obligation = False
        if not corporate and relation_predicates:
            operation = self._relationship_operation(lowered, relation_predicates)
            if self._g2_two_role_lookup(text, tickers, relation_predicates, operation):
                # Keep the two source predicates as independent obligations;
                # the existing execution-plan path executes each step and
                # merges only their separately verified claims and receipts.
                obligations.extend((
                    Obligation(
                        "relationship-qt02",
                        "relationship",
                        tickers,
                        concept_id="relationship_graph",
                        period=self._period(text),
                        operation="lookup",
                        evidence_requirement="any_authoritative",
                        query_text=text,
                        relation_predicates=("HAS_EXECUTIVE",),
                    ),
                    Obligation(
                        "relationship-qt05",
                        "relationship",
                        tickers,
                        concept_id="relationship_graph",
                        period=self._period(text),
                        operation="lookup",
                        evidence_requirement="any_authoritative",
                        query_text=text,
                        relation_predicates=("HAS_CHIEF_ACCOUNTANT",),
                    ),
                ))
            else:
                obligations.append(Obligation(
                    "relationship-1",
                    "relationship",
                    tickers,
                    concept_id="relationship_graph",
                    period=self._period(text),
                    operation=operation,
                    evidence_requirement="any_authoritative",
                    fetch_all=operation in {"complete_set", "set_intersection", "set_difference", "count_compare", "temporal_diff"},
                    query_text=text,
                    relation_predicates=relation_predicates,
                ))
        elif not corporate and (margin_fact or self._looks_structured(lowered)) and not document_obligation:
            obligations.append(Obligation("structured-1", "structured_fact", tickers, concept_id=concept, evidence_requirement="structured", query_text=text))
        if document_obligation and not relation_predicates:
            # Mixed document clauses are independent deliverables.  Emit one
            # typed obligation per closed topic so a borrower table cannot be
            # reused as a lender ranking (or vice versa).
            topics = document_topics or (None,)
            for index, topic in enumerate(topics, 1):
                obligations.append(Obligation(
                    f"document-{index}",
                    "document_fact",
                    tickers,
                    concept_id=topic or concept,
                    operation=_financial_document_operation(topic),
                    evidence_requirement="document",
                    period=self._period(text),
                    query_text=text,
                ))
        elif relation_predicates and self._requires_relationship_document_fusion(lowered):
            obligations.append(Obligation(
                "document-1",
                "document_fact",
                tickers,
                concept_id=concept,
                operation=_financial_document_operation(document_topic),
                evidence_requirement="document",
                period=self._period(text),
                query_text=text,
            ))
        if not obligations:
            obligations.append(Obligation("structured-1", "structured_fact", tickers, evidence_requirement="structured", query_text=text))
        return tuple(obligations)

    @staticmethod
    def _relationship_predicates(lowered: str) -> tuple[str, ...]:
        markers = (
            ("HAS_BOARD_MEMBER", ("hoi dong quan tri", "hdqt", "board of directors")),
            ("HAS_EXECUTIVE", ("ban tong giam doc", "ban dieu hanh", "tong giam doc", "executive management", "ceo")),
            ("HAS_SUBSIDIARY", ("cong ty con", "cty con", "subsidiary", "subsidiaries")),
            ("HAS_ASSOCIATE", ("cong ty lien ket", "cty lien ket", "cong ty lien doanh", "cty lien doanh", "lien doanh lien ket", "associate", "joint venture")),
        )
        try:
            from django.conf import settings

            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                markers = (*markers, ("HAS_CHIEF_ACCOUNTANT", ("ke toan truong", "chief accountant")))
        except Exception:
            pass
        direct = tuple(
            predicate
            for predicate, aliases in markers
            if any(alias in lowered for alias in aliases)
        )
        if direct:
            return direct
        role = resolve_relationship_role(lowered)
        if role is not None and is_role_lookup_query(lowered):
            return role.predicates
        if any(term in lowered for term in ("giu vai tro gi", "dang giu vai tro", "vai tro gi tai")):
            return "HAS_BOARD_MEMBER", "HAS_EXECUTIVE"
        if (
            "quan he giua" in lowered
            and any(term in lowered for term in ("phan loai", "cong ty con", "lien ket"))
        ) or any(term in lowered for term in (
            "xep don vi nay vao nhom nao",
            "xep cong ty nay vao nhom nao",
            "quyen bieu quyet",
        )):
            return "HAS_SUBSIDIARY", "HAS_ASSOCIATE"
        if "co cau dieu hanh" in lowered:
            return "HAS_EXECUTIVE",
        return ()

    @staticmethod
    def _requires_relationship_document_fusion(lowered: str) -> bool:
        return any(term in lowered for term in (
            "phan loai",
            "xep don vi nay vao nhom nao",
            "xep cong ty nay vao nhom nao",
            "quyen bieu quyet",
            "ngay lap bao cao",
            "theo thuyet minh",
        ))

    @staticmethod
    def _context_relationship_predicates(request: TurnRequest) -> tuple[str, ...]:
        context = request.context if isinstance(request.context, dict) else {}
        if context.get("capability_id") != "relationship_graph":
            return ()
        allowed = {"HAS_BOARD_MEMBER", "HAS_EXECUTIVE", "HAS_SUBSIDIARY", "HAS_ASSOCIATE"}
        try:
            from django.conf import settings

            if getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False):
                allowed.add("HAS_CHIEF_ACCOUNTANT")
        except Exception:
            pass
        predicates: list[str] = []
        for claim in context.get("claims") or ():
            value = str(claim.get("predicate") or "") if isinstance(claim, dict) else ""
            for candidate in value.replace("&", " ").split():
                if candidate in allowed and candidate not in predicates:
                    predicates.append(candidate)
        return tuple(predicates)

    @staticmethod
    def _relationship_operation(lowered: str, predicates: tuple[str, ...]) -> str:
        if (
            any(term in lowered for term in ("khong dong thoi", "ngoai tru", "ngoai ra tru", "set difference"))
            or re.search(r"(?:^| )tru(?: |$)", lowered) is not None
        ):
            return "set_difference"
        if len(predicates) > 1 and any(
            term in lowered for term in ("dong thoi", "vua", "giao nhau", "both", "intersection")
        ):
            return "set_intersection"
        if any(term in lowered for term in ("nhieu hon", "bao nhieu nguoi", "bao nhieu cong ty", "dem", "count")):
            return "count_compare" if len(predicates) > 1 else "count"
        if any(term in lowered for term in ("thay doi", "phan biet", "bo nhiem", "mien nhiem", "tu nhiem", "gia nhap", "roi hdqt")):
            return "temporal_diff"
        if any(term in lowered for term in (
            "toan bo", "day du", "danh sach", "liet ke", "gom nhung ai",
            "co nhung ai", "co nhung cong ty", "co nhung cty", "tach truc tiep",
            "cac cong ty con", "nhung cong ty con", "cac cong ty lien ket",
            "nhung cong ty lien ket",
            "complete list", "all subsidiaries",
        )):
            return "complete_set"
        return "lookup"

    @staticmethod
    def _looks_document(lowered: str) -> bool:
        if _financial_document_topics(lowered):
            return True
        explicit = any(marker in lowered for marker in DOCUMENT_MARKERS)
        coordinate = any(marker in lowered for marker in DOCUMENT_COORDINATE_MARKERS)
        qualitative = any(marker in lowered for marker in DOCUMENT_QUALITATIVE_MARKERS) and is_supported_qualitative_request(lowered)
        has_period = bool(re.search(r"\b(?:20\d{2}|q[1-4]|quy\s*[1-4]|\d{1,2}[/-]\d{1,2}[/-]\d{4})\b", lowered))
        return explicit or qualitative or (coordinate and has_period)

    @staticmethod
    def _looks_structured(lowered: str) -> bool:
        return is_valuation_snapshot_request(lowered) or any(token in lowered for token in (
            "roe", "roa", "p/e", "pe", "p/b", "lnst", "loi nhuan sau thue",
            "doanh thu", "net income", "eps",
        ))

    @staticmethod
    def _concept(lowered: str) -> str | None:
        policy = resolve_business_concept(lowered)
        if policy is not None:
            metrics = resolve_metric_keys(None, user_message=lowered)[0]
            if policy.concept_id in _REGISTERED_METRIC_KEYS and len(metrics) == 1:
                return metrics[0]
            return policy.concept_id
        if is_valuation_snapshot_request(lowered):
            return "valuation_snapshot"
        return None

    @staticmethod
    def _period(text: str) -> str | None:
        match = re.search(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{4}|20\d{2})\b", text)
        return match.group(1) if match else None


class CoverageResolver:
    def __init__(
        self,
        document_probe: Callable[[Obligation], object] | None = None,
        corpus_snapshot: str | None = None,
        *,
        structured_probe: Callable[[Obligation], object] | None = None,
        relationship_probe: Callable[[Obligation], object] | None = None,
    ):
        self.document_probe = document_probe
        self.structured_probe = structured_probe
        self.relationship_probe = relationship_probe
        self.corpus_snapshot = corpus_snapshot

    def candidates(self, obligation: Obligation) -> tuple[CandidateRoute, ...]:
        required = obligation.requirements
        if _requirements_block_routing(obligation):
            route, capability = ('R3', 'relationship_graph') if obligation.kind == 'relationship' else ('R2', 'document_explanation') if obligation.kind == 'document_fact' else ('R1', 'financial_fact')
            # Preserve the specific request/plan reason so execution and the
            # final answer can distinguish an unresolved identity from an
            # unsupported operation or an empty source.
            reason = next(
                (
                    value for value in (required.unresolved if required else ())
                    if value != "latest_period_unverified"
                ),
                "requirements_unresolved",
            )
            return (CandidateRoute(obligation.obligation_id, route, capability, 'none', 0.0, reason),)
        if obligation.kind == 'comparison' and not obligation.entities:
            return (CandidateRoute(obligation.obligation_id, 'R1', 'financial_fact', 'none', 0.0, 'missing_input_entity'),)
        if obligation.kind == "document_fact":
            result = _probe(
                self.document_probe,
                obligation,
                exact_reason="document_coordinate_coverage",
            )
            state = result.status
            if state == 'exact' and required and required.qualitative_concept:
                state = 'partial'
            return (CandidateRoute(
                obligation.obligation_id,
                "R2",
                "document_explanation",
                state,
                1.0 if state == "exact" else 0.9 if state == "partial" else 0.35 if state == "unknown" else 0.0,
                result.reason_code,
                result.corpus_snapshot or self.corpus_snapshot,
            ),)
        if obligation.kind == "research":
            return (CandidateRoute(obligation.obligation_id, "R4", "directional_outlook", "none", 0.0, "runtime_gated"),)
        if obligation.kind == "relationship":
            graph_result = _probe(
                self.relationship_probe,
                obligation,
                exact_reason="graph_relation_covered",
            )
            graph_state = graph_result.status
            candidates = [CandidateRoute(
                obligation.obligation_id,
                "R3",
                "relationship_graph",
                graph_state,
                1.0 if graph_state == "exact" else 0.35 if graph_state == "unknown" else 0.0,
                graph_result.reason_code,
                graph_result.corpus_snapshot or self.corpus_snapshot,
            )]
            if self.document_probe is not None:
                document_result = _probe(
                    self.document_probe,
                    replace(
                        obligation,
                        kind="document_fact",
                        concept_id=None,
                        operation="coordinate",
                        evidence_requirement="document",
                    ),
                    exact_reason="relationship_document_fallback_covered",
                )
                document_state = document_result.status
                if document_state == 'exact' and required and required.qualitative_concept:
                    document_state = 'partial'
                candidates.append(CandidateRoute(
                    obligation.obligation_id,
                    "R2",
                    "document_explanation",
                    document_state,
                    0.85 if document_state in {'exact', 'partial'} else 0.45 if document_state == "unknown" else 0.0,
                    document_result.reason_code,
                    document_result.corpus_snapshot or self.corpus_snapshot,
                ))
            return tuple(candidates)
        concept_policy = policy_for_concept(obligation.concept_id)
        capability = (
            "corporate_action_history"
            if obligation.kind == "corporate_action"
            else "stable_education"
            if obligation.kind == "education"
            else concept_policy.capability_id
            if obligation.kind == "structured_fact" and concept_policy is not None
            else "financial_fact"
        )
        if obligation.kind not in {"structured_fact", "comparison"}:
            return (CandidateRoute(obligation.obligation_id, "R1", capability, "exact", 1.0, "structured_capability_coverage"),)
        # Without an injected structured catalog probe, preserve the legacy
        # deterministic contract. Production adapters inject the real probe.
        # The injected financial-fact probe only knows statement metrics.  A
        # governed R1 concept owned by another deterministic repository (for
        # example market-cap -> valuation_snapshot) is still valid R1
        # capability coverage; row availability is decided by that handler.
        structured_result = (
            ProbeResult("exact", "structured_capability_coverage", discovery_attempted=False)
            if concept_policy is not None
            and concept_policy.primary_route == "R1"
            and concept_policy.capability_id != "financial_fact"
            # A missing structured probe is the legacy capability contract:
            # the deterministic R1 handler remains eligible and decides row
            # availability during execution.  Only an injected probe can
            # report ``unknown``/``none`` here.
            else (
                ProbeResult("exact", "structured_capability_coverage", discovery_attempted=False)
                if self.structured_probe is None
                else _probe(
                    self.structured_probe,
                    obligation,
                    exact_reason="structured_metric_covered",
                )
            )
        )
        structured_state = structured_result.status
        candidates = [CandidateRoute(
            obligation.obligation_id,
            "R1",
            capability,
            structured_state,
            1.0 if structured_state == "exact" else 0.35 if structured_state == "unknown" else 0.0,
            structured_result.reason_code,
            structured_result.corpus_snapshot,
        )]
        if (
            structured_state != "exact"
            and self.document_probe is not None
            and (concept_policy is None or concept_policy.document_answer_supported)
        ):
            document_obligation = replace(
                obligation,
                kind="document_fact",
                evidence_requirement="document",
                operation="coordinate",
            )
            document_result = _probe(
                self.document_probe,
                document_obligation,
                exact_reason="document_fallback_covered",
            )
            document_state = document_result.status
            candidates.append(CandidateRoute(
                obligation.obligation_id,
                "R2",
                "document_explanation",
                document_state,
                0.9 if document_state == "exact" else 0.45 if document_state == "unknown" else 0.0,
                document_result.reason_code,
                document_result.corpus_snapshot or self.corpus_snapshot,
            ))
        return tuple(candidates)


@dataclass(frozen=True)
class RouteDecision:
    route_id: RouteId
    capability_id: str | None
    reason: str
    mode: Literal["automatic", "explicit"]
    requires_ticker: bool = False
    execution_plan: ExecutionPlan | None = None


class AutomaticRoutePlanner:
    def __init__(self, coverage_resolver: CoverageResolver | None = None):
        self.coverage, self.compiler, self.entities = coverage_resolver or CoverageResolver(), ObligationCompiler(), EntityResolver()

    def plan(
        self,
        request: TurnRequest,
        *,
        has_ticker: bool,
        obligations_override: tuple[Obligation, ...] | None = None,
    ) -> RouteDecision:
        if request.capability_id:
            descriptor = get_capability(request.capability_id)
            route_id = descriptor.release_train if descriptor else "R1"
            if obligations_override and request.capability_id in {
                "document_explanation", "financial_fact", "financial_ratio", "cash_flow", "comparison",
            }:
                obligations = tuple(item for item in obligations_override if item.kind != "education")
                candidates = tuple(
                    CandidateRoute(item.obligation_id, route_id, request.capability_id, "unknown", 0.9, "explicit_capability")
                    for item in obligations
                )
                if route_id == "R2":
                    candidates = tuple(
                        next((candidate for candidate in self.coverage.candidates(item) if candidate.route_id == "R2"), fallback)
                        for item, fallback in zip(obligations, candidates)
                    )
                plan = ExecutionPlan(
                    "request-execution/v3", "explicit_debug", obligations,
                    tuple(ExecutionStep(f"step-{index}", item.obligation_id, route_id, request.capability_id) for index, item in enumerate(obligations, 1)),
                    candidates, confidence=0.9, corpus_snapshot=self.coverage.corpus_snapshot,
                )
                return RouteDecision(route_id, request.capability_id, "explicit_capability", "explicit", not has_ticker, plan)
            if request.capability_id == "document_explanation":
                obligations = self.compiler.compile(request, tickers=self.entities.resolve_tickers(request.text, request.ticker))
                document = next((item for item in obligations if item.kind == "document_fact"), Obligation("document-1", "document_fact", self.entities.resolve_tickers(request.text, request.ticker), operation="coordinate", evidence_requirement="document"))
                candidate = self.coverage.candidates(document)[0]
                plan = ExecutionPlan("coverage-first-v1", "explicit_debug", (document,), (ExecutionStep("step-1", document.obligation_id, "R2", "document_explanation"),), (candidate,), confidence=0.9, corpus_snapshot=self.coverage.corpus_snapshot)
                return RouteDecision(route_id, request.capability_id, "explicit_capability", "explicit", not has_ticker, plan)
            if route_id in {"R3", "R4"}:
                compiled = self.compiler.compile(
                    request,
                    tickers=self.entities.resolve_tickers(request.text, request.ticker),
                )
                obligation = next(
                    (
                        item for item in compiled
                        if item.kind == ("research" if route_id == "R4" else "relationship")
                    ),
                    Obligation("gated-1", "research" if route_id == "R4" else "relationship"),
                )
                candidate = next(
                    (
                        item for item in self.coverage.candidates(obligation)
                        if item.route_id == route_id
                    ),
                    CandidateRoute(obligation.obligation_id, route_id, request.capability_id, "none", 0.0, "runtime_gated"),
                )
                plan = ExecutionPlan("coverage-first-v2", "explicit_debug", (obligation,), (ExecutionStep("step-1", obligation.obligation_id, route_id, request.capability_id),), (candidate,), confidence=candidate.authority_score)
                return RouteDecision(route_id, request.capability_id, "runtime_gated", "explicit", False, plan)
            return RouteDecision(route_id, request.capability_id, "explicit_capability", "explicit", False)
        tickers = self.entities.resolve_tickers(request.text, request.ticker)
        obligations = obligations_override or self.compiler.compile(request, tickers=tickers)
        candidates = tuple(candidate for obligation in obligations for candidate in self.coverage.candidates(obligation))
        coverage_rank = {"exact": 4, "partial": 3, "unknown": 2, "none": 1, "error": 0}
        selected = tuple(
            max(
                (candidate for candidate in candidates if candidate.obligation_id == obligation.obligation_id),
                key=lambda candidate: (coverage_rank[candidate.coverage], candidate.authority_score),
            )
            for obligation in obligations
        )
        clarification = "Cần mã cổ phiếu cụ thể để xác định tài liệu cần tra cứu." if any(c.route_id == "R2" for c in selected) and not has_ticker else None
        steps = tuple(ExecutionStep(f"step-{index}", obligation.obligation_id, candidate.route_id, candidate.capability_id) for index, (obligation, candidate) in enumerate(zip(obligations, selected), 1))
        plan = ExecutionPlan("coverage-first-v2", "automatic", obligations, steps, candidates, clarification, min((candidate.authority_score for candidate in selected), default=0.0), corpus_snapshot=self.coverage.corpus_snapshot)
        first = next((candidate for candidate in selected if candidate.route_id == "R2"), selected[0])
        return RouteDecision(first.route_id, first.capability_id, first.reason_code, "automatic", clarification is not None, plan)


automatic_route_planner = AutomaticRoutePlanner()


def has_document_obligation(text: str) -> bool:
    return ObligationCompiler._looks_document(_fold(text))
