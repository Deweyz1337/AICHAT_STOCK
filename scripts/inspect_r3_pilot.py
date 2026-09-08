"""Read-only source/candidate inspection for the local R3 pilot."""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_chat_r2_e2e")
import django
django.setup()

from ai_knowledge.models import KnowledgeGraphRelease, KnowledgeRelationCandidate, KnowledgeDocumentVersion, KnowledgeChunk

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--ticker", default="FRT")
parser.add_argument("--chunk")
args = parser.parse_args()
alias = "knowledge"
if args.chunk:
    chunk = KnowledgeChunk.objects.using(alias).get(chunk_id=args.chunk)
    print(json.dumps({"chunk": chunk.chunk_id, "content": chunk.content}, ensure_ascii=True))
    raise SystemExit(0)
print(json.dumps({"releases": list(KnowledgeGraphRelease.objects.using(alias).values(
    "release_id", "status", "relation_count", "evidence_count"))}, default=str))
rows = KnowledgeRelationCandidate.objects.using(alias).filter(
    source_version__document__ticker=args.ticker
).select_related("object", "source_version", "source_chunk").order_by("reporting_period_end", "predicate", "object__canonical_name")
chunks = {}
for row in rows:
    print(json.dumps({"id": str(row.id), "name": row.object.canonical_name,
        "predicate": row.predicate, "period": str(row.reporting_period_end),
        "review": row.review_status, "eligible": row.graph_eligible,
        "version": row.source_version.version_id, "chunk": row.source_chunk.chunk_id,
        "attributes": row.attributes}, ensure_ascii=True))
    chunks[row.source_chunk.chunk_id] = row.source_chunk.content
for chunk_id, content in chunks.items():
    print(json.dumps({"chunk": chunk_id, "content": content}, ensure_ascii=True))
for version in KnowledgeDocumentVersion.objects.using(alias).filter(document__ticker=args.ticker, is_active=True):
    metadata = version.source_metadata or {}
    print(json.dumps({"version": version.version_id, "file": version.source_file,
        "metadata": {key: value for key, value in metadata.items()
                     if any(term in key.lower() for term in ("url", "publish", "tax", "right", "known", "company"))}}, ensure_ascii=True, default=str))
