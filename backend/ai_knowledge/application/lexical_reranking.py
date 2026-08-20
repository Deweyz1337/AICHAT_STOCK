from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

from ai_knowledge.application.ports import RetrievedChunk


LEXICAL_TABLE_RERANKER_VERSION = "financial-table-bm25/v1"
FINANCIAL_TABLE_FAMILY_PRIOR_VERSION = "financial-table-family-prior/v1"
FINANCIAL_NOTE_DETAIL_PRIOR_VERSION = "financial-note-detail-prior/v1"

_FORMAL_STATEMENT_TITLES = (
    "bang can doi ke toan",
    "bao cao tinh hinh tai chinh",
    "bao cao ket qua hoat dong",
    "bao cao ket qua kinh doanh",
    "bao cao luu chuyen tien te",
)


def _fold(value: str) -> str:
    translated = str(value).translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )


def _tokens(value: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9]+", _fold(value)))


def rerank_financial_table_candidates(
    query: str,
    candidates: tuple[RetrievedChunk, ...],
    *,
    limit: int = 30,
) -> tuple[RetrievedChunk, ...]:
    """BM25 rerank a bounded PostgreSQL table-candidate pool.

    PostgreSQL FTS remains the ACL-first candidate generator. This deterministic
    stage compensates for long Vietnamese questions and table-length effects
    without loading a neural reranker in the request process.
    """

    bounded_limit = max(1, min(int(limit), 100))
    if not candidates:
        return ()
    documents = [_tokens(row.content) for row in candidates]
    document_frequency: Counter[str] = Counter()
    for tokens in documents:
        document_frequency.update(set(tokens))
    average_length = sum(map(len, documents)) / len(documents) or 1.0
    query_tokens = _tokens(query)
    ranked: list[tuple[float, RetrievedChunk]] = []
    for candidate, tokens in zip(candidates, documents, strict=True):
        frequencies = Counter(tokens)
        score = 0.0
        for token in query_tokens:
            frequency = frequencies[token]
            if not frequency:
                continue
            inverse_frequency = math.log(
                1
                + (len(documents) - document_frequency[token] + 0.5)
                / (document_frequency[token] + 0.5)
            )
            denominator = frequency + 1.2 * (
                0.25 + 0.75 * len(tokens) / average_length
            )
            score += inverse_frequency * frequency * 2.2 / denominator
        ranked.append((score, candidate))
    ranked.sort(key=lambda item: (-item[0], item[1].chunk_id))
    return tuple(candidate for _, candidate in ranked[:bounded_limit])


def prioritize_financial_table_families(
    candidates: tuple[RetrievedChunk, ...],
    preferred_families: tuple[str, ...],
) -> tuple[RetrievedChunk, ...]:
    """Stable-partition tables by planner-inferred reporting family."""

    preferred = frozenset(preferred_families)
    if not preferred:
        return candidates

    def matches(chunk: RetrievedChunk) -> bool:
        metadata = chunk.metadata or {}
        contract = metadata.get("table_contract") or {}
        family = str(
            contract.get("table_family")
            or metadata.get("table_family")
            or ""
        )
        return family in preferred

    return tuple(
        candidate
        for _, candidate in sorted(
            enumerate(candidates),
            key=lambda item: (not matches(item[1]), item[0]),
        )
    )


def prioritize_financial_note_details(
    candidates: tuple[RetrievedChunk, ...],
) -> tuple[RetrievedChunk, ...]:
    """Demote formal-statement index tables for financial-note questions.

    Statements frequently contain a numeric "Thuyết minh" reference column.
    They remain fallback candidates, but detailed note tables are evaluated
    first.  This is a stable partition and never removes source evidence.
    """

    def is_formal_statement(chunk: RetrievedChunk) -> bool:
        metadata = chunk.metadata or {}
        contract = metadata.get("table_contract") or {}
        title = _fold(
            " ".join(
                str(value or "")
                for value in (
                    contract.get("note_title"),
                    contract.get("table_title"),
                    chunk.section_path,
                )
            )
        )
        return any(pattern in title for pattern in _FORMAL_STATEMENT_TITLES)

    return tuple(
        candidate
        for _, candidate in sorted(
            enumerate(candidates),
            key=lambda item: (is_formal_statement(item[1]), item[0]),
        )
    )
