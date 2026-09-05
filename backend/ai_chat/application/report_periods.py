from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Literal


@dataclass(frozen=True)
class ReportPeriodSelection:
    mode: Literal["exact", "year_window", "latest"]
    exact: date | None = None
    period_from: date | None = None
    period_to: date | None = None


_DATE_RE = re.compile(
    r"\b(?P<day>\d{1,2})[./-](?P<month>\d{1,2})[./-](?P<year>\d{4})\b"
)
_WRITTEN_DATE_RE = re.compile(
    r"\bngay\s+(?P<day>\d{1,2})\s+thang\s+(?P<month>\d{1,2})\s+nam\s+(?P<year>20\d{2})\b"
)
_QUARTER_RE = re.compile(
    r"\b(?:q|quy)\s*(?P<quarter>[1-4])\s*(?:nam\s*)?(?P<year>20\d{2})\b"
)
_ANNUAL_REPORT_RE = re.compile(
    r"\b(?:bctc|bao cao tai chinh|bao cao kiem toan|kiem toan)\b"
    r".{0,40}\bnam\s+(?P<year>20\d{2})\b"
)
_YEAR_RE = re.compile(r"\bnam\s+(?P<year>20\d{2})\b")
_BARE_YEAR_RE = re.compile(r"(?<!\d)(?P<year>20\d{2})(?!\d)")


def _fold(value: str) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def resolve_qualitative_report_period(text: str) -> ReportPeriodSelection:
    """Interpret report periods without pretending a year-end filing exists."""

    folded = _fold(text)
    for expression, target in ((_DATE_RE, text), (_WRITTEN_DATE_RE, folded)):
        match = expression.search(target)
        if match:
            try:
                exact = date(
                    int(match.group("year")),
                    int(match.group("month")),
                    int(match.group("day")),
                )
            except ValueError:
                return ReportPeriodSelection("latest")
            return ReportPeriodSelection("exact", exact=exact)
    quarter = _QUARTER_RE.search(folded)
    if quarter:
        year = int(quarter.group("year"))
        month = int(quarter.group("quarter")) * 3
        day = {3: 31, 6: 30, 9: 30, 12: 31}[month]
        return ReportPeriodSelection("exact", exact=date(year, month, day))
    annual = _ANNUAL_REPORT_RE.search(folded)
    if annual:
        return ReportPeriodSelection(
            "exact",
            exact=date(int(annual.group("year")), 12, 31),
        )
    year_match = _YEAR_RE.search(folded) or _BARE_YEAR_RE.search(folded)
    if year_match:
        year = int(year_match.group("year"))
        return ReportPeriodSelection(
            "year_window",
            period_from=date(year, 1, 1),
            period_to=date(year, 12, 31),
        )
    return ReportPeriodSelection("latest")
