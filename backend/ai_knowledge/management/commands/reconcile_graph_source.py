from __future__ import annotations

import json
from dataclasses import asdict

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.graph_reconciliation import reconcile_graph_source_version
from ai_knowledge.models import KnowledgeDocumentVersion


class Command(BaseCommand):
    help = "Reconcile derived R3 records after an R2 source is superseded, deleted or revoked."

    def add_arguments(self, parser):
        parser.add_argument("version_id")
        parser.add_argument("--actor", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        try:
            result = reconcile_graph_source_version(
                version_id=options["version_id"],
                actor_id=options["actor"],
                reason=options["reason"],
                apply=options["apply"],
            )
        except KnowledgeDocumentVersion.DoesNotExist as exc:
            raise CommandError("Unknown knowledge document version") from exc
        self.stdout.write(json.dumps(asdict(result), indent=2, sort_keys=True))
