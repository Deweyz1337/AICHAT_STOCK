from __future__ import annotations

import re
import unicodedata
from decimal import Decimal


FINANCIAL_VOCABULARY_VERSION = "vas-financial-vocabulary/v1"

_CONCEPT_ALIASES = {
    "total": ("cong", "tong", "tong cong", "total"),
    "accumulated_depreciation": (
        "gia tri hao mon luy ke",
        "hao mon luy ke",
        "khau hao luy ke",
        "accumulated depreciation",
    ),
}

_FINANCIAL_STOPWORDS = frozenset(
    {
        "ai",
        "bao",
        "bang",
        "bao",
        "cao",
        "cho",
        "cua",
        "co",
        "duoc",
        "gi",
        "hay",
        "kem",
        "la",
        "nam",
        "ngay",
        "nhieu",
        "tai",
        "theo",
        "thang",
        "thi",
        "trong",
        "va",
        "voi",
        "vnd",
    }
)


def fold_financial_text(value: str) -> str:
    translated = str(value).translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9%]+", " ", normalized).strip()


def canonical_financial_concept(value: str) -> str:
    folded = fold_financial_text(value)
    for concept, aliases in _CONCEPT_ALIASES.items():
        if folded in aliases:
            return concept
    return folded


def financial_terms(value: str) -> tuple[str, ...]:
    return tuple(
        token
        for token in fold_financial_text(value).split()
        if len(token) >= 2
        and token not in _FINANCIAL_STOPWORDS
        and not token.isdigit()
    )


def unit_multiplier(unit: str) -> Decimal:
    folded = fold_financial_text(unit)
    if "ty " in f"{folded} " or folded.startswith("ty"):
        return Decimal("1000000000")
    if "trieu" in folded:
        return Decimal("1000000")
    if "nghin" in folded or "ngan" in folded:
        return Decimal("1000")
    return Decimal("1")
