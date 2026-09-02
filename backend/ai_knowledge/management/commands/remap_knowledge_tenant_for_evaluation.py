from __future__ import annotations

import json
import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_knowledge.management.commands.backfill_knowledge_search_vectors import (
    is_safe_evaluation_database,
)
from ai_knowledge.models import (
    KnowledgeDocument,
    KnowledgeEmbeddingIndex,
    KnowledgeIngestionJob,
)


_TENANT_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


class Command(BaseCommand):
    help = "Remap a restored candidate tenant only inside an isolated development knowledge database."

    def add_arguments(self, parser):
        parser.add_argument("--from-tenant", required=True)
        parser.add_argument("--to-tenant", required=True)
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, **options):
        database_name = str(settings.DATABASES["default"]["NAME"])
        if not settings.DEBUG or not is_safe_evaluation_database(database_name):
            raise CommandError(
                f"Refusing tenant remap outside an isolated DEBUG database: {database_name}"
            )

        source = str(options["from_tenant"] or "").strip().casefold()
        target = str(options["to_tenant"] or "").strip().casefold()
        if not _TENANT_RE.fullmatch(source) or not _TENANT_RE.fullmatch(target):
            raise CommandError("Tenant keys must match ^[a-z][a-z0-9_-]{0,63}$")
        if source == target:
            raise CommandError("Source and target tenants must differ")

        models = (KnowledgeDocument, KnowledgeEmbeddingIndex, KnowledgeIngestionJob)
        source_counts = {model._meta.db_table: model.objects.filter(tenant_key=source).count() for model in models}
        target_counts = {model._meta.db_table: model.objects.filter(tenant_key=target).count() for model in models}
        report = {
            "schema": "ai-knowledge-evaluation-tenant-remap/v1",
            "database": database_name,
            "development_only": True,
            "promotion_eligible": False,
            "from_tenant": source,
            "to_tenant": target,
            "execute_requested": bool(options["execute"]),
            "source_counts": source_counts,
            "target_counts_before": target_counts,
        }

        if not any(source_counts.values()):
            report["status"] = "no_source_rows"
            self.stdout.write(json.dumps(report, ensure_ascii=False))
            return
        if any(target_counts.values()):
            raise CommandError(
                f"Target tenant already contains knowledge rows; refusing mixed remap: {target_counts}"
            )
        if not options["execute"]:
            report["status"] = "preflight_passed_execute_required"
            self.stdout.write(json.dumps(report, ensure_ascii=False))
            return

        with transaction.atomic():
            updated = {
                model._meta.db_table: model.objects.filter(tenant_key=source).update(tenant_key=target)
                for model in models
            }
        report["updated"] = updated
        report["target_counts_after"] = {
            model._meta.db_table: model.objects.filter(tenant_key=target).count() for model in models
        }
        report["status"] = "completed"
        self.stdout.write(self.style.SUCCESS(json.dumps(report, ensure_ascii=False)))
