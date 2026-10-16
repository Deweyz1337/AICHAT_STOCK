"""Fail-closed selection for exact, inactive G2 chat query envelopes."""

from __future__ import annotations

import base64
from datetime import date
import hashlib
import json
import re
import unicodedata
from typing import Any

from ai_chat.infrastructure.ts05_policy_chat_contract import (
    canonical_packet_supports_ts05,
    is_policy_assertion_question,
    is_ts05_assertion_query,
)
from ai_chat.infrastructure.qt06_source_role_chat_contract import (
    canonical_packet_matches_source_role,
    has_out_of_scope_time_or_population,
    is_source_role_question,
    query_matches_source_role,
    rule_details as qt06_rule_details,
)
from ai_chat.infrastructure.qt07_pair_chat_contract import (
    canonical_packet_supports_pair,
    is_source_pair_question,
    query_matches_source_pair,
    rule_details as qt07_rule_details,
)


def fold_text(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"}).casefold()
    plain = "".join(c for c in unicodedata.normalize("NFD", translated) if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def explicit_day(text: str) -> str | None:
    for pattern, transform in (
        (r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)", lambda m: (m[1], m[2], m[3])),
        (r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)", lambda m: (m[3], m[2], m[1])),
    ):
        match = re.search(pattern, str(text or ""))
        if match:
            year, month, day = transform(match)
            try:
                return date(int(year), int(month), int(day)).isoformat()
            except ValueError:
                return None
    return None


def canonical_from_snapshot(snapshot: object) -> dict[str, Any] | None:
    """Decode only the importer's pinned canonical envelope, without mutating it."""
    if not isinstance(snapshot, dict):
        return None
    envelope = snapshot.get("canonical")
    manifest = snapshot.get("manifest")
    if not isinstance(envelope, dict) or set(envelope) != {"base64", "sha256"}:
        return None
    if not isinstance(manifest, dict):
        return None
    artifacts = manifest.get("artifacts") if isinstance(manifest.get("artifacts"), dict) else {}
    artifact = artifacts.get("canonical") if isinstance(artifacts.get("canonical"), dict) else {}
    envelope_digest = str(envelope.get("sha256") or "").lower()
    artifact_digest = str(artifact.get("sha256") or "").lower()
    if (
        not re.fullmatch(r"[0-9a-f]{64}", envelope_digest)
        or envelope_digest != artifact_digest
        or not isinstance(envelope.get("base64"), str)
    ):
        return None
    try:
        raw = base64.b64decode(envelope["base64"], validate=True)
    except (ValueError, TypeError):
        return None
    if hashlib.sha256(raw).hexdigest() != envelope_digest:
        return None
    try:
        canonical = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return canonical if isinstance(canonical, dict) else None


def _contains_name(text: str, name: str) -> bool:
    words = fold_text(name)
    if not words:
        return False
    haystack = f" {fold_text(text)} "
    return f" {words} " in haystack


def _entity_names(
    canonical: dict[str, Any], entity_ids: object, *, source_document_id: str | None = None,
) -> tuple[str, ...]:
    wanted = {str(value) for value in entity_ids or () if value}
    if not wanted:
        return ()
    rows = [item for item in canonical.get("entities", [])
            if isinstance(item, dict) and str(item.get("id") or "") in wanted]
    if len({str(item.get("id") or "") for item in rows}) != len(wanted):
        return ()
    evidence_by_id: dict[str, list[dict[str, Any]]] = {}
    for evidence in canonical.get("evidences", []):
        if isinstance(evidence, dict) and evidence.get("id"):
            evidence_by_id.setdefault(str(evidence["id"]), []).append(evidence)
    names: list[str] = []
    for entity in rows:
        display_name = str(entity.get("display_name") or entity.get("name_raw") or "").strip()
        if display_name:
            names.append(display_name)
        # Add only a quoted alias observed in this exact source document and
        # linked to the entity's own name evidence. This supports source-local
        # labels such as a parenthetical bank name without mutating canonical
        # aliases or creating a cross-document/global identity mapping.
        field_evidence = entity.get("field_evidence") if isinstance(entity.get("field_evidence"), dict) else {}
        name_evidence_ids = tuple(dict.fromkeys(
            str(value)
            for field in ("display_name", "name_raw")
            for value in field_evidence.get(field, ())
            if value
        ))
        for evidence_id in name_evidence_ids:
            evidence_rows = evidence_by_id.get(evidence_id, ())
            if len(evidence_rows) != 1:
                continue
            evidence = evidence_rows[0]
            excerpt = str(evidence.get("excerpt_raw") or "")
            if (
                evidence.get("record_type") != "evidence"
                or evidence.get("content_status") != "source_observed"
                or evidence.get("publication_status") != "report_only"
                or (source_document_id and str(evidence.get("source_document_id") or "") != source_document_id)
                or not excerpt
                or not _contains_name(excerpt, display_name)
            ):
                continue
            for match in re.finditer(r"\(\s*[“\"‘']([^”\"’']+)[”\"’']\s*\)", excerpt):
                alias = match.group(1).strip()
                if alias and fold_text(alias) != fold_text(display_name):
                    names.append(alias)
    return tuple(dict.fromkeys(names))


def _target_names(
    snapshot: dict[str, Any], query: dict[str, Any], *, canonical: dict[str, Any] | None = None,
) -> tuple[str, ...]:
    manifest = snapshot.get("manifest") if isinstance(snapshot.get("manifest"), dict) else {}
    canonical = canonical if canonical is not None else canonical_from_snapshot(snapshot)
    if canonical is None:
        return ()
    direct = [query.get(key) for key in ("counterparty_name", "object_name") if query.get(key)]
    direct.extend(_entity_names(
        canonical,
        query.get("object_entity_ids"),
        source_document_id=str(query.get("document_id") or "") or None,
    ))
    if direct:
        return tuple(dict.fromkeys(str(value).strip() for value in direct if str(value).strip()))
    if query.get("object_entity_ids"):
        return _entity_names(
            canonical,
            query.get("object_entity_ids"),
            source_document_id=str(query.get("document_id") or "") or None,
        )
    if str(query.get("business_code") or "").upper() == "QT03":
        selected = {str(value) for value in manifest.get("selected_record_ids") or () if value}
        assertions = [item for item in canonical.get("assertions", [])
                      if isinstance(item, dict) and str(item.get("id") or "") in selected]
        if len(selected) == 1 and len(assertions) == 1:
            return _entity_names(canonical, (assertions[0].get("object_id"),))
    return ()


def _unsupported_request(code: str, text: str, query: dict[str, Any], operation: str, fetch_all: bool) -> bool:
    folded = fold_text(text)
    if not folded or operation not in {"lookup", "list", "complete_set"}:
        return True
    current_markers = ("hien tai", "hien nay", "bay gio", "den nay", "moi nhat", "current", "currently", "today", "latest", "now")
    cutoff_markers = ("known as of", "as known", "published as of", "knowledge cutoff", "tinh den ngay", "duoc biet den", "cong bo den")
    if any(marker in folded for marker in (*current_markers, *cutoff_markers)):
        return True
    count_markers = ("bao nhieu cong ty", "bao nhieu thanh vien", "so luong", "how many", "count", "total")
    if code in {"QT03", "QT04", "SH01", "SH02"} and any(m in folded for m in count_markers):
        return True
    if code in {"QT03", "SH01", "SH02"} and (fetch_all or operation == "complete_set"):
        source_table_frame = any(m in folded for m in (
            "theo bang", "theo bao cao", "bao cao thuong nien", "annual report",
            "according to the table", "in the source table", "consolidated report",
        ))
        explicit_population = any(m in folded for m in ("toan bo", "day du", "tat ca", "complete list", "all subsidiaries", "entire roster"))
        if not source_table_frame or explicit_population:
            return True
    if operation in {"set_intersection", "set_difference", "count", "count_compare", "ranking", "sum", "aggregate"}:
        return True
    if code == "QT03":
        return explicit_day(text) is not None or not ("2025" in folded and any(m in folded for m in ("bao cao thuong nien", "annual report", "nam 2025")))
    if code == "QT04":
        if any(m in folded for m in (
            "tai ngay", "appointed", "appointment", "bo nhiem", "duoc bo nhiem",
            "tenure", "nhiem ky", "duong nhiem", "ngay bat dau giu chuc vu",
        )):
            return True
        if "dieu le" not in folded and "charter" not in folded:
            return True
        if "2024" not in folded and explicit_day(text) != "2024-04-11":
            return True
    if code == "CN03":
        if explicit_day(text) != "2025-12-31" or not all(m in folded for m in ("hop nhat", "ung truoc", "ngan han")):
            return True
        if any(m in folded for m in ("phai tra", "khoan vay", "da thanh toan", "da thu", "usd", "eur", "dollar")):
            return True
    if code == "TC10":
        if explicit_day(text) != "2020-03-16" or not any(m in folded for m in ("chuyen", "tai tro", "grant", "transfer")):
            return True
        if any(m in folded for m in (
            "rieng phap nhan", "phap nhan cong ty", "legal entity only",
            "only the legal entity", "company legal entity only",
        )):
            return True
        if any(m in folded for m in ("hoan tra", "hoan lai", "khoan vay", "duoc thu hoi", "repayment terms", "refundable")):
            return True
    if code in {"SH01", "SH02", "SH05"}:
        expected_day = str(query.get("observed_as_of") or query.get("as_of") or "")
        if expected_day and explicit_day(text) != expected_day:
            return True
        if "rieng" in folded or "separate" in folded:
            return True
        if code == "SH05" and not any(m in folded for m in ("kiem soat gian tiep", "duong di kiem soat", "control path", "indirect control")):
            return True
    return False


def _sh01_coverage_template(query: dict[str, Any]) -> bool:
    return bool(
        isinstance(query, dict)
        and query.get("business_code") == "SH01"
        and query.get("predicate") == "HAS_SUBSIDIARY"
        and query.get("operation") == "lookup"
        and query.get("fetch_all") is False
        and query.get("source_observation_mode") == "source_disclosed_point"
    )


def _sh01_coverage_question_supported(
    text: str, *, operation: str, fetch_all: bool, expected_day: str,
) -> bool:
    folded = fold_text(text)
    if not folded or not expected_day or explicit_day(text) != expected_day:
        return False
    if any(marker in folded for marker in (
        "hien tai", "hien nay", "bay gio", "den nay", "moi nhat", "current",
        "currently", "today", "latest", "now", "known as of", "as known",
        "published as of", "knowledge cutoff", "tinh den ngay", "duoc biet den",
        "cong bo den", "trong giai doan", "lien tuc", "tu ngay", "ke tu",
        "den nam", "between ", "since ", "until ", "toan tap doan", "tap doan",
        "group-wide", "entire group", "group perimeter",
    )):
        return False
    table_frame = any(marker in folded for marker in (
        "theo bang", "trong bang", "bang cong ty con", "bao cao fpt telecom",
        "according to the table", "in the table", "source table", "table in the report",
    ))
    if not table_frame or not ("fox" in folded or "fpt telecom" in folded):
        return False
    if operation == "count":
        return not fetch_all and any(marker in folded for marker in (
            "bao nhieu", "so luong", "how many", "count", "number of",
        ))
    if operation in {"list", "complete_set"}:
        return fetch_all and any(marker in folded for marker in (
            "liet ke day du", "danh sach day du", "toan bo trong bang",
            "complete list", "full list", "list all",
        ))
    return False


def _sh01_selected_child_names(snapshot: dict[str, Any], query: dict[str, Any]) -> tuple[str, ...]:
    manifest = snapshot.get("manifest") if isinstance(snapshot.get("manifest"), dict) else {}
    canonical = canonical_from_snapshot(snapshot)
    if canonical is None:
        return ()
    selected = {str(value) for value in manifest.get("selected_record_ids") or () if value}
    assertions = [item for item in canonical.get("assertions", ())
                  if isinstance(item, dict) and str(item.get("id") or "") in selected]
    object_ids = {str(item.get("object_id") or "") for item in assertions if item.get("object_id")}
    return tuple(dict.fromkeys(
        name for name in _entity_names(
            canonical, object_ids,
            source_document_id=str(query.get("document_id") or "") or None,
        ) if name
    ))


def select_exact_snapshot_candidate(
    candidates: tuple[tuple[dict[str, Any], dict[str, Any]], ...] | list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    business_code: str,
    ui_partition: str,
    text: str,
    operation: str,
    fetch_all: bool,
    requested_tickers: tuple[str, ...] = (),
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Select one exact approved envelope, never the first match by code.

    Each pair is (allowlist rule, DB-loaded snapshot). The snapshot has already
    passed lifecycle, envelope SHA, component pins, and review-bundle checks.
    This selector adds only request-to-template binding; it is not source proof.
    """
    code = str(business_code or "").upper()
    partition = str(ui_partition or "").upper()
    if code not in {"QT03", "QT04", "CN01", "CN03", "TC10", "SH01", "SH02", "SH04", "SH05", "TS05", "QT06", "QT07", "CN06"} or not partition:
        return None
    if code in {"QT06", "QT07", "CN06"} and (operation != "lookup" or fetch_all):
        return None
    if code == "TS05" and (operation != "lookup" or fetch_all):
        return None
    symbols = tuple(dict.fromkeys(str(v).upper() for v in requested_tickers if v))
    allowed_symbols = {partition}
    if code in {"SH01", "SH05"}:
        allowed_symbols.add("FPT")  # a source-named operator/controller, not the source partition
    if symbols and (partition not in symbols or not set(symbols).issubset(allowed_symbols)):
        return None
    normalized = fold_text(text)
    if not normalized:
        return None
    if code == "SH04" and not _sh04_visual_question_supported(
        text, operation=operation, fetch_all=fetch_all, partition=partition,
    ):
        return None
    if code == "SH01" and any(marker in normalized for marker in (
        "hien tai", "hien nay", "bay gio", "den nay", "moi nhat", "current",
        "currently", "today", "latest", "now", "known as of", "as known",
        "published as of", "knowledge cutoff", "tinh den ngay", "duoc biet den",
        "cong bo den", "trong giai doan", "lien tuc", "tu ngay", "ke tu",
        "den nam", "between ", "since ", "until ",
    )):
        return None
    ftel20_candidate = any(
        isinstance(rule, dict)
        and rule.get("g2_ftel20_conditional_related_party_balance") is True
        for rule, _snapshot in candidates
    )
    if (
        code not in {"SH01", "TS05", "QT06", "QT07", "CN06"}
        and not ftel20_candidate
        and _unsupported_request(code, text, {}, operation, fetch_all)
    ):
        return None
    matches: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for rule, snapshot in candidates:
        if not isinstance(rule, dict) or not isinstance(snapshot, dict):
            continue
        manifest = snapshot.get("manifest") if isinstance(snapshot.get("manifest"), dict) else {}
        canonical = canonical_from_snapshot(snapshot)
        if canonical is None:
            continue
        if (
            str(rule.get("ticker") or "").upper() != partition
            or code not in tuple(str(v) for v in rule.get("business_codes") or ())
            or str(snapshot.get("manifest_sha256") or "").lower() != str(rule.get("sha256") or "").lower()
            or str(manifest.get("ticker") or "").upper() != partition
            or tuple(manifest.get("business_codes") or ()) != tuple(rule.get("business_codes") or ())
            or manifest.get("native_ticker") != rule.get("native_ticker")
        ):
            continue
        if code == "TS05" and not is_policy_assertion_question(
            text, rule, tickers=symbols,
        ):
            continue
        if code == "CN06":
            if rule.get("g2_cn06_asset_allowance_chat") is not True:
                continue
            try:
                from ai_chat.infrastructure.cn06_asset_allowance_chat_contract import (
                    load_packet_for_rule,
                    validate_exact_caller_question,
                )

                packet = load_packet_for_rule(rule)
                validate_exact_caller_question(
                    packet,
                    text=text,
                    entities=symbols,
                    operation=operation,
                    fetch_all=fetch_all,
                )
            except (ImportError, TypeError, ValueError):
                continue
            if (
                manifest != packet.manifest
                or canonical != packet.source_canonical
                or str(snapshot.get("manifest_sha256") or "").lower() != str(rule.get("sha256") or "").lower()
                or tuple(str(value) for value in manifest.get("selected_record_ids") or ())
                   != tuple(str(value) for value in rule.get("selected_record_ids") or ())
            ):
                continue
        if code == "QT06":
            details = qt06_rule_details(rule)
            canonical_envelope = snapshot.get("canonical") if isinstance(snapshot.get("canonical"), dict) else {}
            artifacts = manifest.get("artifacts") if isinstance(manifest.get("artifacts"), dict) else {}
            canonical_artifact = artifacts.get("canonical") if isinstance(artifacts.get("canonical"), dict) else {}
            if (
                details is None
                or details["ui_partition_ticker"] != partition
                or str(canonical_envelope.get("sha256") or "").lower() != details["canonical_sha256"]
                or str(canonical_artifact.get("sha256") or "").lower() != details["canonical_sha256"]
                or tuple(str(value) for value in manifest.get("selected_record_ids", ()) if value)
                   != details["selected_record_id"]
                or manifest.get("source_role_rule") != rule.get("source_role_rule")
                or not is_source_role_question(text, rule)
                or has_out_of_scope_time_or_population(text)
                or not canonical_packet_matches_source_role(canonical, rule)
            ):
                continue
        if code == "QT07":
            details = qt07_rule_details(manifest, rule)
            canonical_envelope = snapshot.get("canonical") if isinstance(snapshot.get("canonical"), dict) else {}
            artifacts = manifest.get("artifacts") if isinstance(manifest.get("artifacts"), dict) else {}
            canonical_artifact = artifacts.get("canonical") if isinstance(artifacts.get("canonical"), dict) else {}
            if (
                details is None
                or details["manifest_filename"] != str(rule.get("filename") or "")
                or details["ui_partition_ticker"] != partition
                or str(canonical_envelope.get("sha256") or "").lower() != details["canonical_sha256"]
                or str(canonical_artifact.get("sha256") or "").lower() != details["canonical_sha256"]
                or not canonical_packet_supports_pair(canonical, manifest, rule)
                or not is_source_pair_question(
                    text, manifest, rule, operation=operation,
                    fetch_all=fetch_all, requested_tickers=symbols,
                )
            ):
                continue
        templates = snapshot.get("query_templates")
        if not isinstance(templates, list) or len(templates) != 1 or not isinstance(templates[0], dict):
            continue
        query = templates[0]
        if query.get("business_code") != code:
            continue
        if rule.get("g2_ftel20_conditional_related_party_balance") is True:
            if code not in {"CN01", "CN03"} or partition != str(rule.get("ticker") or "").upper():
                continue
            try:
                from ai_chat.infrastructure.ftel20_chat_contract import resolve_exact_caller

                _helper, _packet, unit = resolve_exact_caller(
                    text,
                    requested_tickers=symbols,
                    operation=operation,
                    fetch_all=fetch_all,
                    requested_date=explicit_day(text),
                    observed_as_of=explicit_day(text),
                    requested_scope="consolidated" if "consolidated" in normalized or "hop nhat" in normalized else None,
                )
            except (ImportError, TypeError, ValueError):
                continue
            source = snapshot.get("manifest_source") if isinstance(snapshot.get("manifest_source"), dict) else {}
            selected_ids = tuple(str(value) for value in manifest.get("selected_record_ids") or () if value)
            approved_ids = tuple(str(value) for value in rule.get("selected_record_ids") or () if value)
            selected_balance = manifest.get("selected_balance_contract")
            if (
                manifest != unit.manifest
                or query != unit.query
                or manifest.get("queries") != [unit.query]
                or unit.entry.get("unit_key") != rule.get("unit_key")
                or str(snapshot.get("manifest_sha256") or "").lower() != str(rule.get("sha256") or "").lower()
                or str(source.get("filename") or "") != str(rule.get("filename") or "")
                or str(source.get("sha256") or "").lower() != str(rule.get("sha256") or "").lower()
                or query.get("business_code") != code
                or query.get("record_type") != "balance"
                or query.get("balance_type") != rule.get("balance_type")
                or query.get("ticker") != str(rule.get("ticker") or "").upper()
                or query.get("native_ticker") not in (None, str(rule.get("native_ticker") or "").upper())
                or not query.get("as_of")
                or query.get("as_of") != explicit_day(text)
                or query.get("observed_as_of") not in (None, "")
                or query.get("operation") != "lookup"
                or query.get("fetch_all") is not False
                or query.get("counterparty_scope") != rule.get("counterparty_scope")
                or rule.get("counterparty_scope") != "unresolved"
                or rule.get("query_join_eligibility") != "not_eligible_unresolved"
                or selected_ids != approved_ids
                or len(selected_ids) != 1
                or not isinstance(selected_balance, dict)
                or selected_balance.get("record_id") != selected_ids[0]
                or selected_balance.get("business_code") != code
                or selected_balance.get("balance_type") != rule.get("balance_type")
                or selected_balance.get("as_of") != query.get("as_of")
                or selected_balance.get("counterparty_scope") != rule.get("counterparty_scope")
                or selected_balance.get("query_join_eligibility") != rule.get("query_join_eligibility")
                or selected_balance.get("direction_status") != "accounting_role_only"
            ):
                continue
            matches.append((rule, snapshot))
            continue
        if code == "CN06" and (
            query != manifest.get("queries", [{}])[0]
            or query.get("record_type") != "balance"
            or query.get("balance_type") != "impairment_allowance"
            or query.get("ticker") != "MSN"
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or query.get("unit") != "VND Million"
        ):
            continue
        if code == "QT06" and not query_matches_source_role(query, rule):
            continue
        if code == "QT07" and not query_matches_source_pair(query, manifest, rule):
            continue
        if code == "TS05":
            document_ids = {
                str(item.get("id") or "") for item in canonical.get("documents", ())
                if isinstance(item, dict) and item.get("id")
            }
            selected_ids = tuple(
                str(value) for value in manifest.get("selected_record_ids") or () if value
            )
            selected_assertions = [
                item for item in canonical.get("assertions", ())
                if isinstance(item, dict) and str(item.get("id") or "") in set(selected_ids)
            ]
            if (
                not is_ts05_assertion_query(
                    query, policy_rule=rule, document_ids=document_ids,
                )
                or len(selected_ids) != 1
                or len(selected_assertions) != 1
                or not canonical_packet_supports_ts05(
                    canonical, query, policy_rule=rule,
                    selected_record_ids=selected_ids,
                )
            ):
                continue
        source_table_operation = str(manifest.get("source_table_query_operation") or "")
        if code == "SH01" and source_table_operation in {"count", "list"}:
            if (
                not _sh01_coverage_template(query)
                or not _sh01_coverage_question_supported(
                    text, operation=operation, fetch_all=fetch_all,
                    expected_day=str(query.get("observed_as_of") or query.get("as_of") or ""),
                )
                or (source_table_operation == "count" and operation != "count")
                or (source_table_operation == "list" and operation not in {"list", "complete_set"})
                or len(tuple(manifest.get("selected_record_ids") or ())) != 6
                or query.get("object_entity_ids") is not None
                or query.get("object_name") not in (None, "")
            ):
                continue
            if any(_contains_name(text, name) for name in _sh01_selected_child_names(snapshot, query)):
                continue
        else:
            if query.get("operation") != "lookup" or query.get("fetch_all") is not False:
                continue
            if operation not in {"lookup", "list", "complete_set"}:
                continue
            if code == "SH01" and _unsupported_request(code, text, query, operation, fetch_all):
                continue
        day = str(query.get("observed_as_of") or query.get("as_of") or "")
        request_day = explicit_day(text)
        if day and request_day != day:
            continue
        if not day and request_day is not None and code in {"QT03", "QT04"}:
            # QT04 may cite a charter document date only, never a role date.
            if code != "QT04" or not ("dieu le" in normalized or "charter" in normalized) or request_day != "2024-04-11":
                continue
        if code == "QT03" and ("2025" not in normalized or not any(m in normalized for m in ("ban kiem soat", "supervisory board"))):
            continue
        if code == "QT04" and not ("dieu le" in normalized or "charter" in normalized):
            continue
        if (
            code in {"CN03", "SH01", "SH02", "SH05"}
            and not any(m in normalized for m in ("hop nhat", "bao cao hop nhat", "bctc hop nhat", "consolidated", "bao cao", "report"))
            and not (code == "SH01" and source_table_operation in {"count", "list"} and "bang" in normalized)
        ):
            continue
        if code == "CN03" and (
            query.get("record_type") != "balance"
            or query.get("balance_type") != "advance_paid"
            or query.get("maturity_bucket") != "current"
            or query.get("as_of") != "2025-12-31"
        ):
            continue
        if code == "CN03":
            party_words = fold_text(str(query.get("counterparty_name") or ""))
            issuer_words = fold_text(str(query.get("subject_name") or partition))
            if party_words and issuer_words and re.search(
                rf"\bcua\s+{re.escape(party_words)}\b.{{0,120}}?\bdoi\s+voi\s+{re.escape(issuer_words)}\b",
                normalized,
            ):
                continue
        if code == "TC10" and (query.get("record_type") != "transaction" or query.get("transaction_type") != "grant_or_other_funding" or query.get("as_of") != "2020-03-16"):
            continue
        if code == "TC10":
            subject = str(query.get("subject_name") or "")
            target = str(query.get("object_name") or "")
            subject_at = normalized.find(fold_text(subject)) if subject else -1
            target_at = normalized.find(fold_text(target)) if target else -1
            transfer_positions = [normalized.find(term) for term in ("chuyen", "transfer", "tai tro", "funding", "grant")]
            transfer_at = min((position for position in transfer_positions if position >= 0), default=-1)
            if subject_at < 0 or target_at < 0 or transfer_at < subject_at or target_at < transfer_at:
                continue
        if code == "SH04":
            subject_name = str(query.get("subject_name") or "").strip()
            object_name = str(query.get("object_name") or "").strip()
            folded_text = fold_text(text)
            folded_subject = fold_text(subject_name)
            folded_object = fold_text(object_name)
            subject_at = folded_text.find(folded_subject) if folded_subject else -1
            object_at = folded_text.find(folded_object) if folded_object else -1
            if (
                query.get("predicate") != "HOLDS_EQUITY_IN"
                or query.get("ticker") is not None
                or query.get("direction") != "forward"
                or query.get("record_type") != "assertion"
                or query.get("source_scope_kind") != "root_reviewed_visual_source"
                or query.get("physical_pdf_page_1_based") != 146
                or day != "2025-12-31"
                or request_day != day
                or len(tuple(manifest.get("selected_record_ids") or ())) != 1
                or subject_at < 0 or object_at <= subject_at
                or not _contains_name(text, subject_name)
                or not _contains_name(text, object_name)
                or str(query.get("equity_percent") or "") == ""
            ):
                continue
        if code == "SH05" and (
            query.get("record_type") != "derived_result"
            or query.get("rule_id") != "INDIRECT_CONTROL_PATH"
            or not manifest.get("selected_query_result_ids")
            or not manifest.get("selected_record_ids")
        ):
            continue
        targets = _target_names(snapshot, query, canonical=canonical)
        if code != "TS05" and targets and not any(_contains_name(text, name) for name in targets):
            continue
        # A template with a named object cannot be used for a generic set query.
        if not targets and query.get("object_entity_ids"):
            continue
        if code == "SH05":
            subject_ids = query.get("subject_entity_ids") or ()
            subject_names = _entity_names(
                canonical,
                subject_ids,
                source_document_id=str(query.get("document_id") or "") or None,
            )
            if not subject_names or not any(_contains_name(text, name) for name in subject_names):
                continue
            if "fox" not in normalized or "fpt corporation" not in normalized:
                continue
        matches.append((rule, snapshot))
    # Prefer a source-bound named target when the request itself names one.
    # A generic roster/table envelope may also contain that same row, but it
    # must not make a person-specific lookup ambiguous or silently answer with
    # a broader query template.
    targeted_matches = [
        pair for pair in matches
        if _target_names(
            pair[1],
            (pair[1].get("query_templates") or [{}])[0],
        )
    ]
    if targeted_matches:
        matches = targeted_matches
    return matches[0] if len(matches) == 1 else None
def _sh04_visual_question_supported(
    text: str, *, operation: str, fetch_all: bool, partition: str,
) -> bool:
    """Bound one named, forward visual percentage lookup to the MHT review set."""
    if partition != "MHT" or operation != "lookup" or fetch_all:
        return False
    folded = fold_text(text)
    if not folded or explicit_day(text) != "2025-12-31":
        return False
    if not any(term in folded for term in ("nam giu", "so huu", "holds", "holding", "equity stake")):
        return False
    if not any(term in folded for term in ("bao nhieu phan tram", "phan tram", "percentage", "%")):
        return False
    refused = (
        "hien tai", "hien nay", "bay gio", "den nay", "moi nhat", "current", "currently", "today", "latest", "now",
        "known as of", "published as of", "knowledge cutoff", "tinh den", "duoc biet den", "cong bo den",
        "toan bo", "day du", "tat ca", "danh sach", "bao nhieu cong ty", "how many", "count", "complete register", "shareholder register",
        "kiem soat", "control", "quyen bieu quyet", "voting rights", "duong di", "ownership path", "chuoi so huu",
        "truc tiep", "gian tiep", "direct owner", "indirect owner", "cong ty con", "subsidiary", "consolidated chain",
        "co dong cua", "shareholders of", "legal ownership", "quyen so huu phap ly",
    )
    return not any(term in folded for term in refused)
