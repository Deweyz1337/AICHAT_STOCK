"""Export read-only R3 candidate/source packets for manual graph review."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from uuid import UUID


EXPECTED_DB_HOST = "127.0.0.1"
EXPECTED_DB_PORT = "15434"
DEFAULT_OUTPUT_DIR = Path("output/ai_chat_eval/r3_review")
TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,15}$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--ticker", action="append", help="Ticker to export; repeat for multiple tickers.")
    selection.add_argument("--manifest", type=Path, help="R3 pilot manifest containing corpus_id and companies.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser.parse_args()


def configure_django():
    backend_dir = Path(__file__).resolve().parents[1] / "backend"
    sys.path.insert(0, str(backend_dir))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings_chat_r2_e2e"

    import django

    django.setup()
    from django.conf import settings

    for alias in ("default", "knowledge"):
        database = settings.DATABASES.get(alias)
        if database is None:
            raise RuntimeError(f"missing database alias: {alias}")
        if str(database.get("HOST")) != EXPECTED_DB_HOST or str(database.get("PORT")) != EXPECTED_DB_PORT:
            raise RuntimeError(
                f"refusing export: {alias} database must be {EXPECTED_DB_HOST}:{EXPECTED_DB_PORT}"
            )
    return "knowledge"


def load_selection(args: argparse.Namespace) -> tuple[str | None, list[dict[str, str | None]]]:
    if args.ticker:
        tickers = [str(value).upper().strip() for value in args.ticker]
        companies = [{"ticker": ticker, "diversification_bucket": None} for ticker in tickers]
        return None, companies

    path = args.manifest.resolve()
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid pilot manifest: {path}") from exc
    if manifest.get("schema") != "ai-knowledge-graph-pilot/v1":
        raise RuntimeError("unsupported pilot manifest schema")
    corpus_id = str(manifest.get("corpus_id") or "").strip()
    raw_companies = manifest.get("companies")
    if not corpus_id or not isinstance(raw_companies, list) or not raw_companies:
        raise RuntimeError("pilot manifest requires corpus_id and companies")
    companies = [
        {
            "ticker": str(company.get("ticker") or "").upper().strip(),
            "diversification_bucket": company.get("diversification_bucket"),
        }
        for company in raw_companies
        if isinstance(company, dict) and str(company.get("ticker") or "").strip()
    ]
    if not companies:
        raise RuntimeError("pilot manifest contains no tickers")
    return corpus_id, companies


def iso_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (UUID,)):
        return str(value)
    return value


def entity_payload(entity) -> dict:
    return {
        "id": str(entity.id),
        "name": entity.canonical_name,
        "entity_type": entity.entity_type,
        "review_status": entity.review_status,
        "graph_eligible": entity.graph_eligible,
        "metadata": entity.metadata or {},
    }


def document_payload(document) -> dict:
    return {
        "id": str(document.id),
        "tenant_key": document.tenant_key,
        "corpus_id": document.corpus_id,
        "ticker": document.ticker,
        "period_end": iso_value(document.period_end),
        "report_type": document.report_type,
        "consolidated": document.consolidated,
        "language": document.language,
    }


def version_payload(version) -> dict:
    return {
        "id": str(version.id),
        "version_id": version.version_id,
        "document": document_payload(version.document),
        "source_sha256": version.source_sha256,
        "content_sha256": version.content_sha256,
        "source_uri": version.source_uri,
        "source_file": version.source_file,
        "source_metadata": version.source_metadata or {},
        "page_count": version.page_count,
        "parser_version": version.parser_version,
        "normalizer_version": version.normalizer_version,
        "chunker_version": version.chunker_version,
        "lifecycle": version.lifecycle,
        "mechanical_acceptance": version.mechanical_acceptance,
        "retrieval_acceptance": version.retrieval_acceptance,
        "answer_acceptance": version.answer_acceptance,
        "is_active": version.is_active,
        "published_at": iso_value(version.published_at),
        "created_at": iso_value(version.created_at),
    }


def candidate_payload(candidate) -> dict:
    source_version = candidate.source_version
    source_chunk = candidate.source_chunk
    return {
        "id": str(candidate.id),
        "subject_id": str(candidate.subject_id),
        "subject_name": candidate.subject.canonical_name,
        "object_id": str(candidate.object_id),
        "object_name": candidate.object.canonical_name,
        "subject": entity_payload(candidate.subject),
        "object": entity_payload(candidate.object),
        "predicate": candidate.predicate,
        "period": {
            "start": iso_value(candidate.reporting_period_start),
            "end": iso_value(candidate.reporting_period_end),
        },
        "reporting_period_start": iso_value(candidate.reporting_period_start),
        "reporting_period_end": iso_value(candidate.reporting_period_end),
        "valid_from": iso_value(candidate.valid_from),
        "valid_to": iso_value(candidate.valid_to),
        "known_as_of": iso_value(candidate.known_as_of),
        "status": candidate.review_status,
        "review_status": candidate.review_status,
        "eligible": candidate.graph_eligible,
        "graph_eligible": candidate.graph_eligible,
        "ineligibility_code": candidate.ineligibility_code,
        "attributes": candidate.attributes or {},
        "extraction_method": candidate.extraction_method,
        "extraction_version": candidate.extraction_version,
        "confidence": str(candidate.confidence),
        "source_version_id": source_version.version_id,
        "source_chunk_id": source_chunk.chunk_id,
    }


def coverage_payload(coverage) -> dict:
    return {
        "id": str(coverage.id),
        "tenant_key": coverage.tenant_key,
        "corpus_id": coverage.corpus_id,
        "subject_id": str(coverage.subject_id),
        "subject_name": coverage.subject.canonical_name,
        "predicate": coverage.predicate,
        "period": {
            "start": iso_value(coverage.reporting_period_start),
            "end": iso_value(coverage.reporting_period_end),
        },
        "reporting_period_start": iso_value(coverage.reporting_period_start),
        "reporting_period_end": iso_value(coverage.reporting_period_end),
        "expected_cardinality": coverage.expected_cardinality,
        "extracted_cardinality": coverage.extracted_cardinality,
        "completeness_status": coverage.completeness_status,
        "review_status": coverage.review_status,
        "evidence": coverage.evidence or [],
        "created_at": iso_value(coverage.created_at),
    }


def chunk_payload(chunk) -> dict:
    return {
        "chunk_id": chunk.chunk_id,
        "version_id": chunk.version.version_id,
        "document_id": str(chunk.version.document_id),
        "ticker": chunk.version.document.ticker,
        "ordinal": chunk.ordinal,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "section_path": chunk.section_path,
        "section_type": chunk.section_type,
        "language": chunk.language,
        "content_sha256": chunk.content_sha256,
        "metadata": chunk.metadata or {},
        "content": chunk.content,
    }


def export_ticker(alias: str, ticker: str, corpus_id: str | None, bucket: str | None) -> dict:
    from django.db.models import Q

    from ai_knowledge.models import (
        KnowledgeChunk,
        KnowledgeDocumentVersion,
        KnowledgeRelationCandidate,
        KnowledgeRelationSetCoverage,
    )

    candidate_query = KnowledgeRelationCandidate.objects.using(alias).filter(
        source_version__document__ticker=ticker,
    )
    if corpus_id is not None:
        candidate_query = candidate_query.filter(corpus_id=corpus_id)
    candidates = list(
        candidate_query.select_related(
            "subject",
            "object",
            "source_version",
            "source_version__document",
            "source_chunk",
            "source_chunk__version",
            "source_chunk__version__document",
        ).order_by(
            "source_version__document__period_end",
            "predicate",
            "object__canonical_name",
            "id",
        )
    )

    active_version_query = KnowledgeDocumentVersion.objects.using(alias).filter(
        document__ticker=ticker,
        is_active=True,
    )
    if corpus_id is not None:
        active_version_query = active_version_query.filter(document__corpus_id=corpus_id)
    active_versions = list(
        active_version_query.select_related("document").order_by("document__period_end", "version_id")
    )

    candidate_contexts: defaultdict[tuple[str, object], set[str]] = defaultdict(set)
    for candidate in candidates:
        candidate_contexts[(candidate.corpus_id, candidate.subject_id)].add(candidate.predicate)

    coverage_query = Q(pk__in=[])
    for (candidate_corpus, subject_id), _predicates in candidate_contexts.items():
        coverage_query |= Q(corpus_id=candidate_corpus, subject_id=subject_id)
    coverages = list(
        KnowledgeRelationSetCoverage.objects.using(alias)
        .filter(coverage_query)
        .select_related("subject")
        .order_by("corpus_id", "subject_id", "reporting_period_end", "predicate", "id")
    ) if candidates else []

    chunk_ids = {candidate.source_chunk_id for candidate in candidates}
    for coverage in coverages:
        for evidence in coverage.evidence or []:
            if isinstance(evidence, dict) and evidence.get("chunk_id"):
                chunk_ids.add(str(evidence["chunk_id"]))
    chunks = list(
        KnowledgeChunk.objects.using(alias)
        .filter(chunk_id__in=chunk_ids)
        .select_related("version", "version__document")
        .order_by("version__document__period_end", "version_id", "ordinal", "chunk_id")
    ) if chunk_ids else []

    versions = {}
    for candidate in candidates:
        versions[candidate.source_version.version_id] = candidate.source_version
    for version in active_versions:
        versions[version.version_id] = version

    payload = {
        "schema": "ai-knowledge-r3-review-pack/v1",
        "read_only": True,
        "ticker": ticker,
        "diversification_bucket": bucket,
        "corpus_id": corpus_id,
        "candidate_count": len(candidates),
        "coverage_record_count": len(coverages),
        "source_version_count": len(versions),
        "active_source_version_count": sum(version.is_active for version in versions.values()),
        "source_chunk_count": len(chunks),
        "candidates": [candidate_payload(candidate) for candidate in candidates],
        "source_versions": [version_payload(version) for version in sorted(versions.values(), key=lambda item: item.version_id)],
        "source_chunks": [chunk_payload(chunk) for chunk in chunks],
        "coverage_records": [coverage_payload(coverage) for coverage in coverages],
        "missing_source_chunk_ids": sorted(chunk_ids - {chunk.chunk_id for chunk in chunks}),
        "manual_review": {
            "candidate_review_required": any(candidate.review_status != "accepted" for candidate in candidates),
            "coverage_review_required": any(coverage.review_status != "accepted" for coverage in coverages),
            "gate_approval_performed": False,
        },
    }
    return payload


def main() -> int:
    args = parse_args()
    corpus_id, companies = load_selection(args)
    for company in companies:
        ticker = str(company["ticker"] or "")
        if not TICKER_RE.fullmatch(ticker):
            raise SystemExit(f"invalid ticker: {ticker!r}")

    try:
        alias = configure_django()
        output_dir = args.output_dir.resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        summaries = []
        for company in companies:
            ticker = str(company["ticker"])
            payload = export_ticker(alias, ticker, corpus_id, company["diversification_bucket"])
            output = output_dir / f"{ticker}.json"
            output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=iso_value) + "\n", encoding="utf-8")
            summaries.append({
                "ticker": ticker,
                "output": str(output),
                "candidate_count": payload["candidate_count"],
                "coverage_record_count": payload["coverage_record_count"],
                "source_chunk_count": payload["source_chunk_count"],
            })
    except Exception as exc:
        from django.db import OperationalError

        if isinstance(exc, OperationalError):
            raise SystemExit(f"read-only export unavailable: {exc}") from exc
        raise

    print(json.dumps({"output_dir": str(output_dir), "files": summaries}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
