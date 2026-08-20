from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.ingestion import (
    PAGE_TABLE_CHUNKER_VERSION,
    MarkdownIngestionService,
)
from ai_knowledge.infrastructure.filesystem import LocalFileSourceReader


class Command(BaseCommand):
    help = "Stage an explicit benchmark panel into an isolated evaluation database."

    def add_arguments(self, parser):
        parser.add_argument("--corpus-root", required=True, type=Path)
        parser.add_argument("--benchmark", required=True, type=Path)
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--report", required=True, type=Path)
        parser.add_argument("--tenant-key", default="public")

    def handle(self, *args, **options):
        database_name = str(settings.DATABASES["default"]["NAME"])
        if not any(marker in database_name.casefold() for marker in ("eval", "evaluation", "simulation")):
            raise CommandError(
                "shadow panel may only be staged into a database whose name contains eval/evaluation/simulation"
            )
        benchmark = json.loads(options["benchmark"].read_text(encoding="utf-8"))
        panel = benchmark.get("panel")
        if not isinstance(panel, list) or not panel:
            raise CommandError("benchmark does not contain a non-empty panel")
        service = MarkdownIngestionService(LocalFileSourceReader())
        results = []
        for entry in panel:
            filename = entry["filename"]
            source = (options["corpus_root"] / filename).resolve()
            if not source.is_file():
                raise CommandError(f"missing panel source: {source}")
            result = service.ingest(
                source,
                idempotency_key=f"page-table-v2:{entry['source_sha256']}",
                corpus_id=options["corpus_id"],
                tenant_key=options["tenant_key"],
                retrieval_accepted=False,
                chunker_version=PAGE_TABLE_CHUNKER_VERSION,
            )
            results.append(
                {
                    "filename": filename,
                    "version_id": result.version.version_id,
                    "created": result.created,
                    "chunk_count": result.version.chunks.count(),
                    "table_chunk_count": result.version.chunks.filter(
                        section_type="financial_note_table"
                    ).count(),
                    "lifecycle": result.version.lifecycle,
                    "retrieval_acceptance": result.version.retrieval_acceptance,
                    "answer_acceptance": result.version.answer_acceptance,
                    "is_active": result.version.is_active,
                }
            )
        report = {
            "schema": "ai-knowledge-shadow-panel-stage/v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "database": database_name,
            "corpus_id": options["corpus_id"],
            "chunker_version": PAGE_TABLE_CHUNKER_VERSION,
            "status": "staged_not_published",
            "promotion_eligible": False,
            "documents": results,
            "totals": {
                "documents": len(results),
                "chunks": sum(row["chunk_count"] for row in results),
                "table_chunks": sum(row["table_chunk_count"] for row in results),
            },
        }
        report_path = options["report"].resolve()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"staged={len(results)} chunks={report['totals']['chunks']} report={report_path}"
            )
        )
