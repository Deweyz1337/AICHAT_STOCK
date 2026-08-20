from __future__ import annotations

import json
import sys
from datetime import date

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository


class Command(BaseCommand):
    help = "Run ACL-first lexical retrieval against published R2 staging chunks."

    def add_arguments(self, parser):
        parser.add_argument("--query", required=True)
        parser.add_argument("--tenant-key", default="public")
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--ticker")
        parser.add_argument("--period-end")
        parser.add_argument("--report-type")
        parser.add_argument("--consolidated", choices=["true", "false"])
        parser.add_argument("--answer-eligible", action="store_true")
        parser.add_argument("--limit", type=int, default=10)

    def handle(self, *args, **options):
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        try:
            period_end = date.fromisoformat(options["period_end"]) if options.get("period_end") else None
        except ValueError as exc:
            raise CommandError("--period-end must use YYYY-MM-DD") from exc
        consolidated_value = options.get("consolidated")
        filters = RetrievalFilter(
            tenant_key=options["tenant_key"],
            corpus_id=options["corpus_id"],
            ticker=options.get("ticker"),
            period_end=period_end,
            report_type=options.get("report_type"),
            consolidated=(consolidated_value == "true" if consolidated_value is not None else None),
            answer_eligible_only=options["answer_eligible"],
        )
        rows = DjangoKnowledgeSearchRepository().search_text(options["query"], filters, limit=options["limit"])
        payload = [
            {
                "chunk_id": row.chunk_id,
                "document_version_id": row.document_version_id,
                "ticker": row.ticker,
                "period_end": row.period_end,
                "page_start": row.page_start,
                "page_end": row.page_end,
                "section_path": row.section_path,
                "section_type": row.section_type,
                "rank": row.rank,
                "source_file": row.source_file,
                "content_preview": row.content[:240],
            }
            for row in rows
        ]
        self.stdout.write(json.dumps({"count": len(payload), "results": payload}, ensure_ascii=False, indent=2))
