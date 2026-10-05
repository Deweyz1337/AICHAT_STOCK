"""Small, deterministic registry for document questions without table coordinates.

The normal financial note planner is intentionally coordinate oriented: it
needs a metric, a row, and a column before it can select one typed cell.  A
few useful questions are document searches instead.  They ask for a bounded
set of observations (for example, a loan table by industry or named
collateral) and must be admitted to the page/table evidence path before a
coordinate exists.

This module only classifies those questions and describes their retrieval
aliases.  It does not infer values and it does not turn a lexical hit into a
claim.  The extractive adapter owns the source guards and completeness rules.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from decimal import Decimal, InvalidOperation
from typing import Any


class FinancialDocumentTopic(StrEnum):
    """Supported bounded financial-document discovery families."""

    LOAN_INDUSTRY_BREAKDOWN = "loan_industry_breakdown"
    BORROWER_COMPANIES = "borrower_companies"
    LENDER_DEBT_RANKING = "lender_debt_ranking"
    COLLATERAL_ASSETS = "collateral_assets"


@dataclass(frozen=True)
class FinancialDocumentTopicSpec:
    topic: FinancialDocumentTopic
    search_aliases: tuple[str, ...]
    operation: str
    required_fields: tuple[str, ...]


@dataclass(frozen=True)
class FinancialDocumentObservation:
    """One bounded, source-shaped observation from a note/page block.

    ``facts`` intentionally contain only values that are explicit in the
    selected source block.  The adapter may publish them as observed claims,
    but it must use ``complete`` before deriving a ranking or a complete list.
    """

    topic: FinancialDocumentTopic
    quote: str
    facts: tuple[dict[str, Any], ...] = ()
    direct: bool = False
    complete: bool = False
    supports_requested_fields: bool = False
    relationship_direction: str | None = None
    reason: str = ""
    score: int = 0


# This is a semantic stop, not a retrieval topic.  The current bounded
# document adapters do not expose a source-backed relation for an issuer's
# deposit held at a named bank, so that request must never inherit an
# ownership/loan observation merely because a bank ticker was mentioned.
DEPOSIT_AT_BANK_UNSUPPORTED_REASON = "deposit_at_bank_unsupported"
DEPOSIT_REQUEST_ASSET_AT_BANK = "asset_at_bank"
DEPOSIT_REQUEST_CUSTOMER_LIABILITY = "customer_liability"


_TOPIC_SPECS: dict[FinancialDocumentTopic, FinancialDocumentTopicSpec] = {
    FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN: FinancialDocumentTopicSpec(
        FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN,
        (
            "phân tích dư nợ cho vay theo ngành",
            "dư nợ cho vay theo ngành",
            "phân tích dư nợ theo ngành nghề kinh doanh",
            "dư nợ theo ngành nghề kinh doanh",
            "cho vay theo ngành nghề",
            "dư nợ theo ngành",
            "loan portfolio by industry",
        ),
        "breakdown",
        ("industry", "amount", "percentage"),
    ),
    FinancialDocumentTopic.BORROWER_COMPANIES: FinancialDocumentTopicSpec(
        FinancialDocumentTopic.BORROWER_COMPANIES,
        (
            "cho các công ty bất động sản vay",
            "công ty bất động sản vay vốn",
            "khách hàng bất động sản",
            "cho vay khách hàng",
            "borrower real estate companies",
        ),
        "list",
        ("borrower", "industry", "lender_to_borrower"),
    ),
    FinancialDocumentTopic.LENDER_DEBT_RANKING: FinancialDocumentTopicSpec(
        FinancialDocumentTopic.LENDER_DEBT_RANKING,
        (
            "vay ngân hàng",
            "ngân hàng cho vay",
            "dư nợ theo ngân hàng",
            "các khoản vay ngân hàng",
            "bank lenders debt",
        ),
        "ranking",
        ("lender", "amount", "complete_set"),
    ),
    FinancialDocumentTopic.COLLATERAL_ASSETS: FinancialDocumentTopicSpec(
        FinancialDocumentTopic.COLLATERAL_ASSETS,
        (
            "tài sản bảo đảm",
            "tài sản thế chấp",
            "dự án thế chấp",
            "tài sản cầm cố",
            "collateral assets",
        ),
        "list",
        ("asset_or_project", "collateral_relationship"),
    ),
}


_COLLATERAL_TERMS = (
    "tai san bao dam",
    "tai san the chap",
    "tai san cam co",
    "the chap",
    "bao dam khoan vay",
    "collateral",
    "pledged",
    "security assets",
)
_ASSET_TERMS = (
    "tai san",
    "du an",
    "bat dong san",
    "quyen su dung dat",
    "property",
    "project",
)
_LOAN_TERMS = (
    "cho vay",
    "du no",
    " vay ",
    "vay",
    "vay von",
    "khoan vay",
    "tin dung",
    "loans",
    "borrower",
    "borrowing",
    "debt",
)
_INDUSTRY_TERMS = (
    "nganh",
    "nganh nghe",
    "linh vuc",
    "sector",
    "industry",
)
# A row-label header containing ``ngành`` is not enough to identify a loan
# table.  Investment schedules use the same word (for example, ``Ngành kinh
# doanh`` next to ``Tỷ lệ vốn góp`` and ``Giá gốc``).  Keep this source cue
# deliberately narrow; a generic ``vay`` mention can come from an unrelated
# paragraph in the same extracted chunk.
_INDUSTRY_LOAN_SOURCE_TERMS = (
    "cho vay",
    "du no",
    "tin dung",
    "loan",
    "lending",
    "credit",
)
_COMPANY_TERMS = (
    "cong ty",
    "doanh nghiep",
    "khach hang",
    "company",
    "companies",
    "client",
)
_BANK_TERMS = (
    "ngan hang",
    "bank",
    "lender",
    "credit institution",
)
_RANKING_TERMS = (
    "nhieu nhat",
    "lon nhat",
    "cao nhat",
    "top",
    "xep hang",
    "xep han",
    "ranking",
    "maximum",
    "max",
)
_REAL_ESTATE_TERMS = (
    "bat dong san",
    "bds",
    "real estate",
    "property developer",
)

_DEPOSIT_TERMS = (
    "tien gui",
    "gui tien",
    "term deposit",
    "term deposits",
    "deposit",
    "deposits",
)
_DEPOSIT_LIABILITY_TERMS = (
    "tien gui khach hang",
    "tien gui cua khach hang",
    "tien gui nha dau tu",
    "tien gui cua nha dau tu",
    "customer deposit",
    "customer deposits",
    "investor deposit",
    "investor deposits",
    "depositor",
)
_DEPOSIT_BANK_TERMS = (
    "ngan hang",
    "bank",
    "credit institution",
    "central bank",
)


@dataclass(frozen=True)
class RelationLenderAliasSet:
    """A small identity registry used only to seed relation discovery.

    The registry deliberately keeps short initials out of the search aliases.
    ``MB`` is a useful human shorthand, but searching it by itself also finds
    unrelated initials in a financial report.  A caller can therefore resolve
    the stable ticker ``MBB`` or a full bank name without turning arbitrary
    text into a bank anchor.
    """

    key: str
    canonical_name: str
    aliases: tuple[str, ...]


_RELATION_LENDER_REGISTRY: tuple[RelationLenderAliasSet, ...] = (
    RelationLenderAliasSet(
        "MBB",
        "Ngân hàng TMCP Quân Đội",
        (
            "Ngân hàng TMCP Quân Đội",
            "Ngân hàng Thương mại Cổ phần Quân Đội",
            "Ngân hàng Quân Đội",
            "MBB",
            "MB Bank",
        ),
    ),
    RelationLenderAliasSet(
        "VPB",
        "Ngân hàng TMCP Việt Nam Thịnh Vượng",
        (
            "Ngân hàng TMCP Việt Nam Thịnh Vượng",
            "Ngân hàng Việt Nam Thịnh Vượng",
            "VPBank",
            "VPB",
        ),
    ),
)


def _alias_occurs(value: str, alias: str) -> bool:
    folded_value = fold(value)
    folded_alias = fold(alias)
    if not folded_value or not folded_alias:
        return False
    pattern = re.escape(folded_alias).replace(r"\ ", r"\s+")
    return bool(re.search(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", folded_value))


def _relation_identity_matches(raw_identity: str, entry: RelationLenderAliasSet) -> bool:
    """Match one explicit lender identity without consulting free text."""

    compact_identity = fold(raw_identity).replace(" ", "").upper()
    if compact_identity == entry.key:
        return True
    compact_aliases = {
        fold(alias).replace(" ", "").upper()
        for alias in entry.aliases
        if len(fold(alias).replace(" ", "")) >= 3
    }
    return compact_identity in compact_aliases


def relation_lender_aliases(query: str = "", ticker: str | None = None) -> tuple[str, ...]:
    """Resolve a known lender into safe, bounded lexical aliases.

    This is an identity lookup, not a success path.  Unknown lender names
    return no aliases so the relation adapter can report an explicit bounded
    limitation instead of broadening a search to every bank mention.
    """

    raw_ticker = str(ticker or "").strip().upper()
    if raw_ticker:
        # An explicit accepted identity is authoritative.  Do not let a
        # second bank name in paraphrased request text widen the alias set,
        # and fail closed for an unrecognised/too-short identity.
        matches = [entry for entry in _RELATION_LENDER_REGISTRY if _relation_identity_matches(raw_ticker, entry)]
    else:
        matches = [
            entry
            for entry in _RELATION_LENDER_REGISTRY
            if any(_alias_occurs(query, alias) for alias in entry.aliases)
        ]
        if len(matches) != 1:
            # A mixed or absent bank anchor must not broaden a cross-issuer
            # search to several lenders.
            return ()
    aliases: list[str] = []
    for entry in matches:
        for alias in entry.aliases:
            if alias not in aliases:
                aliases.append(alias)
    return tuple(aliases)


def relation_lender_key(query: str = "", ticker: str | None = None) -> str | None:
    """Return the registry key for a known lender, if one is explicit."""

    raw_ticker = str(ticker or "").strip().upper()
    if raw_ticker:
        match = next(
            (entry for entry in _RELATION_LENDER_REGISTRY if _relation_identity_matches(raw_ticker, entry)),
            None,
        )
        return match.key if match is not None else None
    matches = [
        entry
        for entry in _RELATION_LENDER_REGISTRY
        if any(_alias_occurs(query, alias) for alias in entry.aliases)
    ]
    return matches[0].key if len(matches) == 1 else None


def relation_lender_canonical_name(query: str = "", ticker: str | None = None) -> str | None:
    key = relation_lender_key(query, ticker)
    return next((entry.canonical_name for entry in _RELATION_LENDER_REGISTRY if entry.key == key), None)


def fold(value: str) -> str:
    """Fold Vietnamese/Latin accents while retaining word boundaries."""

    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def classify_deposit_request(text: str) -> str | None:
    """Classify only the deposit directions needed by the request guard.

    ``customer_liability`` is intentionally returned for customer/investor
    deposits because that is a governed balance-sheet concept.  The current
    document flow has no equivalent source-backed relation for an issuer's
    deposit at a named bank, so ``asset_at_bank`` is a semantic stop signal;
    it does not authorize a new deposit retrieval path.
    """

    raw_text = str(text or "")
    value = fold(raw_text)
    if not value or not any(
        re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", value)
        for term in _DEPOSIT_TERMS
    ):
        return None

    if any(
        re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", value)
        for term in _DEPOSIT_LIABILITY_TERMS
    ):
        return DEPOSIT_REQUEST_CUSTOMER_LIABILITY

    # A bank-specific location relation is the narrow unsupported shape.  A
    # bank name may be written in full, or as an explicit ticker after the
    # Vietnamese/English location preposition.  Do not classify generic
    # ``tiền gửi``/``deposits`` mentions, since customer deposits remain a
    # valid structured liability query.
    location = r"(?:tai|o|voi|at|with)"
    bank = "(?:" + "|".join(re.escape(term) for term in _DEPOSIT_BANK_TERMS) + ")"
    known_bank_aliases = tuple(
        alias
        for entry in _RELATION_LENDER_REGISTRY
        for alias in (entry.key, *entry.aliases)
    )
    for match in re.finditer(rf"\b{location}\b", value):
        window = value[max(0, match.start() - 72) : match.end() + 88]
        if re.search(rf"\b{bank}\b", window) or any(
            _alias_occurs(window, alias) for alias in known_bank_aliases
        ):
            return DEPOSIT_REQUEST_ASSET_AT_BANK

    return None


def _has_any(value: str, *terms: str | tuple[str, ...]) -> bool:
    flattened: tuple[str, ...] = tuple(
        item
        for term in terms
        for item in (term if isinstance(term, tuple) else (term,))
    )
    return any(term in value for term in flattened)


def _collateral_positive_request(value: str) -> bool:
    """Recognize a collateral roster clause without borrowing ``nào`` globally.

    A long multi-facet request can contain an unrelated question such as
    ``đối tác nào`` next to the phrase ``không có tài sản bảo đảm``.  That
    question must not turn the negative risk facet into a collateral roster
    obligation.  Require the interrogative or listing cue to be local to an
    asset, project, or pledge relation instead.
    """

    asset = r"(?:tai san|du an|bat dong san|quyen su dung dat|property|project|assets?)"
    pledge = r"(?:the chap|bao dam|cam co|pledged|collateral|security)"
    return bool(
        re.search(rf"\b{asset}\b.{{0,36}}\b(?:nao|which|what)\b", value)
        or re.search(rf"\b(?:which|what)\s+(?:are\s+)?{asset}\b", value)
        or re.search(rf"\b{asset}\b.{{0,48}}\b(?:la gi|what is|define|dinh nghia)\b", value)
        or re.search(rf"\b(?:dang\s+duoc|duoc|dung\s+de|used\s+as)\b.{{0,36}}\b{pledge}\b", value)
        or re.search(rf"\b{pledge}\b.{{0,36}}\b{asset}\b", value)
        or re.search(rf"\b(?:danh sach|liet ke|list|which|what)\b.{{0,20}}\b{asset}\b", value)
    )


def topic_spec(topic: FinancialDocumentTopic | str) -> FinancialDocumentTopicSpec | None:
    """Return the closed specification for a topic value, if known."""

    try:
        normalized = topic if isinstance(topic, FinancialDocumentTopic) else FinancialDocumentTopic(str(topic))
    except ValueError:
        return None
    return _TOPIC_SPECS.get(normalized)


def topic_search_aliases(topic: FinancialDocumentTopic | str) -> tuple[str, ...]:
    spec = topic_spec(topic)
    return spec.search_aliases if spec is not None else ()


def _topic_candidates(text: str) -> tuple[FinancialDocumentTopic, ...]:
    """Return every bounded topic present in a mixed user request.

    The normalizer may split a request into obligations.  Keeping this helper
    separate from the historical single-topic function prevents a collateral
    clause from hiding a lender-ranking clause in a mixed sentence.
    """

    raw_text = str(text or "")
    value = fold(raw_text)
    if not value:
        return ()

    topics: list[FinancialDocumentTopic] = []
    has_collateral = _has_any(value, _COLLATERAL_TERMS)
    if has_collateral and _has_any(value, _ASSET_TERMS):
        negative_collateral = bool(
            re.search(r"\bkhong\s+co\b.{0,28}\b(?:tai san|du an|collateral|pledged)\b", value)
            or re.search(r"\b(?:unsecured|without\s+collateral|khong\s+co\s+tai san bao dam)\b", value)
        )
        positive_request = _collateral_positive_request(value)
        if negative_collateral and not positive_request:
            has_collateral = False
    if has_collateral and _has_any(value, _ASSET_TERMS):
        definition = _has_any(value, "la gi", "what is", "define", "dinh nghia")
        entity_signal = bool(re.search(r"(?<![A-Za-z])[A-Z][A-Z0-9]{2,4}(?![A-Za-z])", raw_text))
        list_shape = _has_any(value, "cua", "gom", "nhung", "danh sach", "liet ke", "which", "what assets")
        if not (definition and not entity_signal and not list_shape):
            topics.append(FinancialDocumentTopic.COLLATERAL_ASSETS)

    has_loan = _has_any(value, _LOAN_TERMS)
    has_company = _has_any(value, _COMPANY_TERMS)
    has_real_estate = _has_any(value, _REAL_ESTATE_TERMS)
    # Require a directional construction.  A generic related-party question
    # often mentions a company, a loan, and real estate in the same paragraph,
    # but it does not ask for the issuer's borrower book.
    direct_lending_phrase = bool(
        re.search(
            r"\b(?:cho|lend\s+to)\s+(?:cac\s+|nhung\s+|the\s+)?(?:cong ty|doanh nghiep|khach hang|companies|clients)",
            value,
        )
        or re.search(r"\b(?:cong ty|doanh nghiep|khach hang|company|client)\b.{0,32}\b(?:co\s+)?khoan vay\b", value)
        or re.search(r"\b(?:cong ty|doanh nghiep|khach hang|company|client)\b.{0,32}\bvay(?:\s+von)?\b", value)
        or re.search(r"\b(?:duoc|duoc\s+.*)\b.{0,32}\bcho vay\b", value)
        or re.search(r"\bcho vay\b.{0,40}\b(?:cong ty|doanh nghiep|khach hang|company|client)\b", value)
        or re.search(r"\bkhoan vay\s+tai\b", value)
        or re.search(r"\b(?:borrower|lend\s+to)\b", value)
    )
    if has_loan and has_company and has_real_estate and direct_lending_phrase:
        topics.append(FinancialDocumentTopic.BORROWER_COMPANIES)

    if has_loan and _has_any(value, _BANK_TERMS) and _has_any(value, _RANKING_TERMS):
        topics.append(FinancialDocumentTopic.LENDER_DEBT_RANKING)

    # Industry is intentionally narrower than generic ``breakdown`` or
    # ``allocation`` language: maturity and currency breakdowns belong to the
    # scalar/table planner.
    if has_loan and _has_any(value, _INDUSTRY_TERMS):
        topics.append(FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN)

    return tuple(dict.fromkeys(topics))


def classify_financial_document_topics(text: str) -> tuple[FinancialDocumentTopic, ...]:
    """Classify all bounded document families in ``text``."""

    return _topic_candidates(text)


def classify_financial_document_request(text: str) -> FinancialDocumentTopic | None:
    """Classify one of the bounded document-search families.

    Classification deliberately requires the business relation or document
    structure words.  A ticker, a bare ``loan`` word, or a generic related
    party question therefore does not enter this path.  The order handles the
    most specific requests first because collateral and named borrower
    questions may also mention loans and industries.
    """

    topics = _topic_candidates(text)
    return topics[0] if topics else None


def is_financial_document_request(text: str) -> bool:
    return classify_financial_document_request(text) is not None


def _is_separator(cells: tuple[str, ...]) -> bool:
    return bool(cells) and all(
        not cell or re.fullmatch(r"\s*:?-{2,}:?\s*", cell) is not None
        for cell in cells
    )


def _markdown_rows(content: str) -> tuple[tuple[int, tuple[str, ...]], ...]:
    rows: list[tuple[int, tuple[str, ...]]] = []
    for index, line in enumerate(str(content or "").splitlines()):
        if "|" not in line:
            continue
        stripped = line.strip().strip("|")
        cells = tuple(re.sub(r"\s+", " ", cell.strip().strip("*_`")) for cell in stripped.split("|"))
        if cells and not _is_separator(cells) and any(cells):
            rows.append((index, cells))
    return tuple(rows)


def _number(value: str) -> Decimal | None:
    """Parse a displayed number without guessing a unit or a percentage."""

    text = str(value or "").strip()
    match = re.search(r"(?<![A-Za-z])[-+]?\d[\d.,\s]*", text)
    if match is None:
        return None
    surface = match.group(0).replace(" ", "")
    # Vietnamese statements use dots for thousands and commas for decimals;
    # a lone separator with three trailing digits is conventionally a group.
    if "," in surface and "." in surface:
        if surface.rfind(",") > surface.rfind("."):
            surface = surface.replace(".", "").replace(",", ".")
        else:
            surface = surface.replace(",", "")
    elif "," in surface:
        tail = surface.rsplit(",", 1)[-1]
        surface = surface.replace(",", ".") if len(tail) != 3 else surface.replace(",", "")
    elif "." in surface:
        tail = surface.rsplit(".", 1)[-1]
        if len(tail) == 3:
            surface = surface.replace(".", "")
    try:
        return Decimal(surface)
    except (InvalidOperation, ValueError):
        return None


def _display_number(value: str) -> str:
    number = _number(value)
    if number is None:
        return ""
    return format(number, "f")


def _display_percentage(value: str) -> str:
    """Parse a percentage with decimal-comma semantics and a 0..100 guard."""

    text = str(value or "").strip()
    match = re.search(r"[-+]?\d[\d.,\s]*", text)
    if match is None:
        return ""
    surface = match.group(0).replace(" ", "")
    # In a percentage cell ``0,125`` is a decimal percentage, even though a
    # generic monetary parser may interpret a three-digit comma tail as a
    # thousands group.
    if "," in surface and "." in surface:
        surface = surface.replace(".", "").replace(",", ".") if surface.rfind(",") > surface.rfind(".") else surface.replace(",", "")
    elif "," in surface:
        surface = surface.replace(",", ".")
    try:
        number = Decimal(surface)
    except (InvalidOperation, ValueError):
        return ""
    if number < 0 or number > 100:
        return ""
    return format(number, "f")


def _display_amount(value: str, *, context: str = "") -> str:
    """Parse a monetary cell only when its separator convention is scoped."""

    surface = str(value or "").strip()
    if re.search(r"\d[.,]\d{3}(?!\d)", surface) and not re.search(r"\d[.,]\d{3}[.,]\d", surface):
        folded_context = fold(context)
        # A comma/dot with exactly three trailing digits is locale-sensitive.
        # Vietnamese note cues establish the convention used by the corpus;
        # otherwise leave the typed amount empty rather than choosing one.
        if not _contains(
            folded_context,
            "dong",
            "trieu",
            "ty",
            "nghin",
            "du no",
            "nganh",
            "vnd",
        ):
            return ""
    return _display_number(surface)


def _contains(value: str, *terms: str) -> bool:
    folded = fold(value)
    for term in terms:
        if term == "%":
            if "%" in str(value):
                return True
            continue
        normalized = fold(term)
        if normalized and normalized in folded:
            return True
    return False


def _topic_anchor(content: str, topic: FinancialDocumentTopic) -> tuple[int, int] | None:
    """Return (line, specificity) for a topic-specific source anchor."""

    lines = str(content or "").splitlines()
    candidates: list[tuple[int, int]] = []
    for index, line in enumerate(lines):
        value = fold(line)
        specificity = 0
        if topic == FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN:
            if _contains(value, "nganh", "nganh nghe", "sector", "industry") and _contains(
                value, "cho vay", "du no", "loan", "credit"
            ):
                specificity = 5
            elif _contains(value, "nganh", "nganh nghe", "sector", "industry"):
                specificity = 2
        elif topic == FinancialDocumentTopic.BORROWER_COMPANIES:
            if _contains(value, "cho vay khach hang", "loan to customer", "borrower", "khach hang vay"):
                specificity = 5
            elif _contains(value, "bat dong san", "real estate") and _contains(
                value, "cho vay", "vay von", "borrow"
            ):
                specificity = 5
        elif topic == FinancialDocumentTopic.LENDER_DEBT_RANKING:
            if _contains(value, "ngan hang", "bank", "lender") and _contains(
                value, "vay", "du no", "khoan vay", "borrow", "debt", "loan"
            ):
                # Prefer an explicit dated balance sentence over a generic
                # section heading.  This keeps Q507-style continuation prose
                # in the bounded quote while preserving ordinary table
                # anchoring for headings.
                specificity = 7 if _LENDER_BALANCE_AMOUNT_RE.search(line) else 5
        elif topic == FinancialDocumentTopic.COLLATERAL_ASSETS:
            if _contains(value, *_COLLATERAL_TERMS) and _contains(value, *_ASSET_TERMS):
                specificity = 5
            elif _contains(value, *_COLLATERAL_TERMS):
                specificity = 3
        if specificity:
            candidates.append((index, specificity))
    if not candidates:
        return None
    # Prefer a heading/table title that describes the whole block over an
    # incidental row mention.  Stable line order breaks equal scores.
    return max(candidates, key=lambda item: (item[1], -item[0]))


def _topic_quote(content: str, topic: FinancialDocumentTopic) -> str | None:
    """Select one literal, bounded table/section block around an anchor."""

    lines = str(content or "").splitlines()
    anchor = _topic_anchor(content, topic)
    if anchor is None:
        return None
    hit, _specificity = anchor
    anchor_hit = hit
    if hit < 0 or hit >= len(lines):
        return None
    line_has_table = "|" in lines[hit]
    # A heading commonly precedes the table by one or two lines. Locate the
    # first table in the next few lines when the heading itself is plain text.
    if not line_has_table:
        table_hit = next(
            (index for index in range(hit + 1, min(len(lines), hit + 5)) if "|" in lines[index]),
            None,
        )
        anchor_line = lines[hit]
        # A collateral sentence can be followed by an unrelated receivables
        # table in the same chunk.  Only bridge from a title/unit preamble to
        # a table; a dated/narrative collateral sentence remains its own
        # bounded quote.
        if topic == FinancialDocumentTopic.COLLATERAL_ASSETS and (
            _PERIOD_CELL_RE.search(anchor_line)
            or _WRITTEN_PERIOD_RE.search(anchor_line)
            or _number(anchor_line) is not None
            or _contains(anchor_line, "da duoc", "đã được", "bao gom", "gồm", "duoc su dung")
        ):
            table_hit = None
        if table_hit is not None:
            between = lines[hit + 1 : table_hit]
            if any(
                line.strip()
                and not _contains(line, "don vi", "dvt", "unit")
                and not line.lstrip().startswith("#")
                and not re.match(r"^\s*\d+(?:\.\d+)*[.)]", line)
                for line in between
            ):
                table_hit = None
        if table_hit is not None:
            hit = table_hit
            line_has_table = True
    if line_has_table:
        start = hit
        while start > 0 and "|" in lines[start - 1] and lines[start - 1].strip():
            start -= 1
        # Retain the heading immediately above a table where it names the
        # topic, while avoiding an unrelated paragraph.
        # Keep an adjacent title and an explicit unit declaration.  The
        # latter is common when the markdown table's first header cell is
        # blank (for example the TCB industry note).
        for _ in range(2):
            if start <= 0:
                break
            previous = lines[start - 1]
            if (
                previous.lstrip().startswith("#")
                or re.match(r"^\s*\d+(?:\.\d+)*[.)]", previous)
                or _contains(previous, "don vi", "dvt", "unit", "trieu dong", "ty dong", "vnd")
            ):
                start -= 1
            else:
                break
        # Preserve a plain-text loan-table title when the table is separated
        # from it by a blank line.  In particular, VCB's amount-only table
        # has ``Phân tích dư nợ cho vay theo ngành như sau:`` immediately
        # before the dated/unit header.  Without this line the downstream
        # source-anchor guard would see only an anonymous numeric table.
        if (
            topic == FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN
            and anchor_hit < start
            and start - anchor_hit <= 5
            and _contains(lines[anchor_hit], *_INDUSTRY_LOAN_SOURCE_TERMS)
            and _contains(lines[anchor_hit], *_INDUSTRY_TERMS)
        ):
            start = anchor_hit
        end = hit + 1
        while end < len(lines) and "|" in lines[end] and lines[end].strip():
            end += 1
    else:
        start = hit
        if hit > 0 and (
            lines[hit - 1].lstrip().startswith("#")
            or re.match(r"^\s*\d+(?:\.\d+)*[.)]", lines[hit - 1])
        ):
            start -= 1
        end = min(len(lines), hit + 1)
        for index in range(hit + 1, len(lines)):
            if not lines[index].strip():
                break
            if "|" in lines[index] or _contains(lines[index], "receivables", "khoan phai thu", "trade receivables"):
                break
            if lines[index].lstrip().startswith("#") or re.match(
                r"^\s*\d+(?:\.\d+)*[.)]", lines[index]
            ):
                break
            end = index + 1
    # A source table may be long. Keep the quote useful and deterministic.
    return "\n".join(lines[start : min(end, start + 32)]).strip() or None


def _header_index(rows: tuple[tuple[int, tuple[str, ...]], ...], terms: tuple[str, ...]) -> int | None:
    for index, (_line, row) in enumerate(rows):
        if any(_contains(cell, *terms) for cell in row):
            return index
    return None


def _column_index(row: tuple[str, ...], terms: tuple[str, ...]) -> int | None:
    for index, cell in enumerate(row):
        if _contains(cell, *terms):
            return index
    return None


# A section/title row can mention ``khách hàng`` or ``borrower`` without
# identifying a name column (for example ``Dư nợ cho vay khách hàng của Ngân
# hàng``).  Borrower roster extraction therefore uses exact normalized labels
# rather than substring matching for this one header.
_BORROWER_NAME_HEADER_LABELS = frozenset(
    {
        "ten khach hang",
        "khach hang",
        "customer",
        "customer name",
        "ten cong ty",
        "company name",
        "company",
        "name",
        "ten ben vay",
        "ben vay",
        "borrower",
        "borrower name",
        "ten doanh nghiep",
        "doanh nghiep",
        "ten nguoi vay",
        "nguoi vay",
    }
)


def _borrower_name_header_index(
    rows: tuple[tuple[int, tuple[str, ...]], ...],
) -> int | None:
    for index, (_line, row) in enumerate(rows):
        if any(fold(cell) in _BORROWER_NAME_HEADER_LABELS for cell in row):
            return index
    return None


def _borrower_name_column_index(header: tuple[str, ...]) -> int | None:
    for index, cell in enumerate(header):
        if fold(cell) in _BORROWER_NAME_HEADER_LABELS:
            return index
    return None


_PERIOD_CELL_RE = re.compile(
    r"(?<!\d)(?P<day>\d{1,2})\s*[/.-]\s*(?P<month>\d{1,2})\s*[/.-]\s*(?P<year>20\d{2})(?!\d)"
)
_MONTH_YEAR_CELL_RE = re.compile(
    r"(?<!\d)(?P<month>\d{1,2})\s*[/.-]\s*(?P<year>20\d{2})(?!\d)"
)


def _period_from_header(value: str) -> str | None:
    """Normalize an explicit table-column date without guessing a period."""

    text = str(value or "")
    match = _PERIOD_CELL_RE.search(text)
    if match:
        try:
            return f"{int(match.group('year')):04d}-{int(match.group('month')):02d}-{int(match.group('day')):02d}"
        except ValueError:
            return None
    match = _MONTH_YEAR_CELL_RE.search(text)
    if match:
        # A month/year header alone is a document observation, not a precise
        # day. Keep the source surface for the caller instead of inventing a
        # month end.
        return f"{int(match.group('year')):04d}-{int(match.group('month')):02d}"
    return None


def _requested_period_from_text(value: str) -> str | None:
    """Read a precise day/month/year constraint from the user wording."""

    match = _PERIOD_CELL_RE.search(str(value or ""))
    if match:
        try:
            return f"{int(match.group('year')):04d}-{int(match.group('month')):02d}-{int(match.group('day')):02d}"
        except ValueError:
            return None
    return None


def _column_period(header: tuple[str, ...], index: int) -> str | None:
    """Resolve a grouped table column's date from its own/left header cell."""

    if index < 0 or index >= len(header):
        return None
    own = _period_from_header(header[index])
    if own:
        return own
    for previous in range(index - 1, -1, -1):
        period = _period_from_header(header[previous])
        if period:
            return period
    return None


def _industry_header_index(
    rows: tuple[tuple[int, tuple[str, ...]], ...],
) -> int | None:
    # Do not treat a data label such as ``Các ngành khác`` as the header.
    # The generic helper is intentionally broad for other topics, but here a
    # row label can occur in an otherwise valid amount-only table (VCB).  An
    # explicit industry header must have a second header cue in another cell
    # (date, unit, amount, or percentage), or the row itself must look like a
    # header with a non-label column.  This keeps a later investment table
    # from displacing the earlier loan-industry table in a bounded quote.
    for index, (_line, row) in enumerate(rows):
        if not any(_contains(cell, "nganh", "sector", "industry") for cell in row):
            continue
        non_label = row[1:] if len(row) > 1 else ()
        has_header_cue = any(
            _period_from_header(cell)
            or _contains(
                cell,
                "trieu dong", "ty dong", "nghin dong", "vnd",
                "amount", "value", "du no", "ty le", "phan tram",
                "percentage", "percent",
            )
            or "%" in cell
            for cell in non_label
        )
        if has_header_cue:
            return index
    # Some extracted notes leave the row-label header blank and put the
    # industry title in the heading immediately above the table.  Recognize a
    # date/unit/percentage header shape only when it has both amount and %
    # columns; this avoids treating maturity/currency tables as industries.
    for index, (_line, row) in enumerate(rows):
        has_period = any(_period_from_header(cell) for cell in row)
        has_amount_unit = any(
            _contains(cell, "trieu dong", "ty dong", "nghin dong", "vnd", "amount", "value", "du no")
            for cell in row
        )
        has_percentage = any(
            _contains(cell, "ty le", "phan tram", "percentage", "percent") or "%" in cell
            for cell in row
        )
        if has_period and has_amount_unit and has_percentage:
            return index
        if has_period and index + 1 < len(rows):
            # Annual notes often split dates and units across two header rows:
            # ``| | 31/12/2025 | | 31/12/2024 | |`` followed by
            # ``| | triệu đồng | % | triệu đồng | % |``.
            next_row = rows[index + 1][1]
            merged = tuple(
                " ".join(part for part in (row[column] if column < len(row) else "", next_row[column] if column < len(next_row) else "") if part)
                for column in range(max(len(row), len(next_row)))
            )
            merged_has_amount = any(
                _contains(cell, "trieu dong", "ty dong", "nghin dong", "vnd", "amount", "value", "du no")
                for cell in merged
            )
            merged_has_percentage = any(
                _contains(cell, "ty le", "phan tram", "percentage", "percent") or "%" in cell
                for cell in merged
            )
            if merged_has_amount and merged_has_percentage:
                return index
    return None


def _industry_amount_only_header_index(
    rows: tuple[tuple[int, tuple[str, ...]], ...],
) -> int | None:
    """Find a dated amount-only industry header after source anchoring.

    VCB's industry schedule is an amount-only table: the first column is an
    empty row-label cell, followed by dated ``Triệu VND`` columns.  The
    generic industry-header fallback intentionally requires an amount and a
    percentage column so it cannot mistake unrelated date tables for an
    industry breakdown.  This narrower fallback is called only after the
    enclosing block has proved that it is a loan/credit industry block.
    """

    for index, (_line, row) in enumerate(rows):
        if not any(_period_from_header(cell) for cell in row):
            continue
        candidates = [row]
        if index + 1 < len(rows):
            next_row = rows[index + 1][1]
            candidates.append(
                tuple(
                    " ".join(
                        part
                        for part in (
                            row[column] if column < len(row) else "",
                            next_row[column] if column < len(next_row) else "",
                        )
                        if part
                    )
                    for column in range(max(len(row), len(next_row)))
                )
            )
        for candidate in candidates:
            has_amount_unit = any(
                _contains(cell, "trieu dong", "ty dong", "nghin dong", "vnd", "amount", "value", "du no")
                for cell in candidate
            )
            has_percentage = any(
                _contains(cell, "ty le", "phan tram", "percentage", "percent") or "%" in cell
                for cell in candidate
            )
            if has_amount_unit and not has_percentage:
                return index
    return None


def _industry_source_anchor_in_block(
    quote: str,
    rows: tuple[tuple[int, tuple[str, ...]], ...],
    header_index: int | None,
) -> bool:
    """Require a loan/credit cue near the industry's table header.

    ``_topic_quote`` already returns one bounded source block.  Limit the
    check further to the preamble/header and the first few data rows so an
    unrelated loan sentence elsewhere in a large chunk cannot authorize an
    investment schedule.  The industry cue is required in that same local
    context, including the explicit title used by amount-only VCB tables.
    """

    if not rows:
        return False
    lines = str(quote or "").splitlines()
    if not lines:
        return False
    row_index = header_index if header_index is not None else 0
    if row_index < 0 or row_index >= len(rows):
        return False
    header_line = rows[row_index][0]
    if header_line < 0 or header_line >= len(lines):
        return False
    # Include a short title/unit preamble and the first two rows.  If a new
    # heading starts between an earlier loan mention and this table, treat it
    # as a block boundary; otherwise a preceding loan section could
    # authorize an unrelated investment schedule.
    heading_start = None
    for index in range(header_line - 1, -1, -1):
        line = lines[index].lstrip()
        if line.startswith("#") or re.match(r"^\s*\d+(?:\.\d+)*[.)]", line):
            heading_start = index
            break
    start = max(0, header_line - 6)
    if heading_start is not None:
        start = max(start, heading_start)
    end = min(len(lines), header_line + 3)
    context = "\n".join(lines[start:end])
    return _contains(context, *_INDUSTRY_LOAN_SOURCE_TERMS) and _contains(
        context, *_INDUSTRY_TERMS
    )


def _amount_column_indices(header: tuple[str, ...]) -> tuple[int, ...]:
    return tuple(
        index
        for index, cell in enumerate(header)
        if _contains(cell, "du no", "gia tri", "amount", "value", "vnd", "trieu dong", "ty dong", "nghin dong")
        and not (_contains(cell, "ty le", "phan tram", "percentage", "percent") or "%" in cell)
    )


def _percentage_column_indices(header: tuple[str, ...]) -> tuple[int, ...]:
    return tuple(
        index
        for index, cell in enumerate(header)
        if _contains(cell, "ty le", "phan tram", "percentage", "percent") or "%" in cell
    )


def _has_complete_marker(quote: str) -> bool:
    # A subtotal/total row is useful evidence but does not prove that all
    # lenders, borrowers, industries, or collateral items were disclosed in
    # the bounded excerpt.  Only an explicit completeness statement may
    # unlock a derived ranking or a complete list.
    value = fold(quote)
    explicit = _contains(
        value,
        "danh sach day du",
        "toan bo",
        "complete list",
        "all borrowers",
        "all lenders",
        "all industries",
        "all collateral",
    )
    return explicit


def _source_unit(quote: str, header: tuple[str, ...], value: str = "") -> str | None:
    """Return a unit explicitly printed by the source table or cell."""

    surface = " ".join((str(quote or ""), *header, str(value or "")))
    folded = fold(surface)
    if "%" in surface or "phan tram" in folded or "ty le" in folded or "percentage" in folded:
        # Percentage is handled separately by callers; do not let it become
        # the amount unit merely because both columns share a header row.
        if "%" in value or _contains(value, "phan tram", "percentage"):
            return "%"
    match = re.search(
        r"\b(?:nghin|nghìn|trieu|triệu|ty|tỷ)\s*(?:dong|đồng|vnd)\b|\b(?:vnd|usd|eur)\b",
        folded,
    )
    return match.group(0) if match else None


def _explicit_lender_to_borrower(source: str, header: tuple[str, ...]) -> bool:
    value = fold(source)
    direct_phrases = (
        "cho vay khach hang",
        "cho cac khach hang vay",
        "cho doanh nghiep vay",
        "cho cac doanh nghiep vay",
        "cho cong ty vay",
        "loan to customer",
        "loans to customers",
        "khach hang vay",
    )
    if any(phrase in value for phrase in direct_phrases):
        return True
    # Passive issuer wording is frequent in annual-note headings.  The
    # bounded gap prevents a distant mention of ``được`` and ``cho vay`` from
    # turning an unrelated related-party row into a lender relationship.
    if re.search(r"\b(?:duoc|duoc mbb|duoc .*?)\b.{0,28}\bcho vay\b", value):
        return True
    if re.search(r"\bcho vay\b.{0,36}\b(?:cong ty|doanh nghiep|khach hang|customer|company)\b", value):
        return True
    folded_header = fold(" ".join(header))
    # A table that names both roles in its own columns is directional even if
    # the heading is terse.  Generic ``related parties`` remains excluded.
    return bool(
        ("lender" in folded_header or "ben cho vay" in folded_header)
        and ("borrower" in folded_header or "khach hang" in folded_header or "customer" in folded_header)
    )


def _looks_company(value: str) -> bool:
    text = str(value or "").strip(" *")
    folded = fold(text)
    if not text or folded in {"ten", "name", "khach hang", "customer", "borrower", "tong", "total"}:
        return False
    if _number(text) is not None and not re.search(r"[A-Za-zÀ-ỹ]", text):
        return False
    # Keep legal-name cues and title-cased names; do not treat a bank heading
    # or a generic category as a named borrower.
    return bool(
        _contains(text, "cong ty", "company", "tnhh", "jsc", "ltd", "corporation")
        or (len(text.split()) >= 2 and text[:1].isupper())
    )


def _looks_legal_company(value: str) -> bool:
    """Require a legal-name cue for a bank-side named-customer row.

    Industry buckets and cash-flow labels are often title-cased and therefore
    pass the broad ``_looks_company`` heuristic.  The bank-side compatibility
    path needs a concrete company-name signal before it can label a row as a
    borrower.  Keep this stricter predicate local to borrower-list extraction;
    other topic extractors still use their existing broad label heuristic.
    """

    text = str(value or "").strip(" *")
    return _looks_company(text) and _contains(
        text,
        "cong ty",
        "tap doan",
        "tnhh",
        "ctcp",
        "jsc",
        "ltd",
        "llc",
        "corporation",
        "company",
    )


_LENDER_BALANCE_CUES = (
    "du no",
    "so du no",
    "outstanding balance",
    "balance due",
)
_LENDER_BALANCE_AMOUNT_RE = re.compile(
    r"(?P<cue>tổng\s+dư\s+nợ|dư\s+nợ|số\s+dư\s+nợ|"
    r"outstanding\s+balance|balance\s+due)"
    r"(?P<bridge>.{0,96}?)"
    r"(?P<raw>[-+]?\d[\d.,\s]*)\s*"
    r"(?P<scale>nghìn|nghin|triệu|trieu|tỷ|ty)?\s*"
    r"(?P<currency>đồng|dong|vnd|usd|eur|đô\s+la\s+mỹ|dollars?)\b",
    re.IGNORECASE,
)
_LENDER_DATED_AMOUNT_RE = re.compile(
    r"(?P<date>\d{1,2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*20\d{2})"
    r"\s*(?:là|la|:|=)?\s*"
    r"(?P<raw>[-+]?\d[\d.,\s]*)\s*"
    r"(?P<scale>nghìn|nghin|triệu|trieu|tỷ|ty)?\s*"
    r"(?P<currency>đồng|dong|vnd|usd|eur|đô\s+la\s+mỹ|dollars?)\b",
    re.IGNORECASE,
)
_LENDER_COMPLETE_MARKERS = (
    re.compile(r"danh sach day du.{0,48}(?:cac ngan hang|ben cho vay).{0,48}(?:du no|vay|bang|danh sach)"),
    re.compile(r"(?:du no|vay|bang|danh sach).{0,48}danh sach day du.{0,48}(?:cac ngan hang|ben cho vay)"),
    re.compile(r"(?:complete lender list|complete list of lenders).{0,48}(?:debt|balance|loan|table)"),
    re.compile(r"(?:all lenders|all banks|all disclosed lenders).{0,48}(?:debt|balance|loan|table|list)"),
)
_LENDER_NARRATIVE_EXCLUSIONS = (
    "lai suat",
    "bien do",
    "cong bo ap dung",
    "lam dai ly",
    "dai ly phat hanh",
    "phat hanh trai phieu",
    "tai san the chap",
    "tai san bao dam",
    "han muc",
    "giai ngan",
    "disbursement",
    "interest rate",
    "margin",
)


def _lender_complete_marker(quote: str) -> bool:
    """Accept completeness only when it is explicitly about lenders."""

    value = fold(quote)
    return any(marker.search(value) for marker in _LENDER_COMPLETE_MARKERS)


def _lender_source_unit(quote: str, header: tuple[str, ...] = (), value: str = "") -> str | None:
    """Resolve a lender amount's source unit, including bare VND preambles."""

    # A column/cell unit is more specific than a document-wide preamble.  In
    # mixed-currency schedules this prevents an earlier VND note from
    # relabelling a USD column.
    unit = _source_unit(" ".join((*header, str(value or ""))), header, value)
    if unit:
        return unit
    unit = _source_unit(quote, header, value)
    if unit:
        return unit
    folded = fold(" ".join((str(quote or ""), *(str(cell) for cell in header), str(value or ""))))
    if re.search(r"\b(?:dong viet nam|viet nam dong|vnd)\b", folded):
        return "vnd"
    if re.search(r"\b(?:usd|do la my|dollars?)\b", folded):
        return "usd"
    if re.search(r"\beur\b", folded):
        return "eur"
    if re.search(r"\bdong\b", folded):
        return "vnd"
    return None


def _lender_period_from_text(value: str) -> str | None:
    match = _PERIOD_CELL_RE.search(str(value or ""))
    if match:
        try:
            return f"{int(match.group('year')):04d}-{int(match.group('month')):02d}-{int(match.group('day')):02d}"
        except ValueError:
            return None
    return None


def _lender_requested_debt_type(value: str) -> str | None:
    folded = fold(value)
    if re.search(r"\b(?:ngan han|short term)\b", folded):
        return "short_term"
    if re.search(r"\b(?:dai han|long term)\b", folded):
        return "long_term"
    return None


def _lender_name_before_balance(prefix: str) -> str | None:
    """Extract the nearest named bank in a bounded narrative prefix."""

    value = str(prefix or "")
    # Keep the final bank marker in the same sentence.  The alternate ending
    # ``*Bank`` covers names such as TPBank and VietinBank where ``bank`` is
    # part of the legal name rather than a separate word.
    matches = list(
        re.finditer(
            r"(?i)(?:ngân\s+hàng|bank\b|[A-Za-zÀ-ỹ0-9.&-]{2,30}bank\b)",
            value,
        )
    )
    if not matches:
        return None
    marker = matches[-1]
    candidate = value[marker.start() :].strip(" \t,;:()[]-–—")
    candidate = re.split(
        r"(?i)\b(?:có|co|là|la|tại|tai|với|voi|has|had|with|from|at|as\s+of)\b",
        candidate,
        maxsplit=1,
    )[0].strip(" \t,;:()[]-–—")
    candidate = re.sub(r"\s+", " ", candidate)
    if not candidate or fold(candidate) in {"ngan hang", "bank", "lender"}:
        return None
    if _contains(candidate, "khoan vay", "du no", "outstanding balance", "balance due"):
        return None
    return candidate


def _lender_amount_unit(match: re.Match[str], quote: str) -> str | None:
    scale = fold(str(match.group("scale") or "")).strip()
    currency = fold(str(match.group("currency") or "")).strip()
    currency = {
        "dong": "dong",
        "dong viet nam": "vnd",
        "do la my": "usd",
        "dollar": "usd",
        "dollars": "usd",
    }.get(currency, currency)
    if scale:
        if currency == "dong":
            currency = "dong"
        return f"{scale} {currency}".strip()
    if currency in {"dong", "vnd"}:
        return "vnd"
    return currency or _lender_source_unit(quote, (), str(match.group("raw") or ""))


def _lender_narrative_observation_facts(quote: str, requested_text: str) -> tuple[dict[str, Any], ...]:
    """Read only explicit lender balance sentences from a bounded quote.

    Contract limits, disbursements, and generic loan mentions deliberately do
    not match.  A comparison amount in parentheses is accepted only when it
    has its own date and source unit, and period selection is exact when the
    user supplied a date.
    """

    requested_period = _requested_period_from_text(requested_text)
    requested_debt_type = _lender_requested_debt_type(requested_text)
    collected: list[dict[str, Any]] = []
    for line_number, line in enumerate(str(quote or "").splitlines()):
        if not line.strip() or "|" in line:
            continue
        for match in _LENDER_BALANCE_AMOUNT_RE.finditer(line):
            lender = _lender_name_before_balance(line[: match.start()])
            if not lender:
                continue
            # In the common narrative form the date belongs to the cue's
            # bridge (``tổng dư nợ tại ngày ... là``), after the regex start;
            # fall back to a short prefix for ``ngày ... tổng dư nợ``.
            period = _lender_period_from_text(str(match.group("bridge") or "")) or _lender_period_from_text(
                line[max(0, match.start() - 90) : match.start()]
            )
            # Apply exclusions to the clause that establishes this amount;
            # an unrelated later sentence about disbursement must not erase a
            # valid preceding total, while a rate/arranger cue before the
            # amount still blocks the fallback.
            folded_clause = fold(line[: match.end()])
            if any(term in folded_clause for term in _LENDER_NARRATIVE_EXCLUSIONS):
                continue
            # Narrative fallback is intentionally dated.  This prevents a
            # nearby bank/rate/legal sentence from turning a generic amount
            # into a lender balance and keeps period binding explicit.
            if period is None:
                continue
            if requested_debt_type and _lender_requested_debt_type(line) != requested_debt_type:
                continue
            marker_matches = list(
                re.finditer(
                    r"(?i)(?:ngân\s+hàng|bank\b|[A-Za-zÀ-ỹ0-9.&-]{2,30}bank\b)",
                    line[: match.start()],
                )
            )
            if marker_matches:
                relation_bridge = fold(line[marker_matches[-1].end() : match.start()])
                if not re.search(r"\b(?:co|la|has|had|with|tong|total)\b|:", relation_bridge):
                    continue
            amount_raw = str(match.group("raw") or "").strip()
            amount = _display_amount(amount_raw, context=line)
            amount_unit = _lender_amount_unit(match, line)
            if not amount or not amount_unit:
                continue
            # Keep scanning the bounded sentence for a separately dated
            # parenthetical amount even when the main amount belongs to a
            # different requested period (for example a 2024 query against a
            # 2025/2024 comparison sentence).
            if requested_period is None or period == requested_period:
                collected.append(
                    {
                        "kind": "lender_debt",
                        "lender": lender,
                        "amount": amount,
                        "amount_raw": amount_raw,
                        "amount_unit": amount_unit,
                        "period": period,
                        "balance_role": (
                            "total"
                            if _contains(str(match.group("cue") or ""), "tong", "total")
                            else "row"
                        ),
                        "source_shape": "narrative_total",
                        "source_line": line_number,
                        # Narrative observations have no table coordinate.  Keep
                        # explicit empty fields so downstream source identity
                        # handling never mistakes a missing coordinate for a
                        # shared table cell.
                        "source_table_line": None,
                        "source_column": None,
                    }
                )
            # A parenthetical prior-year comparison has no balance cue of its
            # own.  Keep it only when the source explicitly binds a date,
            # amount, and unit in the same bounded sentence.
            tail = line[match.end() : match.end() + 150]
            for dated in _LENDER_DATED_AMOUNT_RE.finditer(tail):
                dated_period = _lender_period_from_text(dated.group("date"))
                if requested_period is not None and dated_period != requested_period:
                    continue
                dated_amount = _display_amount(str(dated.group("raw") or "").strip(), context=tail)
                dated_unit = _lender_amount_unit(dated, tail)
                if not dated_amount or not dated_unit:
                    continue
                collected.append(
                    {
                        "kind": "lender_debt",
                        "lender": lender,
                        "amount": dated_amount,
                        "amount_raw": str(dated.group("raw") or "").strip(),
                        "amount_unit": dated_unit,
                        "period": dated_period,
                        # A parenthetical amount inherits the role of its
                        # establishing cue.  A plain ``dư nợ`` sentence does
                        # not become a whole-bank total merely because the
                        # comparison amount has its own date.
                        "balance_role": (
                            "total"
                            if _contains(str(match.group("cue") or ""), "tong", "total")
                            else "row"
                        ),
                        "source_shape": "narrative_total",
                        "source_line": line_number,
                        "source_table_line": None,
                        "source_column": None,
                    }
                )
    if requested_period is None:
        explicit_periods = [str(item.get("period") or "") for item in collected if item.get("period")]
        if explicit_periods:
            newest = max(explicit_periods)
            collected = [item for item in collected if not item.get("period") or item.get("period") == newest]
    unique: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for item in collected:
        key = (
            fold(str(item.get("lender") or "")),
            str(item.get("amount") or ""),
            str(item.get("amount_unit") or ""),
            str(item.get("period") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return tuple(unique)


def _lender_header_amount_indices(
    header: tuple[str, ...],
    lender_index: int,
    requested_period: str | None,
) -> tuple[int, ...]:
    """Choose dated amount columns without treating a date as a value label."""

    labelled = tuple(
        index
        for index, cell in enumerate(header)
        if index != lender_index
        and _contains(cell, "du no", "gia tri", "amount", "value", "vnd", "so tien", "khoan vay", "dong")
        and not _contains(cell, "ty le", "phan tram", "percentage", "lai suat", "interest", "han muc", "limit")
    )
    dated = tuple(
        index
        for index, cell in enumerate(header)
        if index != lender_index and _column_period(header, index) is not None
    )
    candidates = labelled or dated
    if requested_period is not None:
        matching = tuple(index for index in candidates if _column_period(header, index) == requested_period)
        return matching
    if len(candidates) <= 1:
        return candidates
    periods = [(index, _column_period(header, index)) for index in candidates]
    explicit = [(index, period) for index, period in periods if period]
    if explicit:
        newest = max(period for _index, period in explicit)
        return tuple(index for index, period in explicit if period == newest)
    # Multiple undated amount columns are ambiguous (for example principal
    # versus accrued interest); leave them unresolved.
    return ()


def _lender_table_facts(quote: str, requested_text: str) -> tuple[dict[str, Any], ...]:
    rows = _markdown_rows(quote)
    requested_period = _requested_period_from_text(requested_text)
    requested_debt_type = _lender_requested_debt_type(requested_text)
    for header_index, (_line, header_row) in enumerate(rows):
        lender_index = _column_index(header_row, ("ngan hang", "bank", "lender", "ben cho vay", "ten"))
        if lender_index is None:
            continue
        header = header_row
        data_start = header_index + 1
        # A dated header followed by a unit/amount row is common in annual
        # notes.  Bind the two rows by position and do not read the unit row
        # as a lender record.
        for _header_continuation in range(2):
            if data_start >= len(rows):
                break
            next_row = rows[data_start][1]
            next_folded = fold(" ".join(next_row))
            next_has_unit = bool(
                re.search(r"\b(?:nghin|trieu|ty)\s+(?:dong|vnd)\b", next_folded)
                or re.search(r"\b(?:vnd|usd|eur|dong)\b", next_folded)
            )
            next_has_period = any(_period_from_header(cell) for cell in next_row)
            next_looks_data = _looks_company(next_row[lender_index]) if lender_index < len(next_row) else False
            if (next_has_unit or next_has_period) and not next_looks_data:
                header = tuple(
                    " ".join(
                        part
                        for part in (
                            header[column] if column < len(header) else "",
                            next_row[column] if column < len(next_row) else "",
                        )
                        if part
                    )
                    for column in range(max(len(header), len(next_row)))
                )
                data_start += 1
            else:
                break
        amount_indices = _lender_header_amount_indices(header, lender_index, requested_period)
        if not amount_indices:
            continue
        facts: list[dict[str, Any]] = []
        section_kind: str | None = None
        for _line_no, row in rows[data_start:]:
            if max((lender_index, *amount_indices)) >= len(row):
                continue
            lender = row[lender_index].strip(" *")
            folded_lender = fold(lender)
            if folded_lender in {
                "vay ngan han ngan hang",
                "short term bank loans",
            }:
                section_kind = "short_term"
                continue
            if folded_lender in {
                "vay dai han ngan hang",
                "long term bank loans",
            }:
                section_kind = "long_term"
                continue
            if requested_debt_type and section_kind and section_kind != requested_debt_type:
                continue
            subtotal_row = (
                folded_lender in {"tong", "tong cong", "total", "grand total", "cong"}
                or bool(re.match(r"^(?:tong|total|grand total)\b", folded_lender))
                or folded_lender in {
                    "vay ngan han ngan hang",
                    "vay dai han ngan hang",
                    "short term bank loans",
                    "long term bank loans",
                }
            )
            if (
                not lender
                or subtotal_row
                or not _looks_company(lender)
                and not _contains(lender, "bank", "ngan hang", "vietcombank", "bidv", "mb", "acb")
            ):
                continue
            for amount_index in amount_indices:
                amount_raw = row[amount_index].strip(" *")
                amount = _display_amount(amount_raw, context=" ".join((quote, header[amount_index])))
                amount_unit = _lender_source_unit(quote, (header[amount_index],), amount_raw)
                if not amount or not amount_unit:
                    continue
                facts.append(
                    {
                        "kind": "lender_debt",
                        "lender": lender,
                        "amount": amount,
                        "amount_raw": amount_raw,
                        "amount_unit": amount_unit,
                        "period": _column_period(header, amount_index),
                        "balance_role": "row",
                        "source_shape": "table",
                        "source_line": _line_no,
                        # A line number is local to a retrieved chunk.  Keep
                        # the table header and amount column as part of the
                        # coordinate so equal values in another table or
                        # column cannot be collapsed as duplicate evidence.
                        "source_table_line": rows[header_index][0],
                        "source_column": amount_index,
                        "debt_type": section_kind,
                    }
                )
        if facts:
            # A table header with one valid lender column is the strongest
            # source shape in the quote; do not add narrative totals from the
            # same page and accidentally double count the table.
            return tuple(facts)
    return ()


def _industry_observation(quote: str, requested_text: str) -> FinancialDocumentObservation:
    rows = _markdown_rows(quote)
    header_index = _industry_header_index(rows)
    source_anchor = _industry_source_anchor_in_block(quote, rows, header_index)
    # VCB's loan-industry schedule is amount-only and can have an empty
    # row-label header.  Permit that shape only after the local source cue
    # has identified the block as loan/credit by industry; this keeps a
    # company-investment table with the same ``Ngành`` label from producing
    # partial loan facts.
    if header_index is None and source_anchor:
        header_index = _industry_amount_only_header_index(rows)
    if header_index is None:
        return FinancialDocumentObservation(
            FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN, quote, reason="industry_header_unverified"
        )
    if not source_anchor or not _industry_source_anchor_in_block(quote, rows, header_index):
        return FinancialDocumentObservation(
            FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN,
            quote,
            reason="industry_loan_source_anchor_unverified",
        )
    header = rows[header_index][1]
    data_start = header_index + 1
    # Merge a date header with an immediately following unit-only header and
    # skip that unit row when reading data.  This keeps current/prior columns
    # bound to their actual dates instead of selecting the first column.
    if header_index + 1 < len(rows) and any(_period_from_header(cell) for cell in header):
        next_header = rows[header_index + 1][1]
        merged = tuple(
            " ".join(
                part
                for part in (
                    header[column] if column < len(header) else "",
                    next_header[column] if column < len(next_header) else "",
                )
                if part
            )
            for column in range(max(len(header), len(next_header)))
        )
        merged_has_amount = any(
            _contains(cell, "trieu dong", "ty dong", "nghin dong", "vnd") for cell in merged
        )
        merged_has_percentage = any(
            _contains(cell, "ty le", "phan tram", "percentage", "percent") or "%" in cell
            for cell in merged
        )
        if merged_has_amount and (merged_has_percentage or source_anchor):
            header = merged
            data_start += 1
    amount_indices = _amount_column_indices(header)
    percentage_indices = _percentage_column_indices(header)
    amount_index = amount_indices[0] if amount_indices else None
    percentage_index = percentage_indices[0] if percentage_indices else None
    requested_period = _requested_period_from_text(requested_text)
    if requested_period is not None:
        matching_amount = [
            index for index in amount_indices
            if _column_period(header, index) == requested_period
        ]
        matching_percentage = [
            index for index in percentage_indices
            if _column_period(header, index) == requested_period
        ]
        if len(matching_amount) == 1:
            amount_index = matching_amount[0]
        if len(matching_percentage) == 1:
            percentage_index = matching_percentage[0]
    # Some reports put unit-only headers on a second row. Use the first
    # explicit numeric column only when its header clearly carries amount
    # semantics; never reinterpret it as a percentage.
    facts: list[dict[str, Any]] = []
    source_has_loan = _contains(quote, *_INDUSTRY_LOAN_SOURCE_TERMS)
    source_has_industry = _contains(quote, "nganh", "nganh nghe", "sector", "industry")
    for _line, row in rows[data_start:]:
        if not row:
            continue
        label = row[0].strip(" *")
        if not label or _contains(label, "tong", "total"):
            continue
        amount = row[amount_index] if amount_index is not None and amount_index < len(row) else ""
        percentage = row[percentage_index] if percentage_index is not None and percentage_index < len(row) else ""
        amount_value = _display_amount(amount, context=" ".join((quote, header[amount_index] if amount_index is not None and amount_index < len(header) else "")))
        percentage_value = _display_percentage(percentage)
        if not amount_value and not percentage_value:
            continue
        amount_unit = (
            _source_unit(quote, (header[amount_index],), amount)
            if amount_value and amount_index is not None and amount_index < len(header)
            else None
        )
        percentage_unit = (
            "%"
            if percentage_value
            and percentage_index is not None
            and percentage_index < len(header)
            and (
                "%" in header[percentage_index]
                or _contains(header[percentage_index], "ty le", "phan tram", "percentage")
                or "%" in percentage
            )
            else None
        )
        amount_period = (
            _column_period(header, amount_index)
            if amount_index is not None and amount_index < len(header)
            else None
        )
        # A numeric claim only gets a typed value after the source gives us a
        # scale/unit.  Retain the literal raw cell for a scoped observation,
        # while leaving ``amount`` empty when the scale is absent.
        typed_amount = amount_value if amount_unit and amount_unit != "%" else None
        typed_percentage = percentage_value if percentage_unit == "%" else None
        facts.append(
            {
                "kind": "industry_breakdown",
                "industry": label,
                "amount": typed_amount,
                "amount_raw": amount or None,
                "amount_unit": amount_unit,
                "period": amount_period,
                "percentage": typed_percentage,
                "percentage_raw": percentage or None,
                "percentage_unit": percentage_unit,
            }
        )
    requested_amount = _contains(requested_text, "gia tri", "so tien", "amount", "value", "du no")
    requested_percentage = _contains(requested_text, "ty le", "phan tram", "%", "percentage", "percent")
    valid_amount = any(item.get("amount") and item.get("amount_unit") for item in facts)
    valid_percentage = any(item.get("percentage") and item.get("percentage_unit") == "%" for item in facts)
    selected_periods = {
        item.get("period")
        for item in facts
        if item.get("amount") is not None or item.get("percentage") is not None
    }
    # Do not pick the first of two same-shaped columns when the source
    # extractor dropped their dates.  A user-supplied date needs a matching
    # column, and duplicate undated amount/% columns remain ambiguous even if
    # a generic unit line is present.
    ambiguous_columns = (
        (len(amount_indices) > 1 and any(_column_period(header, index) is None for index in amount_indices))
        or (len(percentage_indices) > 1 and any(_column_period(header, index) is None for index in percentage_indices))
    )
    supports = bool(facts) and source_has_loan and source_has_industry
    if requested_amount and not valid_amount:
        supports = False
    if requested_percentage and not valid_percentage:
        supports = False
    if ambiguous_columns or (requested_period is not None and requested_period not in selected_periods):
        supports = False
    return FinancialDocumentObservation(
        FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN,
        quote,
        tuple(facts),
        direct=supports,
        complete=supports and _has_complete_marker(quote),
        supports_requested_fields=supports,
        reason="" if supports else (
            "industry_period_binding_unverified"
            if ambiguous_columns or (requested_period is not None and requested_period not in selected_periods)
            else "industry_amount_or_percentage_unverified"
        ),
        score=12 + len(facts) * 2,
    )


def _borrower_observation(quote: str, requested_text: str) -> FinancialDocumentObservation:
    rows = _markdown_rows(quote)
    source = fold(quote)
    related_only = _contains(source, "ben lien quan", "related parties", "giao dich voi ben lien quan")
    if related_only:
        return FinancialDocumentObservation(
            FinancialDocumentTopic.BORROWER_COMPANIES, quote, reason="related_party_table_not_borrower_evidence"
        )
    header_index = _borrower_name_header_index(rows)
    # A bank-side customer roster is valid only when the table explicitly
    # identifies the borrower/customer column.  Without that column, the
    # first column may be an industry bucket, cash-flow description, or
    # another non-entity label; treating it as a company creates false
    # borrower relations from otherwise relevant bank-report tables.
    if header_index is None:
        return FinancialDocumentObservation(
            FinancialDocumentTopic.BORROWER_COMPANIES,
            quote,
            reason="relation_borrower_unverified",
            score=2,
        )
    industry_index = _header_index(rows, ("nganh", "industry", "sector", "linh vuc"))
    header = rows[header_index][1] if header_index is not None else ()
    # Evaluate direction from the heading and header only.  A data row that
    # happens to say ``đang vay vốn`` cannot establish that the issuer is the
    # lender.
    lines = str(quote).splitlines()
    header_line = rows[header_index][0] if header_index is not None else len(lines)
    direction_context = "\n".join(lines[: header_line + 1])
    direction = "lender_to_borrower" if _explicit_lender_to_borrower(direction_context, header) else None
    if related_only and direction is None:
        return FinancialDocumentObservation(
            FinancialDocumentTopic.BORROWER_COMPANIES, quote, reason="related_party_table_not_borrower_evidence"
        )
    if direction is None:
        return FinancialDocumentObservation(
            FinancialDocumentTopic.BORROWER_COMPANIES, quote, reason="lender_to_borrower_direction_unverified"
        )
    name_index = _borrower_name_column_index(header)
    if name_index is None:
        # Keep the explicit-name requirement even if a future header matcher
        # recognizes a customer-related row that has no usable name cell.
        return FinancialDocumentObservation(
            FinancialDocumentTopic.BORROWER_COMPANIES,
            quote,
            reason="relation_borrower_unverified",
            score=2,
        )
    industry_column = None
    if header:
        industry_column = _column_index(header, ("nganh", "industry", "sector", "linh vuc"))
    start = (header_index + 1) if header_index is not None else 0
    # Inherit an industry filter only from a title/heading before the table.
    # A single row labelled BĐS must not relabel every other company in a
    # mixed-industry table.
    header_line = rows[header_index][0] if header_index is not None else len(str(quote).splitlines())
    prefix = "\n".join(str(quote).splitlines()[: header_line + 1])
    source_real_estate = _contains(prefix, *_REAL_ESTATE_TERMS)
    requested_real_estate = _contains(requested_text, *_REAL_ESTATE_TERMS)
    facts: list[dict[str, Any]] = []
    for _line, row in rows[start:]:
        if name_index >= len(row):
            continue
        name = row[name_index].strip(" *")
        if _contains(name, "tong", "tong cong", "total") or not _looks_legal_company(name):
            continue
        industry = row[industry_column].strip(" *") if industry_column is not None and industry_column < len(row) else ""
        industry_supported = bool(_contains(industry, *_REAL_ESTATE_TERMS) or source_real_estate)
        if requested_real_estate and not industry_supported:
            continue
        fact: dict[str, Any] = {
            "kind": "borrower",
            "borrower": name,
            "relationship": direction,
        }
        if industry:
            fact["industry"] = industry
        elif requested_real_estate and source_real_estate:
            fact["industry"] = "real_estate"
        if requested_real_estate:
            fact["industry_filter"] = "real_estate"
        facts.append(fact)
    direct = bool(facts)
    complete = direct and _has_complete_marker(quote)
    return FinancialDocumentObservation(
        FinancialDocumentTopic.BORROWER_COMPANIES,
        quote,
        tuple(facts),
        direct=direct,
        complete=complete,
        supports_requested_fields=direct,
        relationship_direction=direction,
        reason="" if direct else (
            "named_real_estate_borrowers_unverified"
            if requested_real_estate
            else "relation_borrower_unverified"
        ),
        score=14 + len(facts) * 3,
    )


def _lender_observation(quote: str, requested_text: str) -> FinancialDocumentObservation:
    source = fold(quote)
    if not _contains(source, "ngan hang", "bank", "lender") or not _contains(
        source, "vay", "du no", "khoan vay", "borrow", "debt", "loan"
    ):
        return FinancialDocumentObservation(
            FinancialDocumentTopic.LENDER_DEBT_RANKING, quote, reason="lender_debt_table_unverified"
        )
    facts = _lender_table_facts(quote, requested_text)
    if not facts:
        facts = _lender_narrative_observation_facts(quote, requested_text)
    if not facts:
        rows = _markdown_rows(quote)
        header_index = _header_index(rows, ("ngan hang", "bank", "lender", "ben cho vay", "ten"))
        reason = "lender_amount_columns_unverified" if header_index is not None else "lender_column_unverified"
        return FinancialDocumentObservation(
            FinancialDocumentTopic.LENDER_DEBT_RANKING, quote, reason=reason
        )
    direct = bool(facts) and all(item.get("amount_unit") for item in facts)
    requested_period = _requested_period_from_text(requested_text)
    periods = {str(item.get("period") or "") for item in facts if item.get("period")}
    period_bound = requested_period is None or requested_period in periods
    direct = direct and period_bound
    complete = direct and _lender_complete_marker(quote)
    return FinancialDocumentObservation(
        FinancialDocumentTopic.LENDER_DEBT_RANKING,
        quote,
        tuple(facts),
        direct=direct,
        complete=complete,
        supports_requested_fields=direct,
        reason="" if direct else (
            "lender_period_binding_unverified"
            if requested_period is not None and requested_period not in periods
            else "lender_amounts_unverified"
        ),
        score=14 + len(facts) * 3,
    )


_COLLATERAL_NARRATIVE_ASSETS = (
    "tiền gửi có kỳ hạn",
    "tiền gửi",
    "term deposits",
    "quyền sử dụng đất",
    "land use rights",
    "bất động sản đầu tư",
    "investment property",
    "tài sản cố định hữu hình",
    "tài sản cố định vô hình",
    "tài sản cố định",
    "fixed assets",
    "hàng tồn kho",
    "inventory",
    "dự án",
    "project",
    "nhà máy",
    "factory",
    "cổ phiếu",
    "shares",
)
_NARRATIVE_AMOUNT_RE = re.compile(
    r"(?P<raw>[-+]?\d[\d.,\s]*)\s*(?P<unit>nghìn|nghin|triệu|trieu|tỷ|ty)\s*(?P<currency>đồng|dong|VND|USD|EUR)",
    re.IGNORECASE,
)
_WRITTEN_PERIOD_RE = re.compile(
    r"(?P<day>\d{1,2})\s+tháng\s+(?P<month>\d{1,2})\s+năm\s+(?P<year>20\d{2})",
    re.IGNORECASE,
)


def _relation_source_issuer(content: str) -> str | None:
    """Read an issuer heading before the first table in a bounded chunk.

    A bank name occurring in a body row is not an issuer identity.  Limiting
    this lookup to the pre-table heading area avoids promoting a lender name
    to the reporting company when a consolidated note lists several banks.
    """

    lines = str(content or "").splitlines()
    for line in lines[:40]:
        surface = re.sub(r"<!--.*?-->", "", line).strip(" -*_#\t")
        if not surface or "|" in surface:
            continue
        value = fold(surface)
        if not any(
            marker in value
            for marker in (
                "cong ty co phan",
                "cong ty tnhh",
                "tap doan",
                "corporation",
                "company",
                "group",
                "ngan hang tmcp",
                "ngan hang thuong mai",
            )
        ):
            continue
        # Numbered note headings such as ``24. VAY`` are not issuers.  Keep
        # the actual legal-name cue only.
        if re.fullmatch(r"[\d.() -]+.*", surface) and not any(
            marker in value
            for marker in ("cong ty", "tap doan", "corporation", "company", "group", "ngan hang")
        ):
            continue
        return re.sub(r"\s+", " ", surface).strip()
    return None


def _relation_is_bank_issuer(issuer: str | None) -> bool:
    value = fold(issuer or "")
    return bool(value) and (
        relation_lender_key("", issuer) is not None
        or
        "ngan hang" in value
        or "commercial bank" in value
        or "bank corporation" in value
    )


def _relation_table_quote(content: str, aliases: tuple[str, ...]) -> str | None:
    """Select one local lender row and its adjacent table only."""

    lines = str(content or "").splitlines()
    alias_lines = [
        index
        for index, line in enumerate(lines)
        if any(_alias_occurs(line, alias) for alias in aliases)
    ]
    if not alias_lines:
        return None
    for hit in alias_lines:
        if "|" not in lines[hit]:
            continue
        start = hit
        while start > 0 and "|" in lines[start - 1] and lines[start - 1].strip():
            start -= 1
        end = hit + 1
        while end < len(lines) and "|" in lines[end] and lines[end].strip():
            end += 1
        block = "\n".join(lines[start:end]).strip()
        rows = _markdown_rows(block)
        if not rows:
            continue
        header_index = _header_index(rows, ("ben cho vay", "ngan hang", "bank", "lender"))
        if header_index is None:
            continue
        header = rows[header_index][1]
        if not any(_alias_occurs(" ".join(row), alias) for _line, row in rows[header_index + 1 :] for alias in aliases):
            continue
        # Retain a nearby note title/issuer for a source receipt, but never
        # bridge across a non-title prose paragraph.
        # A short explanatory sentence often sits between the loan heading
        # and the markdown table.  Walk a bounded preamble and retain the
        # earliest nearby title/issuer line; a generic table still has to
        # satisfy the loan signal below before it is accepted.
        prefix_candidates: list[int] = []
        for index in range(max(0, start - 18), start):
            line = lines[index]
            if (
                line.lstrip().startswith("#")
                or re.match(r"^\s*\d+(?:\.\d+)*[.)]", line)
                or _contains(line, "don vi", "dvt", "unit")
                or _relation_source_issuer(line)
            ):
                prefix_candidates.append(index)
        prefix_start = min(prefix_candidates) if prefix_candidates else start
        return "\n".join(lines[prefix_start:end]).strip() or block
    return None


def _relation_amount_column(
    rows: tuple[tuple[int, tuple[str, ...]], ...],
    header_index: int,
    period_end: str | None = None,
) -> tuple[int, tuple[str, ...]] | None:
    """Resolve an explicitly unitized amount column in a local lender table."""

    header = rows[header_index][1]
    possible_next = rows[header_index + 1][1] if header_index + 1 < len(rows) else ()
    # Merge a second header row only when it is clearly a unit/header row.
    # The first data row often contains ``VND`` too; using it as a header can
    # silently select a prior-period or currency column.
    next_row = possible_next if (
        possible_next
        and any(
            _contains(cell, "nguyen te", "triệu", "trieu", "nghìn", "nghin", "ty dong", "vnd", "unit", "%")
            for cell in possible_next
        )
        and not any(_number(cell) is not None for cell in possible_next)
    ) else ()
    width = max(len(header), len(next_row))
    merged = tuple(
        " ".join(
            part
            for part in (
                header[index] if index < len(header) else "",
                next_row[index] if index < len(next_row) else "",
            )
            if part
        )
        for index in range(width)
    )
    candidates = []
    for index, cell in enumerate(merged):
        if _contains(cell, "nguyen te", "currency", "ky han", "maturity", "tai san"):
            continue
        if _contains(cell, "so cuoi ky", "du no", "gia tri", "amount", "value", "so tien", "khoan vay") or _source_unit(cell, (cell,)):
            unit = _source_unit(" ".join(merged), (cell,))
            if unit and unit != "%":
                candidates.append((index, unit))
    if not candidates:
        return None
    if len(candidates) > 1 and period_end:
        matching = [
            candidate
            for candidate in candidates
            if _column_period(merged, candidate[0]) == str(period_end)
        ]
        if len(matching) == 1:
            return matching[0][0], merged
    if len(candidates) > 1:
        # Keep an explicit sentinel for an ambiguous amount layout.  The
        # caller must distinguish this from a table that simply has no
        # amount column: a lender row with two unbound amount columns cannot
        # prove a positive current relation.
        return -1, merged
    column_period = _column_period(merged, candidates[0][0])
    if period_end and column_period and column_period != str(period_end):
        # A single amount column can still be the prior-period schedule.  A
        # report-level period must not silently relabel that explicit source
        # date as the requested/current period.
        return -1, merged
    return candidates[0][0], merged


def _relation_current_loan_signal(context: str) -> bool:
    value = fold(context)
    if _contains(value, "lai suat tham chieu", "reference interest", "benchmark"):
        return False
    # A guarantee note may mention somebody else's loan and even name the
    # lender.  It does not make the reporting issuer the borrower.  Require a
    # separate current-loan table/narrative rather than letting the generic
    # ``khoản vay`` word authorize the relation.
    if re.search(r"\b(?:bao lanh|guarantee)\b.{0,120}\b(?:khoan vay|vay)\b", value) or re.search(
        r"\b(?:khoan vay|vay)\b.{0,120}\b(?:bao lanh|guarantee)\b", value
    ):
        return False
    if _contains(value, "phat hanh trai phieu", "trai phieu", "bond") and not _contains(
        value, "ben cho vay", "khoan vay", "vay ngan han", "vay dai han", "loan"
    ):
        return False
    if _contains(value, "tien gui", "deposit", "bao lanh", "guarantee") and not _contains(
        value, "ben cho vay", "khoan vay", "vay ngan han", "vay dai han"
    ):
        return False
    if _contains(value, "tat toan", "da thanh toan het", "settled", "da thanh ly") and not _contains(
        value, "ben cho vay", "du no", "so cuoi ky"
    ):
        return False
    return _contains(
        value,
        "ben cho vay",
        "khoan vay",
        "vay ngan han",
        "vay dai han",
        "du no vay",
        "vay ngan hang",
        "loan from",
        "borrowed from",
    )


def extract_financial_document_relation_observation(
    content: str,
    *,
    lender_aliases: tuple[str, ...],
    requested_text: str = "",
    source_issuer: str | None = None,
    source_ticker: str | None = None,
    consolidated: bool | None = None,
    period_end: str | None = None,
    lender_ticker: str | None = None,
) -> FinancialDocumentObservation | None:
    """Extract a bounded lender-to-borrower observation from one source.

    A lender row proves a relation and, for a consolidated report, a group
    exposure.  It does not prove that the report parent is the exact legal
    borrower or that the listed rows are a complete borrower roster.
    """

    aliases = tuple(alias for alias in lender_aliases if str(alias).strip())
    if not aliases:
        return None
    issuer = str(source_issuer or _relation_source_issuer(content) or "").strip()
    if not issuer or _relation_is_bank_issuer(issuer):
        return FinancialDocumentObservation(
            FinancialDocumentTopic.BORROWER_COMPANIES,
            str(content or "")[:2400],
            reason="source_bank_report_not_borrower_evidence",
        )
    quote = _relation_table_quote(content, aliases)
    if quote:
        rows = _markdown_rows(quote)
        header_index = _header_index(rows, ("ben cho vay", "ngan hang", "bank", "lender"))
        header = rows[header_index][1] if header_index is not None else ()
        lender_index = _column_index(header, ("ben cho vay", "ngan hang", "bank", "lender"))
        amount_column = _relation_amount_column(rows, header_index, period_end=period_end) if header_index is not None else None
        amount_index, merged_header = amount_column if amount_column is not None else (None, ())
        amount_column_unbound = amount_index == -1 or (
            amount_index is not None
            and period_end is None
            and _column_period(merged_header, amount_index) is None
        )
        if amount_column_unbound:
            # Several explicit amount columns remain unbound to the requested
            # period.  Preserve the source hit as a limitation, but do not
            # let the generic narrative matcher promote the same table row to
            # a current borrower relation.
            return FinancialDocumentObservation(
                FinancialDocumentTopic.BORROWER_COMPANIES,
                quote,
                reason="relation_period_unverified",
                score=8,
            )
        row_facts: list[dict[str, Any]] = []
        if header_index is not None and lender_index is not None:
            for _line, row in rows[header_index + 1 :]:
                if lender_index >= len(row) or not any(_alias_occurs(row[lender_index], alias) for alias in aliases):
                    continue
                lender_surface = row[lender_index].strip(" *")
                fact: dict[str, Any] = {
                    "kind": "borrower_company",
                    "borrower": issuer,
                    "relationship": "lender_to_borrower",
                    "lender": lender_surface,
                    "lender_ticker": relation_lender_key(requested_text, lender_ticker),
                    "borrower_scope": (
                        "consolidated_group_reference"
                        if consolidated is True or _contains(quote, "hop nhat", "consolidated")
                        else "legal_entity"
                        if consolidated is False
                        else "reporting_entity_reference"
                    ),
                    "exact_legal_borrower_confirmed": bool(
                        consolidated is False and not _contains(quote, "hop nhat", "consolidated")
                    ),
                    "source_issuer": issuer,
                    "source_ticker": str(source_ticker or "").upper() or None,
                }
                if amount_index is not None and amount_index < len(row):
                    raw_amount = row[amount_index].strip(" *")
                    amount_unit = _source_unit(quote, (merged_header[amount_index],), raw_amount)
                    amount = _display_amount(raw_amount, context=f"{quote} {merged_header[amount_index]}") if amount_unit else ""
                    if amount and amount_unit:
                        fact.update({"amount": amount, "amount_raw": raw_amount, "amount_unit": amount_unit})
                # A lender row with ``-``/zero in the outstanding column is
                # not evidence of a current borrower relation.  Keep rows
                # with an explicit positive outstanding amount; a table-wide
                # loan heading cannot promote an adjacent empty/prior-only
                # row to a current relation.
                if fact.get("amount") is not None:
                    try:
                        if Decimal(str(fact["amount"])) <= 0:
                            continue
                    except (InvalidOperation, ValueError):
                        continue
                elif amount_index is not None:
                    continue
                row_facts.append(fact)
        if row_facts and _relation_current_loan_signal(quote):
            canonical = relation_lender_canonical_name(requested_text, lender_ticker)
            for fact in row_facts:
                fact["lender_canonical"] = canonical
            return FinancialDocumentObservation(
                FinancialDocumentTopic.BORROWER_COMPANIES,
                quote,
                tuple(row_facts),
                direct=True,
                complete=False,
                supports_requested_fields=True,
                relationship_direction="lender_to_borrower",
                reason="",
                score=24 + len(row_facts) * 3,
            )
    # Narrative path is intentionally stricter than a table row.  It cannot
    # use a benchmark/bond/deposit mention as a borrower relationship.
    lines = str(content or "").splitlines()
    for index, line in enumerate(lines):
        if not any(_alias_occurs(line, alias) for alias in aliases):
            continue
        context = "\n".join(lines[max(0, index - 2) : min(len(lines), index + 3)])
        if not _relation_current_loan_signal(context):
            continue
        # The bank alias and the loan predicate must occur in the same short
        # clause.  A distant ``từ/tại/với`` elsewhere in a paragraph is not a
        # directional borrower proof.
        if not any(
            re.search(
                rf"\b(?:khoan vay|du no|vay(?:\s+von|\s+ngan hang)?)\b.{{0,42}}\b(?:tu|tai|voi|from|at|with)\b.{{0,42}}{re.escape(fold(alias))}",
                fold(context),
            )
            or re.search(
                rf"{re.escape(fold(alias))}.{{0,42}}\b(?:ben cho vay|cho vay|khoan vay|du no|loan to customer|loans to customers)\b",
                fold(context),
            )
            or re.search(
                rf"{re.escape(fold(alias))}.{{0,42}}\bcho\b.{{0,24}}\b(?:cong ty|doanh nghiep|khach hang|customer|company)\b.{{0,20}}\bvay\b",
                fold(context),
            )
            for alias in aliases
        ):
            continue
        fact = {
            "kind": "borrower_company",
            "borrower": issuer,
            "relationship": "lender_to_borrower",
            "lender": next((alias for alias in aliases if _alias_occurs(line, alias)), ""),
            "lender_ticker": relation_lender_key(requested_text, lender_ticker),
            "borrower_scope": (
                "consolidated_group_reference"
                if consolidated is True or _contains(context, "hop nhat", "consolidated")
                else "legal_entity"
                if consolidated is False
                else "reporting_entity_reference"
            ),
            "exact_legal_borrower_confirmed": bool(
                consolidated is False and not _contains(context, "hop nhat", "consolidated")
            ),
            "source_issuer": issuer,
            "source_ticker": str(source_ticker or "").upper() or None,
        }
        return FinancialDocumentObservation(
            FinancialDocumentTopic.BORROWER_COMPANIES,
            context,
            (fact,),
            direct=True,
            complete=False,
            supports_requested_fields=True,
            relationship_direction="lender_to_borrower",
            score=18,
        )
    # Keep a bounded topic hit when a source block exists but its role cannot
    # be proven.  This lets the caller preserve the actual limitation.
    if quote or any(_alias_occurs(content, alias) for alias in aliases):
        return FinancialDocumentObservation(
            FinancialDocumentTopic.BORROWER_COMPANIES,
            quote or str(content or "")[:2400],
            reason="lender_to_borrower_direction_unverified",
            score=2,
        )
    return None


_RELATION_INDUSTRY_ROSTER_TERMS = (
    "cong ty con",
    "cong ty lien ket",
    "subsidiar",
    "associate",
    "danh sach cong ty",
    "dau tu vao cong ty",
    "investment in associates",
)
_RELATION_INDUSTRY_INVESTMENT_TERMS = (
    "ty le von gop",
    "gia goc",
    "gia tri ghi so",
    "dau tu vao cong ty",
    "investment in associates",
)


def _relation_industry_entity_match(line: str, entity_names: tuple[str, ...]) -> str | None:
    """Return a sufficiently specific named borrower present in one row."""

    for raw_name in entity_names:
        name = str(raw_name or "").strip()
        folded_name = fold(name)
        # Tickers and initials are not legal-entity evidence.  A row that only
        # contains ``ASG`` must not be treated as an exact match for an issuer
        # merely because the report was retrieved under that ticker.
        if len(folded_name) < 8 or not _contains(
            folded_name,
            "cong ty",
            "tap doan",
            "corporation",
            "company",
            "group",
        ):
            continue
        if _alias_occurs(line, name):
            return name
    return None


def extract_relation_industry_evidence(
    content: str,
    *,
    entity_names: tuple[str, ...] = (),
) -> dict[str, Any] | None:
    """Find entity-bound issuer activity evidence in one exact version.

    A real-estate phrase in a consolidated report is not enough by itself:
    subsidiary/associate rosters and investment schedules often contain the
    same words.  Non-table principal-activity prose is accepted as issuer
    activity.  A table or roster row is accepted only when it contains the
    full named borrower supplied by the relation observation.
    """

    lines = str(content or "").splitlines()
    normalized_entities = tuple(
        dict.fromkeys(str(name).strip() for name in entity_names if str(name).strip())
    )
    for index, line in enumerate(lines):
        value = fold(line)
        if not _contains(value, *_REAL_ESTATE_TERMS):
            continue
        if _contains(
            value,
            "khong bao gom",
            "khong phai",
            "excluding",
            "not including",
        ):
            continue
        if not (
            _contains(
                value,
                "hoat dong chinh",
                "linh vuc kinh doanh",
                "nganh nghe kinh doanh",
                "principal activities",
                "business activities",
            )
            or _contains(
                value,
                "phat trien va kinh doanh",
                "dau tu va kinh doanh",
                "kinh doanh bat dong san",
                "real estate business",
            )
        ):
            continue

        local_start = max(0, index - 6)
        # Keep the current activity sentence out of the structural context.
        # Consolidated reports commonly say ``Công ty và các công ty con`` in
        # the issuer's own activity description; that phrase alone is not a
        # subsidiary roster.  Structured rows/headings in the preceding
        # window remain guarded below.
        prior_context = fold("\n".join(lines[local_start:index]))
        local_context = fold("\n".join(lines[local_start : index + 1]))
        entity_match = _relation_industry_entity_match(line, normalized_entities)
        # A pipe on the matched line is a row marker.  Do not let an earlier
        # table in a page-sized chunk taint an issuer-level sentence several
        # lines later.  Heading cues still guard a row whose text is split
        # across extracted lines.
        table_row = "|" in line
        roster_context = _contains(prior_context, *_RELATION_INDUSTRY_ROSTER_TERMS) and (
            any("|" in lines[pos] for pos in range(local_start, index))
            or _contains(
                prior_context,
                "cau truc tap doan",
                "danh sach cong ty",
                "danh sach cac cong ty",
                "công ty con được hợp nhất",
                "cong ty con duoc hop nhat",
            )
        )
        investment_context = _contains(prior_context, *_RELATION_INDUSTRY_INVESTMENT_TERMS) and (
            any("|" in lines[pos] for pos in range(local_start, index))
            or _contains(
                prior_context,
                "dau tu vao cac cong ty",
                "dau tu vao cong ty lien ket",
                "investment in associates",
            )
        )

        # A subsidiary/associate or investment row is useful only when the
        # exact borrower name is in that same row.  This prevents a single
        # subsidiary's BĐS activity from relabelling every issuer relation in
        # the source document.
        if (table_row or roster_context or investment_context) and not entity_match:
            continue

        # An issuer-level activity sentence should have either an explicit
        # activity subject or a nearby legal-name heading.  This still accepts
        # the common ``Hoạt động kinh doanh chính của Tập đoàn ...`` form while
        # avoiding an isolated collateral/investment mention.
        nearby_heading = any(
            _contains(
                fold(lines[pos]),
                "cong ty co phan",
                "cong ty tnhh",
                "tap doan",
                "corporation",
                "company",
                "group",
            )
            and "|" not in lines[pos]
            for pos in range(max(0, index - 2), index)
        )
        issuer_activity_section = any(
            _contains(
                fold(lines[pos]),
                "linh vuc va nganh nghe kinh doanh chinh",
                "dac diem hoat dong cua doanh nghiep",
                "principal activities",
                "business activities",
            )
            and "|" not in lines[pos]
            for pos in range(max(0, index - 12), index)
        )
        explicit_activity_subject = _contains(
            value,
            "hoat dong kinh doanh chinh cua tap doan",
            "hoat dong chinh cua tap doan",
            "hoat dong kinh doanh chinh cua cong ty",
            "hoat dong chinh cua cong ty",
            "principal activities of the group",
            "linh vuc kinh doanh:",
            "nganh nghe kinh doanh:",
        )
        if (
            not entity_match
            and not nearby_heading
            and not explicit_activity_subject
            and not issuer_activity_section
        ):
            continue

        # A bullet is already a self-contained source sentence.  Starting at
        # the bullet avoids carrying an immediately preceding disclaimer or
        # unrelated activity bullet into the evidence quote.
        start = index if line.lstrip().startswith(("-", "*")) else max(0, index - 1)
        end = min(len(lines), index + 2)
        quote = "\n".join(lines[start:end]).strip()
        evidence = {
            "industry": "real_estate",
            "industry_label": "bất động sản",
            "quote": quote,
            "industry_evidence_scope": "borrower_row" if entity_match else "issuer_activity",
        }
        if entity_match:
            evidence["matched_entity"] = entity_match
        return evidence
    return None


def _narrative_period_before(line: str, position: int) -> str | None:
    prefix = str(line or "")[:position]
    matches = list(_PERIOD_CELL_RE.finditer(prefix))
    if matches:
        return _period_from_header(matches[-1].group(0))
    matches = list(_WRITTEN_PERIOD_RE.finditer(prefix))
    if matches:
        match = matches[-1]
        return f"{int(match.group('year')):04d}-{int(match.group('month')):02d}-{int(match.group('day')):02d}"
    return None


def _surface_term_position(line: str, term: str) -> int:
    """Return an index into the original line for a folded descriptor.

    ``fold`` removes combining marks and punctuation, so an index obtained
    from the folded string cannot safely be sliced back into the source (it
    was the cause of the leading ``ủa`` in one fixed-asset observation).
    Prefer a case-insensitive literal match and use a small character map for
    accent or punctuation variants.
    """

    source = str(line or "")
    needle = str(term or "")
    if not source or not needle:
        return -1
    literal = source.casefold().find(needle.casefold())
    if literal >= 0:
        return literal
    folded_source_parts: list[str] = []
    source_positions: list[int] = []
    for index, character in enumerate(source):
        folded_character = fold(character)
        if not folded_character:
            continue
        folded_source_parts.append(folded_character)
        source_positions.extend([index] * len(folded_character))
    folded_source = "".join(folded_source_parts)
    folded_needle = fold(needle)
    folded_index = folded_source.find(folded_needle)
    if folded_index < 0 or folded_index >= len(source_positions):
        return -1
    return source_positions[folded_index]


def _collateral_narrative_facts(quote: str) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    for line in str(quote or "").splitlines():
        if not _contains(line, *_COLLATERAL_TERMS):
            continue
        # Find an asset descriptor rather than treating the generic phrase
        # ``tài sản thế chấp`` as the asset itself.
        descriptor = next(
            (
                term
                for term in _COLLATERAL_NARRATIVE_ASSETS
                if _contains(line, term)
            ),
            None,
        )
        if descriptor is None:
            continue
        descriptor_pos = _surface_term_position(line, descriptor)
        if descriptor_pos < 0:
            descriptor_pos = 0
        # Keep the descriptor itself as the label.  Predicate text such as
        # ``được thế chấp để đảm bảo ...`` describes the relationship and is
        # not an asset name.  A bounded descriptor is also safer for source
        # lines that start mid-bullet or contain an adjacent disclosure.
        descriptor_surface = line[descriptor_pos : descriptor_pos + len(descriptor)].strip()
        label = descriptor_surface or descriptor
        remainder = line[descriptor_pos:]
        amount_match = _NARRATIVE_AMOUNT_RE.search(remainder)
        if amount_match:
            raw = amount_match.group("raw").strip()
            amount = _display_amount(raw, context=line)
            unit = fold(f"{amount_match.group('unit')} {amount_match.group('currency')}")
            if amount:
                facts.append(
                    {
                        "kind": "collateral",
                        "asset_or_project": label,
                        "asset_type": "project" if _contains(label, "du an", "project") else "asset",
                        "relationship": "collateral_for_debt",
                        "amount": amount,
                        "amount_raw": amount_match.group(0).strip(),
                        "amount_unit": unit,
                        "period": _narrative_period_before(line, descriptor_pos + amount_match.start()),
                    }
                )
        elif label:
            facts.append(
                {
                    "kind": "collateral",
                    "asset_or_project": label,
                    "asset_type": "project" if _contains(label, "du an", "project") else "asset",
                    "relationship": "collateral_for_debt",
                }
            )
    return facts


def _collateral_observation(quote: str, requested_text: str) -> FinancialDocumentObservation:
    source = fold(quote)
    if not _contains(source, *_COLLATERAL_TERMS):
        return FinancialDocumentObservation(
            FinancialDocumentTopic.COLLATERAL_ASSETS, quote, reason="collateral_relationship_unverified"
        )
    rows = _markdown_rows(quote)
    header_index = _header_index(rows, ("tai san", "asset", "du an", "project", "mo ta", "description", "ten"))
    facts: list[dict[str, Any]] = []
    if header_index is not None:
        header = rows[header_index][1]
        name_index = _column_index(header, ("tai san", "asset", "du an", "project", "mo ta", "description", "ten")) or 0
        for _line, row in rows[header_index + 1 :]:
            if name_index >= len(row):
                continue
            label = row[name_index].strip(" *")
            if not label or _contains(label, "tong", "total", "tai san bao dam", "collateral"):
                continue
            if not re.search(r"[A-Za-zÀ-ỹ]", label):
                continue
            facts.append(
                {
                    "kind": "collateral",
                    "asset_or_project": label,
                    "asset_type": "project" if _contains(label, "du an", "project") else "asset",
                    "relationship": "collateral_for_debt",
                }
            )
    # Narrative collateral disclosures are common for deposits, fixed assets,
    # land-use rights, and projects.  Keep only an asset descriptor and its
    # explicitly-unitized amount; do not absorb an adjacent receivables table.
    narrative_facts = _collateral_narrative_facts(quote)
    if narrative_facts:
        facts.extend(narrative_facts)
    direct = bool(facts)
    complete = direct and _has_complete_marker(quote)
    return FinancialDocumentObservation(
        FinancialDocumentTopic.COLLATERAL_ASSETS,
        quote,
        tuple(facts),
        direct=direct,
        complete=complete,
        supports_requested_fields=direct,
        relationship_direction="collateral_for_debt" if direct else None,
        reason="" if direct else "named_collateral_unverified",
        score=12 + len(facts) * 2,
    )


def extract_financial_document_observation(
    content: str,
    topic: FinancialDocumentTopic | str,
    *,
    requested_text: str = "",
) -> FinancialDocumentObservation | None:
    """Extract one guarded observation from a source chunk.

    ``None`` means the chunk has no topic anchor.  A returned observation may
    still be unsupported or incomplete; callers must inspect ``direct`` and
    ``complete`` before publishing or deriving claims.
    """

    normalized = topic_spec(topic)
    if normalized is None:
        return None
    topic_value = normalized.topic
    quote = _topic_quote(content, topic_value)
    if not quote:
        return None
    if topic_value == FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN:
        return _industry_observation(quote, requested_text)
    if topic_value == FinancialDocumentTopic.BORROWER_COMPANIES:
        return _borrower_observation(quote, requested_text)
    if topic_value == FinancialDocumentTopic.LENDER_DEBT_RANKING:
        return _lender_observation(quote, requested_text)
    return _collateral_observation(quote, requested_text)


__all__ = [
    "DEPOSIT_AT_BANK_UNSUPPORTED_REASON",
    "DEPOSIT_REQUEST_ASSET_AT_BANK",
    "DEPOSIT_REQUEST_CUSTOMER_LIABILITY",
    "FinancialDocumentTopic",
    "FinancialDocumentTopicSpec",
    "FinancialDocumentObservation",
    "RelationLenderAliasSet",
    "classify_deposit_request",
    "classify_financial_document_request",
    "classify_financial_document_topics",
    "extract_financial_document_observation",
    "extract_financial_document_relation_observation",
    "extract_relation_industry_evidence",
    "fold",
    "is_financial_document_request",
    "relation_lender_aliases",
    "relation_lender_canonical_name",
    "relation_lender_key",
    "topic_search_aliases",
    "topic_spec",
]
