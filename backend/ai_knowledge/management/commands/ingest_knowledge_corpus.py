from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_knowledge.application.batch_ingestion import prepare_corpus_batch
from ai_knowledge.application.ingestion import (
    CHUNKER_VERSION,
    MarkdownIngestionService,
    SUPPORTED_CHUNKER_VERSIONS,
)
from ai_knowledge.application.typed_tables import (
    CANONICAL_FINANCIAL_TABLE_PARSER_VERSION,
)
from ai_knowledge.infrastructure.filesystem import LocalFileSourceReader
from ai_knowledge.models import KnowledgeDocumentVersion
from ai_knowledge.domain.lifecycle import STAGED, SUPERSEDED, transition


class Command(BaseCommand):
    help = "Preflight or mechanically stage a versioned Markdown corpus without publishing it."

    def add_arguments(self, parser):
        parser.add_argument("--corpus-root", required=True, type=Path)
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--tenant-key", default="public")
        parser.add_argument("--report", required=True, type=Path)
        parser.add_argument("--allow-review-required", action="store_true")
        parser.add_argument("--execute", action="store_true")
        parser.add_argument("--max-files", type=int)
        parser.add_argument(
            "--chunker-version",
            choices=sorted(SUPPORTED_CHUNKER_VERSIONS),
            default=CHUNKER_VERSION,
        )
        parser.add_argument(
            "--materialize-typed-tables-v2",
            action="store_true",
        )
        parser.add_argument(
            "--typed-table-parser-version",
            choices=[CANONICAL_FINANCIAL_TABLE_PARSER_VERSION],
            default=CANONICAL_FINANCIAL_TABLE_PARSER_VERSION,
        )

    def handle(self, *args, **options):
        if options["max_files"] is not None and options["max_files"] < 1:
            raise CommandError("--max-files must be positive")
        try:
            plan = prepare_corpus_batch(
                options["corpus_root"],
                allow_review_required=options["allow_review_required"],
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise CommandError(str(exc)) from exc

        selected = plan.entries[: options["max_files"]] if options["max_files"] else plan.entries
        version_ids = [row.document_version_id for row in selected]
        existing = {
            row.version_id: row
            for row in KnowledgeDocumentVersion.objects.filter(version_id__in=version_ids).select_related("document")
        }
        collisions = []
        reusable = []
        for entry in selected:
            version = existing.get(entry.document_version_id)
            if version is None:
                continue
            if version.document.corpus_id == options["corpus_id"] and version.document.tenant_key == options["tenant_key"]:
                reusable.append(entry.output_file)
            else:
                collisions.append(
                    {
                        "output_file": entry.output_file,
                        "document_version_id": entry.document_version_id,
                        "existing_corpus_id": version.document.corpus_id,
                        "reason": "global_version_exists_in_other_corpus",
                    }
                )

        report = {
            **plan.as_dict(),
            "schema": "ai-knowledge-corpus-batch-run/v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "tenant_key": options["tenant_key"],
            "corpus_id": options["corpus_id"],
            "mode": "execute" if options["execute"] else "preflight",
            "chunker_version": options["chunker_version"],
            "materialize_typed_tables_v2": options[
                "materialize_typed_tables_v2"
            ],
            "typed_table_parser_version": options[
                "typed_table_parser_version"
            ],
            "selected_count": len(selected),
            "existing_same_corpus_count": len(reusable),
            "collision_count": len(collisions),
            "collisions": collisions,
            "execution": {
                "attempted": 0,
                "created": 0,
                "resumed_or_noop": 0,
                "failed": 0,
                "superseded": 0,
                "results": [],
            },
            "safety": {
                "publish_requested": False,
                "embedding_requested": False,
                "searchable_chunks_created": False,
                "answer_acceptance_requested": False,
            },
        }

        report_path = options["report"].resolve()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        if options["execute"] and collisions:
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            raise CommandError(
                f"preflight found {len(collisions)} cross-corpus version collisions; no documents were written"
            )

        if options["execute"]:
            service = MarkdownIngestionService(LocalFileSourceReader())
            for index, entry in enumerate(selected, 1):
                result_row = {"output_file": entry.output_file, "document_version_id": entry.document_version_id}
                report["execution"]["attempted"] += 1
                try:
                    result = service.ingest(
                        entry.source_path,
                        idempotency_key=f"batch-v1:{entry.document_version_id.removeprefix('sha256:')}",
                        corpus_id=options["corpus_id"],
                        tenant_key=options["tenant_key"],
                        retrieval_accepted=entry.retrieval_accepted,
                        chunker_version=options["chunker_version"],
                        materialize_typed_tables_v2=options[
                            "materialize_typed_tables_v2"
                        ],
                    )
                    supersede_status = "not_declared"
                    if entry.supersedes_document_version_id:
                        with transaction.atomic():
                            prior = (
                                KnowledgeDocumentVersion.objects.select_for_update()
                                .select_related("document")
                                .filter(
                                    version_id=entry.supersedes_document_version_id,
                                    document__tenant_key=options["tenant_key"],
                                    document__corpus_id=options["corpus_id"],
                                )
                                .first()
                            )
                            if prior is None:
                                supersede_status = "prior_not_present"
                            elif prior.lifecycle == SUPERSEDED:
                                supersede_status = "already_superseded"
                            else:
                                if prior.lifecycle != STAGED or prior.is_active:
                                    raise ValueError(
                                        "declared prior version must be inactive/staged; published replacement uses the publish workflow"
                                    )
                                if (
                                    prior.document.ticker != result.version.document.ticker
                                    or str(prior.document.period_end) != str(result.version.document.period_end)
                                    or prior.document.report_type != result.version.document.report_type
                                ):
                                    raise ValueError("declared prior version has a different logical report identity")
                                transition(prior, SUPERSEDED)
                                prior.is_active = False
                                prior.save(update_fields=["lifecycle", "is_active"])
                                prior.chunks.update(searchable=False)
                                supersede_status = "superseded"
                                report["execution"]["superseded"] += 1
                    result_row.update(
                        {
                            "status": "created" if result.created else "resumed_or_noop",
                            "lifecycle": result.version.lifecycle,
                            "chunk_count": result.version.chunks.count(),
                            "retrieval_acceptance": result.version.retrieval_acceptance,
                            "answer_acceptance": result.version.answer_acceptance,
                            "is_active": result.version.is_active,
                            "supersedes_document_version_id": entry.supersedes_document_version_id,
                            "supersede_status": supersede_status,
                        }
                    )
                    key = "created" if result.created else "resumed_or_noop"
                    report["execution"][key] += 1
                except Exception as exc:  # command records the exact failed item before stopping
                    report["execution"]["failed"] += 1
                    result_row.update({"status": "failed", "error_type": type(exc).__name__, "error": str(exc)[:500]})
                    report["execution"]["results"].append(result_row)
                    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    raise CommandError(f"batch stopped at {entry.output_file}: {exc}") from exc
                report["execution"]["results"].append(result_row)
                if index % 20 == 0:
                    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.stdout.write(
            self.style.SUCCESS(
                f"mode={report['mode']} selected={len(selected)} collisions={len(collisions)} "
                f"created={report['execution']['created']} report={report_path}"
            )
        )
