"""Fail-closed Chat access to the specifically approved G2 balance snapshots.

This adapter does not parse or persist source data. It selects one already
staged, hash-anchored snapshot by the user's ticker, named counterparty, scope,
balance family, maturity bucket, and source-observed day, then asks the pinned
B35 worker to re-admit and answer that exact query.
"""

from __future__ import annotations

import base64
from datetime import date
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import urlparse

from django.conf import settings

from ai_chat.application.routing import EntityResolver
from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, Obligation
from ai_chat.infrastructure.g2_test_snapshot_repository import (
    _CORPUS_ID,
    _explicit_day,
    _is_current_request,
    _snapshot_database_alias,
)
from ai_chat.infrastructure.g2_ui_manifest_registry import (
    approved_manifest_rule, approved_scope_rule, approved_chat_unit_rule, approved_chat_unit_rules,
)
from ai_chat.infrastructure.g2_ui_new_unit_selection import canonical_from_snapshot, select_exact_snapshot_candidate
from ai_knowledge.models import KnowledgeDocumentVersion


_SUPPORTED_TICKER_CODE = {"VHM": {"TC01"}, "VSH": {"CN01", "CN03"}, "HPG": {"TC10"}, "MSN": {"TC01", "CN05", "CN04"}}
_CODE_BALANCE_TYPE = {"TC01": "loan_receivable", "CN01": "trade_receivable", "CN03": "advance_paid"}
_NEW_CHAT_CODES = {"CN03", "TC10"}
_MSN_ANNUAL_CODES = {"TC01", "CN05"}
_MSN_CASE_CODE = {
    "msn38_01": "TC01", "msn38_02": "TC01", "msn38_03": "TC01", "msn38_04": "TC01",
    "msn38_05": "CN05", "msn38_06": "CN05",
}
_TC02_STORAGE_PARTITION_TICKER = "TC02"
_SOURCE_DAY = "2025-12-31"


def _msn_annual_total_intent(text: str, ticker: str) -> str | None:
    """Return the exact reviewed MSN Note 38 row family for a bounded annual total.

    The storage partition's 2025-12-31 key is not used here as a date claim.
    This selector requires the user's explicit consolidated 2025 report context,
    MSN as the report partition, and the named Techcombank group used by the
    approved templates. The report/canonical bindings establish the reporting
    entity; a free-standing subsidiary phrase does not.
    """
    if str(ticker or "").upper() != "MSN":
        return None
    folded = _fold(text)
    named_techcombank_group = (
        "techcombank va cac cong ty con" in folded
        or "techcombank and its subsidiaries" in folded
    )
    named_msn_consolidated_report = any(phrase in folded for phrase in (
        "bao cao hop nhat msn", "bctc hop nhat msn", "consolidated msn report",
        "msn consolidated report",
    ))
    if not (
        named_msn_consolidated_report
        and re.search(r"\bnam\s+2025\b|\byear\s+2025\b", folded)
        and re.search(r"\bmsn\b", folded)
        and named_techcombank_group
        and any(term in folded for term in ("bao nhieu", "how much"))
    ):
        return None
    scope_exclusions = (
        "rieng", "phap nhan", "loai tru", "khong bao gom", "excluding", "exclude",
        "standalone", "so sanh", "compare", "comparison", "xep hang", "rank", "ranking",
        "ty le", "ratio", "percent", "percentage", "bao nhieu %", "bao nhieu phan tram",
        "legal entity only", "rieng le",
    )
    has_scope_exclusion = "%" in folded or any(
        re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", folded)
        for term in scope_exclusions
    )
    if (
        set(re.findall(r"(?<!\d)20\d{2}(?!\d)", folded)) != {"2025"}
        or re.search(r"(?<!\d)(?:\d{1,2}[./-]\d{1,2}[./-]20\d{2}|20\d{2}-\d{2}-\d{2})(?!\d)", folded)
        or re.search(
            r"\bbao nhieu\b.{0,90}\bva\b.{0,70}\b(?:chi phi|thu nhap|nhan vay|tra no|cho vay|thu hoi|so sanh|liet ke|danh sach)\b",
            folded,
        )
        or has_scope_exclusion
        or any(term in folded for term in (
            "current", "currently", "hien tai", "hien nay", "bay gio", "moi nhat", "latest",
            "known as of", "published as of", "cong bo den", "duoc biet den", "tinh den",
            "quy ", "quarter", "ytd", "luy ke", "nam tai chinh hien tai",
            "usd", "us dollar", "euro", "tien mat", "cash", "da thanh toan",
            "da thu tien", "da nhan tien", "cash paid", "cash received",
            "liệt kê", "liet ke", "danh sach", "how many", "bao nhieu cong ty",
            "tong cong cac dong", "sum of", "toan bo", "complete set",
            "công ty con và công ty liên kết", "cong ty con va cong ty lien ket",
        ))
        or re.search(r"(?:^|\W)\$|\b(?:usd|dollars?|eur)\b", folded)
    ):
        return None

    is_expense = "chi phi lai vay" in folded and "trai phieu" in folded
    is_income = "thu nhap lai cho vay" in folded
    is_collected = "thu hoi" in folded and ("khoan" in folded or "loan" in folded)
    is_repaid = "tra no vay" in folded or "loans repaid" in folded
    is_received = "nhan vay" in folded or "loans received" in folded
    is_provided = (
        bool(re.search(r"\bcho techcombank\b.{0,100}\bvay\b", folded))
        or "loans provided" in folded
    ) and not (is_collected or is_repaid or is_received)
    signals = [is_expense, is_income, is_collected, is_repaid, is_received, is_provided]
    if sum(bool(value) for value in signals) != 1:
        return None
    if is_expense:
        return "msn38_05"
    if is_income:
        return "msn38_06"
    if is_collected:
        return "msn38_04"
    if is_repaid:
        return "msn38_02"
    if is_received:
        return "msn38_01"
    return "msn38_03" if is_provided else None


def _fold(value: object) -> str:
    text = str(value or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    return " ".join(
        "".join(
            char for char in unicodedata.normalize("NFD", text)
            if unicodedata.category(char) != "Mn"
        ).split()
    )


def _words(value: object) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", _fold(value)))


def _balance_code(text: str, ticker: str) -> str | None:
    folded = _fold(text)
    ticker = str(ticker or "").upper()
    if ticker == "VHM" and any(term in folded for term in (
        "cho vay", "khoan cho vay", "loan receivable", "related party lending",
    )):
        return "TC01"
    if ticker == "VSH" and any(term in folded for term in (
        "phai thu thuong mai", "trade receivable", "commercial receivable",
    )):
        return "CN01"
    if ticker == "VSH" and any(term in folded for term in ("ung truoc", "advance paid", "advance to supplier")):
        return "CN03"
    if ticker == "MSN":
        try:
            from ai_chat.infrastructure.cn04_chat_adapter import load_packaged_trusted_cn04_manifest_set

            trusted = load_packaged_trusted_cn04_manifest_set()
        except (ImportError, OSError, ValueError):
            trusted = None
        if trusted and any(
            _fold(item["manifest"]["queries"][0].get("text")) == folded
            for item in trusted
        ):
            return "CN04"
    return None


def _transaction_code(text: str, ticker: str) -> str | None:
    folded = _fold(text)
    if (
        ticker.upper() == "HPG"
        and any(term in folded for term in ("chuyen", "transfer", "granted"))
        and any(term in folded for term in ("tai tro", "grant", "funding"))
        and not any(term in folded for term in ("khoan vay", "loan"))
    ):
        return "TC10"
    return None


def _request_code(text: str, ticker: str) -> str | None:
    return _balance_code(text, ticker) or _transaction_code(text, ticker)


def _request_scope(text: str) -> str | None:
    folded = _fold(text)
    separate = any(term in folded for term in ("bctc rieng", "bao cao rieng", "separate financial"))
    consolidated = any(term in folded for term in ("bctc hop nhat", "bao cao hop nhat", "consolidated"))
    if separate == consolidated:
        return None
    return "separate" if separate else "consolidated"


def _maturity_bucket(text: str) -> str | None:
    folded = _fold(text)
    short = any(term in folded for term in ("ngan han", "short term", "short-term"))
    long = any(term in folded for term in ("dai han", "long term", "long-term"))
    if short == long:
        return None
    return "current" if short else "non_current"


def _has_unsupported_balance_request(text: str, obligation: Obligation) -> bool:
    folded = _fold(text)
    requirements = obligation.requirements
    return bool(
        _is_current_request(text)
        or any(term in folded for term in (
            "known as of", "published as of", "cong bo den", "duoc biet den",
            "tinh den", "moi nhat", "latest", "so sanh", "compare", "bao nhieu ben",
            "principal", "du no goc", "tien da thu", "da thu tien", "cash received",
            "payment received", "da thanh toan", "cash paid",
            "repayment terms", "dieu kien hoan tra", "khoan hoan tra",
            "phai tra", "khoan phai tra", "vay tu", "nhan vay", "borrowed from",
            "do la my", "us dollar", "us dollars",
            "dau ky", "so dau ky", "beginning balance", "opening balance",
        ))
        or re.search(r"(?:^|\W)(?:usd|dollars?)(?:$|\W)|\$", folded) is not None
        or (requirements is not None and bool(requirements.knowledge_as_of))
        or obligation.fetch_all
        or obligation.operation not in {"lookup", "coordinate"}
    )


def _unique_tickers(obligation: Obligation, ticker: str | None = None) -> tuple[str, ...]:
    candidates: set[str] = set()
    for value in obligation.entities:
        token = str(value or "").strip().upper()
        if re.fullmatch(r"[A-Z][A-Z0-9]{1,5}", token):
            candidates.add(token)
    if ticker:
        token = str(ticker).strip().upper()
        if re.fullmatch(r"[A-Z][A-Z0-9]{1,5}", token):
            candidates.add(token)
    candidates.update(
        str(value).upper()
        for value in EntityResolver(lambda: set(_SUPPORTED_TICKER_CODE), preserve_uncovered=True)
        .resolve_tickers(obligation.query_text)
        if value
    )
    return tuple(sorted(candidates))


def _snapshot_collection(version) -> list[dict[str, Any]]:
    metadata = version.source_metadata if isinstance(version.source_metadata, dict) else {}
    raw = metadata.get("g2_ui_snapshots_by_manifest")
    snapshots = list(raw.values()) if isinstance(raw, dict) else []
    legacy = metadata.get("g2_ui_snapshot")
    if isinstance(legacy, dict):
        snapshots.append(legacy)
    output = []
    seen: set[str] = set()
    for item in snapshots:
        if not isinstance(item, dict) or item.get("schema") != "g2-ui-chat-snapshot/v1":
            continue
        source = item.get("manifest_source") if isinstance(item.get("manifest_source"), dict) else {}
        digest = str(source.get("sha256") or "").lower()
        if digest and digest not in seen:
            seen.add(digest)
            output.append(item)
    return output


def _snapshot_is_staged(version, snapshot: dict[str, Any]) -> bool:
    return bool(
        version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
        and not version.is_active
        and version.mechanical_acceptance == "pending"
        and version.retrieval_acceptance == "pending"
        and version.answer_acceptance == "pending"
        and snapshot.get("lifecycle") == "staged"
        and snapshot.get("is_active") is False
        and snapshot.get("synthetic_only") is False
        and snapshot.get("factual_authority_verified") is False
        and snapshot.get("source_authority_status") == "NOT_VERIFIED"
    )


def _selected_canonical_balance(snapshot: dict[str, Any], query: dict[str, Any]) -> dict[str, Any] | None:
    """Read the manifest-selected balance to enforce tenor and scope locally."""

    manifest = snapshot.get("manifest") if isinstance(snapshot.get("manifest"), dict) else {}
    selected_ids = tuple(dict.fromkeys(
        str(value) for value in manifest.get("selected_record_ids", ()) if value
    ))
    if not selected_ids and manifest.get("selected_record_id"):
        selected_ids = (str(manifest["selected_record_id"]),)
    selected_id = selected_ids[0] if len(selected_ids) == 1 else ""
    envelope = snapshot.get("canonical") if isinstance(snapshot.get("canonical"), dict) else {}
    encoded = envelope.get("base64")
    if not selected_id or not isinstance(encoded, str):
        return None
    try:
        raw = base64.b64decode(encoded, validate=True)
        canonical = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if (
        hashlib.sha256(raw).hexdigest() != str(envelope.get("sha256") or "").lower()
        or hashlib.sha256(raw).hexdigest()
        != str(((manifest.get("artifacts") or {}).get("canonical") or {}).get("sha256") or "").lower()
        or not isinstance(canonical, dict)
    ):
        return None
    documents = canonical.get("documents")
    if not isinstance(documents, list) or len(documents) != 1:
        return None
    document = documents[0]
    if (
        not isinstance(document, dict)
        or document.get("id") != query.get("document_id")
        or document.get("ticker") != manifest.get("native_ticker", manifest.get("ticker"))
        or document.get("publication_status") != "report_only"
        or document.get("is_active") is not False
        or document.get("reporting_scope") != manifest.get("reporting_scope")
    ):
        return None
    rows = canonical.get("balances")
    if not isinstance(rows, list):
        return None
    matches = [row for row in rows if isinstance(row, dict) and row.get("id") == selected_id]
    if len(matches) != 1:
        return None
    row = matches[0]
    if (
        row.get("record_type") != "balance"
        or row.get("balance_type") != query.get("balance_type")
        or row.get("as_of") != query.get("as_of")
        or row.get("reporting_scope") != manifest.get("reporting_scope")
        or row.get("counterparty_scope") != "named_entity"
    ):
        return None
    entities = canonical.get("entities")
    if not isinstance(entities, list):
        return None

    def source_entity(entity_id: object) -> dict[str, Any] | None:
        matches = [
            item for item in entities
            if isinstance(item, dict)
            and item.get("id") == entity_id
            and item.get("record_type") == "entity"
            and item.get("publication_status") == "report_only"
            and item.get("reporting_scope") == row.get("reporting_scope")
            and document.get("id") in (item.get("source_document_ids") or ())
        ]
        if len(matches) != 1:
            return None
        return matches[0]

    counterparty = source_entity(row.get("counterparty_id"))
    reporting_entity = source_entity(row.get("reporting_entity_id"))
    if counterparty is None or reporting_entity is None:
        return None

    # Return a private, in-memory source projection alongside the selected
    # canonical row. It is never persisted into the snapshot bytes. The
    # adapter compares the Native result against these pinned bytes before
    # exposing the claim to application validation.
    return {
        **row,
        "_source_document_id": document.get("id"),
        "_source_counterparty": {
            "id": counterparty.get("id"),
            "name": counterparty.get("display_name") or counterparty.get("name_raw"),
            "kind": counterparty.get("entity_kind"),
        },
        "_source_reporting_entity": {
            "id": reporting_entity.get("id"),
            "name": reporting_entity.get("display_name") or reporting_entity.get("name_raw"),
            "kind": reporting_entity.get("entity_kind"),
        },
    }


def _selected_canonical_msn_annual_row(
    snapshot: dict[str, Any], query: dict[str, Any], rule: dict[str, Any],
) -> dict[str, Any] | None:
    """Project only the exact manifest-selected MSN annual transaction row."""
    manifest = snapshot.get("manifest") if isinstance(snapshot.get("manifest"), dict) else {}
    source = snapshot.get("manifest_source") if isinstance(snapshot.get("manifest_source"), dict) else {}
    if (
        not rule.get("g2_annual_total")
        or rule.get("unit_key") != snapshot.get("unit_key")
        or source.get("filename") != rule.get("filename")
        or str(source.get("sha256") or "").lower() != str(rule.get("sha256") or "").lower()
        or str(snapshot.get("manifest_sha256") or "").lower() != str(rule.get("sha256") or "").lower()
        or manifest.get("ticker") != "MSN"
        or manifest.get("native_ticker") != "MSN"
        or manifest.get("report_type") != rule.get("report_type")
        or manifest.get("version_tag") != rule.get("version_tag")
        or manifest.get("consolidated") is not True
        or manifest.get("reporting_scope") != "consolidated"
        or manifest.get("source_time_basis") != "source_reported_annual_total"
        or manifest.get("selected_record_ids") != list(rule.get("selected_record_ids") or ())
        or manifest.get("source_known_as_of") is not None
        or manifest.get("official_known_as_of") is not None
        or manifest.get("publication_at") is not None
        or manifest.get("source_authority_status") != "NOT_VERIFIED"
        or manifest.get("factual_authority_verified") is not False
        or manifest.get("human_direct_fact_approval") is not False
        or manifest.get("source_only") is not True
        or manifest.get("lifecycle") != "staged"
        or manifest.get("is_active") is not False
        or snapshot.get("canonical", {}).get("sha256") != rule.get("canonical_sha256")
    ):
        return None
    templates = snapshot.get("query_templates")
    manifest_queries = manifest.get("queries")
    if (
        not isinstance(templates, list) or len(templates) != 1
        or not isinstance(templates[0], dict)
        or not isinstance(manifest_queries, list) or len(manifest_queries) != 1
        or templates[0] != manifest_queries[0] or templates[0] != query
    ):
        return None
    case_name = str(rule.get("case_name") or "")
    business_code = _MSN_CASE_CODE.get(case_name)
    selected_ids = tuple(str(value) for value in rule.get("selected_record_ids", ()) if value)
    if (
        not business_code or query.get("business_code") != business_code
        or query.get("record_type") != "transaction"
        or query.get("ticker") != "MSN"
        or query.get("transaction_type") not in {"loan_disbursement", "loan_repayment", "interest_or_fee"}
        or query.get("period") != "2025"
        or query.get("period_start") != "2025-01-01"
        or query.get("period_end") != "2025-12-31"
        or query.get("aggregation_level") != "period_total"
        or query.get("fetch_all") is not False
        or query.get("observed_as_of") not in (None, "")
        or query.get("as_of") not in (None, "")
        or query.get("reporting_scope") not in ("consolidated", None)
        or len(selected_ids) != 1
    ):
        return None
    canonical = canonical_from_snapshot(snapshot)
    if canonical is None:
        return None
    documents = canonical.get("documents")
    rows = canonical.get("transactions")
    if not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], dict):
        return None
    document = documents[0]
    if (
        document.get("id") != query.get("document_id")
        or document.get("ticker") != "MSN"
        or document.get("source_sha256") != rule.get("source_sha256")
        or document.get("source_version_id") != query.get("source_version_id")
        or document.get("reporting_scope") != "consolidated"
        or document.get("period_end") != "2025-12-31"
        or document.get("publication_status") != "report_only"
    ):
        return None
    if not isinstance(rows, list):
        return None
    found = [row for row in rows if isinstance(row, dict) and row.get("id") in selected_ids]
    if len(found) != 1:
        return None
    row = found[0]
    amounts = row.get("amounts")
    temporal = row.get("temporal")
    if (
        row.get("record_type") != "transaction"
        or row.get("publication_status") != "report_only"
        or row.get("transaction_type") != query.get("transaction_type")
        or row.get("aggregation_level") != "period_total"
        or row.get("direction_status") != query.get("direction_status")
        or row.get("reporting_scope") != "consolidated"
        or row.get("transaction_status") != query.get("transaction_status")
        or not isinstance(amounts, list) or len(amounts) != 1 or not isinstance(amounts[0], dict)
        or not isinstance(temporal, dict)
        or temporal.get("reporting_period_start") != "2025-01-01"
        or temporal.get("reporting_period_end") != "2025-12-31"
        or any(temporal.get(field) is not None for field in ("observed_as_of", "known_at", "publication_at", "valid_from", "valid_to"))
    ):
        return None
    amount = amounts[0]
    if (
        str(amount.get("value")) != str(query.get("amount_value"))
        or amount.get("raw_value") != query.get("raw_amount_value")
        or amount.get("currency") != query.get("currency")
        or amount.get("unit") != query.get("unit")
        or str(amount.get("unit_multiplier")) != str(query.get("unit_multiplier"))
        or amount.get("period") != "2025"
        or amount.get("period_source") != "source_reported_annual_column"
    ):
        return None
    entities = canonical.get("entities")
    evidence_rows = canonical.get("evidences")
    if not isinstance(entities, list) or not isinstance(evidence_rows, list):
        return None
    entity_ids = {str(item.get("id")) for item in entities if isinstance(item, dict)}
    reporter_id = str(query.get("reporting_entity_id") or "")
    counterparty_id = str(query.get("counterparty_entity_id") or "")
    row_participants = row.get("participants")
    if (
        not reporter_id or not counterparty_id or reporter_id not in entity_ids or counterparty_id not in entity_ids
        or not isinstance(row_participants, list)
        or not any(item.get("entity_id") == reporter_id for item in row_participants if isinstance(item, dict))
        or not any(item.get("entity_id") == counterparty_id for item in row_participants if isinstance(item, dict))
    ):
        return None
    evidence_by_id = {
        str(item.get("id")): item for item in evidence_rows
        if isinstance(item, dict) and item.get("id")
    }
    record_evidence = row.get("evidence_ids")
    if (
        not isinstance(record_evidence, list) or not record_evidence
        or any(
            str(evidence_id) not in evidence_by_id
            or evidence_by_id[str(evidence_id)].get("source_document_id") != document.get("id")
            or evidence_by_id[str(evidence_id)].get("source_version_id") not in (None, document.get("source_version_id"))
            for evidence_id in record_evidence
        )
    ):
        return None
    entity_by_id = {str(item.get("id")): item for item in entities if isinstance(item, dict) and item.get("id")}
    reporter = entity_by_id[reporter_id]
    counterparty = entity_by_id[counterparty_id]
    for entity in (reporter, counterparty):
        if (
            entity.get("publication_status") != "report_only"
            or document.get("id") not in (entity.get("source_document_ids") or ())
        ):
            return None
    reporter_name = str(reporter.get("display_name") or reporter.get("name_raw") or "").strip()
    counterparty_name = str(counterparty.get("display_name") or counterparty.get("name_raw") or "").strip()
    if reporter_name != query.get("subject_name") or counterparty_name != query.get("object_name"):
        return None
    return {
        **row,
        "_source_document": {
            "id": document.get("id"), "ticker": document.get("ticker"),
            "source_sha256": document.get("source_sha256"),
            "source_version_id": document.get("source_version_id"),
            "source_file": document.get("source_file"),
            "page_number_scheme": document.get("page_number_scheme"),
        },
        "_source_reporting_entity": {
            "id": reporter_id, "name": reporter_name, "kind": reporter.get("entity_kind"),
        },
        "_source_counterparty": {
            "id": counterparty_id, "name": counterparty_name, "kind": counterparty.get("entity_kind"),
        },
        "_source_amount": dict(amount),
        "_source_evidence_by_id": evidence_by_id,
    }


def _verified_msn_annual_projection(
    canonical_row: dict[str, Any] | None, worker_claim: dict[str, Any],
    worker_evidence: object, *, business_code: str, source_unit_label: str,
) -> dict[str, Any] | None:
    """Verify Native's one annual row against the pinned canonical transaction."""
    if not isinstance(canonical_row, dict):
        return None
    amount = canonical_row.get("_source_amount")
    worker_amounts = worker_claim.get("amounts")
    if not isinstance(amount, dict) or not isinstance(worker_amounts, list) or len(worker_amounts) != 1 or not isinstance(worker_amounts[0], dict):
        return None
    if (
        source_unit_label != "VND Million"
        or amount.get("currency") != "VND"
        or amount.get("unit") != "VND Million"
        or str(amount.get("unit_multiplier")) != "1000000"
        or amount.get("value_semantics") != "source_unit"
        or not amount.get("raw_value")
    ):
        return None
    if worker_amounts[0] != amount:
        return None
    for field in (
        "canonical_record_id", "record_type", "transaction_type", "aggregation_level", "direction_status",
        "transaction_status", "description_raw", "reporting_entity_id", "reporting_scope",
        "reporting_period_start", "reporting_period_end", "participants", "evidence_ids", "temporal",
    ):
        source_field = "id" if field == "canonical_record_id" else field
        expected = canonical_row.get(source_field)
        if field in {"reporting_period_start", "reporting_period_end"}:
            expected = (canonical_row.get("temporal") or {}).get(field)
        actual = worker_claim.get(field)
        if field == "participants":
            expected = [
                {key: item.get(key) for key in ("entity_id", "role", "role_evidence_ids")}
                for item in (expected or ()) if isinstance(item, dict)
            ]
            actual = [
                {key: item.get(key) for key in ("entity_id", "role", "role_evidence_ids")}
                for item in (actual or ()) if isinstance(item, dict)
            ]
        if field == "canonical_record_id":
            expected = canonical_row.get("id")
        if actual != expected:
            return None
    if worker_claim.get("concept_id") not in (None, ""):
        return None
    if worker_claim.get("as_of") not in (None, "") or worker_claim.get("observed_as_of") not in (None, ""):
        return None
    if worker_claim.get("source_observed_as_of") not in (None, ""):
        return None
    if any(worker_claim.get(field) is not None for field in (
        "source_known_as_of", "source_publication_at", "valid_from", "valid_to",
    )):
        return None
    if (
        worker_claim.get("source_authority_status") != "NOT_VERIFIED"
        or worker_claim.get("factual_authority_verified") is not False
        or worker_claim.get("complete_source_coverage") is not False
        or worker_claim.get("coverage_status") != "partial"
        or worker_claim.get("source_time_basis") != (
            "source_reported_annual_total" if business_code == "TC01" else "accounting_recognition_period_total"
        )
    ):
        return None
    expected_ids = {str(value) for value in canonical_row.get("evidence_ids", ()) if value}
    evidence = worker_evidence if isinstance(worker_evidence, list) else []
    evidence_by_id = {str(item.get("evidence_id")): item for item in evidence if isinstance(item, dict) and item.get("evidence_id")}
    if set(evidence_by_id) != expected_ids:
        return None
    if any(
        (evidence_by_id[evidence_id].get("metadata") or {}).get("source_document_id") != canonical_row["_source_document"]["id"]
        or (evidence_by_id[evidence_id].get("metadata") or {}).get("source_version_id") != canonical_row["_source_document"]["source_version_id"]
        for evidence_id in expected_ids
    ):
        return None
    return {
        "record_id": canonical_row.get("id"),
        "business_code": business_code,
        "transaction_type": canonical_row.get("transaction_type"),
        "direction_status": canonical_row.get("direction_status"),
        "description_raw": canonical_row.get("description_raw"),
        "participants": canonical_row.get("participants"),
        "temporal": canonical_row.get("temporal"),
        "reporting_period_start": "2025-01-01",
        "reporting_period_end": "2025-12-31",
        "reporting_scope": "consolidated",
        "reporter": dict(canonical_row["_source_reporting_entity"]),
        "counterparty": dict(canonical_row["_source_counterparty"]),
        "amount": dict(amount),
        "source_unit_label": source_unit_label,
        "evidence_ids": sorted(expected_ids),
        "source_time_basis": (
            "source_reported_annual_total" if business_code == "TC01"
            else "accounting_recognition_period_total"
        ),
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "complete_source_coverage": False,
        "coverage_status": "partial",
        "source_observed_as_of": None,
        "source_known_as_of": None,
        "source_publication_at": None,
        "valid_from": None,
        "valid_to": None,
    }


def _verified_balance_projection(
    canonical_row: dict[str, Any] | None,
    worker_claim: dict[str, Any],
) -> dict[str, Any] | None:
    """Bind the worker's serialized claim to the selected canonical row."""

    if not isinstance(canonical_row, dict):
        return None
    canonical_amounts = canonical_row.get("amounts")
    worker_amounts = worker_claim.get("amounts")
    if (
        not isinstance(canonical_amounts, list) or len(canonical_amounts) != 1
        or not isinstance(canonical_amounts[0], dict)
        or not isinstance(worker_amounts, list) or len(worker_amounts) != 1
        or not isinstance(worker_amounts[0], dict)
    ):
        return None
    source_amount = canonical_amounts[0]
    worker_amount = worker_amounts[0]
    amount_fields = (
        "aggregation_role", "column_label_raw", "column_path", "currency", "measure_type",
        "measurement_basis", "measurement_group_id", "numeric_normalization",
        "numeric_normalization_basis", "period", "period_raw", "period_source",
        "raw_status", "raw_value", "scale_status", "sign_status", "source_line",
        "unit", "unit_multiplier", "value", "value_semantics", "value_status",
    )
    for field in amount_fields:
        if field in source_amount and worker_amount.get(field) != source_amount.get(field):
            return None
    source_amount_evidence = source_amount.get("evidence_ids")
    worker_amount_evidence = worker_amount.get("evidence_ids")
    source_record_evidence = canonical_row.get("evidence_ids")
    if (
        not isinstance(source_amount_evidence, list)
        or not isinstance(worker_amount_evidence, list)
        or not isinstance(source_record_evidence, list)
        or not worker_amount_evidence
        or not set(str(value) for value in worker_amount_evidence).issubset(
            set(str(value) for value in source_record_evidence)
        )
    ):
        return None

    counterparty = canonical_row.get("_source_counterparty")
    reporting_entity = canonical_row.get("_source_reporting_entity")
    temporal = canonical_row.get("temporal")
    if not isinstance(counterparty, dict) or not isinstance(reporting_entity, dict) or not isinstance(temporal, dict):
        return None
    record_fields = {
        "canonical_record_id": canonical_row.get("id"),
        "record_type": canonical_row.get("record_type"),
        "balance_type": canonical_row.get("balance_type"),
        "reporting_scope": canonical_row.get("reporting_scope"),
        "direction_status": canonical_row.get("direction_status"),
        "measurement_basis": canonical_row.get("measurement_basis"),
        "counterparty_id": counterparty.get("id"),
        "counterparty_name": counterparty.get("name"),
        "counterparty_kind": counterparty.get("kind"),
        "reporting_entity_id": reporting_entity.get("id"),
        "reporting_entity_name": reporting_entity.get("name"),
        "reporting_entity_kind": reporting_entity.get("kind"),
        "source_document_id": canonical_row.get("_source_document_id"),
        "source_time": temporal,
        "qualifiers": canonical_row.get("qualifiers"),
    }
    if (
        worker_claim.get("canonical_record_id") != record_fields["canonical_record_id"]
        or worker_claim.get("record_type") != record_fields["record_type"]
        or worker_claim.get("balance_type") != record_fields["balance_type"]
        or worker_claim.get("reporting_scope") != record_fields["reporting_scope"]
        or worker_claim.get("direction_status") != record_fields["direction_status"]
        or worker_claim.get("measurement_basis") != record_fields["measurement_basis"]
        or worker_claim.get("counterparty_id") != record_fields["counterparty_id"]
        or worker_claim.get("counterparty_name") != record_fields["counterparty_name"]
        or worker_claim.get("reporting_entity_id") != record_fields["reporting_entity_id"]
        or worker_claim.get("reporting_entity_name") != record_fields["reporting_entity_name"]
        or worker_claim.get("reporting_entity_kind") != record_fields["reporting_entity_kind"]
        or worker_claim.get("object_id") != record_fields["counterparty_id"]
        or worker_claim.get("object_name") != record_fields["counterparty_name"]
        or worker_claim.get("object_kind") != record_fields["counterparty_kind"]
        or worker_claim.get("subject_id") != record_fields["reporting_entity_id"]
        or worker_claim.get("subject_name") != record_fields["reporting_entity_name"]
        or worker_claim.get("subject_kind") != record_fields["reporting_entity_kind"]
        or worker_claim.get("temporal") != temporal
        or worker_claim.get("qualifiers") != record_fields["qualifiers"]
        or worker_claim.get("source_observed_as_of") != temporal.get("observed_as_of")
    ):
        return None
    source_record_ids = canonical_row.get("source_record_ids")
    worker_chunk_ids = worker_claim.get("source_chunk_ids")
    if (
        not isinstance(source_record_ids, list)
        or not isinstance(worker_chunk_ids, (list, tuple))
        or not worker_chunk_ids
        or not set(str(value) for value in worker_chunk_ids).issubset(set(str(value) for value in source_record_ids))
    ):
        return None
    return {
        "record": record_fields,
        "amount": {field: source_amount.get(field) for field in (*amount_fields, "evidence_ids")},
        "source_amount_evidence_ids": [str(value) for value in source_amount_evidence],
        "worker_amount_evidence_ids": [str(value) for value in worker_amount_evidence],
        "source_record_evidence_ids": [str(value) for value in source_record_evidence],
        "source_record_ids": [str(value) for value in source_record_ids],
        "source_chunk_ids": [str(value) for value in worker_chunk_ids],
    }


def _party_match(text: str, party: str) -> bool:
    query_words = _words(text)
    party_words = _words(party)
    return bool(party_words and f" {party_words} " in f" {query_words} ")


def _explicit_counterparty_owned_inverse(text: str, ticker: str, party: str) -> bool:
    """Reject an explicit counterparty-owned balance request for issuer assets.

    In these selected-record lookups, the admitted rows describe balances from
    the reporting issuer's perspective. A query phrased as a balance "of
    <counterparty> against <issuer>" asks for the reverse perspective, even if
    its ticker, party, date, and tenor otherwise match an admitted row.
    """
    query_words = _words(text)
    party_words = _words(party)
    ticker_words = _words(ticker)
    if not query_words or not party_words or not ticker_words:
        return False
    pattern = rf"\bcua\s+{re.escape(party_words)}\b.{{0,120}}?\bdoi\s+voi\s+{re.escape(ticker_words)}\b"
    return re.search(pattern, query_words) is not None


def _choose_template(
    snapshots: list[dict[str, Any]], *, ticker: str, code: str, text: str,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if code in {"CN01", "CN03"}:
        try:
            rules = tuple(
                rule for rule in approved_chat_unit_rules(ticker=ticker, business_code=code)
                if rule.get("g2_ftel20_conditional_related_party_balance") is True
            )
            if rules:
                candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
                for snapshot in snapshots:
                    source = snapshot.get("manifest_source") if isinstance(snapshot.get("manifest_source"), dict) else {}
                    for rule in rules:
                        if (
                            str(source.get("filename") or "") == str(rule.get("filename") or "")
                            and str(source.get("sha256") or "").lower() == str(rule.get("sha256") or "").lower()
                        ):
                            candidates.append((rule, snapshot))
                return select_exact_snapshot_candidate(
                    candidates,
                    business_code=code,
                    ui_partition=ticker,
                    text=text,
                    operation="lookup",
                    fetch_all=False,
                    requested_tickers=(ticker,),
                )
        except (ImportError, TypeError, ValueError):
            return None
    if ticker == "MSN" and code in _MSN_ANNUAL_CODES:
        case_name = _msn_annual_total_intent(text, ticker)
        if case_name:
            rules = tuple(
                rule for rule in approved_chat_unit_rules(ticker="MSN", business_code=code)
                if rule.get("unit_key") == case_name and rule.get("g2_annual_total") is True
            )
            candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for snapshot in snapshots:
                source = snapshot.get("manifest_source") if isinstance(snapshot.get("manifest_source"), dict) else {}
                for rule in rules:
                    if (
                        source.get("filename") == rule.get("filename")
                        and str(source.get("sha256") or "").lower() == str(rule.get("sha256") or "").lower()
                    ):
                        candidates.append((rule, snapshot))
            if len(candidates) != 1:
                return None
            rule, snapshot = candidates[0]
            templates = snapshot.get("query_templates")
            manifest = snapshot.get("manifest") if isinstance(snapshot.get("manifest"), dict) else {}
            if (
                len(templates or ()) != 1
                or templates != manifest.get("queries")
                or _selected_canonical_msn_annual_row(snapshot, templates[0], rule) is None
            ):
                return None
            return rule, snapshot
    if code in _NEW_CHAT_CODES:
        rules = approved_chat_unit_rules(ticker=ticker, business_code=code)
        candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for snapshot in snapshots:
            source = snapshot.get("manifest_source") if isinstance(snapshot.get("manifest_source"), dict) else {}
            source_filename = str(source.get("filename") or "")
            source_sha = str(source.get("sha256") or "").lower()
            for rule in rules:
                if source_filename == rule.get("filename") and source_sha == str(rule.get("sha256") or "").lower():
                    candidates.append((rule, snapshot))
        return select_exact_snapshot_candidate(
            candidates,
            business_code=code,
            ui_partition=ticker,
            text=text,
            operation="lookup",
            fetch_all=False,
            requested_tickers=(ticker,),
        )

    requested_day = _explicit_day(text)
    requested_scope = _request_scope(text)
    requested_maturity = _maturity_bucket(text)
    if requested_day != _SOURCE_DAY or requested_scope is None or requested_maturity is None:
        return None
    matches: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for snapshot in snapshots:
        manifest = snapshot.get("manifest") if isinstance(snapshot.get("manifest"), dict) else {}
        if (
            manifest.get("ticker") != ticker
            or code not in tuple(manifest.get("business_codes") or ())
            or manifest.get("reporting_scope") != requested_scope
        ):
            continue
        source = snapshot.get("manifest_source") if isinstance(snapshot.get("manifest_source"), dict) else {}
        filename = str(source.get("filename") or "")
        rule = approved_manifest_rule(filename=filename, sha256=str(source.get("sha256") or ""))
        if rule is None or rule.get("unit_key") != snapshot.get("unit_key"):
            continue
        for query in snapshot.get("query_templates", []):
            if not isinstance(query, dict) or query.get("business_code") != code:
                continue
            if (
                query.get("ticker") != ticker
                or query.get("as_of") != requested_day
                or query.get("record_type") != "balance"
                or query.get("balance_type") != _CODE_BALANCE_TYPE[code]
                or query.get("operation") != "lookup"
                or query.get("fetch_all") is not False
                or not _party_match(text, str(query.get("counterparty_name") or ""))
            ):
                continue
            if _explicit_counterparty_owned_inverse(
                text, ticker, str(query.get("counterparty_name") or "")
            ):
                continue
            selected_row = _selected_canonical_balance(snapshot, query)
            if selected_row is None or selected_row.get("maturity_bucket") != requested_maturity:
                continue
            if query.get("maturity_bucket") and query.get("maturity_bucket") != requested_maturity:
                continue
            matches.append((snapshot, query))
    return matches[0] if len(matches) == 1 else None


def _unavailable(reason: str, text: str) -> Answer:
    return Answer(
        state="insufficient",
        capability_id="document_explanation",
        text=text,
        degradation=reason,
        routing_metadata={
            "g2_test_snapshot": True,
            "coverage_status": "unknown",
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "complete_source_coverage": False,
            "native_database_used": False,
        },
    )


class G2TestSnapshotFinancialDocumentRepository:
    """Read reviewed G2 financial snapshots before delegating to the ordinary R2 repo."""

    def __init__(self, fallback):
        self.fallback = fallback
        self.corpus_id = getattr(fallback, "corpus_id", _CORPUS_ID)

    @staticmethod
    def _tc02_requested(obligation: Obligation) -> bool:
        requirements = obligation.requirements
        return bool(
            requirements
            and (
                requirements.qualitative_concept == "g2_tc02_bank_branch_deposit_point"
                or "g2_tc02_bank_branch_deposit_point" in requirements.required_concepts
            )
        )

    @staticmethod
    def _tc02_exact_packet(obligation: Obligation, ticker: str | None = None):
        from ai_chat.infrastructure.tc02_bank_branch_chat_adapter import validate_normalized_obligation
        from ai_chat.infrastructure.tc02_sqlite_stage_contract import verify_exact_tc02_staged_envelope

        try:
            validated = validate_normalized_obligation(
                obligation,
                text=str(obligation.query_text or ""),
                ticker=ticker,
            )
            if validated is None:
                return None
            rule, packet = validated
            if not verify_exact_tc02_staged_envelope(
                rule=rule,
                packet=packet,
                using=_snapshot_database_alias(),
            ):
                return None
            return rule, packet
        except (OSError, TypeError, ValueError):
            return None

    @staticmethod
    def _answer_tc02(text: str, *, ticker: str | None, auth: AuthorizationContext, obligation: Obligation) -> Answer:
        from ai_chat.infrastructure.tc02_bank_branch_chat_adapter import (
            build_answer_from_packet,
        )

        if auth.tenant_key != "public" or ticker not in (None, "") or text != obligation.query_text:
            return _unavailable(
                "g2_tc02_request_scope_unsupported",
                "Chỉ hỗ trợ đúng câu hỏi điểm số dư chi nhánh ngân hàng từ nguồn đã ghim.",
            )
        validated = G2TestSnapshotFinancialDocumentRepository._tc02_exact_packet(
            obligation,
            ticker=ticker,
        )
        if validated is None:
            return _unavailable(
                "g2_tc02_request_scope_unsupported",
                "Yêu cầu không khớp phạm vi nguồn TC02 đã ghim; không có số liệu được trả.",
            )
        rule, packet = validated
        try:
            return build_answer_from_packet(
                rule=rule,
                packet=packet,
                obligation_id=obligation.obligation_id,
            )
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            return _unavailable(
                "g2_tc02_native_packet_invalid",
                "Bản trả lời TC02 không khớp dữ liệu, dẫn chứng và phạm vi nguồn đã ghim.",
            )

    @staticmethod
    def _tc03_requested(obligation: Obligation) -> bool:
        requirements = obligation.requirements
        return bool(
            requirements
            and (
                requirements.qualitative_concept == "g2_tc03_named_debt_holding_point"
                or "g2_tc03_named_debt_holding_point" in requirements.required_concepts
            )
        )

    @staticmethod
    def _vsh8_requested(obligation: Obligation) -> bool:
        requirements = obligation.requirements
        return bool(
            requirements
            and (
                requirements.qualitative_concept == "g2_tc01_vsh8_selected_eight_bank_loan_balances"
                or "g2_tc01_vsh8_selected_eight_bank_loan_balances" in requirements.required_concepts
            )
        )

    @staticmethod
    def _vsh8_profile_for_obligation(obligation: Obligation, ticker: str | None = None):
        if ticker not in (None, ""):
            return None
        try:
            from ai_chat.infrastructure import vsh8_current_chat_contract as contract

            profile = contract.load_registered_profile()
            if contract.validate_obligation(
                obligation, text=str(obligation.query_text or ""), ticker=ticker,
            ) is None:
                return None
            from ai_chat.infrastructure.vsh8_sqlite_stage_contract import verify_exact_vsh8_staged_envelope

            if not verify_exact_vsh8_staged_envelope(
                rule=profile[1]["registry_rule"],
                profile=profile,
                using=_snapshot_database_alias(),
            ):
                return None
            return profile
        except (ImportError, OSError, TypeError, ValueError, KeyError):
            return None

    def _answer_vsh8(
        self, text: str, *, ticker: str | None, auth: AuthorizationContext, obligation: Obligation,
    ) -> Answer:
        if auth.tenant_key != "public" or ticker not in (None, "") or text != obligation.query_text:
            return _unavailable(
                "g2_vsh8_request_scope_unsupported",
                "Chỉ hỗ trợ câu hỏi nguyên văn về tám số dư cuối kỳ được chọn trong nguồn đã ghim.",
            )
        profile = self._vsh8_profile_for_obligation(obligation, ticker)
        if profile is None:
            return _unavailable(
                "g2_vsh8_snapshot_unavailable",
                "Chưa tìm thấy đúng bản nguồn VSH8 đang chờ duyệt trong kho dữ liệu.",
            )
        rule = profile[1]["registry_rule"]
        manifest = profile[0]
        query = manifest["queries"][0]
        alias = _snapshot_database_alias()
        storage = manifest["storage_partition"]
        try:
            from ai_chat.infrastructure.vsh8_sqlite_stage_contract import verify_exact_vsh8_staged_envelope

            if not verify_exact_vsh8_staged_envelope(rule=rule, profile=profile, using=alias):
                raise ValueError("vsh8_staged_envelope_changed")
            versions = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
                document__tenant_key=storage["tenant_key"],
                document__corpus_id=storage["corpus_id"],
                document__ticker=storage["storage_partition_ticker"],
                document__period_end=date.fromisoformat(str(storage["period_end_value"])),
                document__report_type=storage["report_type"],
                document__consolidated=storage["consolidated"],
                version_id=storage["version_id"],
                lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                mechanical_acceptance="pending",
                retrieval_acceptance="pending",
                answer_acceptance="pending",
                is_active=False,
                published_at__isnull=True,
            ))
            choices = [
                (version, snapshot)
                for version in versions
                for snapshot in _snapshot_collection(version)
                if snapshot == version.source_metadata.get("g2_ui_snapshot")
            ]
            if len(choices) != 1:
                raise ValueError("vsh8_staged_snapshot_ambiguous_or_missing")
            _version, snapshot = choices[0]
            request_payload = {
                "snapshot": snapshot,
                "business_code": "TC01",
                "observed_as_of": query["as_of"],
                "query_text": query["query_text"],
                "requested_tickers": [],
                "operation": "lookup",
                "fetch_all": False,
                "knowledge_as_of": None,
                "period_from": None,
                "period_to": None,
                "requested_date": None,
                "requested_scope": "consolidated",
                "ticker": None,
                "counterparty_name": None,
                "concept_id": None,
            }
            worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
            with tempfile.TemporaryDirectory(prefix="g2-vsh8-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
            if completed.returncode != 0 or output.get("status") != "PASS" or output.get("vsh8_native_answer_verified") is not True:
                return _unavailable(
                    "g2_vsh8_worker_refused",
                    "Bộ truy vấn nguồn không xác nhận được đầy đủ bản VSH8 đã ghim.",
                )
            native_packet = output.get("vsh8_native_packet")
            from ai_chat.infrastructure.vsh8_current_chat_contract import (
                build_answer_from_native_packet,
                validate_native_packet,
            )

            answer = validate_native_packet(native_packet, profile=profile)

            return build_answer_from_native_packet(
                native_packet=answer,
                profile=profile,
                obligation_id=obligation.obligation_id,
            )
        except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError, subprocess.TimeoutExpired):
            return _unavailable(
                "g2_vsh8_worker_unavailable",
                "Không thể xác minh snapshot VSH8 qua bộ truy vấn nguồn đã ghim.",
            )

    @staticmethod
    def _tc07_requested(obligation: Obligation) -> bool:
        req=obligation.requirements
        return bool(req and (req.qualitative_concept=="g2_tc07_mml_named_best_efforts_underwriter" or "g2_tc07_mml_named_best_efforts_underwriter" in req.required_concepts))

    @staticmethod
    def _tc07_profile_for_obligation(obligation: Obligation, ticker: str | None = None):
        if ticker not in (None, ""):
            return None
        try:
            from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import (
                _load_registered_profile, validate_normalized_obligation,
            )
            rule,profile=_load_registered_profile()
            if validate_normalized_obligation(obligation,text=str(obligation.query_text or ""),ticker=ticker) is None:
                return None
            from ai_chat.infrastructure.tc07_sqlite_stage_contract import verify_exact_tc07_staged_envelope
            if not verify_exact_tc07_staged_envelope(rule=rule,profile=profile,using=_snapshot_database_alias()):
                return None
            return rule,profile
        except (ImportError,OSError,TypeError,ValueError):
            return None

    def _answer_tc07(self,text: str,*,ticker: str|None,auth: AuthorizationContext,obligation: Obligation)->Answer:
        if auth.tenant_key!="public" or ticker not in (None,"") or text!=obligation.query_text:
            return _unavailable("g2_tc07_request_scope_unsupported","Chỉ hỗ trợ câu hỏi nguyên văn đã ghim về một vai trò bảo lãnh phát hành trong thông báo này.")
        validated=self._tc07_profile_for_obligation(obligation,ticker)
        if validated is None:
            return _unavailable("g2_tc07_request_scope_unsupported","Yêu cầu hoặc phong bì TC07 đang chờ không khớp phạm vi nguồn đã ghim.")
        rule,profile=validated; manifest=profile["manifest"]; query=manifest["approved_native_query"]
        worker_query_text=query.get("query_text")
        if (not isinstance(worker_query_text,str) or not worker_query_text
            or query.get("text")!=worker_query_text
            or query!=manifest.get("queries",[None])[0]):
            return _unavailable("g2_tc07_query_template_invalid","Mẫu truy vấn TC07 đã ghim không hợp lệ.")
        from django.conf import settings
        try:
            path=Path(str(rule["manifest_path"])); raw=path.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=str(rule["sha256"]).lower(): raise ValueError("manifest_pin_mismatch")
            product=json.loads(raw.decode("utf-8")); storage=rule["storage_partition"]
            rows=list(KnowledgeDocumentVersion.objects.using(_snapshot_database_alias()).select_related("document").filter(
                document__tenant_key="public",document__corpus_id=str(storage["corpus_id"]),
                document__ticker=str(storage["storage_partition_ticker"]),
                document__period_end=date.fromisoformat(str(storage["period_end_value"])),
                document__report_type=str(storage["report_type"]),document__consolidated=bool(storage["consolidated"]),
                lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,is_active=False,
                mechanical_acceptance="pending",retrieval_acceptance="pending",answer_acceptance="pending"))
            choices=[(version,snapshot) for version in rows for snapshot in _snapshot_collection(version)
                     if self._tc07_snapshot_matches(version,snapshot,rule=rule,profile=profile,product=product,manifest_raw=raw)]
        except (AttributeError,KeyError,OSError,TypeError,ValueError,json.JSONDecodeError):
            choices=[]
        if len(choices)!=1:
            reason="g2_tc07_snapshot_unavailable" if not choices else "g2_tc07_snapshot_ambiguous"
            return _unavailable(reason,"Chưa tìm thấy đúng một phong bì TC07 đang chờ duyệt khớp đầy đủ các ghim.")
        _version,snapshot=choices[0]
        # The original caller has already passed the pinned NFKC/casefold/
        # whitespace contract in _tc07_profile_for_obligation.  Send the
        # immutable canonical Native template onward; never derive a query
        # from the caller's spelling or spacing.
        request_payload={"snapshot":snapshot,"business_code":"TC07","query_text":worker_query_text,"requested_tickers":[],
            "operation":"lookup","fetch_all":False,"observed_as_of":None,"knowledge_as_of":None,
            "period_from":None,"period_to":None,"requested_date":None,"requested_scope":None,"ticker":None,"source_role_filter":""}
        worker_path=Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        try:
            with tempfile.TemporaryDirectory(prefix="g2-tc07-request-") as temp_name:
                request_path=Path(temp_name)/"request.json"
                request_path.write_text(json.dumps(request_payload,ensure_ascii=False,allow_nan=False),encoding="utf-8")
                completed=subprocess.run([sys.executable,"-X","utf8","-B",str(worker_path),str(request_path)],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=float(getattr(settings,"AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC",45)),check=False,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            output=json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError,subprocess.TimeoutExpired,json.JSONDecodeError,IndexError):
            return _unavailable("g2_tc07_worker_unavailable","Không thể xác minh thông báo TC07 qua bộ truy vấn nguồn đã ghim.")
        admission=output.get("admission") if isinstance(output.get("admission"),dict) else {}
        if (completed.returncode!=0 or output.get("status")!="PASS" or output.get("business_code")!="TC07"
            or output.get("tc07_native_answer_verified") is not True or output.get("canonical_sha256")!=rule.get("canonical_sha256")
            or admission.get("status")!="ADMITTED" or output.get("native_database_used") not in (False,None)):
            return _unavailable("g2_tc07_review_refused","Vai trò TC07 chưa vượt qua kiểm tra review/Native; không có dữ liệu được trả.")
        try:
            from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import build_answer_from_worker
            return build_answer_from_worker(rule=rule,profile=(rule,profile),native_packet=output.get("tc07_native_packet"),obligation_id=obligation.obligation_id)
        except Exception:
            return _unavailable("g2_tc07_native_projection_invalid","Câu trả lời TC07 không khớp đầy đủ các dẫn chứng và phạm vi nguồn đã ghim.")

    @staticmethod
    def _tc07_snapshot_matches(version,snapshot,*,rule,profile,product,manifest_raw)->bool:
        try:
            from ai_chat.infrastructure.tc07_sqlite_stage_contract import build_tc07_import_payload,expected_tc07_metadata
            path=Path(str(rule.get("manifest_path") or ""))
            payload=build_tc07_import_payload(path,manifest_raw=manifest_raw,manifest=product,rule=rule)
            doc=payload["document"]; storage=payload["storage_partition"]; metadata=expected_tc07_metadata(payload)
            uri=str(doc.get("source_uri") or ""); source_file=Path(urlparse(uri).path).name
            return bool(snapshot==payload["snapshot"] and profile.get("manifest_sha256")==payload["profile_sha256"]
                and version.version_id==storage["version_id"] and version.source_sha256==doc["source_sha256"]
                and version.content_sha256==hashlib.sha256(payload["canonical_raw"]).hexdigest()
                and version.source_uri==uri and version.source_file==source_file and version.page_count==0
                and version.source_metadata==metadata and version.lifecycle==KnowledgeDocumentVersion.Lifecycle.STAGED
                and version.mechanical_acceptance==version.retrieval_acceptance==version.answer_acceptance=="pending"
                and version.is_active is False and version.published_at is None)
        except (AttributeError,KeyError,OSError,TypeError,ValueError):return False

    @staticmethod
    def _sh09_requested(obligation: Obligation) -> bool:
        requirements = obligation.requirements
        return bool(
            requirements
            and (
                requirements.qualitative_concept == "g2_sh09_hcs_named_completed_acquisition"
                or "g2_sh09_hcs_named_completed_acquisition" in requirements.required_concepts
            )
        )

    @staticmethod
    def _sh09_profile_for_obligation(obligation: Obligation, ticker: str | None = None):
        if ticker not in (None, ""):
            return None
        try:
            from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import (
                load_profile,
                validate_normalized_obligation,
            )

            rule, profile = load_profile()
            if validate_normalized_obligation(obligation) is None:
                return None
            from ai_chat.infrastructure.sh09_sqlite_stage_contract import verify_exact_sh09_staged_envelope

            if not verify_exact_sh09_staged_envelope(
                rule=rule, profile=profile, using=_snapshot_database_alias(),
            ):
                return None
            return rule, profile
        except (ImportError, OSError, TypeError, ValueError):
            return None

    def _answer_sh09(
        self, text: str, *, ticker: str | None, auth: AuthorizationContext, obligation: Obligation,
    ) -> Answer:
        from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import (
            validate_original_request,
            validate_normalized_obligation,
        )

        if auth.tenant_key != "public" or ticker not in (None, ""):
            return _unavailable(
                "g2_sh09_request_scope_unsupported",
                "Chỉ hỗ trợ câu hỏi nguyên văn về thương vụ hoàn tất trong thông cáo SH09 đã ghim.",
            )
        try:
            validate_original_request({"text": str(text), "ticker": ticker}, prior_context={})
        except Exception:
            return _unavailable(
                "g2_sh09_request_scope_unsupported",
                "Yêu cầu không khớp câu hỏi SH09 đã duyệt; không có dữ liệu được trả.",
            )
        if validate_normalized_obligation(obligation) is None:
            return _unavailable(
                "g2_sh09_request_scope_unsupported",
                "Yêu cầu không khớp phạm vi sự kiện SH09 đã duyệt; không có dữ liệu được trả.",
            )
        validated = self._sh09_profile_for_obligation(obligation, ticker)
        if validated is None:
            return _unavailable(
                "g2_sh09_request_scope_unsupported",
                "Yêu cầu không khớp phạm vi nguồn SH09 đã ghim; không có dữ liệu được trả.",
            )
        rule, profile = validated
        query = profile["manifest"]["native_projection"]["approved_query"]
        query_text = query.get("query_text")
        if not isinstance(query_text, str) or not query_text or query.get("text") != query_text:
            return _unavailable("g2_sh09_query_template_invalid", "Truy vấn SH09 đã ghim không hợp lệ.")
        alias = _snapshot_database_alias()
        try:
            manifest_path = Path(str(rule["manifest_path"]))
            manifest_raw = manifest_path.read_bytes()
            if hashlib.sha256(manifest_raw).hexdigest() != str(rule["sha256"]).lower():
                raise ValueError("sh09_manifest_pin_mismatch")
            storage = rule["storage_partition"]
            rows = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
                document__tenant_key="public",
                document__corpus_id=str(storage["corpus_id"]),
                document__ticker=str(storage["storage_partition_ticker"]),
                document__period_end=date.fromisoformat(str(storage["period_end_value"])),
                document__report_type=str(storage["report_type"]),
                document__consolidated=bool(storage["consolidated"]),
                lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                is_active=False,
                mechanical_acceptance="pending",
                retrieval_acceptance="pending",
                answer_acceptance="pending",
            ))
            choices = [
                (version, snapshot)
                for version in rows
                for snapshot in _snapshot_collection(version)
                if self._sh09_snapshot_matches(version, snapshot, rule=rule, profile=profile)
            ]
        except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
            choices = []
        if len(choices) != 1:
            reason = "g2_sh09_snapshot_unavailable" if not choices else "g2_sh09_snapshot_ambiguous"
            return _unavailable(reason, "Chưa tìm thấy đúng một snapshot SH09 đang chờ duyệt, khớp đầy đủ các ghim nguồn.")
        _version, snapshot = choices[0]
        request_payload = {
            "snapshot": snapshot,
            "business_code": "SH09",
            "query_text": str(text),
            "requested_tickers": [],
            "operation": "lookup",
            "fetch_all": False,
            "observed_as_of": None,
            "knowledge_as_of": None,
            "period_from": None,
            "period_to": None,
            "requested_date": None,
            "requested_scope": None,
            "ticker": None,
            "source_role_filter": "",
        }
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        try:
            with tempfile.TemporaryDirectory(prefix="g2-sh09-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _unavailable("g2_sh09_worker_unavailable", "Không thể xác minh thông cáo SH09 qua truy vấn nguồn đã ghim.")
        admission = output.get("admission") if isinstance(output.get("admission"), dict) else {}
        if (
            completed.returncode != 0 or output.get("status") != "PASS"
            or output.get("business_code") != "SH09"
            or output.get("sh09_native_answer_verified") is not True
            or output.get("canonical_sha256") != rule.get("canonical_sha256")
            or admission.get("status") != "ADMITTED"
        ):
            return _unavailable("g2_sh09_review_refused", "Sự kiện SH09 chưa vượt qua kiểm tra review/native; không có dữ liệu được trả.")
        try:
            from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import build_answer_from_worker

            return build_answer_from_worker(
                native_packet=output.get("sh09_native_packet"),
                obligation_id=obligation.obligation_id,
                raw_request={"text": str(text)},
            )
        except Exception:
            return _unavailable("g2_sh09_native_projection_invalid", "Câu trả lời SH09 không khớp đầy đủ với nguồn và các trích dẫn đã ghim.")

    @staticmethod
    def _sh09_snapshot_matches(version, snapshot: dict[str, Any], *, rule: dict[str, Any], profile: dict[str, Any]) -> bool:
        try:
            from ai_chat.infrastructure.sh09_sqlite_stage_contract import (
                build_sh09_import_payload,
                expected_sh09_metadata,
            )

            path = Path(str(rule.get("manifest_path") or ""))
            raw = path.read_bytes()
            manifest = json.loads(raw.decode("utf-8"))
            payload = build_sh09_import_payload(path, manifest_raw=raw, manifest=manifest, rule=rule)
            doc = payload["document"]
            storage = payload["storage_partition"]
            meta = expected_sh09_metadata(payload)
            return bool(
                snapshot == payload["snapshot"]
                and profile.get("manifest_sha256") == payload["profile_sha256"]
                and version.version_id == storage["version_id"]
                and version.source_sha256 == doc["source_sha256"]
                and version.content_sha256 == hashlib.sha256(payload["canonical_raw"]).hexdigest()
                and version.source_uri == doc["source_uri"]
                and version.source_metadata == meta
                and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
                and version.mechanical_acceptance == version.retrieval_acceptance == version.answer_acceptance == "pending"
                and version.is_active is False and version.published_at is None
            )
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            return False

    @staticmethod
    def _tc08_requested(obligation: Obligation) -> bool:
        requirements = obligation.requirements
        return bool(
            requirements
            and (
                requirements.qualitative_concept == "g2_tc08_distribution_agency_chat"
                or "g2_tc08_distribution_agency_chat" in requirements.required_concepts
            )
        )

    @staticmethod
    def _tc08_profile_for_obligation(obligation: Obligation, ticker: str | None = None):
        if ticker not in (None, ""):
            return None
        try:
            from ai_chat.infrastructure.tc08_distribution_agency_chat_adapter import (
                _load_registered_profile,
                validate_normalized_obligation,
            )

            rule, profile = _load_registered_profile()
            if validate_normalized_obligation(
                obligation, text=str(obligation.query_text or ""), ticker=ticker,
            ) is None:
                return None
            from ai_chat.infrastructure.tc08_sqlite_stage_contract import verify_exact_tc08_staged_envelope

            if not verify_exact_tc08_staged_envelope(
                rule=rule, profile=profile, using=_snapshot_database_alias(),
            ):
                return None
            return rule, profile
        except (ImportError, OSError, TypeError, ValueError):
            return None

    def _answer_tc08(
        self, text: str, *, ticker: str | None, auth: AuthorizationContext, obligation: Obligation,
    ) -> Answer:
        if auth.tenant_key != "public" or ticker not in (None, "") or text != obligation.query_text:
            return _unavailable(
                "g2_tc08_request_scope_unsupported",
                "Chỉ hỗ trợ câu hỏi nguyên văn về vai trò đại lý phân phối trong tài liệu TC08 đã ghim.",
            )
        validated = self._tc08_profile_for_obligation(obligation, ticker)
        if validated is None:
            return _unavailable(
                "g2_tc08_request_scope_unsupported",
                "Yêu cầu không khớp phạm vi nguồn TC08 đã ghim; không có dữ liệu được trả.",
            )
        rule, profile = validated
        query = profile["manifest"]["approved_native_query"]
        worker_query_text = query.get("query_text")
        if not isinstance(worker_query_text, str) or not worker_query_text or query.get("text") != worker_query_text:
            return _unavailable("g2_tc08_query_template_invalid", "Truy vấn TC08 đã ghim không hợp lệ.")
        alias = _snapshot_database_alias()
        try:
            manifest_path = Path(str(rule["manifest_path"]))
            manifest_raw = manifest_path.read_bytes()
            if hashlib.sha256(manifest_raw).hexdigest() != str(rule["sha256"]).lower():
                raise ValueError("tc08_manifest_pin_mismatch")
            rows = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
                document__tenant_key="public",
                document__corpus_id=str(rule["storage_partition"]["corpus_id"]),
                document__ticker=str(rule["storage_partition"]["storage_partition_ticker"]),
                document__period_end=date.fromisoformat(str(rule["storage_partition"]["period_end_value"])),
                document__report_type=str(rule["storage_partition"]["report_type"]),
                document__consolidated=bool(rule["storage_partition"]["consolidated"]),
                lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                is_active=False,
                mechanical_acceptance="pending",
                retrieval_acceptance="pending",
                answer_acceptance="pending",
            ))
            choices = [
                (version, snapshot)
                for version in rows
                for snapshot in _snapshot_collection(version)
                if self._tc08_snapshot_matches(version, snapshot, rule=rule, profile=profile)
            ]
        except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
            choices = []
        if len(choices) != 1:
            reason = "g2_tc08_snapshot_unavailable" if not choices else "g2_tc08_snapshot_ambiguous"
            return _unavailable(reason, "Chưa tìm thấy đúng một snapshot TC08 đang chờ duyệt, khớp đầy đủ các ghim nguồn.")
        _version, snapshot = choices[0]
        request_payload = {
            "snapshot": snapshot,
            "business_code": "TC08",
            "query_text": str(text),
            "requested_tickers": [],
            "operation": "lookup",
            "fetch_all": False,
            "observed_as_of": None,
            "knowledge_as_of": None,
            "period_from": None,
            "period_to": None,
            "requested_date": None,
            "requested_scope": None,
            "ticker": None,
            "source_role_filter": "",
        }
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        try:
            with tempfile.TemporaryDirectory(prefix="g2-tc08-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _unavailable("g2_tc08_worker_unavailable", "Không thể xác minh tài liệu TC08 qua truy vấn nguồn đã ghim.")
        admission = output.get("admission") if isinstance(output.get("admission"), dict) else {}
        if (
            completed.returncode != 0 or output.get("status") != "PASS"
            or output.get("business_code") != "TC08"
            or output.get("tc08_native_answer_verified") is not True
            or output.get("canonical_sha256") != rule.get("canonical_sha256")
            or admission.get("status") != "ADMITTED"
        ):
            return _unavailable("g2_tc08_review_refused", "Vai trò TC08 chưa vượt qua kiểm tra review/native; không có dữ liệu được trả.")
        try:
            from ai_chat.infrastructure.tc08_distribution_agency_chat_adapter import build_answer_from_worker

            return build_answer_from_worker(
                rule=rule, profile=profile, native_packet=output.get("tc08_native_packet"),
                obligation_id=obligation.obligation_id,
            )
        except Exception:
            return _unavailable("g2_tc08_native_projection_invalid", "Câu trả lời TC08 không khớp đầy đủ các bằng chứng và phạm vi nguồn đã ghim.")

    @staticmethod
    def _tc08_snapshot_matches(version, snapshot: dict[str, Any], *, rule: dict[str, Any], profile: dict[str, Any]) -> bool:
        try:
            from ai_chat.infrastructure.tc08_sqlite_stage_contract import (
                build_tc08_import_payload,
                expected_tc08_metadata,
            )

            path = Path(str(rule.get("manifest_path") or ""))
            raw = path.read_bytes()
            manifest = json.loads(raw.decode("utf-8"))
            payload = build_tc08_import_payload(path, manifest_raw=raw, manifest=manifest, rule=rule)
            doc = payload["document"]
            storage = payload["storage_partition"]
            meta = expected_tc08_metadata(payload)
            canonical_sha = hashlib.sha256(payload["canonical_raw"]).hexdigest()
            return bool(
                snapshot == payload["snapshot"]
                and profile.get("manifest_sha256") == payload["profile_sha256"]
                and version.version_id == storage["version_id"]
                and version.source_sha256 == doc["source_sha256"]
                and version.content_sha256 == canonical_sha
                and version.source_uri == doc["source_uri"]
                and version.source_metadata == meta
                and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
                and version.mechanical_acceptance == version.retrieval_acceptance == version.answer_acceptance == "pending"
                and version.is_active is False and version.published_at is None
            )
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            return False

    @staticmethod
    def _medco_tc04_requested(obligation: Obligation) -> bool:
        requirements = obligation.requirements
        return bool(
            requirements
            and (
                requirements.qualitative_concept == "g2_medco_tc04_guarantee_chat"
                or "g2_medco_tc04_guarantee_chat" in requirements.required_concepts
            )
        )

    @staticmethod
    def _medco_tc04_profile_for_obligation(obligation: Obligation, ticker: str | None = None):
        if ticker not in (None, ""):
            return None
        try:
            from ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter import (
                _load_registered_profile,
                validate_normalized_obligation,
            )

            rule, profile = _load_registered_profile()
            if validate_normalized_obligation(obligation, text=str(obligation.query_text or ""), ticker=ticker) is None:
                return None
            from ai_chat.infrastructure.medco_tc04_sqlite_stage_contract import verify_exact_medco_tc04_staged_envelope

            if not verify_exact_medco_tc04_staged_envelope(
                rule=rule, profile=profile, using=_snapshot_database_alias(),
            ):
                return None
            return rule, profile
        except (ImportError, OSError, TypeError, ValueError):
            return None

    def _answer_medco_tc04(
        self, text: str, *, ticker: str | None, auth: AuthorizationContext, obligation: Obligation,
    ) -> Answer:
        if auth.tenant_key != "public" or ticker not in (None, "") or text != obligation.query_text:
            return _unavailable(
                "g2_medco_tc04_request_scope_unsupported",
                "Chỉ hỗ trợ câu hỏi nguyên văn về bảo lãnh trong tài liệu Medco đã ghim.",
            )
        validated = self._medco_tc04_profile_for_obligation(obligation, ticker)
        if validated is None:
            return _unavailable(
                "g2_medco_tc04_request_scope_unsupported",
                "Yêu cầu không khớp phạm vi nguồn Medco đã ghim; không có dữ liệu được trả.",
            )
        rule, profile = validated
        query = profile["manifest"]["approved_native_query"]
        if not isinstance(query.get("query_text"), str) or not query.get("query_text") or query.get("text") != query.get("query_text"):
            return _unavailable("g2_medco_tc04_query_template_invalid", "Truy vấn Medco đã ghim không hợp lệ.")
        alias = _snapshot_database_alias()
        try:
            manifest_path = Path(str(rule["manifest_path"]))
            manifest_raw = manifest_path.read_bytes()
            if hashlib.sha256(manifest_raw).hexdigest() != str(rule["sha256"]).lower():
                raise ValueError("medco_tc04_manifest_pin_mismatch")
            rows = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
                document__tenant_key="public",
                document__corpus_id=str(rule["storage_partition"]["corpus_id"]),
                document__ticker=str(rule["storage_partition"]["storage_partition_ticker"]),
                document__period_end=date.fromisoformat(str(rule["storage_partition"]["period_end_value"])),
                document__report_type=str(rule["storage_partition"]["report_type"]),
                document__consolidated=bool(rule["storage_partition"]["consolidated"]),
                lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                is_active=False,
                mechanical_acceptance="pending",
                retrieval_acceptance="pending",
                answer_acceptance="pending",
            ))
            choices = [
                (version, snapshot)
                for version in rows
                for snapshot in _snapshot_collection(version)
                if self._medco_tc04_snapshot_matches(version, snapshot, rule=rule, profile=profile)
            ]
        except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
            choices = []
        if len(choices) != 1:
            reason = "g2_medco_tc04_snapshot_unavailable" if not choices else "g2_medco_tc04_snapshot_ambiguous"
            return _unavailable(reason, "Chưa tìm thấy đúng một snapshot Medco đang chờ duyệt, khớp đầy đủ các ghim nguồn.")
        _version, snapshot = choices[0]
        request_payload = {
            "snapshot": snapshot,
            "business_code": "TC04",
            "query_text": str(text),
            "requested_tickers": [],
            "operation": "lookup",
            "fetch_all": False,
            "observed_as_of": None,
            "knowledge_as_of": None,
            "period_from": None,
            "period_to": None,
            "requested_date": None,
            "requested_scope": None,
            "ticker": None,
            "source_role_filter": "",
        }
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        try:
            with tempfile.TemporaryDirectory(prefix="g2-medco-tc04-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _unavailable("g2_medco_tc04_worker_unavailable", "Không thể xác minh tài liệu Medco qua truy vấn nguồn đã ghim.")
        admission = output.get("admission") if isinstance(output.get("admission"), dict) else {}
        if (
            completed.returncode != 0 or output.get("status") != "PASS"
            or output.get("business_code") != "TC04"
            or output.get("medco_tc04_native_answer_verified") is not True
            or output.get("canonical_sha256") != rule.get("canonical_sha256")
            or admission.get("status") != "ADMITTED"
        ):
            return _unavailable("g2_medco_tc04_review_refused", "Bảo lãnh Medco chưa vượt qua kiểm tra review/native; không có dữ liệu được trả.")
        try:
            from ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter import build_answer_from_worker

            return build_answer_from_worker(
                rule=rule, profile=profile, native_packet=output.get("medco_tc04_native_packet"),
                obligation_id=obligation.obligation_id,
            )
        except Exception:
            return _unavailable("g2_medco_tc04_native_projection_invalid", "Câu trả lời Medco không khớp đầy đủ các bằng chứng và phạm vi nguồn đã ghim.")

    @staticmethod
    def _medco_tc04_snapshot_matches(version, snapshot: dict[str, Any], *, rule: dict[str, Any], profile: dict[str, Any]) -> bool:
        try:
            from ai_chat.infrastructure.medco_tc04_sqlite_stage_contract import (
                build_medco_tc04_import_payload,
                expected_medco_tc04_metadata,
            )

            path = Path(str(rule.get("manifest_path") or ""))
            raw = path.read_bytes()
            manifest = json.loads(raw.decode("utf-8"))
            payload = build_medco_tc04_import_payload(path, manifest_raw=raw, manifest=manifest, rule=rule)
            doc = payload["document"]
            storage = payload["storage_partition"]
            meta = expected_medco_tc04_metadata(payload)
            return bool(
                snapshot == payload["snapshot"]
                and profile.get("manifest_sha256") == payload["profile_sha256"]
                and version.version_id == storage["version_id"]
                and version.source_sha256 == doc["source_sha256"]
                and version.content_sha256 == hashlib.sha256(payload["canonical_raw"]).hexdigest()
                and version.source_uri == doc["source_uri"]
                and version.source_metadata == meta
                and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
                and version.mechanical_acceptance == version.retrieval_acceptance == version.answer_acceptance == "pending"
                and version.is_active is False and version.published_at is None
            )
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            return False

    @staticmethod
    def _tc05_requested(obligation: Obligation) -> bool:
        try:
            from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import is_tc05_obligation

            return is_tc05_obligation(obligation)
        except (ImportError, TypeError, ValueError):
            return False

    @staticmethod
    def _tc05_profile_for_obligation(obligation: Obligation, ticker: str | None = None):
        if ticker not in (None, "", "MSN"):
            return None
        try:
            from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import (
                _product_manifest,
                _data_adapter,
                validate_normalized_obligation,
            )
            from ai_chat.infrastructure.tc05_sqlite_stage_contract import verify_exact_tc05_staged_envelope

            _manifest, rule = _product_manifest()
            if validate_normalized_obligation(
                obligation, text=str(obligation.query_text or ""), ticker=ticker,
            ) is None:
                return None
            profile = _data_adapter().load_verified_profile()
            if profile.get("manifest_sha256") != rule.get("chat_data_manifest_sha256"):
                return None
            if not verify_exact_tc05_staged_envelope(
                rule=rule, profile=profile, using=_snapshot_database_alias(),
            ):
                return None
            return rule, profile
        except (ImportError, OSError, TypeError, ValueError, KeyError):
            return None

    @staticmethod
    def _tc05_snapshot_matches(version, snapshot: dict[str, Any], *, rule: dict[str, Any], profile: dict[str, Any]) -> bool:
        try:
            from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import (
                PRODUCT_MANIFEST_PATH,
                PRODUCT_MANIFEST_SHA256,
            )
            from ai_chat.infrastructure.tc05_sqlite_stage_contract import (
                build_tc05_import_payload,
                expected_tc05_metadata,
            )

            raw = PRODUCT_MANIFEST_PATH.read_bytes()
            if hashlib.sha256(raw).hexdigest() != PRODUCT_MANIFEST_SHA256:
                return False
            manifest = json.loads(raw.decode("utf-8"))
            payload = build_tc05_import_payload(PRODUCT_MANIFEST_PATH, manifest_raw=raw, manifest=manifest, rule=rule)
            doc, storage = payload["document"], payload["storage_partition"]
            metadata = expected_tc05_metadata(payload)
            source_file = Path(str(doc.get("source_uri") or "").replace("\\", "/").split("/")[-1]).name
            return bool(
                snapshot == payload["snapshot"]
                and profile.get("manifest_sha256") == payload["profile_sha256"]
                and version.version_id == storage["version_id"]
                and version.source_sha256 == doc["source_sha256"]
                and version.content_sha256 == hashlib.sha256(payload["canonical_raw"]).hexdigest()
                and version.source_uri == doc["source_uri"]
                and version.source_file == source_file
                and version.source_metadata == metadata
                and version.parser_version == "tc05-sqlite-stage/1"
                and version.normalizer_version == version.chunker_version == "tc05-sqlite-stage/1"
                and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
                and version.mechanical_acceptance == version.retrieval_acceptance == version.answer_acceptance == "pending"
                and version.is_active is False and version.published_at is None
                and version.document.tenant_key == storage["tenant_key"]
                and version.document.corpus_id == storage["corpus_id"]
                and version.document.ticker == storage["storage_partition_ticker"]
                and version.document.report_type == storage["report_type"]
                and version.document.period_end == date.fromisoformat(storage["period_end_value"])
                and version.document.consolidated is storage["consolidated"]
            )
        except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
            return False

    @staticmethod
    def _hpa_tc06_requested(obligation: Obligation) -> bool:
        try:
            from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import is_hpa_obligation

            return is_hpa_obligation(obligation)
        except (ImportError, TypeError, ValueError):
            return False

    @staticmethod
    def _hpa_tc06_profile_for_obligation(obligation: Obligation, ticker: str | None = None):
        if ticker not in (None, ""):
            return None
        try:
            from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import (
                _data_helper, _product, validate_normalized_obligation,
            )
            from ai_chat.infrastructure.hpa_tc06_sqlite_stage_contract import verify_exact_hpa_tc06_staged_envelope

            manifest, rule, _authorization = _product()
            profile = _data_helper().load_profile()
            if (
                validate_normalized_obligation(
                    obligation, text=str(obligation.query_text or ""), ticker=ticker,
                ) is None
                or profile.get("manifest_sha256") != rule.get("chat_data_manifest_sha256")
                or manifest.get("source_ticker") is not None
                or manifest.get("native_ticker") is not None
                or manifest.get("native_query_ticker") != ""
                or not verify_exact_hpa_tc06_staged_envelope(
                    rule=rule, profile=profile, using=_snapshot_database_alias(),
                )
            ):
                return None
            return rule, profile
        except (ImportError, OSError, TypeError, ValueError, KeyError):
            return None

    @staticmethod
    def _hpa_tc06_snapshot_matches(version, snapshot: dict[str, Any], *, rule: dict[str, Any], profile: dict[str, Any]) -> bool:
        try:
            from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import PRODUCT_MANIFEST_PATH
            from ai_chat.infrastructure.hpa_tc06_sqlite_stage_contract import (
                build_hpa_tc06_import_payload, expected_hpa_tc06_metadata,
            )

            raw = PRODUCT_MANIFEST_PATH.read_bytes()
            manifest = json.loads(raw.decode("utf-8"))
            payload = build_hpa_tc06_import_payload(
                PRODUCT_MANIFEST_PATH, manifest_raw=raw, manifest=manifest, rule=rule,
            )
            doc, storage = payload["document"], payload["storage_partition"]
            source_file = Path(str(doc.get("source_uri") or "").replace("\\", "/").split("/")[-1]).name
            return bool(
                snapshot == payload["snapshot"]
                and profile.get("manifest_sha256") == payload["profile_sha256"]
                and version.version_id == storage["version_id"]
                and version.source_sha256 == doc["source_sha256"]
                and version.content_sha256 == hashlib.sha256(payload["canonical_raw"]).hexdigest()
                and version.source_uri == doc["source_uri"]
                and version.source_file == source_file
                and version.source_metadata == expected_hpa_tc06_metadata(payload)
                and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
                and version.mechanical_acceptance == version.retrieval_acceptance == version.answer_acceptance == "pending"
                and version.is_active is False and version.published_at is None
                and version.document.tenant_key == storage["tenant_key"]
                and version.document.corpus_id == storage["corpus_id"]
                and version.document.ticker == storage["storage_partition_ticker"]
                and version.document.report_type == storage["report_type"]
                and version.document.period_end == date.fromisoformat(storage["period_end_value"])
                and version.document.consolidated is storage["consolidated"]
            )
        except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
            return False

    def _answer_tc05(
        self, text: str, *, ticker: str | None, auth: AuthorizationContext, obligation: Obligation,
    ) -> Answer:
        from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import (
            PRODUCT_MANIFEST_PATH,
            _product_manifest,
            build_answer_from_worker,
        )
        from ai_chat.infrastructure.tc05_sqlite_stage_contract import (
            build_tc05_import_payload,
            verify_exact_tc05_staged_envelope,
        )

        if auth.tenant_key != "public" or ticker not in (None, "", "MSN") or text != obligation.query_text:
            return _unavailable(
                "g2_tc05_request_scope_unsupported",
                "Chỉ hỗ trợ câu hỏi nguyên văn về năm tổ chức được nguồn nêu vai trò thu xếp khoản vay cụ thể.",
            )
        validated = self._tc05_profile_for_obligation(obligation, ticker)
        if validated is None:
            return _unavailable("g2_tc05_snapshot_unavailable", "Không tìm thấy snapshot TC05 duy nhất khớp toàn bộ nguồn đã ghim.")
        rule, profile = validated
        manifest, _rule = _product_manifest()
        query = manifest.get("queries", [None])[0]
        if not isinstance(query, dict) or query.get("business_code") != "TC05" or query.get("ticker") != "MSN":
            return _unavailable("g2_tc05_query_template_invalid", "Truy vấn TC05 đã ghim không hợp lệ.")
        alias = _snapshot_database_alias()
        try:
            if not verify_exact_tc05_staged_envelope(rule=rule, profile=profile, using=alias):
                raise ValueError("tc05_staged_envelope_invalid")
            payload = build_tc05_import_payload(PRODUCT_MANIFEST_PATH, manifest_raw=PRODUCT_MANIFEST_PATH.read_bytes(), manifest=manifest, rule=rule)
            storage = payload["storage_partition"]
            rows = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
                document__tenant_key=storage["tenant_key"], document__corpus_id=storage["corpus_id"],
                document__ticker=storage["storage_partition_ticker"],
                document__period_end=date.fromisoformat(storage["period_end_value"]),
                document__report_type=storage["report_type"], document__consolidated=storage["consolidated"],
                version_id=storage["version_id"], lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                mechanical_acceptance="pending", retrieval_acceptance="pending", answer_acceptance="pending",
                is_active=False, published_at__isnull=True,
            ))
            matches = [
                (version, snapshot)
                for version in rows
                for snapshot in _snapshot_collection(version)
                if isinstance(snapshot, dict) and self._tc05_snapshot_matches(version, snapshot, rule=rule, profile=profile)
            ]
        except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
            matches = []
        if len(rows) != 1 or len(matches) != 1:
            return _unavailable("g2_tc05_snapshot_unavailable", "Không tìm thấy đúng một envelope TC05 đang chờ duyệt với toàn bộ metadata và bytes đã ghim.")
        _version, snapshot = matches[0]
        request_payload = {
            "snapshot": snapshot, "business_code": "TC05", "query_text": str(text),
            "requested_tickers": [], "operation": "lookup", "fetch_all": False,
            "observed_as_of": None, "knowledge_as_of": None, "period_from": None,
            "period_to": None, "requested_date": None, "requested_scope": None, "ticker": None,
        }
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        try:
            with tempfile.TemporaryDirectory(prefix="g2-tc05-arranger-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _unavailable("g2_tc05_worker_unavailable", "Không thể kiểm tra packet Native TC05 theo profile đã ghim.")
        admission = output.get("admission") if isinstance(output.get("admission"), dict) else {}
        packet = output.get("tc05_native_packet") if isinstance(output.get("tc05_native_packet"), dict) else {}
        if (
            completed.returncode != 0 or output.get("status") != "PASS"
            or output.get("business_code") != "TC05"
            or output.get("tc05_native_answer_verified") is not True
            or output.get("canonical_sha256") != manifest.get("source_projection", {}).get("canonical_raw_sha256")
            or admission.get("status") != "ADMITTED"
            or packet.get("status") != "PASS"
        ):
            return _unavailable("g2_tc05_review_refused", "Các vai trò TC05 chưa vượt qua admission và xác minh packet Native; không có kết quả được trả.")
        try:
            return build_answer_from_worker(
                native_answer=packet.get("answer"),
                text=str(manifest["caller_contract"]["approved_text"]),
                obligation_id=obligation.obligation_id,
            )
        except Exception:
            return _unavailable("g2_tc05_native_projection_invalid", "Packet TC05 không khớp đầy đủ các assertion và trích dẫn đã ghim.")

    def _answer_hpa_tc06(
        self, text: str, *, ticker: str | None, auth: AuthorizationContext, obligation: Obligation,
    ) -> Answer:
        from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import (
            PRODUCT_MANIFEST_PATH, _data_helper, _product, build_answer_from_worker,
        )
        from ai_chat.infrastructure.hpa_tc06_sqlite_stage_contract import (
            build_hpa_tc06_import_payload, verify_exact_hpa_tc06_staged_envelope,
        )

        if auth.tenant_key != "public" or ticker not in (None, ""):
            return _unavailable(
                "g2_hpa_tc06_request_scope_unsupported",
                "Chỉ hỗ trợ câu hỏi đã duyệt về vai trò được nêu trong thông báo HPA.",
            )
        try:
            manifest, rule, _authorization = _product()
            profile = _data_helper().load_profile()
            _data_helper().validate_original_caller({"text": str(text), "ticker": ticker}, profile)
            if (
                self._hpa_tc06_profile_for_obligation(obligation, ticker) is None
                or str(text) != str(obligation.query_text or "")
                or profile.get("manifest_sha256") != rule.get("chat_data_manifest_sha256")
                or manifest.get("source_ticker") is not None
                or manifest.get("native_ticker") is not None
                or manifest.get("native_query_ticker") != ""
            ):
                raise ValueError("hpa_tc06_original_scope_mismatch")
            query = manifest.get("queries", [None])[0]
            approved_query = profile["manifest"]["native_projection"]["approved_query"]
            if (
                not isinstance(query, dict) or query != approved_query
                or query.get("business_code") != "TC06"
                or query.get("record_type") != "assertion"
                or query.get("predicate") != "ADVISES_ISSUANCE"
                or query.get("ticker") != ""
                or query.get("operation") != "lookup"
                or query.get("fetch_all") is not False
                or query.get("observed_as_of") not in (None, "")
                or query.get("as_of") not in (None, "")
            ):
                raise ValueError("hpa_tc06_query_template_invalid")
            alias = _snapshot_database_alias()
            if not verify_exact_hpa_tc06_staged_envelope(rule=rule, profile=profile, using=alias):
                raise ValueError("hpa_tc06_staged_envelope_invalid")
            manifest_raw = PRODUCT_MANIFEST_PATH.read_bytes()
            if hashlib.sha256(manifest_raw).hexdigest() != rule.get("sha256"):
                raise ValueError("hpa_tc06_manifest_pin_mismatch")
            payload = build_hpa_tc06_import_payload(
                PRODUCT_MANIFEST_PATH, manifest_raw=manifest_raw, manifest=manifest, rule=rule,
            )
            storage = payload["storage_partition"]
            rows = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
                document__tenant_key=storage["tenant_key"], document__corpus_id=storage["corpus_id"],
                document__ticker=storage["storage_partition_ticker"],
                document__period_end=date.fromisoformat(storage["period_end_value"]),
                document__report_type=storage["report_type"], document__consolidated=storage["consolidated"],
                version_id=storage["version_id"], lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                mechanical_acceptance="pending", retrieval_acceptance="pending", answer_acceptance="pending",
                is_active=False, published_at__isnull=True,
            ))
            choices = [
                (version, snapshot)
                for version in rows
                for snapshot in _snapshot_collection(version)
                if isinstance(snapshot, dict) and self._hpa_tc06_snapshot_matches(
                    version, snapshot, rule=rule, profile=profile,
                )
            ]
        except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
            choices = []
        if len(rows if 'rows' in locals() else ()) != 1 or len(choices) != 1:
            return _unavailable(
                "g2_hpa_tc06_snapshot_unavailable",
                "Chưa tìm thấy đúng một snapshot HPA đang chờ duyệt khớp toàn bộ tài liệu và review đã ghim.",
            )
        _version, snapshot = choices[0]
        request_payload = {
            "snapshot": snapshot,
            "business_code": "TC06",
            "query_text": str(query["query_text"]),
            "original_caller_text": str(text),
            "requested_tickers": [],
            "operation": "lookup",
            "fetch_all": False,
            "observed_as_of": None,
            "knowledge_as_of": None,
            "period_from": None,
            "period_to": None,
            "requested_date": None,
            "requested_scope": None,
            "ticker": None,
        }
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        try:
            with tempfile.TemporaryDirectory(prefix="g2-hpa-tc06-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _unavailable("g2_hpa_tc06_worker_unavailable", "Không thể xác minh Native HPA qua tài liệu và review đã ghim.")
        admission = output.get("admission") if isinstance(output.get("admission"), dict) else {}
        if (
            completed.returncode != 0 or output.get("status") != "PASS"
            or output.get("business_code") != "TC06"
            or output.get("hpa_tc06_native_answer_verified") is not True
            or output.get("canonical_sha256") != rule.get("canonical_sha256")
            or admission.get("status") != "ADMITTED"
        ):
            return _unavailable("g2_hpa_tc06_review_refused", "Câu trả lời HPA chưa vượt qua admission và xác minh Native.")
        try:
            return build_answer_from_worker(
                worker_output=output, text=str(text), obligation_id=obligation.obligation_id,
            )
        except Exception:
            return _unavailable("g2_hpa_tc06_native_projection_invalid", "Câu trả lời HPA không khớp đầy đủ Source, Native và trích dẫn đã ghim.")

    @staticmethod
    def _tc03_profile_for_obligation(obligation: Obligation, ticker: str | None = None):
        if ticker not in (None, ""):
            return None
        try:
            from ai_chat.infrastructure.tc03_debt_holding_chat_adapter import (
                _load_registered_profile,
                validate_normalized_obligation,
            )

            rule, profile = _load_registered_profile()
            if validate_normalized_obligation(
                obligation,
                text=str(obligation.query_text or ""),
                ticker=ticker,
            ) is None:
                return None
            from ai_chat.infrastructure.tc03_sqlite_stage_contract import verify_exact_tc03_staged_envelope

            if not verify_exact_tc03_staged_envelope(
                rule=rule,
                packet=profile,
                using=_snapshot_database_alias(),
            ):
                return None
            return rule, profile
        except (ImportError, OSError, TypeError, ValueError):
            return None

    @staticmethod
    def _tc03_snapshot_matches(version, snapshot: dict[str, Any], *, rule: dict[str, Any], profile: dict[str, Any]) -> bool:
        """Check the one staged envelope against the pinned TC03 Source packet."""
        try:
            source = snapshot.get("manifest_source") if isinstance(snapshot.get("manifest_source"), dict) else {}
            manifest_sha = str(rule.get("sha256") or "").lower()
            manifest_raw = base64.b64decode(str(source.get("base64") or ""), validate=True)
            source_manifest = json.loads(manifest_raw.decode("utf-8"))
            canonical_pin = snapshot.get("canonical") if isinstance(snapshot.get("canonical"), dict) else {}
            canonical_raw = base64.b64decode(str(canonical_pin.get("base64") or ""), validate=True)
            canonical_sha = hashlib.sha256(canonical_raw).hexdigest()
            canonical = json.loads(canonical_raw.decode("utf-8"))
            expected_query = profile["manifest"]["approved_native_query"]
            projection = profile["manifest"]["source_projection"]
            storage = rule["storage_partition"]
            doc = canonical["documents"][0]
            metadata = version.source_metadata if isinstance(version.source_metadata, dict) else {}
            row = version.document
            return bool(
                source.get("filename") == rule.get("filename")
                and source.get("sha256") == manifest_sha
                and hashlib.sha256(manifest_raw).hexdigest() == manifest_sha
                and source_manifest == snapshot.get("manifest")
                and snapshot.get("manifest_sha256") == manifest_sha
                and snapshot.get("canonical_sha256") == canonical_sha
                and canonical_sha == rule.get("canonical_sha256")
                and canonical == profile["artifacts"]["native_canonical"]
                and snapshot.get("query_templates") == [expected_query]
                and source_manifest.get("queries") == [expected_query]
                and source_manifest.get("selected_record_ids") == [projection["selected_child_balance_id"]]
                and source_manifest.get("ticker") == rule.get("ticker") == "TC03"
                and source_manifest.get("native_ticker") is None
                and tuple(source_manifest.get("business_codes") or ()) == ("TC03",)
                and source_manifest.get("test_corpus_id") == rule.get("test_corpus_id") == "g2-bounded-chat-test-20261007"
                and source_manifest.get("report_type") == rule.get("report_type")
                and source_manifest.get("reporting_scope") == "unknown"
                and source_manifest.get("source_reporting_scope") == "unknown"
                and source_manifest.get("consolidated") is storage.get("consolidated")
                and source_manifest.get("storage_period_end_is_semantic") is storage.get("period_end_is_semantic")
                and source_manifest.get("storage_consolidated_is_semantic") is storage.get("consolidated_is_semantic")
                and source_manifest.get("period_end_storage_key") == storage.get("period_end_value")
                and source_manifest.get("storage_partition") == storage
                and source_manifest.get("source_authority_status") == "NOT_VERIFIED"
                and source_manifest.get("factual_authority_verified") is False
                and source_manifest.get("complete_source_coverage") is False
                and source_manifest.get("source_known_as_of") is None
                and source_manifest.get("publication_at") is None
                and source_manifest.get("valid_from") is None
                and source_manifest.get("valid_to") is None
                and source_manifest.get("observed_as_of") == projection["as_of"]
                and doc.get("id") == projection["source_document_id"]
                and doc.get("source_version_id") == projection["source_version_id"]
                and doc.get("ticker") is None
                and version.source_sha256 == doc.get("source_sha256")
                and version.content_sha256 == canonical_sha
                and row.tenant_key == storage.get("tenant_key")
                and row.corpus_id == storage.get("corpus_id") == rule.get("test_corpus_id")
                and row.ticker == storage.get("storage_partition_ticker") == rule.get("ticker")
                and row.report_type == storage.get("report_type") == rule.get("report_type")
                and row.period_end == date.fromisoformat(str(storage.get("period_end_value")))
                and row.consolidated is storage.get("consolidated")
                and metadata.get("approved_manifest_sha256") == manifest_sha
                and metadata.get("test_unit_key") == rule.get("unit_key")
                and metadata.get("source_ticker") is None
                and metadata.get("g2_native_source_ticker") is None
                and metadata.get("g2_ui_partition_ticker") == storage.get("storage_partition_ticker")
                and metadata.get("source_authority_status") == "NOT_VERIFIED"
                and metadata.get("factual_authority_verified") is False
                and metadata.get("complete_source_coverage") is False
                and metadata.get("human_direct_fact_approval") is False
                and metadata.get("g2_ui_snapshots_by_manifest") == {manifest_sha: snapshot}
                and metadata.get("g2_ui_snapshot") == snapshot
                and _snapshot_is_staged(version, snapshot)
            )
        except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
            return False

    def _answer_tc03(
        self, text: str, *, ticker: str | None, auth: AuthorizationContext, obligation: Obligation,
    ) -> Answer:
        if auth.tenant_key != "public" or ticker not in (None, "") or text != obligation.query_text:
            return _unavailable(
                "g2_tc03_request_scope_unsupported",
                "Chỉ hỗ trợ đúng câu hỏi điểm giá gốc của khoản trái phiếu được nêu trong nguồn đã ghim.",
            )
        validated = self._tc03_profile_for_obligation(obligation, ticker)
        if validated is None:
            return _unavailable(
                "g2_tc03_request_scope_unsupported",
                "Yêu cầu không khớp phạm vi điểm nguồn TC03 đã ghim; không có số liệu được trả.",
            )
        rule, profile = validated
        query = profile["manifest"]["approved_native_query"]
        worker_query_text = query.get("text")
        if (
            not isinstance(worker_query_text, str)
            or not worker_query_text
            or query.get("query_text") != worker_query_text
        ):
            return _unavailable(
                "g2_tc03_request_scope_unsupported",
                "Câu hỏi TC03 đã ghim không khớp cấu hình truy vấn; không có số liệu được trả.",
            )
        alias = _snapshot_database_alias()
        try:
            manifest_path = Path(str(rule["manifest_path"]))
            manifest_raw = manifest_path.read_bytes()
            if hashlib.sha256(manifest_raw).hexdigest() != str(rule["sha256"]).lower():
                raise ValueError("tc03_manifest_pin_mismatch")
            rows = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
                document__tenant_key="public",
                document__corpus_id=str(rule["storage_partition"]["corpus_id"]),
                document__ticker=str(rule["storage_partition"]["storage_partition_ticker"]),
                document__period_end=date.fromisoformat(str(rule["storage_partition"]["period_end_value"])),
                document__report_type=str(rule["storage_partition"]["report_type"]),
                document__consolidated=bool(rule["storage_partition"]["consolidated"]),
                lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                is_active=False,
                mechanical_acceptance="pending",
                retrieval_acceptance="pending",
                answer_acceptance="pending",
            ))
            choices = [
                (version, snapshot)
                for version in rows
                for snapshot in _snapshot_collection(version)
                if self._tc03_snapshot_matches(version, snapshot, rule=rule, profile=profile)
            ]
        except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
            choices = []
        if len(choices) != 1:
            reason = "g2_tc03_snapshot_unavailable" if not choices else "g2_tc03_snapshot_ambiguous"
            return _unavailable(reason, "Chưa tìm thấy đúng một snapshot TC03 đang chờ duyệt, khớp đầy đủ các ghim nguồn.")
        _version, snapshot = choices[0]
        request_payload = {
            "snapshot": snapshot,
            "business_code": "TC03",
            "observed_as_of": str(query["as_of"]),
            "query_text": worker_query_text,
            "requested_tickers": [],
            "operation": "lookup",
            "fetch_all": False,
            "knowledge_as_of": None,
            "period_from": None,
            "period_to": None,
            "requested_date": None,
            "requested_scope": None,
            "ticker": None,
            "source_role_filter": "",
        }
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        try:
            with tempfile.TemporaryDirectory(prefix="g2-tc03-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _unavailable("g2_tc03_worker_unavailable", "Không thể xác minh snapshot TC03 qua bộ truy vấn nguồn đã ghim.")
        admission = output.get("admission") if isinstance(output.get("admission"), dict) else {}
        if (
            completed.returncode != 0
            or output.get("status") != "PASS"
            or output.get("business_code") != "TC03"
            or output.get("tc03_native_answer_verified") is not True
            or output.get("canonical_sha256") != rule.get("canonical_sha256")
            or admission.get("status") != "ADMITTED"
        ):
            return _unavailable("g2_tc03_review_refused", "Khoản mục TC03 chưa vượt qua kiểm tra review/native; không có số liệu được trả.")
        try:
            from ai_chat.infrastructure.tc03_debt_holding_chat_adapter import build_answer_from_worker

            return build_answer_from_worker(
                rule=rule,
                profile=profile,
                native_packet=output.get("tc03_native_packet"),
                obligation_id=obligation.obligation_id,
            )
        except Exception:
            return _unavailable("g2_tc03_native_projection_invalid", "Khoản mục TC03 không khớp đầy đủ dữ liệu, trích dẫn và phạm vi nguồn đã ghim.")

    def staged_test_tickers(self) -> set[str]:
        alias = _snapshot_database_alias()
        ftel20_corpora = {
            str(rule.get("test_corpus_id") or "")
            for code in ("CN01", "CN03")
            for rule in approved_chat_unit_rules(ticker="FOX", business_code=code)
            if rule.get("g2_ftel20_conditional_related_party_balance") is True
        }
        corpus_ids = {_CORPUS_ID, *(value for value in ftel20_corpora if value)}
        return {
            str(ticker).upper()
            for ticker in KnowledgeDocumentVersion.objects.using(alias).filter(
                document__tenant_key="public",
                document__corpus_id__in=corpus_ids,
                lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                is_active=False,
                mechanical_acceptance="pending",
                retrieval_acceptance="pending",
                answer_acceptance="pending",
            ).values_list("document__ticker", flat=True)
            if ticker and str(ticker).upper() not in {_TC02_STORAGE_PARTITION_TICKER, "TC03", "TC08"}
        }

    @staticmethod
    def _cn02_requested(obligation: Obligation) -> bool:
        requirements = obligation.requirements
        return bool(
            requirements
            and (
                requirements.qualitative_concept == "g2_cn02_state_treasury_receivable"
                or "g2_cn02_state_treasury_receivable" in requirements.required_concepts
            )
        )

    def _cn02_exact_packet(self, obligation: Obligation, ticker: str | None = None):
        """Return only the exact accepted State Treasury non-current point packet."""
        requirements = obligation.requirements
        if (
            not self._cn02_requested(obligation)
            or requirements is None
            or obligation.kind != "document_fact"
            or obligation.concept_id is not None
            or obligation.answer_role != "direct"
            or obligation.operation not in {"lookup", "coordinate"}
            or obligation.relation_predicates
            or obligation.fetch_all
            or requirements.qualitative_concept != "g2_cn02_state_treasury_receivable"
            or tuple(requirements.required_concepts) != ("g2_cn02_state_treasury_receivable",)
            or requirements.metric_keys
            or requirements.facets
            or requirements.operation != "lookup"
            or requirements.requested_scope != "consolidated"
            or requirements.completeness_required
            or requirements.knowledge_as_of not in (None, "")
            or requirements.requested_period_from is not None
            or requirements.requested_period_to is not None
            or requirements.requested_unit not in (None, "VND Million")
            or requirements.unresolved
        ):
            return None
        if _unique_tickers(obligation, ticker) != ("MSN",):
            return None
        from ai_chat.infrastructure.cn02_state_treasury_chat_contract import (
            load_packet_for_rule,
            validate_original_request_scope,
        )
        packets = []
        for rule in approved_chat_unit_rules(ticker="MSN", business_code="CN02"):
            if rule.get("new_chat_unit") is not True or rule.get("g2_cn02_state_treasury_chat") is not True:
                continue
            try:
                packet = load_packet_for_rule(rule)
                query_list = packet.manifest.get("queries")
                if not isinstance(query_list, list) or len(query_list) != 1 or not isinstance(query_list[0], dict):
                    continue
                query = query_list[0]
                point = str(query.get("as_of") or "")
                expected_point = date.fromisoformat(point)
                requested_periods = tuple(str(value)[:10] for value in requirements.requested_periods)
                if (
                    query.get("business_code") != "CN02"
                    or query.get("ticker") != "MSN"
                    or query.get("record_type") != "balance"
                    or query.get("balance_type") != "other_receivable"
                    or query.get("counterparty_name") != "State Treasury"
                    or query.get("operation") != "lookup"
                    or query.get("fetch_all") is not False
                    or expected_point.isoformat() != point
                    or requirements.requested_period is None
                    or requirements.requested_period.isoformat() != point
                    or requested_periods not in ((), (point,))
                ):
                    continue
                validate_original_request_scope(packet, query_text=obligation.query_text, ticker="MSN")
            except (OSError, TypeError, ValueError, KeyError):
                continue
            packets.append(packet)
        return packets[0] if len(packets) == 1 else None

    def _answer_cn02_state_treasury(self, text: str, *, ticker: str, auth: AuthorizationContext, obligation: Obligation) -> Answer:
        packet = self._cn02_exact_packet(obligation, ticker)
        if packet is None or text != obligation.query_text:
            return _unavailable(
                "g2_cn02_state_treasury_request_scope_unsupported",
                "Yêu cầu không khớp chính xác truy vấn khoản phải thu dài hạn từ State Treasury tại ngày nguồn đã duyệt.",
            )
        if auth.tenant_key != "public":
            return _unavailable("g2_snapshot_tenant_unsupported", "Nguồn thử chỉ khả dụng trong phạm vi công khai đã duyệt.")
        from ai_chat.infrastructure.cn02_state_treasury_chat_contract import bind_worker_answer_for_chat

        rule = approved_chat_unit_rule(filename=packet.manifest_path.name)
        if not isinstance(rule, dict) or rule.get("g2_cn02_state_treasury_chat") is not True:
            return _unavailable("g2_cn02_manifest_rule_missing", "Bản nguồn CN02 chưa có quy tắc đăng ký khớp.")
        answer_key = str(packet.manifest.get("native_actual_answer_key") or "")
        entry = (packet.native_output.get("answers") or {}).get(answer_key)
        native_answer = entry.get("answer") if isinstance(entry, dict) else None
        if not isinstance(native_answer, dict):
            return _unavailable("g2_cn02_native_answer_invalid", "Bản Native đã duyệt không chứa câu trả lời hợp lệ.")
        try:
            claim, raw_receipts, _bound = bind_worker_answer_for_chat(
                packet,
                native_answer=native_answer,
                manifest_filename=packet.manifest_path.name,
                manifest_sha256=str(rule.get("sha256") or "").lower(),
            )
        except (KeyError, TypeError, ValueError):
            return _unavailable("g2_cn02_native_binding_invalid", "Dữ liệu Native hoặc bảy dẫn chứng không khớp bản nguồn đã ghim.")
        receipts = tuple(EvidenceReceipt(
            evidence_id=str(item["evidence_id"]),
            source_type=str(item["source_type"]),
            source_ref=str(item.get("source_ref") or ""),
            claim_scope=str(item.get("claim_scope") or ""),
            metadata=dict(item.get("metadata") or {}),
        ) for item in raw_receipts)
        routing = dict(native_answer.get("routing_metadata") or {})
        projection = _bound["source_projection"]
        routing.update({
            "g2_test_snapshot": True,
            "test_corpus_id": str(packet.manifest.get("test_corpus_id") or _CORPUS_ID),
            "test_unit_key": str(packet.manifest.get("unit_key") or ""),
            "test_business_code": "CN02",
            "test_manifest_sha256": str(rule.get("sha256") or "").lower(),
            "test_source_document_id": projection.get("source_document_id"),
            "test_source_version_id": projection.get("source_version_id"),
            "snapshot_lifecycle": "staged",
            "is_active": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "source_known_as_of": None,
            "source_publication_at": None,
            "source_valid_from": None,
            "source_valid_to": None,
            "complete_source_coverage": False,
            "coverage_status": "partial",
            "source_observed_as_of": projection.get("source_observed_as_of"),
            "source_time_basis": "point_observation",
            "reporting_scope": "consolidated",
            "counterparty_scope": "named_entity",
            "query_join_eligibility": "eligible_named_entity_source_scoped_only",
            "native_database_used": False,
            "review_snapshot_as_of": native_answer.get("routing_metadata", {}).get("review_snapshot_as_of"),
        })
        return Answer(
            state="partial",
            text=str(native_answer.get("text") or ""),
            capability_id="document_explanation",
            claims=(claim,),
            evidence=receipts,
            degradation="g2_selected_balance_only",
            routing_metadata=routing,
        )

    @staticmethod
    def _cn06_requested(obligation: Obligation) -> bool:
        requirements = obligation.requirements
        return bool(
            requirements
            and (
                requirements.qualitative_concept == "g2_cn06_asset_allowance"
                or "g2_cn06_asset_allowance" in requirements.required_concepts
            )
        )

    @staticmethod
    def _cn04_text_query(obligation: Obligation) -> bool:
        return _request_code(obligation.query_text, "MSN") == "CN04"

    @staticmethod
    def _cn04_normalized_marker(obligation: Obligation, ticker: str | None = None) -> bool:
        requirements = obligation.requirements
        return bool(
            requirements
            and obligation.operation == "lookup"
            and not obligation.fetch_all
            and requirements.operation == "lookup"
            and requirements.qualitative_concept == "g2_cn04_unnamed_group_balance"
            and tuple(requirements.required_concepts) in {
                (), ("g2_cn04_unnamed_group_balance",),
            }
            and not requirements.unresolved
            and _unique_tickers(obligation, ticker) == ("MSN",)
        )

    def _cn06_exact_packet(self, obligation: Obligation, ticker: str | None = None):
        """Return the one exact, source-pinned CN06 packet for this document obligation."""
        requirements = obligation.requirements
        if (
            not self._cn06_requested(obligation)
            or requirements is None
            or obligation.kind != "document_fact"
            or obligation.concept_id is not None
            or obligation.operation != "coordinate"
            or obligation.answer_role != "direct"
            or obligation.relation_predicates
            or obligation.fetch_all
            or requirements.qualitative_concept != "g2_cn06_asset_allowance"
            or tuple(requirements.required_concepts) != ("g2_cn06_asset_allowance",)
            or requirements.metric_keys
            or requirements.facets
            or requirements.operation != "lookup"
            or requirements.requested_scope != "consolidated"
            or requirements.completeness_required
            or requirements.knowledge_as_of not in (None, "")
            or requirements.requested_period_from is not None
            or requirements.requested_period_to is not None
            or requirements.period_kind != "annual"
            or requirements.requested_unit not in (None, "VND Million")
            or requirements.unresolved
        ):
            return None
        requested_tickers = _unique_tickers(obligation, ticker)
        if requested_tickers != ("MSN",):
            return None

        from ai_chat.infrastructure.cn06_asset_allowance_chat_contract import (
            load_packet_for_rule,
            validate_exact_caller_question,
        )

        packets = []
        for rule in approved_chat_unit_rules(ticker="MSN", business_code="CN06"):
            if rule.get("new_chat_unit") is not True or rule.get("g2_cn06_asset_allowance_chat") is not True:
                continue
            try:
                packet = load_packet_for_rule(rule)
                queries = packet.manifest.get("queries")
                if not isinstance(queries, list) or len(queries) != 1 or not isinstance(queries[0], dict):
                    continue
                query = queries[0]
                expected_day = str(query.get("as_of") or "")
                expected_date = date.fromisoformat(expected_day)
                requested_period = requirements.requested_period
                if requested_period is None or str(requested_period)[:10] != expected_day:
                    continue
                requested_periods = tuple(str(value)[:10] for value in requirements.requested_periods)
                if requested_periods != (expected_day,):
                    continue
                if (
                    query.get("business_code") != "CN06"
                    or query.get("ticker") != "MSN"
                    or requirements.period_kind != "annual"
                    or expected_date.isoformat() != expected_day
                ):
                    continue
                validate_exact_caller_question(
                    packet,
                    text=obligation.query_text,
                    entities=requested_tickers,
                    operation=requirements.operation,
                    fetch_all=obligation.fetch_all,
                    knowledge_as_of=requirements.knowledge_as_of,
                    period_from=requirements.requested_period_from,
                    period_to=requirements.requested_period_to,
                    requested_scope=requirements.requested_scope,
                    qualitative_concept=requirements.qualitative_concept,
                )
            except (OSError, TypeError, ValueError):
                continue
            packets.append(packet)
        return packets[0] if len(packets) == 1 else None

    @staticmethod
    def _ftel20_requested(obligation: Obligation) -> bool:
        try:
            from ai_chat.infrastructure.ftel20_chat_contract import is_ftel20_obligation

            return is_ftel20_obligation(obligation)
        except (ImportError, TypeError, ValueError):
            return False

    @staticmethod
    def _ftel20_rule_for_obligation(obligation: Obligation) -> dict[str, Any] | None:
        from ai_chat.infrastructure.ftel20_chat_contract import query_scope_from_obligation, resolve_exact_caller

        try:
            scope = query_scope_from_obligation(obligation)
            _helper, _packet, unit = resolve_exact_caller(
                obligation.query_text,
                requested_tickers=scope["requested_tickers"],
                operation=scope["operation"],
                fetch_all=scope["fetch_all"],
                knowledge_as_of=scope["knowledge_as_of"],
                requested_date=scope["requested_date"],
                observed_as_of=scope["observed_as_of"],
                requested_scope=scope["requested_scope"],
            )
            rule = approved_chat_unit_rule(
                filename=str(unit.entry["filename"]), sha256=str(unit.entry["sha256"]),
            )
            if (
                rule is None
                or rule.get("g2_ftel20_conditional_related_party_balance") is not True
                or rule.get("unit_key") != unit.entry.get("unit_key")
                or rule.get("test_corpus_id") != unit.manifest.get("test_corpus_id")
            ):
                return None
            return rule
        except (ImportError, KeyError, TypeError, ValueError):
            return None

    def _answer_ftel20(
        self, text: str, *, ticker: str, auth: AuthorizationContext, obligation: Obligation,
    ) -> Answer:
        from ai_chat.infrastructure.ftel20_chat_contract import (
            build_answer_from_worker,
            query_scope_from_obligation,
            resolve_exact_caller,
        )

        try:
            scope = query_scope_from_obligation(obligation)
            _helper, _packet, unit = resolve_exact_caller(
                text,
                ticker=ticker,
                requested_tickers=scope["requested_tickers"],
                operation=scope["operation"],
                fetch_all=scope["fetch_all"],
                knowledge_as_of=scope["knowledge_as_of"],
                period_from=scope["period_from"],
                period_to=scope["period_to"],
                requested_date=scope["requested_date"],
                observed_as_of=scope["observed_as_of"],
                requested_scope=scope["requested_scope"],
            )
        except Exception:
            return _unavailable(
                "g2_ftel20_request_scope_unsupported",
                "Câu hỏi không khớp một truy vấn dòng nguồn FTEL đã được ghim.",
            )
        if text != obligation.query_text or auth.tenant_key != "public":
            return _unavailable(
                "g2_ftel20_request_scope_unsupported",
                "Chỉ hỗ trợ câu hỏi nguồn công khai đã duyệt trong một lần tra cứu.",
            )
        rule = approved_chat_unit_rule(
            filename=str(unit.entry["filename"]),
            sha256=str(unit.entry["sha256"]),
        )
        if (
            rule is None
            or rule.get("unit_key") != unit.entry.get("unit_key")
            or rule.get("g2_ftel20_conditional_related_party_balance") is not True
        ):
            return _unavailable(
                "g2_ftel20_manifest_rule_missing",
                "Bản truy vấn FTEL đã duyệt chưa khả dụng.",
            )
        alias = _snapshot_database_alias()
        try:
            partition_day = date.fromisoformat(str(rule.get("storage_period_end") or ""))
        except ValueError:
            return _unavailable(
                "g2_ftel20_storage_partition_invalid",
                "Phân vùng snapshot FTEL chưa hợp lệ.",
            )
        versions = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
            document__tenant_key="public",
            document__corpus_id=str(unit.manifest.get("test_corpus_id") or ""),
            document__ticker=str(rule.get("ticker") or "").upper(),
            document__period_end=partition_day,
            document__report_type=rule["report_type"],
            document__consolidated=bool(rule.get("consolidated", False)),
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            is_active=False,
            mechanical_acceptance="pending",
            retrieval_acceptance="pending",
            answer_acceptance="pending",
        ))
        choices: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for version in versions:
            for snapshot in _snapshot_collection(version):
                if not _snapshot_is_staged(version, snapshot):
                    continue
                selected = _choose_template(
                    [snapshot], ticker=str(rule.get("ticker") or "").upper(),
                    code=str(unit.query.get("business_code") or ""), text=text,
                )
                if selected is not None and selected[0].get("unit_key") == unit.entry.get("unit_key"):
                    choices.append(selected)
        if len(choices) != 1:
            reason = "g2_ftel20_snapshot_unavailable" if not choices else "g2_ftel20_snapshot_ambiguous"
            return _unavailable(
                reason,
                "Chưa tìm thấy đúng một snapshot nguồn FTEL khớp câu hỏi và bản ghi đã duyệt.",
            )
        selected_rule, snapshot = choices[0]
        if (
            selected_rule != rule
            or snapshot.get("manifest") != unit.manifest
            or snapshot.get("query_templates") != [unit.query]
            or str(snapshot.get("manifest_sha256") or "").lower() != str(unit.entry["sha256"]).lower()
        ):
            return _unavailable(
                "g2_ftel20_snapshot_binding_invalid",
                "Snapshot FTEL không khớp bản manifest đã ghim.",
            )
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        request_payload = {
            "snapshot": snapshot,
            "business_code": str(unit.query["business_code"]),
            "observed_as_of": str(unit.query["as_of"]),
            "query_text": text,
            "requested_tickers": list(scope["requested_tickers"]),
            "operation": scope["operation"],
            "fetch_all": scope["fetch_all"],
            "knowledge_as_of": scope["knowledge_as_of"],
            "period_from": scope["period_from"],
            "period_to": scope["period_to"],
            "requested_date": scope["requested_date"],
            "requested_scope": scope["requested_scope"],
            "source_role_filter": "",
        }
        try:
            with tempfile.TemporaryDirectory(prefix="g2-ftel20-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _unavailable(
                "g2_ftel20_worker_unavailable",
                "Không thể xác minh snapshot FTEL qua bộ truy vấn đã ghim.",
            )
        admission = output.get("admission") if isinstance(output.get("admission"), dict) else {}
        if (
            completed.returncode != 0
            or output.get("status") != "PASS"
            or output.get("ftel20_native_answer_verified") is not True
            or output.get("ftel20_unit_key") != unit.entry.get("unit_key")
            or admission.get("status") != "ADMITTED"
        ):
            return _unavailable(
                "g2_ftel20_review_refused",
                "Dòng nguồn FTEL chưa vượt qua kiểm tra review/native; không có số liệu được trả.",
            )
        native_answer = output.get("answer")
        if not isinstance(native_answer, dict):
            return _unavailable(
                "g2_ftel20_native_answer_invalid",
                "Bộ truy vấn nguồn không trả về câu trả lời hợp lệ.",
            )
        try:
            return build_answer_from_worker(
                snapshot,
                selected_rule,
                caller_text=text,
                native_answer=native_answer,
                obligation=obligation,
                requested_tickers=scope["requested_tickers"],
            )
        except Exception:
            return _unavailable(
                "g2_ftel20_native_projection_invalid",
                "Dòng nguồn FTEL không khớp dữ liệu, phạm vi và dẫn chứng đã ghim.",
            )

    def _intent(self, obligation: Obligation, ticker: str | None = None) -> tuple[str, str] | None:
        tickers = _unique_tickers(obligation, ticker)
        if len(tickers) != 1:
            return None
        selected = tickers[0]
        if (
            selected == "MSN"
            and obligation.concept_id == "g2_source_annual_total"
            and _msn_annual_total_intent(obligation.query_text, selected)
        ):
            return selected, _msn_annual_total_intent(obligation.query_text, selected) or ""
        code = _request_code(obligation.query_text, selected)
        if code is None or code not in _SUPPORTED_TICKER_CODE.get(selected, set()):
            return None
        if code == "CN04" and not self._cn04_normalized_marker(obligation, ticker):
            return None
        return selected, code

    def _has_test_balance_intent(self, obligation: Obligation, ticker: str | None = None) -> bool:
        if (
            obligation.concept_id == "g2_source_annual_total"
            and "MSN" in _unique_tickers(obligation, ticker)
            and _msn_annual_total_intent(obligation.query_text, "MSN")
        ):
            return True
        return any(
            selected in _SUPPORTED_TICKER_CODE
            and _request_code(obligation.query_text, selected) in _SUPPORTED_TICKER_CODE[selected]
            and (
                _request_code(obligation.query_text, selected) != "CN04"
                or self._cn04_normalized_marker(obligation, ticker)
            )
            for selected in _unique_tickers(obligation, ticker)
        )

    def probe_coverage(self, obligation: Obligation, *, tenant_key: str = "public") -> bool | None:
        if self._hpa_tc06_requested(obligation):
            return tenant_key == "public" and self._hpa_tc06_profile_for_obligation(obligation) is not None
        if self._tc05_requested(obligation):
            return tenant_key == "public" and self._tc05_profile_for_obligation(obligation) is not None
        if self._vsh8_requested(obligation):
            return tenant_key == "public" and self._vsh8_profile_for_obligation(obligation) is not None
        if self._sh09_requested(obligation):
            return tenant_key == "public" and self._sh09_profile_for_obligation(obligation) is not None
        if self._tc07_requested(obligation):
            return tenant_key == "public" and self._tc07_profile_for_obligation(obligation) is not None
        if self._tc08_requested(obligation):
            return tenant_key == "public" and self._tc08_profile_for_obligation(obligation) is not None
        if self._medco_tc04_requested(obligation):
            return tenant_key == "public" and self._medco_tc04_profile_for_obligation(obligation) is not None
        if self._tc03_requested(obligation):
            return tenant_key == "public" and self._tc03_profile_for_obligation(obligation) is not None
        if self._tc02_requested(obligation):
            return tenant_key == "public" and self._tc02_exact_packet(obligation) is not None
        if self._ftel20_requested(obligation):
            return tenant_key == "public" and self._ftel20_rule_for_obligation(obligation) is not None
        if self._cn02_requested(obligation):
            return tenant_key == "public" and self._cn02_exact_packet(obligation) is not None
        if self._cn06_requested(obligation):
            return self._cn06_exact_packet(obligation) is not None
        if self._cn04_text_query(obligation) and not self._cn04_normalized_marker(obligation):
            return False
        intent = self._intent(obligation)
        if intent is not None or self._has_test_balance_intent(obligation):
            return True
        return self.fallback.probe_coverage(obligation, tenant_key=tenant_key)

    def probe_coverage_result(self, obligation: Obligation, *, tenant_key: str = "public"):
        from ai_chat.domain.contracts import ProbeResult

        if self._hpa_tc06_requested(obligation):
            if tenant_key == "public" and self._hpa_tc06_profile_for_obligation(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 1, "g2-bounded-chat-test-20261007")
            return ProbeResult("none", "no_evidence_found", True, 0, "g2-bounded-chat-test-20261007")
        if self._tc05_requested(obligation):
            if tenant_key == "public" and self._tc05_profile_for_obligation(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 5, "g2-bounded-chat-test-20261007")
            return ProbeResult("none", "no_evidence_found", True, 0, "g2-bounded-chat-test-20261007")
        if self._vsh8_requested(obligation):
            if tenant_key == "public" and self._vsh8_profile_for_obligation(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 8, "g2-bounded-chat-test-20261007")
            return ProbeResult("none", "no_evidence_found", True, 0, "g2-bounded-chat-test-20261007")
        if self._sh09_requested(obligation):
            if tenant_key == "public" and self._sh09_profile_for_obligation(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 1, "g2-bounded-chat-test-20261007")
            return ProbeResult("none", "no_evidence_found", True, 0, "g2-bounded-chat-test-20261007")
        if self._tc07_requested(obligation):
            if tenant_key == "public" and self._tc07_profile_for_obligation(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 1, "g2-bounded-chat-test-20261007")
            return ProbeResult("none", "no_evidence_found", True, 0, "g2-bounded-chat-test-20261007")
        if self._tc08_requested(obligation):
            if tenant_key == "public" and self._tc08_profile_for_obligation(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 1, "g2-bounded-chat-test-20261007")
            return ProbeResult("none", "no_evidence_found", True, 0, "g2-bounded-chat-test-20261007")
        if self._medco_tc04_requested(obligation):
            if tenant_key == "public" and self._medco_tc04_profile_for_obligation(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 1, "g2-bounded-chat-test-20261007")
            return ProbeResult("none", "no_evidence_found", True, 0, "g2-bounded-chat-test-20261007")
        if self._tc03_requested(obligation):
            if tenant_key == "public" and self._tc03_profile_for_obligation(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 1, "g2-bounded-chat-test-20261007")
            return ProbeResult("none", "no_evidence_found", True, 0, "g2-bounded-chat-test-20261007")
        if self._tc02_requested(obligation):
            if tenant_key == "public" and self._tc02_exact_packet(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 1, _CORPUS_ID)
            return ProbeResult("none", "no_evidence_found", True, 0, _CORPUS_ID)
        if self._ftel20_requested(obligation):
            rule = self._ftel20_rule_for_obligation(obligation)
            if tenant_key != "public" or rule is None:
                return ProbeResult("none", "no_evidence_found", True, 0, _CORPUS_ID)
            return ProbeResult("partial", "financial_document_partial_observation", True, 1, str(rule["test_corpus_id"]))
        if self._cn02_requested(obligation):
            if tenant_key == "public" and self._cn02_exact_packet(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 1, _CORPUS_ID)
            return ProbeResult("none", "no_evidence_found", True, 0, _CORPUS_ID)
        if self._cn06_requested(obligation):
            if self._cn06_exact_packet(obligation) is not None:
                return ProbeResult("partial", "financial_document_partial_observation", True, 1, _CORPUS_ID)
            return ProbeResult("none", "no_evidence_found", True, 0, _CORPUS_ID)
        if self._cn04_text_query(obligation) and not self._cn04_normalized_marker(obligation):
            return ProbeResult("none", "cn04_normalization_marker_missing", True, 0, _CORPUS_ID)
        intent = self._intent(obligation)
        if intent is not None or self._has_test_balance_intent(obligation):
            return ProbeResult("partial", "financial_document_partial_observation", True, 1, _CORPUS_ID)
        method = getattr(self.fallback, "probe_coverage_result", None)
        return method(obligation, tenant_key=tenant_key) if callable(method) else None

    def answer(self, text: str, *, ticker: str, auth: AuthorizationContext, obligation: Obligation | None = None) -> Answer | None:
        if obligation is None:
            return self.fallback.answer(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._hpa_tc06_requested(obligation):
            return self._answer_hpa_tc06(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._tc05_requested(obligation):
            return self._answer_tc05(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._vsh8_requested(obligation):
            return self._answer_vsh8(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._sh09_requested(obligation):
            return self._answer_sh09(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._tc07_requested(obligation):
            return self._answer_tc07(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._tc08_requested(obligation):
            return self._answer_tc08(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._medco_tc04_requested(obligation):
            return self._answer_medco_tc04(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._tc03_requested(obligation):
            return self._answer_tc03(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._tc02_requested(obligation):
            return self._answer_tc02(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._ftel20_requested(obligation):
            return self._answer_ftel20(text, ticker=ticker, auth=auth, obligation=obligation)
        if self._cn02_requested(obligation):
            return self._answer_cn02_state_treasury(text, ticker=ticker, auth=auth, obligation=obligation)
        if _request_code(text, "MSN") == "CN04" and not self._cn04_normalized_marker(obligation, ticker):
            return _unavailable(
                "g2_cn04_normalization_marker_missing",
                "Yêu cầu không vượt qua kiểm tra mã doanh nghiệp của mẫu đặt cọc MSN đã duyệt.",
            )
        if self._cn06_requested(obligation):
            packet = self._cn06_exact_packet(obligation, ticker)
            if packet is None or text != obligation.query_text:
                return _unavailable(
                    "g2_cn06_request_scope_unsupported",
                    "Yêu cầu không khớp chính xác với truy vấn tài liệu CN06 đã được duyệt.",
                )
            if auth.tenant_key != "public":
                return _unavailable(
                    "g2_snapshot_tenant_unsupported",
                    "Nguồn thử chỉ khả dụng trong phạm vi công khai đã duyệt.",
                )
            from ai_chat.infrastructure.g2_test_snapshot_repository import G2TestSnapshotRelationshipRepository

            delegate = G2TestSnapshotRelationshipRepository(fallback=self.fallback)
            return delegate.answer(text, ticker=ticker, auth=auth, obligation=obligation) or _unavailable(
                "g2_cn06_snapshot_unavailable",
                "Chưa có bản nguồn CN06 đã duyệt trong kho dữ liệu.",
            )
        intent = self._intent(obligation, ticker)
        if intent is None:
            if self._has_test_balance_intent(obligation, ticker):
                return _unavailable(
                    "g2_balance_query_ambiguous_or_unsupported",
                    "Không thể cô lập một truy vấn số dư duy nhất trong các nguồn thử đã duyệt.",
                )
            return self.fallback.answer(text, ticker=ticker, auth=auth, obligation=obligation)
        selected_ticker, code = intent
        if selected_ticker == "MSN" and code in _MSN_CASE_CODE:
            return self._answer_msn_annual_total(
                text, ticker=selected_ticker, case_name=code, auth=auth, obligation=obligation,
            )
        if selected_ticker == "MSN" and code == "CN04":
            return self._answer_cn04_unnamed_group_balance(
                text, ticker=selected_ticker, auth=auth, obligation=obligation,
            )
        if auth.tenant_key != "public":
            return _unavailable("g2_snapshot_tenant_unsupported", "Nguồn thử chỉ khả dụng trong phạm vi công khai đã duyệt.")
        if _has_unsupported_balance_request(text, obligation):
            return _unavailable("g2_balance_query_scope_unsupported", "Nguồn thử chỉ hỗ trợ tra cứu số dư đã báo cáo tại ngày quan sát được nêu rõ; không xác nhận dữ liệu hiện tại, tiền đã thu/trả hoặc số dư gốc theo hợp đồng.")
        expected_day = "2020-03-16" if code == "TC10" else _SOURCE_DAY
        if _explicit_day(text) != expected_day:
            return _unavailable("g2_source_observation_date_unavailable", "Chưa có bản ghi nguồn thử đã duyệt tại ngày được yêu cầu.")

        alias = _snapshot_database_alias()
        rule = approved_scope_rule(ticker=selected_ticker, business_code=code)
        if rule is None:
            return _unavailable("g2_manifest_rule_missing", "Bản nguồn thử đã duyệt chưa khả dụng.")
        versions = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
            document__tenant_key="public",
            document__corpus_id=_CORPUS_ID,
            document__ticker=selected_ticker,
            document__period_end=date.fromisoformat(str(rule.get("storage_period_end") or _SOURCE_DAY)),
            document__report_type=rule["report_type"],
            document__consolidated=bool(rule.get("consolidated", False)),
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            is_active=False,
            mechanical_acceptance="pending",
            retrieval_acceptance="pending",
            answer_acceptance="pending",
        ))
        choices = []
        for version in versions:
            for snapshot in _snapshot_collection(version):
                if not _snapshot_is_staged(version, snapshot):
                    continue
                selected = _choose_template(
                    [snapshot], ticker=selected_ticker, code=code, text=text,
                )
                if selected is not None:
                    if code in _NEW_CHAT_CODES:
                        selected_snapshot = selected[1]
                        templates = selected_snapshot.get("query_templates")
                        if isinstance(templates, list) and len(templates) == 1 and isinstance(templates[0], dict):
                            choices.append((selected_snapshot, templates[0]))
                    else:
                        choices.append((snapshot, selected[1]))
        if len(choices) != 1:
            reason = "g2_balance_snapshot_unavailable" if not choices else "g2_balance_snapshot_ambiguous"
            return _unavailable(reason, "Chưa tìm thấy một bản ghi số dư duy nhất khớp mã, bên liên quan, kỳ hạn, phạm vi và ngày trong nguồn đã duyệt.")
        snapshot, query = choices[0]
        canonical_balance = None
        if code != "TC10":
            canonical_balance = _selected_canonical_balance(snapshot, query)
            if canonical_balance is None:
                return _unavailable("g2_balance_canonical_binding_invalid", "Bản ghi số dư không khớp bản nguồn đã ghim.")
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        request_payload = {
            "snapshot": snapshot,
            "business_code": code,
            "observed_as_of": _explicit_day(text),
            "query_text": text,
            "source_role_filter": "",
        }
        try:
            with tempfile.TemporaryDirectory(prefix="g2-financial-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _unavailable("g2_native_worker_unavailable", "Không thể xác minh bản ghi số dư qua bộ truy vấn đã khóa.")
        if completed.returncode != 0 or output.get("status") != "PASS":
            return _unavailable("g2_native_review_refused", "Bản ghi số dư chưa vượt qua kiểm tra review/native; không có kết quả được trả.")
        native_answer = output.get("answer")
        if not isinstance(native_answer, dict) or len(native_answer.get("claims") or []) != 1:
            return _unavailable("g2_native_answer_invalid", "Bộ truy vấn nguồn không trả về đúng một bản ghi số dư.")
        raw_claim = native_answer["claims"][0]
        if not isinstance(raw_claim, dict):
            return _unavailable("g2_native_answer_invalid", "Bộ truy vấn nguồn không trả về bản ghi hợp lệ.")
        if code == "TC10":
            return self._adapt_tc10_answer(
                native_answer, raw_claim, snapshot=snapshot, query=query, output=output,
            )
        verified_projection = _verified_balance_projection(canonical_balance, raw_claim)
        if verified_projection is None:
            return _unavailable("g2_native_claim_binding_invalid", "Bản ghi số dư không khớp số liệu và danh tính trong nguồn đã ghim.")
        record_id = str(raw_claim.get("canonical_record_id") or "")
        raw_receipts = native_answer.get("evidence") or []
        scoped_receipts: list[EvidenceReceipt] = []
        remap: dict[str, str] = {}
        for item in raw_receipts:
            if not isinstance(item, dict) or not item.get("evidence_id"):
                return _unavailable("g2_native_evidence_invalid", "Dẫn chứng nguồn không hợp lệ.")
            source_id = str(item["evidence_id"])
            scoped_id = "g2-balance-" + hashlib.sha256(
                f"{record_id}\0{source_id}".encode("utf-8")
            ).hexdigest()
            if source_id in remap:
                return _unavailable("g2_native_evidence_duplicate", "Dẫn chứng nguồn bị lặp trong bản ghi.")
            remap[source_id] = scoped_id
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            metadata = dict(metadata)
            metadata["source_evidence_id"] = source_id
            metadata["canonical_record_id"] = record_id
            metadata["test_business_code"] = code
            metadata["g2_test_snapshot"] = True
            metadata["test_manifest_sha256"] = str(snapshot.get("manifest_sha256") or "").lower()
            metadata["g2_source_scoped_evidence_id"] = scoped_id
            if metadata.get("citation_role") == "primary_source_row":
                metadata["worker_verified_balance"] = verified_projection
            scoped_receipts.append(EvidenceReceipt(
                evidence_id=scoped_id,
                source_type="reviewed_canonical_evidence",
                source_ref=str(item.get("source_ref") or ""),
                claim_scope=record_id,
                metadata=metadata,
            ))
        claim = dict(raw_claim)
        source_ids = claim.get("evidence_ids") or []
        if not isinstance(source_ids, (list, tuple)) or set(str(item) for item in source_ids) != set(remap):
            return _unavailable("g2_native_claim_evidence_invalid", "Dẫn chứng không khớp bản ghi đã được duyệt.")
        claim["evidence_ids"] = [remap[str(value)] for value in source_ids]
        amount_rows = claim.get("amounts")
        if not isinstance(amount_rows, list) or len(amount_rows) != 1 or not isinstance(amount_rows[0], dict):
            return _unavailable("g2_native_claim_amount_invalid", "Khoản mục số dư không khớp bản ghi đã được duyệt.")
        bound_amount = dict(amount_rows[0])
        amount_source_ids = bound_amount.get("evidence_ids") or []
        if (
            not isinstance(amount_source_ids, (list, tuple))
            or not amount_source_ids
            or any(str(value) not in remap for value in amount_source_ids)
            or len({str(value) for value in amount_source_ids}) != len(amount_source_ids)
        ):
            return _unavailable("g2_native_claim_amount_evidence_invalid", "Dẫn chứng số liệu không khớp bản ghi đã được duyệt.")
        bound_amount["evidence_ids"] = [remap[str(value)] for value in amount_source_ids]
        claim["amounts"] = [bound_amount]
        # The pinned canonical/entity projection above is the authority for
        # entity kind. The Native query has already had its object kind bound
        # to this projection; copy that checked value to the balance field the
        # downstream exact-projection validator consumes.
        claim["counterparty_kind"] = verified_projection["record"]["counterparty_kind"]
        claim["ticker"] = selected_ticker
        claim["test_business_code"] = code
        claim["concept_id"] = {
            "TC01": "g2_reported_loan_receivable_balance",
            "CN01": "g2_reported_trade_receivable_balance",
            "CN03": "g2_reported_advance_paid",
        }[code]
        claim["scope"] = str(raw_claim.get("reporting_scope") or "")
        claim["g2_test_snapshot"] = True
        claim["test_manifest_sha256"] = str(snapshot.get("manifest_sha256") or "").lower()
        claim["source_known_as_of"] = None
        claim["source_authority_status"] = "NOT_VERIFIED"
        claim["factual_authority_verified"] = False
        claim["complete_source_coverage"] = False
        claim["coverage_status"] = "partial"
        routing = dict(native_answer.get("routing_metadata") or {})
        routing.update({
            "g2_test_snapshot": True,
            "test_corpus_id": _CORPUS_ID,
            "test_unit_key": snapshot.get("unit_key"),
            "test_business_code": code,
            "test_source_document_id": query.get("document_id"),
            "snapshot_lifecycle": "staged",
            "is_active": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "source_known_as_of": None,
            "complete_source_coverage": False,
            "coverage_status": "partial",
            "source_observed_as_of": _SOURCE_DAY,
            "source_time_basis": "point_observation",
            "source_observed_as_of_precision": "day",
            "native_database_used": output.get("native_database_used"),
            "b35_entrypoint_sha256": output.get("entrypoint_sha256"),
            "review_snapshot_as_of": (native_answer.get("routing_metadata") or {}).get("review_snapshot_as_of"),
            "measurement_basis": raw_claim.get("measurement_basis"),
            "reporting_scope": raw_claim.get("reporting_scope"),
            "direction_status": raw_claim.get("direction_status"),
        })
        return Answer(
            state="partial",
            text=str(native_answer.get("text") or ""),
            capability_id="document_explanation",
            claims=(claim,),
            evidence=tuple(scoped_receipts),
            degradation="g2_selected_balance_only",
            routing_metadata=routing,
        )

    def _answer_cn04_unnamed_group_balance(
        self, text: str, *, ticker: str, auth: AuthorizationContext, obligation: Obligation,
    ) -> Answer:
        """Select and re-admit one exact Root-approved unnamed-group balance."""
        from ai_chat.infrastructure.cn04_chat_adapter import (
            adapt_cn04_native_answer,
            load_packaged_trusted_cn04_manifest_set,
            select_cn04_snapshot,
        )

        if auth.tenant_key != "public":
            return _unavailable("g2_snapshot_tenant_unsupported", "Nguồn thử chỉ khả dụng trong phạm vi công khai đã duyệt.")
        requirements = obligation.requirements
        query_tickers = _unique_tickers(obligation, ticker)
        selected_scope = _request_scope(text)
        request = {
            "text": text,
            "ticker": ticker,
            "requested_tickers": query_tickers,
            "business_code": "CN04",
            "operation": obligation.operation,
            "fetch_all": obligation.fetch_all,
            "as_of": _explicit_day(text),
            "reporting_scope": selected_scope,
            "completeness_required": bool(requirements and requirements.completeness_required),
            "knowledge_as_of": requirements.knowledge_as_of if requirements else None,
            "query_text": obligation.query_text,
        }
        trusted = load_packaged_trusted_cn04_manifest_set()
        if not trusted:
            return _unavailable("g2_cn04_manifest_set_unavailable", "Bộ bản ghi đặt cọc đã duyệt chưa khả dụng.")
        alias = _snapshot_database_alias()
        versions = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
            document__tenant_key="public",
            document__corpus_id=_CORPUS_ID,
            document__ticker=ticker,
            document__period_end=date.fromisoformat(_SOURCE_DAY),
            document__report_type="g2_test_snapshot_cn04",
            document__consolidated=True,
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            is_active=False,
            mechanical_acceptance="pending",
            retrieval_acceptance="pending",
            answer_acceptance="pending",
        ))
        snapshots = [
            snapshot
            for version in versions
            for snapshot in _snapshot_collection(version)
            if _snapshot_is_staged(version, snapshot)
        ]
        selected = select_cn04_snapshot(snapshots, trusted, **request)
        if selected is None:
            return _unavailable(
                "g2_cn04_source_binding_unavailable",
                "Không tìm thấy một dòng đặt cọc nguồn đã duyệt khớp đầy đủ câu hỏi và ngày được nêu.",
            )
        snapshot, projection = selected
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        request_payload = {
            "snapshot": snapshot,
            # Preserve the caller-side selector contract at the worker boundary;
            # the pinned Native template alone cannot reveal an appended party,
            # issuer, time range, or contradictory caller question.
            "text": text,
            "ticker": ticker,
            "requested_tickers": list(query_tickers),
            "business_code": "CN04",
            "operation": obligation.operation,
            "fetch_all": obligation.fetch_all,
            "as_of": request["as_of"],
            "reporting_scope": selected_scope,
            "completeness_required": request["completeness_required"],
            "knowledge_as_of": request["knowledge_as_of"],
            "period_from": (
                requirements.requested_period_from.isoformat()
                if requirements and requirements.requested_period_from else None
            ),
            "period_to": (
                requirements.requested_period_to.isoformat()
                if requirements and requirements.requested_period_to else None
            ),
            "observed_as_of": _SOURCE_DAY,
            "query_text": request["query_text"],
            "named_counterparty_selectors": [],
            "source_role_filter": "",
        }
        try:
            with tempfile.TemporaryDirectory(prefix="g2-cn04-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _unavailable("g2_native_worker_unavailable", "Không thể xác minh dòng đặt cọc qua bộ truy vấn đã khóa.")
        if completed.returncode != 0 or output.get("status") != "PASS":
            return _unavailable("g2_native_review_refused", "Dòng đặt cọc chưa vượt qua kiểm tra review/native; không có kết quả được trả.")
        native_answer = output.get("answer")
        if not isinstance(native_answer, dict):
            return _unavailable("g2_native_answer_invalid", "Bộ truy vấn nguồn không trả về kết quả đặt cọc hợp lệ.")
        try:
            native_contract_raw = Path(__file__).with_name("cn04_native_output_contract003.json").read_bytes()
        except OSError:
            return _unavailable("g2_cn04_output_contract_unavailable", "Không thể xác minh hợp đồng đầu ra đã duyệt.")
        adapted = adapt_cn04_native_answer(projection, native_answer, native_contract_raw)
        if adapted is None:
            return _unavailable("g2_cn04_native_binding_invalid", "Kết quả hoặc dẫn chứng không khớp dòng đặt cọc nguồn đã ghim.")
        claim, raw_receipts = adapted
        receipts = tuple(EvidenceReceipt(
            evidence_id=item["evidence_id"],
            source_type=item["source_type"],
            source_ref=str(item.get("source_ref") or ""),
            claim_scope=str(item.get("claim_scope") or ""),
            metadata=dict(item.get("metadata") or {}),
        ) for item in raw_receipts)
        routing = dict(native_answer.get("routing_metadata") or {})
        routing.update({
            "g2_test_snapshot": True,
            "test_corpus_id": _CORPUS_ID,
            "test_unit_key": projection.unit_key,
            "test_business_code": "CN04",
            "test_manifest_sha256": projection.manifest_sha256,
            "test_source_document_id": projection.document.get("id"),
            "test_source_version_id": projection.document.get("source_version_id"),
            "snapshot_lifecycle": "staged",
            "is_active": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "source_known_as_of": None,
            "source_publication_at": None,
            "complete_source_coverage": False,
            "coverage_status": "partial",
            "source_observed_as_of": _SOURCE_DAY,
            "source_time_basis": "point_observation",
            "source_observed_as_of_precision": "day",
            "reporting_scope": "consolidated",
            "counterparty_scope": "unnamed_group",
            "query_join_eligibility": "not_eligible_unnamed_group",
            "native_database_used": output.get("native_database_used"),
            "b35_entrypoint_sha256": output.get("entrypoint_sha256"),
            "review_snapshot_as_of": (native_answer.get("routing_metadata") or {}).get("review_snapshot_as_of"),
        })
        return Answer(
            state="partial",
            text=str(native_answer.get("text") or ""),
            capability_id="document_explanation",
            claims=(claim,),
            evidence=receipts,
            degradation="g2_selected_balance_only",
            routing_metadata=routing,
        )

    def _answer_msn_annual_total(
        self, text: str, *, ticker: str, case_name: str,
        auth: AuthorizationContext, obligation: Obligation,
    ) -> Answer:
        """Answer one manifest-selected 2025 annual row, never a point balance."""
        if auth.tenant_key != "public":
            return _unavailable("g2_snapshot_tenant_unsupported", "Nguồn thử chỉ khả dụng trong phạm vi công khai đã duyệt.")
        code = _MSN_CASE_CODE.get(case_name)
        requirements = obligation.requirements
        if (
            ticker != "MSN" or code not in _MSN_ANNUAL_CODES
            or _msn_annual_total_intent(text, ticker) != case_name
            or obligation.concept_id != "g2_source_annual_total"
            or obligation.fetch_all or obligation.operation not in {"lookup", "coordinate"}
            or (requirements is not None and (
                requirements.knowledge_as_of
                or requirements.requested_scope not in (None, "consolidated")
                or requirements.completeness_required
                or requirements.period_kind not in (None, "annual")
                or requirements.requested_period_from is not None
                or requirements.requested_period_to is not None
                or len(tuple(requirements.requested_periods or ())) > 1
            ))
        ):
            return _unavailable("g2_msn_annual_scope_unsupported", "Chỉ hỗ trợ một tổng số liệu năm 2025 đúng phạm vi trong báo cáo hợp nhất MSN đã ghim.")

        rules = tuple(
            rule for rule in approved_chat_unit_rules(ticker="MSN", business_code=code)
            if rule.get("unit_key") == case_name and rule.get("g2_annual_total") is True
        )
        if len(rules) != 1:
            return _unavailable("g2_msn_manifest_rule_missing", "Bản nguồn năm 2025 đã duyệt chưa khả dụng.")
        rule = rules[0]
        alias = _snapshot_database_alias()
        versions = list(KnowledgeDocumentVersion.objects.using(alias).select_related("document").filter(
            document__tenant_key="public",
            document__corpus_id=_CORPUS_ID,
            document__ticker="MSN",
            document__period_end=date(2025, 12, 31),
            document__report_type=rule["report_type"],
            document__consolidated=True,
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            is_active=False,
            mechanical_acceptance="pending",
            retrieval_acceptance="pending",
            answer_acceptance="pending",
        ))
        candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for version in versions:
            for snapshot in _snapshot_collection(version):
                if not _snapshot_is_staged(version, snapshot):
                    continue
                selected = _choose_template([snapshot], ticker="MSN", code=code, text=text)
                if selected is None:
                    continue
                selected_rule, selected_snapshot = selected
                if selected_rule.get("sha256") == rule.get("sha256"):
                    candidates.append((selected_rule, selected_snapshot))
        if len(candidates) != 1:
            reason = "g2_msn_annual_snapshot_unavailable" if not candidates else "g2_msn_annual_snapshot_ambiguous"
            return _unavailable(reason, "Chưa tìm thấy đúng một tổng số liệu năm 2025 khớp câu hỏi và nguồn đã ghim.")
        selected_rule, snapshot = candidates[0]
        query_templates = snapshot.get("query_templates")
        if not isinstance(query_templates, list) or len(query_templates) != 1 or not isinstance(query_templates[0], dict):
            return _unavailable("g2_msn_annual_template_invalid", "Mẫu truy vấn năm 2025 không hợp lệ.")
        query = query_templates[0]
        canonical_row = _selected_canonical_msn_annual_row(snapshot, query, selected_rule)
        if canonical_row is None:
            return _unavailable("g2_msn_annual_source_binding_invalid", "Bản ghi năm 2025 không khớp nguồn đã ghim.")

        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        request_payload = {
            "snapshot": snapshot,
            "business_code": code,
            "observed_as_of": None,
            "query_text": text,
            "source_role_filter": "",
        }
        try:
            with tempfile.TemporaryDirectory(prefix="g2-msn-annual-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _unavailable("g2_msn_annual_worker_unavailable", "Không thể xác minh tổng số liệu năm qua bộ truy vấn đã khóa.")
        admission = output.get("admission") if isinstance(output.get("admission"), dict) else {}
        if (
            completed.returncode != 0 or output.get("status") != "PASS"
            or admission.get("status") != "ADMITTED"
            or admission.get("source_authority_status") != "NOT_VERIFIED"
            or admission.get("factual_authority_verified") is not False
        ):
            return _unavailable("g2_msn_annual_review_refused", "Tổng số liệu năm chưa vượt qua kiểm tra review/native; không có kết quả được trả.")
        native_answer = output.get("answer")
        if not isinstance(native_answer, dict) or len(native_answer.get("claims") or []) != 1:
            return _unavailable("g2_msn_annual_answer_invalid", "Bộ truy vấn nguồn không trả về đúng một tổng số liệu năm.")
        raw_claim = native_answer["claims"][0]
        raw_evidence = native_answer.get("evidence")
        projection = _verified_msn_annual_projection(
            canonical_row, raw_claim, raw_evidence, business_code=code,
            source_unit_label=str(query.get("unit") or ""),
        )
        if projection is None:
            return _unavailable("g2_msn_annual_claim_binding_invalid", "Tổng số liệu năm không khớp bản ghi, danh tính và dẫn chứng trong nguồn đã ghim.")
        source_evidence_by_id = canonical_row.get("_source_evidence_by_id")
        source_evidence_by_id = source_evidence_by_id if isinstance(source_evidence_by_id, dict) else {}
        projection.update({
            "unit_key": str(snapshot.get("unit_key") or ""),
            "manifest_sha256": str(snapshot.get("manifest_sha256") or "").lower(),
            "source_document_id": str((canonical_row.get("_source_document") or {}).get("id") or ""),
            "source_version_id": str((canonical_row.get("_source_document") or {}).get("source_version_id") or ""),
            "source_sha256": str((canonical_row.get("_source_document") or {}).get("source_sha256") or "").lower(),
            "source_report_period": "2025",
            "evidence": {
                source_id: {
                    key: (source_evidence_by_id[source_id].get(key))
                    for key in (
                        "source_document_id", "source_chunk_id", "line_start", "line_end",
                        "excerpt_raw", "page_start", "page_end", "physical_page_start",
                        "physical_page_end", "page_number_scheme",
                    )
                }
                for source_id in sorted(str(value) for value in canonical_row.get("evidence_ids", ()) if value)
            },
        })

        record_id = str(canonical_row.get("id") or "")
        raw_receipts_by_id: dict[str, dict[str, Any]] = {}
        if not isinstance(raw_evidence, list):
            return _unavailable("g2_msn_annual_evidence_invalid", "Dẫn chứng nguồn năm không hợp lệ.")
        for item in raw_evidence:
            if not isinstance(item, dict) or not item.get("evidence_id"):
                return _unavailable("g2_msn_annual_evidence_invalid", "Dẫn chứng nguồn năm không hợp lệ.")
            source_id = str(item["evidence_id"])
            if source_id in raw_receipts_by_id or source_id not in source_evidence_by_id:
                return _unavailable("g2_msn_annual_evidence_scope_invalid", "Dẫn chứng bị lặp hoặc nằm ngoài dòng nguồn đã chọn.")
            raw_receipts_by_id[source_id] = item
        expected_ids = {str(value) for value in canonical_row.get("evidence_ids", ()) if value}
        if set(raw_receipts_by_id) != expected_ids:
            return _unavailable("g2_msn_annual_evidence_scope_invalid", "Dẫn chứng không bao phủ đúng dòng nguồn đã chọn.")
        remap = {
            source_id: "g2-msn-annual-" + hashlib.sha256(
                f"{record_id}\0{source_id}".encode("utf-8")
            ).hexdigest()
            for source_id in expected_ids
        }
        scoped_receipts: list[EvidenceReceipt] = []
        for source_id in sorted(expected_ids):
            item = raw_receipts_by_id[source_id]
            canonical_evidence = source_evidence_by_id[source_id]
            metadata = dict(item.get("metadata") or {})
            metadata.update({
                "source_evidence_id": source_id,
                "document_version_id": str((canonical_row.get("_source_document") or {}).get("source_version_id") or ""),
                "canonical_record_id": record_id,
                "test_business_code": code,
                "test_manifest_sha256": str(snapshot.get("manifest_sha256") or "").lower(),
                "g2_test_snapshot": True,
                "g2_source_scoped_evidence_id": remap[source_id],
                "worker_verified_msn_annual_total": projection,
                "source_excerpt": str(canonical_evidence.get("excerpt_raw") or ""),
                "ticker": "MSN",
                "reporting_scope": "consolidated",
                "source_report_year": "2025",
                "period_kind": "annual",
                "source_unit_label": projection.get("source_unit_label"),
            })
            source_file = str((canonical_row.get("_source_document") or {}).get("source_file") or "")
            if source_file:
                metadata["source_file"] = PureWindowsPath(source_file).name or Path(source_file).name
            for source_key, target_key in (
                ("physical_page_start", "physical_page_start"),
                ("physical_page_end", "physical_page_end"),
                ("page_number_scheme", "page_number_scheme"),
                ("line_start", "line_start"), ("line_end", "line_end"),
            ):
                value = canonical_evidence.get(source_key)
                if value is None and source_key.startswith("physical_page"):
                    value = canonical_evidence.get(source_key.replace("physical_", ""))
                if value is not None:
                    metadata[target_key] = value
            scoped_receipts.append(EvidenceReceipt(
                evidence_id=remap[source_id],
                source_type="reviewed_canonical_evidence",
                source_ref=str(item.get("source_ref") or ""),
                claim_scope=record_id,
                metadata=metadata,
            ))

        def remap_evidence_ids(value: Any, *, field: str = "") -> Any:
            if isinstance(value, dict):
                converted = {}
                for key, nested in value.items():
                    if key == "source_lineage_evidence_ids":
                        converted[key] = nested
                    elif key.endswith("evidence_ids") and isinstance(nested, (list, tuple)):
                        if any(str(raw_id) not in remap for raw_id in nested):
                            raise ValueError("msn_annual_nested_evidence_scope_invalid")
                        converted[key] = [remap[str(raw_id)] for raw_id in nested]
                    elif key.endswith("evidence_id") and isinstance(nested, str):
                        if nested not in remap:
                            raise ValueError("msn_annual_nested_evidence_scope_invalid")
                        converted[key] = remap[nested]
                    else:
                        converted[key] = remap_evidence_ids(nested, field=key)
                return converted
            if isinstance(value, list):
                return [remap_evidence_ids(nested, field=field) for nested in value]
            if isinstance(value, tuple):
                return tuple(remap_evidence_ids(nested, field=field) for nested in value)
            return value

        try:
            claim = remap_evidence_ids(dict(raw_claim))
        except (KeyError, TypeError, ValueError):
            return _unavailable("g2_msn_annual_evidence_binding_invalid", "Dẫn chứng không khớp dòng năm đã chọn.")
        claim.update({
            "obligation_id": obligation.obligation_id,
            "claim_scope": record_id,
            "concept_id": "g2_source_annual_total",
            "value": (projection.get("amount") or {}).get("value"),
            "unit": projection.get("source_unit_label"),
            "currency": (projection.get("amount") or {}).get("currency"),
            "label": str(projection.get("description_raw") or "Annual total"),
            "ticker": "MSN",
            "test_business_code": code,
            "test_manifest_sha256": str(snapshot.get("manifest_sha256") or "").lower(),
            "g2_test_snapshot": True,
            "source_document_id": (canonical_row.get("_source_document") or {}).get("id"),
            "source_version_id": (canonical_row.get("_source_document") or {}).get("source_version_id"),
            "source_sha256": (canonical_row.get("_source_document") or {}).get("source_sha256"),
            "reporting_entity_name": (projection.get("reporter") or {}).get("name"),
            "counterparty_id": (projection.get("counterparty") or {}).get("id"),
            "counterparty_name": (projection.get("counterparty") or {}).get("name"),
            "source_reporting_subject_name": (projection.get("reporter") or {}).get("name"),
            "source_counterparty_name": (projection.get("counterparty") or {}).get("name"),
            "source_report_period": "2025",
            "period": "FY",
            "year": 2025,
            "period_kind": "annual",
            "validity_status": "unknown",
            "scope": "consolidated",
            "reporting_period_start": projection.get("reporting_period_start"),
            "reporting_period_end": projection.get("reporting_period_end"),
            "source_time_basis": projection.get("source_time_basis"),
            "source_lineage_evidence_ids": sorted(expected_ids),
            "source_observed_as_of": None,
            "source_known_as_of": None,
            "source_publication_at": None,
            "valid_from": None,
            "valid_to": None,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "complete_source_coverage": False,
            "coverage_status": "partial",
            "g2_msn_annual_total_projection": projection,
        })
        routing = dict(native_answer.get("routing_metadata") or {})
        routing.update({
            "g2_test_snapshot": True,
            "test_corpus_id": _CORPUS_ID,
            "test_unit_key": snapshot.get("unit_key"),
            "test_business_code": code,
            "test_source_document_id": query.get("document_id"),
            "snapshot_lifecycle": "staged",
            "is_active": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "source_known_as_of": None,
            "source_publication_at": None,
            "source_observed_as_of": None,
            "complete_source_coverage": False,
            "coverage_status": "partial",
            "reporting_scope": "consolidated",
            "source_report_period": "2025",
            "source_time_basis": projection.get("source_time_basis"),
            "native_database_used": output.get("native_database_used"),
            "b35_entrypoint_sha256": output.get("entrypoint_sha256"),
            "review_snapshot_as_of": (native_answer.get("routing_metadata") or {}).get("review_snapshot_as_of"),
        })
        return Answer(
            state="partial",
            text=str(native_answer.get("text") or ""),
            capability_id="document_explanation",
            claims=(claim,),
            evidence=tuple(scoped_receipts),
            degradation="g2_msn_annual_reported_total_only",
            routing_metadata=routing,
        )

    def _adapt_tc10_answer(
        self, native_answer: dict[str, Any], raw_claim: dict[str, Any], *,
        snapshot: dict[str, Any], query: dict[str, Any], output: dict[str, Any],
    ) -> Answer:
        """Preserve the tickerless Native transaction while exposing its HPG UI partition."""
        manifest = snapshot.get("manifest") if isinstance(snapshot.get("manifest"), dict) else {}
        canonical = canonical_from_snapshot(snapshot)
        if canonical is None:
            return _unavailable("g2_transaction_canonical_envelope_invalid", "Giao dịch không khớp bản nguồn đã ghim.")
        try:
            from ai_chat.infrastructure.g2_ui_snapshot_native_worker import _bind_typed_transaction_native_claims

            bound_claims = _bind_typed_transaction_native_claims(
                native_answer, canonical, query, manifest,
            )
        except (TypeError, ValueError, KeyError):
            return _unavailable("g2_transaction_canonical_binding_invalid", "Giao dịch không khớp bản nguồn đã ghim.")
        if len(bound_claims) != 1:
            return _unavailable("g2_transaction_claim_invalid", "Nguồn không trả về đúng một giao dịch đã chọn.")
        claim = dict(bound_claims[0])
        record_id = str(claim.get("canonical_record_id") or "")
        claim_ids = claim.get("evidence_ids") or []
        raw_receipts = native_answer.get("evidence") or []
        if not record_id or not isinstance(claim_ids, (list, tuple)) or not claim_ids:
            return _unavailable("g2_transaction_evidence_invalid", "Dẫn chứng giao dịch không hợp lệ.")
        claim_id_set = {str(value) for value in claim_ids}
        if len(claim_id_set) != len(claim_ids) or not isinstance(raw_receipts, list):
            return _unavailable("g2_transaction_evidence_invalid", "Dẫn chứng giao dịch không hợp lệ.")
        receipts_by_id: dict[str, dict[str, Any]] = {}
        for item in raw_receipts:
            if not isinstance(item, dict):
                return _unavailable("g2_transaction_evidence_invalid", "Dẫn chứng giao dịch không hợp lệ.")
            evidence_id = str(item.get("evidence_id") or "")
            if not evidence_id or evidence_id in receipts_by_id:
                return _unavailable("g2_transaction_evidence_duplicate", "Dẫn chứng giao dịch bị lặp.")
            receipts_by_id[evidence_id] = item
        if set(receipts_by_id) != claim_id_set:
            return _unavailable("g2_transaction_evidence_scope_invalid", "Dẫn chứng không khớp giao dịch nguồn.")
        scoped: list[EvidenceReceipt] = []
        remap: dict[str, str] = {}
        for source_id, item in receipts_by_id.items():
            scoped_id = "g2-transaction-" + hashlib.sha256(
                f"{record_id}\0{source_id}".encode("utf-8")
            ).hexdigest()
            remap[source_id] = scoped_id
            metadata = dict(item.get("metadata") or {})
            metadata.update({
                "source_evidence_id": source_id,
                "canonical_record_id": record_id,
                "test_business_code": "TC10",
                "ui_partition_ticker": "HPG",
                "native_source_ticker": None,
                "test_manifest_sha256": str(snapshot.get("manifest_sha256") or "").lower(),
                "source_observed_event_date": str(claim.get("event_date") or ""),
                "g2_test_snapshot": True,
                "g2_source_scoped_evidence_id": scoped_id,
            })
            scoped.append(EvidenceReceipt(
                evidence_id=scoped_id,
                source_type="reviewed_canonical_evidence",
                source_ref=str(item.get("source_ref") or ""),
                claim_scope=record_id,
                metadata=metadata,
            ))

        def remap_ids(value: Any) -> Any:
            if isinstance(value, dict):
                converted = {}
                for key, item in value.items():
                    if key.endswith("evidence_ids") and isinstance(item, (list, tuple)):
                        converted[key] = [remap[str(raw)] for raw in item if str(raw) in remap]
                    elif key.endswith("evidence_id") and isinstance(item, str):
                        converted[key] = remap.get(item, item)
                    else:
                        converted[key] = remap_ids(item)
                return converted
            if isinstance(value, list):
                return [remap_ids(item) for item in value]
            if isinstance(value, tuple):
                return tuple(remap_ids(item) for item in value)
            return value

        claim = remap_ids(claim)
        claim["test_business_code"] = "TC10"
        # This semantic label is assigned only after the native transaction,
        # record identity, and source receipts have been rebound above.
        claim["concept_id"] = "g2_source_disclosed_transaction"
        claim["ui_partition_ticker"] = "HPG"
        claim["native_source_ticker"] = None
        claim["test_manifest_sha256"] = str(snapshot.get("manifest_sha256") or "").lower()
        claim["source_time_basis"] = "source_observed_event_date"
        claim["source_authority_status"] = "NOT_VERIFIED"
        claim["factual_authority_verified"] = False
        claim["source_known_as_of"] = None
        claim["publication_at"] = None
        claim["complete_source_coverage"] = False
        claim["coverage_status"] = "partial"
        routing = dict(native_answer.get("routing_metadata") or {})
        routing.update({
            "g2_test_snapshot": True,
            "test_corpus_id": _CORPUS_ID,
            "test_unit_key": snapshot.get("unit_key"),
            "test_business_code": "TC10",
            "test_source_document_id": query.get("document_id"),
            "ui_partition_ticker": "HPG",
            "native_source_ticker": None,
            "snapshot_lifecycle": "staged",
            "is_active": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "source_known_as_of": None,
            "publication_at": None,
            "complete_source_coverage": False,
            "coverage_status": "partial",
            "source_observed_as_of": "2020-03-16",
            "source_time_basis": "source_observed_event_date",
            "native_database_used": output.get("native_database_used"),
            "b35_entrypoint_sha256": output.get("entrypoint_sha256"),
        })
        return Answer(
            state="partial",
            text=str(native_answer.get("text") or ""),
            capability_id="document_explanation",
            claims=(claim,),
            evidence=tuple(scoped),
            degradation="g2_selected_transaction_only",
            routing_metadata=routing,
        )
