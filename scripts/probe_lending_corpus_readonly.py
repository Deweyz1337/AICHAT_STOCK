"""Read-only inventory for lending, lender, and collateral acceptance cases.

The probe deliberately queries only published, active, accepted knowledge rows.
It records source identities and stable locators so an empty route cannot be
misread as an empty corpus.  No migration, ingestion, index, or write query is
issued.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

try:  # The project venv carries psycopg 3; keep psycopg2 usable if present.
    import psycopg2
    from psycopg2.extras import RealDictCursor
    _PSYCOPG3 = False
except ModuleNotFoundError:  # pragma: no cover - depends on the local runtime
    import psycopg
    from psycopg.rows import dict_row
    _PSYCOPG3 = True


DEFAULT_CORPUS = "vn-financial-reports-r2-combined-wave2-20260813-v3"
TARGETS = ("TCB", "MBB", "NVL", "VCB", "HPG", "SSI")
# Each probe is deliberately scoped to one issuer and a small set of strong
# phrases.  The old global term query was capped before it reached some
# issuers, so its row count could not be used as evidence of absence.
TARGETED_PROBES = (
    {
        "id": "industry_tcb",
        "cases": ["Q501", "Q505"],
        "label": "TCB industry loan breakdown",
        "ticker": "TCB",
        "period_end": None,
        "alternatives": (("ngành", "cho vay"), ("ngành", "dư nợ"), ("ngành nghề", "dư nợ")),
    },
    {
        "id": "borrowers_mbb_real_estate",
        "cases": ["Q502", "Q506"],
        "label": "MBB real-estate borrower names",
        "ticker": "MBB",
        "period_end": "2025-12-31",
        "alternatives": (
            ("bất động sản", "khách hàng"),
            ("bất động sản", "doanh nghiệp"),
            ("bất động sản", "công ty"),
            ("bất động sản", "cho vay"),
            ("bất động sản", "khoản vay"),
            ("bất động sản", "dư nợ"),
            ("bất động sản", "ngân hàng"),
        ),
    },
    {
        "id": "lenders_nvl",
        "cases": ["Q503", "Q507"],
        "label": "NVL lender or loan balance evidence",
        "ticker": "NVL",
        "period_end": "2025-12-31",
        "alternatives": (("ngân hàng", "khoản vay"), ("ngân hàng", "dư nợ"), ("ngân hàng", "vay")),
    },
    {
        "id": "collateral_nvl",
        "cases": ["Q504", "Q508"],
        "label": "NVL collateral or project evidence",
        "ticker": "NVL",
        "period_end": "2025-12-31",
        "alternatives": (("thế chấp",), ("tài sản bảo đảm",), ("tài sản đảm bảo",), ("dự án", "bảo đảm"), ("cầm cố",)),
    },
    {
        "id": "industry_vcb",
        "cases": ["Q509"],
        "label": "VCB dated industry loan breakdown",
        "ticker": "VCB",
        "period_end": "2025-12-31",
        "alternatives": (("ngành", "cho vay"), ("ngành", "dư nợ"), ("ngành nghề", "dư nợ")),
    },
    {
        "id": "collateral_hpg",
        "cases": ["Q510"],
        "label": "HPG collateral or project evidence",
        "ticker": "HPG",
        "period_end": "2025-12-31",
        "alternatives": (("thế chấp",), ("tài sản bảo đảm",), ("tài sản đảm bảo",), ("dự án", "bảo đảm"), ("cầm cố",)),
    },
    {
        "id": "margin_ssi",
        "cases": ["Q512"],
        "label": "SSI margin loan carrying value control",
        "ticker": "SSI",
        "period_end": "2025-12-31",
        "alternatives": (("ký quỹ", "giá trị ghi sổ"), ("ký quỹ", "cho vay"), ("margin", "giá trị")),
    },
)


def _jsonable(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _connect(args: argparse.Namespace):
    if _PSYCOPG3:
        connection = psycopg.connect(
            host=args.host,
            port=args.port,
            dbname=args.database,
            user=args.user,
            password=args.password,
            row_factory=dict_row,
        )
    else:
        connection = psycopg2.connect(
            host=args.host,
            port=args.port,
            dbname=args.database,
            user=args.user,
            password=args.password,
            cursor_factory=RealDictCursor,
        )
    if _PSYCOPG3:
        connection.read_only = True
        connection.autocommit = True
    else:
        connection.set_session(readonly=True, autocommit=True)
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '20s'")
    return connection


def _rows(cursor, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cursor.execute(query, params)
    return [_jsonable(dict(row)) for row in cursor.fetchall()]


def _snippet(content: str, terms: tuple[str, ...], limit: int = 900) -> str:
    value = str(content or "")
    folded = value.casefold()
    offset = next((folded.find(term.casefold()) for term in terms if folded.find(term.casefold()) >= 0), 0)
    start = max(0, offset - 220)
    excerpt = value[start : start + limit]
    return excerpt + ("…" if start + limit < len(value) else "")


def _source_projection(row: dict[str, Any], *, terms: tuple[str, ...], excerpt_limit: int = 480) -> dict[str, Any]:
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    return {
        "ticker": row.get("ticker"),
        "period_end": row.get("period_end"),
        "report_type": row.get("report_type"),
        "consolidated": row.get("consolidated"),
        "document_id": row.get("document_id"),
        "document_version_id": row.get("version_id"),
        "version_source_sha256": row.get("source_sha256"),
        "source_file": row.get("source_file"),
        "source_uri": row.get("source_uri"),
        "lifecycle": row.get("lifecycle"),
        "is_active": row.get("is_active"),
        "mechanical_acceptance": row.get("mechanical_acceptance"),
        "retrieval_acceptance": row.get("retrieval_acceptance"),
        "answer_acceptance": row.get("answer_acceptance"),
        "published_at": row.get("published_at"),
        "chunk_id": row.get("chunk_id"),
        "ordinal": row.get("ordinal"),
        "page_start": row.get("page_start"),
        "page_end": row.get("page_end"),
        "section_path": row.get("section_path"),
        "section_type": row.get("section_type"),
        "searchable": row.get("searchable"),
        # Keep only stable table/source locator fields.  Raw chunk metadata can
        # contain serialized tables and made the earlier probe 61 MB.
        "table_id": metadata.get("table_id") or metadata.get("financial_note_table_id"),
        "table_family": metadata.get("table_family"),
        "table_title": metadata.get("table_title"),
        "source_line_start": metadata.get("source_line_start"),
        "source_line_end": metadata.get("source_line_end"),
        "content_excerpt": _snippet(str(row.get("content") or ""), terms, limit=excerpt_limit),
    }


def _where_for_probe(probe: dict[str, Any]) -> tuple[str, list[Any], tuple[str, ...]]:
    """Build a parameterized OR-of-AND phrase predicate for one issuer."""
    alternatives = tuple(tuple(str(term) for term in group) for group in probe["alternatives"])
    clauses: list[str] = []
    params: list[Any] = [probe["ticker"]]
    all_terms: list[str] = []
    for alternative in alternatives:
        clauses.append(" AND ".join("c.content ILIKE %s" for _ in alternative))
        params.extend(f"%{term}%" for term in alternative)
        all_terms.extend(alternative)
    where = "d.ticker = %s AND c.searchable AND (" + " OR ".join(f"({clause})" for clause in clauses) + ")"
    if probe.get("period_end"):
        where += " AND d.period_end = %s"
        params.append(probe["period_end"])
    return where, params, tuple(dict.fromkeys(all_terms))


def _active_index(cursor, corpus_id: str) -> list[dict[str, Any]]:
    try:
        return _rows(
            cursor,
            """
            SELECT index_id, tenant_key, corpus_id, manifest_sha256, model_id,
                   model_revision, dimension, distance_metric, status,
                   expected_chunk_count, embedded_chunk_count, created_at,
                   staged_at, activated_at
            FROM ai_knowledge_embedding_indexes
            WHERE corpus_id = %s AND tenant_key = 'public'
            ORDER BY created_at DESC
            LIMIT 5
            """,
            (corpus_id,),
        )
    except Exception as exc:  # Keep a source probe useful across old schemas.
        return [{"query_error": type(exc).__name__, "message": str(exc)[:240]}]


def run(args: argparse.Namespace) -> dict[str, Any]:
    connection = _connect(args)
    try:
        with connection.cursor() as cursor:
            docs = _rows(
                cursor,
                """
                SELECT d.id::text AS document_id, d.ticker, d.period_end, d.report_type,
                       d.consolidated, d.corpus_id, v.version_id, v.source_sha256,
                       v.source_file, v.source_uri, v.lifecycle, v.is_active,
                       v.mechanical_acceptance, v.retrieval_acceptance,
                       v.answer_acceptance, v.published_at
                FROM ai_knowledge_documents d
                JOIN ai_knowledge_document_versions v ON v.document_id = d.id
                WHERE d.corpus_id = %s AND d.ticker = ANY(%s)
                ORDER BY d.ticker, d.period_end, v.created_at
                """,
                (args.corpus_id, list(TARGETS)),
            )
            active_docs = [
                row for row in docs
                if row.get("is_active") and row.get("lifecycle") == "published"
                and row.get("retrieval_acceptance") == "accepted"
                and row.get("answer_acceptance") == "accepted"
            ]
            doc_ids = [row["document_id"] for row in active_docs]
            if doc_ids:
                chunk_counts = _rows(
                    cursor,
                    """
                    SELECT d.ticker, d.period_end, v.version_id,
                           c.section_type, c.searchable, count(*)::int AS chunk_count
                    FROM ai_knowledge_chunks c
                    JOIN ai_knowledge_document_versions v ON v.id = c.version_id
                    JOIN ai_knowledge_documents d ON d.id = v.document_id
                    WHERE d.id = ANY(%s::uuid[])
                    GROUP BY d.ticker, d.period_end, v.version_id,
                             c.section_type, c.searchable
                    ORDER BY d.ticker, d.period_end, c.section_type, c.searchable
                    """,
                    (doc_ids,),
                )
            else:
                chunk_counts = []

            targeted_probes: list[dict[str, Any]] = []
            if doc_ids:
                for probe in TARGETED_PROBES:
                    where, params, terms = _where_for_probe(probe)
                    count_rows = _rows(
                        cursor,
                        f"""
                        SELECT count(*)::int AS candidate_count
                        FROM ai_knowledge_chunks c
                        JOIN ai_knowledge_document_versions v ON v.id = c.version_id
                        JOIN ai_knowledge_documents d ON d.id = v.document_id
                        WHERE d.id = ANY(%s::uuid[]) AND {where}
                        """,
                        tuple([doc_ids, *params]),
                    )
                    candidate_count = int(count_rows[0]["candidate_count"]) if count_rows else 0
                    period_rows = _rows(
                        cursor,
                        f"""
                        SELECT d.period_end, count(*)::int AS candidate_count
                        FROM ai_knowledge_chunks c
                        JOIN ai_knowledge_document_versions v ON v.id = c.version_id
                        JOIN ai_knowledge_documents d ON d.id = v.document_id
                        WHERE d.id = ANY(%s::uuid[]) AND {where}
                        GROUP BY d.period_end
                        ORDER BY d.period_end DESC
                        """,
                        tuple([doc_ids, *params]),
                    )
                    rows = _rows(
                        cursor,
                        f"""
                        SELECT d.id::text AS document_id, d.ticker, d.period_end,
                               d.report_type, d.consolidated, v.version_id,
                               v.source_sha256, v.source_file, v.source_uri, v.lifecycle,
                               v.is_active, v.mechanical_acceptance, v.retrieval_acceptance,
                               v.answer_acceptance, v.published_at, c.chunk_id, c.ordinal,
                               c.page_start, c.page_end, c.section_path, c.section_type,
                               c.searchable, c.metadata, c.content
                        FROM ai_knowledge_chunks c
                        JOIN ai_knowledge_document_versions v ON v.id = c.version_id
                        JOIN ai_knowledge_documents d ON d.id = v.document_id
                        WHERE d.id = ANY(%s::uuid[]) AND {where}
                        ORDER BY (
                            {" + ".join("CASE WHEN c.content ILIKE %s THEN 1 ELSE 0 END" for _ in terms)}
                        ) DESC,
                        (c.section_type = 'financial_note_table') DESC,
                        d.period_end DESC, c.page_start, c.ordinal
                        LIMIT 8
                        """,
                        tuple([doc_ids, *params, *(f"%{term}%" for term in terms)]),
                    )
                    targeted_probes.append({
                        "id": probe["id"],
                        "cases": probe["cases"],
                        "label": probe["label"],
                        "ticker": probe["ticker"],
                        "period_filter": probe.get("period_end"),
                        "phrase_alternatives": [list(group) for group in probe["alternatives"]],
                        "candidate_count": candidate_count,
                        "candidate_count_by_period": period_rows,
                        "returned_count": len(rows),
                        "truncated": candidate_count > len(rows),
                        "candidates": [_source_projection(row, terms=terms) for row in rows],
                    })

                # A grouped inventory gives useful context without serializing
                # every financial-note table or its raw metadata.
                table_metadata_summary = _rows(
                    cursor,
                    """
                    SELECT d.ticker, d.period_end,
                           c.metadata->>'table_family' AS table_family,
                           c.section_type, count(*)::int AS chunk_count
                    FROM ai_knowledge_chunks c
                    JOIN ai_knowledge_document_versions v ON v.id = c.version_id
                    JOIN ai_knowledge_documents d ON d.id = v.document_id
                    WHERE d.id = ANY(%s::uuid[])
                      AND c.searchable AND c.section_type = 'financial_note_table'
                    GROUP BY d.ticker, d.period_end, c.metadata->>'table_family', c.section_type
                    ORDER BY d.ticker, d.period_end, chunk_count DESC
                    """,
                    (doc_ids,),
                )
            else:
                table_metadata_summary = []
            index_rows = _active_index(cursor, args.corpus_id) if doc_ids else []
    finally:
        connection.close()

    return {
        "schema": "lending-corpus-readonly-probe/v1",
        "read_only": True,
        "writes_performed": False,
        "corpus_id": args.corpus_id,
        "database": {"host": args.host, "port": args.port, "database": args.database, "user": args.user},
        "targets": list(TARGETS),
        "probe_scope": "issuer-and-period scoped phrase alternatives; each candidate list is capped at 8",
        "document_versions": docs,
        "accepted_active_document_count": len(active_docs),
        "chunk_counts": chunk_counts,
        "targeted_probes": targeted_probes,
        "financial_note_table_summary": table_metadata_summary,
        "embedding_indexes": index_rows,
        "interpretation": {
            "empty_targeted_probe_does_not_prove_source_absence": True,
            "truncated_candidate_lists_require_review_of_the_full_source": True,
            "candidate_is_source_locator_only": True,
            "source_supported_answer_requires_runtime_claim_and_evidence_review": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--corpus-id", default=os.getenv("AI_KNOWLEDGE_CORPUS_ID", DEFAULT_CORPUS))
    parser.add_argument("--host", default=os.getenv("KNOWLEDGE_POSTGRES_HOST", "127.0.0.1"))
    parser.add_argument("--port", default=os.getenv("KNOWLEDGE_POSTGRES_PORT", "15434"))
    parser.add_argument("--database", default=os.getenv("KNOWLEDGE_POSTGRES_DB", "tradingweb_knowledge_r2_evaluation_1103_20260829"))
    parser.add_argument("--user", default=os.getenv("KNOWLEDGE_POSTGRES_USER", "tradingweb_knowledge"))
    parser.add_argument("--password", default=os.getenv("KNOWLEDGE_POSTGRES_PASSWORD", "local-knowledge-only"))
    args = parser.parse_args()
    payload = run(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "corpus_id": args.corpus_id,
        "accepted_active_document_count": payload["accepted_active_document_count"],
        "targeted_probe_counts": {
            key["id"]: {"candidate_count": key["candidate_count"], "returned_count": key["returned_count"], "truncated": key["truncated"]}
            for key in payload["targeted_probes"]
        },
        "financial_note_table_summary_count": len(payload["financial_note_table_summary"]),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
