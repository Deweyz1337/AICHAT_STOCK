from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai_knowledge.application.coverage import CorpusCoveragePolicy
from ai_knowledge.models import AcceptanceStatus, KnowledgeDocumentVersion


class Command(BaseCommand):
    help = "Validate that a versioned corpus coverage contract exactly matches retrieval-eligible database versions."

    def add_arguments(self, parser):
        parser.add_argument("coverage", type=Path)

    def handle(self, *args, **options):
        policy = CorpusCoveragePolicy.from_path(options["coverage"])
        expected_ids = {scope.version_id for scope in policy.documents}
        failures = []
        searchable_chunks = 0
        for scope in policy.documents:
            try:
                version = KnowledgeDocumentVersion.objects.select_related("document").get(
                    version_id=scope.version_id
                )
            except KnowledgeDocumentVersion.DoesNotExist:
                failures.append({"version_id": scope.version_id, "reason": "version_missing"})
                continue
            document = version.document
            actual = {
                "tenant_key": document.tenant_key,
                "corpus_id": document.corpus_id,
                "ticker": document.ticker,
                "period_end": document.period_end,
                "report_type": document.report_type,
                "consolidated": document.consolidated,
                "language": document.language,
            }
            expected = {
                "tenant_key": policy.tenant_key,
                "corpus_id": policy.corpus_id,
                "ticker": scope.ticker,
                "period_end": scope.period_end,
                "report_type": scope.report_type,
                "consolidated": scope.consolidated,
                "language": scope.language,
            }
            mismatches = {
                key: {"expected": str(expected[key]), "actual": str(actual[key])}
                for key in expected
                if actual[key] != expected[key]
            }
            if mismatches:
                failures.append(
                    {"version_id": scope.version_id, "reason": "metadata_mismatch", "fields": mismatches}
                )
            gate_failures = []
            if not version.is_active:
                gate_failures.append("not_active")
            if version.lifecycle != KnowledgeDocumentVersion.Lifecycle.PUBLISHED:
                gate_failures.append("not_published")
            if version.mechanical_acceptance != AcceptanceStatus.ACCEPTED:
                gate_failures.append("mechanical_not_accepted")
            if version.retrieval_acceptance != AcceptanceStatus.ACCEPTED:
                gate_failures.append("retrieval_not_accepted")
            chunk_count = version.chunks.filter(searchable=True).count()
            searchable_chunks += chunk_count
            if chunk_count == 0:
                gate_failures.append("no_searchable_chunks")
            if gate_failures:
                failures.append(
                    {"version_id": scope.version_id, "reason": "retrieval_gate_failed", "gates": gate_failures}
                )

        eligible_ids = set(
            KnowledgeDocumentVersion.objects.filter(
                document__tenant_key=policy.tenant_key,
                document__corpus_id=policy.corpus_id,
                is_active=True,
                lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
                mechanical_acceptance=AcceptanceStatus.ACCEPTED,
                retrieval_acceptance=AcceptanceStatus.ACCEPTED,
                chunks__searchable=True,
            )
            .values_list("version_id", flat=True)
            .distinct()
        )
        undeclared = sorted(eligible_ids - expected_ids)
        if undeclared:
            failures.append({"reason": "eligible_versions_not_declared", "version_ids": undeclared})
        stale = sorted(expected_ids - eligible_ids)
        if stale:
            failures.append({"reason": "declared_versions_not_eligible", "version_ids": stale})

        result = {
            "coverage_id": policy.coverage_id,
            "coverage_manifest_sha256": policy.manifest_sha256,
            "declared_version_count": len(expected_ids),
            "eligible_version_count": len(eligible_ids),
            "searchable_chunk_count": searchable_chunks,
            "failure_count": len(failures),
            "failures": failures,
        }
        if failures:
            raise CommandError(json.dumps(result, ensure_ascii=False))
        self.stdout.write(self.style.SUCCESS(json.dumps(result, ensure_ascii=False)))
