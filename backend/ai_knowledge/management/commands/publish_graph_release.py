from __future__ import annotations

import json
from datetime import date

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.graph_release import GraphReleaseError, build_graph_release
from ai_knowledge.db_router import knowledge_database_alias


class Command(BaseCommand):
    help = "Build a fail-closed immutable R3 release; --activate publishes it atomically."

    def add_arguments(self, parser):
        parser.add_argument("--release-id", required=True)
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--tenant-key", default="public")
        parser.add_argument("--ticker", action="append", required=True)
        parser.add_argument("--period", action="append", default=[])
        parser.add_argument("--graph-schema-version", default="v1")
        parser.add_argument("--extractor-version", default="graph-candidate-extractor/v1")
        parser.add_argument("--activate", action="store_true")

    def handle(self, *args, **options):
        try:
            periods = tuple(date.fromisoformat(value) for value in options["period"])
        except ValueError as exc:
            raise CommandError("--period must use YYYY-MM-DD") from exc
        try:
            build = build_graph_release(
                database_alias=knowledge_database_alias(),
                release_id=options["release_id"],
                tenant_key=options["tenant_key"],
                corpus_id=options["corpus_id"],
                tickers=options["ticker"],
                periods=periods,
                graph_schema_version=options["graph_schema_version"],
                extractor_version=options["extractor_version"],
                activate=options["activate"],
            )
        except GraphReleaseError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps({
            "manifest": build.manifest,
            "manifest_sha256": build.manifest_sha256,
            "activated": bool(options["activate"]),
        }, ensure_ascii=False, indent=2, sort_keys=True))
