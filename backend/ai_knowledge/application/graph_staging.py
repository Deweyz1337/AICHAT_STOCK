from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Iterable


GRAPH_SCHEMA_VERSION = "ai-knowledge-graph/v1"
DETERMINISTIC_EXTRACTOR_VERSION = "financial-relations-table/v1"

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


def fold_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    ascii_text = "".join(char for char in normalized if not unicodedata.combining(char))
    return _SPACE_RE.sub(" ", re.sub(r"[^a-z0-9%]+", " ", ascii_text)).strip()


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
    value = fold_text(heading)
    if "hoi dong quan tri" in value:
        return HAS_BOARD_MEMBER, "person"
    if any(term in value for term in ("ban tong giam doc", "ban dieu hanh", "ban giam doc")):
        return HAS_EXECUTIVE, "person"
    if "cong ty lien ket" in value or "cong ty lien doanh" in value:
        return HAS_ASSOCIATE, "organization"
    if "cong ty con" in value:
        return HAS_SUBSIDIARY, "organization"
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
            (index for index, value in enumerate(folded) if "ho va ten" in value or value == "ho ten"),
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
            if any(term in value for term in ("ten cong ty", "ten don vi", "ten doanh nghiep", "khoan dau tu"))
        ),
        None,
    )
    return _TableSpec(name_index=name_index) if name_index is not None else None


def _attributes(
    cells: list[str],
    object_name: str,
    object_type: str,
    table_spec: _TableSpec,
) -> dict[str, str]:
    values: dict[str, str] = {}
    if object_type == "person" and table_spec.role_index is not None and table_spec.role_index < len(cells):
        role = cells[table_spec.role_index].strip()
        if role:
            values["role"] = role
    if object_type == "organization":
        percent = next((_PERCENT_RE.search(cell) for cell in cells if _PERCENT_RE.search(cell)), None)
        if percent:
            values["ownership_percent_text"] = percent.group("value").replace(",", ".")
    return values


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


def extract_relation_rows(content: str) -> tuple[ExtractedRelationRow, ...]:
    """Extract conservative table-row candidates from governed relation sections.

    The output is candidate data only. It is not reviewed, complete or eligible
    for serving, and the function never invents a predicate outside the fixed
    allowlist.
    """

    current: tuple[str, str] | None = None
    table_spec: _TableSpec | None = None
    matrix_predicate: str | None = None
    rows: list[ExtractedRelationRow] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        heading = _HEADING_RE.match(line)
        if heading:
            current = _section_predicate(heading.group(1))
            table_spec = None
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
                folded_name = fold_text(object_name)
                if (
                    len(folded_name) >= 4
                    and "**" not in object_name
                    and _person_predicate(role) == matrix_predicate
                ):
                    rows.append(
                        ExtractedRelationRow(
                            predicate=matrix_predicate,
                            object_type="person",
                            object_name=object_name,
                            attributes={"role": role},
                            raw_line=raw_line,
                            confidence=Decimal("0.8500"),
                        )
                    )
                    continue
        elif matrix_predicate and len(cells) == 2:
            object_name = cells[0].strip(" .;:-")
            role = cells[1].strip()
            folded_name = fold_text(object_name)
            if (
                len(folded_name) >= 4
                and not _TABLE_SEPARATOR_RE.match(folded_name.replace(" ", ""))
                and "**" not in object_name
                and _person_predicate(role) == matrix_predicate
            ):
                rows.append(
                    ExtractedRelationRow(
                        predicate=matrix_predicate,
                        object_type="person",
                        object_name=object_name,
                        attributes={"role": role},
                        raw_line=raw_line,
                        confidence=Decimal("0.8500"),
                    )
                )
                continue
        if current is None:
            continue
        if len(cells) < 2:
            table_spec = None
            continue
        predicate, object_type = current
        if all(_TABLE_SEPARATOR_RE.match(cell.replace(" ", "")) for cell in cells if cell):
            continue
        if table_spec is None:
            table_spec = _table_spec(cells, object_type)
            continue
        if table_spec.name_index >= len(cells):
            table_spec = None
            continue
        object_name = cells[table_spec.name_index].strip(" .;:-")
        folded_name = fold_text(object_name)
        if (
            len(folded_name) < 4
            or folded_name in {"khong", "khong co", "none", "n a"}
            or "**" in object_name
            or any(term in folded_name for term in ("tien luong cua", "thu lao cua", "tong cong"))
        ):
            continue
        attributes = _attributes(cells, object_name, object_type, table_spec)
        if object_type == "person":
            predicate = _person_predicate(attributes.get("role", ""))
            if predicate is None:
                continue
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
