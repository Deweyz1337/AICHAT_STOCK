from __future__ import annotations

import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


_SAFE_DATABASE_MARKERS = ("evaluation", "simulation", "candidate", "handoff", "local", "eval")
_UNSAFE_DATABASE_MARKERS = ("production", "prod", "official")


def is_safe_evaluation_database(database_name: str) -> bool:
    folded = str(database_name or "").casefold()
    return (
        bool(folded)
        and not any(marker in folded for marker in _UNSAFE_DATABASE_MARKERS)
        and any(marker in folded for marker in _SAFE_DATABASE_MARKERS)
    )


class Command(BaseCommand):
    help = "Materialize missing PostgreSQL full-text vectors in an isolated development knowledge database."

    def add_arguments(self, parser):
        parser.add_argument("--execute", action="store_true")
        parser.add_argument("--batch-size", type=int, default=5000)
        parser.add_argument("--ticker", default="")

    def handle(self, *args, **options):
        database_name = str(settings.DATABASES["default"]["NAME"])
        if not settings.DEBUG or not is_safe_evaluation_database(database_name):
            raise CommandError(
                f"Refusing search-vector backfill outside an isolated DEBUG database: {database_name}"
            )
        if connection.vendor != "postgresql":
            raise CommandError("Search-vector backfill requires PostgreSQL")

        batch_size = int(options["batch_size"])
        if batch_size < 100 or batch_size > 50_000:
            raise CommandError("batch-size must be between 100 and 50000")
        ticker = str(options["ticker"] or "").strip().upper()
        if ticker and (not ticker.isalnum() or len(ticker) > 16):
            raise CommandError(f"Invalid ticker: {ticker}")

        params: list[object] = []
        ticker_clause = ""
        if ticker:
            ticker_clause = "AND document.ticker = %s"
            params.append(ticker)

        count_sql = f"""
            SELECT count(*)
            FROM ai_knowledge_chunks chunk
            JOIN ai_knowledge_document_versions version ON version.id = chunk.version_id
            JOIN ai_knowledge_documents document ON document.id = version.document_id
            WHERE chunk.search_vector IS NULL
              {ticker_clause}
        """
        with connection.cursor() as cursor:
            cursor.execute(count_sql, params)
            missing_before = int(cursor.fetchone()[0])

        report = {
            "schema": "ai-knowledge-search-vector-backfill/v1",
            "database": database_name,
            "development_only": True,
            "ticker": ticker or None,
            "batch_size": batch_size,
            "execute_requested": bool(options["execute"]),
            "missing_before": missing_before,
            "updated": 0,
        }
        if not options["execute"]:
            report["status"] = "preflight_passed_execute_required"
            self.stdout.write(json.dumps(report, ensure_ascii=False))
            return

        update_sql = f"""
            WITH target AS (
                SELECT chunk.chunk_id
                FROM ai_knowledge_chunks chunk
                JOIN ai_knowledge_document_versions version ON version.id = chunk.version_id
                JOIN ai_knowledge_documents document ON document.id = version.document_id
                WHERE chunk.search_vector IS NULL
                  {ticker_clause}
                ORDER BY chunk.chunk_id
                LIMIT %s
                FOR UPDATE OF chunk SKIP LOCKED
            )
            UPDATE ai_knowledge_chunks chunk
            SET search_vector = to_tsvector('simple', COALESCE(chunk.content, ''))
            FROM target
            WHERE chunk.chunk_id = target.chunk_id
        """
        update_params = [*params, batch_size]
        while True:
            with connection.cursor() as cursor:
                cursor.execute(update_sql, update_params)
                updated = int(cursor.rowcount)
            report["updated"] += updated
            if updated == 0:
                break
            self.stdout.write(f"search_vector_backfill_progress updated={report['updated']}")

        with connection.cursor() as cursor:
            cursor.execute("ANALYZE ai_knowledge_chunks")
            cursor.execute(count_sql, params)
            missing_after = int(cursor.fetchone()[0])
        report["missing_after"] = missing_after
        if missing_after:
            raise CommandError(f"Search-vector backfill incomplete: {missing_after} rows remain")
        report["status"] = "completed"
        self.stdout.write(self.style.SUCCESS(json.dumps(report, ensure_ascii=False)))
