from __future__ import annotations

import copy
import ast
import hashlib
import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from ai_chat.domain.contracts import Answer, EvidenceReceipt


ROOT = Path("D:/VSCode/AICHAT_STOCK")
DATA_DIR = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/sh09_hcs_acquisition_chat_candidate002"
DATA_HELPER_PATH = DATA_DIR / "helper/sh09_hcs_acquisition_chat_contract001.py"
DATA_HELPER_SHA256 = "5a2b5a298445da5a241498a59474b27dbf61470786446a80cdb2ab2bf85323bc"
DATA_MANIFEST_PATH = DATA_DIR / "data/candidate_sh09_hcs_acquisition_chat_manifest001.json"
DATA_MANIFEST_SHA256 = "db2784b24401e7713e89d1cce9f1fe836a48cd0030d95387fdb413ced4194494"
DATA_FREEZE_PATH = DATA_DIR / "candidate_freeze002.json"
DATA_FREEZE_SHA256 = "1b1e1bf95600c4072af1f57c0ae59f6af5eea1b2db72e188d645038eb981b27f"
ROOT_ADAPTER_CONTRACT_PATH = ROOT / "output/r3_g2_acceptance_20261005/sh09_hcs_acquisition_source_candidate001/root_sh09_paired_receipt_production_adapter_expected_contract002.json"
ROOT_ADAPTER_CONTRACT_SHA256 = "7ce0c648bf54df897bddeaca5d4288c5418f1fea3b463f9b5e296c576695fc08"
ROOT_LOCK_PATH = ROOT / "output/r3_g2_acceptance_20261005/sh09_hcs_acquisition_source_candidate001/root_sh09_one_current_chat_data_expected_lock001.json"
ROOT_LOCK_SHA256 = "d9c00ce356ce0bbad522001cb58d312008e7003268e36649f5a773c97de005d9"
DATA_REVIEW_PATH = DATA_DIR / "root_independent_data_helper_review002.json"
DATA_REVIEW_SHA256 = "a0da45cdf9dc0ffb4b354810d98f61000bf25ff60bbd7d0e9e570173878c8228"
PLANNED_EXECUTION_PATH = Path(__file__).resolve().parents[1] / "application/planned_execution.py"
PLANNED_EXECUTION_SHA256 = "eca075320f2c1f81dd562a73513adcd325f0e2c99de4dd127e7c8ad121a9e232"
PLANNED_EXECUTION_PREIMAGE_PATH = ROOT / "output/r3_g2_ui_20261005/full_runtime_enable001/tc05_current_chat_c003_apply002/preimages/backend/ai_chat/application/planned_execution.py"
PLANNED_EXECUTION_PREIMAGE_SHA256 = "a82c921ae3490961a4bd844ddcc73f2056f2ac191a342f8b2f0d4ecbebfd40f7"
HPA_RUNTIME_AUTH_PATH = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/root_sh09_current_hpa_exact_runtime_guard_successor_authorization002.json"
HPA_RUNTIME_AUTH_SHA256 = "52d2f06430da67a9d8437684946855b24e897f0d5fa48a3397396eb63feb4698"
HPA_RUNTIME_BASELINE_SHA256 = "ac1543f952fa0d41e35baf6f7a3cb54b903bde060b93b7b94e533121987c6ff5"
HPA_BIND_MERGE_AST_SHA256 = {
    "_bind_component": "a6ebe927dfaa3e6fdf3d536cf246d9d607025679a96cdd2fa30706cab8ea32f4",
    "_merge": "5f06eeec62a90036e16ddb7d558efcc479c972cf3d4774695894947139c63e56",
}
HPA_EXECUTE_AST_SHA256 = "f88bbcca3e2c6dc6636b7d285da4645dca0c9e75157ed521b9a63adb8189e1ed"
SOURCE_CANONICAL_SHA256 = "754a08dcedacb16ef7da136afa810379a3207ec2c40267d6ac60c47af1045ff2"
NATIVE_PACKET_SHA256 = "2def3a82080cdf103589a2719d547ab3ccbda18ad62cae8bb25cb59ec73e0d7f"

_REFERENCE_LIST_KEYS = frozenset({
    "evidence_ids",
    "asset_owner_evidence_ids",
    "source_lineage_evidence_ids",
    "source_evidence_ids",
    "source_observation_evidence_ids",
    "industry_evidence_ids",
    "duplicate_evidence_ids",
    "conflicting_evidence_ids",
    "representation_scope_evidence_ids",
    "role_evidence_ids",
    "source_charter_date_evidence_ids",
    "source_charter_title_evidence_ids",
})
_REFERENCE_SCALAR_KEYS = frozenset({"evidence_id", "source_evidence_id", "industry_evidence_id"})
_ADAPTER_METADATA_KEYS = frozenset({
    "g2_test_snapshot",
    "test_manifest_sha256",
    "canonical_record_id",
    "source_evidence_id",
    "g2_source_scoped_evidence_id",
})
_EXECUTION_METADATA_KEYS = frozenset({"g2_execution_step_ids", "g2_execution_step_id"})


class Sh09AdapterRefusal(ValueError):
    """The exact accepted SH09 Native receipt pairs cannot be projected safely."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise Sh09AdapterRefusal(message)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json_sha(value: Any) -> str:
    try:
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise Sh09AdapterRefusal("value is not finite JSON data") from exc
    return _sha(raw)


def _binding_merge_ast(source: bytes) -> tuple[str, str]:
    try:
        tree = ast.parse(source.decode("utf-8"))
    except (UnicodeDecodeError, SyntaxError) as exc:
        raise Sh09AdapterRefusal("planned execution source cannot be parsed") from exc
    found = {
        node.name: ast.dump(node, include_attributes=False)
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in {"_bind_component", "_merge"}
    }
    _require(set(found) == {"_bind_component", "_merge"}, "planned execution bind/merge functions are missing")
    return found["_bind_component"], found["_merge"]


def _runtime_ast_sha256(source: bytes, names: set[str]) -> dict[str, str]:
    try:
        tree = ast.parse(source.decode("utf-8"))
    except (UnicodeDecodeError, SyntaxError) as exc:
        raise Sh09AdapterRefusal("planned execution source cannot be parsed") from exc
    found = {
        node.name: _sha(ast.dump(node, include_attributes=False).encode("utf-8"))
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names
    }
    _require(set(found) == names, "authorized planned-execution functions are missing")
    return found


def _validate_hpa_runtime_authorization(planned_path: Path, planned_raw: bytes) -> None:
    auth = _read_json_pin(HPA_RUNTIME_AUTH_PATH, HPA_RUNTIME_AUTH_SHA256, "Root SH09/HPA runtime authorization")
    _require(
        auth.get("schema") == "g2-root-sh09-exact-current-hpa-runtime-guard-successor-authorization/v1"
        and auth.get("status") == "AUTHORIZED_ISOLATED_EXACT_GUARD_SUCCESSOR_ONLY"
        and auth.get("lane") == "SH09_current_HPA_runtime_repair",
        "Root SH09/HPA runtime authorization scope changed",
    )
    _require(
        auth.get("original_runtime_SHA256_retained") == HPA_RUNTIME_BASELINE_SHA256
        and auth.get("current_runtime_SHA256_allowed_exactly") == PLANNED_EXECUTION_SHA256,
        "Root SH09/HPA runtime hash transition changed",
    )
    baseline = auth.get("immutable_original_planned_baseline")
    reviewed_current = auth.get("reviewed_applied_current_planned_runtime")
    _require(isinstance(baseline, Mapping) and isinstance(reviewed_current, Mapping), "Root SH09/HPA runtime file pins are missing")
    baseline_path = Path(str(baseline.get("path"))).resolve()
    current_path = Path(str(reviewed_current.get("path"))).resolve()
    _require(baseline.get("sha256") == HPA_RUNTIME_BASELINE_SHA256, "Root SH09/HPA runtime baseline digest changed")
    _require(current_path == (ROOT / "backend/ai_chat/application/planned_execution.py").resolve(), "Root SH09/HPA runtime path changed")
    try:
        baseline_raw = baseline_path.read_bytes()
        reviewed_current_raw = current_path.read_bytes()
    except OSError as exc:
        raise Sh09AdapterRefusal("Root SH09/HPA runtime bytes are unavailable") from exc
    _require(_sha(baseline_raw) == HPA_RUNTIME_BASELINE_SHA256, "Root SH09/HPA immutable runtime baseline changed")
    _require(_sha(reviewed_current_raw) == PLANNED_EXECUTION_SHA256, "Root SH09/HPA applied runtime bytes changed")
    permitted_paths = auth.get("permitted_loaded_planned_module_paths")
    _require(isinstance(permitted_paths, list), "Root-authorized planned-module paths are missing")
    permitted_resolved_paths = {Path(str(item)).resolve() for item in permitted_paths}
    _require(planned_path.resolve() in permitted_resolved_paths, "loaded planned-execution path is not Root-authorized")
    _require(_sha(planned_raw) == PLANNED_EXECUTION_SHA256, "loaded planned-execution bytes differ from Root's exact candidate")
    loaded_module = sys.modules.get("ai_chat.application.planned_execution")
    _require(loaded_module is not None, "actual planned-execution module is not imported")
    loaded_file = getattr(loaded_module, "__file__", None)
    _require(isinstance(loaded_file, str) and loaded_file, "actual planned-execution module path is missing")
    loaded_path = Path(loaded_file).resolve()
    _require(loaded_path in permitted_resolved_paths, "actual imported planned-execution path is not Root-authorized")
    loaded_spec = getattr(loaded_module, "__spec__", None)
    loaded_origin = getattr(loaded_spec, "origin", None)
    _require(
        isinstance(loaded_origin, str) and Path(loaded_origin).resolve() == loaded_path,
        "actual imported planned-execution origin differs from its module path",
    )
    try:
        loaded_raw = loaded_path.read_bytes()
    except OSError as exc:
        raise Sh09AdapterRefusal("actual imported planned-execution bytes are unavailable") from exc
    _require(
        _sha(loaded_raw) == PLANNED_EXECUTION_SHA256 and loaded_raw == planned_raw,
        "actual imported planned-execution bytes differ from the guarded candidate",
    )
    _require(
        _runtime_ast_sha256(planned_raw, {"_bind_component", "_merge"}) == HPA_BIND_MERGE_AST_SHA256
        and _runtime_ast_sha256(planned_raw, {"execute_resolved_plan"})["execute_resolved_plan"] == HPA_EXECUTE_AST_SHA256,
        "Root SH09/HPA planned-execution AST contract changed",
    )
    _require(
        auth.get("generic_bind_merge_AST_exact") == HPA_BIND_MERGE_AST_SHA256
        and auth.get("candidate_execute_resolved_plan_AST_exact") == HPA_EXECUTE_AST_SHA256,
        "Root SH09/HPA AST authorization changed",
    )
    gate = auth.get("root_current_hpa_apply_gate")
    receipt = auth.get("root_current_hpa_apply_receipt")
    _require(isinstance(gate, Mapping) and isinstance(receipt, Mapping), "Root HPA apply records are missing")
    _read_json_pin(Path(str(gate.get("path"))), str(gate.get("sha256")), "Root HPA exact apply gate")
    _read_json_pin(Path(str(receipt.get("path"))), str(receipt.get("sha256")), "Root HPA exact apply receipt")
    _require(
        auth.get("Source_native_artifact_changes_authorized") is False
        and auth.get("source_factual_or_temporal_changes_authorized") is False
        and auth.get("other_runtime_or_Source_guard_weakening_authorized") is False
        and auth.get("database_write_authorized") is False
        and auth.get("live_apply_authorized") is False
        and auth.get("unreviewed_future_TS07_38e_hash_allowed") is False,
        "Root SH09/HPA authorization was broadened",
    )


def _same_path_pin(candidate: Any, accepted: Any, label: str) -> None:
    _require(isinstance(candidate, Mapping) and isinstance(accepted, Mapping), f"{label} pin is missing")
    left, right = candidate.get("path"), accepted.get("path")
    _require(
        isinstance(left, str) and isinstance(right, str)
        and Path(left).resolve() == Path(right).resolve()
        and candidate.get("sha256") == accepted.get("sha256"),
        f"{label} differs from the independently reviewed pin",
    )


def _read_json_pin(path: Path, expected_sha256: str, label: str) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise Sh09AdapterRefusal(f"{label} is unavailable") from exc
    _require(_sha(raw) == expected_sha256, f"{label} bytes changed")
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Sh09AdapterRefusal(f"{label} is not valid JSON") from exc
    _require(isinstance(value, dict), f"{label} has an invalid shape")
    return value


def _read_data_helper():
    try:
        raw = DATA_HELPER_PATH.read_bytes()
    except OSError as exc:
        raise Sh09AdapterRefusal("accepted SH09 data helper is unavailable") from exc
    _require(_sha(raw) == DATA_HELPER_SHA256, "accepted SH09 data helper changed")
    module_name = "_sh09_hcs_acquisition_chat_contract002_pinned_adapter001"
    module = sys.modules.get(module_name)
    if module is not None:
        return module
    spec = importlib.util.spec_from_file_location(module_name, DATA_HELPER_PATH)
    _require(spec is not None and spec.loader is not None, "accepted SH09 data helper cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_adapter_contract() -> dict[str, Any]:
    contract = _read_json_pin(ROOT_ADAPTER_CONTRACT_PATH, ROOT_ADAPTER_CONTRACT_SHA256, "Root SH09 adapter contract")
    _require(contract.get("schema") == "root-sh09-source-claim-paired-chat-receipt-adapter-contract/v1", "Root SH09 adapter contract schema changed")
    _require(contract.get("status") == "AUTHORIZED_ISOLATED_ADAPTER_PREPARATION_ONLY", "Root SH09 adapter contract does not authorize this isolated adapter")
    _require(contract.get("no_product_worker_registry_live_or_db_write") is True and contract.get("whole_code_accepted") is False, "Root SH09 adapter authority was widened")
    _require(contract.get("source_authority_status") == "NOT_VERIFIED" and contract.get("factual_authority_verified") is False and contract.get("human_direct_fact_approval") is False, "Root SH09 authority flags changed")
    _require(contract.get("complete_source_coverage") is False and contract.get("clock_variation_exception_allowed") is False, "Root SH09 scope or review-clock policy changed")
    _same_path_pin(contract.get("data_expected_lock"), {"path": str(ROOT_LOCK_PATH), "sha256": ROOT_LOCK_SHA256}, "Root SH09 data lock")
    _same_path_pin(contract.get("independent_data_helper_review"), {"path": str(DATA_DIR / "root_independent_data_helper_review002.json"), "sha256": DATA_REVIEW_SHA256}, "SH09 data helper review")
    _same_path_pin(contract.get("data_helper_freeze"), {"path": str(DATA_FREEZE_PATH), "sha256": DATA_FREEZE_SHA256}, "SH09 data helper freeze")
    _same_path_pin(contract.get("frozen_data_manifest"), {"path": str(DATA_MANIFEST_PATH), "sha256": DATA_MANIFEST_SHA256}, "SH09 data manifest")
    preimage = contract.get("planned_execution_preimage")
    _require(
        isinstance(preimage, Mapping)
        and Path(str(preimage.get("path"))).resolve() == (ROOT / "backend/ai_chat/application/planned_execution.py").resolve()
        and preimage.get("sha256") == PLANNED_EXECUTION_PREIMAGE_SHA256,
        "Root SH09 planned-execution preimage pin changed",
    )
    _same_path_pin(contract.get("source_canonical"), {"path": str(ROOT / "output/r3_g2_acceptance_20261005/sh09_hcs_acquisition_source_candidate001/native_candidate002/root_native_actual001/canonical.json"), "sha256": SOURCE_CANONICAL_SHA256}, "SH09 Source canonical")
    _same_path_pin(contract.get("full_native_packet"), {"path": str(ROOT / "output/r3_g2_acceptance_20261005/sh09_hcs_acquisition_source_candidate001/native_candidate002/root_native_actual001/native_answers.json"), "sha256": NATIVE_PACKET_SHA256}, "SH09 full Native packet")
    return contract


def load_verified_profile() -> dict[str, Any]:
    helper = _read_data_helper()
    try:
        profile = helper.load_profile(DATA_MANIFEST_PATH, expected_sha256=DATA_MANIFEST_SHA256)
    except helper.ContractRefusal as exc:
        raise Sh09AdapterRefusal(str(exc)) from exc
    _validate_profile_pins(profile, _load_adapter_contract())
    return profile


def _validate_profile_pins(profile: Mapping[str, Any], contract: Mapping[str, Any]) -> None:
    manifest = profile.get("manifest")
    artifacts = profile.get("artifacts")
    lock = profile.get("root_lock")
    _require(isinstance(manifest, Mapping) and isinstance(artifacts, Mapping) and isinstance(lock, Mapping), "verified SH09 profile is incomplete")
    _require(profile.get("manifest_sha256") == DATA_MANIFEST_SHA256, "SH09 profile manifest digest changed")
    _require(_json_sha(manifest) == profile.get("manifest_object_sha256"), "SH09 profile manifest object changed")
    pins = manifest.get("artifact_pins")
    _require(isinstance(pins, Mapping), "SH09 profile artifact pins are missing")
    _same_path_pin(pins.get("root_data_expected_lock"), contract.get("data_expected_lock"), "SH09 Root data lock")
    _same_path_pin(pins.get("source_canonical"), contract.get("source_canonical"), "SH09 Source canonical")
    _same_path_pin(pins.get("native_answers"), contract.get("full_native_packet"), "SH09 Native packet")
    _same_path_pin(pins.get("source_native_acceptance"), manifest.get("artifact_pins", {}).get("source_native_acceptance"), "SH09 Native formal acceptance")
    _require(profile.get("root_lock") == artifacts.get("root_data_expected_lock"), "SH09 Root lock object differs from its pinned artifact")
    _require(PLANNED_EXECUTION_PATH.is_file(), "candidate planned-execution file is unavailable")
    planned_raw = PLANNED_EXECUTION_PATH.read_bytes()
    _require(_sha(planned_raw) == PLANNED_EXECUTION_SHA256, "candidate planned-execution bytes changed")
    _validate_hpa_runtime_authorization(PLANNED_EXECUTION_PATH, planned_raw)
    preimage_raw = PLANNED_EXECUTION_PREIMAGE_PATH.read_bytes()
    _require(_sha(preimage_raw) == PLANNED_EXECUTION_PREIMAGE_SHA256, "sealed planned-execution preimage changed")
    _require(
        _binding_merge_ast(planned_raw) == _binding_merge_ast(preimage_raw),
        "candidate changed production bind/merge behavior",
    )
    _require(_sha(Path(contract["source_canonical"]["path"]).read_bytes()) == SOURCE_CANONICAL_SHA256, "SH09 Source canonical bytes changed")
    _require(_sha(Path(contract["full_native_packet"]["path"]).read_bytes()) == NATIVE_PACKET_SHA256, "SH09 Native packet bytes changed")
    _require(_sha(ROOT_LOCK_PATH.read_bytes()) == ROOT_LOCK_SHA256, "SH09 Root data lock bytes changed")
    _require(_sha(DATA_FREEZE_PATH.read_bytes()) == DATA_FREEZE_SHA256, "SH09 data helper freeze changed")
    _require(_sha(DATA_REVIEW_PATH.read_bytes()) == DATA_REVIEW_SHA256, "SH09 independent data review changed")


def _chat_receipt_id(scope_id: str, source_evidence_id: str) -> str:
    digest = hashlib.sha256(f"{scope_id}\0{source_evidence_id}".encode("utf-8")).hexdigest()
    return f"g2-sh09-{digest}"


def _collect_reference_fields(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, Mapping):
        for key, child in value.items():
            if isinstance(key, str) and "evidence" in key.casefold():
                found.add(key)
            found.update(_collect_reference_fields(child))
    elif isinstance(value, (list, tuple)):
        for child in value:
            found.update(_collect_reference_fields(child))
    return found


def _remap_references(value: Any, scope_id: str, allowed_source_ids: set[str]) -> Any:
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, child in value.items():
            if key in _REFERENCE_LIST_KEYS:
                _require(isinstance(child, (list, tuple)), f"Native claim {key} is not a reference sequence")
                source_ids = [str(item) for item in child]
                _require(all(item in allowed_source_ids for item in source_ids), f"Native claim {key} crosses its approved Source evidence scope")
                result[key] = [_chat_receipt_id(scope_id, item) for item in source_ids]
            elif key in _REFERENCE_SCALAR_KEYS:
                _require(child is None or str(child) in allowed_source_ids, f"Native claim {key} crosses its approved Source evidence scope")
                result[key] = None if child is None else _chat_receipt_id(scope_id, str(child))
            else:
                result[key] = _remap_references(child, scope_id, allowed_source_ids)
        return result
    if isinstance(value, list):
        return [_remap_references(item, scope_id, allowed_source_ids) for item in value]
    if isinstance(value, tuple):
        return tuple(_remap_references(item, scope_id, allowed_source_ids) for item in value)
    return copy.deepcopy(value)


@dataclass(frozen=True)
class Sh09ChatProjection:
    answer: Answer
    adapter_contract_sha256: str
    manifest_sha256: str
    source_canonical_sha256: str
    native_packet_raw_sha256: str
    native_packet_semantic_sha256: str
    source_record_ids: tuple[str, ...]
    source_evidence_ids: tuple[str, ...]
    source_receipt_pairs: tuple[tuple[str, str], ...]
    context_only_source_evidence_ids: tuple[str, ...]
    review_snapshot_as_of: str


def _project_profile(profile: Mapping[str, Any], raw_request: Mapping[str, Any]) -> Sh09ChatProjection:
    helper = _read_data_helper()
    contract = _load_adapter_contract()
    _validate_profile_pins(profile, contract)
    canonical = profile["artifacts"]["source_canonical"]
    native_packet = profile["artifacts"]["native_answers"]
    try:
        checked = helper.validate_candidate(raw_request, canonical, native_packet, profile)
    except helper.ContractRefusal as exc:
        raise Sh09AdapterRefusal(str(exc)) from exc

    root_lock = profile["root_lock"]
    selected_ids = tuple(str(item) for item in root_lock.get("selected_canonical_record_ids", ()))
    _require(contract.get("independent_queries") == 1 and len(selected_ids) == 1, "SH09 query or selected-record cardinality changed")
    expected_pairs = tuple(
        (str(item.get("source_claim_scope") or ""), str(item.get("source_evidence_id") or ""))
        for item in contract.get("expected_original_receipt_pairs_in_order", ())
        if isinstance(item, Mapping)
    )
    _require(len(expected_pairs) == contract.get("native_original_own_receipt_pairs") == 6, "SH09 Root receipt-pair count changed")
    _require(len(set(expected_pairs)) == 6 and len({scope for scope, _ in expected_pairs}) == 1, "SH09 Root receipt-pair uniqueness/scope changed")
    scope_id = selected_ids[0]
    _require({scope for scope, _ in expected_pairs} == {scope_id}, "SH09 receipt pairs do not bind the selected Source assertion")

    query_name = str(root_lock["approved_query"]["name"])
    native_entry = native_packet.get("answers", {}).get(query_name)
    _require(isinstance(native_entry, Mapping), "accepted SH09 Native answer entry is missing")
    _require(native_entry.get("query") == checked.get("native_query"), "SH09 approved Native query changed")
    native_answer = native_entry.get("answer")
    _require(isinstance(native_answer, Mapping) and native_answer == checked.get("answer"), "SH09 full Native answer changed")
    native_claims = native_answer.get("claims")
    native_receipts = native_answer.get("evidence")
    _require(isinstance(native_claims, list) and len(native_claims) == 1, "SH09 Native claim cardinality changed")
    _require(isinstance(native_receipts, list) and len(native_receipts) == 6, "SH09 Native receipt cardinality changed")

    claim = native_claims[0]
    _require(isinstance(claim, Mapping) and str(claim.get("canonical_record_id")) == scope_id, "SH09 Native claim does not bind the selected Source assertion")
    _require(claim.get("evidence_ids") == [source_id for _, source_id in expected_pairs], "SH09 claim citation order differs from Root's approved pair list")
    discovered = _collect_reference_fields(claim)
    _require(discovered.issubset(_REFERENCE_LIST_KEYS | _REFERENCE_SCALAR_KEYS), "SH09 claim contains an unsupported evidence-reference field")
    cited_source_ids = {source_id for _, source_id in expected_pairs}
    for field_name in discovered:
        field_value = claim.get(field_name)
        if field_name in _REFERENCE_LIST_KEYS and field_value is not None:
            _require(isinstance(field_value, (list, tuple)) and set(str(value) for value in field_value).issubset(cited_source_ids), f"SH09 claim {field_name} references a non-cited Source leaf")

    actual_pairs = []
    receipt_by_pair: dict[tuple[str, str], Mapping[str, Any]] = {}
    for receipt in native_receipts:
        _require(isinstance(receipt, Mapping), "SH09 Native citation row is malformed")
        pair = (str(receipt.get("claim_scope") or ""), str(receipt.get("evidence_id") or ""))
        _require(pair in expected_pairs and pair not in receipt_by_pair, "SH09 Native citation is foreign or duplicated")
        _require(isinstance(receipt.get("metadata"), Mapping), "SH09 Native citation metadata is missing")
        receipt_by_pair[pair] = receipt
        actual_pairs.append(pair)
    _require(tuple(actual_pairs) == expected_pairs, "SH09 Native citation order or tuple set changed")
    source_ids = tuple(str(row.get("id")) for row in canonical.get("evidences", ()) if isinstance(row, Mapping))
    _require(len(source_ids) == contract.get("canonical_evidence_rows") == 8 and len(set(source_ids)) == 8, "SH09 full Source evidence inventory changed")
    _require(canonical.get("observations") and len(canonical["observations"]) == 8, "SH09 full Source observation inventory changed")
    context_only = tuple(str(item) for item in contract.get("source_context_only_evidence_not_in_native_citations", ()))
    _require(len(context_only) == 2 and set(context_only) == set(source_ids) - cited_source_ids, "SH09 context-only Source leaf set changed")

    projected_claim = _remap_references(copy.deepcopy(dict(claim)), scope_id, cited_source_ids)
    projected_claim["claim_scope"] = scope_id
    answer_receipts: list[EvidenceReceipt] = []
    for claim_scope, source_id in expected_pairs:
        raw_receipt = receipt_by_pair[(claim_scope, source_id)]
        source_type, source_ref = raw_receipt.get("source_type"), raw_receipt.get("source_ref")
        _require(isinstance(source_type, str) and source_type and isinstance(source_ref, str) and source_ref, "SH09 Native receipt source identity is missing")
        metadata = copy.deepcopy(dict(raw_receipt["metadata"]))
        _require(metadata.get("source_evidence_id") in (None, source_id), "SH09 Native receipt Source evidence ID conflicts")
        chat_id = _chat_receipt_id(claim_scope, source_id)
        metadata.update({
            "g2_test_snapshot": True,
            "test_manifest_sha256": DATA_MANIFEST_SHA256,
            "canonical_record_id": claim_scope,
            "source_evidence_id": source_id,
            "g2_source_scoped_evidence_id": chat_id,
        })
        answer_receipts.append(EvidenceReceipt(
            evidence_id=chat_id,
            source_type=source_type,
            source_ref=source_ref,
            claim_scope=claim_scope,
            metadata=metadata,
        ))

    for key in ("state", "text", "capability_id"):
        _require(isinstance(native_answer.get(key), str) and bool(native_answer.get(key)), f"SH09 Native answer {key} is missing")
    _require(isinstance(native_answer.get("routing_metadata"), Mapping), "SH09 Native routing metadata is missing")
    answer = Answer(
        state=native_answer["state"],
        text=native_answer["text"],
        capability_id=native_answer["capability_id"],
        claims=(projected_claim,),
        evidence=tuple(answer_receipts),
        degradation=native_answer.get("degradation"),
        routing_metadata=copy.deepcopy(dict(native_answer["routing_metadata"])),
    )
    projection = Sh09ChatProjection(
        answer=answer,
        adapter_contract_sha256=ROOT_ADAPTER_CONTRACT_SHA256,
        manifest_sha256=DATA_MANIFEST_SHA256,
        source_canonical_sha256=SOURCE_CANONICAL_SHA256,
        native_packet_raw_sha256=NATIVE_PACKET_SHA256,
        native_packet_semantic_sha256=str(root_lock.get("full_native_packet_semantic_sha256") or ""),
        source_record_ids=selected_ids,
        source_evidence_ids=source_ids,
        source_receipt_pairs=expected_pairs,
        context_only_source_evidence_ids=context_only,
        review_snapshot_as_of=str(root_lock["ordinary_review_snapshot_as_of"]),
    )
    assert_scope_partition(answer, expected_pairs, context_only)
    return projection


def project_native_packet_for_chat(raw_request: Mapping[str, Any]) -> Sh09ChatProjection:
    try:
        return _project_profile(load_verified_profile(), raw_request)
    except _read_data_helper().ContractRefusal as exc:
        raise Sh09AdapterRefusal(str(exc)) from exc


def _active_receipt_id(chat_id: str, step_ids: tuple[str, ...]) -> str:
    result = chat_id
    for step_id in step_ids:
        result = "execution:" + hashlib.sha256(f"{step_id}|{result}".encode("utf-8")).hexdigest()[:40]
    return result


def assert_scope_partition(
    answer: Answer,
    expected_pairs: tuple[tuple[str, str], ...],
    context_only_source_evidence_ids: tuple[str, ...] = (),
) -> None:
    """Prove the Native citation pairs remain unique through Chat execution remapping."""
    contract = _load_adapter_contract()
    _require(len(answer.claims) == 1 and len(answer.evidence) == 6, "SH09 Chat claim/citation count changed")
    _require(len(expected_pairs) == contract.get("deterministic_unique_chat_receipts_required") == 6, "SH09 expected pair count changed")
    source_ids = {source_id for _, source_id in expected_pairs}
    _require(source_ids.isdisjoint(set(context_only_source_evidence_ids)), "SH09 context-only evidence entered the Native citation set")
    selected_scope = expected_pairs[0][0]
    receipt_by_active_id: dict[str, EvidenceReceipt] = {}
    actual_pairs = []
    for receipt in answer.evidence:
        scope_id = str(receipt.claim_scope or "")
        source_id = str(receipt.metadata.get("source_evidence_id") or "")
        pair = (scope_id, source_id)
        _require(pair in expected_pairs, "SH09 Chat receipt crossed the accepted Source claim scope")
        _require(receipt.metadata.get("canonical_record_id") == scope_id, "SH09 receipt lost canonical claim scope")
        _require(receipt.metadata.get("g2_test_snapshot") is True and receipt.metadata.get("test_manifest_sha256") == DATA_MANIFEST_SHA256, "SH09 receipt lost its manifest provenance")
        base_id = _chat_receipt_id(scope_id, source_id)
        _require(receipt.metadata.get("g2_source_scoped_evidence_id") == base_id, "SH09 deterministic Source-to-Chat receipt ID changed")
        steps_raw = receipt.metadata.get("g2_execution_step_ids", ())
        _require(isinstance(steps_raw, (list, tuple)) and all(isinstance(step, str) and step for step in steps_raw), "SH09 execution ID chain is malformed")
        if "g2_execution_step_id" in receipt.metadata:
            _require(bool(steps_raw) and receipt.metadata["g2_execution_step_id"] == steps_raw[-1], "SH09 execution step marker conflicts with the chain")
        expected_active = _active_receipt_id(base_id, tuple(steps_raw))
        _require(receipt.evidence_id == expected_active, "SH09 active Chat receipt ID differs from its deterministic remap chain")
        _require(receipt.evidence_id not in receipt_by_active_id, "SH09 active receipt ID is duplicated")
        receipt_by_active_id[receipt.evidence_id] = receipt
        actual_pairs.append(pair)
    _require(len(actual_pairs) == 6 and set(actual_pairs) == set(expected_pairs), "SH09 Chat receipt pairs were collapsed, reordered away, or changed")
    _require(len({receipt.evidence_id for receipt in answer.evidence}) == 6, "SH09 scoped Chat receipt IDs are not unique")

    claim = answer.claims[0]
    _require(str(claim.get("canonical_record_id") or "") == selected_scope and claim.get("claim_scope") == selected_scope, "SH09 Chat claim is not the selected Source assertion")
    source_to_chat = {source_id: _chat_receipt_id(scope, source_id) for scope, source_id in expected_pairs}
    receipt_id_by_pair = {
        (receipt.claim_scope, str(receipt.metadata.get("source_evidence_id") or "")): receipt.evidence_id
        for receipt in answer.evidence
    }
    expected_refs = [receipt_id_by_pair[(scope, source_id)] for scope, source_id in expected_pairs if scope == selected_scope]
    _require(claim.get("evidence_ids") == expected_refs, "SH09 Chat claim citation order changed")
    discovered = _collect_reference_fields(claim)
    _require(discovered.issubset(_REFERENCE_LIST_KEYS | _REFERENCE_SCALAR_KEYS), "SH09 Chat claim acquired an unsupported evidence reference")
    receipt_ids = set(receipt_by_active_id)
    for key in discovered:
        value = claim.get(key)
        if key in _REFERENCE_LIST_KEYS and value is not None:
            _require(isinstance(value, (list, tuple)), f"SH09 Chat claim {key} is malformed")
            if key == "asset_owner_evidence_ids":
                # The current production binder does not rewrite this Native
                # audit field; preserve its deterministic Source-scoped Chat
                # references exactly while the ordinary evidence_ids chain is
                # remapped to the execution namespace.
                scoped_chat_ids = set(source_to_chat.values())
                _require(set(str(item) for item in value).issubset(scoped_chat_ids), "SH09 owner-evidence field left its approved Source scope")
            else:
                _require(set(str(item) for item in value).issubset(receipt_ids), f"SH09 Chat claim {key} references a missing receipt")
        elif key in _REFERENCE_SCALAR_KEYS and value is not None:
            _require(str(value) in receipt_ids, f"SH09 Chat claim {key} references a missing receipt")
    _require(claim.get("source_authority_status") == "NOT_VERIFIED" and claim.get("factual_authority_verified") is False and claim.get("human_direct_fact_approval") is False, "SH09 projected claim promoted authority")
    _require(claim.get("coverage_status") == "partial" and claim.get("complete_source_coverage") is False, "SH09 projected claim promoted coverage")
    _require(claim.get("amounts") == [] and len(claim.get("participants", ())) == 2, "SH09 event lost its two Source-scoped roles or gained a monetary amount")
    _require(claim.get("effective_time") == "2024-12-17", "SH09 event effective day changed")
    _require(claim.get("as_of") is None and claim.get("observed_as_of") is None and claim.get("validity_status") == "unknown", "SH09 event day was promoted to an as-of or validity point")
    for key in ("source_observed_as_of", "source_known_as_of", "source_publication_at", "publication_at", "valid_from", "valid_to", "reporting_period_start", "reporting_period_end"):
        _require(key in claim and claim.get(key) is None, f"SH09 projected claim promoted Source clock {key}")
    _require(claim.get("review_snapshot_as_of") == contract.get("review_clock"), "SH09 projected claim review timestamp changed")
