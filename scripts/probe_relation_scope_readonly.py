"""Bounded, read-only audit of lender/borrower evidence in published reports.

This probe is intentionally an evidence inventory, not an answer extractor.  It
searches accepted active chunks for two lender alias sets (MBB and VPBank), then
records local role signals and exclusion contexts.  A lender mention in a
deposit, guarantee, settled-loan, or multi-bank passage is kept as a negative
observation.  A consolidated report is never promoted to a named borrower
without an explicit local subject.

The query shape follows ``probe_lending_corpus_readonly.py``: the connection is
read-only, every statement has a 20 second timeout, results are capped, and no
corpus, index, metadata, or source file is changed.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from probe_lending_corpus_readonly import (  # type: ignore
    DEFAULT_CORPUS,
    _connect,
    _jsonable,
    _rows,
)


DEFAULT_MAX_ROWS = 24
DEFAULT_MAX_INDUSTRY_CONTEXT_DOCS = 12

# Long aliases are deliberately preferred.  Short aliases are matched with a
# non-ASCII-safe ASCII boundary so ``MB`` cannot match ``MBB`` or an ordinary
# Vietnamese word.  Alias matching is only discovery; role acceptance is
# decided from the nearby source text below.
LENDER_ALIASES: dict[str, tuple[str, ...]] = {
    "MBB": (
        "Ngân hàng TMCP Quân Đội",
        "Ngân hàng Quân Đội",
        "MBB",
        "MB",
    ),
    "VPBANK": (
        "Ngân hàng TMCP Việt Nam Thịnh Vượng",
        "Ngân hàng Việt Nam Thịnh Vượng",
        "VPBank",
        "VPB",
    ),
}

SEARCH_GROUPS: tuple[dict[str, Any], ...] = (
    {
        "id": "named_loan_mbb",
        "kind": "named_loan",
        "lender": "MBB",
        "anchors": ("khoản vay", "vay ngân hàng", "dư nợ", "hạn mức", "giải ngân"),
        "label": "MBB named loan relation",
    },
    {
        "id": "named_loan_vpbank",
        "kind": "named_loan",
        "lender": "VPBANK",
        "anchors": ("khoản vay", "vay ngân hàng", "dư nợ", "hạn mức", "giải ngân"),
        "label": "VPBank named loan control",
    },
    {
        "id": "deposit_mbb",
        "kind": "deposit",
        "lender": "MBB",
        "anchors": ("tiền gửi", "tiền gửi có kỳ hạn", "tài sản bảo đảm"),
        "label": "MBB deposit or deposit collateral control",
    },
    {
        "id": "guarantee_mbb",
        "kind": "guarantee",
        "lender": "MBB",
        "anchors": ("bảo lãnh", "cam kết bảo lãnh", "nghĩa vụ bảo lãnh"),
        "label": "MBB guarantee control",
    },
    {
        "id": "settled_mbb",
        "kind": "settled_loan",
        "lender": "MBB",
        "anchors": ("đã tất toán", "tất toán khoản vay", "đã thanh toán hết", "đã thanh lý"),
        "label": "MBB settled-loan control",
    },
    {
        "id": "multi_bank_mbb",
        "kind": "multi_bank",
        "lender": "MBB",
        "anchors": ("các ngân hàng", "nhiều ngân hàng", "nhiều tổ chức tín dụng", "đồng tài trợ", "hợp vốn"),
        "label": "MBB multi-bank context control",
    },
)

_SHORT_ALIAS_RE = re.compile(r"^[A-Z0-9]+$")
_INDUSTRY_RE = re.compile(
    r"(?:bất động sản|địa ốc|real estate|realty|kinh doanh bất động sản)",
    re.IGNORECASE,
)
_HEADER_COMPANY_RE = re.compile(r"(?:công ty|tập đoàn|ngân hàng).{0,180}", re.IGNORECASE)
_SETTLED_RE = re.compile(r"(?:đã\s+tất\s+toán|tất\s+toán\s+ khoản\s+vay|đã\s+thanh\s+toán\s+hết|đã\s+thanh\s+lý)", re.IGNORECASE)
_DEPOSIT_RE = re.compile(r"(?:tiền\s+gửi|tiền\s+gửi\s+có\s+kỳ\s+hạn)", re.IGNORECASE)
_GUARANTEE_RE = re.compile(r"(?:bảo\s+lãnh|cam\s+kết\s+bảo\s+lãnh|nghĩa\s+vụ\s+bảo\s+lãnh)", re.IGNORECASE)
_MULTI_BANK_RE = re.compile(r"(?:các\s+ngân\s+hàng|nhiều\s+ngân\s+hàng|nhiều\s+tổ\s+chức\s+tín\s+dụng|đồng\s+tài\s+trợ|hợp\s+vốn)", re.IGNORECASE)
_LENDER_COLUMN_RE = re.compile(r"(?:bên\s+cho\s+vay|ngân\s+hàng\s+cho\s+vay)", re.IGNORECASE)
_BENCHMARK_ONLY_RE = re.compile(
    r"(?:lãi\s+suất|lãi\s+suất\s+tham\s+chiếu|lãi\s+suất\s+huy\s+động|tiết\s+kiệm).{0,220}",
    re.IGNORECASE,
)
_BOND_TO_LENDER_RE = re.compile(
    r"(?:phát\s+hành\s+trái\s+phiếu|huy\s+động\s+bằng\s+việc\s+phát\s+hành).{0,180}\bcho\b",
    re.IGNORECASE,
)
_LOAN_RE = re.compile(
    r"(?:khoản\s+vay|vay\s+ngân\s+hàng|dư\s+nợ|hạn\s+mức|đã\s+giải\s+ngân|giải\s+ngân|vay\s+vốn)",
    re.IGNORECASE,
)


def _alias_predicate(column: str, aliases: tuple[str, ...]) -> tuple[str, list[str]]:
    # Use the corpus' persisted GIN full-text vector.  Besides staying within
    # the probe timeout on the whole corpus, ``plainto_tsquery`` treats MB as a
    # token, so it cannot match MBB or an arbitrary substring.  The content
    # excerpt is still inspected with the exact alias boundary below.
    clauses: list[str] = []
    params: list[str] = []
    for alias in aliases:
        clauses.append(f"{column} @@ plainto_tsquery('simple', %s)")
        params.append(alias)
    return "(" + " OR ".join(clauses) + ")", params


def _terms_predicate(column: str, terms: tuple[str, ...]) -> tuple[str, list[str]]:
    return (
        "(" + " OR ".join(
            f"{column} @@ plainto_tsquery('simple', %s)" for _ in terms
        ) + ")",
        list(terms),
    )


def _context(text: str, offset: int, *, radius: int = 760, limit: int = 1400) -> str:
    start = max(0, offset - radius)
    end = min(len(text), start + limit)
    value = text[start:end].strip()
    return value + ("…" if end < len(text) else "")


def _first_alias_offset(text: str, aliases: tuple[str, ...]) -> tuple[str | None, int | None]:
    folded = text.casefold()
    best: tuple[str | None, int | None] = (None, None)
    for alias in aliases:
        if len(alias) <= 2:
            match = re.search(
                r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])",
                text,
                re.IGNORECASE,
            )
            offset = match.start() if match else -1
        else:
            offset = folded.find(alias.casefold())
        if offset >= 0 and (best[1] is None or offset < best[1]):
            best = (alias, offset)
    return best


def _header_issuer(text: str) -> str | None:
    # Source chunks usually repeat the report heading.  Keep one short line as
    # an observation only; it is not a normalized company identity.
    for line in re.split(r"[\r\n]+", text):
        value = re.sub(r"\s+", " ", line).strip(" |#*-_")
        if not value or len(value) > 240:
            continue
        if _HEADER_COMPANY_RE.search(value) and not value.startswith("Công ty đã"):
            return value
    return None


def _source_role(text: str) -> str:
    prefix = text[:2200].casefold()
    issuer_heading = (_header_issuer(text) or "").casefold()
    if "báo cáo tài chính hợp nhất" in prefix or "thuyết minh báo cáo tài chính hợp nhất" in prefix:
        if "ngân hàng" in issuer_heading:
            return "consolidated_bank_report"
        return "consolidated_company_or_group_report"
    if "ngân hàng" in issuer_heading:
        return "bank_or_financial_institution_report"
    return "company_or_group_report"


def _industry_observation(text: str) -> dict[str, Any]:
    # A loan table or collateral paragraph can mention the real-estate sector
    # without establishing the borrower's industry.  Require the cue in the
    # observed issuer heading, which is a conservative period-local identity.
    heading = _header_issuer(text) or ""
    matches = list(_INDUSTRY_RE.finditer(heading))
    match = matches[0] if matches else None
    if match is None:
        return {
            "industry_terms": [],
            "industry_supported": False,
            "industry_support_scope": "none_in_candidate",
            "industry_quote": None,
        }
    quote = heading
    return {
        "industry_terms": sorted({m.group(0) for m in matches}, key=str.casefold),
        "industry_supported": True,
        "industry_support_scope": "issuer_heading",
        "industry_quote": heading,
    }


def _direct_lender_signal(window: str, alias: str | None) -> tuple[bool, str]:
    """Return a local lender-direction signal and its conservative basis."""
    if not alias:
        return False, "alias_not_bound"
    if _LENDER_COLUMN_RE.search(window):
        return True, "lender_column_or_heading"
    escaped = re.escape(alias)
    direct_patterns = (
        re.compile(
            r"(?:khoản\s+vay|vay\s+ngân\s+hàng|dư\s+nợ(?:\s+của\s+khoản\s+vay)?|hạn\s+mức).{0,220}(?:từ|tại|với|của|do)\s*"
            + escaped,
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:từ|tại|với|của)\s*" + escaped
            + r".{0,220}(?:khoản\s+vay|dư\s+nợ|hạn\s+mức|giải\s+ngân|cho\s+vay)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:khoản\s+vay|hạn\s+mức|dư\s+nợ).{0,220}" + escaped
            + r".{0,100}(?:giải\s+ngân|dư\s+nợ|thời\s+hạn)",
            re.IGNORECASE,
        ),
    )
    if any(pattern.search(window) for pattern in direct_patterns):
        return True, "explicit_loan_lender_phrase"
    if _BENCHMARK_ONLY_RE.search(window):
        return False, "interest_rate_benchmark_only"
    return False, "lender_direction_unverified"


def _classify(row: dict[str, Any], *, lender_key: str, kind: str) -> dict[str, Any]:
    text = str(row.get("content") or "")
    aliases = LENDER_ALIASES[lender_key]
    alias, offset = _first_alias_offset(text, aliases)
    window = _context(text, offset or 0, radius=760, limit=1800)
    loan_match = _LOAN_RE.search(window)
    deposit_match = _DEPOSIT_RE.search(window)
    guarantee_match = _GUARANTEE_RE.search(window)
    settled_match = _SETTLED_RE.search(window)
    multi_match = _MULTI_BANK_RE.search(window)
    source_role = _source_role(text)
    industry = _industry_observation(text)
    explicit_direction, direction_basis = _direct_lender_signal(window, alias)
    # ``vay ngân hàng`` in a named loan section is a useful source signal, but
    # never sufficient by itself when the source is a bank's own report.
    source_is_bank = source_role in {"bank_or_financial_institution_report", "consolidated_bank_report"}
    bond_to_lender = bool(_BOND_TO_LENDER_RE.search(window))
    current_loan_signal = bool(loan_match and explicit_direction and not settled_match and not bond_to_lender)
    exclusion_kinds: list[str] = []
    if deposit_match:
        exclusion_kinds.append("deposit_or_deposit_collateral")
    if guarantee_match:
        exclusion_kinds.append("guarantee")
    if settled_match:
        exclusion_kinds.append("settled_or_closed_loan")
    if multi_match:
        exclusion_kinds.append("multi_bank_context")
    if bond_to_lender and not settled_match:
        observation = "debt_instrument_to_named_lender_not_loan"
    elif not current_loan_signal and not exclusion_kinds:
        observation = "alias_without_role_signal"
    elif current_loan_signal and not exclusion_kinds and explicit_direction and not source_is_bank:
        observation = "possible_borrower_side_named_loan"
    elif current_loan_signal and any(
        exclusion != "multi_bank_context" for exclusion in exclusion_kinds
    ):
        observation = "mixed_loan_and_exclusion_context_requires_binding"
    else:
        observation = "excluded_or_non_borrower_context"
    consolidated = bool(row.get("consolidated")) or "hợp nhất" in text[:2400].casefold()
    local_subject = bool(re.search(r"(?:công ty|tập đoàn)\s+[A-ZÀ-ỸĐ][^|\n]{2,180}", window, re.IGNORECASE))
    return {
        "observation": observation,
        "requested_group_kind": kind,
        "lender_alias_hit": alias,
        "explicit_lender_loan_direction": explicit_direction,
        "lender_direction_basis": direction_basis,
        "current_loan_signal": current_loan_signal,
        "bond_to_lender_signal": bond_to_lender,
        "source_role_observed": source_role,
        "source_is_bank_report": source_is_bank,
        "consolidated_scope": consolidated,
        "local_subject_text_observed": local_subject,
        "exclusion_signals": exclusion_kinds,
        "industry": industry,
        "industry_context_receipt": None,
        "local_quote": window,
        "source_receipt": {
            "document_id": row.get("document_id"),
            "document_version_id": row.get("version_id"),
            "version_pk": row.get("version_pk"),
            "source_file": row.get("source_file"),
            "source_uri": row.get("source_uri"),
            "version_source_sha256": row.get("source_sha256"),
            "page_start": row.get("page_start"),
            "page_end": row.get("page_end"),
            "section_path": row.get("section_path"),
            "section_type": row.get("section_type"),
            "chunk_id": row.get("chunk_id"),
            "ordinal": row.get("ordinal"),
            "issuer_ticker_observed": row.get("ticker"),
            "period_end": row.get("period_end"),
            "consolidated": row.get("consolidated"),
            "issuer_heading_observed": _header_issuer(text),
            "quote": window,
        },
    }


def _same_document_industry_context(cursor: Any, args: argparse.Namespace, document_id: str) -> dict[str, Any] | None:
    """Find one bounded, same-period activity cue for a company report.

    This deliberately does not promote a sector row in a bank's loan table to
    the reporting company's industry.  A non-table page with an issuer
    activity cue is the only fallback used here.
    """
    if not document_id:
        return None
    rows = _rows(
        cursor,
        """
        SELECT d.id::text AS document_id, d.ticker, d.period_end, d.report_type,
               d.consolidated, v.version_id, v.source_sha256,
               v.id::text AS version_pk, v.source_file, v.source_uri,
               v.lifecycle, v.is_active, v.retrieval_acceptance,
               v.answer_acceptance, c.chunk_id, c.ordinal, c.page_start,
               c.page_end, c.section_path, c.section_type, c.searchable,
               c.metadata, c.content
        FROM ai_knowledge_chunks c
        JOIN ai_knowledge_document_versions v ON v.id = c.version_id
        JOIN ai_knowledge_documents d ON d.id = v.document_id
        WHERE d.id = %s::uuid
          AND v.lifecycle = 'published'
          AND v.is_active
          AND v.retrieval_acceptance = 'accepted'
          AND v.answer_acceptance = 'accepted'
          AND c.searchable
          AND (
              c.search_vector @@ plainto_tsquery('simple', %s)
              OR c.search_vector @@ plainto_tsquery('simple', %s)
              OR c.search_vector @@ plainto_tsquery('simple', %s)
          )
        ORDER BY (c.section_type = 'document_page') DESC,
                 c.page_start NULLS LAST, c.ordinal
        LIMIT 4
        """,
        (document_id, "bất động sản", "địa ốc", "real estate"),
    )
    for row in rows:
        text = str(row.get("content") or "")
        role = _source_role(text)
        if role not in {"company_or_group_report", "consolidated_company_or_group_report"}:
            continue
        if row.get("section_type") == "financial_note_table":
            continue
        matches = list(_INDUSTRY_RE.finditer(text))
        if not matches:
            continue
        nearby = text[max(0, matches[0].start() - 360) : matches[0].start() + 460]
        if not re.search(r"(?:hoạt\s+động|kinh\s+doanh|lĩnh\s+vực|ngành\s+nghề|dự\s+án)", nearby, re.IGNORECASE):
            continue
        return {
            "industry_terms": sorted({match.group(0) for match in matches}, key=str.casefold),
            "industry_supported": True,
            "industry_support_scope": "same_document_activity_page",
            "industry_quote": _context(text, matches[0].start(), radius=360, limit=900),
            "source_receipt": {
                "document_id": row.get("document_id"),
                "document_version_id": row.get("version_id"),
                "version_pk": row.get("version_pk"),
                "source_file": row.get("source_file"),
                "source_uri": row.get("source_uri"),
                "version_source_sha256": row.get("source_sha256"),
                "page_start": row.get("page_start"),
                "page_end": row.get("page_end"),
                "section_path": row.get("section_path"),
                "section_type": row.get("section_type"),
                "chunk_id": row.get("chunk_id"),
                "issuer_ticker_observed": row.get("ticker"),
                "period_end": row.get("period_end"),
                "consolidated": row.get("consolidated"),
                "issuer_heading_observed": _header_issuer(text),
                "quote": _context(text, matches[0].start(), radius=360, limit=900),
            },
        }
    return None


def _document_identity(cursor: Any, document_id: str) -> dict[str, Any] | None:
    """Read the earliest accepted page to bind issuer role for table chunks."""
    if not document_id:
        return None
    rows = _rows(
        cursor,
        """
        SELECT d.id::text AS document_id, d.ticker, d.period_end,
               d.consolidated, v.version_id, v.source_file, v.source_uri,
               c.page_start, c.page_end, c.section_path, c.section_type,
               c.chunk_id, c.content
        FROM ai_knowledge_chunks c
        JOIN ai_knowledge_document_versions v ON v.id = c.version_id
        JOIN ai_knowledge_documents d ON d.id = v.document_id
        WHERE d.id = %s::uuid
          AND v.lifecycle = 'published'
          AND v.is_active
          AND v.retrieval_acceptance = 'accepted'
          AND v.answer_acceptance = 'accepted'
          AND c.searchable
        ORDER BY c.ordinal
        LIMIT 4
        """,
        (document_id,),
    )
    for row in rows:
        text = str(row.get("content") or "")
        heading = _header_issuer(text)
        if not heading:
            continue
        heading_folded = heading.casefold()
        if "ngân hàng" in heading_folded:
            role = "consolidated_bank_report" if row.get("consolidated") else "bank_or_financial_institution_report"
        else:
            role = "consolidated_company_or_group_report" if row.get("consolidated") else "company_or_group_report"
        return {
            "source_role_observed": role,
            "source_is_bank_report": role in {"bank_or_financial_institution_report", "consolidated_bank_report"},
            "issuer_heading_observed": heading,
            "source_receipt": {
                "document_id": row.get("document_id"),
                "document_version_id": row.get("version_id"),
                "source_file": row.get("source_file"),
                "source_uri": row.get("source_uri"),
                "page_start": row.get("page_start"),
                "page_end": row.get("page_end"),
                "section_path": row.get("section_path"),
                "section_type": row.get("section_type"),
                "chunk_id": row.get("chunk_id"),
                "issuer_ticker_observed": row.get("ticker"),
                "period_end": row.get("period_end"),
                "consolidated": row.get("consolidated"),
                "issuer_heading_observed": heading,
                "quote": _context(text, 0, radius=0, limit=900),
            },
        }
    return None


def _attach_document_identity(cursor: Any, args: argparse.Namespace, groups: list[dict[str, Any]]) -> None:
    """Correct table-chunk role inference from a bounded document preamble."""
    document_ids: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for candidate in group.get("candidates", []):
            document_id = str(candidate.get("source_receipt", {}).get("document_id") or "")
            if document_id and document_id not in seen:
                seen.add(document_id)
                document_ids.append(document_id)
                if len(document_ids) >= args.max_identity_docs:
                    break
        if len(document_ids) >= args.max_identity_docs:
            break
    identities: dict[str, dict[str, Any]] = {}
    for document_id in document_ids:
        identity = _document_identity(cursor, document_id)
        if identity:
            identities[document_id] = identity
    for group in groups:
        for candidate in group.get("candidates", []):
            receipt = candidate.get("source_receipt", {})
            identity = identities.get(str(receipt.get("document_id") or ""))
            if not identity:
                continue
            candidate["document_identity"] = identity
            candidate["source_role_observed"] = identity["source_role_observed"]
            candidate["source_is_bank_report"] = identity["source_is_bank_report"]
            receipt["issuer_heading_observed"] = identity["issuer_heading_observed"]


def _attach_industry_context(cursor: Any, args: argparse.Namespace, groups: list[dict[str, Any]]) -> None:
    candidates: list[dict[str, Any]] = []
    seen_documents: set[str] = set()
    for group in groups:
        for candidate in group.get("candidates", []):
            if candidate.get("observation") != "possible_borrower_side_named_loan":
                continue
            if candidate.get("industry", {}).get("industry_supported"):
                continue
            document_id = str(candidate.get("source_receipt", {}).get("document_id") or "")
            if not document_id or document_id in seen_documents:
                continue
            seen_documents.add(document_id)
            candidates.append(candidate)
            if len(candidates) >= args.max_industry_context_docs:
                break
        if len(candidates) >= args.max_industry_context_docs:
            break
    contexts: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        document_id = str(candidate["source_receipt"]["document_id"])
        context = _same_document_industry_context(cursor, args, document_id)
        if context:
            contexts[document_id] = context
    for group in groups:
        for candidate in group.get("candidates", []):
            document_id = str(candidate.get("source_receipt", {}).get("document_id") or "")
            context = contexts.get(document_id)
            if context:
                candidate["industry"] = context
                candidate["industry_context_receipt"] = context.get("source_receipt")


def _query_group(cursor: Any, args: argparse.Namespace, group: dict[str, Any]) -> dict[str, Any]:
    aliases = LENDER_ALIASES[group["lender"]]
    alias_sql, alias_params = _alias_predicate("c.search_vector", aliases)
    terms = tuple(str(term) for term in group["anchors"])
    terms_sql, term_params = _terms_predicate("c.search_vector", terms)
    where = """
        d.corpus_id = %s
        AND v.lifecycle = 'published'
        AND v.is_active
        AND v.retrieval_acceptance = 'accepted'
        AND v.answer_acceptance = 'accepted'
        AND c.searchable
        AND {alias_sql}
        AND {terms_sql}
    """.format(alias_sql=alias_sql, terms_sql=terms_sql)
    source_ticker = str(getattr(args, "source_ticker", "") or "").strip().upper()
    if source_ticker:
        where += " AND d.ticker = %s"
    from_sql = """
        FROM ai_knowledge_chunks c
        JOIN ai_knowledge_document_versions v ON v.id = c.version_id
        JOIN ai_knowledge_documents d ON d.id = v.document_id
        WHERE {where}
    """.format(where=where)
    params = [args.corpus_id, *alias_params, *term_params]
    if source_ticker:
        params.append(source_ticker)
    try:
        # Do not run an unbounded count over every accepted chunk: a broad
        # short-alias scan can spend the entire timeout just counting.  The
        # extra row gives an honest truncation marker without turning a sample
        # into a completeness claim.
        rows = _rows(
            cursor,
            """
            SELECT d.id::text AS document_id, d.ticker, d.period_end,
                   d.report_type, d.consolidated, v.version_id, v.source_sha256,
                   v.id::text AS version_pk,
                   v.source_file, v.source_uri, v.lifecycle, v.is_active,
                   v.mechanical_acceptance, v.retrieval_acceptance,
                   v.answer_acceptance, v.published_at, c.chunk_id, c.ordinal,
                   c.page_start, c.page_end, c.section_path, c.section_type,
                   c.searchable, c.metadata, c.content
            """ + from_sql + """
            ORDER BY d.period_end DESC, d.ticker, c.page_start NULLS LAST, c.ordinal
            LIMIT %s
            """,
            tuple([*params, args.max_rows + 1]),
        )
    except Exception as exc:  # Keep one failed bounded group visible.
        return {
            "id": group["id"],
            "kind": group["kind"],
            "lender": group["lender"],
            "label": group["label"],
            "anchors": list(terms),
            "candidate_count": None,
            "candidate_count_lower_bound": 0,
            "returned_count": 0,
            "truncated": False,
            "query_error": {"type": type(exc).__name__, "message": type(exc).__name__},
            "candidates": [],
        }
    truncated = len(rows) > args.max_rows
    rows = rows[: args.max_rows]
    candidates = []
    for row in rows:
        row = dict(row)
        classified = _classify(row, lender_key=group["lender"], kind=group["kind"])
        classified["source"] = {
            "ticker": row.get("ticker"),
            "period_end": row.get("period_end"),
            "report_type": row.get("report_type"),
            "consolidated": row.get("consolidated"),
            "source_file": row.get("source_file"),
            "source_uri": row.get("source_uri"),
            "page_start": row.get("page_start"),
            "page_end": row.get("page_end"),
            "section_path": row.get("section_path"),
            "section_type": row.get("section_type"),
            "chunk_id": row.get("chunk_id"),
            "version_pk": row.get("version_pk"),
        }
        candidates.append(classified)
    return {
        "id": group["id"],
        "kind": group["kind"],
        "lender": group["lender"],
        "label": group["label"],
        "anchors": list(terms),
        "candidate_count": None,
        "candidate_count_lower_bound": len(candidates) + (1 if truncated else 0),
        "returned_count": len(candidates),
        "truncated": truncated,
        "candidates": candidates,
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    connection = _connect(args)
    try:
        with connection.cursor() as cursor:
            docs = _rows(
                cursor,
                """
                SELECT count(DISTINCT d.id)::int AS accepted_active_document_count
                FROM ai_knowledge_documents d
                JOIN ai_knowledge_document_versions v ON v.document_id = d.id
                WHERE d.corpus_id = %s
                  AND v.lifecycle = 'published'
                  AND v.is_active
                  AND v.retrieval_acceptance = 'accepted'
                  AND v.answer_acceptance = 'accepted'
                """,
                (args.corpus_id,),
            )
            accepted_doc_count = int(docs[0]["accepted_active_document_count"]) if docs else 0
            groups = [_query_group(cursor, args, group) for group in SEARCH_GROUPS]
            _attach_document_identity(cursor, args, groups)
            _attach_industry_context(cursor, args, groups)
    finally:
        connection.close()

    positive_receipts: list[dict[str, Any]] = []
    negative_observations: list[dict[str, Any]] = []
    for group in groups:
        for candidate in group["candidates"]:
            observation = candidate.get("observation")
            if observation == "possible_borrower_side_named_loan" and candidate.get("industry", {}).get("industry_supported"):
                positive_receipts.append({
                    "lender": group["lender"],
                    "source": candidate["source_receipt"],
                    "industry": candidate["industry"],
                    "role_observation": {
                        "observation": observation,
                        "direction": "lender_to_borrower_source_text",
                        "source_role": candidate.get("source_role_observed"),
                        "consolidated_scope": candidate.get("consolidated_scope"),
                        "borrower_scope": (
                            "consolidated_group_reference"
                            if candidate.get("consolidated_scope")
                            else "reporting_entity_reference"
                        ),
                        "exact_legal_borrower_confirmed": False
                        if candidate.get("consolidated_scope")
                        else bool(candidate.get("local_subject_text_observed")),
                        "local_subject_text_observed": candidate.get("local_subject_text_observed"),
                    },
                    "quote": candidate.get("local_quote"),
                })
            if group["kind"] != "named_loan" or candidate.get("exclusion_signals"):
                negative_observations.append({
                    "group": group["id"],
                    "lender": group["lender"],
                    "observation": observation,
                    "exclusion_signals": candidate.get("exclusion_signals", []),
                    "source": candidate.get("source_receipt"),
                    "quote": candidate.get("local_quote"),
                })

    return _jsonable({
        "schema": "relation-scope-readonly-probe/v1",
        "read_only": True,
        "writes_performed": False,
        "corpus_id": args.corpus_id,
        "statement_timeout_seconds": 20,
        "accepted_active_document_count": accepted_doc_count,
        "max_rows_per_group": args.max_rows,
        "max_industry_context_docs": args.max_industry_context_docs,
        "max_identity_docs": args.max_identity_docs,
        "lender_alias_sets": {key: list(value) for key, value in LENDER_ALIASES.items()},
        "search_groups": [
            {"id": group["id"], "kind": group["kind"], "lender": group["lender"], "anchors": list(group["anchors"]), "label": group["label"]}
            for group in SEARCH_GROUPS
        ],
        "groups": groups,
        "positive_receipts": positive_receipts,
        "negative_observations": negative_observations,
        "interpretation": {
            "positive_receipt_is_source_observation_not_full_borrower_set": True,
            "consolidated_source_requires_subject_binding": True,
            "industry_support_requires_heading_or_preamble_context": True,
            "deposit_guarantee_settled_or_multi_bank_context_is_not_current_named_loan": True,
            "truncated_group_does_not_support_completeness_or_ranking": True,
            "empty_group_does_not_prove_source_absence": True,
        },
    })


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--corpus-id", default=DEFAULT_CORPUS)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default="15434")
    parser.add_argument("--database", default="tradingweb_knowledge_r2_evaluation_1103_20260829")
    parser.add_argument("--user", default="tradingweb_knowledge")
    parser.add_argument("--password", default="local-knowledge-only")
    parser.add_argument("--max-rows", type=int, default=DEFAULT_MAX_ROWS)
    parser.add_argument("--max-industry-context-docs", type=int, default=DEFAULT_MAX_INDUSTRY_CONTEXT_DOCS)
    parser.add_argument("--max-identity-docs", type=int, default=24)
    parser.add_argument(
        "--source-ticker",
        default="",
        help="Optional source-document ticker bound for a narrow follow-up probe; never an acceptance rule.",
    )
    args = parser.parse_args()
    args.max_rows = max(1, min(int(args.max_rows), 40))
    args.max_industry_context_docs = max(0, min(int(args.max_industry_context_docs), 20))
    args.max_identity_docs = max(0, min(int(args.max_identity_docs), 40))
    payload = run(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "corpus_id": args.corpus_id,
        "accepted_active_document_count": payload["accepted_active_document_count"],
        "positive_receipt_count": len(payload["positive_receipts"]),
        "negative_observation_count": len(payload["negative_observations"]),
        "groups": {
            group["id"]: {
                "candidate_count": group["candidate_count"],
                "returned_count": group["returned_count"],
                "truncated": group["truncated"],
                "query_error": group.get("query_error"),
            }
            for group in payload["groups"]
        },
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
