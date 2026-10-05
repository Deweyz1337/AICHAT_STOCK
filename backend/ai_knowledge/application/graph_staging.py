from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Iterable

from django.db import connections


GRAPH_SCHEMA_VERSION = "ai-knowledge-graph/v1"
DETERMINISTIC_EXTRACTOR_VERSION = "financial-relations-table/v2"

HAS_BOARD_MEMBER = "HAS_BOARD_MEMBER"
HAS_EXECUTIVE = "HAS_EXECUTIVE"
HAS_SUBSIDIARY = "HAS_SUBSIDIARY"
HAS_ASSOCIATE = "HAS_ASSOCIATE"

ALLOWED_PREDICATES = frozenset(
    {
        HAS_BOARD_MEMBER,
        HAS_EXECUTIVE,
        HAS_SUBSIDIARY,
        HAS_ASSOCIATE,
    }
)

_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$")
_TABLE_SEPARATOR_RE = re.compile(r"^:?-{3,}:?$")
_SPACE_RE = re.compile(r"\s+")
_PERCENT_RE = re.compile(r"(?P<value>\d{1,3}(?:[.,]\d+)?)\s*%")
_NUMERIC_DATE_RE = re.compile(r"(?<!\d)(?P<day>\d{1,2})[/-](?P<month>\d{1,2})[/-](?P<year>20\d{2})(?!\d)")
_VI_DATE_RE = re.compile(
    r"ngay\s+(?P<day>\d{1,2})\s+thang\s+(?P<month>\d{1,2})\s+nam\s+(?P<year>20\d{2})",
    re.IGNORECASE,
)
_MARKDOWN_EMPHASIS_RE = re.compile(r"^(?:\*\*|__)(.+?)(?:\*\*|__)$")
_ORGANIZATION_FOOTNOTE_RE = re.compile(
    r"\s*(?:\*+\s*)?\((?:i{1,4}|iv|v|vi{0,3}|thuyet\s+minh.+?)\)\s*\**$",
    re.IGNORECASE,
)
_PERSON_BULLET_RE = re.compile(
    r"^(?:[-*+]\s+)(?P<name>(?:Ông|Bà|Mr\.?|Ms\.?|Mrs\.?)\s+.+?)\s+-\s+(?P<role>.+)$",
    re.IGNORECASE,
)
_HTML_BREAK_RE = re.compile(r"\s*<br\s*/?>\s*", re.IGNORECASE)


def fold_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    ascii_text = "".join(char for char in normalized if not unicodedata.combining(char))
    return _SPACE_RE.sub(" ", re.sub(r"[^a-z0-9%]+", " ", ascii_text)).strip()


def authority_ref(entity_type: str, canonical_name: str) -> str:
    normalized = fold_text(canonical_name)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"derived:{entity_type}:{digest}"


def source_occurrence_authority_ref(
    entity_type: str,
    canonical_name: str,
    *,
    source_version_id: str,
    source_chunk_id: str,
    raw_line: str,
) -> str:
    """Build a deterministic key for one unreviewed source occurrence.

    A name alone is not evidence that two mentions identify the same person or
    organization. Keep the legacy ``authority_ref`` contract untouched and
    scope new staging identities to their source version, chunk, and extracted
    row text until a reviewer explicitly resolves them.
    """

    normalized_line = " ".join(unicodedata.normalize("NFKC", raw_line or "").split())
    payload = "\x1f".join(
        (
            "source-occurrence/v1",
            str(entity_type).strip().casefold(),
            str(source_version_id).strip(),
            str(source_chunk_id).strip(),
            fold_text(canonical_name),
            normalized_line,
        )
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"source-occurrence:{entity_type}:{digest}"


class GraphIdentityResolutionError(ValueError):
    """A reviewed source-occurrence mapping could not be trusted or applied."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def lock_graph_scope(*, tenant_key: str, corpus_id: str, database_alias: str) -> None:
    """Serialize graph mutations for one tenant/corpus on PostgreSQL.

    The signed 64-bit advisory key is stable across Python processes. Callers
    acquire it inside their transaction before row locks or decision reads.
    SQLite keeps the same code paths usable for isolated unit tests.
    """

    connection = connections[database_alias]
    if connection.vendor != "postgresql":
        return
    if not connection.in_atomic_block:
        raise RuntimeError("graph scope advisory lock requires an active transaction")
    scope = f"ai-knowledge-graph-scope/v1\x00{tenant_key}\x00{corpus_id}".encode("utf-8")
    key = int.from_bytes(hashlib.blake2b(scope, digest_size=8).digest(), "big", signed=True)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [key])


def _review_artifact_matches(
    decision,
    *,
    entity,
    canonical_entity_id: str | None,
) -> bool:
    """Verify the immutable artifact and authority snapshot behind an identity decision."""

    if (
        decision.decision != "accepted"
        or decision.authority_kind_snapshot != entity.authority_kind
        or decision.authority_ref_snapshot != entity.authority_ref
        or not decision.artifact_path
        or not decision.artifact_sha256
    ):
        return False
    try:
        raw = Path(decision.artifact_path).read_bytes()
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if hashlib.sha256(raw).hexdigest() != decision.artifact_sha256 or not isinstance(payload, dict):
        return False
    expected = {
        "schema": "ai-knowledge-graph-gate-review/v1",
        "gate": "identity",
        "target_id": str(entity.id),
        "decision": "accepted",
        "passed": True,
        "reviewer_id": decision.reviewer_id,
        "reason": decision.reason,
    }
    if any(payload.get(key) != value for key, value in expected.items()):
        return False
    evidence = payload.get("evidence_artifacts")
    if not isinstance(evidence, list) or not evidence or not all(isinstance(item, str) and item for item in evidence):
        return False
    if (decision.metadata or {}).get("evidence_artifacts") != evidence:
        return False
    if canonical_entity_id is None:
        return "canonical_entity_id" not in payload
    return payload.get("canonical_entity_id") == canonical_entity_id


def validate_canonical_identity_target(entity, *, database_alias: str) -> None:
    """Require a reviewed, non-redirect identity before using an entity as canonical."""

    from ai_knowledge.models import GraphReviewStatus, KnowledgeEntityReviewDecision

    if entity.graph_eligible is not True or entity.review_status != GraphReviewStatus.ACCEPTED:
        raise GraphIdentityResolutionError(
            "canonical_target_not_accepted",
            "canonical entity must be accepted and graph eligible",
        )
    decisions = KnowledgeEntityReviewDecision.objects.using(database_alias).filter(entity=entity)
    latest = decisions.order_by("-created_at", "-id").first()
    if latest is None:
        raise GraphIdentityResolutionError(
            "canonical_target_review_missing",
            "canonical entity has no append-only identity review evidence",
        )
    if decisions.filter(metadata__has_key="canonical_entity_id").exists():
        raise GraphIdentityResolutionError(
            "canonical_target_is_redirect",
            "a mapped source occurrence cannot be used as another mapping target",
        )
    if not _review_artifact_matches(latest, entity=entity, canonical_entity_id=None):
        raise GraphIdentityResolutionError(
            "canonical_target_review_invalid",
            "latest canonical identity review does not match its authority snapshot and artifact",
        )
    if (latest.metadata or {}).get("entity_graph_eligible_after_decision") is not True:
        raise GraphIdentityResolutionError(
            "canonical_target_review_invalid",
            "latest canonical identity review did not authorize graph eligibility",
        )


def _canonical_mapping_decision(entity, *, database_alias: str):
    from ai_knowledge.models import KnowledgeEntityReviewDecision

    decisions = KnowledgeEntityReviewDecision.objects.using(database_alias).filter(entity=entity).order_by(
        "-created_at", "-id"
    )
    latest = decisions.first()
    if latest is None:
        return None
    if "canonical_entity_id" in (latest.metadata or {}):
        return latest
    if decisions.filter(metadata__has_key="canonical_entity_id").exists():
        raise GraphIdentityResolutionError(
            "source_mapping_not_latest",
            "a prior canonical mapping is superseded by a later identity decision",
        )
    return None


def resolve_reviewed_source_occurrence(entity, *, database_alias: str):
    """Resolve a staged occurrence only through its latest artifact-backed mapping.

    Unmapped occurrences remain isolated source entities. Invalid or stale mapping
    evidence fails closed, so restaging cannot silently recreate a proxy node.
    """

    from django.core.exceptions import ValidationError
    from ai_knowledge.models import GraphReviewStatus, KnowledgeEntity

    if entity.authority_kind != "source_occurrence":
        return entity
    decision = _canonical_mapping_decision(entity, database_alias=database_alias)
    if decision is None:
        return entity
    metadata = decision.metadata or {}
    canonical_id = str(metadata.get("canonical_entity_id") or "")
    if (
        decision.decision != GraphReviewStatus.ACCEPTED
        or entity.review_status != GraphReviewStatus.PENDING
        or entity.graph_eligible
        or decision.authority_kind_snapshot != entity.authority_kind
        or decision.authority_ref_snapshot != entity.authority_ref
        or metadata.get("entity_graph_eligible_after_decision") is not False
        or metadata.get("source_occurrence_id") != str(entity.id)
        or not canonical_id
        or not _review_artifact_matches(decision, entity=entity, canonical_entity_id=canonical_id)
    ):
        raise GraphIdentityResolutionError(
            "source_mapping_review_invalid",
            "source occurrence mapping is missing a matching accepted review artifact",
        )
    try:
        canonical = KnowledgeEntity.objects.using(database_alias).get(pk=canonical_id)
    except (KnowledgeEntity.DoesNotExist, ValueError, ValidationError) as exc:
        raise GraphIdentityResolutionError(
            "canonical_target_missing",
            "reviewed canonical identity target no longer exists",
        ) from exc
    if (
        canonical.id == entity.id
        or canonical.tenant_key != entity.tenant_key
        or canonical.corpus_id != entity.corpus_id
        or canonical.entity_type != entity.entity_type
    ):
        raise GraphIdentityResolutionError(
            "canonical_target_scope_mismatch",
            "canonical target must be a different entity of the same type, tenant, and corpus",
        )
    validate_canonical_identity_target(canonical, database_alias=database_alias)
    return canonical


def resolve_candidate_identity_mapping(candidate, *, database_alias: str) -> dict | None:
    """Validate any occurrence mapping on a staged candidate.

    Candidate object foreign keys are redirected to the reviewed canonical
    entity during mapping. The append-only source decision therefore provides
    the reverse binding from a candidate ID to its source occurrence. Recheck
    the decision artifact, target, mentions, and exact source-row fingerprint
    whenever the candidate is admitted or published.
    """

    from ai_knowledge.models import KnowledgeEntity, KnowledgeEntityMention, KnowledgeEntityReviewDecision

    source_entities = KnowledgeEntity.objects.using(database_alias).filter(
        tenant_key=candidate.tenant_key,
        corpus_id=candidate.corpus_id,
        authority_kind="source_occurrence",
    )
    candidate_id = str(candidate.id)
    decisions = KnowledgeEntityReviewDecision.objects.using(database_alias).filter(
        entity__in=source_entities,
        metadata__has_key="mapped_candidate_ids",
    )
    if connections[database_alias].vendor == "postgresql":
        decisions = decisions.filter(metadata__mapped_candidate_ids__contains=[candidate_id])
    decisions = decisions.select_related("entity").order_by("-created_at", "-id")
    matches = [
        item
        for item in decisions
        if candidate_id in [str(value) for value in ((item.metadata or {}).get("mapped_candidate_ids") or [])]
    ]
    if not matches:
        return None
    if len(matches) != 1:
        raise GraphIdentityResolutionError(
            "candidate_identity_mapping_ambiguous",
            "candidate is bound to more than one source-occurrence identity review",
        )

    decision = matches[0]
    source = decision.entity
    metadata = decision.metadata or {}
    if metadata.get("source_occurrence_id") != str(source.id):
        raise GraphIdentityResolutionError(
            "candidate_identity_mapping_invalid",
            "mapping decision does not bind its source occurrence",
        )
    canonical = resolve_reviewed_source_occurrence(source, database_alias=database_alias)
    if canonical.id != candidate.object_id:
        raise GraphIdentityResolutionError(
            "candidate_identity_mapping_target_mismatch",
            "candidate endpoint differs from its reviewed canonical identity target",
        )

    attributes = candidate.attributes if isinstance(candidate.attributes, dict) else {}
    raw_line = attributes.get("raw_line")
    if not isinstance(raw_line, str):
        raise GraphIdentityResolutionError(
            "candidate_identity_mapping_row_missing",
            "mapped candidate no longer has its source row text",
        )
    try:
        actual_source_ref = source_occurrence_authority_ref(
            str(source.entity_type),
            source.canonical_name,
            source_version_id=candidate.source_version.version_id,
            source_chunk_id=candidate.source_chunk.chunk_id,
            raw_line=raw_line,
        )
    except (AttributeError, TypeError) as exc:
        raise GraphIdentityResolutionError(
            "candidate_identity_mapping_row_invalid",
            "candidate source-row binding is incomplete",
        ) from exc
    if actual_source_ref != source.authority_ref:
        raise GraphIdentityResolutionError(
            "candidate_identity_mapping_row_mismatch",
            "candidate version, chunk, name, or raw row differs from the reviewed occurrence",
        )

    recorded_mentions = sorted(str(value) for value in (metadata.get("source_mention_ids") or []))
    actual_mentions = sorted(
        str(value)
        for value in KnowledgeEntityMention.objects.using(database_alias)
        .filter(entity=source)
        .values_list("id", flat=True)
    )
    if recorded_mentions != actual_mentions:
        raise GraphIdentityResolutionError(
            "candidate_identity_mapping_mentions_mismatch",
            "source occurrence mentions differ from the reviewed mapping receipt",
        )
    return {
        "source_occurrence_id": str(source.id),
        "canonical_entity_id": str(canonical.id),
        "review_id": str(decision.id),
        "artifact_sha256": decision.artifact_sha256,
        "source_authority_ref": source.authority_ref,
    }


def evidence_binding_signature(evidence) -> tuple[tuple[str, str, str], ...] | None:
    """Normalize a coverage receipt without discarding source-version bindings."""

    if not isinstance(evidence, list):
        return None
    normalized = []
    for item in evidence:
        if not isinstance(item, dict):
            return None
        candidate_id = item.get("candidate_id")
        version_id = item.get("document_version_id")
        chunk_id = item.get("chunk_id")
        if not all(isinstance(value, str) and value for value in (candidate_id, version_id, chunk_id)):
            return None
        normalized.append((candidate_id, version_id, chunk_id))
    return tuple(sorted(normalized))


def coverage_evidence_matches(stored_evidence, expected_evidence) -> bool:
    stored = evidence_binding_signature(stored_evidence)
    expected = evidence_binding_signature(expected_evidence)
    return stored is not None and expected is not None and stored == expected


@dataclass(frozen=True)
class ExtractedRelationRow:
    predicate: str
    object_type: str
    object_name: str
    attributes: dict[str, str]
    raw_line: str
    confidence: Decimal

    def __post_init__(self) -> None:
        if self.predicate not in ALLOWED_PREDICATES:
            raise ValueError(f"Unsupported graph predicate: {self.predicate}")
        if not self.object_name.strip():
            raise ValueError("Relation object name cannot be blank")


def _section_predicate(heading: str) -> tuple[str, str] | None:
    value = fold_text(_strip_markdown_emphasis(heading))
    if "hoi dong quan tri" in value:
        return HAS_BOARD_MEMBER, "person"
    if any(term in value for term in ("ban tong giam doc", "ban dieu hanh", "ban giam doc")):
        return HAS_EXECUTIVE, "person"
    if "cong ty lien ket" in value or "cong ty lien doanh" in value:
        return HAS_ASSOCIATE, "organization"
    if "cong ty con" in value:
        return HAS_SUBSIDIARY, "organization"
    if any(term in value for term in ("co cau to chuc", "cau truc doanh nghiep", "cau truc tap doan")):
        return HAS_SUBSIDIARY, "organization"
    return None


def _strip_markdown_emphasis(value: str) -> str:
    stripped = value.strip()
    match = _MARKDOWN_EMPHASIS_RE.match(stripped)
    return match.group(1).strip() if match else stripped


def _plain_heading(line: str) -> bool:
    value = _strip_markdown_emphasis(line)
    if not value or "|" in value or len(value) > 180:
        return False
    letters = [char for char in value if char.isalpha()]
    if not letters:
        return False
    return value == value.upper()


def _semantic_boundary_heading(line: str) -> bool:
    """Return true only for headings that actually end a relation section.

    OCR/Markdown exports repeat uppercase company names and report titles on
    every page. Treating every uppercase line as a boundary silently drops
    continuation rows, so the allowlist is intentionally semantic.
    """

    value = fold_text(_strip_markdown_emphasis(line))
    return any(term in value for term in (
        "ban kiem soat",
        "uy ban kiem toan",
        "nguoi dai dien theo phap luat",
        "kiem toan vien",
        "trach nhiem cua ban tong giam doc",
        "trach nhiem cua hoi dong quan tri",
        "bao cao cua ban tong giam doc",
        "bao cao kiem toan doc lap",
        "y kien cua kiem toan vien",
    ))


def _clean_object_name(value: str) -> str:
    cleaned = value.strip(" .;:-")
    while True:
        reduced = _ORGANIZATION_FOOTNOTE_RE.sub("", cleaned).strip(" .;:-")
        if reduced == cleaned:
            return cleaned
        cleaned = reduced


def _looks_organization_name(value: str) -> bool:
    folded = fold_text(value)
    if len(folded) < 4 or not any(character.isalpha() for character in folded):
        return False
    if folded in {"khong", "khong co", "none", "n a"}:
        return False
    if re.fullmatch(r"[\d\s.,()%+\-/]+", value.strip()):
        return False
    return not any(term in folded for term in ("tien luong cua", "thu lao cua", "tong cong"))


def _organization_group(cells: list[str], raw_line: str) -> tuple[str, str | None] | None:
    """Recognize group labels without mistaking an entity name for a label."""

    nonempty = [cell for cell in cells if cell.strip()]
    if len(nonempty) != 1 and "**" not in raw_line:
        return None
    value = fold_text(" ".join(nonempty))
    if "cong ty lien ket" in value or "cong ty lien doanh" in value:
        return HAS_ASSOCIATE, None
    if "cong ty con truc tiep" in value or "so huu truc tiep" in value:
        return HAS_SUBSIDIARY, "direct"
    if "cong ty con gian tiep" in value or "so huu gian tiep" in value:
        return HAS_SUBSIDIARY, "indirect"
    return None


def _table_cells(line: str) -> list[str]:
    if "|" not in line:
        return []
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_header_or_separator(cells: list[str]) -> bool:
    if not cells or all(not cell for cell in cells):
        return True
    if all(_TABLE_SEPARATOR_RE.match(cell.replace(" ", "")) for cell in cells if cell):
        return True
    folded = " ".join(fold_text(cell) for cell in cells)
    return any(
        term in folded
        for term in (
            "ho va ten chuc vu",
            "ho ten chuc danh",
            "ten cong ty ty le",
            "ten don vi ty le",
            "stt ho va ten",
            "stt ten cong ty",
        )
    )


@dataclass(frozen=True)
class _TableSpec:
    name_index: int
    role_index: int | None = None


def _table_spec(cells: list[str], object_type: str) -> _TableSpec | None:
    folded = [fold_text(cell) for cell in cells]
    if object_type == "person":
        name_index = next(
            (
                index
                for index, value in enumerate(folded)
                if "ho va ten" in value or value in {"ho ten", "thanh vien"}
            ),
            None,
        )
        role_index = next(
            (
                index
                for index, value in enumerate(folded)
                if any(term in value for term in ("chuc vu", "chuc danh", "vai tro"))
            ),
            None,
        )
        return _TableSpec(name_index=name_index, role_index=role_index) if name_index is not None and role_index is not None else None
    name_index = next(
        (
            index
            for index, value in enumerate(folded)
            if value == "ten" or any(
                term in value
                for term in (
                    "ten cong ty", "ten don vi", "ten doanh nghiep", "khoan dau tu",
                    "cong ty con", "cong ty lien ket", "cong ty duoc dau tu",
                )
            )
        ),
        None,
    )
    return _TableSpec(name_index=name_index) if name_index is not None else None


def _attributes(
    cells: list[str],
    object_name: str,
    object_type: str,
    table_spec: _TableSpec,
    relation_scope: str | None = None,
) -> dict[str, str]:
    values: dict[str, str] = {}
    if object_type == "person" and table_spec.role_index is not None and table_spec.role_index < len(cells):
        role = cells[table_spec.role_index].strip()
        if role:
            values["role"] = role
        temporal_text = " | ".join(
            cell.strip()
            for index, cell in enumerate(cells)
            if index not in {table_spec.name_index, table_spec.role_index} and cell.strip()
        )
        if temporal_text:
            values["temporal_text"] = temporal_text
            values.update(_temporal_bounds(temporal_text))
    if object_type == "organization":
        percent = next((_PERCENT_RE.search(cell) for cell in cells if _PERCENT_RE.search(cell)), None)
        if percent:
            values["ownership_percent_text"] = percent.group("value").replace(",", ".")
        if relation_scope:
            values["relation_scope"] = relation_scope
    return values


def _temporal_bounds(value: str) -> dict[str, str]:
    dates: list[date] = []
    for pattern, candidate in ((_NUMERIC_DATE_RE, value), (_VI_DATE_RE, fold_text(value))):
        for match in pattern.finditer(candidate):
            try:
                dates.append(date(int(match.group("year")), int(match.group("month")), int(match.group("day"))))
            except ValueError:
                continue
    if not dates:
        return {}
    folded = fold_text(value)
    output: dict[str, str] = {}
    if any(term in folded for term in ("bo nhiem", "tu ngay", "ke tu", "bat dau")):
        output["valid_from"] = dates[0].isoformat()
    if any(term in folded for term in ("mien nhiem", "den ngay", "het nhiem ky", "tu nhiem", "thoi giu")):
        output["valid_to"] = dates[-1].isoformat()
    return output


def _person_predicate(role: str) -> str | None:
    value = fold_text(role)
    if any(term in value for term in ("hoi dong quan tri", "hdqt", "chu tich", "thanh vien hd", "uy vien")):
        return HAS_BOARD_MEMBER
    if any(
        term in value
        for term in (
            "tong giam doc",
            "pho tong giam doc",
            "giam doc",
            "ke toan truong",
            "ban dieu hanh",
        )
    ):
        return HAS_EXECUTIVE
    return None


def _role_matches_matrix(role: str, predicate: str) -> bool:
    inferred = _person_predicate(role)
    if inferred == predicate:
        return True
    folded = fold_text(role)
    return predicate == HAS_BOARD_MEMBER and any(
        term in folded for term in ("thanh vien", "pho chu tich")
    )


def _parallel_person_cells(name_cell: str, role_cell: str) -> tuple[tuple[str, str], ...]:
    """Split HTML-flattened roster cells only when columns align exactly.

    PDF-to-Markdown converters sometimes collapse a multi-row two-column table
    into one row whose name and role cells contain parallel ``<br>`` lists.
    Keeping the combined string creates a fake person entity. A mismatched
    column count is ambiguous and therefore yields no candidate.
    """

    names = tuple(part.strip(" .;:-") for part in _HTML_BREAK_RE.split(name_cell) if part.strip(" .;:-"))
    roles = tuple(part.strip() for part in _HTML_BREAK_RE.split(role_cell) if part.strip())
    if len(names) == 1 and len(roles) == 1:
        return ((names[0], roles[0]),)
    if len(names) > 1 and len(names) == len(roles):
        return tuple(zip(names, roles, strict=True))
    return ()


def extract_relation_rows(content: str) -> tuple[ExtractedRelationRow, ...]:
    """Extract conservative table-row candidates from governed relation sections.

    The output is candidate data only. It is not reviewed, complete or eligible
    for serving, and the function never invents a predicate outside the fixed
    allowlist.
    """

    current: tuple[str, str] | None = None
    table_spec: _TableSpec | None = None
    matrix_predicate: str | None = None
    relation_scope: str | None = None
    rows: list[ExtractedRelationRow] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        heading = _HEADING_RE.match(line)
        if heading:
            heading_text = heading.group(1)
            current = _section_predicate(heading_text)
            table_spec = None
            matrix_predicate = None
            relation_scope = (
                "indirect" if current and "gian tiep" in fold_text(heading_text)
                else "direct" if current and "truc tiep" in fold_text(heading_text)
                else None
            )
            continue
        emphasized = _MARKDOWN_EMPHASIS_RE.match(line)
        if emphasized:
            emphasized_text = emphasized.group(1).strip()
            identified_section = _section_predicate(emphasized_text)
            if identified_section is not None:
                current = identified_section
                table_spec = None
                matrix_predicate = None
                relation_scope = (
                    "indirect" if "gian tiep" in fold_text(emphasized_text)
                    else "direct" if "truc tiep" in fold_text(emphasized_text)
                    else None
                )
                continue
            if _semantic_boundary_heading(emphasized_text):
                current = None
                table_spec = None
                matrix_predicate = None
                relation_scope = None
                continue
        if _plain_heading(line):
            identified_section = _section_predicate(line)
            if identified_section is not None:
                current = identified_section
                table_spec = None
                matrix_predicate = None
                relation_scope = (
                    "indirect" if "gian tiep" in fold_text(line)
                    else "direct" if "truc tiep" in fold_text(line)
                    else None
                )
                continue
            if _semantic_boundary_heading(line):
                current = None
                table_spec = None
                matrix_predicate = None
                relation_scope = None
                continue
        if current is not None and current[1] == "person":
            bullet = _PERSON_BULLET_RE.match(line)
            if bullet:
                name = bullet.group("name").strip(" .;:-")
                role = bullet.group("role").strip()
                attributes = {"role": role, **_temporal_bounds(role)}
                rows.append(ExtractedRelationRow(
                    predicate=current[0],
                    object_type="person",
                    object_name=name,
                    attributes=attributes,
                    raw_line=raw_line,
                    confidence=Decimal("0.8000"),
                ))
                continue
        cells = _table_cells(line)
        if len(cells) >= 3:
            first = fold_text(cells[0])
            if "hoi dong quan tri" in first:
                matrix_predicate = HAS_BOARD_MEMBER
            elif any(term in first for term in ("ban tong giam doc", "ban dieu hanh", "ban giam doc")):
                matrix_predicate = HAS_EXECUTIVE
            elif first and not first.isdigit() and not _TABLE_SEPARATOR_RE.match(first.replace(" ", "")):
                matrix_predicate = None
            if matrix_predicate and (not first or first.isdigit() or "hoi dong quan tri" in first or "ban " in first):
                object_name = cells[1].strip(" .;:-")
                role = cells[2].strip()
                appended = False
                for split_name, split_role in _parallel_person_cells(object_name, role):
                    folded_name = fold_text(split_name)
                    if (
                        len(folded_name) >= 4
                        and "**" not in split_name
                        and _role_matches_matrix(split_role, matrix_predicate)
                    ):
                        rows.append(
                            ExtractedRelationRow(
                                predicate=matrix_predicate,
                                object_type="person",
                                object_name=split_name,
                                attributes={"role": split_role, **_temporal_bounds(split_role)},
                                raw_line=raw_line,
                                confidence=Decimal("0.8500"),
                            )
                        )
                        appended = True
                if appended:
                    continue
        elif matrix_predicate and len(cells) == 2:
            object_name = cells[0].strip(" .;:-")
            role = cells[1].strip()
            appended = False
            for split_name, split_role in _parallel_person_cells(object_name, role):
                folded_name = fold_text(split_name)
                if (
                    len(folded_name) >= 4
                    and not _TABLE_SEPARATOR_RE.match(folded_name.replace(" ", ""))
                    and "**" not in split_name
                    and _role_matches_matrix(split_role, matrix_predicate)
                ):
                    rows.append(
                        ExtractedRelationRow(
                            predicate=matrix_predicate,
                            object_type="person",
                            object_name=split_name,
                            attributes={"role": split_role, **_temporal_bounds(split_role)},
                            raw_line=raw_line,
                            confidence=Decimal("0.8500"),
                        )
                    )
                    appended = True
            if appended:
                continue
        if current is None:
            continue
        if len(cells) < 2:
            # Page breaks and repeated report headers commonly occur inside a
            # continued Markdown table. Preserve the last explicit table
            # schema until a semantic boundary or a new table header appears.
            continue
        predicate, object_type = current
        if object_type == "organization":
            group = _organization_group(cells, raw_line)
            if group is not None:
                predicate, relation_scope = group
                current = (predicate, "organization")
                table_spec = None
                continue
        if all(_TABLE_SEPARATOR_RE.match(cell.replace(" ", "")) for cell in cells if cell):
            continue
        candidate_spec = _table_spec(cells, object_type)
        row_has_measure = any(
            _PERCENT_RE.search(cell)
            or bool(re.fullmatch(r"[\s\d.,()%+\-/]+", cell.strip()))
            for index, cell in enumerate(cells)
            if index != candidate_spec.name_index
        ) if candidate_spec is not None else False
        if candidate_spec is not None and (table_spec is None or not row_has_measure):
            table_spec = candidate_spec
            continue
        if table_spec is None:
            if object_type == "person" and len(cells) >= 2:
                object_name = cells[0].strip(" .;:-")
                role = cells[1].strip()
                folded_name = fold_text(object_name)
                if (
                    len(folded_name) >= 4
                    and not _TABLE_SEPARATOR_RE.match(folded_name.replace(" ", ""))
                    and "**" not in object_name
                    and any(prefix in folded_name.split()[:1] for prefix in ("ong", "ba", "mr", "ms", "mrs"))
                ):
                    temporal_text = " | ".join(cell.strip() for cell in cells[2:] if cell.strip())
                    attributes = {"role": role}
                    if temporal_text:
                        attributes["temporal_text"] = temporal_text
                        attributes.update(_temporal_bounds(temporal_text))
                    rows.append(ExtractedRelationRow(
                        predicate=predicate,
                        object_type=object_type,
                        object_name=object_name,
                        attributes=attributes,
                        raw_line=raw_line,
                        confidence=Decimal("0.7500"),
                    ))
            continue
        if table_spec.name_index >= len(cells):
            table_spec = None
            continue
        object_name = cells[table_spec.name_index].strip(" .;:-")
        if object_type == "organization":
            object_name = _clean_object_name(object_name)
        folded_name = fold_text(object_name)
        if (
            len(folded_name) < 4
            or folded_name in {"khong", "khong co", "none", "n a"}
            or "**" in object_name
            or any(term in folded_name for term in ("tien luong cua", "thu lao cua", "tong cong"))
            or (object_type == "organization" and not _looks_organization_name(object_name))
        ):
            continue
        attributes = _attributes(cells, object_name, object_type, table_spec, relation_scope)
        if object_type == "person":
            parallel = _parallel_person_cells(object_name, attributes.get("role", ""))
            if not parallel:
                continue
            if len(parallel) > 1:
                for split_name, split_role in parallel:
                    inferred_predicate = _person_predicate(split_role)
                    rows.append(ExtractedRelationRow(
                        predicate=inferred_predicate or current[0],
                        object_type=object_type,
                        object_name=split_name,
                        attributes={"role": split_role, **_temporal_bounds(split_role)},
                        raw_line=raw_line,
                        confidence=Decimal("0.7000"),
                    ))
                continue
            inferred_predicate = _person_predicate(attributes.get("role", ""))
            predicate = inferred_predicate or current[0]
        rows.append(
            ExtractedRelationRow(
                predicate=predicate,
                object_type=object_type,
                object_name=object_name,
                attributes=attributes,
                raw_line=raw_line,
                confidence=Decimal("0.7000"),
            )
        )
    return tuple(rows)


def identity_warning_codes(metadata: dict, ticker_tax_codes: Iterable[str]) -> tuple[str, ...]:
    tax_code = str(metadata.get("tax_code") or "").strip()
    codes = {value for value in ticker_tax_codes if value}
    warnings: list[str] = []
    if not tax_code:
        warnings.append("missing_tax_code")
    elif tax_code == "0123456789":
        warnings.append("placeholder_tax_code")
    if len(codes) > 1:
        warnings.append("inconsistent_tax_code")
    if not str(metadata.get("company_name") or "").strip():
        warnings.append("missing_company_name")
    return tuple(warnings)


def graph_candidate_eligibility(
    *,
    subject_review_status: str,
    object_review_status: str,
    source_lifecycle: str,
    source_answer_acceptance: str,
    source_active: bool,
    known_as_of: datetime | None,
    access_policy_key: str,
) -> tuple[bool, str]:
    if subject_review_status != "accepted" or object_review_status != "accepted":
        return False, "unresolved_entity_identity"
    if not source_active or source_lifecycle != "published" or source_answer_acceptance != "accepted":
        return False, "source_not_answer_eligible"
    if known_as_of is None:
        return False, "missing_known_as_of"
    if access_policy_key in {"", "rights-pending", "rights-rejected"}:
        return False, "source_rights_not_approved"
    return True, ""
