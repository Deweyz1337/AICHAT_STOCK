"""Governed business semantics shared by routing and answer presentation.

User wording is treated as an expression of intent, not as an instruction to
query a technically incompatible source.  Policies describe where a concept
can be answered, which sources are only supporting evidence, and how to explain
that distinction without requiring the user to know financial terminology.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal


SourceDomain = Literal[
    "unspecified",
    "financial_statement",
    "market_data",
    "governance_document",
]
SourceRole = Literal["authoritative", "supporting", "incompatible", "unspecified"]


def fold_business_text(value: str) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


@dataclass(frozen=True)
class BusinessConceptPolicy:
    concept_id: str
    aliases: tuple[str, ...]
    primary_route: str
    capability_id: str
    authoritative_sources: tuple[SourceDomain, ...]
    supporting_sources: tuple[SourceDomain, ...] = ()
    document_answer_supported: bool = True
    source_explanation_vi: str | None = None
    alternatives_vi: tuple[str, ...] = ()


@dataclass(frozen=True)
class BusinessInterpretation:
    concept_id: str | None
    source_hint: SourceDomain
    source_role: SourceRole
    explanation_vi: str | None = None
    alternatives_vi: tuple[str, ...] = ()


BUSINESS_CONCEPT_POLICIES: tuple[BusinessConceptPolicy, ...] = (
    BusinessConceptPolicy(
        concept_id="market_cap",
        aliases=("vốn hóa", "vốn hoá", "market cap", "market capitalization", "市值"),
        primary_route="R1",
        capability_id="valuation_snapshot",
        authoritative_sources=("market_data",),
        supporting_sources=("financial_statement",),
        document_answer_supported=False,
        source_explanation_vi=(
            "Vốn hóa không phải là một chỉ tiêu nằm trực tiếp trong BCTC. "
            "BCTC có thể hỗ trợ kiểm tra số cổ phiếu lưu hành hoặc vốn chủ sở hữu, "
            "nhưng vốn hóa tại một ngày cần thêm giá thị trường của cổ phiếu cùng ngày."
        ),
        alternatives_vi=(
            "Vốn chủ sở hữu trong BCTC",
            "Số cổ phiếu lưu hành",
            "Vốn hóa theo dữ liệu giá thị trường",
        ),
    ),
    BusinessConceptPolicy(
        concept_id="net_income_after_tax",
        aliases=("lợi nhuận sau thuế", "lnst", "net income", "net profit"),
        primary_route="R1",
        capability_id="financial_fact",
        authoritative_sources=("financial_statement",),
    ),
    BusinessConceptPolicy(
        concept_id="roe",
        aliases=("roe", "return on equity"),
        primary_route="R1",
        capability_id="financial_fact",
        authoritative_sources=("financial_statement",),
    ),
    BusinessConceptPolicy(
        concept_id="roa",
        aliases=("roa", "return on assets"),
        primary_route="R1",
        capability_id="financial_fact",
        authoritative_sources=("financial_statement",),
    ),
    BusinessConceptPolicy(
        concept_id="pe",
        aliases=("p/e", "price earnings"),
        primary_route="R1",
        capability_id="valuation_snapshot",
        authoritative_sources=("market_data",),
        supporting_sources=("financial_statement",),
        source_explanation_vi=(
            "P/E cần giá thị trường và lợi nhuận trên mỗi cổ phiếu; BCTC chỉ cung cấp "
            "phần dữ liệu lợi nhuận/EPS, không đủ để xác định P/E tại một ngày."
        ),
    ),
    BusinessConceptPolicy(
        concept_id="cash",
        aliases=("tiền mặt", "tiền và tương đương tiền"),
        primary_route="R2",
        capability_id="document_explanation",
        authoritative_sources=("financial_statement",),
    ),
    BusinessConceptPolicy(
        concept_id="loans",
        aliases=("dư nợ", "cho vay khách hàng", "customer loans"),
        primary_route="R2",
        capability_id="document_explanation",
        authoritative_sources=("financial_statement",),
    ),
)

_POLICY_BY_ID = {policy.concept_id: policy for policy in BUSINESS_CONCEPT_POLICIES}


def detect_source_hint(text: str) -> SourceDomain:
    folded = fold_business_text(text)
    if any(
        phrase in folded
        for phrase in (
            "bctc",
            "bao cao tai chinh",
            "thuyet minh",
            "financial statement",
            "notes to",
        )
    ):
        return "financial_statement"
    if any(phrase in folded for phrase in ("gia thi truong", "du lieu thi truong", "market data")):
        return "market_data"
    if any(phrase in folded for phrase in ("bao cao quan tri", "corporate governance")):
        return "governance_document"
    return "unspecified"


def resolve_business_concept(text: str) -> BusinessConceptPolicy | None:
    folded = fold_business_text(text)
    matches = tuple(
        policy
        for policy in BUSINESS_CONCEPT_POLICIES
        if any(
            re.search(
                rf"(?<![a-z0-9]){re.escape(fold_business_text(alias))}(?![a-z0-9])",
                folded,
            )
            for alias in policy.aliases
        )
    )
    if not matches:
        return None
    return max(matches, key=lambda policy: max(len(fold_business_text(alias)) for alias in policy.aliases))


def interpret_business_request(text: str, concept_id: str | None = None) -> BusinessInterpretation:
    policy = _POLICY_BY_ID.get(str(concept_id or "")) or resolve_business_concept(text)
    source_hint = detect_source_hint(text)
    if policy is None:
        return BusinessInterpretation(None, source_hint, "unspecified")
    if source_hint == "unspecified":
        role: SourceRole = "unspecified"
    elif source_hint in policy.authoritative_sources:
        role = "authoritative"
    elif source_hint in policy.supporting_sources:
        role = "supporting"
    else:
        role = "incompatible"
    return BusinessInterpretation(
        policy.concept_id,
        source_hint,
        role,
        policy.source_explanation_vi if role in {"supporting", "incompatible"} else None,
        policy.alternatives_vi if role in {"supporting", "incompatible"} else (),
    )


def policy_for_concept(concept_id: str | None) -> BusinessConceptPolicy | None:
    return _POLICY_BY_ID.get(str(concept_id or ""))
