"""Isolated closed adapter for the four Root-approved CN04 point manifests.

This module is deliberately not imported by the live application. It supplies
small, reviewable request-selection, snapshot-projection, and Native citation
binding helpers for a later Root-reviewed integration patch.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence


_CODE = "CN04"
_TICKER = "MSN"
_SCOPE = "consolidated"
_DAY = "2025-12-31"
_NATIVE_OUTPUT_CONTRACT_SHA256 = "aa8286453d67544014d5208434b88bf092700faedb25c93dc9449c5cd17ba69e"
_TRUSTED_MANIFEST_SET_SHA256 = "bea1ad94ba9f70408b6b6b55de79839bd6eb72a0d3d37b6386c34fc20ef7992f"
_EXPECTED_BALANCE_TYPES = {"contract_deposit_received", "contract_deposit_paid"}
_EXPECTED_MATURITIES = {"current", "non_current"}
_AMOUNT_FIELDS = (
    "aggregation_role",
    "column_label_raw",
    "column_path",
    "currency",
    "measure_type",
    "measurement_basis",
    "measurement_group_id",
    "numeric_normalization",
    "numeric_normalization_basis",
    "period",
    "period_raw",
    "period_source",
    "raw_status",
    "raw_value",
    "scale_status",
    "sign_status",
    "source_line",
    "unit",
    "unit_multiplier",
    "value",
    "value_semantics",
    "value_status",
)
_CLAIM_KEYS = frozenset({
    "amounts", "as_of", "as_of_precision", "balance_type", "business_code",
    "canonical_record_id", "column_label_raw", "complete_source_coverage",
    "counterparty_id", "counterparty_name", "counterparty_scope", "coverage_status",
    "description_raw", "direction", "direction_status", "evidence_ids",
    "factual_authority_verified", "instrument_id", "maturity_bucket",
    "measurement_basis", "object_id", "object_kind", "object_name", "observed_as_of",
    "participants", "predicate", "qualifiers", "query_join_eligibility", "record_type",
    "reporting_entity_id", "reporting_entity_kind", "reporting_entity_name",
    "reporting_scope", "review_snapshot_as_of", "scope_limitation", "source_authority_status",
    "source_chunk_ids", "source_description_raw", "source_document_id", "source_known_as_of",
    "source_lineage_evidence_ids", "source_observed_as_of", "source_publication_at",
    "source_scope_mode", "source_time_basis", "source_version_id", "subject_id", "subject_kind",
    "subject_name", "temporal", "transaction_type", "valid_from", "valid_to",
})
_AMOUNT_OUTPUT_KEYS = frozenset({
    *_AMOUNT_FIELDS, "component_of_ids", "confidence", "conversion_basis_raw", "evidence_ids",
    "instrument_id", "original_currency", "position", "row_path", "source_cell_id",
    "source_lineage_evidence_ids",
})
_RECEIPT_KEYS = frozenset({"claim_scope", "evidence_id", "metadata", "source_ref", "source_type"})
_RECEIPT_METADATA_KEYS = frozenset({
    "citation_role", "counterparty_scope", "excerpt_raw", "line_end", "line_start",
    "maturity_bucket", "page_number_scheme", "physical_page_end", "physical_page_start",
    "printed_page_label", "query_join_eligibility", "reporting_scope", "review_snapshot_as_of",
    "source_chunk_id", "source_document_id", "source_known_as_of", "source_locator_raw",
    "source_observed_as_of", "source_publication_at", "source_time_basis", "source_valid_from",
    "source_valid_to", "source_version_id",
})
_NATIVE_ANSWER_KEYS = frozenset({
    "capability_id", "claims", "degradation", "evidence", "routing_metadata", "state", "text",
})
_ROUTING_METADATA_KEYS = frozenset({
    "canonical_record_ids", "complete_source_coverage", "counterparty_scope", "coverage_status",
    "direction", "factual_authority_verified", "query_join_eligibility", "query_result_ids",
    "record_type", "reporting_scope", "review_snapshot_as_of", "reviewed", "scope_limitation",
    "source_authority_status", "source_document_id", "source_known_as_of", "source_observed_as_of",
    "source_publication_at", "source_time_basis", "source_version_id",
})
_CN04_CLAIM_ADAPTER_KEYS = frozenset({
    "claim_scope", "concept_id", "currency", "g2_cn04_binding_sha256",
    "g2_test_snapshot", "label", "native_source_ticker", "obligation_id",
    "scope", "source_sha256", "test_business_code", "test_manifest_sha256",
    "ticker", "ui_partition_ticker", "unit", "value", "verification_status",
})
_CN04_RECEIPT_ADAPTER_KEYS = frozenset({
    "canonical_record_id", "g2_cn04_binding_sha256", "g2_execution_step_id",
    "g2_execution_step_ids", "g2_source_scoped_evidence_id", "g2_test_snapshot",
    "native_source_ticker", "source_evidence_id", "source_sha256",
    "test_business_code", "test_manifest_sha256", "test_source_document_id",
    "test_source_version_id", "ticker", "ui_partition_ticker",
    "worker_verified_balance", "worker_verified_cn04_balance_json",
})


@dataclass(frozen=True)
class CN04Projection:
    """A manifest-verified Source row kept separate from Native output."""

    unit_key: str
    manifest_sha256: str
    manifest: Mapping[str, Any]
    query: Mapping[str, Any]
    canonical: Mapping[str, Any]
    canonical_raw_base64: str
    document: Mapping[str, Any]
    row: Mapping[str, Any]
    reporting_entity: Mapping[str, Any]
    evidence_by_id: Mapping[str, Mapping[str, Any]]


def load_trusted_cn04_manifest_set(
    *, index_raw: bytes, manifest_files: Mapping[str, bytes],
) -> tuple[Mapping[str, Any], ...] | None:
    """Load the four manifests only from the separately pinned Root set.

    Neither ``snapshot.manifest`` nor a database-embedded rule is a trust
    root. The set index and every original manifest byte string are checked
    against their immutable hashes before they can be supplied to selection.
    """
    if not isinstance(index_raw, bytes) or hashlib.sha256(index_raw).hexdigest() != _TRUSTED_MANIFEST_SET_SHA256:
        return None
    try:
        index = json.loads(index_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    rows = index.get("manifests") if isinstance(index, dict) else None
    if (
        not isinstance(index, dict)
        or index.get("schema") != "cn04-current-chat-data-manifest-set/2"
        or index.get("manifest_count") != 4
        or not isinstance(rows, list)
        or len(rows) != 4
    ):
        return None
    output: list[Mapping[str, Any]] = []
    seen_sha: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()
    for row in rows:
        if not isinstance(row, dict):
            return None
        filename = row.get("filename")
        expected_sha = str(row.get("sha256") or "").lower()
        if (
            not isinstance(filename, str)
            or not filename
            or Path(filename).name != filename
            or not re.fullmatch(r"[0-9a-f]{64}", expected_sha)
            or filename not in manifest_files
            or expected_sha in seen_sha
        ):
            return None
        manifest_raw = manifest_files.get(filename)
        if not isinstance(manifest_raw, bytes) or hashlib.sha256(manifest_raw).hexdigest() != expected_sha:
            return None
        try:
            manifest = json.loads(manifest_raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        rule = row.get("rule")
        queries = manifest.get("queries") if isinstance(manifest, dict) else None
        if (
            not isinstance(manifest, dict)
            or not isinstance(rule, dict)
            or rule.get("filename") != filename
            or str(rule.get("sha256") or "").lower() != expected_sha
            or rule.get("g2_cn04_unnamed_group_balance") is not True
            or manifest.get("unit_key") != row.get("unit_key")
            or manifest.get("business_codes") != ["CN04"]
            or not isinstance(queries, list)
            or len(queries) != 1
            or rule.get("selected_record_ids") != manifest.get("selected_record_ids")
            or rule.get("canonical_sha256") != ((manifest.get("artifacts") or {}).get("canonical") or {}).get("sha256")
        ):
            return None
        query = queries[0]
        pair = (str(query.get("balance_type") or ""), str(query.get("maturity_bucket") or ""))
        if pair in seen_pairs or row.get("balance_type") != pair[0] or row.get("maturity_bucket") != pair[1]:
            return None
        seen_sha.add(expected_sha)
        seen_pairs.add(pair)
        output.append({"filename": filename, "sha256": expected_sha, "manifest": manifest, "rule": rule})
    if seen_pairs != {
        ("contract_deposit_received", "current"),
        ("contract_deposit_received", "non_current"),
        ("contract_deposit_paid", "current"),
        ("contract_deposit_paid", "non_current"),
    }:
        return None
    return tuple(output)


def load_packaged_trusted_cn04_manifest_set() -> tuple[Mapping[str, Any], ...] | None:
    """Load the checked-in immutable trust assets beside this adapter."""
    base = Path(__file__).with_name("cn04_trusted_manifests002")
    try:
        index_raw = (base / "manifest_set002.json").read_bytes()
        files = {
            path.name: path.read_bytes()
            for path in base.iterdir()
            if path.is_file() and path.name != "manifest_set002.json"
        }
    except OSError:
        return None
    return load_trusted_cn04_manifest_set(index_raw=index_raw, manifest_files=files)


def _fold(text: object) -> str:
    value = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    value = unicodedata.normalize("NFKD", value)
    return " ".join("".join(ch for ch in value if unicodedata.category(ch) != "Mn").split())


def load_native_output_contract(raw: bytes) -> Mapping[str, Any] | None:
    """Load the separately pinned contract made from accepted Native outputs."""

    if not isinstance(raw, bytes) or hashlib.sha256(raw).hexdigest() != _NATIVE_OUTPUT_CONTRACT_SHA256:
        return None
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(value, Mapping) or value.get("schema") != "g2-cn04-accepted-native-output-contract/2":
        return None
    entries = value.get("contracts")
    if not isinstance(entries, list) or len(entries) != 4:
        return None
    return value


def _normalized_native_answer_sha256(answer: Mapping[str, Any]) -> str | None:
    """Hash the complete Native answer, normalizing only shared review time."""

    if not isinstance(answer, Mapping):
        return None
    projection = copy.deepcopy(dict(answer))
    claims = projection.get("claims")
    receipts = projection.get("evidence")
    routing = projection.get("routing_metadata")
    if not isinstance(claims, list) or len(claims) != 1 or not isinstance(claims[0], dict):
        return None
    if not isinstance(receipts, list) or not isinstance(routing, dict):
        return None
    timestamps = [claims[0].get("review_snapshot_as_of"), routing.get("review_snapshot_as_of")]
    for receipt in receipts:
        if not isinstance(receipt, dict) or not isinstance(receipt.get("metadata"), dict):
            return None
        timestamps.append(receipt["metadata"].get("review_snapshot_as_of"))
    if not timestamps or any(not isinstance(value, str) or not value for value in timestamps) or len(set(timestamps)) != 1:
        return None
    claims[0]["review_snapshot_as_of"] = "__REVIEW_SNAPSHOT_AS_OF__"
    routing["review_snapshot_as_of"] = "__REVIEW_SNAPSHOT_AS_OF__"
    for receipt in receipts:
        receipt["metadata"]["review_snapshot_as_of"] = "__REVIEW_SNAPSHOT_AS_OF__"
    try:
        raw = json.dumps(projection, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(raw).hexdigest()


def _dates(text: str) -> tuple[str, ...]:
    found: list[str] = []
    patterns = (
        (re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)"), "dmy"),
        (re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)"), "ymd"),
    )
    for pattern, order in patterns:
        for match in pattern.finditer(text):
            try:
                if order == "dmy":
                    day, month, year = map(int, match.groups())
                else:
                    year, month, day = map(int, match.groups())
                iso = f"{year:04d}-{month:02d}-{day:02d}"
                # Calendar validity is checked without a dependency on the app.
                from datetime import date

                date.fromisoformat(iso)
            except ValueError:
                return ("!invalid!",)
            found.append(iso)
    return tuple(found)


def classify_cn04_request(
    *,
    text: str,
    ticker: str,
    requested_tickers: Sequence[str],
    business_code: str,
    operation: str,
    fetch_all: bool,
    as_of: str | None,
    reporting_scope: str | None,
    completeness_required: bool = False,
    knowledge_as_of: str | None = None,
    requested_balance_type: str | None = None,
    requested_maturity_bucket: str | None = None,
    named_counterparty_selectors: Sequence[str] = (),
    query_text: str | None = None,
) -> tuple[str, str] | None:
    """Classify only an explicit single CN04 group balance point lookup.

    Classification is request-driven; manifest amounts and party names are
    never used to decide what the caller asked. Any extra named-counterparty
    resolution, contradictory query text, or wider time/scope request refuses.
    """

    if not isinstance(text, str) or not text.strip():
        return None
    if query_text is not None and query_text != text:
        return None
    if (
        str(ticker or "").upper() != _TICKER
        or tuple(sorted({str(value).upper() for value in requested_tickers if value})) != (_TICKER,)
        or str(business_code or "").upper() != _CODE
        or operation != "lookup"
        or fetch_all is not False
        or as_of != _DAY
        or reporting_scope != _SCOPE
        or completeness_required
        or knowledge_as_of is not None
        or named_counterparty_selectors
    ):
        return None

    folded = _fold(text)
    if (
        not any(phrase in folded for phrase in (
            "bao cao hop nhat msn", "bctc hop nhat msn", "consolidated msn report",
            "msn consolidated report",
        ))
        or not any(phrase in folded for phrase in ("masan", "msn"))
        or not any(phrase in folded for phrase in ("so du", "balance"))
    ):
        return None

    # Require exactly one explicit day and reject a conflicting year or cutoff.
    if _dates(text) != (_DAY,):
        return None
    years = set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", folded))
    if years != {"2025"}:
        return None
    if any(token in folded for token in (
        "hien tai", "hien nay", "bay gio", "moi nhat", "latest", "currently",
        "known as of", "published as of", "cong bo den", "duoc biet den", "tinh den",
        "knowledge cutoff", "cutoff", "current balance", "so du hien tai",
        "tat ca", "toan bo", "day du", "danh sach", "liet ke", "full list", "complete",
        "tong cong", "parent total", "sum of", "bao nhieu ben", "cho tung ben",
        "theo tung ben", "cho techcombank", "techcombank", "bidv", "vietcombank",
        "vietinbank", "cash", "tien mat", "dong tien", "phat sinh", "trong nam",
        "da thanh toan trong", "da nhan tien", "tien da thu", "tien da tra",
        "cash received", "cash paid", "balance change", "bien dong",
        "so sanh", "compare", "rank", "xep hang", "ty le", "ratio", "%",
        "rieng", "separate", "standalone", "phap nhan", "legal entity only",
        "khong bao gom", "loai tru", "excluding",
    )):
        return None

    has_deposit = "tien dat coc" in folded or "contract deposit" in folded or "deposits" in folded
    if not has_deposit:
        return None
    has_paid = any(phrase in folded for phrase in (
        "da tra", "paid", "payment made",
    ))
    has_received = any(phrase in folded for phrase in (
        "nhan tu", "deposits received", "deposit received",
    ))
    if has_paid == has_received:
        return None
    balance_type = "contract_deposit_paid" if has_paid else "contract_deposit_received"

    has_noncurrent = any(phrase in folded for phrase in ("dai han", "long term", "long-term", "non-current", "non current"))
    maturity_text = re.sub(r"\bnon[ -]current\b", " ", folded)
    has_current = any(phrase in maturity_text for phrase in ("ngan han", "short term", "short-term")) or bool(
        re.search(r"(?<![a-z])current(?![a-z])", maturity_text)
    )
    if has_current == has_noncurrent:
        return None
    maturity = "current" if has_current else "non_current"
    if requested_balance_type is not None and requested_balance_type != balance_type:
        return None
    if requested_maturity_bucket is not None and requested_maturity_bucket != maturity:
        return None
    return balance_type, maturity


def select_cn04_snapshot(
    snapshots: Sequence[Mapping[str, Any]],
    trusted_manifests: Sequence[Mapping[str, Any]],
    **request: Any,
) -> tuple[Mapping[str, Any], CN04Projection] | None:
    """Select one exact manifest, then validate its imported snapshot.

    Each trusted-manifest item has ``manifest``, ``sha256``, and ``filename``.
    These reviewed manifest pins, rather than storage snapshots, are the trust
    root for the closed four-row selection.
    """

    classified = classify_cn04_request(**request)
    if classified is None:
        return None
    balance_type, maturity = classified
    allowed_pairs = {
        ("contract_deposit_received", "current"),
        ("contract_deposit_received", "non_current"),
        ("contract_deposit_paid", "current"),
        ("contract_deposit_paid", "non_current"),
    }
    trusted_by_sha: dict[str, Mapping[str, Any]] = {}
    observed_pairs: set[tuple[str, str]] = set()
    for item in trusted_manifests:
        if not isinstance(item, Mapping):
            return None
        manifest = item.get("manifest")
        digest = str(item.get("sha256") or "").lower()
        filename = item.get("filename")
        if (
            not isinstance(manifest, Mapping)
            or not isinstance(filename, str)
            or not filename
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or manifest.get("business_codes") != [_CODE]
            or manifest.get("ticker") != _TICKER
            or manifest.get("native_ticker") != _TICKER
        ):
            return None
        # Importer manifests deliberately keep the application rule out of
        # the manifest payload.  The separately reviewed manifest-set index
        # carries that rule alongside the immutable manifest SHA.
        rule = item.get("rule")
        query_rows = manifest.get("queries")
        if (
            not isinstance(rule, Mapping)
            or rule.get("g2_cn04_unnamed_group_balance") is not True
            or not isinstance(query_rows, list) or len(query_rows) != 1
        ):
            return None
        query = query_rows[0]
        pair = (str(query.get("balance_type") or ""), str(query.get("maturity_bucket") or ""))
        if pair not in allowed_pairs or pair in observed_pairs or digest in trusted_by_sha:
            return None
        observed_pairs.add(pair)
        trusted_by_sha[digest] = {
            "manifest": manifest,
            "sha256": digest,
            "filename": filename,
            "rule": rule,
        }
    if observed_pairs != allowed_pairs:
        return None

    selected = [
        item for item in trusted_by_sha.values()
        if item["manifest"]["queries"][0].get("balance_type") == balance_type
        and item["manifest"]["queries"][0].get("maturity_bucket") == maturity
    ]
    if len(selected) != 1:
        return None
    trusted = selected[0]
    # This adapter currently serves four individually reviewed templates.
    # Refuse appended requests instead of substituting a selected row into a
    # narrower-party, parent-total, multi-issuer, or otherwise wider query.
    query_text = str(trusted["manifest"]["queries"][0].get("text") or "")
    if not query_text or _fold(request.get("text")) != _fold(query_text):
        return None
    matches = [
        snapshot for snapshot in snapshots
        if isinstance(snapshot, Mapping)
        and str(snapshot.get("manifest_sha256") or "").lower() == trusted["sha256"]
    ]
    if len(matches) != 1:
        return None
    projection = project_cn04_snapshot(
        matches[0],
        trusted["manifest"],
        trusted_manifest_rule=trusted["rule"],
        trusted_manifest_sha256=trusted["sha256"],
        trusted_manifest_filename=trusted["filename"],
    )
    if projection is None:
        return None
    return matches[0], projection


def _decode_canonical(snapshot: Mapping[str, Any], manifest: Mapping[str, Any]) -> Mapping[str, Any] | None:
    envelope = snapshot.get("canonical")
    if not isinstance(envelope, Mapping):
        return None
    encoded = envelope.get("base64")
    expected_sha = str(((manifest.get("artifacts") or {}).get("canonical") or {}).get("sha256") or "").lower()
    if not isinstance(encoded, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
        return None
    try:
        raw = base64.b64decode(encoded, validate=True)
        digest = hashlib.sha256(raw).hexdigest()
        canonical = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if digest != expected_sha or str(envelope.get("sha256") or "").lower() != digest or not isinstance(canonical, dict):
        return None
    return canonical


def project_cn04_snapshot(
    snapshot: Mapping[str, Any],
    trusted_manifest: Mapping[str, Any],
    *,
    trusted_manifest_rule: Mapping[str, Any],
    trusted_manifest_sha256: str,
    trusted_manifest_filename: str,
) -> CN04Projection | None:
    """Verify the importer envelope and project its one unnamed balance row."""

    manifest_sha = str(trusted_manifest_sha256 or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", manifest_sha):
        return None
    if (
        snapshot.get("schema") != "g2-ui-chat-snapshot/v1"
        or snapshot.get("manifest_sha256") != manifest_sha
        or snapshot.get("manifest") != trusted_manifest
        or snapshot.get("query_templates") != trusted_manifest.get("queries")
        or snapshot.get("lifecycle") != "staged"
        or snapshot.get("is_active") is not False
        or snapshot.get("synthetic_only") is not False
        or snapshot.get("factual_authority_verified") is not False
        or snapshot.get("source_authority_status") != "NOT_VERIFIED"
    ):
        return None
    manifest_source = snapshot.get("manifest_source")
    if (
        not isinstance(manifest_source, Mapping)
        or manifest_source.get("filename") != trusted_manifest_filename
        or str(manifest_source.get("sha256") or "").lower() != manifest_sha
    ):
        return None
    if (
        trusted_manifest.get("ticker") != _TICKER
        or trusted_manifest.get("native_ticker") != _TICKER
        or trusted_manifest.get("business_codes") != [_CODE]
        or trusted_manifest.get("report_type") != "g2_test_snapshot_cn04"
        or trusted_manifest.get("consolidated") is not True
        or trusted_manifest.get("reporting_scope") != _SCOPE
        or trusted_manifest.get("source_authority_status") != "NOT_VERIFIED"
        or trusted_manifest.get("factual_authority_verified") is not False
        or trusted_manifest.get("human_direct_fact_approval") is not False
        or trusted_manifest.get("complete_source_coverage") is not False
        or trusted_manifest.get("source_known_as_of") is not None
        or trusted_manifest.get("official_known_as_of") is not None
        or trusted_manifest.get("publication_at") is not None
        or trusted_manifest.get("observed_as_of") != _DAY
    ):
        return None
    rule = trusted_manifest_rule
    if (
        not isinstance(rule, Mapping)
        or rule.get("g2_cn04_unnamed_group_balance") is not True
        or rule.get("unit_key") != trusted_manifest.get("unit_key")
        or rule.get("report_type") != trusted_manifest.get("report_type")
        or rule.get("version_tag") != trusted_manifest.get("version_tag")
        or rule.get("balance_type") not in _EXPECTED_BALANCE_TYPES
        or rule.get("maturity_bucket") not in _EXPECTED_MATURITIES
        or rule.get("selected_record_ids") != trusted_manifest.get("selected_record_ids")
        or rule.get("canonical_sha256") != ((trusted_manifest.get("artifacts") or {}).get("canonical") or {}).get("sha256")
    ):
        return None
    selected_ids = trusted_manifest.get("selected_record_ids")
    queries = trusted_manifest.get("queries")
    if (
        not isinstance(selected_ids, list) or len(selected_ids) != 1
        or trusted_manifest.get("selected_query_result_ids") != []
        or not isinstance(queries, list) or len(queries) != 1
    ):
        return None
    query = queries[0]
    if (
        not isinstance(query, Mapping)
        or query.get("business_code") != _CODE
        or query.get("ticker") != _TICKER
        or query.get("document_id") != rule.get("source_document_id")
        or query.get("operation") != "lookup"
        or query.get("fetch_all") is not False
        or query.get("as_of") != _DAY
        or query.get("record_type") != "balance"
        or query.get("predicate") != "balance"
        or query.get("direction") != "forward"
        or query.get("balance_type") not in _EXPECTED_BALANCE_TYPES
        or query.get("maturity_bucket") not in _EXPECTED_MATURITIES
        or query.get("source_observation_mode") != "source_disclosed_unnamed_group_point_balance"
        or query.get("subject_name") != "Masan Group Corporation and its subsidiaries"
        or trusted_manifest.get("selected_balance_contract") != {
            "business_code": _CODE,
            "record_type": "balance",
            "balance_type": query.get("balance_type"),
            "maturity_bucket": query.get("maturity_bucket"),
            "as_of": _DAY,
            "counterparty_id": None,
            "counterparty_scope": "unnamed_group",
            "query_join_eligibility": "not_eligible_unnamed_group",
        }
        or rule.get("balance_type") != query.get("balance_type")
        or rule.get("maturity_bucket") != query.get("maturity_bucket")
    ):
        return None

    canonical = _decode_canonical(snapshot, trusted_manifest)
    canonical_envelope = snapshot.get("canonical")
    canonical_raw_base64 = canonical_envelope.get("base64") if isinstance(canonical_envelope, Mapping) else None
    if canonical is None:
        return None
    if not isinstance(canonical_raw_base64, str):
        return None
    documents = canonical.get("documents")
    if not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], Mapping):
        return None
    document = documents[0]
    if (
        document.get("id") != rule.get("source_document_id")
        or document.get("source_version_id") != rule.get("source_version_id")
        or document.get("source_sha256") != rule.get("source_sha256")
        or document.get("ticker") != _TICKER
        or document.get("reporting_scope") != _SCOPE
        or document.get("publication_status") != "report_only"
        or document.get("is_active") is not False
    ):
        return None
    balances = canonical.get("balances")
    if not isinstance(balances, list):
        return None
    rows = [row for row in balances if isinstance(row, Mapping) and row.get("id") == selected_ids[0]]
    if len(rows) != 1:
        return None
    row = rows[0]
    temporal = row.get("temporal")
    if (
        row.get("record_type") != "balance"
        or row.get("balance_type") != query.get("balance_type")
        or row.get("maturity_bucket") != query.get("maturity_bucket")
        or row.get("as_of") != _DAY
        or row.get("reporting_scope") != _SCOPE
        or row.get("counterparty_id") is not None
        or row.get("counterparty_scope") != "unnamed_group"
        or row.get("query_join_eligibility") != "not_eligible_unnamed_group"
        or not isinstance(temporal, Mapping)
        or temporal.get("observed_as_of") != _DAY
        or temporal.get("observed_as_of_precision") != "day"
        or temporal.get("known_at") is not None
        or temporal.get("publication_at") is not None
        or temporal.get("valid_from") is not None
        or temporal.get("valid_to") is not None
        or temporal.get("validity_status") != "point_observation"
        or row.get("review_status") != "not_reviewed"
    ):
        return None
    entities = canonical.get("entities")
    if not isinstance(entities, list):
        return None
    reporters = [
        entity for entity in entities
        if isinstance(entity, Mapping)
        and entity.get("id") == row.get("reporting_entity_id")
        and entity.get("record_type") == "entity"
        and entity.get("publication_status") == "report_only"
        and entity.get("reporting_scope") == _SCOPE
        and document.get("id") in (entity.get("source_document_ids") or ())
    ]
    if len(reporters) != 1:
        return None
    amount_rows = row.get("amounts")
    evidence_ids = row.get("evidence_ids")
    field_evidence = row.get("field_evidence")
    if (
        not isinstance(amount_rows, list) or len(amount_rows) != 1
        or not isinstance(amount_rows[0], Mapping)
        or not isinstance(evidence_ids, list) or not evidence_ids
        or len(evidence_ids) != len(set(str(value) for value in evidence_ids))
        or not isinstance(field_evidence, Mapping)
    ):
        return None
    amount = amount_rows[0]
    amount_ids = amount.get("evidence_ids")
    if (
        amount.get("currency") != "VND"
        or amount.get("unit") != "VND Million"
        or amount.get("period") != _DAY
        or amount.get("value_semantics") != "source_unit"
        or amount.get("raw_status") != "reported_amount"
        or not amount.get("raw_value")
        or not amount.get("value")
        or not isinstance(amount_ids, list)
        or not amount_ids
        or not set(str(value) for value in amount_ids).issubset(set(str(value) for value in evidence_ids))
    ):
        return None
    def bound_field(path: str) -> bool:
        value = field_evidence.get(path)
        return (
            isinstance(value, list)
            and bool(value)
            and len(value) == len(set(str(item) for item in value))
            and set(str(item) for item in value).issubset(set(str(item) for item in evidence_ids))
        )

    required_leaf_paths = (
        "as_of",
        "balance_type",
        "maturity_bucket",
        "counterparty_scope",
        "qualifiers.counterparty_scope",
        "qualifiers.relationship_basis_raw",
        "temporal.observed_as_of",
        "amounts[0].currency",
        "measurement_basis",
        "amounts[0].period",
        "amounts[0].raw_value",
        "amounts[0].unit",
        "amounts[0].unit_multiplier",
        "amounts[0].value_decimal",
    )
    if any(not bound_field(path) for path in required_leaf_paths):
        return None
    evidences = canonical.get("evidences")
    if not isinstance(evidences, list):
        return None
    evidence_by_id = {
        str(item.get("id")): item for item in evidences
        if isinstance(item, Mapping) and item.get("id")
    }
    if any(str(value) not in evidence_by_id for value in evidence_ids):
        return None
    # Every linked receipt must be source-local to this same document/version.
    if any(
        evidence_by_id[str(value)].get("source_document_id") != document.get("id")
        or evidence_by_id[str(value)].get("publication_status") != "report_only"
        for value in evidence_ids
    ):
        return None
    return CN04Projection(
        unit_key=str(trusted_manifest.get("unit_key") or ""),
        manifest_sha256=manifest_sha,
        manifest=trusted_manifest,
        query=query,
        canonical=canonical,
        canonical_raw_base64=canonical_raw_base64,
        document=document,
        row=row,
        reporting_entity=reporters[0],
        evidence_by_id=evidence_by_id,
    )


def bind_cn04_native_answer(
    projection: CN04Projection,
    native_answer: Mapping[str, Any],
    native_output_contract_raw: bytes,
) -> bool:
    """Require the Native claim and every citation to match the projected row."""

    native_output_contract = load_native_output_contract(native_output_contract_raw)
    if native_output_contract is None:
        return False
    contract_rows = native_output_contract.get("contracts")
    if not isinstance(contract_rows, list) or len(contract_rows) != 4:
        return False
    contract_matches = [
        value for value in contract_rows
        if isinstance(value, Mapping)
        and value.get("unit_key") == projection.unit_key
        and value.get("manifest_sha256") == projection.manifest_sha256
    ]
    if len(contract_matches) != 1:
        return False
    output_contract = contract_matches[0]
    native_artifact = ((projection.manifest.get("artifacts") or {}).get("native_actual_answers") or {})
    if (
        set(output_contract) != {
            "answer_projection_sha256", "degradation", "manifest_sha256", "native_actual_answers_sha256",
            "receipts", "text_sha256", "unit_key",
        }
        or output_contract.get("native_actual_answers_sha256") != native_artifact.get("sha256")
        or not re.fullmatch(r"[0-9a-f]{64}", str(output_contract.get("answer_projection_sha256") or ""))
        or not re.fullmatch(r"[0-9a-f]{64}", str(output_contract.get("text_sha256") or ""))
        or not isinstance(output_contract.get("receipts"), list)
    ):
        return False
    if set(native_answer) != _NATIVE_ANSWER_KEYS or native_answer.get("state") != "partial":
        return False
    if _normalized_native_answer_sha256(native_answer) != output_contract.get("answer_projection_sha256"):
        return False
    claims = native_answer.get("claims")
    receipts = native_answer.get("evidence")
    row = projection.row
    doc = projection.document
    reporter = projection.reporting_entity
    if not isinstance(claims, list) or len(claims) != 1 or not isinstance(claims[0], Mapping):
        return False
    if not isinstance(receipts, list) or not receipts:
        return False
    claim = claims[0]
    answer_text = native_answer.get("text")
    if (
        not isinstance(answer_text, str)
        or hashlib.sha256(answer_text.encode("utf-8")).hexdigest() != output_contract.get("text_sha256")
        or native_answer.get("degradation") != output_contract.get("degradation")
    ):
        return False
    if set(claim) != _CLAIM_KEYS:
        return False
    expected_fields = {
        "canonical_record_id": row.get("id"),
        "record_type": "balance",
        "business_code": _CODE,
        "balance_type": row.get("balance_type"),
        "maturity_bucket": row.get("maturity_bucket"),
        "as_of": _DAY,
        "observed_as_of": _DAY,
        "source_observed_as_of": _DAY,
        "as_of_precision": "day",
        "reporting_scope": _SCOPE,
        "direction_status": row.get("direction_status"),
        "counterparty_id": None,
        "counterparty_name": None,
        "counterparty_scope": "unnamed_group",
        "query_join_eligibility": "not_eligible_unnamed_group",
        "reporting_entity_id": row.get("reporting_entity_id"),
        "reporting_entity_name": reporter.get("display_name") or reporter.get("name_raw"),
        "source_document_id": doc.get("id"),
        "source_version_id": doc.get("source_version_id"),
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "complete_source_coverage": False,
        "coverage_status": "partial",
        "source_scope_mode": "cn04_public_unnamed_group_point_balance",
        "source_time_basis": "point_observation",
        "source_known_as_of": None,
        "source_publication_at": None,
        "valid_from": None,
        "valid_to": None,
        "temporal": row.get("temporal"),
        "qualifiers": row.get("qualifiers"),
    }
    if any(claim.get(key) != value for key, value in expected_fields.items()):
        return False
    if (
        claim.get("column_label_raw") != row.get("column_label_raw")
        or claim.get("description_raw") not in (None, "", row.get("description_raw"))
        or claim.get("scope") not in (None, _SCOPE)
        or claim.get("direction") != projection.query.get("direction")
        or claim.get("instrument_id") not in (None, "")
        or claim.get("participants") != []
        or claim.get("predicate") != ""
        or claim.get("transaction_type") != ""
        or not isinstance(claim.get("scope_limitation"), str)
    ):
        return False
    source_chunks = {
        str(projection.evidence_by_id[str(evidence_id)].get("source_chunk_id"))
        for evidence_id in row.get("evidence_ids", ())
        if projection.evidence_by_id[str(evidence_id)].get("source_chunk_id")
    }
    claim_chunks = claim.get("source_chunk_ids")
    if (
        claim.get("reporting_entity_kind") != reporter.get("entity_kind")
        or claim.get("subject_id") != reporter.get("id")
        or claim.get("subject_name") != (reporter.get("display_name") or reporter.get("name_raw"))
        or claim.get("subject_kind") != reporter.get("entity_kind")
        or claim.get("object_id") not in (None, "")
        or claim.get("object_kind") not in (None, "")
        or claim.get("object_name") not in (None, "")
        or not isinstance(claim_chunks, list)
        or len(claim_chunks) != len(set(str(value) for value in claim_chunks))
        or set(str(value) for value in claim_chunks) != source_chunks
    ):
        return False

    row_evidence_ids = [str(value) for value in row.get("evidence_ids", ())]
    claim_evidence_ids = claim.get("evidence_ids")
    if (
        not isinstance(claim_evidence_ids, list)
        or len(claim_evidence_ids) != len(set(str(value) for value in claim_evidence_ids))
        or set(str(value) for value in claim_evidence_ids) != set(row_evidence_ids)
        or not isinstance(claim.get("source_lineage_evidence_ids"), list)
        or set(str(value) for value in claim.get("source_lineage_evidence_ids", ())) != set(row_evidence_ids)
        or len(claim.get("source_lineage_evidence_ids", ())) != len(row_evidence_ids)
        or len(receipts) != len(row_evidence_ids)
    ):
        return False
    linked_amounts = claim.get("amounts")
    source_amounts = row.get("amounts")
    if (
        not isinstance(linked_amounts, list) or len(linked_amounts) != 1
        or not isinstance(linked_amounts[0], Mapping)
        or not isinstance(source_amounts, list) or len(source_amounts) != 1
    ):
        return False
    source_amount = source_amounts[0]
    native_amount = linked_amounts[0]
    if set(native_amount) != _AMOUNT_OUTPUT_KEYS:
        return False
    if any(field in source_amount and native_amount.get(field) != source_amount.get(field) for field in _AMOUNT_FIELDS):
        return False
    amount_ids = native_amount.get("evidence_ids")
    source_amount_ids = source_amount.get("evidence_ids")
    if (
        not isinstance(amount_ids, list)
        or not isinstance(source_amount_ids, list)
        or set(str(value) for value in amount_ids) != set(str(value) for value in source_amount_ids)
        or len(amount_ids) != len(set(str(value) for value in amount_ids))
    ):
        return False
    primary_evidence_ids = {
        str(receipt.get("evidence_id"))
        for receipt in receipts
        if isinstance(receipt, Mapping)
        and isinstance(receipt.get("metadata"), Mapping)
        and receipt["metadata"].get("citation_role") == "primary_source_row"
    }
    if (
        len(primary_evidence_ids) != 1
        or not primary_evidence_ids.issubset(set(str(value) for value in row.get("evidence_ids", ())))
    ):
        return False

    contract_receipts = output_contract.get("receipts")
    if (
        not isinstance(contract_receipts, list)
        or len(contract_receipts) != len(row_evidence_ids)
        or any(not isinstance(value, Mapping) for value in contract_receipts)
    ):
        return False
    contract_by_evidence = {
        str(value.get("evidence_id") or ""): value
        for value in contract_receipts
        if isinstance(value, Mapping) and value.get("evidence_id")
    }
    if (
        len(contract_by_evidence) != len(contract_receipts)
        or set(contract_by_evidence) != set(row_evidence_ids)
        or any(set(value) != {"citation_role", "evidence_id", "page_number_scheme", "source_type"}
               for value in contract_receipts)
    ):
        return False

    seen: set[str] = set()
    for receipt in receipts:
        if not isinstance(receipt, Mapping):
            return False
        if set(receipt) != _RECEIPT_KEYS:
            return False
        evidence_id = str(receipt.get("evidence_id") or "")
        if not evidence_id or evidence_id in seen or evidence_id not in row_evidence_ids:
            return False
        seen.add(evidence_id)
        source = projection.evidence_by_id.get(evidence_id)
        metadata = receipt.get("metadata")
        if not isinstance(source, Mapping) or not isinstance(metadata, Mapping):
            return False
        if set(metadata) != _RECEIPT_METADATA_KEYS:
            return False
        if receipt.get("claim_scope") != row.get("id"):
            return False
        chunk_id = source.get("source_chunk_id")
        line_start = source.get("line_start")
        expected_ref = f"{doc.get('id')}:{chunk_id}:{line_start}"
        if receipt.get("source_ref") != expected_ref:
            return False
        output_receipt = contract_by_evidence.get(evidence_id)
        if not isinstance(output_receipt, Mapping):
            return False
        if (
            receipt.get("source_type") != output_receipt.get("source_type")
            or metadata.get("citation_role") != output_receipt.get("citation_role")
            or metadata.get("page_number_scheme") != output_receipt.get("page_number_scheme")
            or metadata.get("page_number_scheme") != source.get("page_number_scheme")
        ):
            return False
        expected_metadata = {
            "source_document_id": doc.get("id"),
            "source_version_id": doc.get("source_version_id"),
            "source_chunk_id": chunk_id,
            "line_start": source.get("line_start"),
            "line_end": source.get("line_end"),
            "physical_page_start": source.get("physical_page_start"),
            "physical_page_end": source.get("physical_page_end"),
            "printed_page_label": source.get("printed_page_label"),
            "excerpt_raw": source.get("excerpt_raw"),
            "source_locator_raw": source.get("source_locator_raw"),
            "maturity_bucket": row.get("maturity_bucket"),
            "counterparty_scope": "unnamed_group",
            "reporting_scope": _SCOPE,
            "source_observed_as_of": _DAY,
            "source_known_as_of": None,
            "source_publication_at": None,
            "source_valid_from": None,
            "source_valid_to": None,
            "query_join_eligibility": "not_eligible_unnamed_group",
            "source_time_basis": "point_observation",
        }
        if any(metadata.get(key) != value for key, value in expected_metadata.items()):
            return False
    current = row.get("maturity_bucket") == "current"
    routing = native_answer.get("routing_metadata")
    if not isinstance(routing, Mapping) or set(routing) != _ROUTING_METADATA_KEYS or any(
        routing.get(key) != value for key, value in {
            "canonical_record_ids": [row.get("id")],
            "complete_source_coverage": False,
            "counterparty_scope": "unnamed_group",
            "coverage_status": "partial",
            "direction": projection.query.get("direction"),
            "factual_authority_verified": False,
            "query_join_eligibility": "not_eligible_unnamed_group",
            "query_result_ids": [],
            "source_document_id": doc.get("id"),
            "source_version_id": doc.get("source_version_id"),
            "record_type": "balance",
            "reporting_scope": _SCOPE,
            "source_authority_status": "NOT_VERIFIED",
            "source_observed_as_of": _DAY,
            "source_time_basis": "point_observation",
            "source_known_as_of": None,
            "source_publication_at": None,
            "reviewed": True,
        }.items()
    ):
        return False
    try:
        reviewed_at = datetime.fromisoformat(str(routing.get("review_snapshot_as_of") or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    if reviewed_at.tzinfo is None:
        return False
    if claim.get("review_snapshot_as_of") != routing.get("review_snapshot_as_of") or any(
        not isinstance(receipt.get("metadata"), Mapping)
        or receipt["metadata"].get("review_snapshot_as_of") != routing.get("review_snapshot_as_of")
        for receipt in receipts
    ):
        return False
    routing_limit = _fold(routing.get("scope_limitation"))
    routing_tenor_text = re.sub(r"\bnon[-_ ]current\b", " ", routing_limit)
    routing_current = any(term in routing_tenor_text for term in ("ngan han", "short term", "short-term")) or bool(
        re.search(r"(?<![a-z])current(?![a-z])", routing_tenor_text)
    )
    routing_noncurrent = any(term in routing_limit for term in ("dai han", "long term", "long-term", "non_current", "non-current", "non current"))
    if (
        (routing_current and routing_noncurrent)
        or (routing_current and not current)
        or (routing_noncurrent and current)
        or "counterparty remains unnamed" not in routing_limit
        or "complete source coverage" not in routing_limit
        or not any(term in routing_limit for term in ("cash received/paid", "cash received or paid", "cash receipt or payment", "cash transaction"))
    ):
        return False
    text = _fold(native_answer.get("text"))
    raw_value = _fold(source_amount.get("raw_value"))
    unit = _fold(source_amount.get("unit"))
    reporter_name = _fold(reporter.get("display_name") or reporter.get("name_raw"))
    maturity_phrases = ("ngan han", "short term", "short-term") if current else (
        "dai han", "long term", "long-term", "non-current", "non current",
    )
    if not all(value and value in text for value in (raw_value, unit, reporter_name)) or not any(
        phrase in text for phrase in maturity_phrases
    ):
        return False
    if "tien dat coc" not in text and "contract deposit" not in text:
        return False
    direction_text = "nhan" if row.get("balance_type") == "contract_deposit_received" else "tra"
    if direction_text not in text:
        return False
    unnamed_text = any(phrase in text for phrase in (
        "khong neu ten ben doi ung",
        "phan bo cho mot ben doi ung cu the",
    ))
    no_cash_text = (
        "khong chung minh dong tien" in text
        or (
            "khong chung minh mot giao dich thanh toan bang tien" in text
            and "so du ke toan duoc bao cao" in text
        )
    )
    if not unnamed_text or not no_cash_text:
        return False
    limit = _fold(claim.get("scope_limitation"))
    positive_limit_terms = ("ngan han", "short term", "short-term", "current") if current else (
        "dai han", "long term", "long-term", "non-current", "non current", "non_current",
    )
    negative_limit_terms = ("dai han", "long term", "long-term", "non-current", "non current", "non_current") if current else (
        "ngan han", "short term", "short-term",
    )
    if not any(term in limit for term in positive_limit_terms) or any(
        term in limit for term in negative_limit_terms
    ):
        return False
    if not any(term in limit for term in (
        "counterparty remains unnamed", "unnamed counterparty",
    )):
        return False
    if not any(term in limit for term in (
        "certify complete financial-statement coverage",
        "complete source coverage is not established",
    )):
        return False
    if not any(term in limit for term in (
        "prove a cash transaction", "prove cash receipt or payment",
    )):
        return False
    return seen == set(row_evidence_ids)


def cn04_output_contract_entry(
    unit_key: str, manifest_sha256: str, native_output_contract_raw: bytes,
) -> Mapping[str, Any] | None:
    contract = load_native_output_contract(native_output_contract_raw)
    rows = contract.get("contracts") if isinstance(contract, Mapping) else None
    matches = [
        row for row in rows or ()
        if isinstance(row, Mapping)
        and row.get("unit_key") == unit_key
        and row.get("manifest_sha256") == manifest_sha256
    ]
    return matches[0] if len(matches) == 1 else None


def cn04_binding_proof(
    projection: CN04Projection,
    native_answer: Mapping[str, Any],
    native_output_contract_raw: bytes,
) -> tuple[dict[str, Any], str] | None:
    """Capture the exact source/native inputs already verified by the adapter."""
    if not bind_cn04_native_answer(projection, native_answer, native_output_contract_raw):
        return None
    contract = cn04_output_contract_entry(
        projection.unit_key, projection.manifest_sha256, native_output_contract_raw,
    )
    claims = native_answer.get("claims")
    receipts = native_answer.get("evidence")
    if contract is None or not isinstance(claims, list) or len(claims) != 1 or not isinstance(receipts, list):
        return None
    evidence_ids = projection.row.get("evidence_ids")
    if not isinstance(evidence_ids, list):
        return None
    proof = {
        "schema": "g2-cn04-source-native-binding-proof/2",
        "unit_key": projection.unit_key,
        "manifest_sha256": projection.manifest_sha256,
        "canonical_sha256": str(((projection.manifest.get("artifacts") or {}).get("canonical") or {}).get("sha256") or "").lower(),
        "canonical_raw_base64": projection.canonical_raw_base64,
        "answer_projection_sha256": contract.get("answer_projection_sha256"),
        "text_sha256": contract.get("text_sha256"),
        "row": copy.deepcopy(dict(projection.row)),
        "document": copy.deepcopy(dict(projection.document)),
        "reporting_entity": copy.deepcopy(dict(projection.reporting_entity)),
        "evidence_by_id": {
            str(evidence_id): copy.deepcopy(dict(projection.evidence_by_id[str(evidence_id)]))
            for evidence_id in evidence_ids
        },
        "native_answer": copy.deepcopy(dict(native_answer)),
        "native_claim": copy.deepcopy(dict(claims[0])),
        "native_receipts": copy.deepcopy(receipts),
    }
    try:
        raw = json.dumps(proof, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        return None
    return proof, hashlib.sha256(raw).hexdigest()


def _reverse_cn04_evidence_refs(value: Any, reverse: Mapping[str, str], *, key: str = "") -> Any:
    if key == "source_lineage_evidence_ids":
        return copy.deepcopy(value)
    if isinstance(value, Mapping):
        return {
            str(item_key): _reverse_cn04_evidence_refs(item, reverse, key=str(item_key))
            for item_key, item in value.items()
        }
    if isinstance(value, list):
        if key.endswith("evidence_ids"):
            return [reverse.get(str(item), str(item)) for item in value]
        return [_reverse_cn04_evidence_refs(item, reverse, key=key) for item in value]
    if isinstance(value, tuple):
        if key.endswith("evidence_ids"):
            return [reverse.get(str(item), str(item)) for item in value]
        return [_reverse_cn04_evidence_refs(item, reverse, key=key) for item in value]
    if key.endswith("evidence_id") and isinstance(value, str):
        return reverse.get(value, value)
    return value


def verify_cn04_bound_claim(claim: Mapping[str, Any], receipts: Sequence[Any]) -> bool:
    """Recheck the closed CN04 source/native projection after execution remapping."""
    if not isinstance(claim, Mapping) or not isinstance(receipts, (list, tuple)) or not receipts:
        return False
    if (
        claim.get("test_business_code") != _CODE
        or claim.get("g2_test_snapshot") is not True
        or claim.get("concept_id") != "g2_cn04_unnamed_group_balance"
        or claim.get("ticker") != _TICKER
        or claim.get("ui_partition_ticker") != _TICKER
        or claim.get("native_source_ticker") != _TICKER
        or claim.get("record_type") != "balance"
        or claim.get("counterparty_id") is not None
        or claim.get("counterparty_name") is not None
        or claim.get("counterparty_scope") != "unnamed_group"
        or claim.get("query_join_eligibility") != "not_eligible_unnamed_group"
        or claim.get("reporting_scope") != _SCOPE
        or claim.get("scope") != _SCOPE
        or claim.get("source_authority_status") != "NOT_VERIFIED"
        or claim.get("factual_authority_verified") is not False
        or claim.get("complete_source_coverage") is not False
        or claim.get("coverage_status") != "partial"
        or claim.get("source_known_as_of") is not None
        or claim.get("source_publication_at") is not None
        or claim.get("valid_from") is not None
        or claim.get("valid_to") is not None
    ):
        return False

    primary = [
        receipt for receipt in receipts
        if isinstance(getattr(receipt, "metadata", None), Mapping)
        and receipt.metadata.get("citation_role") == "primary_source_row"
    ]
    if len(primary) != 1:
        return False
    primary_meta = primary[0].metadata
    proof_raw = primary_meta.get("worker_verified_cn04_balance_json")
    proof_sha = str(primary_meta.get("g2_cn04_binding_sha256") or "").lower()
    if not isinstance(proof_raw, str) or not re.fullmatch(r"[0-9a-f]{64}", proof_sha):
        return False
    try:
        proof = json.loads(proof_raw)
        actual_proof_sha = hashlib.sha256(
            json.dumps(proof, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()
    except (TypeError, ValueError, json.JSONDecodeError):
        return False
    if actual_proof_sha != proof_sha or claim.get("g2_cn04_binding_sha256") != proof_sha:
        return False
    proof_keys = {
        "schema", "unit_key", "manifest_sha256", "canonical_sha256", "canonical_raw_base64", "answer_projection_sha256",
        "text_sha256", "row", "document", "reporting_entity", "evidence_by_id", "native_answer",
        "native_claim", "native_receipts",
    }
    if set(proof) != proof_keys or proof.get("schema") != "g2-cn04-source-native-binding-proof/2":
        return False
    manifest_sha = str(proof.get("manifest_sha256") or "").lower()
    unit_key = str(proof.get("unit_key") or "")
    try:
        trusted = load_packaged_trusted_cn04_manifest_set()
        contract_raw = Path(__file__).with_name("cn04_native_output_contract003.json").read_bytes()
    except OSError:
        return False
    if not trusted or hashlib.sha256(contract_raw).hexdigest() != _NATIVE_OUTPUT_CONTRACT_SHA256:
        return False
    trusted_rows = [
        item for item in trusted
        if item.get("sha256") == manifest_sha and item.get("manifest", {}).get("unit_key") == unit_key
    ]
    contract = cn04_output_contract_entry(unit_key, manifest_sha, contract_raw)
    if len(trusted_rows) != 1 or contract is None:
        return False
    manifest = trusted_rows[0]["manifest"]
    trusted_rule = trusted_rows[0]["rule"]
    row = proof.get("row")
    document = proof.get("document")
    reporter = proof.get("reporting_entity")
    native_answer = proof.get("native_answer")
    native_claim = proof.get("native_claim")
    native_receipts = proof.get("native_receipts")
    evidence_by_id = proof.get("evidence_by_id")
    if (
        not all(isinstance(value, Mapping) for value in (row, document, reporter, native_answer, native_claim, evidence_by_id))
        or not isinstance(native_receipts, list)
        or set(native_answer) != _NATIVE_ANSWER_KEYS
        or native_answer.get("state") != "partial"
    ):
        return False
    native_answer_claims = native_answer.get("claims")
    native_answer_receipts = native_answer.get("evidence")
    if (
        not isinstance(native_answer_claims, list)
        or len(native_answer_claims) != 1
        or native_answer_claims[0] != dict(native_claim)
        or native_answer_receipts != native_receipts
        or _normalized_native_answer_sha256(native_answer) != contract.get("answer_projection_sha256")
    ):
        return False
    review_snapshot = native_answer_claims[0].get("review_snapshot_as_of")
    try:
        review_snapshot_datetime = datetime.fromisoformat(str(review_snapshot or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    if review_snapshot_datetime.tzinfo is None:
        return False
    canonical_sha = str(((manifest.get("artifacts") or {}).get("canonical") or {}).get("sha256") or "").lower()
    try:
        canonical_raw = base64.b64decode(proof.get("canonical_raw_base64"), validate=True)
        canonical_from_proof = json.loads(canonical_raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(canonical_from_proof, Mapping) or hashlib.sha256(canonical_raw).hexdigest() != canonical_sha:
        return False
    canonical_documents = canonical_from_proof.get("documents")
    canonical_balances = canonical_from_proof.get("balances")
    canonical_entities = canonical_from_proof.get("entities")
    canonical_evidences = canonical_from_proof.get("evidences")
    if not all(isinstance(value, list) for value in (canonical_documents, canonical_balances, canonical_entities, canonical_evidences)):
        return False
    canonical_document_rows = [value for value in canonical_documents if isinstance(value, Mapping) and value.get("id") == document.get("id")]
    canonical_balance_rows = [value for value in canonical_balances if isinstance(value, Mapping) and value.get("id") == row.get("id")]
    canonical_reporters = [value for value in canonical_entities if isinstance(value, Mapping) and value.get("id") == reporter.get("id")]
    canonical_evidence_by_id = {
        str(value.get("id")): value for value in canonical_evidences
        if isinstance(value, Mapping) and value.get("id")
    }
    row_evidence_ids = row.get("evidence_ids")
    if (
        len(canonical_documents) != 1
        or len(canonical_document_rows) != 1
        or dict(canonical_document_rows[0]) != dict(document)
        or len(canonical_balance_rows) != 1
        or dict(canonical_balance_rows[0]) != dict(row)
        or len(canonical_reporters) != 1
        or dict(canonical_reporters[0]) != dict(reporter)
        or not isinstance(row_evidence_ids, list)
        or len(canonical_evidence_by_id) != len(canonical_evidences)
        or any(str(value) not in canonical_evidence_by_id for value in row_evidence_ids)
        or dict(evidence_by_id) != {str(value): canonical_evidence_by_id[str(value)] for value in row_evidence_ids}
    ):
        return False
    selected_ids = manifest.get("selected_record_ids")
    if (
        proof.get("canonical_sha256") != canonical_sha
        or contract.get("answer_projection_sha256") != proof.get("answer_projection_sha256")
        or contract.get("text_sha256") != proof.get("text_sha256")
        or row.get("id") not in selected_ids
        or row.get("record_type") != "balance"
        or row.get("balance_type") != manifest.get("queries", [{}])[0].get("balance_type")
        or row.get("maturity_bucket") != manifest.get("queries", [{}])[0].get("maturity_bucket")
        or row.get("as_of") != _DAY
        or row.get("reporting_scope") != _SCOPE
        or row.get("counterparty_id") is not None
        or row.get("counterparty_scope") != "unnamed_group"
        or row.get("query_join_eligibility") != "not_eligible_unnamed_group"
        or document.get("id") != manifest.get("queries", [{}])[0].get("document_id")
        or document.get("id") != trusted_rule.get("source_document_id")
        or document.get("source_sha256") != trusted_rule.get("source_sha256")
        or document.get("source_version_id") != trusted_rule.get("source_version_id")
        or reporter.get("id") != row.get("reporting_entity_id")
        or set(str(value) for value in evidence_by_id) != set(str(value) for value in row.get("evidence_ids", ()))
        or not isinstance(native_claim.get("amounts"), list)
        or not native_claim.get("amounts")
    ):
        return False
    source_amounts = row.get("amounts")
    if not isinstance(source_amounts, list) or len(source_amounts) != 1:
        return False

    native_keys = set(native_claim)
    if not native_keys.issubset(set(claim)) or set(claim) - native_keys - _CN04_CLAIM_ADAPTER_KEYS:
        return False
    expected_adapter_values = {
        "claim_scope": row.get("id"),
        "concept_id": "g2_cn04_unnamed_group_balance",
        "currency": source_amounts[0].get("currency"),
        "g2_cn04_binding_sha256": proof_sha,
        "g2_test_snapshot": True,
        "label": "Source-reported contract-deposit balance",
        "native_source_ticker": _TICKER,
        "scope": _SCOPE,
        "source_sha256": document.get("source_sha256"),
        "test_business_code": _CODE,
        "test_manifest_sha256": manifest_sha,
        "ticker": _TICKER,
        "ui_partition_ticker": _TICKER,
        "unit": source_amounts[0].get("unit"),
        "value": source_amounts[0].get("value"),
    }
    if any(claim.get(key) != value for key, value in expected_adapter_values.items()):
        return False
    if claim.get("verification_status") != "verified":
        return False
    if "obligation_id" in claim and not isinstance(claim.get("obligation_id"), str):
        return False

    reverse: dict[str, str] = {}
    receipt_by_source: dict[str, Any] = {}
    native_receipts_by_id = {
        str(item.get("evidence_id") or ""): item
        for item in native_receipts if isinstance(item, Mapping) and item.get("evidence_id")
    }
    if len(native_receipts_by_id) != len(native_receipts):
        return False
    for receipt in receipts:
        metadata = receipt.metadata if isinstance(getattr(receipt, "metadata", None), Mapping) else {}
        source_id = str(metadata.get("source_evidence_id") or "")
        if not source_id or source_id in receipt_by_source or source_id not in evidence_by_id:
            return False
        expected_id = "g2-balance-" + hashlib.sha256(f"{row.get('id')}\0{source_id}".encode("utf-8")).hexdigest()
        scoped_id = expected_id
        steps = metadata.get("g2_execution_step_ids")
        if steps is None:
            one_step = metadata.get("g2_execution_step_id")
            steps = [one_step] if isinstance(one_step, str) and one_step else []
        if not isinstance(steps, (list, tuple)) or len(steps) > 2 or any(not isinstance(value, str) or not value for value in steps):
            return False
        for step in steps:
            scoped_id = "execution:" + hashlib.sha256(f"{step}|{scoped_id}".encode("utf-8")).hexdigest()[:40]
        native_receipt = native_receipts_by_id.get(source_id)
        source_evidence = evidence_by_id[source_id]
        if (
            receipt.evidence_id != scoped_id
            or metadata.get("g2_source_scoped_evidence_id") != expected_id
            or metadata.get("g2_execution_step_id") != (steps[-1] if steps else None)
            or metadata.get("g2_execution_step_ids") != list(steps)
            or metadata.get("g2_test_snapshot") is not True
            or metadata.get("test_business_code") != _CODE
            or metadata.get("test_manifest_sha256") != manifest_sha
            or metadata.get("canonical_record_id") != row.get("id")
            or metadata.get("source_document_id") != document.get("id")
            or metadata.get("source_version_id") != document.get("source_version_id")
            or metadata.get("test_source_document_id") != document.get("id")
            or metadata.get("test_source_version_id") != document.get("source_version_id")
            or metadata.get("source_sha256") != document.get("source_sha256")
            or metadata.get("ticker") != _TICKER
            or metadata.get("ui_partition_ticker") != _TICKER
            or metadata.get("native_source_ticker") != _TICKER
            or metadata.get("reporting_scope") != _SCOPE
            or metadata.get("counterparty_scope") != "unnamed_group"
            or metadata.get("query_join_eligibility") != "not_eligible_unnamed_group"
            or metadata.get("page_number_scheme") != source_evidence.get("page_number_scheme")
            or not isinstance(native_receipt, Mapping)
            or receipt.source_type != native_receipt.get("source_type")
            or receipt.source_ref != native_receipt.get("source_ref")
            or receipt.claim_scope != row.get("id")
        ):
            return False
        raw_meta = native_receipt.get("metadata")
        if not isinstance(raw_meta, Mapping) or any(metadata.get(key) != value for key, value in raw_meta.items()):
            return False
        if set(metadata) - set(raw_meta) - _CN04_RECEIPT_ADAPTER_KEYS:
            return False
        reverse[receipt.evidence_id] = source_id
        receipt_by_source[source_id] = receipt
    row_ids = {str(value) for value in row.get("evidence_ids", ())}
    if set(receipt_by_source) != row_ids or set(reverse.values()) != row_ids:
        return False
    native_view = {
        key: _reverse_cn04_evidence_refs(value, reverse, key=key)
        for key, value in claim.items()
        if key in native_keys
    }
    if native_view != dict(native_claim):
        return False
    if len(primary) != 1 or len(receipts) != len(row_ids):
        return False
    if claim.get("evidence_ids") is None or set(str(value) for value in claim.get("evidence_ids", ())) != {
        receipt.evidence_id for receipt in receipts
    }:
        return False
    return True


def adapt_cn04_native_answer(
    projection: CN04Projection,
    native_answer: Mapping[str, Any],
    native_output_contract_raw: bytes,
) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    """Add only UI adapter bindings to an exact, accepted Native answer."""
    if not bind_cn04_native_answer(projection, native_answer, native_output_contract_raw):
        return None
    claims = native_answer.get("claims")
    raw_receipts = native_answer.get("evidence")
    if not isinstance(claims, list) or len(claims) != 1 or not isinstance(claims[0], Mapping):
        return None
    if not isinstance(raw_receipts, list):
        return None
    proof_result = cn04_binding_proof(projection, native_answer, native_output_contract_raw)
    if proof_result is None:
        return None
    proof, proof_sha = proof_result
    proof_json = json.dumps(proof, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    record_id = str(projection.row.get("id") or "")
    manifest_sha = projection.manifest_sha256
    remap: dict[str, str] = {}
    receipts: list[dict[str, Any]] = []
    for raw in raw_receipts:
        if not isinstance(raw, Mapping) or not isinstance(raw.get("evidence_id"), str):
            return None
        source_id = raw["evidence_id"]
        if source_id in remap:
            return None
        scoped_id = "g2-balance-" + hashlib.sha256(f"{record_id}\0{source_id}".encode("utf-8")).hexdigest()
        remap[source_id] = scoped_id
        metadata = copy.deepcopy(dict(raw.get("metadata") or {}))
        metadata.update({
            "source_evidence_id": source_id,
            "canonical_record_id": record_id,
            "test_business_code": _CODE,
            "g2_test_snapshot": True,
            "test_manifest_sha256": manifest_sha,
            "test_source_document_id": projection.document.get("id"),
            "test_source_version_id": projection.document.get("source_version_id"),
            "source_sha256": projection.document.get("source_sha256"),
            "ticker": _TICKER,
            "ui_partition_ticker": _TICKER,
            "native_source_ticker": _TICKER,
            "reporting_scope": _SCOPE,
            "counterparty_scope": "unnamed_group",
            "query_join_eligibility": "not_eligible_unnamed_group",
            "g2_source_scoped_evidence_id": scoped_id,
            "g2_cn04_binding_sha256": proof_sha,
        })
        if metadata.get("citation_role") == "primary_source_row":
            metadata["worker_verified_cn04_balance_json"] = proof_json
        receipts.append({
            "evidence_id": scoped_id,
            "source_type": raw.get("source_type"),
            "source_ref": raw.get("source_ref"),
            "claim_scope": record_id,
            "metadata": metadata,
        })
    if set(remap) != set(str(value) for value in projection.row.get("evidence_ids", ())):
        return None
    claim = copy.deepcopy(dict(claims[0]))
    source_ids = claim.get("evidence_ids")
    amounts = claim.get("amounts")
    if (
        not isinstance(source_ids, list)
        or set(str(value) for value in source_ids) != set(remap)
        or not isinstance(amounts, list)
        or len(amounts) != 1
        or not isinstance(amounts[0], dict)
    ):
        return None
    amount_ids = amounts[0].get("evidence_ids")
    if not isinstance(amount_ids, list) or any(str(value) not in remap for value in amount_ids):
        return None
    claim["evidence_ids"] = [remap[str(value)] for value in source_ids]
    claim["amounts"][0]["evidence_ids"] = [remap[str(value)] for value in amount_ids]
    amount = projection.row["amounts"][0]
    claim.update({
        "g2_test_snapshot": True,
        "test_business_code": _CODE,
        "test_manifest_sha256": manifest_sha,
        "g2_cn04_binding_sha256": proof_sha,
        "ticker": _TICKER,
        "ui_partition_ticker": _TICKER,
        "native_source_ticker": _TICKER,
        "source_sha256": projection.document.get("source_sha256"),
        "concept_id": "g2_cn04_unnamed_group_balance",
        "claim_scope": record_id,
        "scope": _SCOPE,
        "currency": amount.get("currency"),
        "label": "Source-reported contract-deposit balance",
        "unit": amount.get("unit"),
        "value": amount.get("value"),
    })
    return claim, receipts
