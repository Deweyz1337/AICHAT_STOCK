from __future__ import annotations

from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_chat.infrastructure.local_structured import project_typed_contract
from ai_chat.models import LocalStructuredFinancialFact
from ai_knowledge.models import AcceptanceStatus, KnowledgeChunk, KnowledgeDocumentVersion


class Command(BaseCommand):
    help = "Build the local R1 structured projection from published, accepted R2 typed cells."

    def add_arguments(self, parser):
        parser.add_argument("--corpus-id", default=None)
        parser.add_argument("--tenant-key", default="public")
        parser.add_argument("--ticker", default=None)
        parser.add_argument("--version-id", default=None)
        parser.add_argument("--batch-size", type=int, default=1000)
        parser.add_argument("--execute", action="store_true")
        parser.add_argument("--replace", action="store_true")

    def handle(self, *args, **options):
        corpus_id = options["corpus_id"] or str(getattr(settings, "AI_KNOWLEDGE_CORPUS_ID", ""))
        tenant_key = str(options["tenant_key"])
        ticker = str(options["ticker"] or "").upper() or None
        version_id = str(options["version_id"] or "").strip() or None
        batch_size = max(100, min(int(options["batch_size"]), 5000))
        execute = bool(options["execute"])
        replace = bool(options["replace"])
        knowledge_alias = str(getattr(settings, "AI_KNOWLEDGE_DATABASE_ALIAS", "default"))
        destination_alias = str(getattr(settings, "AI_CHAT_STRUCTURED_DATABASE_ALIAS", "default"))
        if not corpus_id:
            raise CommandError("AI_KNOWLEDGE_CORPUS_ID/--corpus-id is required")
        if replace and not execute:
            raise CommandError("--replace requires --execute")

        queryset = KnowledgeChunk.objects.using(knowledge_alias).select_related(
            "version__document"
        ).filter(
            searchable=True,
            version__is_active=True,
            version__lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            version__mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            version__retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            version__answer_acceptance=AcceptanceStatus.ACCEPTED,
            version__document__tenant_key=tenant_key,
            version__document__corpus_id=corpus_id,
            metadata__has_key="typed_table_contract_v2",
        ).only(
            "chunk_id", "metadata", "page_start", "page_end",
            "version__version_id", "version__source_uri", "version__source_file",
            "version__source_sha256", "version__document__ticker",
            "version__document__period_end", "version__document__report_type",
            "version__document__consolidated", "version__document__tenant_key",
            "version__document__corpus_id",
        )
        if ticker:
            queryset = queryset.filter(version__document__ticker=ticker)
        if version_id:
            queryset = queryset.filter(version__version_id=version_id)

        counters = Counter()
        batch = []
        if execute and replace:
            delete_queryset = LocalStructuredFinancialFact.objects.using(destination_alias).filter(
                tenant_key=tenant_key,
                corpus_id=corpus_id,
            )
            if version_id:
                source_version = KnowledgeDocumentVersion.objects.using(knowledge_alias).select_related(
                    "document"
                ).filter(version_id=version_id).first()
                if source_version is None:
                    raise CommandError(f"knowledge version not found: {version_id}")
                source_document = source_version.document
                delete_queryset = delete_queryset.filter(
                    ticker=source_document.ticker,
                    document_period_end=source_document.period_end,
                    report_type=source_document.report_type,
                    consolidated=source_document.consolidated,
                )
            elif ticker:
                delete_queryset = delete_queryset.filter(ticker=ticker)
            deleted, _details = delete_queryset.delete()
            counters["deleted"] = deleted

        for chunk in queryset.iterator(chunk_size=250):
            counters["typed_chunks"] += 1
            version = chunk.version
            document = version.document
            projected = project_typed_contract(
                contract=(chunk.metadata or {}).get("typed_table_contract_v2") or {},
                tenant_key=document.tenant_key,
                corpus_id=document.corpus_id,
                ticker=document.ticker,
                document_period_end=document.period_end,
                report_type=document.report_type,
                consolidated=document.consolidated,
                document_version_id=version.version_id,
                source_uri=version.source_uri,
                source_file=version.source_file,
                source_sha256=version.source_sha256,
                chunk_id=chunk.chunk_id,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
            )
            counters["candidate_facts"] += len(projected)
            if not execute:
                continue
            batch.extend(projected)
            if len(batch) >= batch_size:
                with transaction.atomic(using=destination_alias):
                    LocalStructuredFinancialFact.objects.using(destination_alias).bulk_create(
                        batch,
                        batch_size=batch_size,
                        ignore_conflicts=True,
                    )
                counters["submitted_facts"] += len(batch)
                batch.clear()
        if execute and batch:
            with transaction.atomic(using=destination_alias):
                LocalStructuredFinancialFact.objects.using(destination_alias).bulk_create(
                    batch,
                    batch_size=batch_size,
                    ignore_conflicts=True,
                )
            counters["submitted_facts"] += len(batch)

        stored = LocalStructuredFinancialFact.objects.using(destination_alias).filter(
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            **({"ticker": ticker} if ticker else {}),
        ).count()
        mode = "EXECUTE" if execute else "DRY-RUN"
        self.stdout.write(
            f"{mode} tenant={tenant_key} corpus={corpus_id} ticker={ticker or '*'} version={version_id or '*'} "
            f"typed_chunks={counters['typed_chunks']} candidates={counters['candidate_facts']} "
            f"submitted={counters['submitted_facts']} deleted={counters['deleted']} stored={stored}"
        )
