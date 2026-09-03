from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

from ai_knowledge.db_router import knowledge_database_alias


class Command(BaseCommand):
    help = "Create a read-only R1/R2 snapshot and graph-readiness audit."

    def add_arguments(self, parser):
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--output", type=Path)
        parser.add_argument("--strict", action="store_true")

    def handle(self, *args, **options):
        alias = knowledge_database_alias()
        corpus_id = options["corpus_id"]
        payload = self._audit(alias=alias, corpus_id=corpus_id)
        rendered = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if options["output"]:
            target = options["output"].resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(rendered, encoding="utf-8")
            self.stdout.write(str(target))
        else:
            self.stdout.write(rendered.rstrip())
        if options["strict"] and payload["summary"]["hard_failure_count"]:
            raise CommandError("R3 foundation snapshot contains hard integrity failures")

    @staticmethod
    def _fetch_all(cursor, sql: str, params=()):
        cursor.execute(sql, params)
        return cursor.fetchall()

    @staticmethod
    def _metadata(value) -> dict:
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        return {}

    def _audit(self, *, alias: str, corpus_id: str) -> dict:
        connection = connections[alias]
        with transaction.atomic(using=alias), connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            counts = dict(
                self._fetch_all(
                    cursor,
                    """
                    SELECT 'documents', count(*) FROM ai_knowledge_documents WHERE corpus_id=%s
                    UNION ALL
                    SELECT 'versions', count(*)
                    FROM ai_knowledge_document_versions v
                    JOIN ai_knowledge_documents d ON d.id=v.document_id
                    WHERE d.corpus_id=%s
                    UNION ALL
                    SELECT 'active_versions', count(*)
                    FROM ai_knowledge_document_versions v
                    JOIN ai_knowledge_documents d ON d.id=v.document_id
                    WHERE d.corpus_id=%s AND v.is_active
                    UNION ALL
                    SELECT 'published_versions', count(*)
                    FROM ai_knowledge_document_versions v
                    JOIN ai_knowledge_documents d ON d.id=v.document_id
                    WHERE d.corpus_id=%s AND v.lifecycle='published'
                    UNION ALL
                    SELECT 'answer_accepted_versions', count(*)
                    FROM ai_knowledge_document_versions v
                    JOIN ai_knowledge_documents d ON d.id=v.document_id
                    WHERE d.corpus_id=%s AND v.answer_acceptance='accepted'
                    UNION ALL
                    SELECT 'chunks', count(*)
                    FROM ai_knowledge_chunks c
                    JOIN ai_knowledge_document_versions v ON v.id=c.version_id
                    JOIN ai_knowledge_documents d ON d.id=v.document_id
                    WHERE d.corpus_id=%s
                    UNION ALL
                    SELECT 'searchable_chunks', count(*)
                    FROM ai_knowledge_chunks c
                    JOIN ai_knowledge_document_versions v ON v.id=c.version_id
                    JOIN ai_knowledge_documents d ON d.id=v.document_id
                    WHERE d.corpus_id=%s AND c.searchable
                    UNION ALL
                    SELECT 'embeddings', count(*)
                    FROM ai_knowledge_chunk_embeddings e
                    JOIN ai_knowledge_embedding_indexes i ON i.id=e.index_id
                    WHERE i.corpus_id=%s
                    """,
                    (corpus_id,) * 8,
                )
            )
            indexes = [
                {
                    "index_id": row[0],
                    "status": row[1],
                    "model_id": row[2],
                    "model_revision": row[3],
                    "dimension": row[4],
                    "expected_chunk_count": row[5],
                    "embedded_chunk_count": row[6],
                }
                for row in self._fetch_all(
                    cursor,
                    """
                    SELECT index_id,status,model_id,model_revision,dimension,
                           expected_chunk_count,embedded_chunk_count
                    FROM ai_knowledge_embedding_indexes
                    WHERE corpus_id=%s ORDER BY created_at
                    """,
                    (corpus_id,),
                )
            ]
            documents = self._fetch_all(
                cursor,
                """
                SELECT d.ticker,d.period_end,v.version_id,v.source_metadata,
                       v.published_at,v.source_uri,v.lifecycle,v.answer_acceptance,v.is_active
                FROM ai_knowledge_documents d
                JOIN ai_knowledge_document_versions v ON v.document_id=d.id
                WHERE d.corpus_id=%s ORDER BY d.ticker,d.period_end
                """,
                (corpus_id,),
            )
            tax_codes: dict[str, set[str]] = defaultdict(set)
            for ticker, _, _, metadata, *_ in documents:
                metadata = self._metadata(metadata)
                tax_code = str(metadata.get("tax_code") or "").strip()
                if tax_code:
                    tax_codes[ticker].add(tax_code)
            identity_rows = []
            warning_counts: dict[str, int] = defaultdict(int)
            blocked_tickers: set[str] = set()
            for ticker, period_end, version_id, metadata, *_ in documents:
                metadata = self._metadata(metadata)
                warnings = []
                tax_code = str(metadata.get("tax_code") or "").strip()
                if not tax_code:
                    warnings.append("missing_tax_code")
                elif tax_code == "0123456789":
                    warnings.append("placeholder_tax_code")
                if len(tax_codes[ticker]) > 1:
                    warnings.append("inconsistent_tax_code")
                if not str(metadata.get("company_name") or "").strip():
                    warnings.append("missing_company_name")
                for warning in warnings:
                    warning_counts[warning] += 1
                if warnings:
                    blocked_tickers.add(ticker)
                    identity_rows.append(
                        {
                            "ticker": ticker,
                            "period_end": period_end.isoformat(),
                            "version_id": version_id,
                            "warnings": sorted(warnings),
                        }
                    )
            integrity = dict(
                self._fetch_all(
                    cursor,
                    """
                    SELECT 'orphan_chunks',count(*)
                    FROM ai_knowledge_chunks c
                    LEFT JOIN ai_knowledge_document_versions v ON v.id=c.version_id
                    WHERE v.id IS NULL
                    UNION ALL
                    SELECT 'orphan_embeddings',count(*)
                    FROM ai_knowledge_chunk_embeddings e
                    LEFT JOIN ai_knowledge_chunks c ON c.chunk_id=e.chunk_id
                    WHERE c.chunk_id IS NULL
                    UNION ALL
                    SELECT 'embedding_hash_mismatch',count(*)
                    FROM ai_knowledge_chunk_embeddings e
                    JOIN ai_knowledge_chunks c ON c.chunk_id=e.chunk_id
                    WHERE e.content_sha256<>c.content_sha256
                    UNION ALL
                    SELECT 'published_not_active',count(*)
                    FROM ai_knowledge_document_versions v
                    JOIN ai_knowledge_documents d ON d.id=v.document_id
                    WHERE d.corpus_id=%s AND v.lifecycle='published' AND NOT v.is_active
                    UNION ALL
                    SELECT 'active_not_answer_accepted',count(*)
                    FROM ai_knowledge_document_versions v
                    JOIN ai_knowledge_documents d ON d.id=v.document_id
                    WHERE d.corpus_id=%s AND v.is_active AND v.answer_acceptance<>'accepted'
                    UNION ALL
                    SELECT 'active_without_searchable_chunk',count(*)
                    FROM ai_knowledge_document_versions v
                    JOIN ai_knowledge_documents d ON d.id=v.document_id
                    WHERE d.corpus_id=%s AND v.is_active AND NOT EXISTS (
                        SELECT 1 FROM ai_knowledge_chunks c WHERE c.version_id=v.id AND c.searchable
                    )
                    """,
                    (corpus_id, corpus_id, corpus_id),
                )
            )
            cursor.execute("SELECT to_regclass('ai_chat_local_structured_financial_facts')")
            has_r1_projection = cursor.fetchone()[0] is not None
            r1_projection = {"available": has_r1_projection, "fact_count": 0, "ticker_count": 0, "metric_count": 0}
            if has_r1_projection:
                cursor.execute(
                    """
                    SELECT count(*),count(DISTINCT ticker),count(DISTINCT metric_key),
                           count(*) FILTER (WHERE NOT EXISTS (
                               SELECT 1 FROM ai_knowledge_document_versions v
                               WHERE v.version_id=ai_chat_local_structured_financial_facts.document_version_id
                           ))
                    FROM ai_chat_local_structured_financial_facts WHERE corpus_id=%s
                    """,
                    (corpus_id,),
                )
                fact_count, ticker_count, metric_count, orphan_count = cursor.fetchone()
                r1_projection.update(
                    fact_count=fact_count,
                    ticker_count=ticker_count,
                    metric_count=metric_count,
                    orphan_version_reference_count=orphan_count,
                )
                integrity["r1_orphan_version_reference"] = orphan_count

        official_publication_count = sum(
            bool(
                self._metadata(row[3]).get("official_published_at")
                or self._metadata(row[3]).get("known_as_of")
            )
            for row in documents
        )
        ingestion_publication_count = sum(row[4] is not None for row in documents)
        source_schemes: dict[str, int] = defaultdict(int)
        for row in documents:
            source_schemes[str(row[5]).partition(":")[0] or "missing"] += 1
        hard_failure_count = sum(int(value) for value in integrity.values())
        graph_blocked_document_count = len(identity_rows)
        graph_eligible_document_count = len(documents) - graph_blocked_document_count
        fingerprint_input = {
            "corpus_id": corpus_id,
            "counts": counts,
            "indexes": indexes,
            "integrity": integrity,
            "identity_warning_counts": dict(sorted(warning_counts.items())),
            "r1_projection": r1_projection,
        }
        fingerprint = hashlib.sha256(
            json.dumps(fingerprint_input, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()
        return {
            "schema": "ai-knowledge-r3-foundation-audit/v1",
            "corpus_id": corpus_id,
            "snapshot_fingerprint": f"sha256:{fingerprint}",
            "summary": {
                "hard_failure_count": hard_failure_count,
                "graph_blocked_document_count": graph_blocked_document_count,
                "graph_eligible_document_count": graph_eligible_document_count,
                "graph_blocked_ticker_count": len(blocked_tickers),
                "r3_chat_serving_enabled": False,
            },
            "counts": counts,
            "embedding_indexes": indexes,
            "integrity": integrity,
            "identity": {
                "warning_counts": dict(sorted(warning_counts.items())),
                "inconsistent_tax_code_tickers": sorted(
                    ticker for ticker, values in tax_codes.items() if len(values) > 1
                ),
                "blocked_documents": identity_rows,
            },
            "temporal": {
                "ingestion_published_at_count": ingestion_publication_count,
                "official_publication_or_known_as_of_count": official_publication_count,
                "historical_known_as_of_answer_eligible": False,
                "reason": "typed_official_publication_timestamp_unavailable",
            },
            "sources": {
                "uri_scheme_counts": dict(sorted(source_schemes.items())),
                "rights_registry_scope": "separate_contract_not_full_corpus",
                "graph_publication_allowed": False,
            },
            "r1_projection": r1_projection,
        }
