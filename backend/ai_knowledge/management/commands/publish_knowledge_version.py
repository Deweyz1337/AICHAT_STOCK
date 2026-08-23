from __future__ import annotations

import json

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

        payload = {
            "version_id": version.version_id,
            "lifecycle": version.lifecycle,
            "is_active": version.is_active,
            "retrieval_acceptance": version.retrieval_acceptance,
            "answer_acceptance": version.answer_acceptance,
            "searchable_chunk_count": version.chunks.filter(searchable=True).count(),
        }
        self.stdout.write(self.style.SUCCESS(json.dumps(payload, ensure_ascii=False)))
