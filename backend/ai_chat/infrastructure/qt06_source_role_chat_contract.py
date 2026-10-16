"""Source-rule-bound current Chat support for one QT06 disclosure.

The imported manifest allowlist supplies all company, person, role, page,
document, and Source hash values. This module contains request-shape rules;
it does not supply a factual answer.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date


BUSINESS_CODE = "QT06"
PREDICATE = "HAS_OTHER_ROLE"

_ROLE_MARKERS = ("vai tro", "chuc vu", "role", "position")
_REPORT_MARKERS = ("bao cao", "report", "according to", "theo tai lieu", "theo cong bo")
_OUT_OF_SCOPE_MARKERS = (
    "hien tai", "hien nay", "bay gio", "duong nhiem", "moi nhat", "current",
    "currently", "today", "latest", "now", "as of", "known as of", "published as of",
    "knowledge cutoff", "cutoff", "tinh den", "duoc biet den", "cong bo den",
    "lich su", "history", "historical", "formerly", "previously", "former roles",
    "toan bo", "tat ca", "danh sach", "liet ke", "bao nhieu", "how many", "list all",
    "all roles", "full roster", "complete list", "nhiem ky", "hieu luc lien tuc",
    "effective from", "valid from", "valid to", "between", "since", "until",
)


def fold_text(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"}).casefold()
    plain = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def _rule_details(rule: object) -> dict | None:
    if not isinstance(rule, dict):
        return None
    spec = rule.get("source_role_rule")
    if not isinstance(spec, dict):
        return None
    expected = {
        "business_code": str(spec.get("business_code") or ""),
        "predicate": str(spec.get("predicate") or "").upper(),
        "record_type": str(spec.get("record_type") or ""),
        "source_document_id": str(spec.get("source_document_id") or ""),
        "source_version_id": str(spec.get("source_version_id") or ""),
        "source_sha256": str(spec.get("source_sha256") or "").lower(),
        "canonical_sha256": str(rule.get("canonical_sha256") or "").lower(),
        "physical_page": spec.get("physical_page"),
        "ui_partition_ticker": str(rule.get("ticker") or "").strip().upper(),
        "selected_record_id": tuple(str(value) for value in rule.get("selected_record_ids", ()) if value),
        "subject_id": str(spec.get("subject_id") or ""),
        "subject_name": str(spec.get("subject_name") or "").strip(),
        "object_id": str(spec.get("object_id") or ""),
        "object_name": str(spec.get("object_name") or "").strip(),
        "reporter_id": str(spec.get("reporter_id") or ""),
        "reporter_name": str(spec.get("reporter_name") or "").strip(),
        "role_raw": str(spec.get("role_raw") or "").strip(),
        "role_category": str(spec.get("role_category") or "").strip(),
        "source_authority_status": str(spec.get("source_authority_status") or ""),
        "complete_source_population": spec.get("complete_source_population"),
    }
    raw_leaf_bindings = rule.get("source_evidence_leaf_bindings")
    leaf_bindings: dict[str, dict] = {}
    if not isinstance(raw_leaf_bindings, dict) or len(raw_leaf_bindings) != 2:
        return None
    required_leaf_keys = {
        "excerpt_sha256", "line_start", "line_end", "page_start", "page_end",
        "physical_page_start", "physical_page_end", "page_number_scheme",
        "source_chunk_id", "source_locator_raw", "printed_page_label", "section_path",
    }
    for evidence_id, raw_leaf in raw_leaf_bindings.items():
        if not isinstance(raw_leaf, dict) or set(raw_leaf) != required_leaf_keys:
            return None
        leaf = dict(raw_leaf)
        excerpt_digest = str(leaf.get("excerpt_sha256") or "").lower()
        section_path = leaf.get("section_path")
        if (
            not str(evidence_id or "")
            or not re.fullmatch(r"[0-9a-f]{64}", excerpt_digest)
            or any(isinstance(leaf.get(key), bool) or not isinstance(leaf.get(key), int)
                   or leaf.get(key) <= 0 for key in (
                       "page_start", "page_end", "physical_page_start", "physical_page_end",
                   ))
            or any(leaf.get(key) is not None and (
                isinstance(leaf.get(key), bool) or not isinstance(leaf.get(key), int)
            ) for key in ("line_start", "line_end"))
            or ((leaf.get("line_start") is None) != (leaf.get("line_end") is None))
            or any(not str(leaf.get(key) or "").strip() for key in (
                "page_number_scheme", "source_chunk_id", "source_locator_raw", "printed_page_label",
            ))
            or not isinstance(section_path, (list, tuple))
            or not section_path
            or any(not str(value or "").strip() for value in section_path)
        ):
            return None
        leaf["excerpt_sha256"] = excerpt_digest
        leaf["section_path"] = tuple(str(value) for value in section_path)
        leaf_bindings[str(evidence_id)] = leaf
    expected["source_evidence_leaf_bindings"] = leaf_bindings
    digest = expected["source_sha256"]
    if (
        expected["business_code"] != BUSINESS_CODE
        or expected["predicate"] != PREDICATE
        or expected["record_type"] != "assertion"
        or not expected["source_document_id"] or not expected["source_version_id"]
        or not re.fullmatch(r"[0-9a-f]{64}", digest)
        or not re.fullmatch(r"[0-9a-f]{64}", expected["canonical_sha256"])
        or isinstance(expected["physical_page"], bool)
        or not isinstance(expected["physical_page"], int) or expected["physical_page"] <= 0
        or len(expected["selected_record_id"]) != 1
        or not expected["subject_id"] or not expected["object_id"] or not expected["reporter_id"]
        or len({expected["subject_id"], expected["object_id"], expected["reporter_id"]}) != 3
        or not expected["subject_name"] or not expected["object_name"] or not expected["reporter_name"]
        or not expected["role_raw"] or not expected["role_category"]
        or expected["source_authority_status"] != "NOT_VERIFIED"
        or expected["complete_source_population"] is not False
        or any(
            leaf["page_start"] != expected["physical_page"]
            or leaf["page_end"] != expected["physical_page"]
            or leaf["physical_page_start"] != expected["physical_page"]
            or leaf["physical_page_end"] != expected["physical_page"]
            for leaf in leaf_bindings.values()
        )
        or not expected["ui_partition_ticker"]
        or rule.get("native_ticker") is not None
        or tuple(rule.get("business_codes") or ()) != (BUSINESS_CODE,)
        or rule.get("source_ticker") is not None
    ):
        return None
    return expected


def rule_details(rule: object) -> dict | None:
    """Return a defensive copy of one structurally valid allowlist rule."""
    details = _rule_details(rule)
    return dict(details) if details is not None else None


def has_out_of_scope_time_or_population(text: str) -> bool:
    folded = fold_text(text)
    if any(marker in folded for marker in _OUT_OF_SCOPE_MARKERS):
        return True
    if re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)", str(text or "")):
        return True
    for pattern in (
        r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)",
        r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)",
    ):
        for match in re.finditer(pattern, str(text or "")):
            try:
                if pattern.startswith("(?<!\\d)(20"):
                    date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
                else:
                    date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
            except ValueError:
                return True
            return True
    return False


def is_source_role_question(
    text: str,
    rule: object,
    *,
    tickers: tuple[str, ...] = (),
    allow_out_of_scope_for_routing: bool = False,
) -> bool:
    """Bind a role question to the named source profile; selector still rejects scope overruns."""
    details = _rule_details(rule)
    if details is None:
        return False
    symbols = tuple(dict.fromkeys(str(value or "").strip().upper() for value in tickers if value))
    if symbols and symbols != (details["ui_partition_ticker"],):
        return False
    folded = fold_text(text)
    if not folded:
        return False
    if any(fold_text(value) not in folded for value in (
        details["subject_name"], details["object_name"], details["reporter_name"],
    )):
        return False
    if not any(marker in folded for marker in _ROLE_MARKERS):
        return False
    if not any(marker in folded for marker in _REPORT_MARKERS):
        return False
    if not allow_out_of_scope_for_routing and has_out_of_scope_time_or_population(text):
        return False
    return True


def query_matches_source_role(query: object, rule: object) -> bool:
    """Require the manifest query to match the exact reviewed source identities and unknown clocks."""
    details = _rule_details(rule)
    if not isinstance(query, dict) or details is None:
        return False
    query_text = str(query.get("text") or "").strip()
    compatibility_query_text = str(query.get("query_text") or "").strip()
    if (
        query.get("business_code") != BUSINESS_CODE
        or query.get("record_type") != details["record_type"]
        or str(query.get("predicate") or "").upper() != details["predicate"]
        or query.get("direction") != "forward"
        or query.get("operation") != "lookup"
        or query.get("fetch_all") is not False
        or query.get("ticker") is not None
        or query.get("document_id") != details["source_document_id"]
        or tuple(query.get("subject_entity_ids") or ()) != (details["subject_id"],)
        or tuple(query.get("object_entity_ids") or ()) != (details["object_id"],)
        or query.get("subject_name") != details["subject_name"]
        or query.get("object_name") != details["object_name"]
        or not query_text
        or (compatibility_query_text and compatibility_query_text != query_text)
        or any(query.get(key) not in (None, "", False) for key in (
            "as_of", "observed_as_of", "known_as_of", "known_as_of_cutoff",
            "publication_at", "valid_from", "valid_to", "period", "period_start",
            "period_end", "reporting_period_start", "reporting_period_end",
            "source_known_as_of", "source_publication_at",
        ))
    ):
        return False
    return is_source_role_question(
        query_text, rule,
        allow_out_of_scope_for_routing=False,
    )


def canonical_packet_matches_source_role(canonical: object, rule: object) -> bool:
    """Verify the exact one-row Source packet and its three distinct identities."""
    details = _rule_details(rule)
    if not isinstance(canonical, dict) or details is None:
        return False
    selected = details["selected_record_id"]
    documents_all = canonical.get("documents", ())
    assertions_all = canonical.get("assertions", ())
    entities_all = canonical.get("entities", ())
    evidences_all = canonical.get("evidences", ())
    if (
        len(selected) != 1
        or not isinstance(documents_all, (list, tuple))
        or len(documents_all) != 1
        or not isinstance(assertions_all, (list, tuple))
        or len(assertions_all) != 1
        or not isinstance(entities_all, (list, tuple))
        or len(entities_all) != 3
        or not isinstance(evidences_all, (list, tuple))
        or len(evidences_all) != 2
    ):
        return False
    docs = [row for row in documents_all
            if isinstance(row, dict) and str(row.get("id") or "") == details["source_document_id"]]
    rows = [row for row in assertions_all
            if isinstance(row, dict) and str(row.get("id") or "") == selected[0]]
    if len(docs) != 1 or len(rows) != 1:
        return False
    row = rows[0]
    temporal = row.get("temporal")
    qualifiers = row.get("qualifiers") if isinstance(row.get("qualifiers"), dict) else {}
    if (
        row.get("record_type") != "assertion"
        or str(row.get("predicate") or "").upper() != details["predicate"]
        or str(row.get("subject_id") or "") != details["subject_id"]
        or str(row.get("object_id") or "") != details["object_id"]
        or str(row.get("reporting_entity_id") or "") != details["reporter_id"]
        or str(qualifiers.get("role_raw") or "").strip() != details["role_raw"]
        or str(qualifiers.get("role_category") or "").strip() != details["role_category"]
        or row.get("publication_status") != "report_only"
        or row.get("content_status") != "source_observed"
        or row.get("review_status") != "not_reviewed"
        or row.get("assertion_basis") != "source_disclosed"
        or row.get("direction_status") != "explicit"
        or not isinstance(temporal, dict)
        or temporal.get("validity_status") != "unknown"
        or any(key not in temporal for key in (
            "observed_as_of", "known_at", "publication_at", "reporting_period_start",
            "reporting_period_end", "source_time_raw", "valid_from", "valid_to",
            "date_precision", "observed_as_of_precision", "valid_from_precision",
            "valid_to_precision", "validity_status",
        ))
        or any(temporal.get(key) is not None for key in (
            "observed_as_of", "known_at", "publication_at", "reporting_period_start",
            "reporting_period_end", "source_time_raw", "valid_from", "valid_to",
        ))
        or row.get("period") is not None
        or str(docs[0].get("source_sha256") or "").lower() != details["source_sha256"]
        or str(docs[0].get("source_version_id") or "") != details["source_version_id"]
        or docs[0].get("ticker") is not None
        or docs[0].get("period_end") is not None
        or docs[0].get("publication_status") != "report_only"
        or docs[0].get("review_status") != "not_reviewed"
    ):
        return False
    entities = {str(item.get("id") or ""): item for item in canonical.get("entities", ())
                if isinstance(item, dict) and item.get("id")}
    for identity, key in ((details["subject_id"], "subject_name"),
                          (details["object_id"], "object_name"),
                          (details["reporter_id"], "reporter_name")):
        entity = entities.get(identity)
        if (
            not isinstance(entity, dict)
            or entity.get("record_type") != "entity"
            or str(entity.get("display_name") or entity.get("name_raw") or "").strip() != details[key]
            or details["source_document_id"] not in tuple(str(value) for value in entity.get("source_document_ids", ()) if value)
        ):
            return False
    if len({details["subject_id"], details["object_id"], details["reporter_id"]}) != 3:
        return False
    evidence_by_id: dict[str, list[dict]] = {}
    for evidence in canonical.get("evidences", ()):
        if isinstance(evidence, dict) and evidence.get("id"):
            evidence_by_id.setdefault(str(evidence["id"]), []).append(evidence)
    evidence_ids = tuple(str(value) for value in row.get("evidence_ids", ()) if value)
    source_version = str(docs[0].get("source_version_id") or "")
    if (
        not source_version
        or source_version != details["source_version_id"]
        or len(evidence_ids) != len(set(evidence_ids)) or not evidence_ids
    ):
        return False
    if set(evidence_ids) != {str(item.get("id") or "") for item in evidences_all if isinstance(item, dict)}:
        return False
    if set(evidence_ids) != set(details["source_evidence_leaf_bindings"]):
        return False
    field_evidence = row.get("field_evidence") if isinstance(row.get("field_evidence"), dict) else {}
    required_fields = (
        "subject_id", "object_id",
        "qualifiers.role_raw", "qualifiers.role_category",
    )
    field_ids: dict[str, set[str]] = {}
    for field in required_fields:
        refs = field_evidence.get(field)
        if not isinstance(refs, (list, tuple)) or not refs:
            return False
        normalized = {str(value) for value in refs if value}
        if len(normalized) != len(refs) or not normalized.issubset(set(evidence_ids)):
            return False
        field_ids[field] = normalized
    if not field_ids["qualifiers.role_raw"].issubset(field_ids["qualifiers.role_category"]):
        return False
    for evidence_id in evidence_ids:
        matches = evidence_by_id.get(evidence_id, ())
        if len(matches) != 1:
            return False
        evidence = matches[0]
        leaf = details["source_evidence_leaf_bindings"].get(evidence_id)
        excerpt_digest = hashlib.sha256(
            str(evidence.get("excerpt_raw") or "").encode("utf-8")
        ).hexdigest()
        if (
            evidence.get("record_type") != "evidence"
            or evidence.get("content_status") != "source_observed"
            or evidence.get("publication_status") != "report_only"
            or str(evidence.get("source_document_id") or "") != details["source_document_id"]
            or evidence.get("page_start") != details["physical_page"]
            or evidence.get("page_end") != details["physical_page"]
            or evidence.get("source_chunk_id") is None
            or not str(evidence.get("excerpt_raw") or "").strip()
            or leaf is None
            or excerpt_digest != leaf["excerpt_sha256"]
            or evidence.get("line_start") != leaf["line_start"]
            or evidence.get("line_end") != leaf["line_end"]
            or evidence.get("page_start") != leaf["page_start"]
            or evidence.get("page_end") != leaf["page_end"]
            or evidence.get("physical_page_start") != leaf["physical_page_start"]
            or evidence.get("physical_page_end") != leaf["physical_page_end"]
            or evidence.get("page_number_scheme") != leaf["page_number_scheme"]
            or evidence.get("source_chunk_id") != leaf["source_chunk_id"]
            or evidence.get("source_locator_raw") != leaf["source_locator_raw"]
            or evidence.get("printed_page_label") != leaf["printed_page_label"]
            or tuple(str(value) for value in evidence.get("section_path", ())) != leaf["section_path"]
        ):
            return False
    return True
