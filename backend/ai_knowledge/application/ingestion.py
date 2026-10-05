from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml
from django.contrib.postgres.search import SearchVector
from django.db import connection, transaction
from django.utils import timezone

from ai_knowledge.application.bctc_markdown import (
    BctcMetadataError,
    BctcPageMarker,
    CANONICAL_FILENAME_RE,
    normalize_bctc_metadata,
    parse_page_markers,
    recognize_statement_families,
    validate_reporter_tax_code,
)
from ai_knowledge.application.ports import SourceReader
from ai_knowledge.application.canonical_table_parser import (
    CanonicalFinancialTableParserV2,
    infer_document_unit,
)
from ai_knowledge.application.note_tables import (
    extract_financial_note_tables,
    segment_financial_note_table,
)
from ai_knowledge.application.reporting_profiles import detect_financial_reporting_profile
from ai_knowledge.domain.lifecycle import (
    CHUNKED,
    DELETED,
    NORMALIZED,
    PUBLISHED,
    STAGED,
    SUPERSEDED,
    VALIDATING,
    transition,
)
from ai_knowledge.models import (
    AcceptanceStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeIngestionJob,
)


PARSER_VERSION = "financial-md/v2"
NORMALIZER_VERSION = "financial-md-normalizer/v2"
CHUNKER_VERSION = "page-section/v1"
PAGE_TABLE_CHUNKER_VERSION = "page-table/v2"
SUPPORTED_CHUNKER_VERSIONS = frozenset({CHUNKER_VERSION, PAGE_TABLE_CHUNKER_VERSION})

FILENAME_RE = CANONICAL_FILENAME_RE


class IngestionError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ParsedMarkdown:
    metadata: dict[str, Any]
    body: str
    normalized_text: str
    pages: tuple[tuple[int, str], ...]
    page_markers: tuple[BctcPageMarker, ...]


@dataclass(frozen=True)
class IngestionResult:
    job: KnowledgeIngestionJob
    version: KnowledgeDocumentVersion
    created: bool


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _json_safe(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def normalize_markdown(text: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip() + "\n"


def parse_financial_markdown(raw: bytes, filename: str) -> ParsedMarkdown:
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise IngestionError("invalid_utf8", str(exc)) from exc
    if "\ufffd" in decoded:
        raise IngestionError("replacement_character", "document contains Unicode replacement characters")

    normalized = normalize_markdown(decoded)
    lines = normalized.splitlines()
    if not lines or lines[0] != "---":
        raise IngestionError("missing_frontmatter", "document must start with YAML frontmatter")
    try:
        end = lines.index("---", 1)
    except ValueError as exc:
        raise IngestionError("unclosed_frontmatter", "YAML frontmatter is not closed") from exc
    metadata = yaml.safe_load("\n".join(lines[1:end])) or {}
    if not isinstance(metadata, dict):
        raise IngestionError("invalid_frontmatter", "frontmatter must be a mapping")
    metadata = _json_safe(metadata)
    try:
        metadata = normalize_bctc_metadata(metadata, filename)
    except BctcMetadataError as exc:
        raise IngestionError(exc.code, str(exc)) from exc

    body = "\n".join(lines[end + 1 :]).strip() + "\n"
    try:
        validate_reporter_tax_code(metadata, body)
    except BctcMetadataError as exc:
        raise IngestionError(exc.code, str(exc)) from exc
    parsed_markers = parse_page_markers(body)
    matches = [item[0] for item in parsed_markers]
    markers = tuple(item[1] for item in parsed_markers)
    declared_pages = int(metadata["page_count"])
    page_numbers = [item.page for item in markers]
    if page_numbers != list(range(1, declared_pages + 1)):
        raise IngestionError("invalid_page_sequence", f"declared={declared_pages}, markers={page_numbers}")
    pages: list[tuple[int, str]] = []
    for index, marker in enumerate(matches):
        start = marker.start()
        stop = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        pages.append((markers[index].page, body[start:stop].strip() + "\n"))
    return ParsedMarkdown(metadata, body, normalized, tuple(pages), markers)


def _section_path(content: str) -> str:
    for line in content.splitlines():
        if line.startswith("#"):
            return line.lstrip("#").strip()[:500]
    return ""


def _section_type(content: str) -> str:
    statements = recognize_statement_families(content)
    if statements:
        return statements[0].family
    folded = content.casefold()
    if "kiểm toán độc lập" in folded:
        return "audit_opinion"
    if "tình hình tài chính" in folded or "cân đối kế toán" in folded:
        return "balance_sheet"
    if "kết quả hoạt động" in folded:
        return "income_statement"
    if "lưu chuyển tiền tệ" in folded:
        return "cash_flow"
    if "thuyết minh" in folded:
        return "financial_note"
    return "document_page"


def build_chunks(
    parsed: ParsedMarkdown,
    version_id: str,
    *,
    chunker_version: str = CHUNKER_VERSION,
    materialize_typed_tables_v2: bool = False,
) -> list[KnowledgeChunk]:
    if chunker_version not in SUPPORTED_CHUNKER_VERSIONS:
        raise IngestionError("unsupported_chunker_version", chunker_version)
    chunks: list[KnowledgeChunk] = []
    page_chunk_ids: dict[int, str] = {}
    language = str(parsed.metadata.get("language") or "vi")
    profile = detect_financial_reporting_profile(
        parsed.body,
        period_end=parsed.metadata.get("period_end"),
    )
    marker_by_page = {marker.page: marker for marker in parsed.page_markers}
    for ordinal, (page, content) in enumerate(parsed.pages):
        section_path = _section_path(content)
        statements = recognize_statement_families(content)
        stable_input = f"{version_id}:{page}:{section_path}:{ordinal}:{chunker_version}".encode("utf-8")
        chunk_id = _sha256(stable_input)
        page_chunk_ids[page] = chunk_id
        chunks.append(
            KnowledgeChunk(
                chunk_id=chunk_id,
                ordinal=ordinal,
                page_start=page,
                page_end=page,
                section_path=section_path,
                section_type=_section_type(content),
                language=language,
                content=content,
                content_sha256=_sha256(content.encode("utf-8")),
                metadata={
                    "page": page,
                    "chunker_version": chunker_version,
                    **marker_by_page[page].as_dict(),
                    "statement_families": [item.family for item in statements],
                    "statement_form_codes": [
                        item.form_code for item in statements if item.form_code
                    ],
                    "reporting_profile": profile.metadata(),
                },
                searchable=False,
            )
        )
    if chunker_version == PAGE_TABLE_CHUNKER_VERSION:
        tables = extract_financial_note_tables(
            parsed.pages,
            document_version_id=version_id,
            industry_profile=profile.industry_family,
        )
        ordinal = len(chunks)
        for table in tables:
            typed_table_contract = None
            if materialize_typed_tables_v2:
                typed_table_contract = CanonicalFinancialTableParserV2().parse(
                    table,
                    document_version_id=version_id,
                    ticker=str(parsed.metadata["ticker"]),
                    report_period=str(parsed.metadata["period_end"]),
                    report_type=str(parsed.metadata["report_type"]),
                    consolidated=parsed.metadata.get("consolidated"),
                    document_unit=infer_document_unit(
                        (parsed.normalized_text,)
                    ),
                ).as_dict()
            for segment in segment_financial_note_table(table):
                context = "\n".join(
                    part
                    for part in (
                        f"# {table.note_number} {table.note_title}".strip(),
                        f"## {table.table_title}".strip(),
                        f"Đơn vị: {table.unit}" if table.unit else "",
                    )
                    if part and part not in {"#", "##"}
                )
                content = f"{context}\n{segment.retrieval_markdown}".strip() + "\n"
                table_contract = {
                    "table_id": table.table_id,
                    "table_group_key": table.group_key,
                    "document_version_id": version_id,
                    "parent_page_chunk_id": page_chunk_ids[table.page_start],
                    "page_start": table.page_start,
                    "page_end": table.page_end,
                    "note_number": table.note_number,
                    "note_title": table.note_title,
                    "table_title": table.table_title,
                    "raw_markdown": table.raw_markdown,
                    "source_line_start": table.source_line_start,
                    "source_line_end": table.source_line_end,
                    "row_count": table.row_count,
                    "column_count": table.column_count,
                    "column_labels": list(table.column_labels),
                    "row_labels": list(table.row_labels),
                    "table_family": table.table_family,
                    "table_family_version": table.family_version,
                    "reporting_profile": profile.metadata(),
                    "unit": table.unit,
                    "unit_source": table.unit_source,
                    "extractor_version": table.extractor_version,
                }
                metadata = {
                    "page": table.page_start,
                    "chunker_version": chunker_version,
                    "parent_page_chunk_id": page_chunk_ids[table.page_start],
                    "raw_source_markdown": segment.raw_source_markdown,
                    "source_table_raw_sha256": _sha256(table.raw_markdown.encode("utf-8")),
                    "table_contract": table_contract,
                    "reporting_profile": profile.metadata(),
                    **table.metadata(),
                    **segment.metadata(),
                }
                if typed_table_contract is not None:
                    metadata["typed_table_contract_v2"] = typed_table_contract
                stable_input = (
                    f"{version_id}:{segment.segment_id}:{ordinal}:{chunker_version}"
                ).encode("utf-8")
                chunks.append(
                    KnowledgeChunk(
                        chunk_id=_sha256(stable_input),
                        ordinal=ordinal,
                        page_start=table.page_start,
                        page_end=table.page_end,
                        section_path=(table.note_title or table.table_title)[:500],
                        section_type="financial_note_table",
                        language=language,
                        content=content,
                        content_sha256=_sha256(content.encode("utf-8")),
                        metadata=metadata,
                        searchable=False,
                    )
                )
                ordinal += 1
    return chunks


class MarkdownIngestionService:
    def __init__(self, source_reader: SourceReader):
        self.source_reader = source_reader

    def ingest(
        self,
        source: Path,
        *,
        idempotency_key: str,
        corpus_id: str,
        tenant_key: str = "public",
        retrieval_accepted: bool = False,
        chunker_version: str = CHUNKER_VERSION,
        materialize_typed_tables_v2: bool = False,
    ) -> IngestionResult:
        if chunker_version not in SUPPORTED_CHUNKER_VERSIONS:
            raise IngestionError("unsupported_chunker_version", chunker_version)
        raw = self.source_reader.read_bytes(source)
        source_hash = _sha256(raw)
        job_identity = {"tenant_key": tenant_key, "corpus_id": corpus_id, "idempotency_key": idempotency_key}
        existing_job = KnowledgeIngestionJob.objects.filter(**job_identity).select_related("version").first()
        if existing_job and existing_job.version_id:
            return IngestionResult(existing_job, existing_job.version, False)
        job, created_job = KnowledgeIngestionJob.objects.get_or_create(
            **job_identity,
            defaults={"source_uri": str(source), "requested_sha256": source_hash},
        )
        if not created_job and job.version_id:
            return IngestionResult(job, job.version, False)

        try:
            parsed = parse_financial_markdown(raw, source.name)
            with transaction.atomic():
                document, _ = KnowledgeDocument.objects.get_or_create(
                    tenant_key=tenant_key,
                    corpus_id=corpus_id,
                    ticker=parsed.metadata["ticker"],
                    period_end=parsed.metadata["period_end"],
                    report_type=parsed.metadata["report_type"],
                    consolidated=parsed.metadata["consolidated"],
                    defaults={"language": parsed.metadata.get("language") or "vi"},
                )
                duplicate = KnowledgeDocumentVersion.objects.filter(document=document, source_sha256=source_hash).first()
                if duplicate:
                    job.version = duplicate
                    job.status = KnowledgeIngestionJob.Status.NOOP
                    job.details = {"reason": "duplicate_source_hash"}
                    job.completed_at = timezone.now()
                    job.save(update_fields=["version", "status", "details", "completed_at"])
                    return IngestionResult(job, duplicate, False)

                version = KnowledgeDocumentVersion.objects.create(
                    document=document,
                    version_id=f"sha256:{source_hash}",
                    source_sha256=source_hash,
                    content_sha256=_sha256(parsed.normalized_text.encode("utf-8")),
                    source_uri=str(source),
                    source_file=str(parsed.metadata["source_file"]),
                    source_metadata=parsed.metadata,
                    page_count=int(parsed.metadata["page_count"]),
                    parser_version=PARSER_VERSION,
                    normalizer_version=NORMALIZER_VERSION,
                    chunker_version=chunker_version,
                    mechanical_acceptance=AcceptanceStatus.ACCEPTED,
                    retrieval_acceptance=(AcceptanceStatus.ACCEPTED if retrieval_accepted else AcceptanceStatus.PENDING),
                    answer_acceptance=AcceptanceStatus.PENDING,
                )
                transition(version, VALIDATING)
                version.save(update_fields=["lifecycle"])
                transition(version, NORMALIZED)
                version.save(update_fields=["lifecycle"])
                chunks = build_chunks(
                    parsed,
                    version.version_id,
                    chunker_version=chunker_version,
                    materialize_typed_tables_v2=materialize_typed_tables_v2,
                )
                transition(version, CHUNKED)
                version.save(update_fields=["lifecycle"])
                for chunk in chunks:
                    chunk.version = version
                KnowledgeChunk.objects.bulk_create(chunks)
                if connection.vendor == "postgresql":
                    version.chunks.update(search_vector=SearchVector("content", config="simple"))
                transition(version, STAGED)
                version.save(update_fields=["lifecycle"])
                job.version = version
                job.status = KnowledgeIngestionJob.Status.SUCCEEDED
                typed_tables = {
                    contract["table_id"]: contract
                    for chunk in chunks
                    if (
                        contract := chunk.metadata.get(
                            "typed_table_contract_v2"
                        )
                    )
                }
                job.details = {
                    "chunks": len(chunks),
                    "lifecycle": STAGED,
                    "typed_tables_v2": {
                        "materialized": materialize_typed_tables_v2,
                        "count": len(typed_tables),
                        "searchable_count": sum(
                            bool(contract["searchable"])
                            for contract in typed_tables.values()
                        ),
                        "unresolved_count": sum(
                            not bool(contract["searchable"])
                            for contract in typed_tables.values()
                        ),
                    },
                }
                job.completed_at = timezone.now()
                job.save(update_fields=["version", "status", "details", "completed_at"])
                return IngestionResult(job, version, True)
        except Exception as exc:
            job.status = KnowledgeIngestionJob.Status.FAILED
            job.error_code = exc.code if isinstance(exc, IngestionError) else type(exc).__name__
            job.error_message = str(exc)[:500]
            job.completed_at = timezone.now()
            job.save(update_fields=["status", "error_code", "error_message", "completed_at"])
            raise

    @transaction.atomic
    def publish(self, version_id: str) -> KnowledgeDocumentVersion:
        version = KnowledgeDocumentVersion.objects.select_for_update().select_related("document").get(version_id=version_id)
        if version.lifecycle == PUBLISHED and version.is_active:
            return version
        if version.mechanical_acceptance != AcceptanceStatus.ACCEPTED:
            raise IngestionError("mechanical_gate_closed", version_id)
        if version.retrieval_acceptance != AcceptanceStatus.ACCEPTED:
            raise IngestionError("retrieval_gate_closed", version_id)
        if version.answer_acceptance != AcceptanceStatus.ACCEPTED:
            raise IngestionError("answer_gate_closed", version_id)
        transition(version, PUBLISHED)

        old_versions = list(
            KnowledgeDocumentVersion.objects.select_for_update().filter(document=version.document, is_active=True).exclude(pk=version.pk)
        )
        for old in old_versions:
            transition(old, SUPERSEDED)
            old.is_active = False
            old.save(update_fields=["lifecycle", "is_active"])
            old.chunks.update(searchable=False)

        version.lifecycle = PUBLISHED
        version.is_active = True
        version.published_at = timezone.now()
        version.save(update_fields=["lifecycle", "is_active", "published_at"])
        version.chunks.update(searchable=True)
        return version

    @transaction.atomic
    def soft_delete(self, version_id: str) -> KnowledgeDocumentVersion:
        version = KnowledgeDocumentVersion.objects.select_for_update().get(version_id=version_id)
        if version.lifecycle == DELETED:
            return version
        transition(version, DELETED)
        version.is_active = False
        version.save(update_fields=["lifecycle", "is_active"])
        version.chunks.update(searchable=False)
        return version


def is_answer_eligible(version: KnowledgeDocumentVersion) -> bool:
    return bool(
        version.lifecycle == PUBLISHED
        and version.is_active
        and version.mechanical_acceptance == AcceptanceStatus.ACCEPTED
        and version.retrieval_acceptance == AcceptanceStatus.ACCEPTED
        and version.answer_acceptance == AcceptanceStatus.ACCEPTED
    )


def fixture_is_accepted(registry_path: Path, filename: str) -> bool:
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    return any(
        row.get("output_file") == filename
        and row.get("acceptance_status") == "accepted"
        and row.get("source_verification") == "verified"
        for row in payload.get("fixtures", [])
    )
