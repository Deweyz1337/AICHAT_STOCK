from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_knowledge_local")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

from ai_knowledge.models import KnowledgeChunk, KnowledgeDocumentVersion  # noqa: E402


def _canonical_sha256(rows: list[dict]) -> str:
    encoded = json.dumps(
        rows,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--embedding-manifest",
        type=Path,
        required=True,
    )
    parser.add_argument(
        "--source-audit-manifest",
        type=Path,
        default=REPO_ROOT
        / "contracts"
        / "ai_knowledge"
        / "v1"
        / "vn100_full_corpus_audit_batches.v1.json",
    )
    args = parser.parse_args()

    versions = list(
        KnowledgeDocumentVersion.objects.filter(
            document__tenant_key="public",
            document__corpus_id=args.corpus_id,
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
        )
        .select_related("document")
        .order_by("version_id")
    )
    version_rows = [
        {
            "version_id": row.version_id,
            "source_sha256": row.source_sha256,
            "content_sha256": row.content_sha256,
            "ticker": row.document.ticker,
            "period_end": row.document.period_end.isoformat(),
            "report_type": row.document.report_type,
            "consolidated": row.document.consolidated,
            "parser_version": row.parser_version,
            "normalizer_version": row.normalizer_version,
            "chunker_version": row.chunker_version,
        }
        for row in versions
    ]
    chunks = list(
        KnowledgeChunk.objects.filter(
            version__document__tenant_key="public",
            version__document__corpus_id=args.corpus_id,
            version__lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
        )
        .values(
            "chunk_id",
            "content_sha256",
            "section_type",
            "version__version_id",
        )
        .order_by("chunk_id")
    )
    chunk_rows = [
        {
            "chunk_id": row["chunk_id"],
            "content_sha256": row["content_sha256"],
            "section_type": row["section_type"],
            "version_id": row["version__version_id"],
        }
        for row in chunks
    ]
    section_counts = Counter(row["section_type"] for row in chunk_rows)
    report = {
        "schema": "ai-knowledge-r2-corpus-freeze/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "offline_preproduction_candidate",
        "promotion_eligible": False,
        "database": settings.DATABASES["default"]["NAME"],
        "tenant_key": "public",
        "corpus_id": args.corpus_id,
        "document_version_count": len(version_rows),
        "chunk_count": len(chunk_rows),
        "section_type_counts": dict(sorted(section_counts.items())),
        "version_inventory_sha256": _canonical_sha256(version_rows),
        "chunk_inventory_sha256": _canonical_sha256(chunk_rows),
        "embedding_manifest": {
            "path": str(args.embedding_manifest),
            "sha256": _file_sha256(args.embedding_manifest),
        },
        "source_audit_manifest": {
            "path": str(args.source_audit_manifest),
            "sha256": _file_sha256(args.source_audit_manifest),
        },
        "gates": {
            "all_versions_staged": all(
                row.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
                for row in versions
            ),
            "all_mechanical_accepted": all(
                row.mechanical_acceptance == "accepted" for row in versions
            ),
            "all_retrieval_pending": all(
                row.retrieval_acceptance == "pending" for row in versions
            ),
            "all_answer_pending": all(
                row.answer_acceptance == "pending" for row in versions
            ),
            "all_inactive": all(not row.is_active for row in versions),
            "all_unsearchable": not KnowledgeChunk.objects.filter(
                version__document__tenant_key="public",
                version__document__corpus_id=args.corpus_id,
                searchable=True,
            ).exists(),
        },
        "limitations": [
            "This freeze covers the local offline candidate corpus, not production approval.",
            "Independent human review, rights, holdout and release sign-off remain separate gates.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
