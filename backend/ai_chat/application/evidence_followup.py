from __future__ import annotations

import re
import unicodedata
from typing import Any

from ai_chat.domain.contracts import Answer, EvidenceReceipt


def _fold(value: str) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        char
        for char in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(char) != "Mn"
    )


_SOURCE_MARKERS = (
    "nguon", "bang chung", "tai lieu nao", "lay o dau", "du lieu o dau",
    "trang nao", "trang bao nhieu", "page nao", "source", "citation",
    "hop nhat hay rieng le", "kiem toan hay soat xet", "pham vi bao cao",
)


def is_evidence_followup(text: str) -> bool:
    """Recognize a request about provenance, not a new fact with citations.

    Current intent also lives in context, so neither a nonempty context nor
    the occurrence of 'source' establishes a reference to the previous turn.
    Keep this shortcut restricted to provenance questions themselves.
    """
    folded = _fold(text).strip()
    if not any(marker in folded for marker in _SOURCE_MARKERS):
        return False
    if re.search(r"\b(?:la bao nhieu|tang bao nhieu|giam bao nhieu|tinh|so sanh|hay tra|tra rieng|cho biet)\b", folded):
        return False
    folded = re.sub(r"^(?:(?:cho toi|hay|xin|vui long)\s+)+", "", folded)
    return bool(re.match(
        r"^(?:nguon\b|bang chung\b|tai lieu nao\b|trang nao\b|trang bao nhieu\b|page nao\b"
        r"|(?:so(?: lieu)?|ket qua|du lieu|cau tra loi)(?:\s+(?:do|nay|tren|vua roi))?\s+(?:lay|tu|o|dua|duoc)\b"
        r"|(?:bao cao\s+)?(?:nay\s+|do\s+)?(?:kiem toan hay soat xet|hop nhat hay rieng le)\b"
        r"|pham vi bao cao\b|source\b|citation\b|which (?:source|document|page)\b"
        r"|where (?:did|does|is|was)\b)", folded,
    ))


def answer_evidence_followup(text: str, context: dict[str, Any] | None) -> Answer | None:
    """Answer source/provenance follow-ups only from the previous evidence ledger."""
    if not is_evidence_followup(text):
        return None
    context = context or {}
    rows = tuple(context.get("evidence") or ())
    if not rows:
        return Answer(
            "insufficient",
            "Chưa có nguồn đã được kiểm chứng cho câu trả lời trước để trích dẫn.",
            str(context.get("capability_id") or "financial_fact"),
            degradation="previous_turn_evidence_unavailable",
        )

    folded = _fold(text)
    wants_page = any(token in folded for token in ("trang", "page"))
    wants_scope = any(token in folded for token in ("hop nhat", "rieng le", "pham vi"))
    wants_audit = any(token in folded for token in ("kiem toan", "soat xet"))
    details: list[str] = []
    reconstructed: list[EvidenceReceipt] = []
    missing_requested: set[str] = set()
    for index, row in enumerate(rows, start=1):
        metadata = dict(row.get("metadata") or {})
        source_ref = str(row.get("source_ref") or "")
        document = str(
            metadata.get("source_file")
            or metadata.get("document_name")
            or metadata.get("document_version_id")
            or source_ref
            or "không rõ"
        )
        page_start = metadata.get("page_start") or metadata.get("page")
        page_end = metadata.get("page_end") or page_start
        if page_start is None:
            match = re.search(r":page:(\d+)", str(metadata.get("source_locator") or source_ref))
            page_start = int(match.group(1)) if match else None
            page_end = page_start
        page = (
            str(page_start)
            if page_start is not None and page_end in {None, page_start}
            else f"{page_start}-{page_end}" if page_start is not None else None
        )
        scope = metadata.get("scope") or metadata.get("consolidation_scope")
        audit = metadata.get("audit_status") or metadata.get("assurance_status")
        period = metadata.get("period") or metadata.get("period_end")
        parts = [f"{index}. {document}"]
        if period:
            parts.append(f"kỳ {period}")
        if page:
            parts.append(f"trang {page}")
        if scope:
            parts.append(f"phạm vi {scope}")
        if audit:
            parts.append(f"trạng thái {audit}")
        details.append("; ".join(parts) + ".")
        if wants_page and not page:
            missing_requested.add("trang")
        if wants_scope and not scope:
            missing_requested.add("phạm vi hợp nhất/riêng lẻ")
        if wants_audit and not audit:
            missing_requested.add("trạng thái kiểm toán/soát xét")
        reconstructed.append(EvidenceReceipt(
            evidence_id=str(row["evidence_id"]),
            source_type=str(row.get("source_type") or "evidence_ledger"),
            source_ref=source_ref,
            claim_scope=str(row.get("claim_scope") or "previous_turn"),
            metadata=metadata,
        ))

    lines = ["Nguồn đã dùng cho câu trả lời trước:", *details]
    state = "full"
    degradation = None
    if missing_requested:
        state = "partial"
        degradation = "requested_provenance_metadata_missing"
        lines.append(
            "Chưa có thông tin đã kiểm chứng về: "
            + ", ".join(sorted(missing_requested))
            + "."
        )
    evidence_ids = [receipt.evidence_id for receipt in reconstructed]
    claim = {
        "output_type": "provenance_followup",
        "source_turn_id": context.get("source_turn_id"),
        "evidence_ids": evidence_ids,
    }
    return Answer(
        state,
        "\n".join(lines),
        str(context.get("capability_id") or "financial_fact"),
        (claim,),
        tuple(reconstructed),
        degradation=degradation,
        routing_metadata={"context_source_turn_id": context.get("source_turn_id")},
    )
