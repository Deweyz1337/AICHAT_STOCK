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
