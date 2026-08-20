from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.ingestion import MarkdownIngestionService, fixture_is_accepted
from ai_knowledge.infrastructure.filesystem import LocalFileSourceReader


class Command(BaseCommand):
    help = "Ingest one accepted R2 Markdown fixture into local staging persistence."

    def add_arguments(self, parser):
        parser.add_argument("--file", required=True, type=Path)
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--idempotency-key", required=True)
        parser.add_argument("--tenant-key", default="public")
        parser.add_argument("--fixture-registry", type=Path)
        parser.add_argument("--publish", action="store_true")

    def handle(self, *args, **options):
        source = Path(options["file"]).resolve()
        if not source.is_file():
            raise CommandError(f"source file does not exist: {source}")
        registry_value = options.get("fixture_registry")
        registry = Path(registry_value).resolve() if registry_value else None
        retrieval_accepted = bool(registry and registry.is_file() and fixture_is_accepted(registry, source.name))
        if options["publish"] and not retrieval_accepted:
            raise CommandError("publish requires an accepted and source-verified fixture registry entry")

        service = MarkdownIngestionService(LocalFileSourceReader())
        result = service.ingest(
            source,
            idempotency_key=options["idempotency_key"],
            corpus_id=options["corpus_id"],
            tenant_key=options["tenant_key"],
            retrieval_accepted=retrieval_accepted,
        )
        version = service.publish(result.version.version_id) if options["publish"] else result.version
        self.stdout.write(
            self.style.SUCCESS(
                f"job={result.job.id} version={version.version_id} created={result.created} "
                f"lifecycle={version.lifecycle} active={version.is_active} chunks={version.chunks.count()}"
            )
        )
