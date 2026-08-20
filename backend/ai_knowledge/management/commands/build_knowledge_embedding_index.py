from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository
from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.models import (
    AcceptanceStatus,
    KnowledgeChunk,
    KnowledgeChunkEmbedding,
    KnowledgeDocumentVersion,
    KnowledgeEmbeddingIndex,
)


SAFE_DATABASE_RE = re.compile(r"^[a-zA-Z0-9_]+$")


def canonical_sha256(payload: dict) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class Command(BaseCommand):
    help = "Build one immutable BGE-M3 pgvector staging generation; never activates it."

    def add_arguments(self, parser):
        parser.add_argument("--manifest", type=Path, required=True)
        parser.add_argument("--model", default="bge_m3")
        parser.add_argument("--index-id", required=True)
        parser.add_argument("--tenant-key", default="public")
        parser.add_argument("--corpus-id", default="vn100-r2-pilot")
        parser.add_argument("--cache-dir", type=Path, required=True)
        parser.add_argument("--checkpoint-size", type=int, default=128)
        parser.add_argument(
            "--source-mode",
            choices=("eligible", "staged"),
            default="eligible",
        )
        parser.add_argument(
            "--offline-candidate-only",
            action="store_true",
            help="Required for staged sources; never changes lifecycle or acceptance.",
        )
        parser.add_argument(
            "--reuse-database",
            help="Same-cluster database containing a compatible immutable index.",
        )
        parser.add_argument("--reuse-index-id")

    def handle(self, *args, **options):
        manifest_path = options["manifest"].resolve()
        bakeoff = json.loads(manifest_path.read_text(encoding="utf-8"))
        model_key = options["model"]
        if model_key != "bge_m3":
            raise CommandError("The current VectorField generation is explicitly BGE-M3/1024 only")
        model_spec = bakeoff["models"][model_key]
        common = bakeoff["common"]
        if model_spec["expected_dimension"] != 1024:
            raise CommandError("BGE staging generation requires 1024 dimensions")

        filters = RetrievalFilter(options["tenant_key"], options["corpus_id"])
        source_mode = options["source_mode"]
        if source_mode == "staged":
            database_name = str(settings.DATABASES["default"]["NAME"])
            if not options["offline_candidate_only"]:
                raise CommandError(
                    "--source-mode staged requires --offline-candidate-only"
                )
            if not any(
                marker in database_name.casefold()
                for marker in ("candidate", "staging", "eval", "simulation")
            ):
                raise CommandError(
                    "staged embedding source requires an isolated candidate/staging/eval database"
                )
            chunks = list(
                KnowledgeChunk.objects.select_related("version__document")
                .filter(
                    version__lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                    version__mechanical_acceptance=AcceptanceStatus.ACCEPTED,
                    version__retrieval_acceptance=AcceptanceStatus.PENDING,
                    version__answer_acceptance=AcceptanceStatus.PENDING,
                    version__is_active=False,
                    version__document__tenant_key=filters.tenant_key,
                    version__document__corpus_id=filters.corpus_id,
                    searchable=False,
                )
                .order_by("chunk_id")
            )
        else:
            chunks = list(
                DjangoKnowledgeSearchRepository._eligible_queryset(filters).order_by(
                    "chunk_id"
                )
            )
        if not chunks:
            raise CommandError(f"No {source_mode} source chunks found")
        source_versions = sorted(
            {
                (
                    chunk.version.version_id,
                    chunk.version.content_sha256,
                    chunk.version.chunker_version,
                )
                for chunk in chunks
            }
        )
        resolved_manifest = {
            "schema": "ai-knowledge-embedding-index/v1",
            "source_bakeoff_id": bakeoff["bakeoff_id"],
            "model_key": model_key,
            "model": model_spec,
            "preprocessing": common,
            "tenant_key": filters.tenant_key,
            "corpus_id": filters.corpus_id,
            "source_mode": source_mode,
            "offline_candidate_only": source_mode == "staged",
            "source_versions": [
                {"version_id": version_id, "content_sha256": content_hash, "chunker_version": chunker}
                for version_id, content_hash, chunker in source_versions
            ],
            "chunk_count": len(chunks),
        }
        digest = canonical_sha256(resolved_manifest)
        index, created = KnowledgeEmbeddingIndex.objects.get_or_create(
            index_id=options["index_id"],
            defaults={
                "tenant_key": filters.tenant_key,
                "corpus_id": filters.corpus_id,
                "manifest_sha256": digest,
                "manifest": resolved_manifest,
                "model_id": model_spec["model_id"],
                "model_revision": model_spec["revision"],
                "dimension": 1024,
                "distance_metric": "cosine",
                "status": KnowledgeEmbeddingIndex.Status.BUILDING,
                "expected_chunk_count": len(chunks),
            },
        )
        if not created and index.manifest_sha256 != digest:
            raise CommandError("index_id already exists with a different immutable manifest")
        if index.status == KnowledgeEmbeddingIndex.Status.STAGED and index.embedded_chunk_count == len(chunks):
            self.stdout.write(self.style.SUCCESS(f"No-op: {index.index_id} already staged with {len(chunks)} vectors"))
            return
        if index.status not in {KnowledgeEmbeddingIndex.Status.BUILDING, KnowledgeEmbeddingIndex.Status.FAILED}:
            raise CommandError(f"Cannot rebuild index in status={index.status}")

        try:
            reuse_database = str(options.get("reuse_database") or "")
            reuse_index_id = str(options.get("reuse_index_id") or "")
            if bool(reuse_database) != bool(reuse_index_id):
                raise CommandError(
                    "--reuse-database and --reuse-index-id must be provided together"
                )
            reused = 0
            if reuse_database:
                reused = self._reuse_embeddings(
                    index=index,
                    source_database=reuse_database,
                    source_index_id=reuse_index_id,
                    target_manifest=resolved_manifest,
                    tenant_key=filters.tenant_key,
                    corpus_id=filters.corpus_id,
                    source_mode=source_mode,
                )
                index.refresh_from_db()

            chunk_by_id = {chunk.chunk_id: chunk for chunk in chunks}
            existing = {
                row.chunk_id: row.content_sha256
                for row in KnowledgeChunkEmbedding.objects.filter(index=index).only(
                    "chunk_id", "content_sha256"
                )
            }
            invalid_ids = [
                chunk_id
                for chunk_id, content_hash in existing.items()
                if chunk_id not in chunk_by_id
                or chunk_by_id[chunk_id].content_sha256 != content_hash
            ]
            if invalid_ids:
                KnowledgeChunkEmbedding.objects.filter(
                    index=index,
                    chunk_id__in=invalid_ids,
                ).delete()
                for chunk_id in invalid_ids:
                    existing.pop(chunk_id, None)

            missing = [chunk for chunk in chunks if chunk.chunk_id not in existing]
            load_seconds = 0.0
            encode_seconds = float(index.build_metrics.get("encode_seconds", 0.0))
            sentence_transformers_version = ""
            transformers_version = ""
            torch_version = ""
            if missing:
                from sentence_transformers import SentenceTransformer
                import sentence_transformers
                import torch
                import transformers

                load_started = time.perf_counter()
                model = SentenceTransformer(
                    model_spec["model_id"],
                    revision=model_spec["revision"],
                    trust_remote_code=model_spec["trust_remote_code"],
                    cache_folder=str(options["cache_dir"].resolve()),
                    device=common["device"],
                )
                model.max_seq_length = common["max_sequence_length"]
                load_seconds = time.perf_counter() - load_started
                if model.get_sentence_embedding_dimension() != 1024:
                    raise RuntimeError(
                        "Loaded model does not produce 1024-dimensional embeddings"
                    )
                sentence_transformers_version = sentence_transformers.__version__
                transformers_version = transformers.__version__
                torch_version = torch.__version__
            checkpoint_size = max(1, min(int(options["checkpoint_size"]), 1024))
            for offset in range(0, len(missing), checkpoint_size):
                batch = missing[offset : offset + checkpoint_size]
                encode_started = time.perf_counter()
                vectors = model.encode(
                    [common["document_prefix"] + chunk.content for chunk in batch],
                    batch_size=model_spec["batch_size"],
                    convert_to_numpy=True,
                    normalize_embeddings=common["normalize_embeddings"],
                    show_progress_bar=False,
                )
                encode_seconds += time.perf_counter() - encode_started
                rows = [
                    KnowledgeChunkEmbedding(
                        index=index,
                        chunk=chunk,
                        content_sha256=chunk.content_sha256,
                        embedding=vector.tolist(),
                    )
                    for chunk, vector in zip(batch, vectors, strict=True)
                ]
                with transaction.atomic():
                    locked = KnowledgeEmbeddingIndex.objects.select_for_update().get(
                        pk=index.pk
                    )
                    if locked.manifest_sha256 != digest:
                        raise RuntimeError("Embedding manifest changed while building")
                    KnowledgeChunkEmbedding.objects.bulk_create(rows, batch_size=25)
                    completed = locked.embeddings.count()
                    locked.status = KnowledgeEmbeddingIndex.Status.BUILDING
                    locked.embedded_chunk_count = completed
                    locked.error_message = ""
                    locked.build_metrics = {
                        **locked.build_metrics,
                        "load_seconds": round(load_seconds, 3),
                        "encode_seconds": round(encode_seconds, 3),
                        "checkpoint_size": checkpoint_size,
                        "checkpointed": True,
                        "reused_embeddings": reused,
                    }
                    locked.save(
                        update_fields=[
                            "status",
                            "embedded_chunk_count",
                            "error_message",
                            "build_metrics",
                        ]
                    )
                self.stdout.write(f"Embedded {completed}/{len(chunks)} chunks")

            with transaction.atomic():
                locked = KnowledgeEmbeddingIndex.objects.select_for_update().get(
                    pk=index.pk
                )
                completed = locked.embeddings.count()
                if completed != len(chunks):
                    raise RuntimeError(
                        f"Embedding checkpoint count mismatch: {completed}/{len(chunks)}"
                    )
                locked.status = KnowledgeEmbeddingIndex.Status.STAGED
                locked.embedded_chunk_count = completed
                locked.staged_at = timezone.now()
                locked.error_message = ""
                locked.build_metrics = {
                    **locked.build_metrics,
                    "load_seconds": round(load_seconds, 3),
                    "encode_seconds": round(encode_seconds, 3),
                    "chunks_per_second": (
                        round((completed - reused) / encode_seconds, 3)
                        if encode_seconds
                        else 0.0
                    ),
                    "sentence_transformers": sentence_transformers_version
                    or locked.build_metrics.get("sentence_transformers", ""),
                    "transformers": transformers_version
                    or locked.build_metrics.get("transformers", ""),
                    "torch": torch_version
                    or locked.build_metrics.get("torch", ""),
                    "checkpoint_size": checkpoint_size,
                    "checkpointed": True,
                    "reused_embeddings": reused,
                    "encoded_embeddings": completed - reused,
                }
                locked.save(
                    update_fields=[
                        "status",
                        "embedded_chunk_count",
                        "staged_at",
                        "error_message",
                        "build_metrics",
                    ]
                )
        except Exception as exc:
            KnowledgeEmbeddingIndex.objects.filter(pk=index.pk).update(
                status=KnowledgeEmbeddingIndex.Status.FAILED,
                error_message=str(exc)[:500],
            )
            raise
        self.stdout.write(
            self.style.SUCCESS(
                json.dumps(
                    {
                        "index_id": index.index_id,
                        "manifest_sha256": digest,
                        "status": "staged",
                        "chunks": len(chunks),
                        "encode_seconds": round(encode_seconds, 3),
                    }
                )
            )
        )

    def _reuse_embeddings(
        self,
        *,
        index: KnowledgeEmbeddingIndex,
        source_database: str,
        source_index_id: str,
        target_manifest: dict,
        tenant_key: str,
        corpus_id: str,
        source_mode: str,
    ) -> int:
        if not SAFE_DATABASE_RE.fullmatch(source_database):
            raise CommandError("unsafe --reuse-database")
        if source_database == settings.DATABASES["default"]["NAME"]:
            raise CommandError("reuse database must differ from target database")
        try:
            import psycopg
        except ImportError as exc:
            raise CommandError("psycopg is required for cross-database reuse") from exc

        database = settings.DATABASES["default"]
        source_connection = psycopg.connect(
            dbname=source_database,
            user=database["USER"],
            password=database["PASSWORD"],
            host=database["HOST"],
            port=database["PORT"],
        )
        try:
            with source_connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT model_id, model_revision, dimension, distance_metric,
                           manifest, status
                    FROM ai_knowledge_embedding_indexes
                    WHERE index_id = %s
                    """,
                    (source_index_id,),
                )
                source = cursor.fetchone()
            if source is None:
                raise CommandError(f"reuse index not found: {source_index_id}")
            (
                model_id,
                model_revision,
                dimension,
                distance_metric,
                source_manifest,
                status,
            ) = source
            target_model = target_manifest["model"]
            if status not in {"staged", "active"}:
                raise CommandError(f"reuse index status is not immutable: {status}")
            if (
                model_id != target_model["model_id"]
                or model_revision != target_model["revision"]
                or dimension != target_model["expected_dimension"]
                or distance_metric != "cosine"
                or source_manifest.get("preprocessing")
                != target_manifest.get("preprocessing")
            ):
                raise CommandError("reuse index model/preprocessing is incompatible")

            with transaction.atomic():
                connection.ensure_connection()
                raw_target = connection.connection
                with raw_target.cursor() as target_cursor:
                    target_cursor.execute(
                        """
                        CREATE TEMP TABLE tmp_reused_embeddings (
                            content_sha256 varchar(64) PRIMARY KEY,
                            embedding_text text NOT NULL
                        ) ON COMMIT DROP
                        """
                    )
                    with source_connection.cursor(name="reuse_embeddings") as source_cursor:
                        source_cursor.itersize = 256
                        source_cursor.execute(
                            """
                            SELECT DISTINCT ON (e.content_sha256)
                                   e.content_sha256, e.embedding::text
                            FROM ai_knowledge_chunk_embeddings e
                            JOIN ai_knowledge_embedding_indexes i
                              ON i.id = e.index_id
                            WHERE i.index_id = %s
                            ORDER BY e.content_sha256, e.id
                            """,
                            (source_index_id,),
                        )
                        with target_cursor.copy(
                            """
                            COPY tmp_reused_embeddings
                                 (content_sha256, embedding_text)
                            FROM STDIN
                            """
                        ) as copy:
                            for row in source_cursor:
                                copy.write_row(row)
                    lifecycle = (
                        KnowledgeDocumentVersion.Lifecycle.STAGED
                        if source_mode == "staged"
                        else KnowledgeDocumentVersion.Lifecycle.PUBLISHED
                    )
                    target_cursor.execute(
                        """
                        INSERT INTO ai_knowledge_chunk_embeddings
                            (index_id, chunk_id, content_sha256, embedding, created_at)
                        SELECT %s, c.chunk_id, c.content_sha256,
                               r.embedding_text::vector, now()
                        FROM tmp_reused_embeddings r
                        JOIN ai_knowledge_chunks c
                          ON c.content_sha256 = r.content_sha256
                        JOIN ai_knowledge_document_versions v
                          ON v.id = c.version_id
                        JOIN ai_knowledge_documents d
                          ON d.id = v.document_id
                        WHERE d.tenant_key = %s
                          AND d.corpus_id = %s
                          AND v.lifecycle = %s
                        ON CONFLICT (index_id, chunk_id) DO NOTHING
                        """,
                        (index.pk, tenant_key, corpus_id, lifecycle),
                    )
                    target_cursor.execute(
                        """
                        SELECT count(*)
                        FROM ai_knowledge_chunk_embeddings e
                        JOIN tmp_reused_embeddings r
                          ON r.content_sha256 = e.content_sha256
                        WHERE e.index_id = %s
                        """,
                        (index.pk,),
                    )
                    reused = int(target_cursor.fetchone()[0])
                locked = KnowledgeEmbeddingIndex.objects.select_for_update().get(
                    pk=index.pk
                )
                locked.embedded_chunk_count = reused
                locked.build_metrics = {
                    **locked.build_metrics,
                    "reuse_database": source_database,
                    "reuse_index_id": source_index_id,
                    "reused_embeddings": reused,
                    "reuse_match": "content_sha256",
                }
                locked.error_message = ""
                locked.save(
                    update_fields=[
                        "embedded_chunk_count",
                        "build_metrics",
                        "error_message",
                    ]
                )
            self.stdout.write(
                f"Reused {reused} embeddings from {source_database}/{source_index_id}"
            )
            return reused
        finally:
            source_connection.close()
