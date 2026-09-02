from __future__ import annotations

import json

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.ingestion import IngestionError, MarkdownIngestionService
from ai_knowledge.infrastructure.filesystem import LocalFileSourceReader
from ai_knowledge.models import KnowledgeDocumentVersion


class Command(BaseCommand):
    help = "Atomically publish one fully accepted staged knowledge version."

    def add_arguments(self, parser):
        parser.add_argument("--version-id", required=True)

    def handle(self, *args, **options):
        version_id = options["version_id"]
        try:
            version = MarkdownIngestionService(LocalFileSourceReader()).publish(version_id)
        except KnowledgeDocumentVersion.DoesNotExist as exc:
            raise CommandError(f"knowledge version not found: {version_id}") from exc
        except IngestionError as exc:
            raise CommandError(f"{exc.code}: {exc}") from exc

        # The local combined profile keeps R1 as a materialized, auditable
        # projection of published R2 cells.  Refresh only this logical
        # document after publication; other profiles remain unaffected.
        if getattr(settings, "AI_CHAT_LOCAL_STRUCTURED_R1", False) and getattr(
            settings,
            "AI_CHAT_AUTO_SYNC_LOCAL_R1",
            False,
        ):
            call_command(
                "rebuild_local_r1_projection",
                version_id=version.version_id,
                tenant_key=version.document.tenant_key,
                corpus_id=version.document.corpus_id,
                execute=True,
                replace=True,
                stdout=self.stdout,
            )

        payload = {
            "version_id": version.version_id,
            "lifecycle": version.lifecycle,
            "is_active": version.is_active,
            "retrieval_acceptance": version.retrieval_acceptance,
            "answer_acceptance": version.answer_acceptance,
            "searchable_chunk_count": version.chunks.filter(searchable=True).count(),
            "local_r1_projection_synced": bool(
                getattr(settings, "AI_CHAT_LOCAL_STRUCTURED_R1", False)
                and getattr(settings, "AI_CHAT_AUTO_SYNC_LOCAL_R1", False)
            ),
        }
        self.stdout.write(self.style.SUCCESS(json.dumps(payload, ensure_ascii=False)))
