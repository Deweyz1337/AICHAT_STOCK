"""Source-bound tickerless TC02 packet adapter for one exact caller template.

The technical storage partition is intentionally not a Source/Native ticker.
Every caller, canonical, Native answer, review, and receipt check is delegated
to the immutable data contract copied into this isolated candidate.
"""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import hashlib
from pathlib import Path
from typing import Any, Mapping

from ai_chat.infrastructure.tc02_bank_branch_chat_contract import (
    ClosedPacket,
    ContractError,
    _canonical_bytes,
    load_closed_packet,
    validate_caller_request,
)


CONCEPT_ID = "g2_tc02_bank_branch_deposit_point"
MANIFEST_FILENAME = "tc02_bank_branch_chat_manifest001.json"


class TC02ChatError(ValueError):
    """The packet, original caller, or delivered result is outside this unit."""


def _registry_rule():
    from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules_for_code

    matches = tuple(
        rule for rule in approved_chat_unit_rules_for_code(business_code="TC02")
        if isinstance(rule, dict)
        and rule.get("filename") == MANIFEST_FILENAME
        and rule.get("g2_tc02_bank_branch_chat") is True
    )
    if len(matches) != 1:
        raise TC02ChatError("tc02_manifest_rule_missing_or_ambiguous")
    return matches[0]


def _same_rule(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    return all(left.get(key) == right.get(key) for key in (
        "filename", "manifest_path", "sha256", "ticker", "native_ticker",
        "business_codes", "unit_key", "g2_tc02_bank_branch_chat",
    ))


@lru_cache(maxsize=1)
def _load_registered_packet() -> tuple[dict[str, Any], ClosedPacket]:
    rule = _registry_rule()
    path = Path(str(rule.get("manifest_path") or ""))
    expected = str(rule.get("sha256") or "").lower()
    if not path.is_file() or len(expected) != 64:
        raise TC02ChatError("tc02_manifest_pin_missing")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise TC02ChatError("tc02_manifest_unreadable") from exc
    if hashlib.sha256(raw).hexdigest() != expected:
        raise TC02ChatError("tc02_manifest_hash_mismatch")
    packet = load_closed_packet(path)
    if (
        packet.manifest_path.resolve() != path.resolve()
        or packet.manifest.get("status") != "INACTIVE_PENDING_ROOT_REVIEW"
        or packet.manifest.get("source_scope", {}).get("source_ticker") is not None
        or packet.manifest.get("source_scope", {}).get("native_query_ticker") != ""
        or rule.get("native_ticker") is not None
        or rule.get("ticker") != ""
        or tuple(rule.get("business_codes") or ()) != ("TC02",)
    ):
        raise TC02ChatError("tc02_registered_packet_scope_mismatch")
    return rule, packet


def validate_normalized_obligation(
    obligation: Any, *, text: str, ticker: str | None = None,
) -> tuple[dict[str, Any], ClosedPacket] | None:
    """Validate the exact normalized point obligation without ticker inference."""
    pair = source_tickerless_query_packet(text, ticker)
    if pair is None:
        return None
    rule, packet = pair
    requirements = getattr(obligation, "requirements", None)
    if (
        requirements is None
        or getattr(obligation, "kind", None) != "document_fact"
        or getattr(obligation, "concept_id", None) != CONCEPT_ID
        or getattr(obligation, "operation", None) != "lookup"
        or getattr(obligation, "fetch_all", True) is not False
        or getattr(obligation, "answer_role", None) != "direct"
        or tuple(getattr(obligation, "entities", ()) or ())
        or tuple(getattr(obligation, "relation_predicates", ()) or ())
        or str(getattr(obligation, "query_text", "")) != str(text)
        or tuple(getattr(requirements, "required_concepts", ()) or ()) != (CONCEPT_ID,)
        or getattr(requirements, "qualitative_concept", None) != CONCEPT_ID
        or getattr(requirements, "operation", None) != "lookup"
        or getattr(requirements, "period_kind", None) != "point"
        or str(getattr(requirements, "requested_period", ""))[:10] != str(packet.manifest["query_template"]["as_of"])
        or tuple(getattr(requirements, "requested_periods", ()) or ())
        or getattr(requirements, "requested_period_from", None) is not None
        or getattr(requirements, "requested_period_to", None) is not None
        or getattr(requirements, "requested_scope", None) != "consolidated"
        or getattr(requirements, "completeness_required", False)
        or getattr(requirements, "knowledge_as_of", None) not in (None, "")
        or getattr(requirements, "requested_unit", None) is not None
        or getattr(requirements, "metric_keys", ())
        or getattr(requirements, "facets", ())
        or getattr(requirements, "unresolved", ())
    ):
        return None
    return rule, packet


def validate_obligation(request: Any, obligation: Any) -> tuple[dict[str, Any], ClosedPacket] | None:
    """Return the exact reviewed packet only for the server-marked point lookup."""
    context = getattr(request, "context", None)
    if not isinstance(context, dict) or context.get("g2_tc02_source_tickerless") is not True:
        return None
    pair = source_tickerless_context_packet(request)
    if pair is None:
        return None
    rule, _packet = pair
    validated = validate_normalized_obligation(
        obligation,
        text=str(getattr(request, "text", "")),
        ticker=getattr(request, "ticker", None),
    )
    if validated is None or not _same_rule(rule, validated[0]):
        return None
    return validated


def build_answer_from_packet(
    *, rule: Mapping[str, Any], packet: ClosedPacket, obligation_id: str,
):
    """Project the already accepted Native answer without changing its facts."""
    from ai_chat.domain.contracts import Answer, EvidenceReceipt

    if not _same_rule(rule, _registry_rule()):
        raise TC02ChatError("tc02_manifest_rule_changed")
    source_ids = [str(item.get("evidence_id") or "") for item in packet.citations]
    native_claim = packet.claim
    if len(source_ids) != 15 or len(set(source_ids)) != 15 or list(native_claim.get("evidence_ids") or ()) != source_ids:
        raise TC02ChatError("tc02_native_citation_set_invalid")
    # The executor's established component binder rewrites nested evidence
    # lists in place. A shallow copy would mutate the cached, hash-verified
    # Native packet and make later closure checks compare against tainted data.
    claim = deepcopy(native_claim)
    claim.update({
        "g2_test_snapshot": True,
        "test_business_code": "TC02",
        "test_unit_key": str(packet.manifest.get("unit_key") or "tc02_baf_bank_branch_point_01"),
        "test_manifest_sha256": str(rule.get("sha256") or "").lower(),
        "test_source_document_id": packet.source_document.get("id"),
        "test_source_version_id": packet.source_document.get("source_version_id"),
        "concept_id": CONCEPT_ID,
        "g2_tc02_native_answer_text": str(packet.answer.get("text") or ""),
        "g2_tc02_binding": {
            "manifest_filename": MANIFEST_FILENAME,
            "manifest_sha256": str(rule.get("sha256") or "").lower(),
            "native_answer_sha256": _semantic_digest(packet.answer),
            "source_document_id": packet.source_document.get("id"),
            "source_version_id": packet.source_document.get("source_version_id"),
            "canonical_record_id": packet.selected_balance.get("id"),
        },
    })
    receipts = []
    for item in packet.citations:
        evidence_id = str(item.get("evidence_id") or "")
        metadata = dict(item.get("metadata") or {})
        metadata.update({
            "g2_test_snapshot": True,
            "g2_source_scoped_evidence_id": evidence_id,
            "source_evidence_id": evidence_id,
        })
        receipts.append(EvidenceReceipt(
            evidence_id=evidence_id,
            source_type=str(item.get("source_type") or ""),
            source_ref=str(item.get("source_ref") or ""),
            claim_scope=str(item.get("claim_scope") or ""),
            metadata=metadata,
        ))
    answer = packet.answer
    return Answer(
        state=str(answer.get("state") or "partial"),
        text=str(answer.get("text") or ""),
        capability_id=str(answer.get("capability_id") or "document_explanation"),
        claims=(claim,),
        evidence=tuple(receipts),
        degradation=answer.get("degradation"),
        routing_metadata=dict(answer.get("routing_metadata") or {}),
    )


def exact_original_caller_packet(
    *,
    text: str,
    explicit_payload_ticker: str | None,
    known_as_of: str | None,
    prior_context: Mapping[str, Any] | None,
    explicit_payload_capability_id: str | None = None,
    explicit_payload_requested_tickers: Any = None,
) -> tuple[dict[str, Any], ClosedPacket] | None:
    """Match only the locked original question before text ticker discovery.

    Explicit payload ticker, prior intent/ticker state, a known-as-of cutoff,
    or any non-template clause keeps the normal route and cannot be stripped.
    """
    if (
        explicit_payload_ticker not in (None, "")
        or known_as_of not in (None, "")
        or explicit_payload_capability_id not in (None, "")
        or explicit_payload_requested_tickers not in (None, (), [])
    ):
        return None
    context = prior_context if isinstance(prior_context, Mapping) else {}
    if (
        context.get("ticker") not in (None, "")
        or context.get("intent_context")
        or context.get("requested_tickers") not in (None, (), [])
    ):
        return None
    if (
        context.get("resolved_query_text")
        or context.get("intent_unresolved_entity")
        or context.get("capability_id")
    ):
        return None
    try:
        rule, packet = _load_registered_packet()
        validate_caller_request(packet, {
            "text": text,
            "ticker": explicit_payload_ticker,
            "requested_tickers": explicit_payload_requested_tickers or [],
            "knowledge_as_of": known_as_of,
        })
    except (ContractError, TC02ChatError, OSError, KeyError, TypeError, ValueError):
        return None
    return rule, packet


def source_tickerless_context_packet(request: Any) -> tuple[dict[str, Any], ClosedPacket] | None:
    """Revalidate the server-written route marker at compiler and execution seams."""
    context = getattr(request, "context", None)
    if not isinstance(context, dict) or context.get("g2_tc02_source_tickerless") is not True:
        return None
    if (
        getattr(request, "capability_id", None) not in (None, "")
        or getattr(request, "known_as_of", None) not in (None, "")
        or getattr(request, "ticker", None) not in (None, "")
        or context.get("g2_tc02_original_payload_ticker") not in (None, "")
        or context.get("g2_tc02_original_known_as_of") not in (None, "")
        or context.get("requested_tickers") not in ((), [], None)
        or context.get("ticker") not in (None, "")
        or context.get("intent_context")
        or context.get("resolved_query_text")
    ):
        return None
    return exact_original_caller_packet(
        text=str(getattr(request, "text", "")),
        explicit_payload_ticker=context.get("g2_tc02_original_payload_ticker"),
        known_as_of=context.get("g2_tc02_original_known_as_of"),
        prior_context={},
    )


def source_tickerless_query_packet(text: str, ticker: str | None) -> tuple[dict[str, Any], ClosedPacket] | None:
    """Revalidate an admitted document obligation at the repository boundary."""
    if ticker not in (None, ""):
        return None
    try:
        rule, packet = _load_registered_packet()
        validate_caller_request(packet, {
            "text": text,
            "ticker": ticker,
            "requested_tickers": [],
        })
    except (ContractError, TC02ChatError, OSError, KeyError, TypeError, ValueError):
        return None
    return rule, packet


def validate_chat_claim_and_receipts(
    claim: Mapping[str, Any],
    receipts: tuple[Any, ...],
    *,
    rule: Mapping[str, Any],
    packet: ClosedPacket,
    expected_obligation_id: str | None = None,
) -> bool:
    """Close the complete adapted claim and all receipts to the Native packet."""
    try:
        if (
            not isinstance(claim, Mapping)
            or rule.get("filename") != MANIFEST_FILENAME
            or not _same_rule(rule, _registry_rule())
            or packet.manifest_path.resolve() != Path(str(rule.get("manifest_path") or "")).resolve()
            or hashlib.sha256(packet.manifest_path.read_bytes()).hexdigest() != str(rule.get("sha256") or "").lower()
        ):
            return False
        native_claim = packet.claim
        native_answer = packet.answer
        # This is a cached, hash-verified packet. Nested amount/evidence lists
        # must stay immutable while constructing the adapted expected claim.
        expected = deepcopy(native_claim)
        expected.update({
            "g2_test_snapshot": True,
            "test_business_code": "TC02",
            "test_unit_key": str(packet.manifest.get("unit_key") or "tc02_baf_bank_branch_point_01"),
            "test_manifest_sha256": str(rule.get("sha256") or "").lower(),
            "test_source_document_id": packet.source_document.get("id"),
            "test_source_version_id": packet.source_document.get("source_version_id"),
            "concept_id": CONCEPT_ID,
            "g2_tc02_native_answer_text": str(native_answer.get("text") or ""),
            "g2_tc02_binding": {
                "manifest_filename": MANIFEST_FILENAME,
                "manifest_sha256": str(rule.get("sha256") or "").lower(),
                "native_answer_sha256": _semantic_digest(native_answer),
                "source_document_id": packet.source_document.get("id"),
                "source_version_id": packet.source_document.get("source_version_id"),
                "canonical_record_id": packet.selected_balance.get("id"),
            },
            "verification_status": "verified",
        })
        if expected_obligation_id is not None:
            expected["obligation_id"] = expected_obligation_id
        source_ids = [str(item.get("evidence_id") or "") for item in packet.citations]
        native_claim_ids = [str(value) for value in (native_claim.get("evidence_ids") or ())]
        if native_claim_ids != source_ids:
            return False
        by_source: dict[str, Any] = {}
        for item in receipts:
            if isinstance(item, Mapping):
                metadata = item.get("metadata") or {}
                evidence_id = item.get("evidence_id")
            else:
                metadata = getattr(item, "metadata", {}) or {}
                evidence_id = getattr(item, "evidence_id", None)
            source_id = str(metadata.get("source_evidence_id") or evidence_id or "")
            if not source_id or source_id in by_source:
                return False
            by_source[source_id] = item
        if len(source_ids) != 15 or len(set(source_ids)) != 15 or set(by_source) != set(source_ids):
            return False
        remapped: dict[str, str] = {}
        expected_receipts = []
        step_sequences = set()
        for raw in source_ids:
            actual = by_source[raw]
            metadata = dict(getattr(actual, "metadata", {}) or {})
            if (
                metadata.get("g2_test_snapshot") is not True
                or metadata.get("g2_source_scoped_evidence_id") != raw
                or metadata.get("source_evidence_id") != raw
            ):
                return False
            steps = metadata.get("g2_execution_step_ids")
            if (
                not isinstance(steps, (list, tuple))
                or not 1 <= len(steps) <= 2
                or not all(isinstance(step, str) and step for step in steps)
                or len(set(steps)) != len(steps)
                or metadata.get("g2_execution_step_id") != steps[-1]
            ):
                return False
            step_sequences.add(tuple(steps))
            expected_id = raw
            for step in steps:
                expected_id = "execution:" + hashlib.sha256(f"{step}|{expected_id}".encode("utf-8")).hexdigest()[:40]
            if getattr(actual, "evidence_id", None) != expected_id:
                return False
            remapped[raw] = expected_id
            expected_receipts.append((raw, actual))
        if len(step_sequences) != 1:
            return False
        expected["evidence_ids"] = [remapped[item] for item in source_ids]
        amounts = expected.get("amounts")
        if not isinstance(amounts, list) or len(amounts) != 1:
            return False
        amounts[0] = dict(amounts[0])
        native_amount_ids = [str(value) for value in (native_claim.get("amounts", [{}])[0].get("evidence_ids") or ())]
        if (
            len(native_amount_ids) != 15
            or len(set(native_amount_ids)) != 15
            or set(native_amount_ids) != set(source_ids)
        ):
            return False
        amounts[0]["evidence_ids"] = [remapped[item] for item in native_amount_ids]
        amount_lineage = amounts[0].get("source_lineage_evidence_ids")
        if isinstance(amount_lineage, list):
            amounts[0]["source_lineage_evidence_ids"] = [
                remapped.get(str(item), item) for item in amount_lineage
            ]
        lineage_ids = expected.get("source_lineage_evidence_ids")
        if isinstance(lineage_ids, list):
            expected["source_lineage_evidence_ids"] = [
                remapped.get(str(item), item) for item in lineage_ids
            ]
        if _canonical_bytes(dict(claim)) != _canonical_bytes(expected):
            return False
        # Compare each complete receipt, with only the execution namespace
        # fields added by the established component binder.
        native_by_id = {str(item.get("evidence_id") or ""): item for item in packet.citations}
        for raw, actual in expected_receipts:
            native = native_by_id[raw]
            execution_steps = next(iter(step_sequences))
            expected_metadata = dict(native.get("metadata") or {})
            expected_metadata.update({
                "g2_test_snapshot": True,
                "g2_source_scoped_evidence_id": raw,
                "source_evidence_id": raw,
                "g2_execution_step_ids": list(execution_steps),
                "g2_execution_step_id": execution_steps[-1],
            })
            expected_receipt = {
                "evidence_id": remapped[raw],
                "source_type": native.get("source_type"),
                "source_ref": native.get("source_ref"),
                "claim_scope": native.get("claim_scope"),
                "metadata": expected_metadata,
            }
            actual_receipt = {
                "evidence_id": actual.evidence_id,
                "source_type": actual.source_type,
                "source_ref": actual.source_ref,
                "claim_scope": actual.claim_scope,
                "metadata": dict(actual.metadata or {}),
            }
            if _canonical_bytes(expected_receipt) != _canonical_bytes(actual_receipt):
                return False
        return True
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def _semantic_digest(value: Any) -> str:
    import hashlib
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()
