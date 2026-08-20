from __future__ import annotations

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_knowledge.models import AcceptanceStatus, KnowledgeChunk, KnowledgeDocumentVersion


class Command(BaseCommand):
    help = "Enable a non-promotable retrieval corpus only inside an isolated simulation/evaluation database."

    def add_arguments(self, parser):
        parser.add_argument("dataset", type=Path)
        parser.add_argument("--execute", action="store_true")
        parser.add_argument("--output", type=Path, required=True)

    def handle(self, *args, **options):
        database_name = str(settings.DATABASES["default"]["NAME"])
        if not any(marker in database_name.casefold() for marker in ("simulation", "evaluation", "eval")):
            raise CommandError(f"Refusing non-evaluation database: {database_name}")

        payload = json.loads(options["dataset"].resolve().read_text(encoding="utf-8"))
        schema = payload.get("schema")
        note_table_draft = schema == "ai-knowledge-note-table-retrieval-benchmark-draft/v1"
        if schema not in {
            "ai-knowledge-retrieval-benchmark-preview/v1",
            "ai-knowledge-note-table-retrieval-benchmark-draft/v1",
        }:
            raise CommandError("Only benchmark preview/v1 or note-table benchmark draft/v1 is supported")
        if note_table_draft:
            if payload.get("promotion_eligible") is not False or not str(
                payload.get("status", "")
            ).startswith("draft_"):
                raise CommandError("Note-table draft must remain explicitly non-promotable")
            judgments = []
            panel = payload.get("panel", [])
            version_ids = sorted({row["document_version_id"] for row in panel})
        else:
            if payload.get("acceptance_eligible") is not False or payload.get("acceptance_promoted") is not False:
                raise CommandError("Simulation dataset must remain non-promotable")
            judgments = payload.get("judgments", [])
            panel = []
            version_ids = sorted({row["relevant_document_version_id"] for row in judgments})
        versions = {
            version.version_id: version
            for version in KnowledgeDocumentVersion.objects.select_related("document").filter(version_id__in=version_ids)
        }
        failures = []
        for row in judgments:
            version_id = row["relevant_document_version_id"]
            version = versions.get(version_id)
            if version is None:
                failures.append(f"missing_version:{version_id}")
                continue
            filters = row["filters"]
            document = version.document
            if (
                document.tenant_key != filters["tenant_key"]
                or document.corpus_id != filters["corpus_id"]
                or document.ticker != filters["ticker"]
                or str(document.period_end) != filters["period_end"]
                or document.report_type != filters["report_type"]
                or document.consolidated != filters["consolidated"]
            ):
                failures.append(f"provenance_mismatch:{row['query_id']}")
            pages = set(row["relevant_pages"])
            existing = set(version.chunks.filter(page_start__in=pages).values_list("page_start", flat=True))
            if pages - existing:
                failures.append(f"missing_pages:{row['query_id']}:{sorted(pages-existing)}")
        for row in panel:
            version = versions.get(row["document_version_id"])
            if version is None:
                failures.append(f"missing_version:{row['document_version_id']}")
                continue
            document = version.document
            if (
                document.ticker != row["ticker"]
                or str(document.period_end) != row["period_end"]
                or document.report_type != row["report_type"]
                or document.consolidated != row["consolidated"]
            ):
                failures.append(f"panel_provenance_mismatch:{row['filename']}")

        report = {
            "schema": "ai-knowledge-simulated-retrieval-corpus-enable/v1",
            "database": database_name,
            "dataset": str(options["dataset"].resolve()),
            "dataset_schema": schema,
            "simulation_only": True,
            "acceptance_eligible": False,
            "acceptance_promoted": False,
            "execute_requested": bool(options["execute"]),
            "summary": {
                "judgment_count": len(judgments),
                "selected_version_count": len(version_ids),
                "resolved_version_count": len(versions),
                "failure_count": len(failures),
            },
            "failures": failures,
        }
        if failures:
            self._write(options["output"], report)
            raise CommandError(f"Simulation corpus preflight failed with {len(failures)} error(s)")

        if options["execute"]:
            with transaction.atomic():
                selected = KnowledgeDocumentVersion.objects.select_for_update().filter(version_id__in=version_ids)
                selected.update(
                    lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
                    mechanical_acceptance=AcceptanceStatus.ACCEPTED,
                    retrieval_acceptance=AcceptanceStatus.ACCEPTED,
                    answer_acceptance=AcceptanceStatus.PENDING,
                    is_active=True,
                )
                KnowledgeChunk.objects.filter(version__in=selected).update(searchable=True)
            report["summary"]["enabled_version_count"] = len(version_ids)
            report["summary"]["searchable_chunk_count"] = KnowledgeChunk.objects.filter(
                version__version_id__in=version_ids, searchable=True
            ).count()
            report["status"] = "simulation_corpus_enabled"
        else:
            report["status"] = "preflight_passed_execute_required"

        self._write(options["output"], report)
        self.stdout.write(self.style.SUCCESS(json.dumps(report["summary"], ensure_ascii=False)))

    @staticmethod
    def _write(path: Path, payload: dict) -> None:
        output = path.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
