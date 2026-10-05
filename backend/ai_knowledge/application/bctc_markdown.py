from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any


BCTC_FULL_MD_SCHEMA = "bctc-full-md/v1"

CANONICAL_FILENAME_RE = re.compile(
    r"^(?P<ticker>[A-Z0-9]{2,16})__(?P<period_end>\d{4}-\d{2}-\d{2})__"
    r"(?P<scope>HN|SINGLE)__"
    r"(?P<kind>ANNUAL_AUDITED|INTERIM_REVIEWED|QUARTERLY)\.md$",
    re.IGNORECASE,
)
FULL_EXPORT_FILENAME_RE = re.compile(
    r"^(?P<ticker>[A-Z0-9]{2,16})_(?P<year>\d{4})"
    r"(?:_(?P<quarter>Q[1-4]))?_FULL\.md$",
    re.IGNORECASE,
)
SOURCE_TICKER_RE = re.compile(
    r"^(?P<ticker>[A-Z0-9]{2,16})_BCTC(?:_|\.|$)",
    re.IGNORECASE,
)
TICKER_RE = re.compile(r"^[A-Z0-9]{2,16}$")
_REPORTER_DIRECT_ID_RE = re.compile(
    r"^(?:(?:co|la)\s+)?(?:ma so thue|ma so doanh nghiep)\s*"
    r"(?P<historical>cu|truoc day|former|previous)?\s*"
    r"(?:(?::|la|so)\s*)?(?P<code>\d{10,14})\b",
    re.IGNORECASE,
)
_REPORTER_REGISTRATION_RE = re.compile(
    r"\b(?:duoc thanh lap va hoat dong theo|hoat dong theo)\s+"
    r"giay chung nhan dang ky kinh doanh\s+"
    r"(?P<historical>cu|truoc day|former|previous)?\s*"
    r"so\s+(?P<code>\d{10,14})\b",
    re.IGNORECASE,
)
_THIRD_PARTY_CONTEXT_RE = re.compile(
    r"\b(?:hop dong voi|doi tac|counterparty|bao lanh cho|khach hang|"
    r"nha cung cap|supplier|cong ty con|cong ty lien ket|subsidiary|"
    r"kiem toan|auditor)\b",
    re.IGNORECASE,
)
_HISTORICAL_ID_CONTEXT_RE = re.compile(
    r"\b(?:truoc day|formerly|previous|historical|old|ma so thue cu|"
    r"ma so doanh nghiep cu|giay chung nhan dang ky kinh doanh cu)\b",
    re.IGNORECASE,
)
_REPORTER_SELF_CLAUSE_RE = re.compile(
    r"^(?:la|co ma so (?:thue|doanh nghiep)|duoc|dang|ma so thue|ma so doanh nghiep|"
    r"sau day goi (?:tat )?la)\b",
    re.IGNORECASE,
)

PAGE_MARKER_RE = re.compile(
    r"<!--\s*page:\s*(?P<page>\d+)\s*;\s*source:\s*(?P<source>[^;>]+?)"
    r"(?P<tail>(?:\s*;\s*[^>]+?)?)\s*-->",
    re.IGNORECASE,
)

STATEMENT_FORM_RE = re.compile(
    r"\bB\s*0(?P<number>[1239])(?P<variant>[A-Z]?)\s*"
    r"(?:-\s*(?P<suffix>[A-Z]+(?:\s*/\s*[A-Z]+)?))?\b"
)

REPORT_TYPE_ALIASES = {
    "Q1": "quarterly_financial_statement",
    "Q2": "quarterly_financial_statement",
    "Q3": "quarterly_financial_statement",
    "Q4": "quarterly_financial_statement",
    "QUARTERLY": "quarterly_financial_statement",
    "QUARTERLY_FINANCIAL_STATEMENT": "quarterly_financial_statement",
    "AUDITED": "annual_audited_financial_statement",
    "ANNUAL_AUDITED": "annual_audited_financial_statement",
    "ANNUAL_AUDITED_FINANCIAL_STATEMENT": "annual_audited_financial_statement",
    "KIEM_TOAN": "annual_audited_financial_statement",
    "REVIEWED": "interim_reviewed_financial_statement",
    "INTERIM_REVIEWED": "interim_reviewed_financial_statement",
    "INTERIM_REVIEWED_FINANCIAL_STATEMENT": "interim_reviewed_financial_statement",
    "SOAT_XET": "interim_reviewed_financial_statement",
}

STATEMENT_FAMILY_BY_NUMBER = {
    "1": "balance_sheet",
    "2": "income_statement",
    "3": "cash_flow",
    "9": "financial_note",
}

STATEMENT_TITLE_PATTERNS = (
    ("balance_sheet", ("BAO CAO TINH HINH TAI CHINH", "BANG CAN DOI KE TOAN")),
    ("income_statement", ("BAO CAO KET QUA HOAT DONG KINH DOANH",)),
    ("cash_flow", ("BAO CAO LUU CHUYEN TIEN TE",)),
    ("financial_note", ("THUYET MINH BAO CAO TAI CHINH",)),
)


class BctcMetadataError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class BctcPageMarker:
    page: int
    source: str
    printed_page: str | None = None
    attributes: tuple[tuple[str, str], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        value: dict[str, Any] = {
            "page": self.page,
            "source_page_file": self.source,
        }
        if self.printed_page is not None:
            value["printed_page"] = self.printed_page
        if self.attributes:
            value["page_marker_attributes"] = dict(self.attributes)
        return value


@dataclass(frozen=True)
class StatementFamily:
    family: str
    form_code: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"family": self.family, "form_code": self.form_code}


@dataclass(frozen=True)
class _FilenameIdentity:
    contract: str
    ticker: str
    period_end: str
    report_type: str
    consolidated: bool | None


def _fold(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        character
        for character in unicodedata.normalize("NFD", translated).upper()
        if unicodedata.category(character) != "Mn"
    )


def _normalized_token(value: Any) -> str:
    folded = _fold(str(value or "").strip())
    return re.sub(r"[\s/-]+", "_", folded).strip("_")


def normalize_report_type(value: Any) -> str:
    token = _normalized_token(value)
    normalized = REPORT_TYPE_ALIASES.get(token)
    if normalized is None:
        raise BctcMetadataError("unsupported_report_type", repr(value))
    return normalized


def _quarter_end(year: int, quarter: str) -> str:
    month, day = {
        "Q1": (3, 31),
        "Q2": (6, 30),
        "Q3": (9, 30),
        "Q4": (12, 31),
    }[quarter]
    return date(year, month, day).isoformat()


def _filename_identity(filename: str) -> _FilenameIdentity:
    canonical = CANONICAL_FILENAME_RE.fullmatch(filename)
    if canonical:
        return _FilenameIdentity(
            contract="canonical_v1",
            ticker=canonical.group("ticker").upper(),
            period_end=canonical.group("period_end"),
            report_type={
                "ANNUAL_AUDITED": "annual_audited_financial_statement",
                "INTERIM_REVIEWED": "interim_reviewed_financial_statement",
                "QUARTERLY": "quarterly_financial_statement",
            }[canonical.group("kind").upper()],
            consolidated=canonical.group("scope").upper() == "HN",
        )

    exported = FULL_EXPORT_FILENAME_RE.fullmatch(filename)
    if exported:
        year = int(exported.group("year"))
        quarter = (exported.group("quarter") or "").upper()
        return _FilenameIdentity(
            contract="full_export_v1",
            ticker=exported.group("ticker").upper(),
            period_end=(
                _quarter_end(year, quarter)
                if quarter
                else date(year, 12, 31).isoformat()
            ),
            report_type=(
                "quarterly_financial_statement"
                if quarter
                else "annual_audited_financial_statement"
            ),
            consolidated=None,
        )
    raise BctcMetadataError("invalid_filename", filename)


def _source_ticker(source_file: str) -> str | None:
    match = SOURCE_TICKER_RE.match(Path(source_file).name)
    return match.group("ticker").upper() if match else None


def _required_text(
    metadata: dict[str, Any],
    key: str,
    *,
    code: str = "missing_metadata",
) -> str:
    value = metadata.get(key)
    if not isinstance(value, str) or not value.strip():
        raise BctcMetadataError(code, key)
    return value.strip()


def normalize_bctc_metadata(
    metadata: dict[str, Any],
    filename: str,
) -> dict[str, Any]:
    """Normalize an immutable BCTC Markdown identity before persistence.

    Both the canonical filename and ``TICKER_YEAR[_Qn]_FULL.md`` export
    convention are accepted. Business identity is never inferred from prose;
    conflicts between frontmatter and filenames are rejected.
    """

    normalized = dict(metadata)
    if normalized.get("schema") != BCTC_FULL_MD_SCHEMA:
        raise BctcMetadataError(
            "unsupported_schema",
            repr(normalized.get("schema")),
        )

    source_file = _required_text(normalized, "source_file")
    company_name = _required_text(
        normalized,
        "company_name",
        code="missing_identity",
    )
    report_title = _required_text(normalized, "report_title")
    language = _required_text(normalized, "language")
    identity = _filename_identity(filename)

    declared_ticker = str(normalized.get("ticker") or "").strip().upper()
    source_ticker = _source_ticker(source_file)
    ticker_candidates = {
        candidate
        for candidate in (declared_ticker, source_ticker, identity.ticker)
        if candidate
    }
    if not ticker_candidates:
        raise BctcMetadataError("missing_identity", "ticker")
    if len(ticker_candidates) != 1:
        raise BctcMetadataError(
            "identity_mismatch",
            f"ticker candidates disagree: {sorted(ticker_candidates)}",
        )
    ticker = ticker_candidates.pop()
    if not TICKER_RE.fullmatch(ticker):
        raise BctcMetadataError("invalid_identity", f"ticker={ticker!r}")

    raw_report_type = normalized.get("report_type")
    report_type = normalize_report_type(raw_report_type)
    if report_type != identity.report_type:
        raise BctcMetadataError(
            "metadata_filename_mismatch",
            f"report_type: {report_type!r} != {identity.report_type!r}",
        )

    raw_period_end = normalized.get("period_end")
    if not raw_period_end:
        raise BctcMetadataError("missing_period", "period_end")
    try:
        period_end = date.fromisoformat(str(raw_period_end)).isoformat()
    except ValueError as exc:
        raise BctcMetadataError("invalid_period", repr(raw_period_end)) from exc
    if period_end != identity.period_end:
        raise BctcMetadataError(
            "metadata_filename_mismatch",
            f"period_end: {period_end!r} != {identity.period_end!r}",
        )

    consolidated = normalized.get("consolidated")
    if not isinstance(consolidated, bool):
        raise BctcMetadataError("invalid_consolidated", repr(consolidated))
    if identity.consolidated is not None and consolidated is not identity.consolidated:
        raise BctcMetadataError(
            "metadata_filename_mismatch",
            f"consolidated: {consolidated!r} != {identity.consolidated!r}",
        )
    folded_report_title = _fold(report_title)
    if "HOP NHAT" in folded_report_title and not consolidated:
        raise BctcMetadataError(
            "metadata_title_mismatch",
            "report_title declares consolidated scope but consolidated is false",
        )
    if re.search(r"\bRIENG\b", folded_report_title) and consolidated:
        raise BctcMetadataError(
            "metadata_title_mismatch",
            "report_title declares separate scope but consolidated is true",
        )
    if "_HN_" in source_file.upper() and not consolidated:
        raise BctcMetadataError(
            "metadata_source_mismatch",
            "source_file declares HN but consolidated is false",
        )

    raw_page_count = normalized.get("page_count")
    if isinstance(raw_page_count, int) and not isinstance(raw_page_count, bool):
        page_count = raw_page_count
    elif isinstance(raw_page_count, str) and raw_page_count.strip().isdigit():
        page_count = int(raw_page_count.strip())
    else:
        raise BctcMetadataError("invalid_page_count", repr(raw_page_count))
    if page_count < 1:
        raise BctcMetadataError("invalid_page_count", repr(page_count))

    tax_code = normalized.get("tax_code")
    if tax_code is not None and not isinstance(tax_code, str):
        raise BctcMetadataError(
            "invalid_identity",
            "tax_code must be quoted text so leading zeroes are preserved",
        )

    normalized.update(
        {
            "source_file": source_file,
            "company_name": company_name,
            "ticker": ticker,
            "report_title": report_title,
            "report_type": report_type,
            "source_report_type": str(raw_report_type),
            "consolidated": consolidated,
            "period_end": period_end,
            "language": language,
            "page_count": page_count,
            "filename_contract": identity.contract,
        }
    )
    return normalized


def validate_reporter_tax_code(metadata: dict[str, Any], body: str) -> None:
    """Reject only a clear conflict with the reporting entity's own declaration.

    A number elsewhere in a report is not an issuer identity claim. This check
    reads only the first sentence of a paragraph that starts with the exact
    declared company name, then accepts an explicit tax/business ID label or a
    registration certificate used in an active-operation statement. That
    excludes incidental digits and identifiers for auditors, subsidiaries,
    counterparties, and old registrations.
    """

    declared_code = str(metadata.get("tax_code") or "").strip()
    company_name = str(metadata.get("company_name") or "").strip()
    if not declared_code or not company_name:
        return

    company_key = _identity_tokens(company_name)
    if not company_key:
        return

    identifiers: set[str] = set()
    for paragraph in re.split(r"\n\s*\n", body):
        paragraph = re.sub(r"\s+", " ", paragraph).strip()
        sentence = re.split(r"(?<=[.!?])\s+", paragraph, maxsplit=1)[0]
        sentence_key = _identity_tokens(sentence)
        if not sentence_key.startswith(company_key + " "):
            continue

        tail = sentence_key[len(company_key) :].strip()
        if not _REPORTER_SELF_CLAUSE_RE.match(tail):
            continue
        if not tail or _THIRD_PARTY_CONTEXT_RE.search(tail):
            continue
        if _HISTORICAL_ID_CONTEXT_RE.search(tail):
            continue

        direct = _REPORTER_DIRECT_ID_RE.match(tail)
        if direct and not direct.group("historical"):
            identifiers.add(direct.group("code"))

        registration = _REPORTER_REGISTRATION_RE.search(tail)
        if registration and not registration.group("historical"):
            identifiers.add(registration.group("code"))

    if len(identifiers) > 1:
        raise BctcMetadataError(
            "identity_ambiguous",
            "reporter self-identification contains multiple registration IDs",
        )
    if len(identifiers) == 1:
        reporter_code = next(iter(identifiers))
        if reporter_code != declared_code:
            raise BctcMetadataError(
                "identity_mismatch",
                f"frontmatter tax_code {declared_code!r} conflicts with "
                f"reporter self-identification {reporter_code!r}",
            )


def _identity_tokens(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", _fold(value)).strip()


def parse_page_markers(
    text: str,
) -> tuple[tuple[re.Match[str], BctcPageMarker], ...]:
    parsed: list[tuple[re.Match[str], BctcPageMarker]] = []
    for match in PAGE_MARKER_RE.finditer(text):
        attributes: list[tuple[str, str]] = []
        for raw_attribute in match.group("tail").split(";"):
            if not raw_attribute.strip() or ":" not in raw_attribute:
                continue
            key, value = raw_attribute.split(":", 1)
            attributes.append((key.strip().lower(), value.strip()))
        attribute_map = dict(attributes)
        parsed.append(
            (
                match,
                BctcPageMarker(
                    page=int(match.group("page")),
                    source=match.group("source").strip(),
                    printed_page=attribute_map.get("printed_page"),
                    attributes=tuple(
                        item
                        for item in attributes
                        if item[0] != "printed_page"
                    ),
                ),
            )
        )
    return tuple(parsed)


def recognize_statement_families(text: str) -> tuple[StatementFamily, ...]:
    folded = _fold(text)
    families: list[StatementFamily] = []
    seen: set[str] = set()
    for match in STATEMENT_FORM_RE.finditer(folded):
        family = STATEMENT_FAMILY_BY_NUMBER[match.group("number")]
        variant = match.group("variant") or ""
        suffix = re.sub(r"\s+", "", match.group("suffix") or "")
        code = f"B0{match.group('number')}{variant}"
        if suffix:
            code = f"{code}-{suffix}"
        if family not in seen:
            families.append(StatementFamily(family=family, form_code=code))
            seen.add(family)

    for family, patterns in STATEMENT_TITLE_PATTERNS:
        if family not in seen and any(pattern in folded for pattern in patterns):
            families.append(StatementFamily(family=family))
            seen.add(family)
    return tuple(families)
