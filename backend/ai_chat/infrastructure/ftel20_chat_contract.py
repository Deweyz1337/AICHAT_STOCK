"""Source-pinned adapter for the accepted FTEL20 current-Chat packet."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from ai_chat.domain.contracts import Answer, AnswerRequirements, EvidenceReceipt, Obligation

_PROFILE_REL = Path("output/r3_g2_ui_20261007/full_runtime_enable001/ftel20_chat_product_overlay003/runtime/ftel20_runtime_profile002.json")
_PROFILE_SHA256 = "264e0f80dbffd8031a04a13074232bb1c0988cc58a13d4102177dcfa531a8f67"
_HELPER_REL = Path("output/r3_g2_ui_20261007/full_runtime_enable001/ftel20_chat_product_overlay003/runtime/ftel20_chat_runtime_helper002.py")
_HELPER_SHA256 = "255b3f0f3619918d30bc3cd33b22efcdf3b973187f7e0c675bd9bc0463fbbbd8"
_MANIFEST_SET_SHA256 = "22693f679c8d8c8b3bd28b2f0eb74d3c80ac232e8403181e2732df283204a75d"
CONCEPT_ID = "g2_ftel20_conditional_related_party_point_balance"
UNIT_FAMILY = "ftel20_conditional_related_party_point_balance"
TEST_CORPUS_ID = "g2-bounded-chat-test-20261007"
BALANCE_TYPES = frozenset({"trade_receivable", "trade_payable", "advance_paid", "advance_received"})
BUSINESS_CODES = frozenset({"CN01", "CN03"})


class FTEL20ChatError(ValueError):
    pass


def _project_root() -> Path:
    for candidate in (Path.cwd(), *Path(__file__).resolve().parents):
        if (candidate / _PROFILE_REL).is_file():
            return candidate.resolve()
    raise FTEL20ChatError("ftel20_profile_unavailable")


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_semantics(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _json_semantics(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_semantics(item) for item in value]
    return value


def _review_clock(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise FTEL20ChatError("ftel20_review_snapshot_missing")
    from datetime import datetime
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise FTEL20ChatError("ftel20_review_snapshot_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise FTEL20ChatError("ftel20_review_snapshot_timezone_missing")
    return value


def reporter_partition(packet) -> str:
    values = {
        str((item.get("rule") or {}).get("ticker") or "").upper()
        for item in packet.index.get("units", [])
        if isinstance(item, dict)
    }
    values.discard("")
    if len(values) != 1:
        raise FTEL20ChatError("ftel20_reporter_partition_invalid")
    return next(iter(values))


@lru_cache(maxsize=1)
def runtime_packet():
    root = _project_root()
    helper_path = root / _HELPER_REL
    profile_path = root / _PROFILE_REL
    if not helper_path.is_file() or _sha_file(helper_path) != _HELPER_SHA256:
        raise FTEL20ChatError("ftel20_helper_pin_mismatch")
    if not profile_path.is_file() or _sha_file(profile_path) != _PROFILE_SHA256:
        raise FTEL20ChatError("ftel20_profile_pin_mismatch")
    spec = importlib.util.spec_from_file_location("ftel20_pinned_runtime_helper", helper_path)
    if spec is None or spec.loader is None:
        raise FTEL20ChatError("ftel20_helper_import_failed")
    helper = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = helper
    spec.loader.exec_module(helper)
    packet = helper.load_runtime_packet(profile_path, expected_profile_sha256=_PROFILE_SHA256)
    if packet.index_sha256 != _MANIFEST_SET_SHA256:
        raise FTEL20ChatError("ftel20_manifest_set_pin_mismatch")
    return helper, packet


def approved_manifest_rules() -> dict[str, dict[str, Any]]:
    """Derive registry rules only from the frozen reviewed manifest-set pin."""
    _helper, packet = runtime_packet()
    result: dict[str, dict[str, Any]] = {}
    for entry in packet.index.get("units", []):
        if not isinstance(entry, dict):
            raise FTEL20ChatError("ftel20_unit_index_invalid")
        rule = entry.get("rule")
        if (
            not isinstance(rule, dict)
            or rule.get("g2_ftel20_conditional_related_party_balance") is not True
            or rule.get("unit_key") != entry.get("unit_key")
            or rule.get("sha256") != entry.get("sha256")
            or rule.get("filename") != entry.get("filename")
            or rule.get("business_code") not in BUSINESS_CODES
            or rule.get("balance_type") not in BALANCE_TYPES
        ):
            raise FTEL20ChatError("ftel20_unit_rule_invalid")
        if str(entry.get("filename")) in result:
            raise FTEL20ChatError("ftel20_unit_filename_ambiguous")
        unit = _helper.resolve_exact_caller(
            packet,
            str(entry.get("caller_question") or ""),
            requested_tickers=(str(rule.get("ticker") or "").upper(),),
        )
        test_corpus_id = str(unit.manifest.get("test_corpus_id") or "")
        if (
            unit.entry != entry
            or unit.manifest.get("unit_key") != entry.get("unit_key")
            or test_corpus_id != TEST_CORPUS_ID
        ):
            raise FTEL20ChatError("ftel20_unit_manifest_scope_invalid")
        result[str(entry["filename"])] = {
            **rule,
            "test_corpus_id": test_corpus_id,
            "manifest_path": str(entry["path"]),
        }
    if len(result) != 20:
        raise FTEL20ChatError("ftel20_unit_registry_count_invalid")
    return result


def unit_for_manifest(manifest: Mapping[str, Any], manifest_rule: Mapping[str, Any]):
    helper, packet = runtime_packet()
    unit_key = str(manifest.get("unit_key") or "")
    entries = [item for item in packet.index.get("units", []) if isinstance(item, dict) and item.get("unit_key") == unit_key]
    if len(entries) != 1:
        raise FTEL20ChatError("ftel20_manifest_unit_unregistered")
    entry = entries[0]
    rule = dict(manifest_rule)
    rule.pop("manifest_path", None)
    test_corpus_id = str(rule.pop("test_corpus_id", "") or "")
    if (
        rule != entry.get("rule")
        or manifest.get("unit_key") != entry.get("unit_key")
        or str(manifest.get("artifacts", {}).get("canonical", {}).get("sha256") or "").lower() != str(entry.get("canonical_sha256") or "").lower()
        or str(manifest.get("native_answer_key") or "") != str(entry.get("unit_key") or "")
    ):
        raise FTEL20ChatError("ftel20_manifest_source_pin_mismatch")
    unit = helper.resolve_exact_caller(
        packet, str(entry.get("caller_question") or ""), requested_tickers=(reporter_partition(packet),),
    )
    if (
        unit.manifest != dict(manifest)
        or unit.entry != entry
        or test_corpus_id != TEST_CORPUS_ID
        or unit.manifest.get("test_corpus_id") != test_corpus_id
    ):
        raise FTEL20ChatError("ftel20_manifest_packet_mismatch")
    return helper, packet, unit


def resolve_exact_caller(
    text: str,
    *,
    ticker: str | None = None,
    requested_tickers: tuple[str, ...] | list[str] = (),
    operation: str = "lookup",
    fetch_all: bool = False,
    knowledge_as_of: str | None = None,
    period_from: str | None = None,
    period_to: str | None = None,
    requested_date: str | None = None,
    observed_as_of: str | None = None,
    requested_scope: str | None = None,
):
    helper, packet = runtime_packet()
    partition = reporter_partition(packet)
    symbols = tuple(str(value).upper() for value in requested_tickers if value)
    if ticker:
        symbols = tuple(dict.fromkeys((*symbols, str(ticker).upper())))
    if symbols and symbols != (partition,):
        raise FTEL20ChatError("ftel20_reporter_partition_conflict")
    unit = helper.resolve_exact_caller(
        packet, text, requested_tickers=symbols, operation=operation, fetch_all=fetch_all,
        knowledge_as_of=knowledge_as_of, period_from=period_from, period_to=period_to,
        requested_date=requested_date, observed_as_of=observed_as_of, requested_scope=requested_scope,
    )
    return helper, packet, unit


def is_ftel20_obligation(obligation: Obligation) -> bool:
    requirements = obligation.requirements
    return bool(
        requirements is not None
        and requirements.qualitative_concept == CONCEPT_ID
        and tuple(requirements.required_concepts) == (CONCEPT_ID,)
    )


def query_scope_from_obligation(obligation: Obligation) -> dict[str, Any]:
    requirements = obligation.requirements
    if (
        requirements is None
        or obligation.kind != "document_fact"
        or obligation.concept_id != CONCEPT_ID
        or obligation.operation != "lookup"
        or obligation.fetch_all
        or obligation.answer_role != "direct"
        or obligation.relation_predicates
        or tuple(obligation.entities) != (reporter_partition(runtime_packet()[1]),)
        or tuple(requirements.required_concepts) != (CONCEPT_ID,)
        or requirements.qualitative_concept != CONCEPT_ID
        or requirements.metric_keys or requirements.facets or requirements.unresolved
        or requirements.operation != "lookup"
        or requirements.requested_scope != "consolidated"
        or requirements.completeness_required
        or requirements.knowledge_as_of not in (None, "")
        or requirements.requested_period_from is not None
        or requirements.requested_period_to is not None
        or requirements.period_kind != "point"
        or requirements.requested_unit is not None
    ):
        raise FTEL20ChatError("ftel20_obligation_scope_invalid")
    return {
        "requested_tickers": (reporter_partition(runtime_packet()[1]),),
        "operation": "lookup",
        "fetch_all": False,
        "knowledge_as_of": requirements.knowledge_as_of,
        "period_from": None,
        "period_to": None,
        "requested_date": requirements.requested_period.isoformat() if requirements.requested_period else None,
        "observed_as_of": requirements.requested_period.isoformat() if requirements.requested_period else None,
        "requested_scope": requirements.requested_scope,
    }


def build_answer_from_worker(
    snapshot: Mapping[str, Any],
    manifest_rule: Mapping[str, Any],
    *,
    caller_text: str,
    native_answer: Mapping[str, Any],
    obligation: Obligation,
    requested_tickers: tuple[str, ...] | list[str],
) -> Answer:
    helper, packet, unit = unit_for_manifest(snapshot.get("manifest") or {}, manifest_rule)
    scope = query_scope_from_obligation(obligation)
    dto = helper.build_repository_dto(
        packet,
        caller_text=caller_text,
        native_answer=native_answer,
        native_query=unit.query,
        obligation_id=obligation.obligation_id,
        requested_tickers=requested_tickers,
        operation=scope["operation"],
        fetch_all=scope["fetch_all"],
        knowledge_as_of=scope["knowledge_as_of"],
        period_from=scope["period_from"],
        period_to=scope["period_to"],
        requested_date=scope["requested_date"],
        observed_as_of=scope["observed_as_of"],
        requested_scope=scope["requested_scope"],
    )
    claim = copy.deepcopy(dto["claim"])
    claim.update({
        # The helper's canonical claim labels the row family.  Current Chat's
        # obligation validator uses the reviewed concept namespace; project
        # that route label here without changing any Source or Native field.
        "concept_id": CONCEPT_ID,
        # The checked manifest query and admitted Native row carry this exact
        # point. Keep it as a point coordinate for the semantic validator.
        "period": str(unit.query["as_of"]),
        "ftel20_unit_key": unit.entry["unit_key"],
        "ftel20_native_answer_text": dto["native_answer_text"],
        "ftel20_binding_json": json.dumps(dto["binding"], ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    })
    receipts = tuple(EvidenceReceipt(
        evidence_id=str(item["evidence_id"]),
        source_type=str(item["source_type"]),
        source_ref=str(item["source_ref"]),
        claim_scope=str(item["claim_scope"]),
        metadata=copy.deepcopy(item["metadata"]),
    ) for item in dto["receipts"])
    return Answer(
        state="partial",
        text=str(dto["native_answer_text"]),
        capability_id=str(dto["capability_id"]),
        claims=(claim,),
        evidence=receipts,
        degradation=str(dto["degradation"]),
        routing_metadata={**copy.deepcopy(dto["routing_metadata"]), "ftel20_unit_key": unit.entry["unit_key"]},
    )


def _replace_review_clocks(answer: Mapping[str, Any], review_clock: str) -> dict[str, Any]:
    helper, _packet = runtime_packet()
    clock = _review_clock(review_clock)
    clocks: list[str] = []
    helper._normalize_review_clock_values(copy.deepcopy(dict(answer)), clocks)
    if not clocks or len(set(clocks)) != 1:
        raise FTEL20ChatError("ftel20_native_review_clock_invalid")
    def replace_value(value):
        if isinstance(value, dict):
            return {key: (clock if key == "review_snapshot_as_of" else replace_value(child)) for key, child in value.items()}
        if isinstance(value, (list, tuple)):
            return [replace_value(child) for child in value]
        return value
    return replace_value(copy.deepcopy(dict(answer)))


def validate_final_claim_and_receipts(
    claim: Mapping[str, Any], receipts: tuple[EvidenceReceipt, ...], obligation: Obligation,
) -> bool:
    """Rebuild the final Chat DTO from pinned Native+canonical bytes and exact two-step IDs."""
    return _validate_claim_and_receipts(claim, receipts, obligation, component_phase=False)


def validate_presentation_claim_and_receipts(
    claim: Mapping[str, Any], receipts: tuple[EvidenceReceipt, ...],
) -> bool:
    """Rebuild the final DTO when the presentation guard has no Obligation object."""
    try:
        helper, packet = runtime_packet()
        unit_key = str(claim.get("ftel20_unit_key") or "")
        entries = [
            entry for entry in packet.index.get("units", [])
            if isinstance(entry, dict) and entry.get("unit_key") == unit_key
        ]
        if len(entries) != 1 or not claim.get("obligation_id"):
            return False
        entry = entries[0]
        unit = helper.resolve_exact_caller(
            packet,
            str(entry.get("caller_question") or ""),
            requested_tickers=(reporter_partition(packet),),
        )
        if unit.entry != entry:
            return False
        point = date.fromisoformat(str(unit.query.get("as_of") or ""))
        requirements = AnswerRequirements(
            required_concepts=(CONCEPT_ID,),
            operation="lookup",
            requested_period=point,
            period_kind="point",
            requested_scope="consolidated",
            qualitative_concept=CONCEPT_ID,
            completeness_required=False,
        )
        obligation = Obligation(
            obligation_id=str(claim["obligation_id"]),
            kind="document_fact",
            entities=(reporter_partition(packet),),
            concept_id=CONCEPT_ID,
            period=point.isoformat(),
            operation="lookup",
            evidence_requirement="document",
            fetch_all=False,
            query_text=str(entry.get("caller_question") or ""),
            requirements=requirements,
            answer_role="direct",
        )
        return validate_final_claim_and_receipts(claim, receipts, obligation)
    except Exception:
        return False


def validate_component_claim_and_receipts(
    claim: Mapping[str, Any], receipts: tuple[EvidenceReceipt, ...], obligation: Obligation,
) -> bool:
    """Validate the exact first executor binding before the plan adds its final step."""
    return _validate_claim_and_receipts(claim, receipts, obligation, component_phase=True)


def _validate_claim_and_receipts(
    claim: Mapping[str, Any], receipts: tuple[EvidenceReceipt, ...], obligation: Obligation,
    *, component_phase: bool,
) -> bool:
    try:
        scope = query_scope_from_obligation(obligation)
        if not is_ftel20_obligation(obligation):
            return False
        text = str(obligation.query_text or "")
        helper, packet, unit = resolve_exact_caller(
            text,
            requested_tickers=scope["requested_tickers"],
            operation=scope["operation"], fetch_all=scope["fetch_all"],
            knowledge_as_of=scope["knowledge_as_of"], period_from=scope["period_from"],
            period_to=scope["period_to"], requested_date=scope["requested_date"],
            observed_as_of=scope["observed_as_of"], requested_scope=scope["requested_scope"],
        )
        if unit.entry["unit_key"] != claim.get("ftel20_unit_key"):
            return False
        stored_binding = json.loads(str(claim.get("ftel20_binding_json") or ""))
        clock = _review_clock(str(claim.get("review_snapshot_as_of") or ""))
        if stored_binding.get("review_snapshot_as_of") != clock:
            return False
        native_answer, native_query = helper.load_pinned_native_answer(packet, unit)
        if _json_semantics(native_query) != _json_semantics(unit.query):
            return False
        native_answer = _replace_review_clocks(native_answer, clock)
        dto = helper.build_repository_dto(
            packet, caller_text=text, native_answer=native_answer, native_query=native_query,
            obligation_id=obligation.obligation_id, requested_tickers=scope["requested_tickers"],
            operation=scope["operation"], fetch_all=scope["fetch_all"],
            knowledge_as_of=scope["knowledge_as_of"], period_from=scope["period_from"],
            period_to=scope["period_to"], requested_date=scope["requested_date"],
            observed_as_of=scope["observed_as_of"], requested_scope=scope["requested_scope"],
        )
        expected_binding_json = json.dumps(dto["binding"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if str(claim.get("ftel20_binding_json") or "") != expected_binding_json:
            return False
        expected_claim = copy.deepcopy(dto["claim"])
        expected_claim.update({
            "concept_id": CONCEPT_ID,
            "period": str(unit.query["as_of"]),
            "ftel20_unit_key": unit.entry["unit_key"],
            "ftel20_native_answer_text": dto["native_answer_text"],
            "ftel20_binding_json": expected_binding_json,
        })
        step_ids = []
        for receipt in receipts:
            ids = receipt.metadata.get("g2_execution_step_ids")
            if not isinstance(ids, (list, tuple)):
                return False
            if step_ids and list(ids) != step_ids:
                return False
            step_ids = list(ids)
        complete_steps = [f"step-1:{reporter_partition(packet)}", "step-1"]
        expected_steps = complete_steps[:1] if component_phase else complete_steps
        if step_ids != expected_steps or claim.get("obligation_id") != obligation.obligation_id:
            return False
        expected_receipts = [EvidenceReceipt(
            evidence_id=str(item["evidence_id"]), source_type=str(item["source_type"]),
            source_ref=str(item["source_ref"]), claim_scope=str(item["claim_scope"]),
            metadata=copy.deepcopy(item["metadata"]),
        ) for item in dto["receipts"]]
        expected_answer = Answer(
            state="partial", text=str(dto["native_answer_text"]), capability_id=str(dto["capability_id"]),
            claims=(expected_claim,), evidence=tuple(expected_receipts), degradation=str(dto["degradation"]),
            routing_metadata=copy.deepcopy(dto["routing_metadata"]),
        )
        from ai_chat.application.planned_execution import _bind_component
        for step_id in expected_steps:
            expected_answer = _bind_component(expected_answer, step_id, obligation.obligation_id)
        if _json_semantics(dict(claim)) != _json_semantics(expected_answer.claims[0]):
            return False
        if len(receipts) != len(expected_answer.evidence):
            return False
        for actual, expected in zip(receipts, expected_answer.evidence):
            if (
                actual.evidence_id != expected.evidence_id
                or actual.source_type != expected.source_type
                or actual.source_ref != expected.source_ref
                or actual.claim_scope != expected.claim_scope
                or _json_semantics(actual.metadata) != _json_semantics(expected.metadata)
            ):
                return False
        return True
    except Exception:
        return False
