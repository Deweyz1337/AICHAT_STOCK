from __future__ import annotations

import json
from collections import defaultdict
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from ai_knowledge.application.graph_staging import (
    ALLOWED_PREDICATES,
    DETERMINISTIC_EXTRACTOR_VERSION,
    GraphIdentityResolutionError,
    coverage_evidence_matches,
    extract_relation_rows,
    fold_text,
    identity_warning_codes,
    lock_graph_scope,
    resolve_candidate_identity_mapping,
    resolve_reviewed_source_occurrence,
    source_occurrence_authority_ref,
    validate_canonical_identity_target,
)
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    GraphCompletenessStatus,
    GraphEntityType,
    GraphReviewStatus,
    KnowledgeDocument,
    KnowledgeEntity,
    KnowledgeEntityAlias,
    KnowledgeEntityMention,
    KnowledgeRelationCandidate,
    KnowledgeRelationSetCoverage,
)


class Command(BaseCommand):
    help = "Extract deterministic R3 relation candidates; dry-run unless --persist is supplied."

    def add_arguments(self, parser):
        parser.add_argument("--corpus-id", required=True)
        parser.add_argument("--ticker", required=True)
        parser.add_argument("--predicate", choices=sorted(ALLOWED_PREDICATES))
        parser.add_argument("--limit-chunks", type=int, default=500)
        parser.add_argument("--persist", action="store_true")

    def handle(self, *args, **options):
        alias = knowledge_database_alias()
        corpus_id = options["corpus_id"]
        ticker = options["ticker"].upper().strip()
        documents = list(
            KnowledgeDocument.objects.using(alias)
            .filter(corpus_id=corpus_id, ticker=ticker, versions__is_active=True)
            .prefetch_related("versions__chunks")
            .order_by("period_end")
        )
        if not documents:
            raise CommandError(f"No active source documents for {ticker} in {corpus_id}")
        tax_codes = {
            str(version.source_metadata.get("tax_code") or "").strip()
            for document in documents
            for version in document.versions.all()
            if str(version.source_metadata.get("tax_code") or "").strip()
        }
        rows = []
        for document in documents:
            version = next((item for item in document.versions.all() if item.is_active), None)
            if version is None:
                continue
            metadata = version.source_metadata or {}
            warnings = identity_warning_codes(metadata, tax_codes)
            chunks = (
                version.chunks.filter(searchable=True)
                .filter(
                    Q(content__icontains="hội đồng quản trị")
                    | Q(content__icontains="ban tổng giám đốc")
                    | Q(content__icontains="ban điều hành")
                    | Q(content__icontains="công ty con")
                    | Q(content__icontains="công ty liên kết")
                    | Q(section_path__icontains="hội đồng quản trị")
                    | Q(section_path__icontains="ban tổng giám đốc")
                    | Q(section_path__icontains="ban điều hành")
                    | Q(section_path__icontains="công ty con")
                    | Q(section_path__icontains="công ty liên kết")
                )
                .order_by("ordinal")[: options["limit_chunks"]]
            )
            for chunk in chunks:
                content = f"## {chunk.section_path}\n{chunk.content}" if chunk.section_path else chunk.content
                for extracted in extract_relation_rows(content):
                    if options["predicate"] and extracted.predicate != options["predicate"]:
                        continue
                    rows.append((document, version, chunk, metadata, warnings, extracted))
        raw_candidate_row_count = len(rows)
        deduplicated = {}
        for item in rows:
            occurrence_ref = source_occurrence_authority_ref(
                item[5].object_type,
                item[5].object_name,
                source_version_id=item[1].version_id,
                source_chunk_id=item[2].chunk_id,
                raw_line=item[5].raw_line,
            )
            key = (
                item[1].version_id,
                item[5].predicate,
                occurrence_ref,
            )
            deduplicated.setdefault(key, item)
        rows = list(deduplicated.values())
        summary = {
            "schema": "ai-knowledge-graph-staging-result/v1",
            "corpus_id": corpus_id,
            "ticker": ticker,
            "dry_run": not options["persist"],
            "candidate_row_count": len(rows),
            "raw_extracted_row_count": raw_candidate_row_count,
            "duplicate_row_count": raw_candidate_row_count - len(rows),
            "predicate_counts": dict(
                sorted(
                    (predicate, sum(item[5].predicate == predicate for item in rows))
                    for predicate in ALLOWED_PREDICATES
                    if any(item[5].predicate == predicate for item in rows)
                )
            ),
            "persisted_candidate_count": 0,
            "identity_warnings": sorted({warning for item in rows for warning in item[4]}),
            "candidate_samples": [
                {
                    "predicate": item[5].predicate,
                    "object_name": item[5].object_name,
                    "reporting_period_end": item[0].period_end.isoformat(),
                    "chunk_id": item[2].chunk_id,
                }
                for item in rows[:25]
            ],
            "chat_serving_enabled": False,
        }
        if options["persist"]:
            summary["persisted_candidate_count"] = self._persist(alias, ticker, tax_codes, rows)
        # Keep management-command output portable on Windows consoles that still
        # default to cp1252. The persisted source text remains UTF-8 in Postgres.
        self.stdout.write(json.dumps(summary, ensure_ascii=True, indent=2, sort_keys=True))

    @staticmethod
    def _persist(alias, ticker, tax_codes, rows) -> int:
        if not rows:
            return 0
        created_candidates = 0
        coverage_groups = defaultdict(
            lambda: {"objects": set(), "evidence": {}},
        )
        scopes = sorted({(item[0].tenant_key, item[0].corpus_id) for item in rows})
        if len(scopes) > 1:
            raise CommandError("graph_staging_requires_one_tenant_corpus_scope")
        with transaction.atomic(using=alias):
            for tenant_key, corpus_id in scopes:
                lock_graph_scope(
                    tenant_key=tenant_key,
                    corpus_id=corpus_id,
                    database_alias=alias,
                )
            for document, version, chunk, metadata, warnings, extracted in rows:
                tax_code = str(metadata.get("tax_code") or "").strip()
                subject_ref = f"tax_code:{tax_code}" if tax_code and len(tax_codes) == 1 else f"ticker:{ticker}"
                subject, _ = KnowledgeEntity.objects.using(alias).get_or_create(
                    tenant_key=document.tenant_key,
                    corpus_id=document.corpus_id,
                    authority_kind="document_metadata_tax_code",
                    authority_ref=subject_ref,
                    defaults={
                        "entity_type": GraphEntityType.ISSUER,
                        "canonical_name": str(metadata.get("company_name") or ticker),
                        "graph_eligible": False,
                        "review_status": GraphReviewStatus.PENDING,
                        "metadata": {"ticker": ticker, "identity_warnings": list(warnings)},
                    },
                )
                KnowledgeEntityAlias.objects.using(alias).get_or_create(
                    entity=subject,
                    alias_normalized=fold_text(ticker),
                    language="vi",
                    defaults={
                        "alias": ticker,
                        "alias_type": "ticker",
                        "source": "document_metadata",
                        "review_status": GraphReviewStatus.PENDING,
                    },
                )
                object_type = (
                    GraphEntityType.PERSON
                    if extracted.object_type == "person"
                    else GraphEntityType.ORGANIZATION
                )
                expected_attributes = {**extracted.attributes, "raw_line": extracted.raw_line}
                valid_from = (
                    date.fromisoformat(extracted.attributes["valid_from"])
                    if extracted.attributes.get("valid_from")
                    else None
                )
                valid_to = (
                    date.fromisoformat(extracted.attributes["valid_to"])
                    if extracted.attributes.get("valid_to")
                    else None
                )
                object_authority_ref = source_occurrence_authority_ref(
                    extracted.object_type,
                    extracted.object_name,
                    source_version_id=version.version_id,
                    source_chunk_id=chunk.chunk_id,
                    raw_line=extracted.raw_line,
                )

                # Reuse only one exact, already-reviewed source observation.
                # This keeps legacy Q1 candidates stable without guessing from
                # a name or silently moving their reviewed endpoint.
                prior_rows = list(
                    KnowledgeRelationCandidate.objects.using(alias)
                    .filter(
                        tenant_key=document.tenant_key,
                        corpus_id=document.corpus_id,
                        subject=subject,
                        predicate=extracted.predicate,
                        source_version=version,
                        source_chunk=chunk,
                        attributes__raw_line=extracted.raw_line,
                    )
                    .select_related("subject", "object", "source_version", "source_chunk")
                    .order_by("id")
                )
                if prior_rows:
                    if len(prior_rows) != 1:
                        raise CommandError(
                            "exact_source_observation_ambiguous: multiple candidates match the same source row"
                        )
                    prior = prior_rows[0]
                    prior_attributes = prior.attributes if isinstance(prior.attributes, dict) else {}
                    equivalent = (
                        prior.reporting_period_end == document.period_end
                        and prior.extraction_method == "deterministic_table"
                        and prior.extraction_version == DETERMINISTIC_EXTRACTOR_VERSION
                        and prior_attributes == expected_attributes
                        and prior.valid_from == valid_from
                        and prior.valid_to == valid_to
                        and prior.object.tenant_key == document.tenant_key
                        and prior.object.corpus_id == document.corpus_id
                        and prior.object.entity_type == object_type
                    )
                    if not equivalent:
                        raise CommandError(
                            "exact_source_observation_conflict: source row exists with different assertion data"
                    )
                    try:
                        if prior.object.authority_kind == "source_occurrence":
                            mapping = resolve_candidate_identity_mapping(prior, database_alias=alias)
                            if mapping is None and prior.object.authority_ref != object_authority_ref:
                                raise GraphIdentityResolutionError(
                                    "exact_source_observation_occurrence_mismatch",
                                    "candidate is attached to a different source occurrence",
                                )
                        else:
                            if (
                                prior.object.review_status != GraphReviewStatus.ACCEPTED
                                or not prior.object.graph_eligible
                            ):
                                raise GraphIdentityResolutionError(
                                    "exact_source_observation_endpoint_unverified",
                                    "existing canonical endpoint is not reviewed",
                                )
                            validate_canonical_identity_target(prior.object, database_alias=alias)
                            resolve_candidate_identity_mapping(prior, database_alias=alias)
                    except GraphIdentityResolutionError as exc:
                        raise CommandError(f"{exc.code}: {exc}") from exc
                    candidate = prior
                    coverage_key = (subject.id, extracted.predicate, document.period_end)
                    coverage_groups[coverage_key]["objects"].add(str(candidate.object_id))
                    coverage_groups[coverage_key]["evidence"][str(candidate.id)] = {
                        "candidate_id": str(candidate.id),
                        "document_version_id": version.version_id,
                        "chunk_id": chunk.chunk_id,
                    }
                    continue

                source_occurrence_entity, _ = KnowledgeEntity.objects.using(alias).get_or_create(
                    tenant_key=document.tenant_key,
                    corpus_id=document.corpus_id,
                    authority_kind="source_occurrence",
                    authority_ref=object_authority_ref,
                    defaults={
                        "entity_type": object_type,
                        "canonical_name": extracted.object_name,
                        "graph_eligible": False,
                        "review_status": GraphReviewStatus.PENDING,
                        "metadata": {"requires_identity_review": True},
                    },
                )
                source_occurrence_entity = (
                    KnowledgeEntity.objects.using(alias)
                    .select_for_update()
                    .get(pk=source_occurrence_entity.pk)
                )
                try:
                    object_entity = resolve_reviewed_source_occurrence(
                        source_occurrence_entity,
                        database_alias=alias,
                    )
                except GraphIdentityResolutionError as exc:
                    raise CommandError(f"{exc.code}: {exc}") from exc
                KnowledgeEntityAlias.objects.using(alias).get_or_create(
                    entity=source_occurrence_entity,
                    alias_normalized=fold_text(extracted.object_name),
                    language="vi",
                    defaults={
                        "alias": extracted.object_name,
                        "alias_type": "source_name",
                        "source": version.version_id,
                        "review_status": GraphReviewStatus.PENDING,
                    },
                )
                mention, _ = KnowledgeEntityMention.objects.using(alias).get_or_create(
                    entity=source_occurrence_entity,
                    chunk=chunk,
                    raw_text=extracted.object_name,
                    normalized_text=fold_text(extracted.object_name),
                    extraction_method="deterministic_table",
                    extraction_version=DETERMINISTIC_EXTRACTOR_VERSION,
                    defaults={
                        "source_locator": chunk.section_path,
                        "confidence": extracted.confidence,
                        "review_status": GraphReviewStatus.PENDING,
                    },
                )
                del mention
                candidate, created = KnowledgeRelationCandidate.objects.using(alias).get_or_create(
                    tenant_key=document.tenant_key,
                    corpus_id=document.corpus_id,
                    subject=subject,
                    predicate=extracted.predicate,
                    object=object_entity,
                    source_version=version,
                    defaults={
                        "source_chunk": chunk,
                        "reporting_period_end": document.period_end,
                        "valid_from": valid_from,
                        "valid_to": valid_to,
                        "known_as_of": metadata.get("official_published_at") or metadata.get("known_as_of"),
                        "attributes": {**extracted.attributes, "raw_line": extracted.raw_line},
                        "extraction_method": "deterministic_table",
                        "extraction_version": DETERMINISTIC_EXTRACTOR_VERSION,
                        "confidence": extracted.confidence,
                        "graph_eligible": False,
                        "ineligibility_code": "review_required",
                        "review_status": GraphReviewStatus.PENDING,
                        "access_policy_key": "rights-pending",
                    },
                )
                created_candidates += int(created)
                coverage_key = (subject.id, extracted.predicate, document.period_end)
                coverage_groups[coverage_key]["objects"].add(str(object_entity.id))
                coverage_groups[coverage_key]["evidence"][str(candidate.id)] = {
                    "candidate_id": str(candidate.id),
                    "document_version_id": version.version_id,
                    "chunk_id": chunk.chunk_id,
                }
            for (subject_id, predicate, period_end), values in coverage_groups.items():
                coverage, created = KnowledgeRelationSetCoverage.objects.using(alias).get_or_create(
                    tenant_key=rows[0][0].tenant_key,
                    corpus_id=rows[0][0].corpus_id,
                    subject_id=subject_id,
                    predicate=predicate,
                    reporting_period_end=period_end,
                    defaults={
                        "extracted_cardinality": len(values["objects"]),
                        "expected_cardinality": None,
                        "completeness_status": GraphCompletenessStatus.PARTIAL,
                        "review_status": GraphReviewStatus.PENDING,
                        "evidence": list(values["evidence"].values()),
                    },
                )
                if created:
                    continue
                extracted_cardinality = len(values["objects"])
                terminal = (
                    coverage.review_status in {GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED}
                    or coverage.completeness_status
                    in {GraphCompletenessStatus.COMPLETE, GraphCompletenessStatus.REJECTED}
                )
                if terminal:
                    evidence_matches = coverage_evidence_matches(
                        coverage.evidence,
                        list(values["evidence"].values()),
                    )
                    cardinality_matches = (
                        coverage.extracted_cardinality == extracted_cardinality
                        and (
                            coverage.review_status != GraphReviewStatus.ACCEPTED
                            or coverage.expected_cardinality == extracted_cardinality
                        )
                    )
                    if not evidence_matches or not cardinality_matches:
                        raise CommandError(
                            "terminal coverage evidence drift detected for "
                            f"{predicate}/{period_end}; reconcile and review the relation set before restaging"
                        )
                    # A repeated stage may verify a terminal receipt, never
                    # downgrade it or replace its source/version/chunk bindings.
                    continue
                coverage.extracted_cardinality = extracted_cardinality
                coverage.expected_cardinality = None
                coverage.completeness_status = GraphCompletenessStatus.PARTIAL
                coverage.review_status = GraphReviewStatus.PENDING
                coverage.evidence = list(values["evidence"].values())
                coverage.save(
                    using=alias,
                    update_fields=[
                        "extracted_cardinality",
                        "expected_cardinality",
                        "completeness_status",
                        "review_status",
                        "evidence",
                    ],
                )
        return created_candidates
