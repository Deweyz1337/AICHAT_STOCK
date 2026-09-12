from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.graph_release import GraphReleaseError, build_graph_release
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import GraphReviewStatus, KnowledgeRelationCandidate


class Command(BaseCommand):
    help = "Build a fail-closed immutable R3 release; --activate publishes it atomically."

    def add_arguments(self, parser):
        parser.add_argument("--release-id", required=True)
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--tenant-key", default="public")
        selection = parser.add_mutually_exclusive_group(required=True)
        selection.add_argument("--ticker", action="append")
        selection.add_argument("--manifest", type=Path)
        selection.add_argument("--all-eligible", action="store_true")
        parser.add_argument("--period", action="append", default=[])
        parser.add_argument("--graph-schema-version", default="v1")
        parser.add_argument("--extractor-version", default="graph-candidate-extractor/v1")
        parser.add_argument("--activate", action="store_true")
        parser.add_argument(
            "--replace-active",
            action="store_true",
            help="Atomically retire the current active release when activating this release.",
        )

    def handle(self, *args, **options):
        if options["replace_active"] and not options["activate"]:
            raise CommandError("--replace-active requires --activate")
        try:
            periods = tuple(date.fromisoformat(value) for value in options["period"])
        except ValueError as exc:
            raise CommandError("--period must use YYYY-MM-DD") from exc
        tickers = self._resolve_tickers(options)
        try:
            build = build_graph_release(
                database_alias=knowledge_database_alias(),
                release_id=options["release_id"],
                tenant_key=options["tenant_key"],
                corpus_id=options["corpus_id"],
                tickers=tickers,
                periods=periods,
                graph_schema_version=options["graph_schema_version"],
                extractor_version=options["extractor_version"],
                activate=options["activate"],
                replace_active=options["replace_active"],
            )
        except GraphReleaseError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps({
            "manifest": build.manifest,
            "manifest_sha256": build.manifest_sha256,
            "activated": bool(options["activate"]),
        }, ensure_ascii=False, indent=2, sort_keys=True))

    @staticmethod
    def _resolve_tickers(options) -> tuple[str, ...]:
        direct = options.get("ticker") or ()
        if direct:
            return tuple(direct)
        manifest_path = options.get("manifest")
        if manifest_path:
            path = manifest_path.resolve()
            try:
                manifest = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise CommandError(f"invalid graph selection manifest: {path}") from exc
            if manifest.get("schema") != "ai-knowledge-graph-pilot/v1":
                raise CommandError("--manifest requires ai-knowledge-graph-pilot/v1")
            if manifest.get("corpus_id") != options["corpus_id"]:
                raise CommandError("manifest corpus_id does not match --corpus-id")
            tickers = tuple(
                str(company.get("ticker") or "").upper().strip()
                for company in manifest.get("companies") or ()
                if str(company.get("ticker") or "").strip()
            )
            if not tickers:
                raise CommandError("manifest contains no ticker")
            return tickers
        alias = knowledge_database_alias()
        tickers = tuple(
            KnowledgeRelationCandidate.objects.using(alias)
            .filter(
                tenant_key=options["tenant_key"],
                corpus_id=options["corpus_id"],
                review_status=GraphReviewStatus.ACCEPTED,
                graph_eligible=True,
                subject__review_status=GraphReviewStatus.ACCEPTED,
                subject__graph_eligible=True,
                object__review_status=GraphReviewStatus.ACCEPTED,
                object__graph_eligible=True,
            )
            .order_by("source_version__document__ticker")
            .values_list("source_version__document__ticker", flat=True)
            .distinct()
        )
        if not tickers:
            raise CommandError("no eligible reviewed ticker exists in the selected corpus")
        return tickers
