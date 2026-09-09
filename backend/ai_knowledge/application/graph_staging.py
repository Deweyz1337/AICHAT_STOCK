from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Iterable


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

_HEADING_RE = re.compile(r"^#{1,6}\s*(.+?)\s*$")
_TABLE_SEPARATOR_RE = re.compile(r"^:?-{3,}:?$")
_FINANCIAL_YEAR_HEADER_RE = re.compile(r"^(?:nam\s+)?20\d{2}$")
_SPACE_RE = re.compile(r"\s+")
_PERCENT_RE = re.compile(r"(?P<value>\d{1,3}(?:[.,]\d+)?)\s*%")
_NUMERIC_DATE_RE = re.compile(r"(?<!\d)(?P<day>\d{1,2})[/-](?P<month>\d{1,2})[/-](?P<year>20\d{2})(?!\d)")
_VI_DATE_RE = re.compile(
    r"ngay\s+(?P<day>\d{1,2})\s+thang\s+(?P<month>\d{1,2})\s+nam\s+(?P<year>20\d{2})",
    re.IGNORECASE,
)
_TEMPORAL_CLAUSE_RE = re.compile(r"(?:<br\s*/?>|\||;|,|\n)", re.IGNORECASE)
_PARENTHETICAL_RE = re.compile(r"\(([^()]*)\)")
_MARKDOWN_EMPHASIS_RE = re.compile(r"^(?:\*\*|__)(.+?)(?:\*\*|__)$")
_SINGLE_MARKDOWN_EMPHASIS_RE = re.compile(r"^\*(?!\*)(.+?)(?<!\*)\*\s*$")
_ORGANIZATION_FOOTNOTE_RE = re.compile(
    r"\s*(?:\*+\s*)?\((?:i{1,4}|iv|v|vi{0,3}|thuyet\s+minh.+?)\)\s*\**$",
    re.IGNORECASE,
)
_ORGANIZATION_LEGAL_NAME_RE = re.compile(
    r"^(?:cong ty\s+(?:tnhh|co phan|jsc|ltd|limited|corporation|corp)\b|"
    r"(?:tnhh|co phan|jsc|ltd|limited|corporation|corp)\b)"
)
_PERSON_BULLET_RE = re.compile(
    r"^(?:[-*+]\s+)(?P<name>(?:Ông|Bà|Mr\.?|Ms\.?|Mrs\.?)\s+.+?)\s+-\s+(?P<role>.+)$",
    re.IGNORECASE,
)
_PERSON_INLINE_RE = re.compile(
    r"^(?P<name>(?:Ông|Bà|Mr\.?|Ms\.?|Mrs\.?)\s+.+?)\s+-\s+(?P<role>.+)$",
    re.IGNORECASE,
)
_HTML_BREAK_RE = re.compile(r"\s*<br\s*/?>\s*", re.IGNORECASE)


def fold_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    ascii_text = "".join(char for char in normalized if not unicodedata.combining(char))
    return _SPACE_RE.sub(" ", re.sub(r"[^a-z0-9%]+", " ", ascii_text)).strip()


def _normalize_temporal_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    return "".join(char for char in normalized if not unicodedata.combining(char))


def authority_ref(entity_type: str, canonical_name: str) -> str:
    normalized = fold_text(canonical_name)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"derived:{entity_type}:{digest}"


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
    governing_body_hits = sum(
        (
            "hoi dong quan tri" in value,
            any(term in value for term in ("ban tong giam doc", "ban dieu hanh", "ban giam doc", "tong giam doc")),
            "ban kiem soat" in value,
        )
    )
    if governing_body_hits > 1:
        # A heading such as a remuneration note's
        # ``Hội đồng quản trị, Ban Tổng Giám đốc và Ban Kiểm soát`` names a
        # mixed population, not a board roster. Keep the section ungoverned
        # until an explicit dedicated body heading or role-bearing row sets a
        # narrower relation scope.
        return None
    if "hoi dong quan tri" in value:
        return HAS_BOARD_MEMBER, "person"
    if any(term in value for term in ("ban tong giam doc", "ban dieu hanh", "ban giam doc", "tong giam doc")):
        return HAS_EXECUTIVE, "person"
    if "cong ty lien ket" in value or "cong ty lien doanh" in value:
        return HAS_ASSOCIATE, "organization"
    if "cong ty con" in value:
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
    if re.match(r"^(?:tai ngay|so du dau|so du cuoi|lai tu|lo tu|co tuc tu|phan lai|phan lo|thoai von dau tu)\b", folded):
        return False
    if re.fullmatch(r"[\d\s.,()%+\-/]+", value.strip()):
        return False
    if any(pattern in folded for pattern in _ASSOCIATE_MOVEMENT_LABELS):
        return False
    return not any(term in folded for term in ("tien luong cua", "thu lao cua", "tong cong"))


def _has_explicit_organization_name_evidence(value: str) -> bool:
    """Require a legal-entity marker for names inferred from unlabeled columns."""

    return bool(_ORGANIZATION_LEGAL_NAME_RE.match(fold_text(value)))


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
    organization_name_evidence_required: bool = False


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
    if name_index is not None:
        return _TableSpec(name_index=name_index)
    if (
        object_type == "organization"
        and len(folded) >= 2
        and not folded[0]
        and all(_FINANCIAL_YEAR_HEADER_RE.fullmatch(value) for value in folded[1:])
    ):
        # Some financial-note tables omit the organization-column label and
        # start with a blank cell before the reporting-year headers. Infer the
        # name column only from that explicit header shape; arbitrary tables
        # must not default to their first cell.
        return _TableSpec(name_index=0, organization_name_evidence_required=True)
    return None


def _organization_scope_marker(line: str) -> tuple[str, str | None] | None:
    """Recognize organization-table labels that are not Markdown headings.

    Financial-report exports commonly use one-star emphasis for labels such as
    ``*Danh sách các công ty liên kết:*`` and prose labels for branch tables.
    Without handling those labels, the previous organization scope leaked into
    the next table and turned associates or branches into subsidiaries.
    """

    stripped = line.strip()
    emphasized = _SINGLE_MARKDOWN_EMPHASIS_RE.match(stripped)
    value = emphasized.group(1).strip() if emphasized else stripped
    folded = fold_text(value)
    if not emphasized and not any(
        folded.startswith(prefix)
        for prefix in (
            "thong tin ve cong ty",
            "thong tin chi tiet ve cong ty",
            "danh sach cac cong ty",
            "danh sach cong ty",
        )
    ):
        return None
    if "cong ty lien ket" in folded or "cong ty lien doanh" in folded:
        return HAS_ASSOCIATE, None
    if "cong ty con gian tiep" in folded or "so huu gian tiep" in folded:
        return HAS_SUBSIDIARY, "indirect"
    if "cong ty con truc tiep" in folded or "so huu truc tiep" in folded:
        return HAS_SUBSIDIARY, "direct"
    if "cong ty con" in folded:
        return HAS_SUBSIDIARY, None
    return None


def _is_organization_scope_boundary(line: str) -> bool:
    folded = fold_text(line)
    return any(
        phrase in folded
        for phrase in (
            "thong tin ve cac chi nhanh",
            "thong tin ve chi nhanh",
            "danh sach cac chi nhanh",
            "thong tin ve cac van phong dai dien",
            "danh sach cac van phong dai dien",
        )
    )


def organization_source_scope(*, content: str, raw_line: str = "", candidate_name: str = "") -> str | None:
    """Return the nearest explicit organization-table scope for a source row.

    This is evidence classification only.  It does not approve a candidate or
    infer a relationship when a source scope is absent.
    """

    lines = content.splitlines()
    target = str(raw_line or "").strip()
    if not target or "\n" in target or "\r" in target:
        return None
    matching_indexes = [index for index, line in enumerate(lines) if line.strip() == target]
    if len(matching_indexes) != 1:
        return None
    row_index = matching_indexes[0]
    for index in range(row_index, -1, -1):
        line = lines[index]
        if _is_organization_scope_boundary(line):
            return "branch"
        folded_line = fold_text(line)
        if "ten cong ty lien ket" in folded_line or "ten cong ty lien doanh" in folded_line:
            return "associate"
        if "ten cong ty con" in folded_line:
            return "subsidiary"
        marker = _organization_scope_marker(line)
        if marker is not None:
            return "associate" if marker[0] == HAS_ASSOCIATE else "subsidiary"
        heading = _HEADING_RE.match(line.strip())
        if heading:
            return None
        if _plain_heading(line):
            return None
    return None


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
            values.update(_role_aware_temporal_bounds(role, temporal_text))
    if object_type == "organization":
        percent = next((_PERCENT_RE.search(cell) for cell in cells if _PERCENT_RE.search(cell)), None)
        if percent:
            values["ownership_percent_text"] = percent.group("value").replace(",", ".")
        if relation_scope:
            values["relation_scope"] = relation_scope
    return values


def _extract_dates(value: str) -> list[date]:
    candidates: list[tuple[int, date]] = []
    normalized = _normalize_temporal_text(value)
    for match in _NUMERIC_DATE_RE.finditer(normalized):
        try:
            candidates.append((
                match.start(),
                date(
                    int(match.group("year")),
                    int(match.group("month")),
                    int(match.group("day")),
                ),
            ))
        except ValueError:
            continue
    for match in _VI_DATE_RE.finditer(normalized):
        try:
            candidates.append((
                match.start(),
                date(
                    int(match.group("year")),
                    int(match.group("month")),
                    int(match.group("day")),
                ),
            ))
        except ValueError:
            continue
    candidates.sort(key=lambda value: value[0])
    return [item[1] for item in candidates]


def _temporal_bounds(value: str) -> dict[str, str]:
    clauses = tuple(part.strip() for part in _TEMPORAL_CLAUSE_RE.split(value) if part.strip())
    if not clauses:
        clauses = (value.strip(),)

    from_dates: list[str] = []
    to_dates: list[str] = []
    for clause in clauses:
        folded = _normalize_temporal_text(clause)
        dates = _extract_dates(clause)
        if not dates:
            continue
        if any(term in folded for term in _TEMPORAL_START_KEYWORDS):
            from_dates.append(dates[0].isoformat())
        if any(term in folded for term in _TEMPORAL_END_KEYWORDS) and not _RESIGNATION_REQUEST_RE.search(folded):
            to_dates.append(dates[-1].isoformat())

    output: dict[str, str] = {}
    if from_dates:
        output["valid_from"] = from_dates[0]
    if to_dates:
        output["valid_to"] = to_dates[-1]
    return output


def _person_predicate(role: str) -> str | None:
    value = fold_text(role)
    if any(term in value for term in ("hoi dong quan tri", "hdqt", "chu tich", "thanh vien hd", "uy vien")):
        return HAS_BOARD_MEMBER
    if "tgd" in value.split() or any(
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


_ROLE_REFERENCE_TERMS = (
    "hoi dong quan tri",
    "hdqt",
    "chu tich",
    "thanh vien",
    "pho tgd",
    "tong giam doc",
    "giam doc",
    "ke toan truong",
    "ban dieu hanh",
    "truong ban",
)
_ROLE_TEMPORAL_WORDS = frozenset(
    {
        "bo",
        "nhiem",
        "mien",
        "ngay",
        "thang",
        "nam",
        "tu",
        "ke",
        "bat",
        "dau",
        "den",
        "het",
        "ky",
        "thoi",
        "giu",
    }
)
_TEMPORAL_START_KEYWORDS = ("bo nhiem", "tu ngay", "ke tu", "bat dau", "hieu luc tu")
_TEMPORAL_END_KEYWORDS = ("mien nhiem", "tu niem", "den ngay", "het nhiem ky", "tu nhiem", "thoi giu", "chuyen giao")
_RESIGNATION_REQUEST_RE = re.compile(r"don\s+xin\s+tu\s+(?:nhiem|niem)", re.IGNORECASE)
_ASSOCIATE_MOVEMENT_LABELS = (
    "tai ngay",
    "so du dau",
    "so du cuoi",
    "lai tu",
    "lo tu",
    "co tuc tu",
    "phan lai",
    "phan lo",
    "thoai von dau tu",
    "tien luong cua",
    "thu lao cua",
    "tong cong",
    "gop them von",
    "tang do thay doi phuong phap hop nhat",
    "phan loi nhuan cua tap doan trong ket qua kinh doanh cua cong ty lien ket",
    "co tuc nhan duoc",
    "tang giam khac",
    "tang (giam) khac",
    "gop von vao cong ty lien ket",
)


def _role_signature(value: str) -> str:
    """Return the leading role while ignoring temporal wording and dates."""

    # A roster may render the current and former roles as
    # ``Current role (from date) and Former role (to date)``. The first role
    # is the one represented by the row; later role text must not widen it.
    value = value.split("(", 1)[0]
    tokens = (
        token
        for token in fold_text(value).split()
        if token not in _ROLE_TEMPORAL_WORDS and not token.isdigit()
    )
    return " ".join(tokens)


def _role_aware_temporal_text(role: str, temporal_text: str) -> str:
    """Exclude only explicitly different-role parenthetical qualifiers.

    The original qualifier remains in ``temporal_text``. This filtered value is
    used only for derived bounds, so a former role's end date cannot become the
    current role's end date while the source wording remains auditable.
    """

    current_signature = _role_signature(role)
    if not current_signature:
        return temporal_text

    def keep_or_remove(match: re.Match[str]) -> str:
        qualifier = match.group(1)
        folded = fold_text(qualifier)
        if not any(term in folded for term in _ROLE_REFERENCE_TERMS):
            segment_prefix = fold_text(temporal_text[: match.start()])
            if " va " in segment_prefix:
                segment_prefix = segment_prefix.rsplit(" va ", 1)[-1]
            if " and " in segment_prefix:
                segment_prefix = segment_prefix.rsplit(" and ", 1)[-1]
            segment_signature = _role_signature(segment_prefix)
            if segment_signature and segment_signature != current_signature:
                return ""
            return match.group(0)
        if _role_signature(qualifier) != current_signature:
            return ""
        return match.group(0)

    return _PARENTHETICAL_RE.sub(keep_or_remove, temporal_text)


def _role_aware_temporal_bounds(role: str, temporal_text: str) -> dict[str, str]:
    """Derive current-role bounds without losing raw temporal qualifiers."""

    bounds = _temporal_bounds(_role_aware_temporal_text(role, role))
    if temporal_text:
        bounds.update(_temporal_bounds(_role_aware_temporal_text(role, temporal_text)))
    return bounds


def _person_attributes(role: str, temporal_text: str = "") -> dict[str, str]:
    attributes = {"role": role}
    if temporal_text:
        attributes["temporal_text"] = temporal_text
        attributes.update(_role_aware_temporal_bounds(role, temporal_text))
    else:
        attributes.update(_role_aware_temporal_bounds(role, ""))
    return attributes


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
    column count yields no candidate, except for one person's parenthesized
    temporal role continuation with an explicit, parseable date.
    """

    names = tuple(part.strip(" .;:-") for part in _HTML_BREAK_RE.split(name_cell) if part.strip(" .;:-"))
    roles = tuple(part.strip() for part in _HTML_BREAK_RE.split(role_cell) if part.strip())
    if len(names) == 1 and len(roles) == 1:
        return ((names[0], roles[0]),)
    if len(names) == 1 and len(roles) > 1 and all(
        part.startswith("(") and part.endswith(")") and _temporal_bounds(part)
        for part in roles[1:]
    ):
        return ((names[0], " ".join(roles)),)
    if len(names) > 1 and len(names) == len(roles):
        return tuple(zip(names, roles, strict=True))
    return ()


def _inline_person_cells(value: str) -> tuple[tuple[str, str], ...]:
    """Parse aligned honorific/name-role entries from one matrix cell."""

    pairs = []
    for part in _HTML_BREAK_RE.split(value):
        match = _PERSON_INLINE_RE.match(part.strip())
        if match:
            pairs.append((match.group("name").strip(" .;:-"), match.group("role").strip()))
    return tuple(pairs)


def _person_temporal_continuation(cells: list[str]) -> str | None:
    """Recognize a date-bearing continuation row with no name or role."""

    if len(cells) < 3 or cells[0].strip() or cells[1].strip():
        return None
    temporal_text = " | ".join(cell.strip() for cell in cells[2:] if cell.strip())
    return temporal_text if _temporal_bounds(temporal_text) else None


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
    last_person_row_index: int | None = None
    rows: list[ExtractedRelationRow] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if _is_organization_scope_boundary(line):
            current = None
            table_spec = None
            matrix_predicate = None
            relation_scope = None
            last_person_row_index = None
            continue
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
            last_person_row_index = None
            continue
        organization_marker = _organization_scope_marker(line)
        if organization_marker is not None and (
            _SINGLE_MARKDOWN_EMPHASIS_RE.match(line)
            or "|" not in line
        ):
            current = (organization_marker[0], "organization")
            table_spec = None
            matrix_predicate = None
            relation_scope = organization_marker[1]
            last_person_row_index = None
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
                last_person_row_index = None
                continue
            if _semantic_boundary_heading(emphasized_text):
                current = None
                table_spec = None
                matrix_predicate = None
                relation_scope = None
                last_person_row_index = None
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
                last_person_row_index = None
                continue
            if _semantic_boundary_heading(line):
                current = None
                table_spec = None
                matrix_predicate = None
                relation_scope = None
                last_person_row_index = None
                continue
        if current is not None and current[1] == "person":
            bullet = _PERSON_BULLET_RE.match(line)
            if bullet:
                name = bullet.group("name").strip(" .;:-")
                role = bullet.group("role").strip()
                attributes = _person_attributes(role)
                rows.append(ExtractedRelationRow(
                    predicate=current[0],
                    object_type="person",
                    object_name=name,
                    attributes=attributes,
                    raw_line=raw_line,
                    confidence=Decimal("0.8000"),
                ))
                last_person_row_index = len(rows) - 1
                continue
        cells = _table_cells(line)
        if current is not None and current[1] == "person":
            temporal_continuation = _person_temporal_continuation(cells)
            if temporal_continuation is not None and last_person_row_index is not None:
                previous = rows[last_person_row_index]
                attributes = dict(previous.attributes)
                previous_temporal = attributes.get("temporal_text")
                attributes["temporal_text"] = " | ".join(
                    value for value in (previous_temporal, temporal_continuation) if value
                )
                attributes.update(
                    _role_aware_temporal_bounds(
                        attributes.get("role", ""),
                        temporal_continuation,
                    )
                )
                rows[last_person_row_index] = ExtractedRelationRow(
                    predicate=previous.predicate,
                    object_type=previous.object_type,
                    object_name=previous.object_name,
                    attributes=attributes,
                    raw_line=f"{previous.raw_line}\n{raw_line}",
                    confidence=previous.confidence,
                )
                continue
            # A continuation is valid only on the immediately following line;
            # unrelated text, rows, and blank lines must break the association.
            last_person_row_index = None
        if current is None and len(cells) >= 2:
            group = _organization_group(cells, raw_line)
            if group is not None:
                current = (group[0], "organization")
                table_spec = None
                matrix_predicate = None
                relation_scope = group[1]
                continue
            header_text = " ".join(fold_text(cell) for cell in cells)
            if "ten cong ty lien ket" in header_text or "ten cong ty lien doanh" in header_text:
                current = (HAS_ASSOCIATE, "organization")
                table_spec = _table_spec(cells, "organization")
                matrix_predicate = None
                relation_scope = None
                continue
            if "ten cong ty con" in header_text:
                current = (HAS_SUBSIDIARY, "organization")
                table_spec = _table_spec(cells, "organization")
                matrix_predicate = None
                relation_scope = (
                    "indirect" if "gian tiep" in header_text
                    else "direct" if "truc tiep" in header_text
                    else None
                )
                continue
        if len(cells) == 2:
            matrix_label = fold_text(cells[0])
            inline_predicate = (
                HAS_BOARD_MEMBER if "hoi dong quan tri" in matrix_label
                else HAS_EXECUTIVE if any(
                    term in matrix_label for term in ("ban tong giam doc", "ban dieu hanh", "ban giam doc")
                )
                else None
            )
            if inline_predicate is not None:
                current = (inline_predicate, "person")
                matrix_predicate = inline_predicate
                table_spec = None
                appended = False
                for object_name, role in _inline_person_cells(cells[1]):
                    if (
                        len(fold_text(object_name)) >= 4
                        and _role_matches_matrix(role, inline_predicate)
                    ):
                        rows.append(
                            ExtractedRelationRow(
                                predicate=inline_predicate,
                                object_type="person",
                                object_name=object_name,
                                attributes=_person_attributes(role),
                                raw_line=raw_line,
                                confidence=Decimal("0.8500"),
                            )
                        )
                        appended = True
                if appended:
                    last_person_row_index = len(rows) - 1
                    continue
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
                                attributes=_person_attributes(split_role),
                                raw_line=raw_line,
                                confidence=Decimal("0.8500"),
                            )
                        )
                        appended = True
                if appended:
                    last_person_row_index = len(rows) - 1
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
                            attributes=_person_attributes(split_role),
                            raw_line=raw_line,
                            confidence=Decimal("0.8500"),
                        )
                    )
                    appended = True
            if appended:
                last_person_row_index = len(rows) - 1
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
                if len(cells) >= 3 and fold_text(cells[0]) in {"ong", "ba", "mr", "ms", "mrs"}:
                    object_name = f"{cells[0].strip()} {cells[1].strip()}".strip(" .;:-")
                    role = cells[2].strip()
                    if _role_matches_matrix(role, predicate):
                        temporal_text = " | ".join(cell.strip() for cell in cells[3:] if cell.strip())
                        attributes = _person_attributes(role, temporal_text)
                        rows.append(ExtractedRelationRow(
                            predicate=predicate,
                            object_type=object_type,
                            object_name=object_name,
                            attributes=attributes,
                            raw_line=raw_line,
                            confidence=Decimal("0.7500"),
                        ))
                        last_person_row_index = len(rows) - 1
                    continue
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
                    attributes = _person_attributes(role, temporal_text)
                    rows.append(ExtractedRelationRow(
                        predicate=predicate,
                        object_type=object_type,
                        object_name=object_name,
                        attributes=attributes,
                        raw_line=raw_line,
                        confidence=Decimal("0.7500"),
                    ))
                    last_person_row_index = len(rows) - 1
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
            or (
                object_type == "organization"
                and (
                    not _looks_organization_name(object_name)
                    or (
                        table_spec.organization_name_evidence_required
                        and not _has_explicit_organization_name_evidence(object_name)
                    )
                )
            )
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
                        attributes=_person_attributes(split_role),
                        raw_line=raw_line,
                        confidence=Decimal("0.7000"),
                    ))
                last_person_row_index = len(rows) - 1
                continue
            object_name, role = parallel[0]
            attributes["role"] = role
            for key, value in _temporal_bounds(role).items():
                attributes.setdefault(key, value)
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
        if object_type == "person":
            last_person_row_index = len(rows) - 1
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
