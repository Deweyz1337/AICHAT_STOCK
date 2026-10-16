"""Flag-gated repository for the isolated, inactive G2 UI test snapshot."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata
import subprocess
import sys
import tempfile
from typing import Any

from django.conf import settings

from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, Obligation
from ai_chat.application.routing import EntityResolver
from ai_chat.infrastructure.graph import DjangoRelationshipKnowledgeRepository
from ai_chat.infrastructure.g2_ui_manifest_registry import (
    approved_manifest_rule, approved_manifest_rule_for_code,
    approved_chat_unit_rule, approved_chat_unit_rules, approved_chat_unit_rules_for_code,
)
from ai_chat.infrastructure.ts05_policy_chat_contract import (
    ts05_runtime_policy_rule_details,
)
from ai_chat.infrastructure.ts05_policy_chat_pipeline import (
    native_ts05_policy_assertion_binding,
    remap_ts05_field_evidence,
)
from ai_chat.infrastructure.qt06_source_role_chat_contract import (
    canonical_packet_matches_source_role,
    query_matches_source_role,
    rule_details as qt06_rule_details,
)
from ai_chat.infrastructure.qt07_pair_chat_contract import (
    bind_native_pair_answer,
    canonical_packet_supports_pair as qt07_canonical_packet_supports_pair,
    rule_details as qt07_rule_details,
)
from ai_chat.infrastructure.g2_ui_new_unit_selection import (
    _entity_names,
    canonical_from_snapshot,
    fold_text,
    select_exact_snapshot_candidate,
)
from ai_chat.infrastructure.g2_ui_pt01_pair_adapter import (
    BUSINESS_CODE as _PT01_CODE,
    RESULT_ID as _PT01_RESULT_ID,
    bind_pt01_common_control,
    select_pt01_pair_candidate,
)
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import KnowledgeDocumentVersion


_CORPUS_ID = "g2-bounded-chat-test-20261005"
_TEST_TICKERS = {"VSH", "FPT", "HPG", "VHM", "FOX", "MSN", "MHT"}
_CODE_BY_PREDICATE = {
    "HAS_BOARD_MEMBER": "QT01",
    "HAS_EXECUTIVE": "QT02",
    "HAS_CHIEF_ACCOUNTANT": "QT05",
    "OPERATES": "TS04",
    "HAS_OVERSIGHT_MEMBER": "QT03",
    "HAS_LEGAL_REPRESENTATIVE": "QT04",
    "HAS_SUBSIDIARY": "SH01",
    "HAS_ASSOCIATE": "SH02",
    "HOLDS_EQUITY_IN": "SH04",
    "INDIRECT_CONTROL_PATH": "SH05",
    "COMMON_CONTROL": "PT01",
    "INVESTS_IN_PROJECT": "TS05",
    "HAS_OTHER_ROLE": "QT06",
    "CONCURRENT_ROLES": "QT07",
}
_UI_PARTITIONS_BY_CODE = {
    "QT03": {"VSH"}, "QT04": {"HPG"}, "CN03": {"VSH"},
    "TC10": {"HPG"}, "SH01": {"FOX"}, "SH02": {"MSN"}, "SH05": {"FOX"}, "PT01": {"FOX"}, "SH04": {"MHT"}, "QT06": {"MHT"}, "QT07": {"MHT"},
    "CN06": {"MSN"},
}
_SOURCE_DAY = "2025-12-31"


def _snapshot_database_alias() -> str:
    """Keep staged G2 test snapshots separate from the live R2 knowledge DB."""

    return str(
        getattr(settings, "AI_CHAT_G2_UI_TEST_DATABASE_ALIAS", knowledge_database_alias())
    )


def _explicit_day(text: str) -> str | None:
    text = str(text or "")
    for pattern, order in (
        (r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)", (1, 2, 3)),
        (r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)", (3, 2, 1)),
    ):
        match = re.search(pattern, text)
        if not match:
            continue
        try:
            return date(*(int(match.group(i)) for i in order)).isoformat()
        except ValueError:
            return None
    return None


def _is_current_request(text: str) -> bool:
    raw = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    folded = "".join(
        char for char in unicodedata.normalize("NFD", raw)
        if unicodedata.category(char) != "Mn"
    )
    return any(marker in folded for marker in (
        "hien nay", "hien tai", "bay gio", "moi nhat",
        "current", "currently", "today", "now",
    ))


def _qt01_temporal_request(text: str) -> bool:
    if _explicit_day(text) or _is_current_request(text):
        return True
    translated = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    folded = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    return any(marker in folded for marker in (
        "ke tu", "tu ngay", "tu nam", "den ngay", "den nam", "trong giai doan",
        "nhiem ky", "lien tuc", "con giu chuc", "duoc bo nhiem", "appointment",
        "tenure", "between ", "since ", "until ",
    ))


def _business_code(obligation: Obligation) -> str | None:
    requirements = obligation.requirements
    if requirements and (
        requirements.qualitative_concept == "g2_cn06_asset_allowance"
        or "g2_cn06_asset_allowance" in requirements.required_concepts
    ):
        return "CN06"
    predicates = set(obligation.relation_predicates)
    if len(predicates) != 1:
        return None
    return _CODE_BY_PREDICATE.get(next(iter(predicates)))


def _ts05_approved_rules() -> tuple[dict[str, Any], ...]:
    """Return only TS05 rules whose source and review values are complete."""
    return tuple(
        rule for rule in approved_chat_unit_rules_for_code(business_code="TS05")
        if isinstance(rule, dict) and ts05_runtime_policy_rule_details(rule) is not None
    )


def _ui_partitions_for_code(code: str | None) -> set[str]:
    if code == "TS05":
        return {
            str(rule.get("ticker") or "").strip().upper()
            for rule in _ts05_approved_rules()
            if str(rule.get("ticker") or "").strip()
        }
    return set(_UI_PARTITIONS_BY_CODE.get(code or "", set()))


def _source_named_auxiliary_tickers(
    candidates: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    text: str,
    partition: str,
    requested: tuple[str, ...],
) -> set[str]:
    """Identify ticker tokens used only inside exact source-named entities.

    A report can name an operating company whose legal name starts with a
    ticker that differs from the report partition (for example FOX's source
    names FPT Telecom). Treat that token as an entity mention only when the
    pinned manifest selects that source entity, the full/prefix name appears
    in the user's clause, and every occurrence of the token is contained in
    that name. A separate ticker mention remains an issuer conflict.
    """
    extras = {str(value).upper() for value in requested if value and str(value).upper() != partition.upper()}
    if not extras or not isinstance(text, str):
        return set()
    text_tokens = fold_text(text).split()
    if not text_tokens:
        return set()
    result: set[str] = set()
    for rule, snapshot in candidates:
        if not isinstance(rule, dict) or not isinstance(snapshot, dict):
            continue
        manifest = snapshot.get("manifest") if isinstance(snapshot.get("manifest"), dict) else {}
        if (
            str(rule.get("ticker") or "").upper() != partition.upper()
            or str(manifest.get("ticker") or "").upper() != partition.upper()
            or str(snapshot.get("manifest_sha256") or "").lower() != str(rule.get("sha256") or "").lower()
        ):
            continue
        queries = manifest.get("queries")
        if not isinstance(queries, list) or len(queries) != 1 or not isinstance(queries[0], dict):
            continue
        query = queries[0]
        canonical = canonical_from_snapshot(snapshot)
        if canonical is None:
            continue
        document_id = str(query.get("document_id") or "")
        document_ids = {
            str(row.get("id") or "")
            for row in canonical.get("documents", ())
            if isinstance(row, dict)
        }
        if not document_id or document_id not in document_ids:
            continue
        entity_ids = [
            str(value)
            for key in ("subject_entity_ids", "object_entity_ids")
            for value in (query.get(key) or ())
            if value
        ]
        selected_ids = {str(value) for value in manifest.get("selected_record_ids", ()) if value}
        for row in canonical.get("assertions", ()):
            if not isinstance(row, dict) or str(row.get("id") or "") not in selected_ids:
                continue
            entity_ids.extend(str(row[key]) for key in ("subject_id", "object_id") if row.get(key))
        source_names = _entity_names(
            canonical,
            tuple(dict.fromkeys(entity_ids)),
            source_document_id=document_id,
        )
        covered_positions: set[int] = set()
        for name in source_names:
            name_tokens = fold_text(name).split()
            # A source name can be shortened in the user's sentence; accept
            # contiguous prefixes of at least two words, each still grounded
            # in the exact pinned canonical entity name.
            for length in range(2, len(name_tokens) + 1):
                prefix = name_tokens[:length]
                for start in range(0, len(text_tokens) - length + 1):
                    if text_tokens[start:start + length] == prefix:
                        covered_positions.update(range(start, start + length))
        for extra in extras:
            symbol_tokens = fold_text(extra).split()
            if len(symbol_tokens) != 1:
                continue
            symbol_positions = {index for index, token in enumerate(text_tokens) if token == symbol_tokens[0]}
            if symbol_positions and symbol_positions.issubset(covered_positions):
                result.add(extra)
    return result


def _qt01_role_specific_request(text: str) -> bool:
    translated = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    folded = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    return any(marker in folded for marker in (
        "chu tich", "vice chairman", "chairman", "chairperson", "pho chu tich",
        "doc lap", "independent director", "general director", "tong giam doc",
    ))


def _qt01_count_request(text: str) -> bool:
    translated = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    folded = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    return re.search(r"\b(?:bao nhieu|so luong|how many|number of|count|total)\b", folded) is not None


def _qt02_raw_role_filter(text: str, code: str) -> str | None:
    if code != "QT02":
        return None
    translated = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    folded = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    deputy_terms = (
        "pho tong giam doc", "pho tgd", "pho ceo", "deputy general director", "deputy ceo",
    )
    has_deputy = any(term in folded for term in deputy_terms)
    # Remove longer deputy phrases before testing general-director markers;
    # otherwise "Phó Tổng giám đốc" also contains "Tổng giám đốc" and gets
    # treated as an ambiguous request for both roles.
    general_text = folded
    for term in deputy_terms:
        general_text = general_text.replace(term, " ")
    has_general = any(term in general_text for term in (
        "tong giam doc", "tgd", "ceo", "chief executive", "general director",
    ))
    if has_deputy and has_general:
        return None
    if has_deputy:
        return "Deputy General Director"
    if has_general:
        return "General Director"
    return None


def _worker_failure_metadata(return_code: int, output: dict[str, Any]) -> dict[str, Any]:
    """Expose only bounded machine diagnostics, never worker logs or payloads."""
    raw_status = str(output.get("status") or "").upper()
    status = raw_status if raw_status in {"ERROR", "REFUSED", "FAIL", "PASS"} else "UNKNOWN"
    raw_code = output.get("code")
    error_code = "worker_status_not_pass"
    if isinstance(raw_code, str):
        candidate = raw_code.strip()
        if re.fullmatch(r"[a-z][a-z0-9_]{0,63}", candidate):
            error_code = candidate
        elif candidate in {
            "AttributeError", "AssertionError", "IndexError", "KeyError",
            "PermissionError", "TypeError", "UnicodeError", "ValueError",
        }:
            error_code = "worker_" + re.sub(r"(?<!^)(?=[A-Z])", "_", candidate).casefold()
        elif candidate:
            error_code = "worker_error_unclassified"
    result = {
        "g2_worker_return_code": int(return_code),
        "g2_worker_status": status,
        "g2_worker_error_code": error_code,
    }
    diagnostic = output.get("diagnostic")
    phase = diagnostic.get("phase") if isinstance(diagnostic, dict) else None
    if phase in {
        "request_input", "snapshot_validation", "canonical_decode", "review_artifacts",
        "human_approval", "entrypoint_pin", "runtime_components", "entrypoint_runtime",
        "component_runtime", "review_admission", "native_execution", "answer_binding",
    }:
        result["g2_worker_error_phase"] = phase
    return result


def _missing(reason: str, text: str, *, diagnostic_metadata: dict[str, Any] | None = None) -> Answer:
    routing_metadata = {
        "g2_test_snapshot": True,
        "coverage_status": "unknown",
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "complete_source_coverage": False,
    }
    if isinstance(diagnostic_metadata, dict):
        for key in (
            "g2_worker_return_code", "g2_worker_status", "g2_worker_error_code",
            "g2_worker_error_phase",
        ):
            if key in diagnostic_metadata:
                routing_metadata[key] = diagnostic_metadata[key]
    return Answer(
        state="insufficient",
        capability_id="relationship_graph",
        text=text,
        degradation=reason,
        routing_metadata=routing_metadata,
    )


def _ts04_source_context_request(
    *, text: str, ticker: str, tenant_key: str, obligation: Obligation,
) -> dict[str, Any]:
    """Preserve the report-context ask without projecting it to source time."""
    requirements = obligation.requirements
    return {
        "tenant_key": tenant_key,
        "ticker": ticker,
        "business_code": "TS04",
        "predicate": "OPERATES",
        "operation": obligation.operation,
        "fetch_all": obligation.fetch_all,
        "entities": list(obligation.entities),
        "reporting_scope": getattr(requirements, "requested_scope", None) if requirements else None,
        "text": str(text),
        "observed_as_of": None,
        "as_of": None,
        "known_as_of": getattr(requirements, "knowledge_as_of", None) if requirements else None,
        "knowledge_cutoff": getattr(requirements, "knowledge_as_of", None) if requirements else None,
        # The adapter validates the 2025 report-context phrase against the
        # original text. Normalized period fields may encode that year as a
        # date and are not source periods for this operation.
        "period": None,
    }


def _bind_new_unit_answer(
    native_answer: dict[str, Any], canonical: dict[str, Any], manifest: dict[str, Any],
    *, code: str, document_id: str, source_version_id: str,
    manifest_sha256: str | None = None,
    policy_rule: dict[str, Any] | None = None,
    source_role_rule: dict[str, Any] | None = None,
    source_canonical_sha256: str | None = None,
    manifest_filename: str | None = None,
) -> tuple[list[dict[str, Any]], tuple[EvidenceReceipt, ...], str | None]:
    """Bind new-unit claims to the exact selected records and original receipts."""
    selected_ids = tuple(str(value) for value in manifest.get("selected_record_ids", ()) if value)
    if not selected_ids or len(selected_ids) != len(set(selected_ids)):
        raise ValueError("new_unit_selected_records_invalid")
    assertions = [item for item in canonical.get("assertions", ())
                  if isinstance(item, dict) and str(item.get("id") or "") in selected_ids]
    by_assertion = {str(item.get("id")): item for item in assertions}
    if set(by_assertion) != set(selected_ids):
        raise ValueError("new_unit_selected_assertions_missing")
    evidence_by_id: dict[str, list[dict[str, Any]]] = {}
    for item in canonical.get("evidences", ()):
        if isinstance(item, dict) and item.get("id"):
            evidence_by_id.setdefault(str(item["id"]), []).append(item)
    raw_receipts = native_answer.get("evidence")
    raw_claims = native_answer.get("claims")
    if not isinstance(raw_receipts, list) or not isinstance(raw_claims, list) or not raw_claims:
        raise ValueError("new_unit_native_answer_shape_invalid")
    receipt_index: dict[tuple[str, str], dict[str, Any]] = {}
    for receipt in raw_receipts:
        if not isinstance(receipt, dict):
            raise ValueError("new_unit_receipt_invalid")
        evidence_id = str(receipt.get("evidence_id") or "")
        metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), dict) else {}
        scope = str(receipt.get("claim_scope") or metadata.get("relation_id") or "")
        canonical_items = evidence_by_id.get(evidence_id, ())
        if not evidence_id or not scope or len(canonical_items) != 1 or (scope, evidence_id) in receipt_index:
            raise ValueError("new_unit_receipt_scope_invalid")
        source = canonical_items[0]
        metadata_version = str(metadata.get("document_version_id") or metadata.get("source_version_id") or "")
        # Native receipts for derived SH05 paths intentionally omit the page
        # locator. The exact canonical evidence row already binds that locator;
        # accept omission, reject any conflicting value, and enrich the UI
        # receipt from the bound canonical row below.
        locator_matches = all(
            key not in metadata or metadata.get(key) == source.get(key)
            for key in ("line_start", "line_end", "page_start", "page_end")
        )
        if (
            str(source.get("source_document_id") or "") != document_id
            or metadata_version != source_version_id
            or str(metadata.get("source_document_id") or "") != document_id
            or str(metadata.get("source_chunk_id") or "") != str(source.get("source_chunk_id") or "")
            or not locator_matches
            or str(metadata.get("excerpt_raw") or "") != str(source.get("excerpt_raw") or "")
        ):
            raise ValueError("new_unit_receipt_source_mismatch")
        metadata = dict(metadata)
        for key in ("line_start", "line_end", "page_start", "page_end"):
            metadata.setdefault(key, source.get(key))
        receipt = dict(receipt)
        receipt["metadata"] = metadata
        receipt_index[(scope, evidence_id)] = receipt

    if code == "SH04":
        query_items = manifest.get("queries")
        query = query_items[0] if isinstance(query_items, list) and len(query_items) == 1 else None
        if len(selected_ids) != 1 or len(raw_claims) != 1 or not isinstance(query, dict):
            raise ValueError("sh04_visual_query_scope_invalid")
        record_id = selected_ids[0]
        assertion = by_assertion[record_id]
        raw = raw_claims[0]
        metric_rows = ((assertion.get("qualifiers") or {}).get("ownership_metrics") or ())
        raw_metric_rows = ((raw.get("qualifiers") or {}).get("ownership_metrics") or ())
        if len(metric_rows) != 1 or len(raw_metric_rows) != 1:
            raise ValueError("sh04_visual_metric_binding_invalid")
        metric = metric_rows[0]
        source_metric_ids = tuple(str(value) for value in metric.get("evidence_ids", ()) if value)
        selected_evidence_ids = tuple(str(value) for value in assertion.get("evidence_ids", ()) if value)
        raw_ids = tuple(str(value) for value in raw.get("evidence_ids", ()) if value)
        metric_raw = raw_metric_rows[0]
        observed_day = str((assertion.get("temporal") or {}).get("observed_as_of") or "")
        percent = str((assertion.get("measures") or {}).get("equity_percent") or "")
        page_evidence = [evidence_by_id.get(value, ()) for value in selected_evidence_ids]
        if (
            query.get("business_code") != "SH04"
            or query.get("predicate") != "HOLDS_EQUITY_IN"
            or query.get("ticker") is not None
            or query.get("as_of") != observed_day
            or observed_day != "2025-12-31"
            or query.get("source_scope_kind") != "root_reviewed_visual_source"
            or query.get("canonical_record_id") != record_id
            or query.get("visual_annotation_id") != metric.get("visual_annotation_id")
            or query.get("source_pdf_sha256") != next((
                str(value).split("sha256-")[-1]
                for value in assertion.get("source_record_ids", ())
                if "sha256-" in str(value)
            ), None)
            or query.get("physical_pdf_page_1_based") != 146
            or query.get("equity_percent") != percent
            or str(raw.get("predicate") or "").upper() != "HOLDS_EQUITY_IN"
            or str(raw.get("canonical_record_id") or "") != record_id
            or str(raw.get("subject_id") or "") != str(assertion.get("subject_id") or "")
            or str(raw.get("object_id") or "") != str(assertion.get("object_id") or "")
            or raw.get("ticker") is not None
            or raw.get("equity_percent") != percent
            or raw.get("observed_as_of") != observed_day
            or raw.get("source_observed_as_of") != observed_day
            or raw.get("source_time_basis") != "point_observation"
            or raw.get("source_known_as_of") is not None
            or raw.get("source_publication_at") is not None
            or raw.get("valid_from") is not None
            or raw.get("valid_to") is not None
            or raw.get("validity_status") != "point_observation"
            or raw.get("period") is not None
            or raw.get("as_of") is not None
            or raw.get("ownership_path") != "unspecified"
            or raw.get("complete_source_coverage") is not False
            or raw.get("factual_authority_verified") is not False
            or raw.get("source_authority_status") != "NOT_VERIFIED"
            or raw.get("temporal") != assertion.get("temporal")
            or raw.get("qualifiers") != assertion.get("qualifiers")
            or metric.get("metric") != "equity"
            or metric.get("binding_type") != "visual_annotation"
            or metric.get("path") != "unspecified"
            or metric.get("percent_text") != f"{percent}%"
            or metric_raw != metric
            or raw_ids != selected_evidence_ids
            or not source_metric_ids
            or not set(source_metric_ids).issubset(set(raw_ids))
            or any(len(rows) != 1 or rows[0].get("page_start") != 146 or rows[0].get("page_end") != 146
                   or rows[0].get("source_document_id") != document_id for rows in page_evidence)
        ):
            raise ValueError("sh04_visual_source_binding_invalid")
        bound = dict(raw)
        # Map the locked visual-equity predicate to its Chat semantic concept
        # only after the canonical assertion and Native claim were matched.
        bound["concept_id"] = "g2_mht_visual_ownership"
        bound.update({
            "source_observation_assertion_id": record_id,
            "claim_scope": record_id,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "source_known_as_of": None,
            "publication_at": None,
            "period": None,
            "as_of": None,
            "valid_from": None,
            "valid_to": None,
            "complete_source_coverage": False,
            "coverage_status": "partial",
            "g2_source_temporal": dict(assertion.get("temporal") or {}),
            "g2_sh04_visual_binding": {
                "visual_annotation_id": str(query.get("visual_annotation_id") or ""),
                "physical_pdf_page_1_based": 146,
                "source_pdf_sha256": str(query.get("source_pdf_sha256") or ""),
                "source_record_id": record_id,
                "ownership_path": "unspecified",
            },
        })
        claims = [bound]
        scopes = {record_id}
    elif code == "SH05":
        query_result_ids = tuple(str(value) for value in manifest.get("selected_query_result_ids", ()) if value)
        if len(query_result_ids) != 1 or len(raw_claims) != 1:
            raise ValueError("sh05_result_scope_invalid")
        raw = raw_claims[0]
        result_id = str(raw.get("query_result_id") or "")
        input_ids = tuple(str(value) for value in raw.get("input_record_ids", ()) if value)
        steps = raw.get("ordered_steps")
        if result_id != query_result_ids[0] or input_ids != selected_ids or not isinstance(steps, list) or len(steps) != len(selected_ids):
            raise ValueError("sh05_path_binding_invalid")
        for index, record_id in enumerate(selected_ids, start=1):
            assertion = by_assertion[record_id]
            step = steps[index - 1]
            source_evidence_ids = set(str(value) for value in assertion.get("evidence_ids", ()) if value)
            if (
                not isinstance(step, dict) or str(step.get("record_id") or "") != record_id
                or int(step.get("step_index") or 0) != index
                or str(step.get("predicate") or "").upper() != str(assertion.get("predicate") or "").upper()
                or str(step.get("from_entity_id") or "") != str(assertion.get("subject_id") or "")
                or str(step.get("to_entity_id") or "") != str(assertion.get("object_id") or "")
                or step.get("traversal") != "forward"
                or not set(str(value) for value in step.get("evidence_ids", ()) if value).issubset(source_evidence_ids)
            ):
                raise ValueError("sh05_ordered_step_binding_invalid")
        claim_ids = tuple(str(value) for value in raw.get("evidence_ids", ()) if value)
        if not claim_ids or len(claim_ids) != len(set(claim_ids)):
            raise ValueError("sh05_claim_evidence_invalid")
        if any((result_id, evidence_id) not in receipt_index for evidence_id in claim_ids):
            raise ValueError("sh05_result_receipt_binding_invalid")
        allowed = {str(value) for record_id in selected_ids for value in by_assertion[record_id].get("evidence_ids", ()) if value}
        if not set(claim_ids).issubset(allowed):
            raise ValueError("sh05_claim_outside_selected_inputs")
        input_records = raw.get("input_records")
        if not isinstance(input_records, list) or len(input_records) != len(selected_ids):
            raise ValueError("sh05_input_record_projection_invalid")
        for record_id, native_record in zip(selected_ids, input_records, strict=True):
            source_record = by_assertion[record_id]
            if (
                not isinstance(native_record, dict)
                or str(native_record.get("canonical_record_id") or "") != record_id
                or str(native_record.get("predicate") or "").upper() != str(source_record.get("predicate") or "").upper()
                or str(native_record.get("subject_id") or "") != str(source_record.get("subject_id") or "")
                or str(native_record.get("object_id") or "") != str(source_record.get("object_id") or "")
                or not set(str(value) for value in native_record.get("evidence_ids", ()) if value).issubset(
                    set(str(value) for value in source_record.get("evidence_ids", ()) if value)
                )
            ):
                raise ValueError("sh05_input_record_source_mismatch")
        bound = dict(raw)
        bound["canonical_record_id"] = None
        bound["query_result_id"] = result_id
        # Keep the Native query-derived result object intact as source-bound
        # provenance. The adapter marker is separate from that payload.
        bound["g2_query_derived_result_bound"] = True
        bound["query_derived_result_ids"] = [result_id]
        bound["claim_scope"] = result_id
        claims = [bound]
        scopes = {result_id}
    elif code == "SH01" and manifest.get("source_table_query_operation") in {"count", "list"}:
        table = _sh01_closed_table_context(
            native_answer, canonical, manifest,
            document_id=document_id, source_version_id=source_version_id,
        )
        operation = table["operation"]
        scope = table["scope"]
        selected = set(table["selected_ids"])
        if (operation == "count" and len(raw_claims) != 1) or (operation == "list" and len(raw_claims) != 6):
            raise ValueError("sh01_closed_table_claim_count_invalid")
        claims = []
        if operation == "count":
            raw = raw_claims[0]
            raw_ids = tuple(str(value) for value in raw.get("evidence_ids", ()) if value)
            raw_assertions = {str(value) for value in raw.get("source_observation_assertion_ids", ()) if value}
            if (
                str(raw.get("predicate") or "").upper() != "HAS_SUBSIDIARY"
                or raw.get("value") != 6
                or raw.get("unit") != "entities"
                or raw.get("complete") is not True
                or raw.get("source_count_basis") != "distinct_native_object_ids"
                or str(raw.get("source_coverage_record_id") or "") != str(scope.get("coverage_id") or "")
                or str(raw.get("source_observed_as_of") or "") != table["day"]
                or raw_assertions != selected
                or not raw_ids or len(raw_ids) != len(set(raw_ids))
                or any(not any((record_id, evidence_id) in receipt_index for record_id in selected)
                       for evidence_id in raw_ids)
            ):
                raise ValueError("sh01_closed_table_count_claim_invalid")
            coverage_id = str(scope["coverage_id"])
            for evidence_id in raw_ids:
                candidates = [item for (record_id, current_id), item in receipt_index.items()
                              if current_id == evidence_id and record_id in selected]
                if not candidates:
                    raise ValueError("sh01_closed_table_count_receipt_missing")
                aggregate = dict(candidates[0])
                aggregate["claim_scope"] = coverage_id
                aggregate["metadata"] = {
                    **dict(aggregate.get("metadata") or {}),
                    "relation_id": coverage_id,
                    "source_observation_assertion_id": None,
                    "source_table_coverage_id": coverage_id,
                    "source_table_selected_assertion_ids": list(table["selected_ids"]),
                }
                receipt_index[(coverage_id, evidence_id)] = aggregate
            bound = dict(raw)
            bound.update({
                "claim_scope": coverage_id,
                "source_authority_status": "NOT_VERIFIED",
                "factual_authority_verified": False,
                "source_known_as_of": None,
                "publication_at": None,
                "period": None,
                "as_of": None,
                "valid_from": None,
                "valid_to": None,
                "validity_status": "point_observation",
                "source_observed_as_of_precision": "day",
                "complete_source_coverage": True,
                "coverage_status": "complete_disclosed_list",
                "g2_source_table_coverage": True,
                "g2_source_table_coverage_operation": "count",
                "g2_source_table_coverage_scope": {
                    **scope,
                    "selected_assertion_ids": list(table["selected_ids"]),
                    "selected_object_ids": [str(table["assertions_by_id"][record_id].get("object_id") or "") for record_id in table["selected_ids"]],
                    "selected_object_names": [table["names_by_object"][str(table["assertions_by_id"][record_id].get("object_id") or "")] for record_id in table["selected_ids"]],
                },
                "source_reporting_subject_id": str(scope["canonical_legal_subject_id"]),
                "source_reporting_subject_name": table["reporting_subject_name"],
                "g2_source_temporal": dict(table["assertions"][0].get("temporal") or {}),
                "g2_ui_source_table_disclosure": True,
            })
            claims.append(bound)
            scopes = {coverage_id}
        else:
            seen_records: set[str] = set()
            for raw in raw_claims:
                raw_ids = tuple(str(value) for value in raw.get("evidence_ids", ()) if value)
                object_id = str(raw.get("object_id") or "")
                matches = [item for item in table["assertions"]
                           if str(item.get("object_id") or "") == object_id]
                if len(matches) != 1 or not raw_ids or len(raw_ids) != len(set(raw_ids)):
                    raise ValueError("sh01_closed_table_member_claim_invalid")
                assertion = matches[0]
                record_id = str(assertion.get("id") or "")
                if (
                    record_id in seen_records
                    or str(raw.get("predicate") or "").upper() != "HAS_SUBSIDIARY"
                    or str(raw.get("source_observed_as_of") or "") != table["day"]
                    or raw.get("complete") is not True
                    or not set(raw_ids).issubset(set(str(value) for value in assertion.get("evidence_ids", ()) if value))
                    or any((record_id, evidence_id) not in receipt_index for evidence_id in raw_ids)
                ):
                    raise ValueError("sh01_closed_table_member_claim_mismatch")
                seen_records.add(record_id)
                bound = dict(raw)
                bound.update({
                    "source_observation_assertion_id": record_id,
                    "claim_scope": record_id,
                    "source_authority_status": "NOT_VERIFIED",
                    "factual_authority_verified": False,
                    "source_known_as_of": None,
                    "publication_at": None,
                    "period": None,
                    "as_of": None,
                    "valid_from": None,
                    "valid_to": None,
                    "validity_status": "point_observation",
                    "source_observed_as_of_precision": "day",
                    "complete_source_coverage": True,
                    "coverage_status": "complete_disclosed_list",
                    "g2_source_table_coverage": True,
                    "g2_source_table_coverage_operation": "list",
                    "g2_source_table_coverage_scope": {
                        **scope,
                        "selected_assertion_ids": list(table["selected_ids"]),
                        "selected_object_ids": [str(table["assertions_by_id"][record_id].get("object_id") or "") for record_id in table["selected_ids"]],
                        "selected_object_names": [table["names_by_object"][str(table["assertions_by_id"][record_id].get("object_id") or "")] for record_id in table["selected_ids"]],
                    },
                    "source_reporting_subject_id": str(scope["canonical_legal_subject_id"]),
                    "source_reporting_subject_name": table["reporting_subject_name"],
                    "g2_source_temporal": dict(assertion.get("temporal") or {}),
                    "g2_ui_source_table_disclosure": True,
                    "source_observation_assertion_ids": [record_id],
                })
                if bound.get("object_name"):
                    bound["members"] = [str(bound["object_name"])]
                claims.append(bound)
            if seen_records != selected:
                raise ValueError("sh01_closed_table_selected_claim_set_mismatch")
            scopes = set(table["selected_ids"])
    elif code == "QT06":
        details = qt06_rule_details(source_role_rule)
        query_items = manifest.get("queries")
        query = query_items[0] if isinstance(query_items, list) and len(query_items) == 1 else None
        if (
            details is None
            or not isinstance(query, dict)
            or len(selected_ids) != 1
            or selected_ids != details["selected_record_id"]
            or len(raw_claims) != 1
            or str(source_canonical_sha256 or "").lower() != details["canonical_sha256"]
            or manifest.get("source_role_rule") != source_role_rule.get("source_role_rule")
            or not query_matches_source_role(query, source_role_rule)
            or not canonical_packet_matches_source_role(canonical, source_role_rule)
        ):
            raise ValueError("qt06_source_packet_binding_invalid")
        record_id = selected_ids[0]
        assertion = by_assertion[record_id]
        raw = raw_claims[0]
        source_evidence_ids = tuple(str(value) for value in assertion.get("evidence_ids", ()) if value)
        field_evidence = assertion.get("field_evidence") if isinstance(assertion.get("field_evidence"), dict) else {}
        role_source_ids = tuple(str(value) for value in field_evidence.get("qualifiers.role_raw", ()) if value)
        raw_ids = tuple(str(value) for value in raw.get("evidence_ids", ()) if value)
        if (
            set(receipt_index) != {(record_id, evidence_id) for evidence_id in source_evidence_ids}
            or len(source_evidence_ids) != 2
            or raw_ids != source_evidence_ids
            or not role_source_ids
            or len(role_source_ids) != len(set(role_source_ids))
            or not set(role_source_ids).issubset(set(raw_ids))
            or str(raw.get("predicate") or "").upper() != details["predicate"]
            or str(raw.get("object_id") or "") != details["object_id"]
            or str(raw.get("object_name") or "").strip() != details["object_name"]
            or str(raw.get("canonical_source_subject_id") or "") != details["subject_id"]
            or str(raw.get("canonical_source_subject_name") or "").strip() != details["subject_name"]
            or str(raw.get("canonical_source_reporter_id") or "") != details["reporter_id"]
            or str(raw.get("canonical_source_reporter_name") or "").strip() != details["reporter_name"]
            or str(raw.get("role") or "").strip() != details["role_raw"]
            or str(raw.get("role_category") or "").strip() != details["role_category"]
            or tuple(str(value) for value in raw.get("role_evidence_ids", ()) if value) != role_source_ids
            or str(raw.get("source_document_id") or "") != document_id
            or str(raw.get("source_version_id") or "") != source_version_id
            or raw.get("source_authority_status") != "NOT_VERIFIED"
            or raw.get("factual_authority_verified") is not False
            or raw.get("complete") is not False
            or native_answer.get("state") != "partial"
            or native_answer.get("complete_source_coverage") is not False
            or native_answer.get("coverage_status") != "partial"
            or native_answer.get("source_authority_status") != "NOT_VERIFIED"
            or native_answer.get("factual_authority_verified") is not False
            or raw.get("complete_source_coverage") not in (None, False)
            or raw.get("coverage_status") not in (None, "partial")
            or raw.get("reporting_scope") != "unknown"
            or raw.get("period") is not None
            or raw.get("source_known_as_of") is not None
            or raw.get("source_publication_at") is not None
            or raw.get("source_observed_as_of") is not None
            or raw.get("reporting_period_start") is not None
            or raw.get("reporting_period_end") is not None
            or raw.get("valid_from") is not None
            or raw.get("valid_to") is not None
            or raw.get("validity_status") != "unknown"
            or raw.get("temporal_validity_known") is not False
        ):
            raise ValueError("qt06_native_role_binding_invalid")
        leaf_bindings = details["source_evidence_leaf_bindings"]
        for evidence_id in source_evidence_ids:
            leaf = leaf_bindings.get(evidence_id)
            native_receipt = receipt_index.get((record_id, evidence_id))
            metadata = native_receipt.get("metadata") if isinstance(native_receipt, dict) else None
            source_rows = evidence_by_id.get(evidence_id, ())
            if leaf is None or not isinstance(metadata, dict) or len(source_rows) != 1:
                raise ValueError("qt06_native_receipt_leaf_missing")
            native_excerpt = str(metadata.get("excerpt_raw") or "")
            if (
                hashlib.sha256(native_excerpt.encode("utf-8")).hexdigest() != leaf["excerpt_sha256"]
                or metadata.get("line_start") != leaf["line_start"]
                or metadata.get("line_end") != leaf["line_end"]
                or metadata.get("page_start") != leaf["page_start"]
                or metadata.get("page_end") != leaf["page_end"]
                or metadata.get("page_number_scheme") != leaf["page_number_scheme"]
                or metadata.get("source_chunk_id") != leaf["source_chunk_id"]
                or metadata.get("printed_page_label") != leaf["printed_page_label"]
                or tuple(str(value) for value in metadata.get("section_path", ())) != leaf["section_path"]
            ):
                raise ValueError("qt06_native_receipt_leaf_mismatch")
        bound = dict(raw)
        bound.update({
            "subject_id": details["subject_id"],
            "subject_name": details["subject_name"],
            "source_reporting_subject_id": details["reporter_id"],
            "source_reporting_subject_name": details["reporter_name"],
            "source_observation_assertion_id": record_id,
            "claim_scope": record_id,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "source_known_as_of": None,
            "publication_at": None,
            "period": None,
            "as_of": None,
            "valid_from": None,
            "valid_to": None,
            "complete_source_coverage": False,
            "coverage_status": "partial",
            "g2_qt06_source_role_binding": {
                "manifest_filename": str(manifest_filename or ""),
                "manifest_sha256": str(manifest_sha256 or "").lower(),
                "canonical_sha256": details["canonical_sha256"],
                "source_role_rule": details,
                "source_evidence_ids": source_evidence_ids,
                "role_evidence_ids": role_source_ids,
            },
        })
        claims = [bound]
        scopes = {record_id}
    elif code == "TS05":
        if not isinstance(policy_rule, dict) or len(selected_ids) != 1 or len(raw_claims) != 1:
            raise ValueError("ts05_native_assertion_scope_invalid")
        packet = native_ts05_policy_assertion_binding(
            native_answer, canonical, manifest, policy_rule=policy_rule,
            document_id=document_id, source_version_id=source_version_id,
        )
        record_id = str(packet["assertion_id"])
        assertion = by_assertion[record_id]
        source_ids = tuple(str(value) for value in assertion.get("evidence_ids", ()) if value)
        expected_receipt_keys = {(record_id, evidence_id) for evidence_id in source_ids}
        if (
            selected_ids != (record_id,)
            or set(receipt_index) != expected_receipt_keys
            or len(source_ids) != 5
        ):
            raise ValueError("ts05_native_evidence_scope_invalid")
        details = packet["policy_rule_details"]
        rule_spec = {
            key: details[key]
            for key in (
                "business_code", "record_type", "predicate", "document_number", "document_day",
                "subject_name", "object_name", "object_name_vi", "investment_role_raw",
                "investment_status", "source_decision_sha256", "document_date_context",
                "board_policy_approval_date_context", "required_evidence_phrases",
            )
        }
        bound = dict(packet["claim"])
        bound.update({
            "source_observation_assertion_id": record_id,
            "claim_scope": record_id,
            "g2_ts05_source_field_evidence": dict(assertion.get("field_evidence") or {}),
            "g2_ts05_policy_rule_binding": {
                "ticker": details["ticker"],
                "business_codes": ("TS05",),
                "source_sha256": details["source_pdf_sha256"],
                "ts05_policy_assertion_rule": rule_spec,
            },
        })
        claims = [bound]
        scopes = {record_id}
    else:
        expected_predicate = str((manifest.get("queries") or [{}])[0].get("predicate") or "").upper()
        claims = []
        scopes = set()
        for raw in raw_claims:
            if not isinstance(raw, dict):
                raise ValueError("new_unit_native_claim_invalid")
            raw_ids = tuple(str(value) for value in raw.get("evidence_ids", ()) if value)
            if not raw_ids or len(raw_ids) != len(set(raw_ids)):
                raise ValueError("new_unit_claim_evidence_invalid")
            claim_candidates = []
            for record_id in selected_ids:
                assertion = by_assertion[record_id]
                if (
                    str(raw.get("predicate") or "").upper() == expected_predicate
                    and str(raw.get("object_id") or "") == str(assertion.get("object_id") or "")
                    and set(raw_ids).issubset(set(str(value) for value in assertion.get("evidence_ids", ()) if value))
                    and (not raw.get("role") or str(raw.get("role") or "") == str((assertion.get("qualifiers") or {}).get("role_raw") or ""))
                ):
                    claim_candidates.append((record_id, assertion))
            if len(claim_candidates) != 1:
                raise ValueError("new_unit_claim_assertion_binding_invalid")
            record_id, assertion = claim_candidates[0]
            if record_id in scopes:
                raise ValueError("new_unit_duplicate_assertion_claim")
            if any((record_id, evidence_id) not in receipt_index for evidence_id in raw_ids):
                raise ValueError("new_unit_claim_receipt_binding_invalid")
            bound = dict(raw)
            bound["source_observation_assertion_id"] = record_id
            bound["claim_scope"] = record_id
            bound["source_authority_status"] = "NOT_VERIFIED"
            bound["factual_authority_verified"] = False
            bound["source_known_as_of"] = None
            bound["publication_at"] = None
            bound["complete_source_coverage"] = False
            bound["coverage_status"] = "partial"
            if code in {"SH01", "SH02", "SH04"}:
                # The Native point claims intentionally omit the nested
                # temporal object that the canonical assertion carries. Keep
                # that reviewed Source context in a separate field; never
                # project its report-period end into the claim's period.
                source_temporal = assertion.get("temporal")
                source_day = (
                    str(source_temporal.get("observed_as_of") or "")
                    if isinstance(source_temporal, dict) else ""
                )
                if (
                    not isinstance(source_temporal, dict)
                    or not source_day
                    or str(raw.get("source_observed_as_of") or "") != source_day
                    or raw.get("source_observed_as_of_precision") != source_temporal.get("observed_as_of_precision")
                    or raw.get("period") != assertion.get("period")
                    or raw.get("validity_status") != source_temporal.get("validity_status")
                    or (isinstance(raw.get("temporal"), dict) and raw["temporal"] != source_temporal)
                ):
                    raise ValueError("new_unit_source_point_temporal_binding_invalid")
                bound["g2_source_temporal"] = dict(source_temporal)
            if bound.get("object_name"):
                bound["members"] = [str(bound["object_name"])]
            claims.append(bound)
            scopes.add(record_id)
        if scopes != set(selected_ids):
            raise ValueError("new_unit_selected_claim_set_mismatch")

    output_receipts: list[EvidenceReceipt] = []
    scoped_evidence_ids: dict[tuple[str, str], str] = {}
    ui_partition_ticker = str(manifest.get("ticker") or "").strip().upper()
    native_ticker = manifest.get("native_ticker", manifest.get("ticker"))
    pinned_manifest_sha256 = str(manifest_sha256 or "").strip().lower()
    if (
        not ui_partition_ticker
        or not re.fullmatch(r"[0-9a-f]{64}", pinned_manifest_sha256)
        or native_ticker not in (None, "", ui_partition_ticker)
    ):
        raise ValueError("new_unit_manifest_partition_invalid")
    code_markers = {
        "g2_test_snapshot": True,
        "test_business_code": code,
        "ui_partition_ticker": ui_partition_ticker,
        "native_source_ticker": str(native_ticker or "").strip().upper() or None,
        "test_manifest_sha256": pinned_manifest_sha256,
        "test_source_document_id": document_id,
        "test_source_version_id": source_version_id,
    }
    if code in {"QT03", "QT04", "SH01", "SH02"}:
        code_markers["g2_ui_source_table_disclosure"] = True
    reporting_subjects: dict[str, str] = {}
    if code in {"SH01", "SH02"}:
        for assertion in assertions:
            subject_id = str(assertion.get("subject_id") or "")
            matching_entities = [
                entity for entity in canonical.get("entities", ())
                if isinstance(entity, dict)
                and str(entity.get("id") or "") == subject_id
                and entity.get("record_type") == "entity"
                and document_id in (entity.get("source_document_ids") or ())
            ]
            if not subject_id or len(matching_entities) != 1:
                raise ValueError("new_unit_source_reporting_subject_unbound")
            subject_name = str(
                matching_entities[0].get("display_name")
                or matching_entities[0].get("name_raw")
                or ""
            ).strip()
            if not subject_name:
                raise ValueError("new_unit_source_reporting_subject_name_missing")
            reporting_subjects[subject_id] = subject_name
    for claim in claims:
        claim.update(code_markers)
        if code in {"SH01", "SH02"}:
            assertion_id = str(claim.get("source_observation_assertion_id") or "")
            source_subject_id = (
                str((claim.get("g2_source_table_coverage_scope") or {}).get("canonical_legal_subject_id") or "")
                if claim.get("g2_source_table_coverage") is True
                else str(by_assertion[assertion_id].get("subject_id") or "")
            )
            claim["source_reporting_subject_id"] = source_subject_id
            claim["source_reporting_subject_name"] = (
                reporting_subjects.get(source_subject_id)
                or str(claim.get("source_reporting_subject_name") or "")
            )
    for (scope, evidence_id), item in receipt_index.items():
        if scope not in scopes:
            continue
        metadata = dict(item.get("metadata") or {})
        metadata.update(code_markers)
        if code in {"SH04", "TS05", "QT06"}:
            # The Native visual claim is scoped by its exact assertion ID.
            # Carry that already-verified scope onto each receipt so the
            # downstream relation validator can recompute the binding after
            # evidence IDs are remapped into the Chat namespace.
            metadata["relation_id"] = scope
        if code == "QT06":
            source_rows = evidence_by_id.get(evidence_id, ())
            if len(source_rows) != 1:
                raise ValueError("qt06_source_evidence_leaf_missing")
            source_leaf = source_rows[0]
            for key in (
                "excerpt_raw", "line_start", "line_end", "page_start", "page_end",
                "physical_page_start", "physical_page_end", "page_number_scheme",
                "source_chunk_id", "source_locator_raw", "printed_page_label", "section_path",
            ):
                if key in source_leaf:
                    value = source_leaf[key]
                    metadata[key] = list(value) if key == "section_path" and isinstance(value, tuple) else value
        if code == "SH01" and manifest.get("source_table_query_operation") in {"count", "list"}:
            coverage_scope = claims[0].get("g2_source_table_coverage_scope") if claims else {}
            metadata["source_table_coverage_id"] = str((coverage_scope or {}).get("coverage_id") or "")
            metadata["source_table_selected_assertion_ids"] = list((coverage_scope or {}).get("selected_assertion_ids") or ())
        if code in {"SH01", "SH02"} and scope in by_assertion:
            source_subject_id = str(by_assertion[scope].get("subject_id") or "")
            metadata["source_reporting_subject_id"] = source_subject_id
            metadata["source_reporting_subject_name"] = reporting_subjects[source_subject_id]
        metadata["source_evidence_id"] = evidence_id
        metadata["source_observation_assertion_id"] = scope if scope in by_assertion else None
        metadata["query_result_id"] = scope if code == "SH05" and scope not in by_assertion else None
        scoped_id = "g2-source-" + hashlib.sha256(f"{scope}\0{evidence_id}".encode("utf-8")).hexdigest()
        scoped_evidence_ids[(scope, evidence_id)] = scoped_id
        metadata["evidence_id"] = scoped_id
        output_receipts.append(EvidenceReceipt(
            evidence_id=scoped_id,
            source_type="reviewed_source_evidence",
            source_ref=str(item.get("source_ref") or ""),
            claim_scope=scope,
            metadata=metadata,
        ))
    def remap_evidence(value: Any, scope: str) -> Any:
        if isinstance(value, dict):
            output = {}
            for key, item in value.items():
                if key == "source_lineage_evidence_ids":
                    # Canonical lineage is not the delivered citation set.
                    output[key] = item
                elif key == "query_derived_result":
                    # This is the original Native proof object. Its source
                    # evidence IDs remain in their Native namespace; active
                    # citations are bound separately on the claim/receipts.
                    output[key] = item
                elif code == "QT06" and key == "g2_qt06_source_role_binding":
                    # These source IDs prove the pre-remap allowlisted row;
                    # active Chat evidence IDs are checked against them later.
                    output[key] = item
                elif key.endswith("evidence_ids") and isinstance(item, (list, tuple)):
                    output[key] = [scoped_evidence_ids[(scope, str(raw))] for raw in item if (scope, str(raw)) in scoped_evidence_ids]
                elif key.endswith("evidence_id") and isinstance(item, str):
                    output[key] = scoped_evidence_ids.get((scope, item), item)
                elif code == "TS05" and key == "g2_ts05_source_field_evidence":
                    local_map = {
                        source_id: target_id
                        for (receipt_scope, source_id), target_id in scoped_evidence_ids.items()
                        if receipt_scope == scope
                    }
                    output[key] = remap_ts05_field_evidence(item, local_map)
                else:
                    output[key] = remap_evidence(item, scope)
            return output
        if isinstance(value, list):
            return [remap_evidence(item, scope) for item in value]
        if isinstance(value, tuple):
            return tuple(remap_evidence(item, scope) for item in value)
        return value
    for claim in claims:
        scope = str(claim.get("query_result_id") or claim.get("source_observation_assertion_id") or claim.get("claim_scope") or "")
        if not scope:
            raise ValueError("new_unit_claim_scope_missing")
        remapped = remap_evidence(claim, scope)
        claim.clear()
        claim.update(remapped)
    return claims, tuple(output_receipts), (next(iter(scopes)) if len(scopes) == 1 else None)


def _sh01_closed_table_context(
    native_answer: dict[str, Any], canonical: dict[str, Any], manifest: dict[str, Any],
    *, document_id: str, source_version_id: str,
) -> dict[str, Any]:
    """Bind C25's closed-table result to all six exact canonical point rows."""
    query_items = manifest.get("queries")
    query = query_items[0] if isinstance(query_items, list) and len(query_items) == 1 else None
    operation = str(manifest.get("source_table_query_operation") or "")
    selected_ids = tuple(str(value) for value in manifest.get("selected_record_ids", ()) if value)
    scope = native_answer.get("coverage_scope")
    if (
        operation not in {"count", "list"}
        or not isinstance(query, dict)
        or query.get("business_code") != "SH01"
        or query.get("predicate") != "HAS_SUBSIDIARY"
        or query.get("source_observation_mode") != "source_disclosed_point"
        or query.get("operation") != "lookup"
        or query.get("fetch_all") is not False
        or not isinstance(scope, dict)
        or native_answer.get("complete_source_coverage") is not True
        or native_answer.get("coverage_status") != "complete_disclosed_list"
        or not selected_ids or len(selected_ids) != 6 or len(set(selected_ids)) != 6
        or str(scope.get("observed_as_of") or "") != str(query.get("observed_as_of") or "")
        or str(scope.get("predicate") or "") != "HAS_SUBSIDIARY"
        or str(scope.get("source_document_id") or "") != document_id
        or str(scope.get("source_version_id") or "") != source_version_id
        or not isinstance(scope.get("member_lines"), list)
        or len(scope["member_lines"]) != 6
        or sorted(scope["member_lines"]) != list(range(9, 15))
        or scope.get("table_start_line") != 5 or scope.get("table_end_line") != 14
        or scope.get("reporting_scope") != "consolidated"
        or not scope.get("coverage_id")
        or not scope.get("canonical_legal_subject_id")
        or not scope.get("reporting_entity_id")
    ):
        raise ValueError("sh01_closed_table_scope_invalid")
    day = str(query.get("observed_as_of") or "")
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise ValueError("sh01_closed_table_day_invalid") from exc
    subjects = tuple(str(value) for value in query.get("subject_entity_ids", ()) if value)
    if subjects != (str(scope.get("canonical_legal_subject_id") or ""),):
        raise ValueError("sh01_closed_table_subject_invalid")
    coverage_rows = [item for item in canonical.get("coverage", ())
                     if isinstance(item, dict) and str(item.get("id") or "") == str(scope.get("coverage_id") or "")]
    if len(coverage_rows) != 1:
        raise ValueError("sh01_closed_table_coverage_record_missing")
    coverage = coverage_rows[0]
    chunks = tuple(str(value) for value in coverage.get("scanned_chunk_ids", ()) if value)
    if (
        coverage.get("record_type") != "coverage"
        or coverage.get("family_or_predicate") != "HAS_SUBSIDIARY"
        or coverage.get("distinct_relation_count") != 6
        or coverage.get("expected_cardinality") != 6
        or coverage.get("observed_record_count") != 6
        or coverage.get("reporting_scope") != "consolidated"
        or str(coverage.get("reporting_entity_id") or "") != str(scope.get("reporting_entity_id") or "")
        or document_id not in tuple(str(value) for value in coverage.get("source_document_ids", ()) if value)
        or chunks != tuple(str(value) for value in scope.get("source_chunk_ids", ()) if value)
        or len(chunks) != 1
    ):
        raise ValueError("sh01_closed_table_coverage_record_mismatch")
    assertions = [item for item in canonical.get("assertions", ())
                  if isinstance(item, dict) and str(item.get("id") or "") in set(selected_ids)]
    all_day_assertions = [item for item in canonical.get("assertions", ())
                          if isinstance(item, dict)
                          and str(item.get("predicate") or "").upper() == "HAS_SUBSIDIARY"
                          and str(item.get("subject_id") or "") == subjects[0]
                          and isinstance(item.get("temporal"), dict)
                          and str(item["temporal"].get("observed_as_of") or "") == day]
    if (
        len(assertions) != 6 or len(all_day_assertions) != 6
        or {str(item.get("id") or "") for item in assertions}
        != {str(item.get("id") or "") for item in all_day_assertions}
    ):
        raise ValueError("sh01_closed_table_selected_rows_not_full")
    evidence_by_id = {str(item.get("id") or ""): item for item in canonical.get("evidences", ())
                      if isinstance(item, dict) and item.get("id")}
    assigned_lines: set[int] = set()
    object_ids: set[str] = set()
    for assertion in assertions:
        temporal = assertion.get("temporal")
        object_id = str(assertion.get("object_id") or "")
        if (
            str(assertion.get("predicate") or "").upper() != "HAS_SUBSIDIARY"
            or str(assertion.get("subject_id") or "") != subjects[0]
            or assertion.get("period") is not None
            or not isinstance(temporal, dict)
            or temporal.get("observed_as_of") != day
            or temporal.get("observed_as_of_precision") != "day"
            or temporal.get("date_precision") != "day"
            or temporal.get("validity_status") != "point_observation"
            or any(temporal.get(key) is not None for key in ("valid_from", "valid_to", "known_at", "publication_at"))
            or not object_id or object_id in object_ids
        ):
            raise ValueError("sh01_closed_table_assertion_mismatch")
        object_ids.add(object_id)
        row_lines = set()
        for evidence_id in assertion.get("evidence_ids", ()):
            evidence = evidence_by_id.get(str(evidence_id))
            if not isinstance(evidence, dict):
                continue
            if (
                str(evidence.get("source_document_id") or "") == document_id
                and str(evidence.get("source_chunk_id") or "") in chunks
                and evidence.get("line_start") == evidence.get("line_end", evidence.get("line_start"))
                and evidence.get("line_start") in scope["member_lines"]
            ):
                row_lines.add(int(evidence["line_start"]))
        if len(row_lines) != 1 or next(iter(row_lines)) in assigned_lines:
            raise ValueError("sh01_closed_table_member_line_mismatch")
        assigned_lines.update(row_lines)
    if assigned_lines != set(scope["member_lines"]):
        raise ValueError("sh01_closed_table_member_lines_incomplete")
    entities_by_id = {str(item.get("id") or ""): item for item in canonical.get("entities", ())
                      if isinstance(item, dict) and item.get("id")}
    names = []
    for object_id in object_ids:
        matching = entities_by_id.get(object_id)
        name = str((matching or {}).get("display_name") or (matching or {}).get("name_raw") or "").strip()
        if (
            not isinstance(matching, dict) or matching.get("record_type") != "entity"
            or document_id not in tuple(str(value) for value in matching.get("source_document_ids", ()) if value)
            or not name
        ):
            raise ValueError("sh01_closed_table_member_identity_unbound")
        names.append(name)
    reporter = entities_by_id.get(str(scope.get("reporting_entity_id") or ""))
    if not isinstance(reporter, dict) or document_id not in tuple(str(value) for value in reporter.get("source_document_ids", ()) if value):
        raise ValueError("sh01_closed_table_reporting_entity_unbound")
    return {
        "operation": operation,
        "day": day,
        "scope": dict(scope),
        "coverage": coverage,
        "selected_ids": selected_ids,
        "assertions": assertions,
        "assertions_by_id": {str(item.get("id")): item for item in assertions},
        "names_by_object": {object_id: str(entities_by_id[object_id].get("display_name") or entities_by_id[object_id].get("name_raw") or "").strip() for object_id in object_ids},
        "reporting_subject_name": str(reporter.get("display_name") or reporter.get("name_raw") or "").strip(),
    }


class G2TestSnapshotRelationshipRepository:
    """Read one staged DB snapshot and invoke its pinned B35 query out of process."""

    def __init__(self, fallback=None):
        self.fallback = fallback or DjangoRelationshipKnowledgeRepository()
        self.corpus_id = _CORPUS_ID

    def staged_test_tickers(self) -> set[str]:
        alias = _snapshot_database_alias()
        versions = KnowledgeDocumentVersion.objects.using(alias).filter(
            document__tenant_key="public",
            document__corpus_id=self.corpus_id,
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            is_active=False,
            mechanical_acceptance="pending",
            retrieval_acceptance="pending",
            answer_acceptance="pending",
        ).values_list("document__ticker", flat=True)
        # The importer validates the namespace and snapshot envelope. Avoid
        # fetching the large embedded canonical/review payload just to resolve
        # a ticker; _snapshot() revalidates the envelope before any answer.
        return {str(ticker).upper() for ticker in versions if ticker}

    @staticmethod
    def _supported(obligation: Obligation, ticker: str | None) -> bool:
        code = _business_code(obligation)
        selected = str(ticker or "").upper()
        allowed = _ui_partitions_for_code(code)
        if allowed:
            requested = {str(value).upper() for value in obligation.entities if value}
            source_named_aliases = {"FPT"} if code in {"SH05", "PT01"} else set()
            return selected in allowed and (not requested or requested.issubset(allowed | source_named_aliases))
        return bool(code and selected in _TEST_TICKERS and (code == "QT01" or selected == "VSH"))

    @staticmethod
    def _obligation_tickers(obligation: Obligation, ticker: str | None = None) -> tuple[str, ...]:
        selected = tuple(dict.fromkeys(str(value).upper() for value in obligation.entities if value))
        if not selected and ticker:
            selected = (str(ticker).upper(),)
        return selected

    def probe_coverage(self, obligation: Obligation, *, tenant_key: str = "public") -> bool | None:
        # The application resolver already binds explicit/staged issuers into
        # the obligation. Prefer that governed result; text-only resolution is
        # a fallback and must use the same narrow staged ticker universe.
        code = _business_code(obligation)
        predicates = set(obligation.relation_predicates)
        ticker_candidates = self._obligation_tickers(obligation)
        if not ticker_candidates:
            ticker_candidates = tuple(dict.fromkeys(
                str(value).upper()
                for value in EntityResolver(
                    self.staged_test_tickers,
                    preserve_uncovered=True,
                ).resolve_tickers(obligation.query_text)
            ))
        if code == "CN06" and "MSN" in ticker_candidates:
            # An exact one-unit asset question must stay on the staged adapter;
            # the adapter will reject any mismatch before invoking Native.
            return True
        eligible_tickers = set()
        for predicate in predicates:
            code_for_predicate = _CODE_BY_PREDICATE.get(predicate)
            if code_for_predicate == "QT01":
                eligible_tickers.update({"VSH", "FPT"})
            elif code_for_predicate in {"QT02", "QT05", "TS04"}:
                eligible_tickers.add("VSH")
            elif code_for_predicate in _UI_PARTITIONS_BY_CODE or code_for_predicate == "TS05":
                eligible_tickers.update(_ui_partitions_for_code(code_for_predicate))
        if predicates.intersection(_CODE_BY_PREDICATE) and any(value in eligible_tickers for value in ticker_candidates):
            # Route date/current variants into this fail-closed adapter; they
            # must not fall through to an unrelated active graph release.
            return True
        return self.fallback.probe_coverage(obligation, tenant_key=tenant_key)

    def _version(self, tenant_key: str, ticker: str, code: str):
        if tenant_key != "public":
            return None
        if code == "TS05":
            if ticker.upper() not in _ui_partitions_for_code(code):
                return None
            rules = tuple(
                rule for rule in approved_chat_unit_rules(ticker=ticker.upper(), business_code=code)
                if ts05_runtime_policy_rule_details(rule) is not None
            )
            if not rules:
                return None
            keys = {
                (rule.get("report_type"), rule.get("storage_period_end"), bool(rule.get("consolidated", False)))
                for rule in rules
            }
            if len(keys) != 1 or any(rule.get("native_ticker") != ticker.upper() for rule in rules):
                return None
            report_type, storage_period, consolidated = next(iter(keys))
            alias = _snapshot_database_alias()
            return (
                KnowledgeDocumentVersion.objects.using(alias)
                .select_related("document")
                .filter(
                    document__tenant_key="public", document__corpus_id=self.corpus_id,
                    document__ticker=ticker.upper(),
                    document__period_end=date.fromisoformat(str(storage_period)),
                    document__report_type=report_type,
                    document__consolidated=consolidated,
                    lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED, is_active=False,
                    mechanical_acceptance="pending", retrieval_acceptance="pending", answer_acceptance="pending",
                ).order_by("-created_at").first()
            )
        if ticker.upper() not in _TEST_TICKERS:
            return None
        if code in _UI_PARTITIONS_BY_CODE:
            rules = approved_chat_unit_rules(ticker=ticker.upper(), business_code=code)
            if not rules:
                return None
            keys = {
                (rule.get("report_type"), rule.get("storage_period_end"), bool(rule.get("consolidated", False)))
                for rule in rules
            }
            if len(keys) != 1:
                return None
            report_type, storage_period, consolidated = next(iter(keys))
            native_ticker = rules[0].get("native_ticker")
            if any(rule.get("native_ticker") != native_ticker for rule in rules):
                return None
            alias = _snapshot_database_alias()
            return (
                KnowledgeDocumentVersion.objects.using(alias)
                .select_related("document")
                .filter(
                    document__tenant_key="public", document__corpus_id=self.corpus_id,
                    document__ticker=ticker.upper(),
                    document__period_end=date.fromisoformat(str(storage_period)),
                    document__report_type=report_type,
                    document__consolidated=consolidated,
                    lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED, is_active=False,
                    mechanical_acceptance="pending", retrieval_acceptance="pending", answer_acceptance="pending",
                ).order_by("-created_at").first()
            )
        if code != "QT01" and ticker.upper() != "VSH":
            return None
        rule = approved_manifest_rule_for_code(ticker=ticker.upper(), business_code=code)
        if rule is None:
            return None
        report_type = str(rule.get("storage_report_type") or rule.get("report_type") or "")
        storage_period = str(rule.get("storage_period_end") or _SOURCE_DAY)
        consolidated = bool(rule.get("storage_consolidated", rule.get("consolidated", False)))
        alias = _snapshot_database_alias()
        return (
            KnowledgeDocumentVersion.objects.using(alias)
            .select_related("document")
            .filter(
                document__tenant_key="public",
                document__corpus_id=_CORPUS_ID,
                document__ticker=ticker.upper(),
                document__period_end=date.fromisoformat(storage_period),
                document__report_type=report_type,
                document__consolidated=consolidated,
                lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                is_active=False,
                mechanical_acceptance="pending",
                retrieval_acceptance="pending",
                answer_acceptance="pending",
            )
            .order_by("-created_at")
            .first()
        )

    @staticmethod
    def _snapshot(version, *, ticker: str, code: str, manifest_sha256: str | None = None) -> dict[str, Any] | None:
        if code in _UI_PARTITIONS_BY_CODE or code == "TS05":
            rule = next((item for item in approved_chat_unit_rules(ticker=ticker.upper(), business_code=code)
                         if item.get("sha256") == str(manifest_sha256 or "").lower()), None)
        else:
            rule = approved_manifest_rule_for_code(ticker=ticker.upper(), business_code=code)
        if rule is None:
            return None
        metadata = version.source_metadata if isinstance(version.source_metadata, dict) else {}
        collection = metadata.get("g2_ui_snapshots_by_manifest")
        snapshot = collection.get(rule["sha256"]) if isinstance(collection, dict) else None
        if not isinstance(snapshot, dict):
            # Backward-compatible single-envelope import. Multi-envelope
            # versions deliberately have no ambiguous legacy pointer.
            snapshot = metadata.get("g2_ui_snapshot")
        if not isinstance(snapshot, dict) or snapshot.get("schema") != "g2-ui-chat-snapshot/v1":
            return None
        source = snapshot.get("manifest_source") if isinstance(snapshot.get("manifest_source"), dict) else {}
        if (
            (approved_chat_unit_rule if rule.get("new_chat_unit") else approved_manifest_rule)(
                filename=str(source.get("filename") or ""),
                sha256=str(source.get("sha256") or ""),
            ) is None
            or str(source.get("sha256") or "").lower() != str(rule["sha256"]).lower()
            or str(snapshot.get("manifest_sha256") or source.get("sha256") or "").lower() != str(rule["sha256"]).lower()
        ):
            return None
        if version.lifecycle != KnowledgeDocumentVersion.Lifecycle.STAGED or version.is_active:
            return None
        if version.mechanical_acceptance != "pending" or version.retrieval_acceptance != "pending" or version.answer_acceptance != "pending":
            return None
        return snapshot

    @staticmethod
    def _new_unit_candidates(version, *, ticker: str, code: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for rule in approved_chat_unit_rules(ticker=ticker, business_code=code):
            snapshot = G2TestSnapshotRelationshipRepository._snapshot(
                version, ticker=ticker, code=code, manifest_sha256=rule["sha256"],
            )
            if snapshot is not None:
                candidates.append((rule, snapshot))
        return candidates

    def _answer_new_unit(
        self, text: str, *, partition: str, code: str, auth: AuthorizationContext,
        obligation: Obligation, requested_tickers: tuple[str, ...],
        source_named_auxiliary_tickers: tuple[str, ...] = (),
    ) -> Answer:
        if auth.tenant_key != "public":
            return _missing("g2_snapshot_tenant_unsupported", "Nguồn thử chỉ khả dụng trong phạm vi công khai đã duyệt.")
        version = self._version(auth.tenant_key, partition, code)
        if version is None:
            return _missing("g2_test_snapshot_unavailable", "Chưa có bản nguồn thử nghiệm đã nạp trong kho dữ liệu.")
        candidates = self._new_unit_candidates(version, ticker=partition, code=code)
        selection_operation = (
            str(obligation.requirements.operation or "lookup")
            if code == "CN06" and obligation.requirements is not None
            else str(obligation.operation or "lookup")
        )
        if code == _PT01_CODE:
            selected = select_pt01_pair_candidate(
                candidates,
                ui_partition=partition,
                text=text,
                operation=str(obligation.operation or "lookup"),
                fetch_all=bool(obligation.fetch_all),
                requested_tickers=requested_tickers,
                tenant_key=auth.tenant_key,
            )
        else:
            selected = select_exact_snapshot_candidate(
                candidates,
                business_code=code,
                ui_partition=partition,
                text=text,
                operation=selection_operation,
                fetch_all=bool(obligation.fetch_all),
                requested_tickers=requested_tickers,
            )
        if selected is None:
            return _missing("g2_query_scope_unsupported", "Không tìm thấy một bản nguồn đã duyệt khớp chính xác với mã, tổ chức, vai trò, phạm vi và ngày được yêu cầu.")
        rule, snapshot = selected
        manifest = snapshot.get("manifest") if isinstance(snapshot.get("manifest"), dict) else {}
        queries = manifest.get("queries")
        if not isinstance(queries, list) or len(queries) != 1 or not isinstance(queries[0], dict):
            return _missing("g2_query_template_invalid", "Bản nguồn thử không có một mẫu truy vấn đã ghim.")
        query = queries[0]
        canonical = canonical_from_snapshot(snapshot)
        if canonical is None:
            return _missing("g2_canonical_snapshot_invalid", "Bản nguồn chuẩn hóa không khớp hàm băm đã ghim.")
        qt07_details = qt07_rule_details(manifest, rule) if code == "QT07" else None
        if code == "QT07":
            if qt07_details is None or not qt07_canonical_packet_supports_pair(canonical, manifest, rule):
                return _missing("g2_canonical_snapshot_invalid", "Cặp tài liệu nguồn QT07 không khớp dữ liệu đã ghim.")
            documents = [item for item in canonical.get("documents", ())
                         if isinstance(item, dict) and str(item.get("id") or "") in qt07_details["doc_ids"]]
            if len(documents) != 2:
                return _missing("g2_source_document_invalid", "Không thể liên kết đúng hai tài liệu QT07 đã ghim.")
            source_version_id = ""
        else:
            documents = [item for item in canonical.get("documents", ())
                         if isinstance(item, dict) and str(item.get("id") or "") == str(query.get("document_id") or "")]
            if len(documents) != 1:
                return _missing("g2_source_document_invalid", "Không thể liên kết bản nguồn với đúng tài liệu đã ghim.")
            source_version_id = str(documents[0].get("source_version_id") or "")
            if not source_version_id:
                return _missing("g2_source_version_invalid", "Tài liệu không có định danh phiên bản nguồn đã ghim.")
        request_payload = {
            "snapshot": snapshot,
            "business_code": code,
            "observed_as_of": None if code == "QT07" else (str(query.get("observed_as_of") or query.get("as_of") or "") or None),
            "query_text": str(text),
            "requested_tickers": list(requested_tickers),
            "source_role_filter": "",
            "source_table_query_operation": str(manifest.get("source_table_query_operation") or "") or None,
        }
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        try:
            with tempfile.TemporaryDirectory(prefix="g2-ui-new-unit-") as temp_name:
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
            return _missing("g2_native_worker_unavailable", "Không thể xác minh bản nguồn thử qua bộ truy vấn đã khóa.")
        if completed.returncode != 0 or output.get("status") != "PASS":
            return _missing(
                "g2_native_review_refused",
                "Bản nguồn thử chưa vượt qua kiểm tra review/native; không có kết quả được trả.",
                diagnostic_metadata=_worker_failure_metadata(completed.returncode, output),
            )
        native_answer = output.get("answer")
        if not isinstance(native_answer, dict):
            return _missing("g2_native_answer_invalid", "Bộ truy vấn nguồn không trả về câu trả lời hợp lệ.")
        try:
            if code == "CN06":
                from ai_chat.infrastructure.cn06_asset_allowance_chat_contract import (
                    bind_worker_answer_for_chat,
                    load_packet_for_rule,
                    validate_exact_caller_question,
                )

                packet = load_packet_for_rule(rule)
                validate_exact_caller_question(
                    packet,
                    text=text,
                    entities=requested_tickers,
                    operation=selection_operation,
                    fetch_all=bool(obligation.fetch_all),
                    knowledge_as_of=getattr(obligation.requirements, "knowledge_as_of", None),
                    period_from=getattr(obligation.requirements, "requested_period_from", None),
                    period_to=getattr(obligation.requirements, "requested_period_to", None),
                    requested_scope="consolidated",
                    qualitative_concept=getattr(obligation.requirements, "qualitative_concept", None),
                )
                bound_claim, bound_receipts, bound = bind_worker_answer_for_chat(
                    packet=packet,
                    native_answer=native_answer,
                    manifest_filename=str((snapshot.get("manifest_source") or {}).get("filename") or rule.get("filename") or ""),
                    manifest_sha256=str(snapshot.get("manifest_sha256") or ""),
                )
                claims = [bound_claim]
                receipts = tuple(EvidenceReceipt(
                    evidence_id=str(item["evidence_id"]),
                    source_type=str(item["source_type"]),
                    source_ref=str(item.get("source_ref") or ""),
                    claim_scope=str(item["claim_scope"]),
                    metadata=dict(item.get("metadata") or {}),
                ) for item in bound_receipts)
                selected_scope = str(bound_claim["claim_scope"])
                native_answer = dict(native_answer)
                native_answer["claims"] = claims
                native_answer["evidence"] = [dict(item) for item in bound_receipts]
                native_answer["text"] = str(bound["native_answer_text"])
            elif code == _PT01_CODE:
                bound = bind_pt01_common_control(
                    native_answer,
                    canonical,
                    manifest,
                    manifest_sha256=str(snapshot.get("manifest_sha256") or ""),
                )
                pt01_claim = dict(bound["claims"][0])
                pt01_claim.update({
                    "ticker": "FOX",
                    "ui_partition_ticker": "FOX",
                    "native_source_ticker": "FOX",
                })
                claims = [pt01_claim]
                receipts = tuple(
                    EvidenceReceipt(
                        evidence_id=str(item["evidence_id"]),
                        source_type=str(item["source_type"]),
                        source_ref=str(item.get("source_ref") or ""),
                        claim_scope=str(item["claim_scope"]),
                        metadata=dict(item.get("metadata") or {}),
                    )
                    for item in bound["evidence"]
                )
                selected_scope = _PT01_RESULT_ID
                native_answer = bound
            elif code == "QT07":
                bound = bind_native_pair_answer(
                    native_answer, canonical, manifest, rule,
                    manifest_sha256=str(snapshot.get("manifest_sha256") or ""),
                )
                claims = [dict(bound["claim"])]
                receipts = tuple(EvidenceReceipt(
                    evidence_id=str(item["evidence_id"]),
                    source_type=str(item["source_type"]),
                    source_ref=str(item.get("source_ref") or ""),
                    claim_scope=str(item["claim_scope"]),
                    metadata=dict(item.get("metadata") or {}),
                ) for item in bound["evidence"])
                selected_scope = str(bound["claim_scope"])
                native_answer = dict(native_answer)
                native_answer["claims"] = claims
                native_answer["evidence"] = [dict(item) for item in bound["evidence"]]
            else:
                claims, receipts, selected_scope = _bind_new_unit_answer(
                    native_answer, canonical, manifest, code=code,
                    document_id=str(documents[0].get("id") or ""),
                    source_version_id=source_version_id,
                    manifest_sha256=str(snapshot.get("manifest_sha256") or ""),
                    policy_rule=rule if code == "TS05" else None,
                    source_role_rule=rule if code == "QT06" else None,
                    source_canonical_sha256=str((snapshot.get("canonical") or {}).get("sha256") or "") if code == "QT06" else None,
                    manifest_filename=str((snapshot.get("manifest_source") or {}).get("filename") or "") if code == "QT06" else None,
                )
        except (TypeError, ValueError, KeyError):
            return _missing("g2_native_source_binding_invalid", "Không thể liên kết kết quả và trích dẫn với các dòng nguồn đã chọn.")
        if source_named_auxiliary_tickers and code == "SH01":
            auxiliary = {str(value).upper() for value in source_named_auxiliary_tickers}
            if auxiliary != {"FPT"}:
                return _missing("g2_source_alias_scope_invalid", "Không thể xác minh bí danh của tổ chức trong đúng nguồn đã duyệt.")
            for claim in claims:
                claim["source_named_auxiliary_tickers"] = ["FPT"]
            receipts = tuple(
                EvidenceReceipt(
                    evidence_id=receipt.evidence_id,
                    source_type=receipt.source_type,
                    source_ref=receipt.source_ref,
                    claim_scope=receipt.claim_scope,
                    metadata={**receipt.metadata, "source_named_auxiliary_tickers": ["FPT"]},
                )
                for receipt in receipts
            )
        elif source_named_auxiliary_tickers and code != "SH05":
            return _missing("g2_source_alias_scope_invalid", "Không thể xác minh bí danh của tổ chức trong đúng nguồn đã duyệt.")
        routing = dict(native_answer.get("routing_metadata") or {})
        routing.update({
            "g2_test_snapshot": True,
            "test_corpus_id": self.corpus_id,
            "test_business_code": code,
            "test_unit_key": snapshot.get("unit_key"),
            "test_source_document_id": str(documents[0].get("id") or "") if code != "QT07" else None,
            "test_source_document_ids": [str(item.get("id") or "") for item in documents] if code == "QT07" else None,
            "test_source_version_ids": [str(item.get("source_version_id") or "") for item in documents] if code == "QT07" else None,
            "test_manifest_sha256": str(snapshot.get("manifest_sha256") or ""),
            "snapshot_lifecycle": "staged",
            "is_active": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "source_known_as_of": None,
            "publication_at": None,
            "complete_source_coverage": bool(claims) and all(
                claim.get("g2_source_table_coverage") is True
                and claim.get("complete_source_coverage") is True
                for claim in claims
            ),
            "coverage_status": (
                "complete_disclosed_list"
                if claims and all(claim.get("g2_source_table_coverage") is True for claim in claims)
                else "partial"
            ),
            "complete": bool(claims) and all(
                claim.get("g2_source_table_coverage") is True
                and claim.get("complete_source_coverage") is True
                for claim in claims
            ),
            "chat_storage_database_read": True,
            "native_database_used": output.get("native_database_used"),
            "b35_entrypoint_sha256": output.get("entrypoint_sha256"),
            "query_result_id": selected_scope if code in {"SH05", "QT07"} else None,
            "query_result_ids": [selected_scope] if code in {"SH05", "QT07"} and selected_scope else [],
        })
        return Answer(
            state=str(native_answer.get("state") or "partial"),
            text=str(native_answer.get("text") or ""),
            capability_id="relationship_graph",
            claims=tuple(claims),
            evidence=receipts,
            degradation=native_answer.get("degradation"),
            routing_metadata=routing,
        )

    def answer(self, text: str, *, ticker: str, auth: AuthorizationContext, obligation: Obligation) -> Answer | None:
        code = _business_code(obligation)
        if code in {"QT03", "QT04", "SH01", "SH02", "SH04", "SH05", "PT01", "TS05", "QT06", "QT07", "CN06"}:
            partitions = _ui_partitions_for_code(code)
            requested = self._obligation_tickers(obligation, ticker)
            matching = tuple(value for value in requested if value in partitions)
            if len(set(matching)) != 1 or (ticker and str(ticker).upper() not in partitions):
                return _missing("g2_issuer_scope_ambiguous", "Không thể cô lập một tổ chức nguồn và vai trò đã duyệt trong câu hỏi này.")
            partition = matching[0]
            extras = tuple(value for value in requested if value not in partitions)
            if code == "PT01":
                return self._answer_new_unit(
                    text, partition=partition, code=code, auth=auth,
                    obligation=obligation, requested_tickers=tuple(requested),
                )
            if extras:
                if code not in {"SH01", "SH05"} or auth.tenant_key != "public":
                    return _missing("g2_issuer_scope_ambiguous", "Không thể cô lập một tổ chức nguồn và vai trò đã duyệt trong câu hỏi này.")
                version = self._version(auth.tenant_key, partition, code)
                candidates = self._new_unit_candidates(version, ticker=partition, code=code) if version is not None else []
                if code == "SH01":
                    # Bind aliases against the exact selected envelope, not
                    # the union of names from every approved SH01 envelope.
                    # The selected query must itself bind its subject/object
                    # IDs and selected source rows to this canonical document.
                    source_candidate = select_exact_snapshot_candidate(
                        candidates,
                        business_code=code,
                        ui_partition=partition,
                        text=text,
                        operation=str(obligation.operation or "lookup"),
                        fetch_all=bool(obligation.fetch_all),
                        requested_tickers=tuple(requested),
                    )
                    if source_candidate is None:
                        return _missing("g2_issuer_scope_ambiguous", "Không thể cô lập một tổ chức nguồn và vai trò đã duyệt trong câu hỏi này.")
                    candidates = [source_candidate]
                source_named = _source_named_auxiliary_tickers(
                    candidates,
                    text=text,
                    partition=partition,
                    requested=extras,
                )
                if source_named != set(extras):
                    return _missing("g2_issuer_scope_ambiguous", "Không thể cô lập một tổ chức nguồn và vai trò đã duyệt trong câu hỏi này.")
                # Keep the report partition bound to the approved manifest.
                # Source-named entity tickers do not become a second issuer.
                requested = (partition,)
            return self._answer_new_unit(
                text, partition=partition, code=code, auth=auth,
                obligation=obligation, requested_tickers=requested,
                source_named_auxiliary_tickers=tuple(sorted(extras)),
            )
        eligible = {"VSH", "FPT"} if code == "QT01" else {"VSH"} if code in {"QT02", "QT05"} else set()
        if code == "TS04":
            eligible = {"VSH"}
        obligation_tickers = self._obligation_tickers(obligation, ticker)
        matching_tickers = tuple(value for value in obligation_tickers if value in eligible)
        if code and matching_tickers and len(set(matching_tickers)) > 1:
            return _missing("g2_multi_issuer_unsupported", "Bản nguồn thử chỉ hỗ trợ một tổ chức trong mỗi lượt hỏi.")
        if not self._supported(obligation, ticker):
            if set(obligation.relation_predicates).intersection(_CODE_BY_PREDICATE) and any(
                value in {"VSH", "FPT"} for value in obligation_tickers
            ):
                return _missing("g2_query_scope_unsupported", "Bản nguồn thử không hỗ trợ ghép các loại quan hệ trong cùng một câu hỏi.")
            return self.fallback.answer(text, ticker=ticker, auth=auth, obligation=obligation)

        if matching_tickers and str(ticker).upper() not in matching_tickers:
            return _missing("g2_source_ticker_mismatch", "Không thể ghép các tổ chức trong câu hỏi với một nguồn đã duyệt duy nhất.")
        if code is None:
            return self.fallback.answer(text, ticker=ticker, auth=auth, obligation=obligation)
        version = self._version(auth.tenant_key, ticker, code)
        snapshot = self._snapshot(version, ticker=ticker, code=code) if version is not None else None
        if snapshot is None:
            return _missing("g2_test_snapshot_unavailable", "Chưa có bản nguồn thử nghiệm đã nạp trong kho dữ liệu.")

        allowed_operations = (
            {"lookup", "list", "complete_set"} if code == "QT01"
            else {"lookup", "list"} if code == "TS04"
            else {"lookup", "complete_set"}
        )
        if obligation.operation not in allowed_operations:
            return _missing("g2_test_operation_unsupported", "Bản nguồn thử không hỗ trợ phép đếm, so sánh, giao hoặc loại trừ quan hệ.")
        if code == "QT01" and _qt01_temporal_request(text):
            return _missing("qt01_membership_time_unsupported", "Nguồn QT01 chỉ hỗ trợ truy vấn bảng đã công bố; không xác định chức vụ tại ngày, nhiệm kỳ hoặc hiện tại.")
        if code == "QT01" and _qt01_role_specific_request(text):
            return _missing("qt01_role_specific_filter_unsupported", "Bản thử chỉ hỗ trợ các vai trò được ghi trong toàn bộ bảng nguồn đã duyệt.")
        if code == "QT01" and _qt01_count_request(text):
            return _missing("qt01_count_unsupported", "Bản nguồn thử chỉ hỗ trợ các dòng được ghi trong bảng; không xác nhận số lượng hoặc tính đầy đủ của danh sách.")
        if code in {"QT02", "QT05"} and _qt01_count_request(text):
            return _missing(
                "g2_role_count_unsupported",
                "Nguồn thử ghi nhận từng chức danh, nhưng chưa đủ căn cứ xác nhận số lượng chức danh.",
            )
        if code in {"QT02", "QT05"} and _is_current_request(text):
            return _missing("source_observation_not_current", "Nguồn thử chỉ ghi nhận chức danh tại ngày 31/12/2025; không xác nhận chức danh hiện tại.")
        requested_day = _explicit_day(text) if code in {"QT02", "QT05"} else None
        if code in {"QT02", "QT05"} and requested_day != _SOURCE_DAY:
            return _missing("source_observation_date_unavailable", "Bản nguồn thử chỉ có quan sát tại ngày 31/12/2025; không thể kết luận cho ngày khác hoặc khi chưa nêu ngày.")

        ts04_request = None
        storage_document = None
        if code == "TS04":
            from ai_chat.infrastructure.g2_ui_ts04_snapshot_adapter import (
                Ts04Refusal,
                _query_targets,
                load_candidate_manifest,
            )

            manifest_source = snapshot.get("manifest_source") if isinstance(snapshot.get("manifest_source"), dict) else {}
            try:
                import base64

                manifest_raw = base64.b64decode(str(manifest_source.get("base64") or ""), validate=True)
                manifest = load_candidate_manifest(
                    manifest_raw,
                    filename=str(manifest_source.get("filename") or ""),
                )
                ts04_request = _ts04_source_context_request(
                    text=text,
                    ticker=ticker,
                    tenant_key=auth.tenant_key,
                    obligation=obligation,
                )
                _query_targets(manifest, ts04_request)
            except (ValueError, TypeError) as exc:
                code_value = getattr(exc, "code", "ts04_request_invalid")
                return _missing(str(code_value), "Nguồn thử chỉ hỗ trợ các truy vấn vận hành trong ngữ cảnh báo cáo 2025 đã giới hạn.")

            document = version.document
            version_metadata = version.source_metadata if isinstance(version.source_metadata, dict) else {}
            snapshots = version_metadata.get("g2_ui_snapshots_by_manifest")
            selected_snapshot = snapshots.get(str(manifest_source.get("sha256") or "")) if isinstance(snapshots, dict) else snapshot
            storage_document = {
                "tenant_key": document.tenant_key,
                "corpus_id": document.corpus_id,
                "ticker": document.ticker,
                "report_type": document.report_type,
                "version_tag": manifest.get("version_tag", ""),
                "period_end": document.period_end.isoformat() if document.period_end else None,
                "consolidated": document.consolidated,
                "lifecycle": version.lifecycle,
                "is_active": version.is_active,
                "mechanical_acceptance": version.mechanical_acceptance,
                "retrieval_acceptance": version.retrieval_acceptance,
                "answer_acceptance": version.answer_acceptance,
                "source_metadata": {
                    "g2_ui_snapshots_by_manifest": {
                        str(manifest_source.get("sha256") or ""): selected_snapshot,
                    },
                },
            }

        request_payload = {
            "snapshot": snapshot,
            "business_code": code,
            "observed_as_of": requested_day,
            "query_text": str(text),
            "source_role_filter": _qt02_raw_role_filter(text, code) or "",
        }
        if code == "TS04":
            request_payload["ts04_request"] = ts04_request
            request_payload["storage_document"] = storage_document
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        try:
            with tempfile.TemporaryDirectory(prefix="g2-ui-request-") as temp_name:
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
            return _missing("g2_native_worker_unavailable", "Không thể xác minh bản nguồn thử qua bộ truy vấn đã khóa.")
        if completed.returncode != 0 or output.get("status") != "PASS":
            return _missing(
                "g2_native_review_refused",
                "Bản nguồn thử chưa vượt qua kiểm tra review/native; không có kết quả được trả.",
                diagnostic_metadata=_worker_failure_metadata(completed.returncode, output),
            )

        native_answer = output.get("answer")
        if not isinstance(native_answer, dict):
            return _missing("g2_native_answer_invalid", "Bộ truy vấn nguồn không trả về câu trả lời hợp lệ.")
        raw_evidence = native_answer.get("evidence") or []
        evidence_by_scope_and_source_id: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for item in raw_evidence:
            if not isinstance(item, dict) or not item.get("evidence_id"):
                continue
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            claim_scope = str(item.get("claim_scope") or "")
            relation_id = str(metadata.get("relation_id") or "")
            if claim_scope and relation_id and claim_scope != relation_id:
                return _missing("g2_native_evidence_scope_invalid", "Một dẫn chứng có hai phạm vi bản ghi không khớp nhau.")
            scope = claim_scope or relation_id
            key = (scope, str(item["evidence_id"]))
            evidence_by_scope_and_source_id.setdefault(key, []).append(item)
        scoped_claims: list[dict[str, Any]] = []
        scoped_receipts: list[EvidenceReceipt] = []
        for raw_claim in native_answer.get("claims", []):
            if not isinstance(raw_claim, dict):
                continue
            claim = dict(raw_claim)
            assertion_id = str(claim.get("source_observation_assertion_id") or "").strip()
            source_ids = claim.get("evidence_ids") or ()
            if isinstance(source_ids, str):
                source_ids = (source_ids,)
            if not assertion_id or not isinstance(source_ids, (list, tuple)) or not source_ids:
                return _missing("g2_native_claim_provenance_invalid", "Một khẳng định nguồn thiếu liên kết bản ghi hoặc dẫn chứng.")
            remapped: list[str] = []
            source_to_scoped: dict[str, str] = {}
            for raw_id in dict.fromkeys(str(value) for value in source_ids if value):
                candidates = evidence_by_scope_and_source_id.get((assertion_id, raw_id), [])
                if len(candidates) != 1:
                    return _missing("g2_native_claim_evidence_missing", "Không tìm thấy dẫn chứng nguồn gắn với một khẳng định.")
                item = candidates[0]
                scoped_id = "g2-source-" + hashlib.sha256(
                    f"{assertion_id}\0{raw_id}".encode("utf-8")
                ).hexdigest()
                source_to_scoped[raw_id] = scoped_id
                remapped.append(scoped_id)
                original_metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
                metadata = dict(original_metadata)
                metadata.setdefault("source_relation_id", metadata.get("relation_id"))
                metadata.setdefault("source_claim_scope", item.get("claim_scope"))
                metadata["source_evidence_id"] = raw_id
                metadata["source_observation_assertion_id"] = assertion_id
                if code == "SH04":
                    # Native may provide claim_scope without relation_id; bind
                    # both only after the receipt matched this exact assertion.
                    metadata["relation_id"] = assertion_id
                metadata["evidence_id"] = scoped_id
                scoped_receipts.append(EvidenceReceipt(
                    evidence_id=scoped_id,
                    source_type="reviewed_source_evidence",
                    source_ref=str(metadata.get("document_version_id") or ""),
                    claim_scope=assertion_id,
                    metadata=metadata,
                ))
            claim["claim_scope"] = assertion_id
            claim["evidence_ids"] = remapped
            for key in ("source_observation_evidence_ids", "source_evidence_ids"):
                raw_refs = claim.get(key)
                if isinstance(raw_refs, str):
                    raw_refs = (raw_refs,)
                if isinstance(raw_refs, (list, tuple)):
                    if any(str(value) not in source_to_scoped for value in raw_refs if value):
                        return _missing("g2_native_observation_evidence_invalid", "Liên kết dẫn chứng quan sát không khớp các dẫn chứng của khẳng định.")
                    claim[key] = [source_to_scoped[str(value)] for value in raw_refs if str(value) in source_to_scoped]
            object_name = str(claim.get("object_name") or "").strip()
            if object_name and str(claim.get("predicate") or "").upper() in {
                "HAS_BOARD_MEMBER", "HAS_EXECUTIVE", "HAS_CHIEF_ACCOUNTANT",
            }:
                claim["members"] = [object_name]
            scoped_claims.append(claim)
        evidence = tuple(scoped_receipts)
        routing = dict(native_answer.get("routing_metadata") or {})
        routing.update({
            "g2_test_snapshot": True,
            "test_corpus_id": _CORPUS_ID,
            "snapshot_lifecycle": "staged",
            "is_active": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "complete_source_coverage": False,
            "human_approval_id": snapshot.get("human_approval_id"),
            "b35_entrypoint_sha256": output.get("entrypoint_sha256"),
            "native_database_used": output.get("native_database_used"),
            "chat_storage_database_read": True,
            "b35_native_query_text": output.get("native_query_text"),
            "source_role_filter": output.get("source_role_filter"),
            "test_business_code": code,
            "test_source_document_id": snapshot.get("manifest", {}).get("queries", [{}])[0].get("document_id"),
        })
        if code in {"QT02", "QT05"}:
            routing.update({
                "source_observed_as_of": requested_day,
                "source_observed_as_of_precision": "day",
                "source_time_basis": "point_observation",
            })
        elif code == "SH04":
            routing.update({
                "source_observed_as_of": "2025-12-31",
                "source_observed_as_of_precision": "day",
                "source_time_basis": "point_observation",
                "source_known_as_of": None,
                "publication_at": None,
                "complete_source_coverage": False,
                "coverage_status": "partial",
                "mht_native_ticker_is_storage_partition_only": True,
            })
        elif code == "QT01":
            routing.update({
                "coverage_status": "partial",
                "source_table_scope_only": True,
                "complete_source_coverage": False,
            })
        answer_state = str(native_answer.get("state") or "partial")
        degradation = native_answer.get("degradation")
        answer_text = str(native_answer.get("text") or "")
        if code == "QT01":
            answer_state = "partial"
            degradation = "g2_selected_source_table_only"
        if code == "SH04" and len(scoped_claims) == 1:
            claim = scoped_claims[0]
            percent = str(claim.get("equity_percent") or "")
            subject_name = str(claim.get("subject_name") or "").strip()
            object_name = str(claim.get("object_name") or "").strip()
            if not percent or not subject_name or not object_name or str(claim.get("source_observed_as_of") or "") != "2025-12-31":
                return _missing("sh04_visual_result_incomplete", "Chưa thể liên kết phần trăm với đúng mũi tên đã được xem xét.")
            answer_text = (
                f"Theo sơ đồ sở hữu, {subject_name} được thể hiện bằng mũi tên nắm {percent}% vốn của "
                f"{object_name} tại ngày 31/12/2025. Đây là quan sát trực quan giới hạn ở mũi tên trong nguồn; "
                "không xác nhận đường sở hữu pháp lý, quyền kiểm soát, hiệu lực liên tục hay danh sách cổ đông đầy đủ."
            )
        return Answer(
            state=answer_state,
            text=answer_text,
            capability_id="relationship_graph",
            claims=tuple(scoped_claims),
            evidence=evidence,
            degradation=degradation,
            routing_metadata=routing,
        )
