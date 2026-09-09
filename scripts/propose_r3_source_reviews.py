"""Build fail-closed, read-only R3 source-review proposals.

This tool is deliberately narrower than a reviewer.  It only writes JSON
artifacts and never calls an apply command, an LLM, or a database write path.
The emitted plan files validate against ``graph_review_plan.schema.json``;
proposal status and blockers live outside those exact plan objects.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

EXPECTED_DB_HOST = "127.0.0.1"
EXPECTED_DB_PORT = "15434"
EXPECTED_DB_NAME = "tradingweb_knowledge_r2_evaluation_1103_20260829"
EXPECTED_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
EXPECTED_TICKER_COUNT = 401
DEFAULT_OUTPUT_DIR = Path("output/ai_chat_eval/r3_source_review_proposals/ALL401")
SCHEMA = "ai-knowledge-graph-review-plan/v1"
RESULT_SCHEMA = "ai-knowledge-r3-source-review-proposal-result/v1"
REVIEWER_ID = "codex-local-source-review-luna-high"
POLICY_VERSION = "r3-source-review-v5-period-scope-registration-identity-governance-heading"
RIGHTS_POLICY = "approved-test"
RIGHTS_SCOPE = "local-development-only"
VIETNAM_TZ = timezone(timedelta(hours=7))

HAS_BOARD_MEMBER = "HAS_BOARD_MEMBER"
HAS_EXECUTIVE = "HAS_EXECUTIVE"
HAS_SUBSIDIARY = "HAS_SUBSIDIARY"
HAS_ASSOCIATE = "HAS_ASSOCIATE"
ALLOWED_PREDICATES = frozenset(
    {HAS_BOARD_MEMBER, HAS_EXECUTIVE, HAS_SUBSIDIARY, HAS_ASSOCIATE}
)
PERSON_PREDICATES = frozenset({HAS_BOARD_MEMBER, HAS_EXECUTIVE})
ORGANIZATION_PREDICATES = frozenset({HAS_SUBSIDIARY, HAS_ASSOCIATE})

_DATE_RE = re.compile(
    r"(?<!\d)(?P<day>\d{1,2})[/-](?P<month>\d{1,2})[/-](?P<year>20\d{2})(?!\d)"
)
_VI_DATE_RE = re.compile(
    r"ngày\s+(?P<day>\d{1,2})\s+tháng\s+(?P<month>\d{1,2})\s+năm\s+(?P<year>20\d{2})",
    re.IGNORECASE,
)
_DISCLOSURE_RE = re.compile(
    r"thông\s+tin\s+này[^.!?]{0,600}?công\s+bố[^.!?]{0,200}?vào\s+ngày\s+"
    r"(?P<day>\d{1,2})\s*[/-]\s*(?P<month>\d{1,2})\s*[/-]\s*(?P<year>20\d{2})",
    re.IGNORECASE,
)
_DISCLOSURE_VI_RE = re.compile(
    r"thông\s+tin\s+này[^.!?]{0,600}?công\s+bố[^.!?]{0,200}?vào\s+"
    r"ngày\s+(?P<day>\d{1,2})\s+tháng\s+(?P<month>\d{1,2})\s+năm\s+(?P<year>20\d{2})",
    re.IGNORECASE,
)
_HEADING_RE = re.compile(r"^#{1,6}\s*(?P<text>.+?)\s*$")
_BOLD_HEADING_RE = re.compile(r"^(?:\*\*|__)(?P<text>.+?)(?:\*\*|__)\s*$")
_SEPARATOR_RE = re.compile(r"^:?-{3,}:?$")
_PERCENT_RE = re.compile(r"(?P<value>\d{1,3}(?:[.,]\d+)?)\s*%")
_NUMBER_RE = re.compile(r"(?<![A-Za-z])\d{1,3}(?:[.,]\d+)?(?![A-Za-z])")

_MOVEMENT_TERMS = (
    "tang giam",
    "bien dong",
    "movement",
    "so du dau",
    "so du cuoi",
    "dau nam",
    "cuoi nam",
    "lai tu",
    "lo tu",
    "phan lai",
    "phan lo",
    "thoai von",
    "chuyen nhuong",
    "gia tri ghi so",
)
_REMUNERATION_TERMS = (
    "thu lao",
    "tien luong",
    "thu nhap cua cac thanh vien quan ly",
    "cac thanh vien quan ly chu chot",
    "salary",
    "wage",
    "remuneration",
    "compensation",
    "management fee",
)
_HONORIFIC_RE = re.compile(r"^(?:ông|bà|mr\.?|ms\.?|mrs\.?)\s+", re.IGNORECASE)
_REGISTRATION_LABEL_RE = re.compile(
    r"\b(?:mst|msdn|m\s+s\s+d\s+n|ma\s+so\s+thue|ma\s+so\s+doanh\s+nghiep|"
    r"gcndkdn|giay\s+chung\s+nhan\s+dang\s+ky\s+(?:doanh\s+nghiep|kinh\s+doanh))\b"
)
_REGISTRATION_CODE_RE = re.compile(r"\b\d{10,14}\b")
_NON_EFFECTIVE_ROLE_DATE_RE = re.compile(
    r"\b(?:nop\s+don|xin|du\s+kien)\b[^|\n]{0,120}\b"
    r"(?:tu\s+nhiem|mien\s+nhiem|bo\s+nhiem|nhan\s+chuc)\b"
)
_END_ONLY_ROLE_DATE_RE = re.compile(
    r"\b(?:mien\s+nhiem|tu\s+nhiem|thoi\s+giu|chuyen\s+giao)\b"
    r"[^|\n]{0,80}\btu\s+ngay\b"
)
_REAPPOINTMENT_ROLE_DATE_RE = re.compile(
    r"\b(?:bau\s+lai|tai\s+bo\s+nhiem|bo\s+nhiem\s+lai|reappointed)\b"
)


def normalize_name(value: str) -> str:
    """ASCII-fold text for classification only; never use as identity approval."""

    value = re.sub(r"\*\*|__", "", str(value)).strip()
    normalized = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    ascii_text = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", ascii_text).strip()


def normalize_identity_name(value: str) -> str:
    """Normalize display names while preserving every Unicode diacritic."""

    value = re.sub(r"\*\*|__", "", str(value)).strip(" .;:-")
    value = _HONORIFIC_RE.sub("", value)
    value = unicodedata.normalize("NFC", value).casefold()
    return " ".join(value.split())


def _fold(value: str) -> str:
    return normalize_name(value)


def _parse_date_match(match: re.Match[str]) -> date | None:
    try:
        return date(
            int(match.group("year")),
            int(match.group("month")),
            int(match.group("day")),
        )
    except ValueError:
        return None


def disclosure_matches(content: str) -> list[tuple[date, str]]:
    """Return exact disclosure sentences, with no metadata/date fallback."""

    matches: list[tuple[date, str]] = []
    raw_matches = [
        (match.start(), match)
        for pattern in (_DISCLOSURE_RE, _DISCLOSURE_VI_RE)
        for match in pattern.finditer(content)
    ]
    for _start, match in sorted(raw_matches, key=lambda item: item[0]):
        parsed = _parse_date_match(match)
        if parsed is not None:
            matches.append((parsed, match.group(0).strip()))
    return matches


def end_of_day_vietnam(value: date) -> datetime:
    """Use an aware end-of-day timestamp for a date-only disclosure."""

    return datetime.combine(value, time(23, 59, 59, 999999), tzinfo=VIETNAM_TZ)


def publication_date_sanity(
    publication_date: date,
    report_end: date,
    *,
    today: date | None = None,
) -> tuple[bool, str | None]:
    """Reject impossible publication dates without consulting metadata dates."""

    current_date = today or datetime.now(VIETNAM_TZ).date()
    if publication_date < report_end:
        return False, "disclosure_date_before_report_end"
    if publication_date > current_date:
        return False, "disclosure_date_in_future"
    return True, None


def _date_text_matches(content: str, expected: date) -> bool:
    for match in _DATE_RE.finditer(content):
        if _parse_date_match(match) == expected:
            return True
    for match in _VI_DATE_RE.finditer(content):
        if _parse_date_match(match) == expected:
            return True
    return False


def period_context_ok(content: str, period_end: date, report_type: str) -> tuple[bool, str]:
    """Check report-period context in source text, including wrong-period traps."""

    folded = _fold(content)
    report_period_context = _report_period_context(content)
    year = str(period_end.year)
    if year not in folded:
        return False, "source_report_period_year_missing"

    conflicting = (
        "semiannual" in report_period_context
        or "ban nien" in report_period_context
        or "6 thang" in report_period_context
        or "quarterly" in report_period_context
    )
    if report_type == "annual_audited_financial_statement":
        conflicting = conflicting or bool(
            re.search(r"\bquy\s+(?:[1-4]|i{1,3}|iv)\b", report_period_context)
        )
        if conflicting:
            return False, "source_report_period_conflicts_with_annual"
        if _date_text_matches(content, period_end):
            return True, "exact_period_end_in_source"
        if re.search(rf"\bnam\s+(tai\s+chinh\s+)?{year}\b", folded):
            return True, "annual_period_label_in_source"
        return False, "annual_period_label_missing"

    if report_type == "quarterly_financial_statement":
        quarter = (period_end.month - 1) // 3 + 1
        roman_quarter = ("i", "ii", "iii", "iv")[quarter - 1]
        matching_quarter = re.search(
            rf"\bquy\s+(?:{quarter}|{roman_quarter})\b[^0-9a-z]*(?:nam\s+)?{year}\b",
            folded,
        )
        different_quarter = re.search(
            rf"\bquy\s+(?!(?:{quarter}|{roman_quarter})\b)(?:[1-4]|i{1,3}|iv)\b[^0-9a-z]*(?:nam\s+)?{year}\b",
            folded,
        )
        if different_quarter:
            return False, "source_report_period_conflicts_with_quarter"
        if _date_text_matches(content, period_end):
            return True, "exact_period_end_in_source"
        if matching_quarter:
            return True, "quarter_period_label_in_source"
        if period_end.month == 6 and re.search(rf"\b6\s+thang\b[^0-9]*\b{year}\b", folded):
            return True, "six_month_period_label_in_source"
        return False, "quarter_period_label_missing_or_wrong"

    return False, "unsupported_report_type"


def _report_period_context(content: str) -> str:
    """Return only text anchored to a report heading/label.

    Dates in appointment, authorization, and signature prose must not turn
    otherwise explicit annual/quarterly report labels into conflicting periods.
    Keep a small forward window so a heading and its following period line are
    treated as one source assertion.
    """

    lines = str(content).splitlines()
    windows: list[str] = []
    for index, line in enumerate(lines):
        folded = _fold(line)
        if "bao cao tai chinh" not in folded and "financial statement" not in folded:
            continue
        windows.extend(_fold(value) for value in lines[index : index + 3])
    return " ".join(windows)


def _cells(line: str) -> list[str]:
    if "|" not in line:
        return []
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_separator(cells: Sequence[str]) -> bool:
    return bool(cells) and all(
        not cell or _SEPARATOR_RE.fullmatch(cell.replace(" ", ""))
        for cell in cells
    )


def _heading_families(heading: str) -> set[str]:
    value = _fold(heading)
    families: set[str] = set()
    if "hoi dong quan tri" in value or re.search(r"\bhdqt\b", value):
        families.add("board")
    if any(term in value for term in ("ban tong giam doc", "ban dieu hanh", "ban giam doc")):
        families.add("executive")
    if "ke toan truong" in value:
        families.add("accounting")
    if "ban kiem soat" in value or "kiem soat" in value:
        families.add("control")
    if "cong ty lien ket" in value or "cong ty lien doanh" in value:
        families.add("associate")
    if "cong ty con" in value or "cong ty con" in value:
        families.add("subsidiary")
    if any(term in value for term in _REMUNERATION_TERMS):
        families.add("remuneration")
    if any(term in value for term in _MOVEMENT_TERMS):
        families.add("movement")
    return families


def _expected_family(predicate: str) -> str:
    return {
        HAS_BOARD_MEMBER: "board",
        HAS_EXECUTIVE: "executive",
        HAS_SUBSIDIARY: "subsidiary",
        HAS_ASSOCIATE: "associate",
    }[predicate]


def _has_unrelated_closing_boundary(lines: Sequence[str], table_end: int, predicate: str) -> bool:
    """Require proof in this chunk that the table did not continue elsewhere."""

    expected_family = _expected_family(predicate)
    for line in lines[table_end:]:
        stripped = line.strip()
        heading_match = _HEADING_RE.match(stripped)
        if heading_match:
            if expected_family not in _heading_families(heading_match.group("text")):
                return True
            continue
        bold_match = _BOLD_HEADING_RE.match(stripped)
        if bold_match:
            if expected_family not in _heading_families(bold_match.group("text")):
                return True
            continue
        if stripped and not stripped.startswith("<!--"):
            # A non-heading line between the table and its next section may be
            # a wrapped/continued row.  Do not treat prose or a page marker's
            # neighboring content as proof that the roster was closed.
            return False
    return False


def _heading_context(lines: Sequence[str], before_index: int) -> list[str]:
    """Return the enclosing Markdown heading stack for a table."""

    stack: list[tuple[int, str]] = []
    for line in lines[:before_index]:
        stripped = line.strip()
        match = _HEADING_RE.match(stripped)
        if match:
            level = len(stripped) - len(stripped.lstrip("#"))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, match.group("text")))
            continue
        bold_match = _BOLD_HEADING_RE.match(stripped)
        if bold_match:
            while stack and stack[-1][0] >= 6:
                stack.pop()
            stack.append((6, bold_match.group("text")))
    return [heading for _level, heading in stack]


def _header_indexes(headers: Sequence[str], predicate: str) -> tuple[int | None, int | None, list[str]]:
    folded = [_fold(value) for value in headers]
    name_indexes = [
        index
        for index, value in enumerate(folded)
        if value in {"ten", "name", "ho ten", "ho va ten"}
        or any(term in value for term in ("ten cong ty", "ten don vi", "ten doanh nghiep"))
    ]
    if predicate in PERSON_PREDICATES:
        role_indexes = [
            index
            for index, value in enumerate(folded)
            if any(term in value for term in ("chuc vu", "chuc danh", "vai tro", "role", "position"))
        ]
        if len(name_indexes) != 1 or len(role_indexes) != 1:
            return None, None, ["person_name_role_headers_not_unique"]
        return name_indexes[0], role_indexes[0], []

    ownership_indexes = [
        index
        for index, value in enumerate(folded)
        if any(term in value for term in ("ty le so huu", "ownership", "percentage", "ty le %"))
    ]
    if len(name_indexes) != 1:
        return None, None, ["organization_name_header_missing_or_ambiguous"]
    if not ownership_indexes:
        return None, None, ["current_ownership_header_missing"]
    if len(ownership_indexes) == 1:
        return name_indexes[0], ownership_indexes[0], []

    year_indexes = [
        index
        for index in ownership_indexes
        if re.search(r"20\d{2}", folded[index])
    ]
    if len(year_indexes) == 1:
        return name_indexes[0], year_indexes[0], []
    return None, None, ["ambiguous_current_ownership_column"]


def _is_honorific_name(value: str) -> bool:
    return bool(
        re.match(
            r"^(?:ông|bà|mr\.?|ms\.?|mrs\.?)\s+[^\d|]+$",
            value.strip(),
            re.IGNORECASE,
        )
    )


def _positive_ownership(value: str) -> bool:
    match = _PERCENT_RE.search(value)
    if match:
        try:
            return float(match.group("value").replace(",", ".")) > 0
        except ValueError:
            return False
    if not _NUMBER_RE.fullmatch(value.strip()):
        return False
    try:
        return float(value.replace(",", ".")) > 0
    except ValueError:
        return False


@dataclass(frozen=True)
class LiteralRosterRow:
    name: str
    normalized_name: str
    qualifier: str
    raw_line: str


@dataclass(frozen=True)
class RosterInspection:
    ok: bool
    chunk_id: str | None
    rows: tuple[LiteralRosterRow, ...]
    blockers: tuple[str, ...]
    table_heading: str | None = None


def inspect_roster_table(
    content: str,
    predicate: str,
    *,
    expected_period_end: date | None = None,
    report_type: str | None = None,
    chunk_id: str | None = None,
    period_context: str | None = None,
) -> RosterInspection:
    """Independently enumerate one closed, governed Markdown roster table."""

    if predicate not in ALLOWED_PREDICATES:
        return RosterInspection(False, chunk_id, (), ("unsupported_predicate",))

    lines = content.splitlines()
    tables: list[tuple[int, int, list[str], str, list[str]]] = []
    for index in range(len(lines) - 1):
        headers = _cells(lines[index].strip())
        separators = _cells(lines[index + 1].strip())
        if not headers or not _is_separator(separators):
            continue
        end = index + 2
        while end < len(lines) and _cells(lines[end].strip()):
            end += 1
        heading = ""
        for prior in range(index - 1, -1, -1):
            match = _HEADING_RE.match(lines[prior].strip())
            if match:
                heading = match.group("text")
                break
            bold_match = _BOLD_HEADING_RE.match(lines[prior].strip())
            if bold_match:
                heading = bold_match.group("text")
                break
        tables.append((index, end, headers, heading, _heading_context(lines, index)))

    matching: list[tuple[int, int, list[str], str]] = []
    expected_family = _expected_family(predicate)
    blockers: set[str] = set()
    for table in tables:
        families = _heading_families(table[3])
        if expected_family in families:
            matching.append(table)
        elif families & {"board", "executive", "associate", "subsidiary", "control", "remuneration", "movement"}:
            continue

    if len(matching) != 1:
        blockers.add("dedicated_single_roster_table_required")
        return RosterInspection(False, chunk_id, (), tuple(sorted(blockers)))

    start, end, headers, heading, heading_context = matching[0]
    families = _heading_families(heading)
    if len(families & {"board", "executive", "associate", "subsidiary", "control"}) != 1:
        blockers.add("mixed_body_heading")
    if expected_family == "executive" and "accounting" in families:
        blockers.add("combined_executive_accounting_heading")
    if families & {"remuneration", "movement"}:
        blockers.add("remuneration_or_movement_table")
    context_families = set().union(*(_heading_families(value) for value in heading_context)) if heading_context else set()
    if context_families & {"remuneration", "movement"}:
        blockers.add("ancestor_remuneration_or_movement_context")
    if any(
        any(term in _fold(header) for term in _REMUNERATION_TERMS)
        for header in headers
    ):
        blockers.add("monetary_or_remuneration_column_header")
    if not _has_unrelated_closing_boundary(lines, end, predicate):
        blockers.add("roster_closing_boundary_missing")

    blank_header_person_table = (
        predicate in PERSON_PREDICATES
        and len(headers) == 2
        and all(not cell for cell in headers)
    )
    if blank_header_person_table:
        name_index, qualifier_index, header_blockers = 0, 1, []
    else:
        name_index, qualifier_index, header_blockers = _header_indexes(headers, predicate)
    blockers.update(header_blockers)
    if expected_period_end is not None:
        period_source = content if period_context is None else f"{period_context}\n{content}"
        period_ok, period_code = period_context_ok(
            period_source,
            expected_period_end,
            report_type
            or (
                "annual_audited_financial_statement"
                if expected_period_end.month == 12
                else "quarterly_financial_statement"
            ),
        )
        if not period_ok:
            blockers.add(period_code)

    rows: list[LiteralRosterRow] = []
    if name_index is not None and qualifier_index is not None:
        for line in lines[start + 2 : end]:
            row_cells = _cells(line.strip())
            if not row_cells or all(not cell for cell in row_cells):
                continue
            if row_cells == headers or _is_separator(row_cells):
                continue
            if name_index >= len(row_cells) or qualifier_index >= len(row_cells):
                blockers.add("roster_row_column_mismatch")
                continue
            if blank_header_person_table:
                if len(row_cells) != 2:
                    blockers.add("blank_header_person_row_not_exactly_two_cells")
                if not _is_honorific_name(row_cells[0]):
                    blockers.add("blank_header_person_name_not_honorific")
            name = row_cells[name_index].strip(" .;:-")
            qualifier = row_cells[qualifier_index].strip()
            folded_name = _fold(name)
            if folded_name in {"tong cong", "cong", "total", "subtotal"}:
                continue
            if not name or not folded_name:
                blockers.add("roster_row_name_missing")
                continue
            if predicate in PERSON_PREDICATES:
                if not qualifier or not re.search(r"[A-Za-zÀ-ỹĐđ]", qualifier):
                    blockers.add("person_role_missing_or_numeric")
                if _DATE_RE.search(line) or _VI_DATE_RE.search(line):
                    blockers.add("date_bearing_person_blocked")
            else:
                if any(term in _fold(name) for term in _MOVEMENT_TERMS):
                    blockers.add("organization_movement_label")
                if not _positive_ownership(qualifier):
                    blockers.add("current_ownership_not_positive_or_unambiguous")
            rows.append(LiteralRosterRow(name, normalize_identity_name(name), qualifier, line))

    if not rows:
        blockers.add("no_literal_roster_rows")
    names = [row.normalized_name for row in rows]
    if len(names) != len(set(names)):
        blockers.add("duplicate_literal_normalized_names")
    folded_to_strict: defaultdict[str, set[str]] = defaultdict(set)
    for row in rows:
        folded_to_strict[_fold(row.name)].add(row.normalized_name)
    if any(len(values) > 1 for values in folded_to_strict.values()):
        blockers.add("accent_collapsed_identity_collision")
    return RosterInspection(
        not blockers,
        chunk_id,
        tuple(rows),
        tuple(sorted(blockers)),
        heading,
    )


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _metadata(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _safe_reason(value: str, limit: int = 1000) -> str:
    value = " ".join(str(value).split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _candidate_status(candidate: Any) -> str:
    return str(getattr(candidate, "review_status", getattr(candidate, "status", "")))


def _candidate_attributes(candidate: Any) -> dict[str, Any]:
    value = getattr(candidate, "attributes", {})
    return value if isinstance(value, dict) else {}


def _candidate_name(candidate: Any) -> str:
    obj = getattr(candidate, "object", None)
    return str(getattr(obj, "canonical_name", getattr(candidate, "object_name", "")))


def _entity_id(entity: Any) -> str:
    return str(getattr(entity, "id", getattr(entity, "pk", "")))


def _candidate_source_chunk_id(candidate: Any) -> str:
    return str(getattr(candidate, "source_chunk_id", getattr(getattr(candidate, "source_chunk", None), "chunk_id", "")))


def _candidate_version_id(candidate: Any) -> str:
    source_version = getattr(candidate, "source_version", None)
    if source_version is not None and getattr(source_version, "version_id", None):
        return str(source_version.version_id)
    return str(
        getattr(
            candidate,
            "source_version_id",
            getattr(getattr(candidate, "source_version", None), "version_id", ""),
        )
    )


def _date_value(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _strict_date_value(value: Any) -> tuple[bool, date | None]:
    """Parse optional ISO dates without collapsing malformed values to missing."""

    if value in (None, ""):
        return True, None
    if isinstance(value, date):
        return True, value
    try:
        return True, date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return False, None


def _date_bearing_person_rows_verified(
    *,
    content: str,
    predicate: str,
    candidates: Sequence[Any],
    inspection: RosterInspection,
) -> bool:
    """Allow dated person rows only after the current parser proves exact bounds.

    The proposer remains fail-closed: a dedicated closed roster is eligible for
    this exception only when every dated literal row maps to exactly one
    Unicode-exact parser row and both parser-derived bounds equal the stored
    candidate bounds.  Parser ambiguity, role ambiguity, missing bounds, or an
    existing inspection blocker keeps the original date blocker.
    """

    if predicate not in PERSON_PREDICATES:
        return False
    if set(inspection.blockers) - {"date_bearing_person_blocked"}:
        return False

    from ai_knowledge.application.graph_staging import extract_relation_rows

    parsed_rows = tuple(
        row
        for row in extract_relation_rows(content)
        if row.predicate == predicate and row.object_type == "person"
    )

    def identity(value: str) -> str:
        return normalize_identity_name(value)

    dated_literal_rows = tuple(
        row
        for row in inspection.rows
        if _DATE_RE.search(row.raw_line) or _VI_DATE_RE.search(row.raw_line)
    )
    candidate_by_raw_line: defaultdict[str, list[Any]] = defaultdict(list)
    for candidate in candidates:
        raw_line = str(_candidate_attributes(candidate).get("raw_line") or "")
        if raw_line:
            candidate_by_raw_line[raw_line].append(candidate)

    for literal in dated_literal_rows:
        matching_candidates = candidate_by_raw_line.get(literal.raw_line, [])
        if len(matching_candidates) != 1:
            return False
    checked_candidates: set[int] = set()
    for index, candidate in enumerate(candidates):
        attributes = _candidate_attributes(candidate)
        raw_line = str(attributes.get("raw_line") or "")
        has_literal_date = any(row.raw_line == raw_line for row in dated_literal_rows)
        raw_from = getattr(candidate, "valid_from", None)
        raw_to = getattr(candidate, "valid_to", None)
        if raw_from in (None, ""):
            raw_from = attributes.get("valid_from")
        if raw_to in (None, ""):
            raw_to = attributes.get("valid_to")
        from_valid, candidate_from = _strict_date_value(raw_from)
        to_valid, candidate_to = _strict_date_value(raw_to)
        if not from_valid or not to_valid:
            return False
        if candidate_from is None and candidate_to is None and not has_literal_date:
            continue
        role_text = f"{raw_line} {attributes.get('role') or ''}"
        if (
            _NON_EFFECTIVE_ROLE_DATE_RE.search(_fold(role_text))
            or _END_ONLY_ROLE_DATE_RE.search(_fold(role_text))
            or _REAPPOINTMENT_ROLE_DATE_RE.search(_fold(role_text))
        ):
            return False
        raw_line = str(attributes.get("raw_line") or "")
        candidate_name = _candidate_name(candidate)
        matching_parser_rows = tuple(
            row
            for row in parsed_rows
            if row.raw_line == raw_line and identity(row.object_name) == identity(candidate_name)
        )
        if len(matching_parser_rows) != 1:
            return False
        # The same person must not have multiple parser interpretations/roles.
        all_person_rows_for_name = tuple(
            row for row in parsed_rows if identity(row.object_name) == identity(candidate_name)
        )
        if len(all_person_rows_for_name) != 1:
            return False
        parser_row = matching_parser_rows[0]
        candidate_role = str(attributes.get("role") or "")
        parser_role = str(parser_row.attributes.get("role") or "")
        if not candidate_role or not parser_role or identity(candidate_role) != identity(parser_role):
            return False
        parser_from_valid, parser_from = _strict_date_value(parser_row.attributes.get("valid_from"))
        parser_to_valid, parser_to = _strict_date_value(parser_row.attributes.get("valid_to"))
        if not parser_from_valid or not parser_to_valid:
            return False
        if (candidate_from, candidate_to) != (parser_from, parser_to):
            return False
        if has_literal_date and parser_from is None and parser_to is None:
            return False
        checked_candidates.add(index)

    return bool(dated_literal_rows) and len(checked_candidates) == len(
        {index for index, candidate in enumerate(candidates) if (
            any(row.raw_line == str(_candidate_attributes(candidate).get("raw_line") or "") for row in dated_literal_rows)
            or getattr(candidate, "valid_from", None) not in (None, "")
            or getattr(candidate, "valid_to", None) not in (None, "")
            or _candidate_attributes(candidate).get("valid_from") not in (None, "")
            or _candidate_attributes(candidate).get("valid_to") not in (None, "")
        )}
    )


def _chunk_content_hash(chunk: Any) -> str:
    content = str(getattr(chunk, "content", ""))
    stored = str(getattr(chunk, "content_sha256", ""))
    computed = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return computed if computed == stored else ""


def _registration_identifiers(content: str) -> set[str]:
    """Extract only issuer-registration codes following explicit labels."""

    identifiers: set[str] = set()
    for line in str(content).splitlines():
        folded = _fold(line)
        for label in _REGISTRATION_LABEL_RE.finditer(folded):
            match = _REGISTRATION_CODE_RE.search(folded, label.end(), label.end() + 96)
            if match:
                identifiers.add(match.group(0))
    return identifiers


def _issuer_body_registration_identifiers(content: str, company_name: str) -> set[str]:
    """Read registration labels near the issuer, excluding license/other-company rows."""

    issuer_alias = _normalize_issuer_alias(company_name)
    if not issuer_alias:
        return set()
    identifiers: set[str] = set()
    lines = str(content).splitlines()
    for index, line in enumerate(lines):
        folded = _fold(line)
        if not _REGISTRATION_LABEL_RE.search(folded):
            continue
        nearby = _normalize_issuer_alias(" ".join(lines[max(0, index - 3) : index + 1]))
        if issuer_alias not in nearby:
            continue
        identifiers.update(_registration_identifiers(line))
    return identifiers


def _has_explicit_registration_bridge(content: str, identifiers: Iterable[str]) -> bool:
    """Accept multiple issuer codes only when the source explicitly links them."""

    folded = _fold(content)
    values = sorted(set(str(value) for value in identifiers))
    bridge_terms = ("thay doi", "dieu chinh", "cap nhat", "thay the")
    for left_index, left in enumerate(values):
        for right in values[left_index + 1 :]:
            left_positions = [match.start() for match in re.finditer(re.escape(left), folded)]
            right_positions = [match.start() for match in re.finditer(re.escape(right), folded)]
            for left_pos in left_positions:
                for right_pos in right_positions:
                    start, end = sorted((left_pos, right_pos))
                    if end - start <= 600 and any(term in folded[start : end + len(right)] for term in bridge_terms):
                        return True
    return False


def _source_identity_blockers(
    version: Any,
    ticker_tax_codes: Iterable[str],
    disclosure_content: str,
    *,
    source_content: str = "",
) -> list[str]:
    from ai_knowledge.application.graph_staging import identity_warning_codes

    metadata = _metadata(getattr(version, "source_metadata", {}))
    warnings = list(identity_warning_codes(metadata, ticker_tax_codes))
    blockers = [f"identity_warning:{code}" for code in warnings]
    ticker = str(getattr(getattr(version, "document", None), "ticker", "")).strip().upper()
    metadata_ticker = str(metadata.get("ticker") or "").strip().upper()
    company_name = str(metadata.get("company_name") or "").strip()
    if metadata_ticker != ticker:
        blockers.append("metadata_ticker_mismatch")
    issuer_context = normalize_identity_name(disclosure_content)
    company_exact = bool(company_name) and normalize_identity_name(company_name) in issuer_context
    ticker_explicit = bool(ticker) and bool(
        re.search(rf"(?<![A-Z0-9]){re.escape(ticker)}(?![A-Z0-9])", disclosure_content, re.IGNORECASE)
    )
    tax_code = str(metadata.get("tax_code") or "").strip()
    tax_code_explicit = bool(tax_code) and bool(
        re.search(rf"(?<!\d){re.escape(tax_code)}(?!\d)", disclosure_content)
    )
    alias_context = _normalize_issuer_alias(disclosure_content)
    alias_company = _normalize_issuer_alias(company_name)
    alias_corroborated = ticker_explicit or tax_code_explicit
    if not company_exact and not (company_name and alias_company in alias_context and alias_corroborated):
        blockers.append("issuer_name_not_found_in_disclosure")
    if not ticker_explicit:
        blockers.append("ticker_not_explicit_in_disclosure")
    body_identifiers = _issuer_body_registration_identifiers(source_content, company_name)
    disclosure_identifiers = _registration_identifiers(disclosure_content)
    if disclosure_identifiers and body_identifiers and disclosure_identifiers != body_identifiers:
        combined = f"{disclosure_content}\n{source_content}"
        if not _has_explicit_registration_bridge(combined, disclosure_identifiers | body_identifiers):
            blockers.append("source_registration_identifier_conflict")
    return sorted(set(blockers))


def _normalize_issuer_alias(value: str) -> str:
    """Normalize only issuer abbreviations and the known Hòa/Hoà spelling pair."""

    value = normalize_identity_name(value)
    value = value.replace("hoà", "hòa")
    value = re.sub(r"\bctcp\b", "công ty cp", value)
    value = re.sub(r"\bc\s*p\b", "cp", value)
    value = re.sub(r"\bcổ phần\b", "cp", value)
    return " ".join(value.split())


def _contiguous_disclosure_context(
    chunks: Sequence[Any],
    disclosure_chunk: Any,
    *,
    radius: int = 2,
) -> str:
    """Use only nearby same-version pages as supporting disclosure context."""

    disclosure_version = getattr(disclosure_chunk, "version_id", None)
    if disclosure_version is None:
        same_version = list(chunks)
    else:
        same_version = [
            chunk
            for chunk in chunks
            if getattr(chunk, "version_id", None) == disclosure_version
        ]
    ordered = sorted(
        same_version,
        key=lambda chunk: (int(getattr(chunk, "ordinal", 0)), str(getattr(chunk, "chunk_id", ""))),
    )
    disclosure_id = str(getattr(disclosure_chunk, "chunk_id", ""))
    index = next(
        (position for position, chunk in enumerate(ordered) if str(getattr(chunk, "chunk_id", "")) == disclosure_id),
        None,
    )
    if index is None:
        return str(getattr(disclosure_chunk, "content", ""))
    selected = [ordered[index]]
    anchor_ordinal = int(getattr(ordered[index], "ordinal", 0))
    by_ordinal = {int(getattr(chunk, "ordinal", 0)): chunk for chunk in ordered}
    for direction in (-1, 1):
        current_ordinal = anchor_ordinal
        for _distance in range(radius):
            next_ordinal = current_ordinal + direction
            neighbor = by_ordinal.get(next_ordinal)
            if neighbor is None or _is_unrelated_context_section(neighbor):
                break
            selected.append(neighbor)
            current_ordinal = next_ordinal
    return "\n\n".join(str(getattr(chunk, "content", "")) for chunk in sorted(selected, key=lambda chunk: int(getattr(chunk, "ordinal", 0))))


def _is_unrelated_context_section(chunk: Any) -> bool:
    """Keep a nearby page from crossing into an unrelated Markdown section."""

    content = str(getattr(chunk, "content", ""))
    headings = [
        match.group("text")
        for line in content.splitlines()
        for match in (_HEADING_RE.match(line), _BOLD_HEADING_RE.match(line))
        if match
    ]
    if not headings:
        return False
    related_terms = (
        "cong bo thong tin",
        "periodic information",
        "bao cao tai chinh",
        "financial statement",
        "thong tin nay",
        "quy ",
        "nam ",
        "year ",
    )
    return any(not any(term in _fold(heading) for term in related_terms) for heading in headings)


def _source_temporal(
    version: Any,
    chunks: Sequence[Any],
) -> tuple[Any | None, date | None, list[str], str | None, str]:
    matches: list[tuple[Any, date, str]] = []
    for chunk in chunks:
        for parsed, sentence in disclosure_matches(str(getattr(chunk, "content", ""))):
            matches.append((chunk, parsed, sentence))
    distinct_dates = {item[1] for item in matches}
    if not matches:
        return None, None, ["explicit_disclosure_sentence_missing"], None, ""
    if len(distinct_dates) != 1:
        return None, None, ["explicit_disclosure_date_not_unique"], None, ""
    if len({str(getattr(item[0], "chunk_id", "")) for item in matches}) != 1:
        return None, None, ["disclosure_sentence_chunk_not_unique"], None, ""
    chunk, published_date, sentence = matches[0]
    context = _contiguous_disclosure_context(chunks, chunk)
    document = getattr(version, "document", None)
    period_end = getattr(document, "period_end", None)
    report_type = str(getattr(document, "report_type", ""))
    if not isinstance(period_end, date):
        return None, None, ["source_period_missing"], None, context
    blockers: list[str] = []
    publication_ok, publication_code = publication_date_sanity(published_date, period_end)
    if not publication_ok and publication_code:
        blockers.append(publication_code)
    period_ok, period_code = period_context_ok(context, period_end, report_type)
    if not period_ok:
        blockers.append(period_code)
    return chunk, published_date, sorted(set(blockers)), sentence, context


def _relation_group_review(
    *,
    version: Any,
    predicate: str,
    period_end: date,
    candidates: Sequence[Any],
    chunks_by_id: dict[str, Any],
    coverage_by_key: dict[tuple[str, str, date], Sequence[Any]],
    period_context: str | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    blockers: set[str] = set()
    if predicate not in ALLOWED_PREDICATES:
        return None, ["unsupported_predicate"]
    if not candidates:
        return None, ["no_candidates"]
    statuses = {_candidate_status(candidate) for candidate in candidates}
    if statuses - {"pending", "accepted"}:
        blockers.add("rejected_or_unknown_candidate_status")
    source_version_id = str(getattr(version, "version_id", ""))
    if any(_candidate_version_id(candidate) != source_version_id for candidate in candidates):
        blockers.add("candidate_source_version_mismatch")
    subject_ids = {_entity_id(getattr(candidate, "subject", None)) for candidate in candidates}
    if len(subject_ids) != 1:
        blockers.add("relation_set_subject_not_unique")
    subject = getattr(candidates[0], "subject", None)
    if str(getattr(subject, "entity_type", "")) != "issuer":
        blockers.add("relation_set_subject_not_issuer")
    if str(getattr(subject, "review_status", "pending")) not in {"pending", "accepted"}:
        blockers.add("rejected_subject_identity")
    metadata = _metadata(getattr(version, "source_metadata", {}))
    if _fold(str(getattr(subject, "canonical_name", ""))) != _fold(str(metadata.get("company_name") or "")):
        blockers.add("issuer_entity_name_does_not_match_source_metadata")
    expected_object_type = "person" if predicate in PERSON_PREDICATES else "organization"
    for candidate in candidates:
        obj = getattr(candidate, "object", None)
        if str(getattr(obj, "entity_type", "")) != expected_object_type:
            blockers.add("candidate_object_type_mismatch")
        if str(getattr(obj, "review_status", "pending")) not in {"pending", "accepted"}:
            blockers.add("rejected_object_identity")

    chunk_ids = {_candidate_source_chunk_id(candidate) for candidate in candidates}
    if len(chunk_ids) != 1:
        blockers.add("roster_not_closed_in_single_chunk")
    chunk = chunks_by_id.get(next(iter(chunk_ids), ""))
    if chunk is None:
        blockers.add("candidate_source_chunk_missing")
    if chunk is not None and not _chunk_content_hash(chunk):
        blockers.add("source_chunk_hash_mismatch")

    inspection = (
        inspect_roster_table(
            str(getattr(chunk, "content", "")),
            predicate,
            expected_period_end=period_end,
            report_type=str(getattr(getattr(version, "document", None), "report_type", "")),
            chunk_id=str(getattr(chunk, "chunk_id", "")),
            period_context=period_context,
        )
        if chunk is not None
        else RosterInspection(False, None, (), ("candidate_source_chunk_missing",))
    )
    blockers.update(inspection.blockers)
    dated_person_rows_verified = (
        "date_bearing_person_blocked" in blockers
        and _date_bearing_person_rows_verified(
            content=str(getattr(chunk, "content", "")),
            predicate=predicate,
            candidates=candidates,
            inspection=inspection,
        )
    )
    if dated_person_rows_verified:
        blockers.discard("date_bearing_person_blocked")
    if predicate in PERSON_PREDICATES:
        role_date_text = " ".join(
            f"{_candidate_attributes(candidate).get('raw_line') or ''} "
            f"{_candidate_attributes(candidate).get('role') or ''}"
            for candidate in candidates
        )
        folded_role_date_text = _fold(role_date_text)
        if _NON_EFFECTIVE_ROLE_DATE_RE.search(folded_role_date_text):
            blockers.add("role_date_request_not_effective")
        if _END_ONLY_ROLE_DATE_RE.search(folded_role_date_text):
            blockers.add("role_date_end_only_semantics_ambiguous")
        if _REAPPOINTMENT_ROLE_DATE_RE.search(folded_role_date_text):
            blockers.add("role_date_reappointment_semantics_ambiguous")
    literal_names = [row.normalized_name for row in inspection.rows]
    candidate_names = [normalize_identity_name(_candidate_name(candidate)) for candidate in candidates]
    candidate_folded_to_strict: defaultdict[str, set[str]] = defaultdict(set)
    for candidate in candidates:
        candidate_folded_to_strict[_fold(_candidate_name(candidate))].add(
            normalize_identity_name(_candidate_name(candidate))
        )
    if any(len(values) > 1 for values in candidate_folded_to_strict.values()):
        blockers.add("accent_collapsed_identity_collision")
    if any(
        _fold(row.name) == _fold(_candidate_name(candidate))
        and row.normalized_name != normalize_identity_name(_candidate_name(candidate))
        for row in inspection.rows
        for candidate in candidates
    ):
        blockers.add("diacritics_preserving_identity_mismatch")
    if len(literal_names) != len(candidates):
        blockers.add("literal_row_count_differs_from_candidate_count")
    if len(candidate_names) != len(set(candidate_names)):
        blockers.add("duplicate_candidate_normalized_names")
    if set(literal_names) != set(candidate_names):
        blockers.add("literal_names_do_not_equal_all_candidates")

    source_raw_lines = {row.raw_line for row in inspection.rows}
    for candidate in candidates:
        raw_line = str(_candidate_attributes(candidate).get("raw_line") or "")
        if not raw_line or raw_line not in source_raw_lines or raw_line not in str(getattr(chunk, "content", "")):
            blockers.add("candidate_raw_line_not_an_exact_source_row")
        if predicate in PERSON_PREDICATES and (
            getattr(candidate, "valid_from", None)
            or getattr(candidate, "valid_to", None)
            or _DATE_RE.search(raw_line)
            or _VI_DATE_RE.search(raw_line)
        ) and not dated_person_rows_verified:
            blockers.add("date_bearing_person_blocked")

    key = (_entity_id(subject), predicate, period_end)
    coverages = list(coverage_by_key.get(key, ()))
    if len(coverages) != 1:
        blockers.add("matching_coverage_row_not_unique")
    elif int(getattr(coverages[0], "extracted_cardinality", -1)) != len(candidates):
        blockers.add("coverage_extracted_count_does_not_match_candidates")
    elif (
        getattr(coverages[0], "expected_cardinality", None) is not None
        and int(coverages[0].expected_cardinality) != len(inspection.rows)
    ):
        blockers.add("coverage_expected_count_conflicts_with_literal_rows")
    if len({str(getattr(candidate, "id", "")) for candidate in candidates}) != len(candidates):
        blockers.add("duplicate_candidate_ids")

    if blockers:
        return None, sorted(blockers)

    names = ", ".join(sorted(row.name for row in inspection.rows))
    chunk_id = str(getattr(chunk, "chunk_id", ""))
    relation_reason = _safe_reason(
        f"chunk:{chunk_id}; literal_rows={len(inspection.rows)}; candidates={len(candidates)}; names={names}; "
        "each candidate raw_line equals one literal row"
    )
    completeness_reason = _safe_reason(
        f"chunk:{chunk_id}; closed_single_chunk_roster; literal_rows={len(inspection.rows)}; "
        f"candidates={len(candidates)}; exact_normalized_names={names}; coverage has no extra candidates"
    )
    return {
        "predicate": predicate,
        "reporting_period_end": period_end.isoformat(),
        "chunk_id": chunk_id,
        "expected_cardinality": len(inspection.rows),
        "relation_reason": relation_reason,
        "completeness_reason": completeness_reason,
    }, []


def _make_plan(
    *,
    version: Any,
    disclosure_chunk: Any,
    published_date: date,
    relation_sets: Sequence[dict[str, Any]],
    issuer_name: str,
) -> dict[str, Any]:
    version_id = str(getattr(version, "version_id", ""))
    digest = version_id.removeprefix("sha256:")[:16]
    ticker = str(getattr(getattr(version, "document", None), "ticker", ""))
    disclosure_id = str(getattr(disclosure_chunk, "chunk_id", ""))
    return {
        "schema": SCHEMA,
        "plan_id": f"r3-source-review-ALL401-{ticker}-{digest}",
        "tenant_key": str(getattr(version, "document", None).tenant_key),
        "corpus_id": str(getattr(version, "document", None).corpus_id),
        "reviewer_id": REVIEWER_ID,
        "identity_reason": _safe_reason(
            f"issuer={issuer_name}; ticker={ticker}; disclosure_chunk={disclosure_id}; "
            "source metadata company_name and ticker match the same Markdown source; no identity warnings"
        ),
        "rights_policy": RIGHTS_POLICY,
        "rights_scope": RIGHTS_SCOPE,
        "rights_reason": _safe_reason(
            "User explicitly authorized approved-test for local-development-only review artifacts; no public redistribution approval is inferred."
        ),
        "sources": [
            {
                "version_id": version_id,
                "official_url": f"urn:local-md:chunk:{disclosure_id}",
                "official_known_as_of": end_of_day_vietnam(published_date).isoformat(),
                "temporal_reason": _safe_reason(
                    f"disclosure_chunk:{disclosure_id}; explicit sentence contains the unique disclosure date "
                    f"{published_date.isoformat()}; end-of-day +07:00; source text period and issuer/ticker agree"
                ),
                "relation_sets": list(relation_sets),
            }
        ],
    }


def _blocker_payload(version: Any, blockers: Sequence[str], relation_blockers: dict[str, Sequence[str]]) -> dict[str, Any]:
    document = getattr(version, "document", None)
    return {
        "schema": "ai-knowledge-r3-source-review-blockers/v1",
        "proposal_status": "blocked",
        "policy_version": POLICY_VERSION,
        "ticker": str(getattr(document, "ticker", "")),
        "version_id": str(getattr(version, "version_id", "")),
        "tenant_key": str(getattr(document, "tenant_key", "")),
        "corpus_id": str(getattr(document, "corpus_id", "")),
        "source_period_end": _iso(getattr(document, "period_end", None)),
        "source_report_type": str(getattr(document, "report_type", "")),
        "blockers": sorted(set(blockers)),
        "relation_blockers": {
            key: sorted(set(values)) for key, values in sorted(relation_blockers.items())
        },
        "chat_serving_enabled": False,
    }


def _assert_local_eval_db(alias: str) -> None:
    import django

    django.setup()
    from django.conf import settings

    database = settings.DATABASES.get(alias)
    if database is None:
        raise RuntimeError(f"missing database alias: {alias}")
    if str(database.get("HOST") or "").strip() != EXPECTED_DB_HOST:
        raise RuntimeError(f"fail-closed: expected {alias}.HOST={EXPECTED_DB_HOST}")
    if str(database.get("PORT") or "").strip() != EXPECTED_DB_PORT:
        raise RuntimeError(f"fail-closed: expected {alias}.PORT={EXPECTED_DB_PORT}")
    if str(database.get("NAME") or "").strip() != EXPECTED_DB_NAME:
        raise RuntimeError(f"fail-closed: expected eval database {EXPECTED_DB_NAME}")


def _load_read_only_inputs(alias: str, corpus_id: str, tickers: set[str] | None) -> dict[str, Any]:
    from django.db import connections, transaction
    from django.db.models import Q
    from ai_knowledge.models import (
        KnowledgeChunk,
        KnowledgeDocumentVersion,
        KnowledgeRelationCandidate,
        KnowledgeRelationSetCoverage,
    )

    connection = connections[alias]
    with transaction.atomic(using=alias):
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
        version_query = KnowledgeDocumentVersion.objects.using(alias).filter(
            document__corpus_id=corpus_id,
            document__tenant_key="public",
            is_active=True,
        )
        if tickers:
            version_query = version_query.filter(document__ticker__in=sorted(tickers))
        versions = list(version_query.select_related("document").order_by("document__ticker", "document__period_end", "version_id"))
        version_ids = [str(version.id) for version in versions]
        candidates = list(
            KnowledgeRelationCandidate.objects.using(alias)
            .filter(source_version_id__in=version_ids, corpus_id=corpus_id, tenant_key="public")
            .select_related("subject", "object", "source_version", "source_chunk")
            .order_by("source_version_id", "predicate", "reporting_period_end", "object__canonical_name", "id")
        )
        candidate_chunk_ids = {str(candidate.source_chunk_id) for candidate in candidates}
        seed_query = KnowledgeChunk.objects.using(alias).filter(version_id__in=version_ids).filter(
            Q(content__icontains="thông tin này") | Q(chunk_id__in=sorted(candidate_chunk_ids))
        )
        seed_chunks = list(seed_query.order_by("version_id", "ordinal", "chunk_id"))
        ranges_by_version: defaultdict[str, list[tuple[int, int]]] = defaultdict(list)
        for chunk in seed_chunks:
            ordinal = int(chunk.ordinal)
            ranges_by_version[str(chunk.version_id)].append((max(0, ordinal - 2), ordinal + 2))
        neighbor_query = Q()
        for version_pk, ranges in ranges_by_version.items():
            merged: list[list[int]] = []
            for start, end in sorted(ranges):
                if merged and start <= merged[-1][1] + 1:
                    merged[-1][1] = max(merged[-1][1], end)
                else:
                    merged.append([start, end])
            for start, end in merged:
                neighbor_query |= Q(version_id=version_pk, ordinal__gte=start, ordinal__lte=end)
        chunks = list(
            KnowledgeChunk.objects.using(alias)
            .filter(neighbor_query)
            .order_by("version_id", "ordinal", "chunk_id")
        ) if ranges_by_version else []
        subject_ids = sorted({_entity_id(candidate.subject) for candidate in candidates})
        coverages = list(
            KnowledgeRelationSetCoverage.objects.using(alias).filter(
                tenant_key="public",
                corpus_id=corpus_id,
                subject_id__in=subject_ids,
            ).select_related("subject")
        )
    return {"versions": versions, "candidates": candidates, "chunks": chunks, "coverages": coverages}


def build_proposals(inputs: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Pure proposal assembly over already-loaded ORM objects."""

    versions = list(inputs["versions"])
    candidates_by_version: defaultdict[str, list[Any]] = defaultdict(list)
    for candidate in inputs["candidates"]:
        candidates_by_version[str(candidate.source_version_id)].append(candidate)
    chunks_by_version: defaultdict[str, list[Any]] = defaultdict(list)
    chunks_by_id: dict[str, Any] = {}
    for chunk in inputs["chunks"]:
        version_id = str(getattr(chunk, "version_id", ""))
        chunks_by_version[version_id].append(chunk)
        chunks_by_id[str(chunk.chunk_id)] = chunk
    coverage_by_key: defaultdict[tuple[str, str, date], list[Any]] = defaultdict(list)
    for coverage in inputs["coverages"]:
        period_end = getattr(coverage, "reporting_period_end", None)
        if isinstance(period_end, date):
            coverage_by_key[(_entity_id(coverage.subject), str(coverage.predicate), period_end)].append(coverage)

    tax_codes_by_ticker: defaultdict[str, set[str]] = defaultdict(set)
    for version in versions:
        metadata = _metadata(version.source_metadata)
        tax_code = str(metadata.get("tax_code") or "").strip()
        if tax_code:
            tax_codes_by_ticker[str(version.document.ticker)].add(tax_code)

    plans: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    for version in versions:
        version_id = str(version.version_id)
        source_blockers: set[str] = set()
        relation_blockers: dict[str, list[str]] = {}
        metadata = _metadata(version.source_metadata)
        source_chunks = chunks_by_version.get(str(version.id), [])
        disclosure_chunk, published_date, temporal_blockers, _sentence, disclosure_context = _source_temporal(version, source_chunks)
        source_blockers.update(temporal_blockers)
        source_text = "\n\n".join(str(getattr(chunk, "content", "")) for chunk in source_chunks)
        source_blockers.update(
            _source_identity_blockers(
                version,
                tax_codes_by_ticker[str(version.document.ticker)],
                disclosure_context,
                source_content=source_text,
            )
        )
        if version.lifecycle != "published":
            source_blockers.add("source_not_published")
        if version.answer_acceptance != "accepted":
            source_blockers.add("source_answer_acceptance_not_accepted")
        if not version.is_active:
            source_blockers.add("source_not_active")
        if disclosure_chunk is None or published_date is None:
            source_blockers.add("temporal_gate_not_provable")
        if disclosure_chunk is not None and not _chunk_content_hash(disclosure_chunk):
            source_blockers.add("disclosure_chunk_hash_mismatch")

        grouped: defaultdict[tuple[str, date | None], list[Any]] = defaultdict(list)
        for candidate in candidates_by_version.get(str(version.id), []):
            period_end = getattr(candidate, "reporting_period_end", None)
            grouped[(str(candidate.predicate), period_end)].append(candidate)
        relation_sets: list[dict[str, Any]] = []
        skipped_for_version = False
        for (predicate, period_end), group in sorted(grouped.items(), key=lambda item: (item[0][0], str(item[0][1]))):
            group_key = f"{predicate}/{period_end.isoformat() if isinstance(period_end, date) else 'null'}"
            if not isinstance(period_end, date):
                relation_blockers[group_key] = ["candidate_reporting_period_missing"]
                continue
            coverage_key = (
                _entity_id(group[0].subject),
                predicate,
                period_end,
            )
            matching_coverages = list(coverage_by_key.get(coverage_key, ()))
            if (
                len(matching_coverages) == 1
                and str(getattr(matching_coverages[0], "review_status", "")) == "accepted"
                and str(getattr(matching_coverages[0], "completeness_status", "")) == "complete"
                and all(_candidate_status(candidate) == "accepted" for candidate in group)
            ):
                skipped_for_version = True
                inputs.setdefault("_proposal_skips", []).append(
                    {
                        "ticker": str(version.document.ticker),
                        "version_id": version_id,
                        "predicate": predicate,
                        "reporting_period_end": period_end.isoformat(),
                        "reason": "already_accepted_complete_coverage",
                    }
                )
                continue
            relation_set, group_blockers = _relation_group_review(
                version=version,
                predicate=predicate,
                period_end=period_end,
                candidates=group,
                chunks_by_id=chunks_by_id,
                coverage_by_key=coverage_by_key,
                period_context=disclosure_context,
            )
            if relation_set is None:
                relation_blockers[group_key] = group_blockers
            else:
                relation_sets.append(relation_set)

        if source_blockers or not relation_sets:
            if not relation_sets and not relation_blockers and not skipped_for_version and not source_blockers:
                relation_blockers["source"] = ["no_provable_relation_set"]
            if source_blockers or relation_blockers:
                blockers.append(_blocker_payload(version, sorted(source_blockers), relation_blockers))
            continue

        issuer_name = str(metadata.get("company_name") or version.document.ticker)
        plans.append(
            _make_plan(
                version=version,
                disclosure_chunk=disclosure_chunk,
                published_date=published_date,
                relation_sets=relation_sets,
                issuer_name=issuer_name,
            )
        )
        if relation_blockers:
            blockers.append(_blocker_payload(version, [], relation_blockers))
    return plans, blockers


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _assert_fresh_output_dir(directory: Path) -> None:
    """Require a new or empty output root; never delete a prior audit run."""

    if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
        raise RuntimeError(
            f"output directory must be new or empty; choose a fresh run directory: {directory}"
        )
    directory.mkdir(parents=True, exist_ok=True)


def _plan_filename(plan: dict[str, Any]) -> str:
    source = plan["sources"][0]
    version_id = source["version_id"].removeprefix("sha256:")
    ticker = plan["plan_id"].split("-")[4]
    return f"{ticker}_{version_id}.json"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-id", default=EXPECTED_CORPUS_ID)
    parser.add_argument("--settings-module", default="config.settings_chat_r2_e2e")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--ticker", action="append", help="Optional bounded ticker subset; default is ALL401.")
    parser.add_argument("--strict", action="store_true", help="Return non-zero when any source is blocked.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    output_dir = args.output_dir.resolve()
    _assert_fresh_output_dir(output_dir)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings_module)
    import django

    django.setup()
    from ai_knowledge.db_router import knowledge_database_alias

    alias = knowledge_database_alias()
    _assert_local_eval_db(alias)
    tickers = {str(value).strip().upper() for value in args.ticker if str(value).strip()} if args.ticker else None
    inputs = _load_read_only_inputs(alias, args.corpus_id, tickers)
    plans, blockers = build_proposals(inputs)

    drafts_dir = output_dir / "drafts"
    blockers_dir = output_dir / "blockers"
    for plan in plans:
        _write_json(drafts_dir / _plan_filename(plan), plan)
    for blocker in blockers:
        _write_json(blockers_dir / f"{blocker['ticker']}_{blocker['version_id'].removeprefix('sha256:')}.json", blocker)

    tickers_seen = {str(version.document.ticker) for version in inputs["versions"]}
    result = {
        "schema": RESULT_SCHEMA,
        "policy_version": POLICY_VERSION,
        "proposal_status": "ready_with_blockers" if blockers else "ready",
        "mode": "read-only-db-dry-run",
        "database": {"alias": alias, "host": EXPECTED_DB_HOST, "port": EXPECTED_DB_PORT, "name": EXPECTED_DB_NAME},
        "corpus_id": args.corpus_id,
        "ticker_count": len(tickers_seen),
        "expected_ticker_count": EXPECTED_TICKER_COUNT if not tickers else len(tickers),
        "source_version_count": len(inputs["versions"]),
        "draft_plan_count": len(plans),
        "blocked_source_count": len(blockers),
        "relation_set_count": sum(len(plan["sources"][0]["relation_sets"]) for plan in plans),
        "skipped_already_accepted_relation_set_count": len(inputs.get("_proposal_skips", [])),
        "output_drafts": str(drafts_dir),
        "output_blockers": str(blockers_dir),
        "chat_serving_enabled": False,
    }
    _write_json(output_dir / "readiness.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    if args.strict and blockers:
        return 1
    if not tickers and len(tickers_seen) != EXPECTED_TICKER_COUNT:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
