from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from ai_knowledge.models import KnowledgeChunk, KnowledgeDocumentVersion


class Command(BaseCommand):
    help = "Audit provenance metadata required for R2 answers and evidence follow-ups."

    def add_arguments(self, parser):
        parser.add_argument("--tenant", default="public")
        parser.add_argument("--corpus", required=True)
        parser.add_argument("--fail-on-missing", action="store_true")
        parser.add_argument("--sample-limit", type=int, default=20)

    def handle(self, *args, **options):
        tenant = str(options["tenant"] or "").strip()
        corpus = str(options["corpus"] or "").strip()
        sample_limit = max(1, min(int(options["sample_limit"]), 100))
        if not tenant or not corpus:
            raise CommandError("tenant and corpus are required")

        versions = KnowledgeDocumentVersion.objects.filter(
            document__tenant_key=tenant,
            document__corpus_id=corpus,
            lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            is_active=True,
        ).select_related("document")
        chunks = KnowledgeChunk.objects.filter(
            version__in=versions,
            searchable=True,
        ).select_related("version", "version__document")

        typed_chunks = chunks.filter(section_type="financial_note_table")
        issue_queries = {
            "version_source_uri_missing": (
                versions.filter(Q(source_uri="") | Q(source_uri__isnull=True)),
                "version_id",
            ),
            "version_source_file_missing": (
                versions.filter(Q(source_file="") | Q(source_file__isnull=True)),
                "version_id",
            ),
            "version_page_count_missing": (
                versions.filter(page_count__lt=1),
                "version_id",
            ),
            "chunk_page_missing": (
                chunks.filter(Q(page_start__isnull=True) | Q(page_end__isnull=True)),
                "chunk_id",
            ),
            "chunk_section_type_missing": (
                chunks.filter(Q(section_type="") | Q(section_type__isnull=True)),
                "chunk_id",
            ),
            "typed_table_contract_missing": (
                typed_chunks.filter(metadata__typed_table_contract_v2__isnull=True),
                "chunk_id",
            ),
            "typed_table_source_locator_missing": (
                typed_chunks.exclude(metadata__typed_table_contract_v2__isnull=True).filter(
                    Q(metadata__typed_table_contract_v2__source_locator__isnull=True)
                    | Q(metadata__typed_table_contract_v2__source_locator="")
                ),
                "chunk_id",
            ),
        }
        issue_counts = {
            issue: queryset.count()
            for issue, (queryset, _identity_field) in issue_queries.items()
        }
        failures: list[dict[str, str]] = []
        for issue, (queryset, identity_field) in issue_queries.items():
            remaining = sample_limit - len(failures)
            if remaining <= 0:
                break
            failures.extend(
                {"issue": issue, "identity": str(identity)}
                for identity in queryset.values_list(identity_field, flat=True)[:remaining]
            )

        failure_count = sum(issue_counts.values())
        report = {
            "schema": "ai-knowledge-provenance-audit/v1",
            "tenant": tenant,
            "corpus": corpus,
            "published_active_version_count": versions.count(),
            "searchable_chunk_count": chunks.count(),
            "failure_count": failure_count,
            "issue_counts": issue_counts,
            "failure_samples": failures,
            "status": "passed" if failure_count == 0 else "failed",
        }
        rendered = json.dumps(report, ensure_ascii=False)
        if failure_count and options["fail_on_missing"]:
            raise CommandError(rendered)
        self.stdout.write(rendered)
