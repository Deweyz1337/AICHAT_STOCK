from __future__ import annotations

import uuid

from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.db.models import Q
from pgvector.django import VectorField


class AcceptanceStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"


class KnowledgeDocument(models.Model):
    """Logical financial document identity; content lives in immutable versions."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant_key = models.CharField(max_length=64, default="public", db_index=True)
    corpus_id = models.CharField(max_length=96, db_index=True)
    ticker = models.CharField(max_length=16, db_index=True)
    period_end = models.DateField(db_index=True)
    report_type = models.CharField(max_length=64)
    consolidated = models.BooleanField()
    language = models.CharField(max_length=16, default="vi")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_knowledge_documents"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_key", "corpus_id", "ticker", "period_end", "report_type", "consolidated"],
                name="uniq_ai_kn_document_identity",
            )
        ]
        indexes = [
            models.Index(fields=["tenant_key", "corpus_id", "ticker", "-period_end"], name="ai_kn_doc_lookup_idx")
        ]


class KnowledgeDocumentVersion(models.Model):
    class Lifecycle(models.TextChoices):
        RECEIVED = "received", "Received"
        VALIDATING = "validating", "Validating"
        NORMALIZED = "normalized", "Normalized"
        CHUNKED = "chunked", "Chunked"
        STAGED = "staged", "Staged"
        PUBLISHED = "published", "Published"
        REJECTED = "rejected", "Rejected"
        FAILED = "failed", "Failed"
        QUARANTINED = "quarantined", "Quarantined"
        SUPERSEDED = "superseded", "Superseded"
        DELETED = "deleted", "Deleted"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(KnowledgeDocument, on_delete=models.PROTECT, related_name="versions")
    version_id = models.CharField(max_length=71, unique=True)
    source_sha256 = models.CharField(max_length=64)
    content_sha256 = models.CharField(max_length=64)
    source_uri = models.CharField(max_length=1000)
    source_file = models.CharField(max_length=260)
    source_metadata = models.JSONField(default=dict, blank=True)
    page_count = models.PositiveIntegerField()
    parser_version = models.CharField(max_length=40)
    normalizer_version = models.CharField(max_length=40)
    chunker_version = models.CharField(max_length=40)
    lifecycle = models.CharField(max_length=24, choices=Lifecycle.choices, default=Lifecycle.RECEIVED, db_index=True)
    mechanical_acceptance = models.CharField(max_length=16, choices=AcceptanceStatus.choices, default=AcceptanceStatus.PENDING)
    retrieval_acceptance = models.CharField(max_length=16, choices=AcceptanceStatus.choices, default=AcceptanceStatus.PENDING)
    answer_acceptance = models.CharField(max_length=16, choices=AcceptanceStatus.choices, default=AcceptanceStatus.PENDING)
    is_active = models.BooleanField(default=False, db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_document_versions"
        constraints = [
            models.UniqueConstraint(fields=["document", "source_sha256"], name="uniq_ai_kn_doc_source_hash"),
            models.UniqueConstraint(
                fields=["document"], condition=Q(is_active=True), name="uniq_ai_kn_active_version"
            ),
            models.CheckConstraint(
                condition=Q(is_active=False) | Q(lifecycle="published"), name="ai_kn_active_is_published"
            ),
        ]
        indexes = [
            models.Index(fields=["document", "-created_at"], name="ai_kn_version_doc_idx"),
            models.Index(fields=["lifecycle", "mechanical_acceptance", "retrieval_acceptance"], name="ai_kn_version_gate_idx"),
        ]


class KnowledgeChunk(models.Model):
    """Version-owned source evidence; embeddings live in versioned index generations."""

    chunk_id = models.CharField(max_length=64, primary_key=True)
    version = models.ForeignKey(KnowledgeDocumentVersion, on_delete=models.CASCADE, related_name="chunks")
    ordinal = models.PositiveIntegerField()
    page_start = models.PositiveIntegerField(null=True, blank=True)
    page_end = models.PositiveIntegerField(null=True, blank=True)
    section_path = models.CharField(max_length=500, blank=True, default="")
    section_type = models.CharField(max_length=48, default="document_page")
    language = models.CharField(max_length=16, default="vi")
    content = models.TextField()
    content_sha256 = models.CharField(max_length=64)
    search_vector = SearchVectorField(null=True, editable=False)
    metadata = models.JSONField(default=dict, blank=True)
    searchable = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_chunks"
        constraints = [
            models.UniqueConstraint(fields=["version", "ordinal"], name="uniq_ai_kn_chunk_ordinal")
        ]
        indexes = [
            models.Index(fields=["version", "searchable", "ordinal"], name="ai_kn_chunk_search_idx"),
            GinIndex(fields=["search_vector"], name="ai_kn_chunk_fts_gin"),
        ]
        ordering = ["ordinal"]


class KnowledgeIngestionJob(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        NOOP = "noop", "No-op"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant_key = models.CharField(max_length=64, default="public")
    corpus_id = models.CharField(max_length=96)
    idempotency_key = models.CharField(max_length=160)
    source_uri = models.CharField(max_length=1000)
    requested_sha256 = models.CharField(max_length=64, blank=True, default="")
    version = models.ForeignKey(
        KnowledgeDocumentVersion, on_delete=models.SET_NULL, null=True, blank=True, related_name="ingestion_jobs"
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RUNNING, db_index=True)
    details = models.JSONField(default=dict, blank=True)
    error_code = models.CharField(max_length=64, blank=True, default="")
    error_message = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ai_knowledge_ingestion_jobs"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_key", "corpus_id", "idempotency_key"], name="uniq_ai_kn_job_idempotency"
            )
        ]
        indexes = [models.Index(fields=["status", "-created_at"], name="ai_kn_job_status_idx")]


class KnowledgeReviewDecision(models.Model):
    """Append-only reviewer evidence for retrieval and answer gates."""

    class Gate(models.TextChoices):
        RETRIEVAL = "retrieval", "Retrieval"
        ANSWER = "answer", "Answer"

    class Decision(models.TextChoices):
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(
        KnowledgeDocumentVersion,
        on_delete=models.PROTECT,
        related_name="review_decisions",
    )
    gate = models.CharField(max_length=16, choices=Gate.choices)
    decision = models.CharField(max_length=16, choices=Decision.choices)
    reviewer_id = models.CharField(max_length=128)
    artifact_path = models.CharField(max_length=1000)
    artifact_sha256 = models.CharField(max_length=64)
    artifact_schema = models.CharField(max_length=160, blank=True, default="")
    reason = models.CharField(max_length=1000)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_review_decisions"
        indexes = [
            models.Index(fields=["version", "gate", "-created_at"], name="ai_kn_review_gate_idx"),
            models.Index(fields=["reviewer_id", "-created_at"], name="ai_kn_review_actor_idx"),
        ]


class KnowledgeEmbeddingIndex(models.Model):
    """Immutable embedding generation manifest and publication pointer."""

    class Status(models.TextChoices):
        BUILDING = "building", "Building"
        STAGED = "staged", "Staged"
        ACTIVE = "active", "Active"
        FAILED = "failed", "Failed"
        RETIRED = "retired", "Retired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    index_id = models.CharField(max_length=96, unique=True)
    tenant_key = models.CharField(max_length=64, default="public")
    corpus_id = models.CharField(max_length=96)
    manifest_sha256 = models.CharField(max_length=64, unique=True)
    manifest = models.JSONField()
    model_id = models.CharField(max_length=160)
    model_revision = models.CharField(max_length=64)
    dimension = models.PositiveIntegerField()
    distance_metric = models.CharField(max_length=24, default="cosine")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.BUILDING, db_index=True)
    expected_chunk_count = models.PositiveIntegerField(default=0)
    embedded_chunk_count = models.PositiveIntegerField(default=0)
    build_metrics = models.JSONField(default=dict, blank=True)
    error_message = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    staged_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ai_knowledge_embedding_indexes"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_key", "corpus_id"],
                condition=Q(status="active"),
                name="uniq_ai_kn_active_embedding_index",
            ),
            models.CheckConstraint(condition=Q(dimension=1024), name="ai_kn_bge_dimension_1024"),
        ]
        indexes = [
            models.Index(fields=["tenant_key", "corpus_id", "status"], name="ai_kn_emb_index_lookup")
        ]


class KnowledgeChunkEmbedding(models.Model):
    """BGE-M3 vector owned by one immutable embedding index generation."""

    id = models.BigAutoField(primary_key=True)
    index = models.ForeignKey(KnowledgeEmbeddingIndex, on_delete=models.PROTECT, related_name="embeddings")
    chunk = models.ForeignKey(KnowledgeChunk, on_delete=models.PROTECT, related_name="embeddings")
    content_sha256 = models.CharField(max_length=64)
    embedding = VectorField(dimensions=1024)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_chunk_embeddings"
        constraints = [
            models.UniqueConstraint(fields=["index", "chunk"], name="uniq_ai_kn_index_chunk_embedding")
        ]
        indexes = [models.Index(fields=["index", "chunk"], name="ai_kn_embedding_lookup")]


class GraphEntityType(models.TextChoices):
    ISSUER = "issuer", "Issuer"
    PERSON = "person", "Person"
    ORGANIZATION = "organization", "Organization"


class GraphReviewStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"


class GraphReleaseStatus(models.TextChoices):
    BUILDING = "building", "Building"
    STAGED = "staged", "Staged"
    ACTIVE = "active", "Active"
    RETIRED = "retired", "Retired"
    FAILED = "failed", "Failed"


class GraphCompletenessStatus(models.TextChoices):
    UNKNOWN = "unknown", "Unknown"
    PARTIAL = "partial", "Partial"
    COMPLETE = "complete", "Complete"
    REJECTED = "rejected", "Rejected"


class GraphPredicate(models.TextChoices):
    HAS_BOARD_MEMBER = "HAS_BOARD_MEMBER", "Has board member"
    HAS_EXECUTIVE = "HAS_EXECUTIVE", "Has executive"
    HAS_SUBSIDIARY = "HAS_SUBSIDIARY", "Has subsidiary"
    HAS_ASSOCIATE = "HAS_ASSOCIATE", "Has associate"


class GraphSourceGate(models.TextChoices):
    TEMPORAL = "temporal", "Official publication / known-as-of"
    RIGHTS = "rights", "Source rights and access"


class KnowledgeEntity(models.Model):
    """Canonical, corpus-scoped entity used only by the offline R3 pipeline."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant_key = models.CharField(max_length=64, default="public", db_index=True)
    corpus_id = models.CharField(max_length=96, db_index=True)
    entity_type = models.CharField(max_length=24, choices=GraphEntityType.choices)
    canonical_name = models.CharField(max_length=500)
    authority_kind = models.CharField(max_length=48)
    authority_ref = models.CharField(max_length=256)
    graph_eligible = models.BooleanField(default=False, db_index=True)
    review_status = models.CharField(
        max_length=16,
        choices=GraphReviewStatus.choices,
        default=GraphReviewStatus.PENDING,
        db_index=True,
    )
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_knowledge_graph_entities"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_key", "corpus_id", "authority_kind", "authority_ref"],
                name="uniq_ai_kn_graph_entity_authority",
            ),
            models.CheckConstraint(
                condition=Q(graph_eligible=False) | Q(review_status=GraphReviewStatus.ACCEPTED),
                name="ai_kn_graph_entity_eligible_reviewed",
            ),
        ]
        indexes = [
            models.Index(
                fields=["tenant_key", "corpus_id", "entity_type", "graph_eligible"],
                name="ai_kn_graph_entity_lookup",
            )
        ]


class KnowledgeEntityAlias(models.Model):
    id = models.BigAutoField(primary_key=True)
    entity = models.ForeignKey(KnowledgeEntity, on_delete=models.PROTECT, related_name="aliases")
    alias = models.CharField(max_length=500)
    alias_normalized = models.CharField(max_length=500)
    alias_type = models.CharField(max_length=32, default="source_name")
    language = models.CharField(max_length=16, default="vi")
    source = models.CharField(max_length=96, default="document_metadata")
    review_status = models.CharField(
        max_length=16,
        choices=GraphReviewStatus.choices,
        default=GraphReviewStatus.PENDING,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_entity_aliases"
        constraints = [
            models.UniqueConstraint(
                fields=["entity", "alias_normalized", "language"],
                name="uniq_ai_kn_graph_entity_alias",
            )
        ]
        indexes = [
            models.Index(fields=["alias_normalized", "review_status"], name="ai_kn_graph_alias_lookup")
        ]


class KnowledgeEntityReviewDecision(models.Model):
    """Append-only identity review evidence; entity state alone is not authority."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entity = models.ForeignKey(KnowledgeEntity, on_delete=models.PROTECT, related_name="review_decisions")
    decision = models.CharField(max_length=16, choices=GraphReviewStatus.choices)
    reviewer_id = models.CharField(max_length=128)
    authority_kind_snapshot = models.CharField(max_length=48)
    authority_ref_snapshot = models.CharField(max_length=256)
    reason_code = models.CharField(max_length=64)
    reason = models.CharField(max_length=1000)
    artifact_path = models.CharField(max_length=1000, blank=True, default="")
    artifact_sha256 = models.CharField(max_length=64, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_entity_reviews"
        constraints = [
            models.CheckConstraint(
                condition=Q(decision__in=[GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED]),
                name="ai_kn_graph_entity_review_terminal",
            )
        ]
        indexes = [models.Index(fields=["entity", "-created_at"], name="ai_kn_graph_entity_review")]


class KnowledgeGraphSourceGateDecision(models.Model):
    """Append-only temporal or rights decision for one R2 source version."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(
        KnowledgeDocumentVersion,
        on_delete=models.PROTECT,
        related_name="graph_source_gate_decisions",
    )
    gate = models.CharField(max_length=16, choices=GraphSourceGate.choices)
    decision = models.CharField(max_length=16, choices=GraphReviewStatus.choices)
    official_known_as_of = models.DateTimeField(null=True, blank=True)
    access_policy_key = models.CharField(max_length=96, blank=True, default="")
    reviewer_id = models.CharField(max_length=128)
    reason_code = models.CharField(max_length=64)
    reason = models.CharField(max_length=1000)
    artifact_path = models.CharField(max_length=1000)
    artifact_sha256 = models.CharField(max_length=64)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_source_gate_reviews"
        constraints = [
            models.CheckConstraint(
                condition=Q(decision__in=[GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED]),
                name="ai_kn_graph_source_gate_terminal",
            ),
            models.CheckConstraint(
                condition=~Q(gate=GraphSourceGate.TEMPORAL, decision=GraphReviewStatus.ACCEPTED)
                | Q(official_known_as_of__isnull=False),
                name="ai_kn_graph_temporal_accept_has_time",
            ),
            models.CheckConstraint(
                condition=~Q(gate=GraphSourceGate.RIGHTS, decision=GraphReviewStatus.ACCEPTED)
                | ~Q(access_policy_key__in=["", "rights-pending", "rights-rejected"]),
                name="ai_kn_graph_rights_accept_has_policy",
            ),
        ]
        indexes = [
            models.Index(
                fields=["version", "gate", "-created_at"],
                name="ai_kn_graph_source_gate_latest",
            )
        ]


class KnowledgeEntityMention(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entity = models.ForeignKey(
        KnowledgeEntity,
        on_delete=models.PROTECT,
        related_name="mentions",
        null=True,
        blank=True,
    )
    chunk = models.ForeignKey(KnowledgeChunk, on_delete=models.PROTECT, related_name="graph_mentions")
    raw_text = models.CharField(max_length=500)
    normalized_text = models.CharField(max_length=500)
    start_offset = models.PositiveIntegerField(null=True, blank=True)
    end_offset = models.PositiveIntegerField(null=True, blank=True)
    source_locator = models.CharField(max_length=1000, blank=True, default="")
    extraction_method = models.CharField(max_length=48)
    extraction_version = models.CharField(max_length=48)
    confidence = models.DecimalField(max_digits=5, decimal_places=4)
    review_status = models.CharField(
        max_length=16,
        choices=GraphReviewStatus.choices,
        default=GraphReviewStatus.PENDING,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_entity_mentions"
        constraints = [
            models.CheckConstraint(
                condition=Q(end_offset__isnull=True)
                | Q(start_offset__isnull=True)
                | Q(end_offset__gte=models.F("start_offset")),
                name="ai_kn_graph_mention_offset_order",
            )
        ]
        indexes = [models.Index(fields=["chunk", "review_status"], name="ai_kn_graph_mention_lookup")]


class KnowledgeRelationCandidate(models.Model):
    """Unpublished relation candidate. Chat must never query this table."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant_key = models.CharField(max_length=64, default="public", db_index=True)
    corpus_id = models.CharField(max_length=96, db_index=True)
    subject = models.ForeignKey(KnowledgeEntity, on_delete=models.PROTECT, related_name="subject_candidates")
    predicate = models.CharField(max_length=64, choices=GraphPredicate.choices, db_index=True)
    object = models.ForeignKey(KnowledgeEntity, on_delete=models.PROTECT, related_name="object_candidates")
    source_version = models.ForeignKey(
        KnowledgeDocumentVersion,
        on_delete=models.PROTECT,
        related_name="graph_relation_candidates",
    )
    source_chunk = models.ForeignKey(
        KnowledgeChunk,
        on_delete=models.PROTECT,
        related_name="graph_relation_candidates",
    )
    reporting_period_start = models.DateField(null=True, blank=True)
    reporting_period_end = models.DateField(null=True, blank=True)
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)
    known_as_of = models.DateTimeField(null=True, blank=True)
    attributes = models.JSONField(default=dict, blank=True)
    extraction_method = models.CharField(max_length=48)
    extraction_version = models.CharField(max_length=48)
    confidence = models.DecimalField(max_digits=5, decimal_places=4)
    graph_eligible = models.BooleanField(default=False, db_index=True)
    ineligibility_code = models.CharField(max_length=64, blank=True, default="")
    review_status = models.CharField(
        max_length=16,
        choices=GraphReviewStatus.choices,
        default=GraphReviewStatus.PENDING,
        db_index=True,
    )
    access_policy_key = models.CharField(max_length=96, default="rights-pending")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_relation_candidates"
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "tenant_key",
                    "corpus_id",
                    "subject",
                    "predicate",
                    "object",
                    "source_version",
                ],
                name="uniq_ai_kn_graph_relation_candidate",
            ),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_from__isnull=True) | Q(valid_to__gte=models.F("valid_from")),
                name="ai_kn_graph_candidate_valid_order",
            ),
            models.CheckConstraint(
                condition=Q(graph_eligible=False)
                | (Q(review_status=GraphReviewStatus.ACCEPTED) & Q(ineligibility_code="")),
                name="ai_kn_graph_candidate_eligible_reviewed",
            ),
            models.CheckConstraint(
                condition=Q(graph_eligible=False)
                | (
                    Q(known_as_of__isnull=False)
                    & ~Q(access_policy_key__in=["", "rights-pending", "rights-rejected"])
                ),
                name="ai_kn_graph_candidate_eligible_context",
            ),
            models.CheckConstraint(
                condition=~Q(subject=models.F("object")),
                name="ai_kn_graph_candidate_no_self_edge",
            ),
            models.CheckConstraint(
                condition=Q(predicate__in=GraphPredicate.values),
                name="ai_kn_graph_candidate_predicate",
            ),
        ]
        indexes = [
            models.Index(
                fields=["tenant_key", "corpus_id", "predicate", "review_status", "graph_eligible"],
                name="ai_kn_graph_candidate_lookup",
            )
        ]


class KnowledgeRelationReviewDecision(models.Model):
    """Append-only human/rule decision for one candidate."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate = models.ForeignKey(
        KnowledgeRelationCandidate,
        on_delete=models.PROTECT,
        related_name="review_decisions",
    )
    decision = models.CharField(max_length=16, choices=GraphReviewStatus.choices)
    reviewer_id = models.CharField(max_length=128)
    reason_code = models.CharField(max_length=64)
    reason = models.CharField(max_length=1000)
    artifact_path = models.CharField(max_length=1000, blank=True, default="")
    artifact_sha256 = models.CharField(max_length=64, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_relation_reviews"
        constraints = [
            models.CheckConstraint(
                condition=Q(decision__in=[GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED]),
                name="ai_kn_graph_review_terminal_decision",
            )
        ]
        indexes = [
            models.Index(fields=["candidate", "-created_at"], name="ai_kn_graph_review_candidate")
        ]


class KnowledgeRelationCorrection(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate = models.ForeignKey(
        KnowledgeRelationCandidate,
        on_delete=models.PROTECT,
        related_name="corrections",
    )
    field_name = models.CharField(max_length=64)
    old_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)
    actor_id = models.CharField(max_length=128)
    reason = models.CharField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_relation_corrections"
        indexes = [
            models.Index(fields=["candidate", "-created_at"], name="ai_kn_graph_corr_candidate")
        ]


class KnowledgeRelationSetCoverage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant_key = models.CharField(max_length=64, default="public", db_index=True)
    corpus_id = models.CharField(max_length=96, db_index=True)
    subject = models.ForeignKey(KnowledgeEntity, on_delete=models.PROTECT, related_name="relation_set_coverage")
    predicate = models.CharField(max_length=64, choices=GraphPredicate.choices)
    reporting_period_start = models.DateField(null=True, blank=True)
    reporting_period_end = models.DateField(null=True, blank=True)
    expected_cardinality = models.PositiveIntegerField(null=True, blank=True)
    extracted_cardinality = models.PositiveIntegerField(default=0)
    completeness_status = models.CharField(
        max_length=16,
        choices=GraphCompletenessStatus.choices,
        default=GraphCompletenessStatus.UNKNOWN,
        db_index=True,
    )
    review_status = models.CharField(
        max_length=16,
        choices=GraphReviewStatus.choices,
        default=GraphReviewStatus.PENDING,
        db_index=True,
    )
    evidence = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_relation_set_coverage"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_key", "corpus_id", "subject", "predicate", "reporting_period_end"],
                name="uniq_ai_kn_graph_relation_coverage",
                nulls_distinct=False,
            ),
            models.CheckConstraint(
                condition=~Q(completeness_status=GraphCompletenessStatus.COMPLETE)
                | Q(review_status=GraphReviewStatus.ACCEPTED),
                name="ai_kn_graph_complete_coverage_reviewed",
            ),
            models.CheckConstraint(
                condition=~Q(completeness_status=GraphCompletenessStatus.COMPLETE)
                | (
                    Q(expected_cardinality__isnull=False)
                    & Q(extracted_cardinality=models.F("expected_cardinality"))
                ),
                name="ai_kn_graph_complete_coverage_counts",
            ),
            models.CheckConstraint(
                condition=Q(predicate__in=GraphPredicate.values),
                name="ai_kn_graph_coverage_predicate",
            ),
        ]


class KnowledgeRelationSetReviewDecision(models.Model):
    """Append-only review of whether a roster/list relation set is complete."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    coverage = models.ForeignKey(
        KnowledgeRelationSetCoverage,
        on_delete=models.PROTECT,
        related_name="review_decisions",
    )
    decision = models.CharField(max_length=16, choices=GraphReviewStatus.choices)
    expected_cardinality = models.PositiveIntegerField(null=True, blank=True)
    reviewer_id = models.CharField(max_length=128)
    reason_code = models.CharField(max_length=64)
    reason = models.CharField(max_length=1000)
    artifact_path = models.CharField(max_length=1000)
    artifact_sha256 = models.CharField(max_length=64)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_relation_set_reviews"
        constraints = [
            models.CheckConstraint(
                condition=Q(decision__in=[GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED]),
                name="ai_kn_graph_set_review_terminal",
            ),
            models.CheckConstraint(
                condition=~Q(decision=GraphReviewStatus.ACCEPTED)
                | Q(expected_cardinality__isnull=False),
                name="ai_kn_graph_set_accept_has_count",
            ),
        ]
        indexes = [
            models.Index(
                fields=["coverage", "-created_at"],
                name="ai_kn_graph_set_review_latest",
            )
        ]


class KnowledgeGraphRelease(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    release_id = models.CharField(max_length=96, unique=True)
    tenant_key = models.CharField(max_length=64, default="public")
    corpus_id = models.CharField(max_length=96)
    schema_version = models.CharField(max_length=48)
    extractor_version = models.CharField(max_length=48)
    manifest_sha256 = models.CharField(max_length=64, unique=True)
    manifest = models.JSONField()
    status = models.CharField(
        max_length=16,
        choices=GraphReleaseStatus.choices,
        default=GraphReleaseStatus.BUILDING,
        db_index=True,
    )
    entity_count = models.PositiveIntegerField(default=0)
    relation_count = models.PositiveIntegerField(default=0)
    evidence_count = models.PositiveIntegerField(default=0)
    staged_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_releases"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_key", "corpus_id"],
                condition=Q(status=GraphReleaseStatus.ACTIVE),
                name="uniq_ai_kn_active_graph_release",
            )
        ]
        indexes = [
            models.Index(fields=["tenant_key", "corpus_id", "status"], name="ai_kn_graph_release_lookup")
        ]


class KnowledgeRelation(models.Model):
    """Immutable reviewed edge copied into a staged or active graph release."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    release = models.ForeignKey(KnowledgeGraphRelease, on_delete=models.PROTECT, related_name="relations")
    source_candidate = models.ForeignKey(
        KnowledgeRelationCandidate,
        on_delete=models.PROTECT,
        related_name="published_relations",
    )
    subject = models.ForeignKey(KnowledgeEntity, on_delete=models.PROTECT, related_name="subject_relations")
    predicate = models.CharField(max_length=64, choices=GraphPredicate.choices, db_index=True)
    object = models.ForeignKey(KnowledgeEntity, on_delete=models.PROTECT, related_name="object_relations")
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)
    known_as_of = models.DateTimeField(null=True, blank=True)
    reporting_period_end = models.DateField(null=True, blank=True)
    attributes = models.JSONField(default=dict, blank=True)
    access_policy_key = models.CharField(max_length=96)
    tombstoned_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_relations"
        constraints = [
            models.UniqueConstraint(
                fields=["release", "subject", "predicate", "object", "reporting_period_end"],
                name="uniq_ai_kn_graph_release_relation",
                nulls_distinct=False,
            ),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_from__isnull=True) | Q(valid_to__gte=models.F("valid_from")),
                name="ai_kn_graph_relation_valid_order",
            ),
            models.CheckConstraint(
                condition=~Q(subject=models.F("object")),
                name="ai_kn_graph_relation_no_self_edge",
            ),
            models.CheckConstraint(
                condition=Q(predicate__in=GraphPredicate.values),
                name="ai_kn_graph_relation_predicate",
            ),
        ]
        indexes = [
            models.Index(
                fields=["release", "subject", "predicate", "tombstoned_at"],
                name="ai_kn_graph_relation_lookup",
            )
        ]


class KnowledgeRelationEvidence(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    relation = models.ForeignKey(KnowledgeRelation, on_delete=models.PROTECT, related_name="evidence")
    document_version = models.ForeignKey(
        KnowledgeDocumentVersion,
        on_delete=models.PROTECT,
        related_name="graph_relation_evidence",
    )
    chunk = models.ForeignKey(KnowledgeChunk, on_delete=models.PROTECT, related_name="graph_relation_evidence")
    page_start = models.PositiveIntegerField(null=True, blank=True)
    page_end = models.PositiveIntegerField(null=True, blank=True)
    source_locator = models.CharField(max_length=1000, blank=True, default="")
    evidence_sha256 = models.CharField(max_length=64)
    access_policy_snapshot = models.JSONField(default=dict)
    revocation_ref = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_knowledge_graph_relation_evidence"
        constraints = [
            models.UniqueConstraint(
                fields=["relation", "document_version", "chunk"],
                name="uniq_ai_kn_graph_relation_evidence",
            )
        ]
        indexes = [
            models.Index(fields=["relation", "document_version"], name="ai_kn_graph_evidence_lookup")
        ]
