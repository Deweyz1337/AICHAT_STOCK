from __future__ import annotations

from dataclasses import dataclass

from ai_knowledge.application.ports import RetrievedChunk


PASSAGE_BUILDER_VERSION = "financial-rerank-passage/v1"


@dataclass(frozen=True)
class CandidatePassage:
    builder_version: str
    chunk_id: str
    document_version_id: str
    page_start: int | None
    page_end: int | None
    text: str
    content_character_count: int
    included_content_character_count: int
    truncated: bool

    def provenance(self) -> dict:
        return {
            "builder_version": self.builder_version,
            "chunk_id": self.chunk_id,
            "document_version_id": self.document_version_id,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "truncated": self.truncated,
        }


class FinancialPassageBuilderV1:
    """Create stable reranker text while preserving chunk provenance separately."""

    version = PASSAGE_BUILDER_VERSION

    def __init__(self, *, max_content_characters: int = 4000):
        if not 256 <= max_content_characters <= 20000:
            raise ValueError("max_content_characters must be between 256 and 20000")
        self.max_content_characters = max_content_characters

    def build(self, chunk: RetrievedChunk) -> CandidatePassage:
        content = chunk.content.strip()
        included_content = content[: self.max_content_characters]
        scope = "Hợp nhất" if chunk.consolidated else "Riêng lẻ"
        page = self._page_label(chunk.page_start, chunk.page_end)
        header = (
            f"Mã chứng khoán: {chunk.ticker}\n"
            f"Kỳ báo cáo: {chunk.period_end}\n"
            f"Loại báo cáo: {chunk.report_type}\n"
            f"Phạm vi: {scope}\n"
            f"Phần: {chunk.section_path or chunk.section_type}\n"
            f"Trang: {page}"
        )
        return CandidatePassage(
            builder_version=self.version,
            chunk_id=chunk.chunk_id,
            document_version_id=chunk.document_version_id,
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            text=f"{header}\n\n{included_content}",
            content_character_count=len(content),
            included_content_character_count=len(included_content),
            truncated=len(included_content) < len(content),
        )

    @staticmethod
    def _page_label(page_start: int | None, page_end: int | None) -> str:
        if page_start is None:
            return "không xác định"
        if page_end is None or page_end == page_start:
            return str(page_start)
        return f"{page_start}-{page_end}"
