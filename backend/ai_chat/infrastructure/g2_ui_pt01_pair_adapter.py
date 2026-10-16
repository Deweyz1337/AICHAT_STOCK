"""Narrow, source-bound adapter for the approved FOX PT01 common-control pair.

This module is deliberately independent of Django and the live Chat worker so
its selection, evidence binding, point-time semantics, and rendering can be
tested against the frozen accepted Source artifacts before dispatch is wired.
It supports one named pair from one manifest; it does not implement general
PT01 path search or group completeness.
"""

from __future__ import annotations

import base64
import binascii
from datetime import date
import hashlib
import json
import re
import unicodedata
from typing import Any, Iterable, Mapping, Sequence


MANIFEST_FILENAME = "approved_fox_pt01_01_chat_manifest001.json"
MANIFEST_SHA256 = "c41122056ffde3af2af567bf3acea52fa2d8d279c32142141fe01c65abaa0abe"
BUSINESS_CODE = "PT01"
RULE_ID = "COMMON_CONTROL"
RULE_VERSION = "1.2.0"
TICKER = "FOX"
UNIT_KEY = "pt01_01"
UNIT_FAMILY_KEY = "pt01"
POINT_DAY = "2025-12-31"
CANONICAL_DOCUMENT_ID = "r3-relations/1.3.0/r3-goi2-20261002-b35/source_document_a1442c0c0bc23b1ec341daa7537588e3"
SOURCE_VERSION_ID = "public-pdf-sha256-7e13173ae7cf37427ad9cb832cbcc9cf112afd9bdfcf92b98d144a033bb56c6c"
RESULT_ID = "r3-relations/1.3.0/r3-goi2-20261002-b35/derived_result_6fd01ca076f79808c4d2a0ad2e0a5214"
CONTROLLER_ID = "r3-relations/1.3.0/r3-goi2-20261002-b35/entity_4941476e5f709dbed97e9b979ce8a6d1"
CONTROLLER_NAME = "FPT Telecom Joint Stock Corporation"
PAIR_IDS = (
    "r3-relations/1.3.0/r3-goi2-20261002-b35/entity_777d85e05489878033c3dc81403489cc",
    "r3-relations/1.3.0/r3-goi2-20261002-b35/entity_aa11e4ede41c058f07806d4069ec02a4",
)
PAIR_NAMES = (
    "FPT Online Joint Stock Company",
    "FPT Telecom Tan Thuan Company Limited",
)
INPUT_ASSERTION_IDS = (
    "r3-relations/1.3.0/r3-goi2-20261002-b35/assertion_e67bab9fd8aa95832cdd1eccc229500c",
    "r3-relations/1.3.0/r3-goi2-20261002-b35/assertion_f2f7b54003d38a42000457350a400b3d",
)


class PT01PairRefusal(ValueError):
    """A fail-closed reason for the one approved PT01 pair adapter."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _fold(value: Any) -> str:
    text = str(value or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    return "".join(
        char for char in unicodedata.normalize("NFD", text)
        if unicodedata.category(char) != "Mn"
    )


def _explicit_days(text: str) -> tuple[str, ...]:
    found: list[str] = []
    for match in re.finditer(r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)", str(text or "")):
        try:
            found.append(date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat())
        except ValueError:
            return ()
    for match in re.finditer(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)", str(text or "")):
        try:
            found.append(date(int(match.group(3)), int(match.group(2)), int(match.group(1))).isoformat())
        except ValueError:
            return ()
    return tuple(found)


def _contains_name(folded_text: str, name: str) -> bool:
    needle = _fold(name)
    if not needle:
        return False
    return bool(re.search(rf"(?<![\w]){re.escape(needle)}(?![\w])", folded_text))


def _request_is_exact_pair_point(
    text: str,
    *,
    ticker: str,
    operation: str,
    fetch_all: bool,
    requested_tickers: Iterable[str] = (),
    requested_entities: Iterable[str] = (),
    tenant_key: str = "public",
) -> bool:
    folded = _fold(text)
    if (
        tenant_key != "public"
        or str(ticker or "").strip().upper() != TICKER
        or str(operation or "").strip().lower() != "lookup"
        or fetch_all is not False
        or not folded
    ):
        return False

    symbols = {str(value).strip().upper() for value in requested_tickers if str(value).strip()}
    # FPT is accepted only as the ticker-shaped prefix in the explicitly
    # named FPT Online legal name. It never becomes the Native issuer ticker.
    if symbols - {TICKER} and not (
        symbols - {TICKER} == {"FPT"}
        and TICKER in symbols
        and _contains_name(folded, PAIR_NAMES[0])
    ):
        return False
    if symbols and TICKER not in symbols:
        return False

    supplied_entities = {_fold(value) for value in requested_entities if str(value).strip()}
    expected_entities = {_fold(value) for value in PAIR_NAMES}
    if supplied_entities and supplied_entities != expected_entities:
        return False
    if not all(_contains_name(folded, name) for name in PAIR_NAMES):
        return False
    if _explicit_days(text) != (POINT_DAY,):
        return False
    if not any(marker in folded for marker in (
        "cung ben kiem soat", "cung nguoi kiem soat", "chung ben kiem soat",
        "common control", "under common control", "same controlling party",
    )):
        return False

    unsupported_markers = (
        "hien tai", "hien nay", "bay gio", "moi nhat", "current", "currently",
        "today", "latest", "now", "known as of", "as known", "published as of",
        "knowledge cutoff", "duoc biet den", "cong bo den", "tinh den ngay",
        "lien tuc", "tu ngay", "ke tu", "den ngay", "den nam", "throughout",
        "continuously", "continuous", "since ", "until ", "between ", "period",
        "giai doan", "nhieu nam", "qua cac nam", "toan bo", "tat ca", "liet ke",
        "danh sach", "group-wide", "groupwide", "complete set", "all pairs",
        "indirect control", "control path", "duong di kiem soat", "kiem soat gian tiep",
    )
    return not any(marker in folded for marker in unsupported_markers)


def _manifest_scope_is_exact(
    rule: Mapping[str, Any], snapshot: Mapping[str, Any],
) -> bool:
    manifest = snapshot.get("manifest")
    if not isinstance(manifest, Mapping):
        return False
    source = snapshot.get("manifest_source")
    if not isinstance(source, Mapping):
        return False
    try:
        manifest_raw = base64.b64decode(str(source.get("base64") or ""), validate=True)
        decoded_manifest = json.loads(manifest_raw.decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return False
    if (
        str(source.get("filename") or "") != MANIFEST_FILENAME
        or str(source.get("sha256") or "").lower() != MANIFEST_SHA256
        or hashlib.sha256(manifest_raw).hexdigest() != MANIFEST_SHA256
        or str(snapshot.get("manifest_sha256") or "").lower() != MANIFEST_SHA256
        or str(rule.get("sha256") or "").lower() != MANIFEST_SHA256
        or str(rule.get("ticker") or "").upper() != TICKER
        or tuple(rule.get("business_codes") or ()) != (BUSINESS_CODE,)
        or str(rule.get("unit_key") or "") != UNIT_KEY
        or str(rule.get("unit_family_key") or "") != UNIT_FAMILY_KEY
        or manifest.get("schema") != "g2-temporary-chat-source-manifest/v1"
        or manifest.get("test_corpus_id") != "g2-bounded-chat-test-20261005"
        or manifest.get("tenant_key") != "public"
        or manifest.get("ticker") != TICKER
        or manifest.get("native_ticker") != TICKER
        or tuple(manifest.get("business_codes") or ()) != (BUSINESS_CODE,)
        or manifest.get("unit_key") != UNIT_KEY
        or manifest.get("unit_family_key") != UNIT_FAMILY_KEY
        or manifest.get("report_type") != "g2_test_snapshot_pt01"
        or manifest.get("period_end") != POINT_DAY
        or manifest.get("source_time_basis") != "source_point_observation_without_continuous_role_interval"
        or manifest.get("source_known_as_of") is not None
        or manifest.get("official_known_as_of") is not None
        or manifest.get("publication_at") is not None
        or manifest.get("source_authority_status") != "NOT_VERIFIED"
        or manifest.get("factual_authority_verified") is not False
        or manifest.get("human_direct_fact_approval") is not False
        or manifest.get("selected_record_ids") != [RESULT_ID]
        or manifest.get("selected_query_result_ids") != []
        or manifest.get("chat_accepted") is not False
        or manifest.get("is_active") is not False
        or manifest.get("source_only") is not True
        or manifest.get("database_staged_by_this_preparation") is not False
        or decoded_manifest != manifest
    ):
        return False
    queries = manifest.get("queries")
    templates = snapshot.get("query_templates")
    if not isinstance(queries, list) or len(queries) != 1 or not isinstance(queries[0], Mapping) or templates != queries:
        return False
    query = queries[0]
    return bool(
        query.get("business_code") == BUSINESS_CODE
        and query.get("ticker") == TICKER
        and query.get("as_of") == POINT_DAY
        and query.get("operation") == "lookup"
        and query.get("fetch_all") is False
        and query.get("record_type") == "derived_result"
        and query.get("rule_id") == RULE_ID
        and query.get("rule_version") == RULE_VERSION
        and query.get("document_id") == CANONICAL_DOCUMENT_ID
        and query.get("pair_entity_ids") == list(PAIR_IDS)
        and query.get("pair_entity_names") == list(PAIR_NAMES)
        and query.get("pair_entity_kinds") == ["organization", "organization"]
        and manifest.get("source_binding", {}).get("source_document_id") == CANONICAL_DOCUMENT_ID
        and manifest.get("source_binding", {}).get("source_version_id") == SOURCE_VERSION_ID
        and manifest.get("source_binding", {}).get("source_sha256") == SOURCE_VERSION_ID.removeprefix("public-pdf-sha256-")
    )


def select_pt01_pair_candidate(
    candidates: Sequence[tuple[Mapping[str, Any], Mapping[str, Any]]],
    *,
    ui_partition: str,
    text: str,
    operation: str,
    fetch_all: bool,
    requested_tickers: Iterable[str] = (),
    requested_entities: Iterable[str] = (),
    tenant_key: str = "public",
) -> tuple[Mapping[str, Any], Mapping[str, Any]] | None:
    """Select exactly the approved pair template or fail closed."""
    if str(ui_partition or "").strip().upper() != TICKER or not _request_is_exact_pair_point(
        text,
        ticker=ui_partition,
        operation=operation,
        fetch_all=fetch_all,
        requested_tickers=requested_tickers,
        requested_entities=requested_entities,
        tenant_key=tenant_key,
    ):
        return None
    matches = [
        (rule, snapshot)
        for rule, snapshot in candidates
        if isinstance(rule, Mapping)
        and isinstance(snapshot, Mapping)
        and _manifest_scope_is_exact(rule, snapshot)
    ]
    return matches[0] if len(matches) == 1 else None


def _by_id(rows: Any, record_id: str) -> Mapping[str, Any] | None:
    if not isinstance(rows, list):
        return None
    matches = [row for row in rows if isinstance(row, Mapping) and str(row.get("id") or "") == record_id]
    return matches[0] if len(matches) == 1 else None


def _entity_name(canonical: Mapping[str, Any], entity_id: str, document_id: str) -> str:
    entity = _by_id(canonical.get("entities"), entity_id)
    if (
        entity is None
        or entity.get("entity_kind") != "organization"
        or document_id not in (entity.get("source_document_ids") or ())
    ):
        raise PT01PairRefusal("pt01_entity_binding_invalid")
    name = str(entity.get("display_name") or entity.get("name_raw") or "").strip()
    if not name:
        raise PT01PairRefusal("pt01_entity_name_missing")
    return name


def _receipt_index(
    native_answer: Mapping[str, Any], canonical: Mapping[str, Any], *, document_id: str,
) -> tuple[dict[str, Mapping[str, Any]], dict[str, Mapping[str, Any]]]:
    evidence_by_id: dict[str, Mapping[str, Any]] = {}
    for row in canonical.get("evidences", ()) if isinstance(canonical.get("evidences"), list) else ():
        if isinstance(row, Mapping) and row.get("id"):
            key = str(row["id"])
            if key in evidence_by_id:
                raise PT01PairRefusal("pt01_canonical_evidence_ambiguous")
            evidence_by_id[key] = row
    raw_receipts = native_answer.get("evidence")
    if not isinstance(raw_receipts, list) or len(raw_receipts) != 6:
        raise PT01PairRefusal("pt01_native_receipt_count_invalid")
    receipt_by_id: dict[str, Mapping[str, Any]] = {}
    for receipt in raw_receipts:
        if not isinstance(receipt, Mapping):
            raise PT01PairRefusal("pt01_native_receipt_invalid")
        evidence_id = str(receipt.get("evidence_id") or "")
        if not evidence_id or evidence_id in receipt_by_id or evidence_id not in evidence_by_id:
            raise PT01PairRefusal("pt01_native_receipt_evidence_invalid")
        source = evidence_by_id[evidence_id]
        metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), Mapping) else {}
        if (
            str(receipt.get("claim_scope") or "") != RESULT_ID
            or str(metadata.get("source_document_id") or "") != document_id
            or str(metadata.get("source_version_id") or metadata.get("document_version_id") or "") != SOURCE_VERSION_ID
            or str(metadata.get("source_chunk_id") or "") != str(source.get("source_chunk_id") or "")
            or str(metadata.get("excerpt_raw") or "") != str(source.get("excerpt_raw") or "")
            or metadata.get("source_known_as_of") is not None
            or str(source.get("source_document_id") or "") != document_id
            or SOURCE_VERSION_ID not in tuple(str(value) for value in source.get("source_record_ids", ()))
            or source.get("source_known_as_of") is not None
        ):
            raise PT01PairRefusal("pt01_native_receipt_source_mismatch")
        for locator in ("line_start", "line_end", "page_start", "page_end"):
            if locator in metadata and metadata.get(locator) != source.get(locator):
                raise PT01PairRefusal("pt01_native_receipt_locator_mismatch")
        receipt_by_id[evidence_id] = receipt
    return evidence_by_id, receipt_by_id


def _validate_point_temporal(value: Any) -> bool:
    if not isinstance(value, Mapping):
        return False
    return bool(
        value.get("observed_as_of") == POINT_DAY
        and value.get("observed_as_of_precision") == "day"
        and value.get("validity_status") == "point_observation"
        and value.get("known_at") is None
        and value.get("publication_at") is None
        and value.get("valid_from") is None
        and value.get("valid_to") is None
        and value.get("valid_from_precision") == "unknown"
        and value.get("valid_to_precision") == "unknown"
    )


def bind_pt01_common_control(
    native_answer: Mapping[str, Any],
    canonical: Mapping[str, Any],
    manifest: Mapping[str, Any],
    *,
    manifest_sha256: str,
) -> dict[str, Any]:
    """Bind one Native derived result to its exact two direct source edges."""
    if (
        str(manifest_sha256 or "").lower() != MANIFEST_SHA256
        or manifest.get("selected_record_ids") != [RESULT_ID]
        or manifest.get("selected_query_result_ids") != []
        or manifest.get("ticker") != TICKER
        or manifest.get("native_ticker") != TICKER
        or tuple(manifest.get("business_codes") or ()) != (BUSINESS_CODE,)
        or manifest.get("source_binding", {}).get("source_document_id") != CANONICAL_DOCUMENT_ID
        or manifest.get("source_binding", {}).get("source_version_id") != SOURCE_VERSION_ID
        or native_answer.get("complete_source_coverage") is True
        or native_answer.get("factual_authority_verified") is True
    ):
        raise PT01PairRefusal("pt01_manifest_scope_invalid")
    query_items = manifest.get("queries")
    query = query_items[0] if isinstance(query_items, list) and len(query_items) == 1 else None
    if not isinstance(query, Mapping) or (
        query.get("business_code") != BUSINESS_CODE
        or query.get("ticker") != TICKER
        or query.get("as_of") != POINT_DAY
        or query.get("fetch_all") is not False
        or query.get("operation") != "lookup"
        or query.get("record_type") != "derived_result"
        or query.get("rule_id") != RULE_ID
        or query.get("rule_version") != RULE_VERSION
        or query.get("document_id") != CANONICAL_DOCUMENT_ID
        or query.get("pair_entity_ids") != list(PAIR_IDS)
        or query.get("pair_entity_names") != list(PAIR_NAMES)
    ):
        raise PT01PairRefusal("pt01_query_template_invalid")

    result = _by_id(canonical.get("derived_results"), RESULT_ID)
    if result is None:
        raise PT01PairRefusal("pt01_canonical_result_missing")
    if (
        result.get("record_type") != "derived_result"
        or result.get("origin") != "derived"
        or result.get("rule_id") != RULE_ID
        or result.get("rule_version") != RULE_VERSION
        or result.get("result_status") != "partial"
        or result.get("publication_status") != "report_only"
        or result.get("review_status") != "not_reviewed"
        or result.get("related_predicate_codes") != [BUSINESS_CODE]
        or result.get("input_record_ids") != list(INPUT_ASSERTION_IDS)
        or result.get("output_entity_ids") != list(PAIR_IDS)
        or result.get("qualifiers", {}).get("controller_id") != CONTROLLER_ID
        or result.get("temporal_intersection") != {
            "observed_as_of": POINT_DAY, "precision": "day", "valid_from": None, "valid_to": None,
        }
        or not _validate_point_temporal(result.get("temporal"))
    ):
        raise PT01PairRefusal("pt01_canonical_result_scope_invalid")

    result_evidence_ids = tuple(str(value) for value in result.get("evidence_ids", ()) if value)
    if len(result_evidence_ids) != 6 or len(set(result_evidence_ids)) != 6:
        raise PT01PairRefusal("pt01_canonical_result_evidence_invalid")
    input_assertions = []
    assertion_ids = result.get("input_record_ids")
    if assertion_ids != list(INPUT_ASSERTION_IDS):
        raise PT01PairRefusal("pt01_input_assertion_scope_invalid")
    for assertion_id, expected_object_id in zip(INPUT_ASSERTION_IDS, PAIR_IDS, strict=True):
        assertion = _by_id(canonical.get("assertions"), assertion_id)
        if (
            assertion is None
            or assertion.get("record_type") not in (None, "assertion")
            or str(assertion.get("predicate") or "").upper() != "CONTROLS"
            or assertion.get("subject_id") != CONTROLLER_ID
            or assertion.get("object_id") != expected_object_id
            or not _validate_point_temporal(assertion.get("temporal"))
        ):
            raise PT01PairRefusal("pt01_input_assertion_binding_invalid")
        evidence_ids = tuple(str(value) for value in assertion.get("evidence_ids", ()) if value)
        if not evidence_ids or not set(evidence_ids).issubset(set(result_evidence_ids)):
            raise PT01PairRefusal("pt01_input_assertion_evidence_invalid")
        input_assertions.append(assertion)

    pair_names = tuple(_entity_name(canonical, entity_id, CANONICAL_DOCUMENT_ID) for entity_id in PAIR_IDS)
    controller_name = _entity_name(canonical, CONTROLLER_ID, CANONICAL_DOCUMENT_ID)
    if pair_names != PAIR_NAMES or controller_name != CONTROLLER_NAME:
        raise PT01PairRefusal("pt01_source_identity_mismatch")

    claims = native_answer.get("claims")
    if not isinstance(claims, list) or len(claims) != 1 or not isinstance(claims[0], Mapping):
        raise PT01PairRefusal("pt01_native_claim_count_invalid")
    raw_claim = claims[0]
    if (
        raw_claim.get("business_code") != BUSINESS_CODE
        or raw_claim.get("canonical_record_id") != RESULT_ID
        or raw_claim.get("record_type") != "derived_result"
        or raw_claim.get("rule_id") != RULE_ID
        or raw_claim.get("rule_version") != RULE_VERSION
        or raw_claim.get("result_status") != "partial"
        or raw_claim.get("canonical_derived_result") != result
        or raw_claim.get("input_record_ids") != list(INPUT_ASSERTION_IDS)
        or raw_claim.get("output_entity_ids") != list(PAIR_IDS)
        or raw_claim.get("qualifiers", {}).get("controller_id") != CONTROLLER_ID
        or raw_claim.get("controller_name") != CONTROLLER_NAME
        or raw_claim.get("observed_as_of") != POINT_DAY
        or raw_claim.get("source_version_id") != SOURCE_VERSION_ID
        or raw_claim.get("source_known_as_of") is not None
        or raw_claim.get("publication_at") is not None
        or raw_claim.get("temporal_intersection") != result.get("temporal_intersection")
        or not _validate_point_temporal(raw_claim.get("temporal"))
    ):
        raise PT01PairRefusal("pt01_native_claim_result_mismatch")
    steps = raw_claim.get("ordered_steps")
    expected_steps = (
        (INPUT_ASSERTION_IDS[0], PAIR_IDS[0], CONTROLLER_ID, "inverse"),
        (INPUT_ASSERTION_IDS[1], CONTROLLER_ID, PAIR_IDS[1], "forward"),
    )
    if not isinstance(steps, list) or len(steps) != 2:
        raise PT01PairRefusal("pt01_ordered_steps_invalid")
    canonical_steps = result.get("ordered_steps")
    if not isinstance(canonical_steps, list) or len(canonical_steps) != 2:
        raise PT01PairRefusal("pt01_canonical_ordered_steps_invalid")
    for index, (step, source_step, (record_id, from_id, to_id, traversal)) in enumerate(
        zip(steps, canonical_steps, expected_steps, strict=True)
    ):
        from_name = PAIR_NAMES[0] if index == 0 else CONTROLLER_NAME
        to_name = CONTROLLER_NAME if index == 0 else PAIR_NAMES[1]
        if (
            not isinstance(step, Mapping)
            or not isinstance(source_step, Mapping)
            or set(step) != set(source_step) | {"from_entity", "to_entity"}
            or step.get("record_id") != record_id
            or str(step.get("predicate") or "").upper() != "CONTROLS"
            or step.get("from_entity_id") != from_id
            or step.get("to_entity_id") != to_id
            or step.get("traversal") != traversal
            or step.get("step_index") != index
            or any(step.get(key) != source_step.get(key) for key in (
                "evidence_ids", "from_entity_id", "predicate", "record_id",
                "step_index", "to_entity_id", "traversal",
            ))
            or step.get("from_entity") != {"id": from_id, "kind": "organization", "name": from_name}
            or step.get("to_entity") != {"id": to_id, "kind": "organization", "name": to_name}
        ):
            raise PT01PairRefusal("pt01_ordered_step_binding_invalid")

    evidence_by_id, receipt_by_id = _receipt_index(
        native_answer, canonical, document_id=CANONICAL_DOCUMENT_ID,
    )
    claim_evidence_ids = tuple(str(value) for value in raw_claim.get("evidence_ids", ()) if value)
    if len(claim_evidence_ids) != 6 or len(set(claim_evidence_ids)) != 6 or set(claim_evidence_ids) != set(result_evidence_ids):
        raise PT01PairRefusal("pt01_claim_evidence_scope_invalid")
    if set(receipt_by_id) != set(result_evidence_ids):
        raise PT01PairRefusal("pt01_receipt_result_evidence_mismatch")

    scoped_ids = {
        source_id: "g2-source-" + hashlib.sha256(f"{RESULT_ID}\0{source_id}".encode("utf-8")).hexdigest()
        for source_id in result_evidence_ids
    }
    bound_claim = dict(raw_claim)
    bound_claim.update({
        "claim_scope": RESULT_ID,
        "source_derived_result_id": RESULT_ID,
        "source_lineage_evidence_ids": list(claim_evidence_ids),
        "evidence_ids": [scoped_ids[value] for value in claim_evidence_ids],
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "human_direct_fact_approval": False,
        "source_known_as_of": None,
        "publication_at": None,
        "period": None,
        "as_of": None,
        "observed_as_of": None,
        "source_observed_as_of": POINT_DAY,
        "source_observed_as_of_precision": "day",
        "valid_from": None,
        "valid_to": None,
        "validity_status": "point_observation",
        "temporal_validity_known": False,
        "complete_source_coverage": False,
        "coverage_status": "partial",
        "origin": "derived",
        "test_business_code": BUSINESS_CODE,
        "test_unit_key": UNIT_KEY,
        "test_manifest_sha256": MANIFEST_SHA256,
        "test_source_document_id": CANONICAL_DOCUMENT_ID,
        "test_source_version_id": SOURCE_VERSION_ID,
        "g2_test_snapshot": True,
        "g2_pt01_common_control_pair": True,
        "g2_pt01_pair_scope": {
            "rule_id": RULE_ID,
            "result_id": RESULT_ID,
            "pair_entity_ids": list(PAIR_IDS),
            "pair_entity_names": list(PAIR_NAMES),
            "controller_id": CONTROLLER_ID,
            "controller_name": CONTROLLER_NAME,
            "point_day": POINT_DAY,
            "input_record_ids": list(INPUT_ASSERTION_IDS),
            "source_document_id": CANONICAL_DOCUMENT_ID,
            "source_version_id": SOURCE_VERSION_ID,
        },
    })

    bound_receipts = []
    for source_id in result_evidence_ids:
        source = evidence_by_id[source_id]
        raw_receipt = receipt_by_id[source_id]
        raw_metadata = raw_receipt.get("metadata") if isinstance(raw_receipt.get("metadata"), Mapping) else {}
        metadata = dict(raw_metadata)
        for key in ("line_start", "line_end", "page_start", "page_end"):
            metadata.setdefault(key, source.get(key))
        metadata.update({
            "g2_test_snapshot": True,
            "test_business_code": BUSINESS_CODE,
            "test_unit_key": UNIT_KEY,
            "test_manifest_sha256": MANIFEST_SHA256,
            "test_source_document_id": CANONICAL_DOCUMENT_ID,
            "test_source_version_id": SOURCE_VERSION_ID,
            "source_evidence_id": source_id,
            "source_derived_result_id": RESULT_ID,
            "source_observation_assertion_id": None,
            "query_result_id": None,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "source_known_as_of": None,
            "publication_at": None,
            "evidence_id": scoped_ids[source_id],
        })
        bound_receipts.append({
            "evidence_id": scoped_ids[source_id],
            "source_type": "reviewed_source_evidence",
            "source_ref": str(raw_receipt.get("source_ref") or ""),
            "claim_scope": RESULT_ID,
            "metadata": metadata,
        })
    return {
        "state": "partial",
        "text": render_pt01_common_control(bound_claim),
        "capability_id": "relationship_graph",
        "claims": [bound_claim],
        "evidence": bound_receipts,
        "degradation": "g2_pt01_selected_pair_point_only",
        "routing_metadata": {
            "g2_test_snapshot": True,
            "test_corpus_id": str(manifest.get("test_corpus_id") or ""),
            "test_business_code": BUSINESS_CODE,
            "test_unit_key": UNIT_KEY,
            "test_manifest_sha256": MANIFEST_SHA256,
            "test_source_document_id": CANONICAL_DOCUMENT_ID,
            "test_source_version_id": SOURCE_VERSION_ID,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "human_direct_fact_approval": False,
            "source_known_as_of": None,
            "publication_at": None,
            "source_observed_as_of": POINT_DAY,
            "source_time_basis": "source_point_observation_without_continuous_role_interval",
            "coverage_status": "partial",
            "complete_source_coverage": False,
            "query_result_id": None,
            "query_result_ids": [],
        },
    }


def render_pt01_common_control(claim: Mapping[str, Any]) -> str:
    """Render only the bound result for the approved pair and point day."""
    scope = claim.get("g2_pt01_pair_scope")
    if (
        claim.get("g2_pt01_common_control_pair") is not True
        or claim.get("test_business_code") != BUSINESS_CODE
        or claim.get("rule_id") != RULE_ID
        or claim.get("canonical_record_id") != RESULT_ID
        or not isinstance(scope, Mapping)
        or tuple(scope.get("pair_entity_ids") or ()) != PAIR_IDS
        or tuple(scope.get("pair_entity_names") or ()) != PAIR_NAMES
        or scope.get("controller_id") != CONTROLLER_ID
        or scope.get("controller_name") != CONTROLLER_NAME
        or scope.get("point_day") != POINT_DAY
        or claim.get("source_observed_as_of") != POINT_DAY
        or claim.get("source_authority_status") != "NOT_VERIFIED"
        or claim.get("factual_authority_verified") is not False
        or claim.get("complete_source_coverage") is not False
        or claim.get("valid_from") is not None
        or claim.get("valid_to") is not None
    ):
        return "Không thể xác nhận quan hệ cùng bên kiểm soát cho đúng cặp và thời điểm được yêu cầu."
    return (
        f"Có. Các dòng nguồn được chọn ghi nhận {PAIR_NAMES[0]} và {PAIR_NAMES[1]} "
        f"có cùng bên kiểm soát là {CONTROLLER_NAME} tại ngày 31/12/2025. "
        "Kết quả chỉ áp dụng cho cặp và mốc quan sát này; nguồn không xác nhận hiệu lực liên tục, "
        "hiện trạng hoặc toàn bộ các công ty có chung bên kiểm soát."
    )
