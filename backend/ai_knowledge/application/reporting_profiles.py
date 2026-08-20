from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date


REPORTING_PROFILE_VERSION = "vn-financial-reporting-profile/v1"


def _fold(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        character
        for character in unicodedata.normalize("NFD", translated).upper()
        if unicodedata.category(character) != "Mn"
    )


_REFERENCE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("tt99_2025", r"\b99\s*/\s*2025\s*/\s*TT-BTC\b"),
    ("tt200_2014", r"\b200\s*/\s*2014\s*/\s*TT-BTC\b"),
    ("tt202_2014", r"\b202\s*/\s*2014\s*/\s*TT-BTC\b"),
    ("tt43_2026", r"\b43\s*/\s*2026\s*/\s*TT-BTC\b"),
    ("tt210_2014", r"\b210\s*/\s*2014\s*/\s*TT-BTC\b"),
    ("tt199_2014", r"\b199\s*/\s*2014\s*/\s*TT-BTC\b"),
    ("tt232_2012", r"\b232\s*/\s*2012\s*/\s*TT-BTC\b"),
    ("tt49_2014_nhnn", r"\b49\s*/\s*2014\s*/\s*TT-NHNN\b"),
    ("tt27_2021_nhnn", r"\b27\s*/\s*2021\s*/\s*TT-NHNN\b"),
)

_FORM_PATTERNS: tuple[tuple[str, str], ...] = (
    ("B05/TCTD-HN", r"\bB\s*0?5\s*/\s*TCTD-HN\b"),
    ("B09-CTCK", r"\bB\s*0?9[A-Z]?\s*-\s*CTCK\b"),
    ("B01-CTCK", r"\bB\s*0?1[A-Z]?\s*-\s*CTCK\b"),
    ("B02-CTCK", r"\bB\s*0?2[A-Z]?\s*-\s*CTCK\b"),
    ("B03-CTCK", r"\bB\s*0?3[A-Z]?\s*-\s*CTCK\b"),
    ("B09-DN/HN", r"\bB\s*0?9[A-Z]?\s*-\s*DN\s*/\s*HN\b"),
    ("B09-DN", r"\bB\s*0?9[A-Z]?\s*-\s*DN\b"),
)


@dataclass(frozen=True)
class FinancialReportingProfile:
    industry_family: str
    base_regime: str
    consolidation_regime: str
    form_code: str
    declared_references: tuple[str, ...]
    profile_version: str = REPORTING_PROFILE_VERSION

    def metadata(self) -> dict:
        return {
            "industry_family": self.industry_family,
            "base_regime": self.base_regime,
            "consolidation_regime": self.consolidation_regime,
            "form_code": self.form_code,
            "declared_references": list(self.declared_references),
            "profile_version": self.profile_version,
        }


def detect_financial_reporting_profile(
    text: str,
    *,
    period_end: str | date | None = None,
) -> FinancialReportingProfile:
    """Detect source-declared reporting layers without asserting legal compliance."""

    folded = _fold(text)
    references = tuple(
        identity for identity, pattern in _REFERENCE_PATTERNS if re.search(pattern, folded)
    )
    form_code = next(
        (identity for identity, pattern in _FORM_PATTERNS if re.search(pattern, folded)),
        "",
    )
    year = int(str(period_end)[:4]) if period_end else 0

    if form_code == "B05/TCTD-HN" or "tt49_2014_nhnn" in references:
        industry_family = "credit_institution"
        base_regime = "tctd_financial_reporting"
    elif form_code.endswith("-CTCK") or "tt210_2014" in references:
        industry_family = "securities_company"
        base_regime = "tt210_2014"
    elif (
        "tt199_2014" in references
        or "tt232_2012" in references
        or "DOANH NGHIEP BAO HIEM" in folded
    ):
        industry_family = "insurance"
        base_regime = "tt99_2025" if year >= 2026 and "tt99_2025" in references else "tt200_2014"
    else:
        industry_family = "general_enterprise"
        if year >= 2026 and "tt99_2025" in references:
            base_regime = "tt99_2025"
        elif "tt200_2014" in references:
            base_regime = "tt200_2014"
        else:
            base_regime = "source_unspecified"

    if year >= 2026 and "tt43_2026" in references:
        consolidation_regime = "tt202_2014_amended_by_tt43_2026"
    elif "tt202_2014" in references:
        consolidation_regime = "tt202_2014"
    else:
        consolidation_regime = "source_unspecified"

    return FinancialReportingProfile(
        industry_family=industry_family,
        base_regime=base_regime,
        consolidation_regime=consolidation_regime,
        form_code=form_code,
        declared_references=references,
    )
