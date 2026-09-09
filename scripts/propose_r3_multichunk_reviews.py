"""Discover bounded R3 review work for multi-chunk and date-bearing rosters.

This is a read-only discovery tool.  It never applies a review, writes to the
database, calls an external service, or emits raw source text.  Multi-chunk
groups are retained as actionable queue items with bounded source proof.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

EXPECTED_DB_HOST = "127.0.0.1"
EXPECTED_DB_PORT = "15434"
EXPECTED_DB_NAME = "tradingweb_knowledge_r2_evaluation_1103_20260829"
EXPECTED_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
EXPECTED_TICKER_COUNT = 401
DEFAULT_OUTPUT_DIR = Path("output/ai_chat_eval/r3_multichunk_reviews/ALL401_20260909")
REVIEWER_ID = "codex-local-multichunk-discovery-luna-high"
REVIEW_PLAN_SCHEMA = "ai-knowledge-graph-review-plan/v1"
RESULT_SCHEMA = "ai-knowledge-r3-multichunk-review-queue/v1"
VIETNAM_TZ = timezone(timedelta(hours=7))

HAS_BOARD_MEMBER = "HAS_BOARD_MEMBER"
HAS_EXECUTIVE = "HAS_EXECUTIVE"
HAS_SUBSIDIARY = "HAS_SUBSIDIARY"
HAS_ASSOCIATE = "HAS_ASSOCIATE"
PERSON_PREDICATES = frozenset({HAS_BOARD_MEMBER, HAS_EXECUTIVE})
ALLOWED_PREDICATES = frozenset({HAS_BOARD_MEMBER, HAS_EXECUTIVE, HAS_SUBSIDIARY, HAS_ASSOCIATE})

_DATE_RE = re.compile(
    r"(?<!\d)(?P<day>\d{1,2})[/-](?P<month>\d{1,2})[/-](?P<year>20\d{2})(?!\d)"
)
_VI_DATE_RE = re.compile(
    r"ngày\s+(?P<day>\d{1,2})\s+tháng\s+(?P<month>\d{1,2})\s+năm\s+(?P<year>20\d{2})",
    re.IGNORECASE,
)
_DISCLOSURE_RE = re.compile(
    r"thông\s+tin\s+này[^.!?]{0,600}?công\s+bố[^.!?]{0,200}?vào\s+ngày\s+"
    r"(?P<day>\d{1,2})[/-](?P<month>\d{1,2})[/-](?P<year>20\d{2})",
    re.IGNORECASE,
)
_HEADING_RE = re.compile(r"^#{1,6}\s*(?P<text>.+?)\s*$")
_BOLD_HEADING_RE = re.compile(r"^(?:\*\*|__)(?P<text>.+?)(?:\*\*|__)\s*$")
_SEPARATOR_RE = re.compile(r"^:?-{3,}:?$")
_HONORIFIC_RE = re.compile(r"^(?:ông|bà|mr\.?|ms\.?|mrs\.?)\s+", re.IGNORECASE)

_REMUNERATION_TERMS = (
    "thu lao",
    "tien luong",
    "thu nhap cua cac thanh vien quan ly",
    "cac thanh vien quan ly chu chot",
    "salary",
    "wage",
    "remuneration",
    "compensation",
)
_MOVEMENT_TERMS = (
    "tang giam",
    "bien dong",
    "movement",
    "so du dau",
    "so du cuoi",
    "chuyen nhuong",
    "thoai von",
)
_SEMANTIC_CLOSING_TERMS = (
    "su kien sau ngay ket thuc",
    "cac su kien",
    "thong tin khac",
    "cac ben lien quan",
    "cam ket",
    "no phai tra",
    "bao cao tai chinh",
    "xac nhan",
    "noi nhan",
)
_TEMPORAL_START_TERMS = (
    "tu ngay",
    "bo nhiem",
    "appointed",
    "effective",
    "nhan nhiem vu",
)
_TEMPORAL_END_TERMS = (
    "den ngay",
    "thoi tu ngay",
    "mien nhiem",
    "tu nhiem",
    "dismissed",
    "removed",
    "resigned",
)


def fold_text(value: Any) -> str:
    value = unicodedata.normalize("NFKD", str(value).casefold().replace("đ", "d"))
    value = "".join(char for char in value if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def normalize_identity_name(value: Any) -> str:
    value = re.sub(r"\*\*|__", "", str(value)).strip(" .;:-")
    value = _HONORIFIC_RE.sub("", value)
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def parse_dates(value: Any) -> list[date]:
    text = str(value or "")
    found: list[date] = []
    for pattern in (_DATE_RE, _VI_DATE_RE):
        for match in pattern.finditer(text):
            try:
                parsed = date(
                    int(match.group("year")),
                    int(match.group("month")),
                    int(match.group("day")),
                )
            except ValueError:
                continue
            if parsed not in found:
                found.append(parsed)
    return found


def _date_context_bounds(text: str, dates: Sequence[date]) -> dict[str, date]:
    folded = fold_text(text)
    output: dict[str, date] = {}
    for parsed in dates:
        needles = (
            f"{parsed.day:02d}/{parsed.month:02d}/{parsed.year}",
            f"{parsed.day}/{parsed.month}/{parsed.year}",
            f"ngay {parsed.day} thang {parsed.month} nam {parsed.year}",
        )
        position = next((folded.find(needle) for needle in needles if folded.find(needle) >= 0), -1)
        context = folded[max(0, position - 80) : position + 80] if position >= 0 else folded
        if any(term in context for term in _TEMPORAL_START_TERMS):
            output.setdefault("valid_from", parsed)
        if any(term in context for term in _TEMPORAL_END_TERMS):
            output["valid_to"] = parsed
    return output


def _cells(line: str) -> list[str]:
    if "|" not in line:
        return []
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_separator(cells: Sequence[str]) -> bool:
    return bool(cells) and all(
        not cell or _SEPARATOR_RE.fullmatch(cell.replace(" ", ""))
        for cell in cells
    )


def _heading_text(line: str) -> str | None:
    stripped = line.strip()
    match = _HEADING_RE.match(stripped) or _BOLD_HEADING_RE.match(stripped)
    return match.group("text").strip() if match else None


def heading_families(heading: str) -> set[str]:
    folded = fold_text(heading)
    families: set[str] = set()
    if "hoi dong quan tri" in folded or re.search(r"\bhdqt\b", folded):
        families.add("board")
    if any(term in folded for term in ("ban tong giam doc", "ban dieu hanh", "ban giam doc")):
        families.add("executive")
    if "ban kiem soat" in folded or "kiem soat" in folded:
        families.add("control")
    if "cong ty lien ket" in folded or "cong ty lien doanh" in folded:
        families.add("associate")
    if "cong ty con" in folded:
        families.add("subsidiary")
    if any(term in folded for term in _REMUNERATION_TERMS):
        families.add("remuneration")
    if any(term in folded for term in _MOVEMENT_TERMS):
        families.add("movement")
    return families


def expected_family(predicate: str) -> str:
    return {
        HAS_BOARD_MEMBER: "board",
        HAS_EXECUTIVE: "executive",
        HAS_SUBSIDIARY: "subsidiary",
        HAS_ASSOCIATE: "associate",
    }[predicate]


def candidate_scope_blockers(
    *,
    predicate: str,
    candidate_name: Any,
    source_heading_families: Iterable[str] = (),
) -> list[str]:
    """Reject organization predicate groups whose names prove a different unit type."""

    if predicate != HAS_SUBSIDIARY:
        return []
    folded = fold_text(candidate_name)
    if any(term in folded for term in ("chi nhanh", "van phong dai dien", "branch", "representative office")):
        return ["subsidiary_branch_or_representative_mix"]
    if predicate == HAS_SUBSIDIARY and "associate" in set(source_heading_families):
        return ["subsidiary_associate_scope_mix"]
    return []


@dataclass(frozen=True)
class ChunkLike:
    chunk_id: str
    version_id: str
    ordinal: int
    page_start: int | None
    page_end: int | None
    content: str
    content_sha256: str


@dataclass(frozen=True)
class RowLike:
    candidate_id: str
    name: str
    source_chunk_id: str
    source_version_id: str
    raw_line: str
    role: str
    valid_from: date | None
    valid_to: date | None
    attributes: dict[str, Any]


def _chunk_hash_ok(chunk: ChunkLike) -> bool:
    actual = hashlib.sha256(chunk.content.encode("utf-8")).hexdigest()
    return actual == chunk.content_sha256


def _table_profiles(chunk: ChunkLike, predicate: str) -> list[dict[str, Any]]:
    lines = chunk.content.splitlines()
    profiles: list[dict[str, Any]] = []
    for index in range(len(lines) - 1):
        headers = _cells(lines[index])
        separators = _cells(lines[index + 1])
        if not headers or not _is_separator(separators):
            continue
        prior_heading: str | None = None
        for prior in range(index - 1, -1, -1):
            prior_heading = _heading_text(lines[prior])
            if prior_heading:
                break
        families = heading_families(prior_heading or "")
        end = index + 2
        rows: list[str] = []
        while end < len(lines) and _cells(lines[end]):
            rows.append(lines[end])
            end += 1
        profiles.append(
            {
                "header_signature": tuple(fold_text(value) for value in headers),
                "headers": tuple(headers),
                "heading": prior_heading,
                "families": sorted(families),
                "row_count": len(rows),
                "start": index,
                "end": end,
                "row_lines": tuple(rows),
                "name_role_headers": (
                    (
                        (len(headers) == 2 and all(not value for value in headers))
                        or (
                            any(value in {"ten", "name", "ho ten", "ho va ten"} for value in (fold_text(v) for v in headers))
                            and any("chuc vu" in fold_text(v) or "chuc danh" in fold_text(v) or "role" in fold_text(v) for v in headers)
                        )
                    )
                    if predicate in PERSON_PREDICATES
                    else (
                        any(value in {"ten", "name", "ten cong ty", "ten doanh nghiep"} for value in (fold_text(v) for v in headers))
                        and any("so huu" in fold_text(v) or "ownership" in fold_text(v) or "ty le" in fold_text(v) for v in headers)
                    )
                ),
                "expected_family": expected_family(predicate),
            }
        )
    return profiles


def _row_heading_family(content: str, raw_line: str) -> set[str]:
    lines = content.splitlines()
    target = raw_line.splitlines()[0].strip()
    try:
        index = next(i for i, line in enumerate(lines) if line.strip() == target)
    except StopIteration:
        return set()
    for prior in range(index - 1, -1, -1):
        heading = _heading_text(lines[prior])
        if heading:
            return heading_families(heading)
    return set()


def _source_row_scope_families(
    content: str,
    *,
    candidate_name: str,
    raw_line: str,
) -> set[str]:
    """Find the nearest explicit company-table scope for one source row."""

    lines = content.splitlines()
    targets = [value.strip() for value in (raw_line, candidate_name) if value and value.strip()]
    row_index = next(
        (
            index
            for index, line in enumerate(lines)
            if any(target == line.strip() or target in line for target in targets)
        ),
        None,
    )
    if row_index is None:
        return set()
    families: set[str] = set()
    for index in range(row_index, max(-1, row_index - 24), -1):
        heading = _heading_text(lines[index])
        if heading:
            families.update(heading_families(heading))
            if families:
                return families
        folded = fold_text(lines[index])
        if "cong ty lien ket" in folded or "cong ty lien doanh" in folded:
            families.add("associate")
            return families
        if "cong ty con" in folded:
            families.add("subsidiary")
            return families
        if "thong tin cac chi nhanh" in folded or "chi nhanh" in folded:
            families.add("branch")
            return families
    return families


def _contains_semantic_closing(lines: Sequence[str], expected: str) -> tuple[bool, str | None]:
    for line in lines:
        heading = _heading_text(line)
        if heading:
            families = heading_families(heading)
            if expected in families and not (families - {expected}):
                continue
            if families & {
                "board",
                "executive",
                "control",
                "remuneration",
                "movement",
                "subsidiary",
                "associate",
            }:
                return True, "different_governance_heading"
            if fold_text(heading):
                return True, "semantic_heading"
        folded = fold_text(line)
        if folded and any(term in folded for term in _SEMANTIC_CLOSING_TERMS):
            return True, "semantic_closing_text"
    return False, None


def _first_heading_families(chunk: ChunkLike) -> set[str]:
    for line in chunk.content.splitlines():
        heading = _heading_text(line)
        if heading:
            families = heading_families(heading)
            if families:
                return families
    return set()


def _has_page_or_table_continuation_marker(content: str) -> bool:
    tail = "\n".join(content.splitlines()[-5:]).casefold()
    return "<!-- page:" in tail or "page break" in fold_text(tail) or "continued" in fold_text(tail)


def _neighbor_is_table_continuation(
    previous: ChunkLike,
    neighbor: ChunkLike,
    profiles: Sequence[dict[str, Any]],
    header_signatures: Sequence[tuple[str, ...]],
    expected: str,
) -> bool:
    if not profiles:
        return False
    same_header = any(profile["header_signature"] in header_signatures for profile in profiles)
    if not same_header:
        return False
    first_content = next((line.strip() for line in neighbor.content.splitlines() if line.strip()), "")
    starts_with_table = bool(_cells(first_content))
    starts_with_expected_heading = expected in _first_heading_families(neighbor)
    return starts_with_table or (
        starts_with_expected_heading and _has_page_or_table_continuation_marker(previous.content)
    )


def prove_ordered_adjacent_roster(
    *,
    predicate: str,
    candidate_rows: Sequence[RowLike],
    chunks: Sequence[ChunkLike],
    max_lookahead: int = 3,
) -> dict[str, Any]:
    """Build bounded proof without treating hashes or folded names as approval."""

    expected = expected_family(predicate)
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    candidate_ids = list(dict.fromkeys(row.source_chunk_id for row in candidate_rows))
    missing = [chunk_id for chunk_id in candidate_ids if chunk_id not in by_id]
    ordered_candidates = sorted(
        (by_id[chunk_id] for chunk_id in candidate_ids if chunk_id in by_id),
        key=lambda chunk: (chunk.ordinal, chunk.chunk_id),
    )
    blockers: set[str] = set()
    if missing:
        blockers.add("candidate_source_chunk_missing")
    if len(candidate_ids) > 1:
        ordinals = [chunk.ordinal for chunk in ordered_candidates]
        if ordinals != list(range(min(ordinals), max(ordinals) + 1)):
            blockers.add("ordered_adjacent_chunks_required")
    else:
        ordinals = [chunk.ordinal for chunk in ordered_candidates]

    proof_chunks: list[dict[str, Any]] = []
    header_signatures: list[tuple[str, ...]] = []
    candidate_by_chunk: defaultdict[str, list[RowLike]] = defaultdict(list)
    for row in candidate_rows:
        candidate_by_chunk[row.source_chunk_id].append(row)

    for chunk in ordered_candidates:
        if not _chunk_hash_ok(chunk):
            blockers.add("source_chunk_hash_mismatch")
        profiles = _table_profiles(chunk, predicate)
        relevant_profiles = [profile for profile in profiles if expected in profile["families"]]
        all_families = set().union(*(set(profile["families"]) for profile in profiles)) if profiles else set()
        if "remuneration" in all_families or "movement" in all_families:
            blockers.add("remuneration_or_movement_context")
        if any({"board", "executive"}.issubset(set(profile["families"])) for profile in profiles):
            blockers.add("board_exec_mixing_in_same_table_heading")
        for row in candidate_by_chunk.get(chunk.chunk_id, []):
            if row.raw_line and row.raw_line not in chunk.content:
                blockers.add("candidate_raw_line_not_an_exact_source_row")
            row_families = _row_heading_family(chunk.content, row.raw_line)
            if row_families and expected not in row_families:
                blockers.add("board_exec_mixing_or_wrong_row_heading")
            row_scope_families = _source_row_scope_families(
                chunk.content,
                candidate_name=row.name,
                raw_line=row.raw_line,
            )
            if predicate == HAS_SUBSIDIARY and "associate" in row_scope_families:
                blockers.add("subsidiary_associate_scope_mix")
            if predicate == HAS_SUBSIDIARY and "branch" in row_scope_families:
                blockers.add("subsidiary_branch_or_representative_mix")
        if not relevant_profiles:
            # A continuation chunk can omit the repeated heading/header; it
            # remains provisional until the neighboring proof is complete.
            if not candidate_by_chunk.get(chunk.chunk_id):
                blockers.add("matching_roster_heading_missing")
        for profile in relevant_profiles:
            if not profile["name_role_headers"]:
                blockers.add("person_name_role_headers_not_unique")
            if any(any(term in fold_text(header) for term in _REMUNERATION_TERMS) for header in profile["headers"]):
                blockers.add("remuneration_or_movement_context")
            header_signatures.append(profile["header_signature"])
        proof_chunks.append(
            {
                "chunk_id": chunk.chunk_id,
                "ordinal": chunk.ordinal,
                "page_start": chunk.page_start,
                "page_end": chunk.page_end,
                "candidate_rows": len(candidate_by_chunk.get(chunk.chunk_id, [])),
                "headings_families": sorted(_first_heading_families(chunk)),
                "roster_header_signatures": [list(profile["header_signature"]) for profile in relevant_profiles],
                "content_hash_verified": _chunk_hash_ok(chunk),
            }
        )

    if header_signatures and len(set(header_signatures)) > 1:
        blockers.add("roster_header_mismatch")

    last_candidate = ordered_candidates[-1] if ordered_candidates else None
    semantic_closing = False
    closing_reason: str | None = None
    closing_chunk: ChunkLike | None = None
    if last_candidate is not None:
        last_rows = candidate_by_chunk.get(last_candidate.chunk_id, [])
        lines = last_candidate.content.splitlines()
        row_positions = [
            max(
                (index for index, line in enumerate(lines) if line.strip() == row.raw_line.splitlines()[0].strip()),
                default=-1,
            )
            for row in last_rows
            if row.raw_line
        ]
        tail_start = max(row_positions) + 1 if row_positions else 0
        tail_lines = lines[tail_start:]
        semantic_closing, closing_reason = _contains_semantic_closing(tail_lines, expected)
        all_by_ordinal = {chunk.ordinal: chunk for chunk in chunks}
        for offset in range(1, max_lookahead + 1):
            neighbor = all_by_ordinal.get(last_candidate.ordinal + offset)
            if neighbor is None:
                break
            profiles = _table_profiles(neighbor, predicate)
            families = set().union(*(set(profile["families"]) for profile in profiles)) if profiles else _first_heading_families(neighbor)
            if expected in families and _neighbor_is_table_continuation(
                last_candidate,
                neighbor,
                profiles,
                header_signatures,
                expected,
            ):
                blockers.add("adjacent_matching_roster_chunk_has_unrepresented_rows")
                proof_chunks.append(
                    {
                        "chunk_id": neighbor.chunk_id,
                        "ordinal": neighbor.ordinal,
                        "page_start": neighbor.page_start,
                        "page_end": neighbor.page_end,
                        "candidate_rows": 0,
                        "headings_families": sorted(families),
                        "roster_header_signatures": [list(profile["header_signature"]) for profile in profiles if expected in profile["families"]],
                        "content_hash_verified": _chunk_hash_ok(neighbor),
                        "adjacent_probe": "continuation_not_counted_as_closing",
                    }
                )
                if not _chunk_hash_ok(neighbor):
                    blockers.add("source_chunk_hash_mismatch")
                continue
            closed, reason = _contains_semantic_closing(neighbor.content.splitlines(), expected)
            if closed:
                semantic_closing, closing_reason, closing_chunk = True, reason, neighbor
                break
            if expected not in families and families & {"board", "executive", "control", "remuneration", "movement"}:
                semantic_closing, closing_reason, closing_chunk = True, "different_governance_heading", neighbor
                break
        if not semantic_closing:
            blockers.add("roster_closing_boundary_missing")

    return {
        "same_version": len({row.source_version_id for row in candidate_rows}) == 1,
        "candidate_source_chunk_ids": [chunk.chunk_id for chunk in ordered_candidates],
        "candidate_ordinals": ordinals,
        "ordered_adjacent": (
            bool(ordinals)
            and ordinals == list(range(min(ordinals), max(ordinals) + 1))
        ),
        "matching_heading_family": not any(
            code in blockers
            for code in ("board_exec_mixing_or_wrong_row_heading", "matching_roster_heading_missing")
        ),
        "matching_headers": "roster_header_mismatch" not in blockers,
        "semantic_closing": {
            "found": semantic_closing,
            "reason": closing_reason,
            "chunk_id": closing_chunk.chunk_id if closing_chunk else None,
        },
        "chunks": proof_chunks,
        "blockers": sorted(blockers),
    }


def compare_candidate_temporal_bounds(row: RowLike) -> dict[str, Any]:
    temporal_text = " ".join(
        str(row.attributes.get(key) or "")
        for key in ("role", "temporal_text", "valid_from", "valid_to")
    )
    text = " ".join(value for value in (row.raw_line, temporal_text) if value)
    dates = parse_dates(text)
    inferred = _date_context_bounds(text, dates)
    stored = {
        "valid_from": row.valid_from.isoformat() if row.valid_from else None,
        "valid_to": row.valid_to.isoformat() if row.valid_to else None,
    }
    blockers: set[str] = set()
    if dates or row.valid_from or row.valid_to:
        blockers.add("date_bearing_person_blocked")
        if (inferred or dates) and not (row.valid_from or row.valid_to):
            blockers.add("candidate_validity_bounds_missing")
        if inferred.get("valid_from") and row.valid_from != inferred["valid_from"]:
            blockers.add("candidate_valid_from_mismatch")
        if inferred.get("valid_to") and row.valid_to != inferred["valid_to"]:
            blockers.add("candidate_valid_to_mismatch")
        if dates and row.valid_from and row.valid_from not in dates:
            blockers.add("candidate_valid_from_not_in_source_dates")
        if dates and row.valid_to and row.valid_to not in dates:
            blockers.add("candidate_valid_to_not_in_source_dates")
    return {
        "date_bearing": bool(dates or row.valid_from or row.valid_to),
        "parsed_dates": [value.isoformat() for value in dates],
        "inferred_bounds": {key: value.isoformat() for key, value in inferred.items()},
        "stored_bounds": stored,
        "blockers": sorted(blockers),
    }


def _metadata(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _safe_filename(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")


def _candidate_row(candidate: Any) -> RowLike:
    attributes = _metadata(getattr(candidate, "attributes", {}))
    raw_line = str(attributes.get("raw_line") or "")
    role = str(attributes.get("role") or "")
    obj = getattr(candidate, "object", None)
    return RowLike(
        candidate_id=str(candidate.id),
        name=str(getattr(obj, "canonical_name", "")),
        source_chunk_id=str(candidate.source_chunk_id),
        source_version_id=str(candidate.source_version.version_id),
        raw_line=raw_line,
        role=role,
        valid_from=getattr(candidate, "valid_from", None),
        valid_to=getattr(candidate, "valid_to", None),
        attributes=attributes,
    )


def _source_identity_blockers(version: Any, candidates: Sequence[Any]) -> list[str]:
    metadata = _metadata(version.source_metadata)
    document = version.document
    blockers: set[str] = set()
    ticker = str(document.ticker).strip().upper()
    if str(metadata.get("ticker") or "").strip().upper() != ticker:
        blockers.add("metadata_ticker_mismatch")
    subject_ids = {str(candidate.subject_id) for candidate in candidates}
    if len(subject_ids) != 1:
        blockers.add("relation_set_subject_not_unique")
    subject = candidates[0].subject if candidates else None
    if str(getattr(subject, "entity_type", "")) != "issuer":
        blockers.add("relation_set_subject_not_issuer")
    if normalize_identity_name(getattr(subject, "canonical_name", "")) != normalize_identity_name(metadata.get("company_name", "")):
        blockers.add("issuer_entity_name_does_not_match_source_metadata")
    expected_object_type = "person" if str(candidates[0].predicate) in PERSON_PREDICATES else "organization"
    for candidate in candidates:
        if str(candidate.source_version_id) != str(version.id):
            blockers.add("candidate_source_version_mismatch")
        if str(getattr(candidate.object, "entity_type", "")) != expected_object_type:
            blockers.add("candidate_object_type_mismatch")
        blockers.update(
            candidate_scope_blockers(
                predicate=str(candidate.predicate),
                candidate_name=getattr(candidate.object, "canonical_name", ""),
                source_heading_families=_source_row_scope_families(
                    str(getattr(candidate.source_chunk, "content", "") or ""),
                    candidate_name=str(getattr(candidate.object, "canonical_name", "") or ""),
                    raw_line=str(_metadata(getattr(candidate, "attributes", {})).get("raw_line") or ""),
                ),
            )
        )
        if str(getattr(candidate.object, "review_status", "pending")) not in {"pending", "accepted"}:
            blockers.add("rejected_object_identity")
    return sorted(blockers)


def _disclosure_evidence(chunks: Sequence[ChunkLike]) -> dict[str, Any]:
    found: list[tuple[str, date]] = []
    for chunk in chunks:
        for match in _DISCLOSURE_RE.finditer(chunk.content):
            try:
                parsed = date(int(match.group("year")), int(match.group("month")), int(match.group("day")))
            except ValueError:
                continue
            found.append((chunk.chunk_id, parsed))
    return {
        "chunk_ids": sorted({chunk_id for chunk_id, _value in found}),
        "dates": sorted({value.isoformat() for _chunk_id, value in found}),
        "unique_date": len({value for _chunk_id, value in found}) == 1 and bool(found),
    }


def review_plan_assessment(*, multi_chunk: bool, date_bearing: bool) -> dict[str, Any]:
    code_fix_needed: list[str] = []
    if date_bearing:
        code_fix_needed.append(
            "extend review evidence/plan handling to carry per-candidate temporal bounds and compare valid_from/valid_to before acceptance"
        )
    return {
        "schema": REVIEW_PLAN_SCHEMA,
        "supports_single_chunk_relation_set": True,
        "supports_multiple_chunk_relation_set": True,
        "supports_per_row_temporal_assertions": False,
        "applyable_plan_emitted": False,
        "code_fix_needed": code_fix_needed,
        "manual_review_steps": [
            "confirm ordered adjacent chunks belong to the same version and roster heading/header",
            "confirm semantic closing is after the complete roster and not a table continuation",
            "compare every date-bearing row with stored candidate valid_from/valid_to",
        ],
    }


def _row_payload(row: RowLike, temporal: dict[str, Any]) -> dict[str, Any]:
    return {
        "candidate_id": row.candidate_id,
        "candidate_name": row.name,
        "source_chunk_id": row.source_chunk_id,
        "source_version_id": row.source_version_id,
        "source_row_present": bool(row.raw_line),
        "source_row_sha256": hashlib.sha256(row.raw_line.encode("utf-8")).hexdigest() if row.raw_line else None,
        "role": row.role,
        "temporal": temporal,
    }


def analyze_group(*, version: Any, candidates: Sequence[Any], chunks: Sequence[ChunkLike], max_lookahead: int) -> dict[str, Any]:
    rows = [_candidate_row(candidate) for candidate in candidates]
    predicate = str(candidates[0].predicate)
    period_end = candidates[0].reporting_period_end
    multi_chunk = len({row.source_chunk_id for row in rows}) > 1
    if predicate in PERSON_PREDICATES:
        temporal_rows = [compare_candidate_temporal_bounds(row) for row in rows]
    else:
        temporal_rows = [
            {
                "date_bearing": False,
                "parsed_dates": [],
                "inferred_bounds": {},
                "stored_bounds": {"valid_from": None, "valid_to": None},
                "blockers": [],
            }
            for _row in rows
        ]
    blockers: set[str] = set(_source_identity_blockers(version, candidates))
    if len({row.source_version_id for row in rows}) != 1:
        blockers.add("candidate_source_version_mismatch")
    proof = prove_ordered_adjacent_roster(
        predicate=predicate,
        candidate_rows=rows,
        chunks=chunks,
        max_lookahead=max_lookahead,
    )
    blockers.update(proof["blockers"])
    if multi_chunk:
        blockers.add("roster_not_closed_in_single_chunk")
    for temporal in temporal_rows:
        blockers.update(temporal["blockers"])
    disclosure = _disclosure_evidence(chunks)
    document = version.document
    return {
        "ticker": str(document.ticker),
        "version_id": str(version.version_id),
        "source_uri": str(getattr(version, "source_uri", "") or ""),
        "source_file": str(getattr(version, "source_file", "") or ""),
        "period_end": period_end.isoformat() if isinstance(period_end, date) else str(period_end),
        "predicate": predicate,
        "issuer": str(_metadata(version.source_metadata).get("company_name") or ""),
        "candidate_count": len(rows),
        "candidate_rows": [_row_payload(row, temporal) for row, temporal in zip(rows, temporal_rows)],
        "disclosure": disclosure,
        "proof": proof,
        "blockers": sorted(blockers),
        "review_plan_assessment": review_plan_assessment(multi_chunk=multi_chunk, date_bearing=any(item["date_bearing"] for item in temporal_rows)),
    }


def draft_plan_eligibility(item: dict[str, Any]) -> tuple[bool, list[str]]:
    """Return only mechanically proven, non-date-bearing multichunk groups."""

    reasons: list[str] = []
    proof = item["proof"]
    if len(proof["candidate_source_chunk_ids"]) < 2:
        reasons.append("not_multichunk")
    if not proof["same_version"]:
        reasons.append("source_version_not_unique")
    if not proof["ordered_adjacent"]:
        reasons.append("ordered_adjacency_not_proven")
    if not proof["matching_heading_family"]:
        reasons.append("matching_heading_not_proven")
    if not proof["matching_headers"]:
        reasons.append("matching_headers_not_proven")
    if not proof["semantic_closing"]["found"]:
        reasons.append("semantic_closing_not_proven")
    if not item["disclosure"]["unique_date"]:
        reasons.append("unique_disclosure_date_not_proven")
    effective_blockers = set(item["blockers"]) - {"roster_not_closed_in_single_chunk"}
    reasons.extend(sorted(effective_blockers))
    return not reasons, reasons


def build_draft_plan(item: dict[str, Any], *, corpus_id: str) -> dict[str, Any]:
    eligible, reasons = draft_plan_eligibility(item)
    if not eligible:
        raise ValueError("group is not eligible for a draft plan: " + ",".join(reasons))
    chunk_ids = list(item["proof"]["candidate_source_chunk_ids"])
    closing_chunk_id = item["proof"]["semantic_closing"].get("chunk_id")
    if closing_chunk_id and closing_chunk_id not in chunk_ids:
        chunk_ids.append(closing_chunk_id)
    rows = item["candidate_rows"]
    row_chunks = ", ".join(f"{row['candidate_name']}@{row['source_chunk_id']}" for row in rows)
    if len(row_chunks) > 700:
        row_chunks = row_chunks[:697] + "..."
    known_as_of = item["disclosure"]["dates"][0] + "T00:00:00+07:00"
    source_uri = item.get("source_uri") or f"urn:local-source:{item['version_id']}"
    plan = {
        "schema": REVIEW_PLAN_SCHEMA,
        "plan_id": "r3-multichunk-DRAFT-" + hashlib.sha256(
            f"{item['ticker']}|{item['version_id']}|{item['predicate']}|{item['period_end']}".encode("utf-8")
        ).hexdigest()[:48],
        "tenant_key": "public",
        "corpus_id": corpus_id,
        "reviewer_id": REVIEWER_ID,
        "identity_reason": (
            f"DRAFT only: issuer={item['issuer']}; ticker={item['ticker']}; "
            f"version={item['version_id']}; source identity blockers absent"
        ),
        "rights_policy": "approved-test",
        "rights_scope": "local-development-only",
        "rights_reason": "DRAFT only; local development review evidence, no production activation",
        "sources": [{
            "version_id": item["version_id"],
            "official_url": source_uri,
            "official_known_as_of": known_as_of,
            "temporal_reason": (
                f"DRAFT only: disclosure date signal={item['disclosure']['dates'][0]}; "
                "candidate rows contain no unresolved date-bearing validity assertion"
            ),
            "relation_sets": [{
                "predicate": item["predicate"],
                "reporting_period_end": item["period_end"],
                "chunk_ids": chunk_ids,
                "expected_cardinality": item["candidate_count"],
                "relation_reason": f"DRAFT source rows by chunk: {row_chunks}",
                "completeness_reason": (
                    "DRAFT bounded proof: same version; ordered adjacent chunks; matching heading/header; "
                    f"semantic closing={item['proof']['semantic_closing']['chunk_id'] or 'inline'}; "
                    f"candidate_count={item['candidate_count']}"
                ),
            }],
        }],
    }
    return plan


def validate_draft_plan_schema(plan: dict[str, Any]) -> None:
    from jsonschema import Draft202012Validator, FormatChecker

    schema_path = REPO_ROOT / "contracts" / "ai_knowledge" / "v1" / "graph_review_plan.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(plan),
        key=lambda error: list(error.path),
    )
    if errors:
        details = "; ".join(
            f"{'/'.join(map(str, error.path)) or '<root>'}: {error.message}" for error in errors
        )
        raise ValueError("draft plan schema validation failed: " + details)


def _assert_local_eval_db(alias: str) -> None:
    import django

    django.setup()
    from django.conf import settings

    database = settings.DATABASES.get(alias)
    if database is None:
        raise RuntimeError(f"missing database alias: {alias}")
    if str(database.get("HOST") or "").strip() != EXPECTED_DB_HOST:
        raise RuntimeError(f"expected {alias}.HOST={EXPECTED_DB_HOST}")
    if str(database.get("PORT") or "").strip() != EXPECTED_DB_PORT:
        raise RuntimeError(f"expected {alias}.PORT={EXPECTED_DB_PORT}")
    if str(database.get("NAME") or "").strip() != EXPECTED_DB_NAME:
        raise RuntimeError(f"expected {alias}.NAME={EXPECTED_DB_NAME}")


def load_read_only_inputs(alias: str, corpus_id: str, tickers: set[str] | None) -> dict[str, Any]:
    import django

    django.setup()
    from django.db import connections, transaction
    from ai_knowledge.models import KnowledgeChunk, KnowledgeDocumentVersion, KnowledgeRelationCandidate

    connection = connections[alias]
    with transaction.atomic(using=alias):
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
        query = KnowledgeDocumentVersion.objects.using(alias).filter(
            document__tenant_key="public",
            document__corpus_id=corpus_id,
            is_active=True,
        )
        if tickers:
            query = query.filter(document__ticker__in=sorted(tickers))
        versions = list(query.select_related("document").order_by("document__ticker", "document__period_end", "version_id"))
        version_ids = [str(version.id) for version in versions]
        candidates = list(
            KnowledgeRelationCandidate.objects.using(alias)
            .filter(tenant_key="public", corpus_id=corpus_id, source_version_id__in=version_ids)
            .select_related("subject", "object", "source_version", "source_chunk")
            .order_by("source_version_id", "predicate", "reporting_period_end", "object__canonical_name", "id")
        )
        chunks = list(
            KnowledgeChunk.objects.using(alias)
            .filter(version_id__in=version_ids)
            .only("chunk_id", "version_id", "ordinal", "page_start", "page_end", "content", "content_sha256")
            .order_by("version_id", "ordinal", "chunk_id")
        )
    return {"versions": versions, "candidates": candidates, "chunks": chunks}


def _chunk_likes(chunks: Iterable[Any]) -> list[ChunkLike]:
    return [
        ChunkLike(
            chunk_id=str(chunk.chunk_id),
            version_id=str(chunk.version_id),
            ordinal=int(chunk.ordinal),
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            content=str(chunk.content or ""),
            content_sha256=str(chunk.content_sha256 or ""),
        )
        for chunk in chunks
    ]


def build_review_queue(inputs: dict[str, Any], *, max_lookahead: int = 3) -> dict[str, Any]:
    versions = list(inputs["versions"])
    candidates = list(inputs["candidates"])
    chunks_by_version: defaultdict[str, list[ChunkLike]] = defaultdict(list)
    for chunk in _chunk_likes(inputs["chunks"]):
        chunks_by_version[chunk.version_id].append(chunk)
    grouped: defaultdict[tuple[str, str, date | None, str], list[Any]] = defaultdict(list)
    for candidate in candidates:
        grouped[(str(candidate.source_version_id), str(candidate.predicate), candidate.reporting_period_end, str(candidate.subject_id))].append(candidate)

    queue: list[dict[str, Any]] = []
    blocker_counts: Counter[str] = Counter()
    examples: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    groups_seen = 0
    for key, group in sorted(grouped.items(), key=lambda item: tuple(str(value) for value in item[0])):
        groups_seen += 1
        if key[1] not in ALLOWED_PREDICATES:
            continue
        version = next((version for version in versions if str(version.id) == key[0]), None)
        if version is None or key[2] is None:
            continue
        item = analyze_group(version=version, candidates=group, chunks=chunks_by_version.get(key[0], []), max_lookahead=max_lookahead)
        if not item["blockers"]:
            continue
        for blocker in item["blockers"]:
            blocker_counts[blocker] += 1
            if len(examples[blocker]) < 5:
                examples[blocker].append(
                    {
                        "ticker": item["ticker"],
                        "version_id": item["version_id"],
                        "period_end": item["period_end"],
                        "predicate": item["predicate"],
                        "candidate_count": item["candidate_count"],
                        "candidate_names": [row["candidate_name"] for row in item["candidate_rows"]],
                        "source_chunk_ids": item["proof"]["candidate_source_chunk_ids"],
                    }
                )
        queue.append(item)

    ticker_count = len({str(version.document.ticker) for version in versions})
    return {
        "schema": RESULT_SCHEMA,
        "reviewer_id": REVIEWER_ID,
        "database": {
            "settings_module": os.environ.get("DJANGO_SETTINGS_MODULE", "config.settings_chat_r2_e2e"),
            "alias": "knowledge",
            "host": EXPECTED_DB_HOST,
            "port": EXPECTED_DB_PORT,
            "name": EXPECTED_DB_NAME,
            "read_only": True,
        },
        "corpus_id": EXPECTED_CORPUS_ID,
        "scope": {
            "active_ticker_count": ticker_count,
            "expected_ticker_count": EXPECTED_TICKER_COUNT,
            "active_version_count": len(versions),
            "candidate_group_count": groups_seen,
            "queue_item_count": len(queue),
        },
        "review_plan_schema": {
            "schema": REVIEW_PLAN_SCHEMA,
            "relation_set_chunk_id_is_singular": True,
            "relation_set_chunk_ids_supported": True,
            "multiple_chunk_relation_set_supported": True,
            "per_row_temporal_assertion_supported": False,
        },
        "blocker_counts": dict(sorted(blocker_counts.items())),
        "primary_blocker_counts": {
            code: blocker_counts.get(code, 0)
            for code in (
                "roster_not_closed_in_single_chunk",
                "roster_closing_boundary_missing",
                "date_bearing_person_blocked",
            )
        },
        "examples": {key: value for key, value in sorted(examples.items())},
        "queue": queue,
    }


def _assert_fresh_output_dir(directory: Path) -> None:
    if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
        raise RuntimeError(f"output directory must be new or empty: {directory}")
    directory.mkdir(parents=True, exist_ok=True)


def _write_outputs(
    payload: dict[str, Any],
    output_dir: Path,
    *,
    emit_draft_plans: bool = False,
) -> None:
    _assert_fresh_output_dir(output_dir)
    queue_path = output_dir / "review_queue.jsonl"
    with queue_path.open("w", encoding="utf-8", newline="\n") as handle:
        for item in payload["queue"]:
            handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
    summary = {key: value for key, value in payload.items() if key != "queue"}
    draft_plans: list[dict[str, Any]] = []
    draft_plan_rejections: Counter[str] = Counter()
    if emit_draft_plans:
        for item in payload["queue"]:
            try:
                plan = build_draft_plan(item, corpus_id=payload["corpus_id"])
                validate_draft_plan_schema(plan)
                draft_plans.append(plan)
            except ValueError as exc:
                for reason in str(exc).split(": ", 1)[-1].split(","):
                    draft_plan_rejections[reason] += 1
        draft_dir = output_dir / "draft_plans"
        _assert_fresh_output_dir(draft_dir)
        for plan in draft_plans:
            plan_path = draft_dir / f"{_safe_filename(plan['plan_id'])}.json"
            plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (draft_dir / "manifest.json").write_text(
            json.dumps(
                {
                    "schema": "ai-knowledge-r3-multichunk-draft-plan-manifest/v1",
                    "draft_plan_count": len(draft_plans),
                    "rejection_counts": dict(sorted(draft_plan_rejections.items())),
                    "apply_performed": False,
                    "plans": [path.name for path in sorted(draft_dir.glob("*.json")) if path.name != "manifest.json"],
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ) + "\n",
            encoding="utf-8",
        )
        summary["draft_plans"] = {
            "emitted": True,
            "count": len(draft_plans),
            "directory": str(draft_dir.resolve()),
            "rejection_counts": dict(sorted(draft_plan_rejections.items())),
            "apply_performed": False,
        }
    else:
        summary["draft_plans"] = {"emitted": False, "count": 0, "apply_performed": False}
    summary["output_files"] = {"review_queue_jsonl": str(queue_path.resolve())}
    (output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = [
        "# R3 multichunk/date-bearing review queue",
        "",
        f"- Corpus: `{payload['corpus_id']}`",
        f"- DB: `{payload['database']['host']}:{payload['database']['port']}/{payload['database']['name']}` via `{payload['database']['alias']}`",
        f"- Active scope: `{payload['scope']['active_ticker_count']}` tickers / `{payload['scope']['active_version_count']}` versions",
        f"- Candidate groups: `{payload['scope']['candidate_group_count']}`",
        f"- Queue items: `{payload['scope']['queue_item_count']}`",
        "- Database mode: `READ ONLY`; no plans were applied.",
        "",
        "## Blocker counts",
        "",
    ]
    for code, count in payload["blocker_counts"].items():
        lines.append(f"- `{code}`: {count}")
    lines.extend(("", "## Source examples", ""))
    for code, items in payload["examples"].items():
        lines.append(f"### `{code}`")
        for item in items:
            chunks = ", ".join(item["source_chunk_ids"]) or "none"
            names = ", ".join(item["candidate_names"])
            lines.append(f"- {item['ticker']} {item['period_end']} {item['predicate']} candidates={item['candidate_count']} names={names} chunks={chunks}")
        lines.append("")
    lines.extend(("## Plan-management boundary", "", "New multi-chunk relation sets use the backward-compatible `chunk_ids` field and are resolved as one exact version/predicate/period set with an all-period omission guard. Legacy singular `chunk_id` plans retain their prior exact-chunk behavior. Date-bearing rows remain manual until their stored validity bounds are checked.", ""))
    if emit_draft_plans:
        lines.extend((f"Draft plans emitted: `{len(draft_plans)}`; apply performed: `False`.", ""))
    (output_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-id", default=EXPECTED_CORPUS_ID)
    parser.add_argument("--settings-module", default="config.settings_chat_r2_e2e")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--ticker", action="append", help="Optional bounded ticker; default is ALL401.")
    parser.add_argument("--max-lookahead", type=int, default=3)
    parser.add_argument("--emit-draft-plans", action="store_true", help="Emit schema-validated DRAFT plans for mechanically proven groups.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.max_lookahead < 1 or args.max_lookahead > 8:
        raise SystemExit("--max-lookahead must be between 1 and 8")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings_module)
    _assert_local_eval_db("knowledge")
    inputs = load_read_only_inputs("knowledge", args.corpus_id, {value.strip().upper() for value in args.ticker} if args.ticker else None)
    payload = build_review_queue(inputs, max_lookahead=args.max_lookahead)
    payload["corpus_id"] = args.corpus_id
    _write_outputs(payload, args.output_dir.resolve(), emit_draft_plans=args.emit_draft_plans)
    print(json.dumps({key: value for key, value in payload.items() if key not in {"queue", "examples"}}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
