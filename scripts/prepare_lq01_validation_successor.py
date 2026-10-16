"""Build an opt-in LQ01 validation successor from exact pinned frozen inputs.

This script only copies and text-patches source into a new empty output folder.
It does not import application code, start a worker, load settings, or access a DB.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import shutil
from pathlib import Path

PINS = {
    "contract": "b02df0bbda3b5e9264eb1e0ce885476d73a7ecc1093712cfcefe285627bfaca0",
    "adapter": "68313f6f84795af8a372fbf620a7bd4bc6f9874140f983771a0725ed3b0270b6",
    "manifest": "d0f101ff72f2b92e34780e1f8a6b0115b5a6b6ba441e91644640089d8301d5bc",
    "worker": "267da74ca37b3f7797960acc66e785becf5a426145311789f785203fbd7edc55",
    "service": "626a749cc78643c0b2b91b64ebb241a3956b752706cf748357a2d70ee0ad92e2",
    "repository": "7f4de91e9cfa52dd5155a9984dcb5cf5235d4dec4134c683229d5d9b469788d3",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"patch anchor mismatch: {label}; expected 1, got {count}")
    return text.replace(old, new, 1)


def _profile_bundle_helper() -> str:
    return '''def _profile_validation_source_paths() -> dict[Path, str]:
    """Resolve only the exact, already pinned profile files used by the loader."""
    paths: dict[Path, str] = {
        ACCEPTANCE_PATH: ACCEPTANCE_SHA256,
        SOURCE_REVIEW: SOURCE_REVIEW_SHA256,
        CODE_REVIEW: CODE_REVIEW_SHA256,
        ACTUAL_INDEX: ACTUAL_INDEX_SHA256,
    }
    mirror_entries: dict[str, Mapping[str, Any]] | None = None
    used_mirror = False

    def _bound_path(path: Path, expected_sha256: str) -> Path:
        nonlocal mirror_entries, used_mirror
        try:
            raw = path.read_bytes()
        except OSError:
            if mirror_entries is None:
                mirror_entries = _load_source_mirror_entries()
            item = mirror_entries.get(_normalized_path(path))
            _need(item is not None, "lq01_source_mirror_original_path_unlisted")
            _need(str(item.get("sha256") or "") == expected_sha256,
                  "lq01_source_mirror_expected_hash_mismatch")
            mirror_path = Path(str(item.get("mirror_path") or ""))
            used_mirror = True
            return mirror_path
        _need(hashlib.sha256(raw).hexdigest() == expected_sha256,
              "lq01_source_artifact_hash_mismatch")
        return path

    index_raw = ACTUAL_INDEX.read_bytes()
    _need(hashlib.sha256(index_raw).hexdigest() == ACTUAL_INDEX_SHA256,
          "lq01_actual_index_pin_mismatch")
    index = json.loads(index_raw.decode("utf-8-sig"))
    rows = index.get("results") if isinstance(index, Mapping) else None
    _need(isinstance(rows, list), "lq01_actual_index_results_invalid")

    for row in rows:
        if not isinstance(row, Mapping):
            continue
        name = row.get("name")
        if name not in QUERY_FILES:
            continue
        query_filename, query_sha, answer_sha, _claim_count, _receipt_count = QUERY_FILES[name]
        query_path = SOURCE_BASE / "lq01_native_queries001" / query_filename
        native_answers = row.get("native_answers")
        finalization = row.get("root_finalization")
        if not isinstance(native_answers, Mapping) or not isinstance(finalization, Mapping):
            continue
        answer_path = Path(str(native_answers.get("path") or ""))
        finalization_path = Path(str(finalization.get("path") or ""))
        finalization_sha = str(finalization.get("sha256") or "").lower()
        runtime_config_path = SOURCE_BASE / "root_lq01_actual006" / str(name) / "runtime_config.json"
        config_sha, review_bundle_sha = RUNTIME_CONFIG_PINS[name]

        # The index is byte-pinned, so its paths can be used to assemble the
        # bundle. The full loader below still verifies every semantic binding.
        paths[query_path] = query_sha
        paths[_bound_path(answer_path, answer_sha)] = answer_sha
        paths[_bound_path(finalization_path, finalization_sha)] = finalization_sha
        canonical_path = answer_path.parent / "canonical.json"
        paths[_bound_path(canonical_path, CANONICAL_SHA256)] = CANONICAL_SHA256
        runtime_config_source = _bound_path(runtime_config_path, config_sha)
        paths[runtime_config_source] = config_sha
        runtime_raw = runtime_config_source.read_bytes()
        runtime_config = json.loads(runtime_raw.decode("utf-8-sig"))
        for field, expected_sha in (
            ("input_path", SOURCE_INPUT_SHA256),
            ("review_bundle", review_bundle_sha),
            ("review_evidence_snapshot_path", REVIEW_EVIDENCE_SHA256),
        ):
            source_path = Path(str(runtime_config.get(field) or ""))
            paths[_bound_path(source_path, expected_sha)] = expected_sha
        components = runtime_config.get("components")
        _need(isinstance(components, Mapping), f"{name}_runtime_component_set_invalid")
        for component_name, expected_sha in COMPONENT_SHA256.items():
            pin = components.get(component_name)
            _need(isinstance(pin, Mapping), f"{name}_{component_name}_component_pin_mismatch")
            component_path = Path(str(pin.get("path") or ""))
            paths[_bound_path(component_path, expected_sha)] = expected_sha

    if used_mirror:
        paths[SOURCE_MIRROR_MANIFEST_PATH] = SOURCE_MIRROR_MANIFEST_SHA256
    return paths


'''


def _patch_contract(text: str) -> str:
    text = _replace_once(
        text,
        "from typing import Any, Mapping\n",
        "from typing import Any, Mapping\n\n"
        "try:\n"
        "    from ai_chat.infrastructure.g2_request_validation import request_scoped_validated_value\n"
        "except ImportError:\n"
        "    from g2_request_validation import request_scoped_validated_value\n",
        "contract helper import",
    )
    text = _replace_once(
        text,
        "def load_lq01_profile() -> dict[str, Any]:\n",
        "def _load_lq01_profile_uncached() -> dict[str, Any]:\n",
        "uncached profile loader rename",
    )
    marker = "def _load_lq01_profile_uncached() -> dict[str, Any]:\n"
    text = _replace_once(text, marker, _profile_bundle_helper() + marker, "profile source-bundle helper")
    marker = "\ndef validate_native_projection(original_question: str, query_name: str, native_query: Mapping[str, Any], native_answer: Mapping[str, Any]) -> None:\n"
    wrapper = '''
def load_lq01_profile() -> dict[str, Any]:
    """Validate once per request while the complete byte-pinned bundle stays fixed."""
    try:
        source_paths = _profile_validation_source_paths()
    except (OSError, ValueError, TypeError, KeyError, LQ01Refusal, json.JSONDecodeError):
        # Keep the original validator's refusal and mirror behavior.
        return _load_lq01_profile_uncached()
    return request_scoped_validated_value(
        "lq01_profile",
        source_paths=source_paths,
        loader=_load_lq01_profile_uncached,
    )


'''
    return _replace_once(text, marker, "\n" + wrapper + "def validate_native_projection(original_question: str, query_name: str, native_query: Mapping[str, Any], native_answer: Mapping[str, Any]) -> None:\n", "cached profile wrapper insertion")


def _patch_adapter(text: str) -> str:
    import_tail = "        load_lq01_profile, verify_storage_preparation_authorization,\n    )\n"
    if text.count(import_tail) != 2:
        raise RuntimeError("patch anchor mismatch: adapter import list")
    text = text.replace(
        import_tail,
        "        load_lq01_profile, verify_storage_preparation_authorization,\n"
        "        request_scoped_validated_value,\n"
        "    )\n",
    )
    text = _replace_once(
        text,
        "    )\nexcept ImportError:\n",
        "    )\n    from ai_chat.infrastructure import lq01_current_chat_contract004 as _contract_module\nexcept ImportError:\n",
        "adapter package module alias",
    )
    text = _replace_once(
        text,
        "    )\n\n\nMANIFEST_FILENAME",
        "    )\n    import lq01_current_chat_contract004 as _contract_module\n\n\nMANIFEST_FILENAME",
        "adapter direct module alias",
    )
    text = _replace_once(
        text,
        "def product_manifest() -> tuple[dict[str, Any], bytes, str]:\n",
        "def _product_manifest_uncached() -> tuple[dict[str, Any], bytes, str]:\n",
        "uncached manifest loader rename",
    )
    marker = "\ndef approved_rule_for_manifest(*, filename: str, sha256: str) -> dict[str, Any] | None:\n"
    wrapper = '''
def product_manifest() -> tuple[dict[str, Any], bytes, str]:
    """Validate and reuse the manifest only within its unchanged request bundle."""
    try:
        source_paths = dict(_contract_module._profile_validation_source_paths())
        source_paths[MANIFEST_PATH] = EXPECTED_MANIFEST_SHA256
        source_paths[STORAGE_AUTH_PATH] = STORAGE_AUTH_SHA256
    except (OSError, ValueError, TypeError, KeyError, LQ01Refusal, json.JSONDecodeError):
        return _product_manifest_uncached()
    return request_scoped_validated_value(
        "lq01_product_manifest",
        source_paths=source_paths,
        loader=_product_manifest_uncached,
    )


'''
    return _replace_once(text, marker, "\n" + wrapper + "def approved_rule_for_manifest(*, filename: str, sha256: str) -> dict[str, Any] | None:\n", "cached product manifest wrapper insertion")


def _patch_repository(text: str, target_infrastructure: Path) -> str:
    target = str(target_infrastructure).replace("/", "\\")
    text = _replace_once(
        text,
        'r"D:\\VSCode\\AICHAT_STOCK\\output\\r3_g2_ui_20261008\\full_runtime_enable001\\ts07_pt03_combined_runtime_candidate001\\evidence\\current_chat_rollout_preparation189\\lq01_source_artifact_transport005\\backend\\ai_chat\\infrastructure"',
        "r\"" + target + "\"",
        "repository source package root",
    )
    text = _replace_once(
        text,
        '''            from ai_chat.infrastructure.lq01_current_chat_adapter004 import (
                approved_rule_for_manifest, validate_staged_version,
            )

            rule = approved_rule_for_manifest(
                filename="lq01_current_chat_manifest_candidate002.json",
                sha256=__import__("hashlib").sha256(
                    (_LQ01_SOURCE_PACKAGE_INFRASTRUCTURE / "lq01_current_chat_manifest_candidate002.json").read_bytes()
                ).hexdigest(),
            )
''',
        '''            from ai_chat.infrastructure.lq01_current_chat_adapter004 import (
                approved_rule_for_manifest, product_manifest, validate_staged_version,
            )

            _manifest, _manifest_raw, manifest_sha = product_manifest()
            rule = approved_rule_for_manifest(
                filename="lq01_current_chat_manifest_candidate002.json",
                sha256=manifest_sha,
            )
''',
        "version lookup manifest reread",
    )
    text = _replace_once(
        text,
        '''            from ai_chat.infrastructure.lq01_current_chat_adapter004 import (
                MANIFEST_FILENAME as _lq01_manifest_name,
                approved_rule_for_manifest as _lq01_rule,
            )
            manifest_path = _LQ01_SOURCE_PACKAGE_INFRASTRUCTURE / _lq01_manifest_name
            manifest_sha = __import__("hashlib").sha256(manifest_path.read_bytes()).hexdigest()
''',
        '''            from ai_chat.infrastructure.lq01_current_chat_adapter004 import (
                MANIFEST_FILENAME as _lq01_manifest_name,
                approved_rule_for_manifest as _lq01_rule,
                product_manifest as _lq01_product_manifest,
            )
            _manifest, _manifest_raw, manifest_sha = _lq01_product_manifest()
''',
        "candidate materialization manifest reread",
    )
    return _replace_once(
        text,
        '        if code == "SH04" and len(claims) == 1:\n            claim = claims[0]\n',
        '        if code == "SH04" and len(scoped_claims) == 1:\n            claim = scoped_claims[0]\n',
        "SH04 scoped claim name",
    )


def _patch_service(text: str, target_contract: Path, contract_sha256: str) -> str:
    contract_path = str(target_contract).replace("/", "\\")
    text = _replace_once(
        text,
        '_LQ01_CONTRACT004_PATH = Path(r"D:\\VSCode\\AICHAT_STOCK\\output\\r3_g2_ui_20261008\\full_runtime_enable001\\ts07_pt03_combined_runtime_candidate001\\evidence\\current_chat_rollout_preparation189\\lq01_source_artifact_transport005\\backend\\ai_chat\\infrastructure\\lq01_current_chat_contract004.py")\n'
        '_LQ01_CONTRACT004_SHA256 = "b02df0bbda3b5e9264eb1e0ce885476d73a7ecc1093712cfcefe285627bfaca0"',
        f'_LQ01_CONTRACT004_PATH = Path(r"{contract_path}")\n'
        f'_LQ01_CONTRACT004_SHA256 = "{contract_sha256}"',
        "service contract origin pin",
    )
    text = _replace_once(
        text,
        '            "contract_origin_or_hash_invalid",\n',
        '            "contract_origin_or_hash_invalid", "source_free_worker_unavailable",\n',
        "worker unavailable observation reason",
    )
    text = _replace_once(
        text,
        '            "outcome": "pass" if passed else "rejected",\n',
        '            "outcome": "preserved" if safe_reason_code == "source_free_worker_unavailable" else (\n'
        '                "pass" if passed else "rejected"\n'
        '            ),\n',
        "worker unavailable observation outcome",
    )
    text = _replace_once(
        text,
        '    def run(self, auth: AuthorizationContext, turn):\n',
        '''    def run(self, auth: AuthorizationContext, turn):
        from ai_chat.infrastructure.g2_request_validation import request_validation_scope

        payload = getattr(turn, "request_payload", None) or {}
        identity = getattr(turn, "pk", None)
        if identity is None:
            identity = getattr(turn, "id", None)
        binding = {
            "authorization": {
                "tenant_key": getattr(auth, "tenant_key", None),
                "principal_id": getattr(auth, "principal_id", None),
                "service_plan": getattr(auth, "service_plan", None),
                "locale": getattr(auth, "locale", None),
                "policy_version": getattr(auth, "policy_version", None),
            },
            "turn": {
                "id": str(identity) if identity is not None else None,
                "input_text": getattr(turn, "input_text", None),
                "request_payload": payload,
                "conversation_id": str(getattr(turn, "conversation_id", None) or ""),
                "known_as_of": getattr(turn, "known_as_of", None),
            },
        }
        with request_validation_scope(binding):
            return self._run_in_request_scope(auth, turn)

    def _run_in_request_scope(self, auth: AuthorizationContext, turn):
''',
        "service request scope wrapper",
    )
    text = _replace_once(
        text,
        '            lq01_executor_started = time.perf_counter() if lq01_source_tickerless else None\n',
        '            lq01_executor_started = time.perf_counter() if lq01_source_tickerless else None\n'
        '            lq01_worker_unavailable_preserved = False\n',
        "service worker failure flag",
    )
    old_projection = '''            if lq01_source_tickerless:
                projection_started = time.perf_counter()
                projection_passed = False
                projection_exception_class = None
                projection_safe_reason_code = None
                try:
                    projection_passed = bool(
                        _lq01_answer_matches_pinned_packet(answer, lq01_query_name)
                    )
                    if projection_passed:
                        lq01_native_text = str(answer.text)
                except Exception as projection_error:
                    projection_exception_class = type(projection_error).__name__
                    if isinstance(projection_error, _LQ01ContractOriginMismatch):
                        projection_safe_reason_code = "contract_origin_or_hash_invalid"
                    projection_passed = False
'''
    new_projection = '''            if lq01_source_tickerless:
                from ai_chat.infrastructure.g2_request_validation import is_source_free_worker_unavailable

                projection_started = time.perf_counter()
                projection_passed = False
                projection_exception_class = None
                projection_safe_reason_code = None
                if is_source_free_worker_unavailable(answer):
                    lq01_worker_unavailable_preserved = True
                    projection_safe_reason_code = "source_free_worker_unavailable"
                else:
                    try:
                        projection_passed = bool(
                            _lq01_answer_matches_pinned_packet(answer, lq01_query_name)
                        )
                        if projection_passed:
                            lq01_native_text = str(answer.text)
                    except Exception as projection_error:
                        projection_exception_class = type(projection_error).__name__
                        if isinstance(projection_error, _LQ01ContractOriginMismatch):
                            projection_safe_reason_code = "contract_origin_or_hash_invalid"
                        projection_passed = False
'''
    # Prefix markers in the patch strings above are intentionally stripped;
    # keeping literal snippets makes patch anchor checks reviewable.
    old_projection = old_projection.replace("\n+", "\n")
    new_projection = new_projection.replace("\n+", "\n")
    text = _replace_once(text, old_projection, new_projection, "source-free pre-projection guard")
    text = _replace_once(
        text,
        '                if not projection_passed:\n                    return self.repository.fail(turn, "INTERNAL_ERROR", "lq01_native_projection_mismatch")\n',
        '                if not projection_passed and not lq01_worker_unavailable_preserved:\n'
        '                    return self.repository.fail(turn, "INTERNAL_ERROR", "lq01_native_projection_mismatch")\n',
        "preserve typed worker failure through projection guard",
    )
    old_final = '''            elif not provenance_only and lq01_source_tickerless:
                try:
                    acceptance = validate_postcompose_delivery(answer, obligations)
                    if (
                        answer.text != lq01_native_text
                        or acceptance.valid is not True
                        or acceptance.evidence_complete is not True
                        or acceptance.missing_components
                        or acceptance.blocked_components
                    ):
                        return self.repository.fail(turn, "INTERNAL_ERROR", "lq01_final_delivery_projection_mismatch")
                    answer = replace(
                        answer,
                        routing_metadata={
                            **answer.routing_metadata,
                            "delivery_acceptance": acceptance.as_dict(),
                        },
                    )
                except Exception:
                    return self.repository.fail(turn, "INTERNAL_ERROR", "lq01_final_delivery_projection_unavailable")
'''
    new_final = '''            elif not provenance_only and lq01_source_tickerless:
                if lq01_worker_unavailable_preserved:
                    from ai_chat.infrastructure.g2_request_validation import is_source_free_worker_unavailable

                    if not is_source_free_worker_unavailable(
                        answer, allow_service_observability=True,
                    ):
                        return self.repository.fail(turn, "INTERNAL_ERROR", "lq01_worker_failure_shape_changed")
                    answer = replace(
                        answer,
                        routing_metadata={
                            **answer.routing_metadata,
                            "lq01_packet_projection": "not_run_worker_unavailable",
                            "lq01_delivery_outcome": "typed_source_free_failure",
                        },
                    )
                else:
                    try:
                        acceptance = validate_postcompose_delivery(answer, obligations)
                        if (
                            answer.text != lq01_native_text
                            or acceptance.valid is not True
                            or acceptance.evidence_complete is not True
                            or acceptance.missing_components
                            or acceptance.blocked_components
                        ):
                            return self.repository.fail(turn, "INTERNAL_ERROR", "lq01_final_delivery_projection_mismatch")
                        answer = replace(
                            answer,
                            routing_metadata={
                                **answer.routing_metadata,
                                "delivery_acceptance": acceptance.as_dict(),
                            },
                        )
                    except Exception:
                        return self.repository.fail(turn, "INTERNAL_ERROR", "lq01_final_delivery_projection_unavailable")
'''
    old_final = old_final.replace("\n+", "\n")
    new_final = new_final.replace("\n+", "\n")
    return _replace_once(text, old_final, new_final, "typed worker failure final delivery")


def _write_package_init(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "from pkgutil import extend_path\n\n__path__ = extend_path(__path__, __name__)\n",
        encoding="utf-8",
    )


def _patch_worker_request_scope(text: str) -> str:
    """Give the child its own cache; ContextVars do not cross a subprocess."""
    text = _replace_once(
        text,
        "def run_request(request: Mapping[str, Any]) -> dict[str, Any]:\n",
        "def _run_request_validated(request: Mapping[str, Any]) -> dict[str, Any]:\n",
        "worker validated request body",
    )
    wrapper = '''def run_request(request: Mapping[str, Any]) -> dict[str, Any]:
    # This scope only reuses fully validated, live byte-bound profile values.
    # Native/storage authorization checks remain in the original body.
    try:
        from ai_chat.infrastructure.g2_request_validation import request_validation_scope
    except ImportError:
        from g2_request_validation import request_validation_scope
    with request_validation_scope(request):
        return _run_request_validated(request)


'''
    return _replace_once(text, "def _main(argv: list[str]) -> int:\n", wrapper + "def _main(argv: list[str]) -> int:\n", "worker request scope")


_TIMING_IMPORT = '''try:
    from ai_chat.infrastructure.g2_phase_timing import observed_phase, timed_phase
except ImportError:
    from g2_phase_timing import observed_phase, timed_phase

'''


def _observe_functions(text: str, phases: dict[str, str]) -> str:
    """Add observational decorators without rewriting validator bodies."""
    module = ast.parse(text)
    lines = text.splitlines(keepends=True)
    found = set()
    insertions = []
    for node in module.body:
        if isinstance(node, ast.FunctionDef) and node.name in phases:
            if node.name in found or node.decorator_list:
                raise RuntimeError("ambiguous timing function: " + node.name)
            found.add(node.name)
            insertions.append((node.lineno - 1, f'@observed_phase("{phases[node.name]}")\n'))
    if found != set(phases):
        raise RuntimeError("missing timing functions: " + repr(sorted(set(phases) - found)))
    for offset, decorator in sorted(insertions, reverse=True):
        lines.insert(offset, decorator)
    return "".join(lines)


def _time_statement(text: str, statement: str, phase: str, label: str) -> str:
    lines = statement.splitlines(keepends=True)
    indent = lines[0][:len(lines[0]) - len(lines[0].lstrip())]
    wrapped = indent + f'with timed_phase("{phase}"):\n'
    wrapped += "".join("    " + line if line.strip() else line for line in lines)
    return _replace_once(text, statement, wrapped, label)


def _instrument_lq01(text: str, kind: str) -> str:
    text = _replace_once(text, "from __future__ import annotations\n", "from __future__ import annotations\n\n" + _TIMING_IMPORT, kind + " timing import")
    if kind == "worker":
        text = _observe_functions(text, {"_run_request_validated": "request_validation"})
        start = text.index("try:\n    from ai_chat.infrastructure.lq01_current_chat_adapter004")
        end = text.index("\n\n\n@observed_phase", start)
        original_imports = text[start:end] + "\n"
        text = _time_statement(text, original_imports, "worker_imports", "worker imports")
        text = _time_statement(text, '        request = json.loads(Path(argv[1]).read_text(encoding="utf-8"))\n', "request_read", "worker request read")
        return _time_statement(text, '    print(json.dumps(result, ensure_ascii=False, sort_keys=True))\n', "result_serialization", "worker result serialization")
    if kind == "contract":
        text = _observe_functions(text, {
            "_profile_validation_source_paths": "source_bundle_validation",
            "_load_lq01_profile_uncached": "profile_semantic_validation",
            "load_lq01_profile": "profile_validation",
            "verify_storage_preparation_authorization": "authorization_validation",
            "validate_native_projection": "projection_validation",
            "_load_native_execution_gate": "native_gate_validation",
            "_validate_temp_inputs": "temp_input_validation",
            "_materialize_exact_temp_inputs": "temp_input_materialization",
            "_validate_native_output": "native_receipt_validation",
            "_archive_cli_output": "output_archival",
            "run_authorized_native_query": "native_execution",
        })
        statement = '''                completed = subprocess.run(
                    command, cwd=str(ROOT), capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=execution["timeout_seconds"],
                    check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
'''
        return _time_statement(text, statement, "native_entrypoint_run", "native subprocess wait")
    if kind == "adapter":
        return _observe_functions(text, {
            "product_manifest": "product_manifest_validation",
            "query_name_for_text": "request_selection",
            "validate_snapshot": "snapshot_validation",
        })
    raise ValueError("unknown timing target")


def _instrument_repository(text: str) -> str:
    """Keep partial child spans on timeout; never include raw stderr in logs."""
    imports = '''from ai_chat.infrastructure.g2_phase_timing import run_observed_worker

'''
    text = _replace_once(text, "from __future__ import annotations\n", "from __future__ import annotations\n\n" + imports, "repository timing import")
    prefix = '''                worker_subphase = "worker_process"
                worker_subphase_started_ns = time.perf_counter_ns() if code == "LQ01" else 0
'''
    anchor = '''                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
'''
    replacement = '''                worker_runner = subprocess.run
                if code == "LQ01":
                    def worker_runner(*args, **kwargs):
                        return run_observed_worker(
                            *args, **kwargs,
                            timing_callback=lambda summary: _LQ01_EXECUTOR_LOGGER.warning(
                                "G2_WORKER_PHASE_SUMMARY LQ01 %s",
                                json.dumps(summary, sort_keys=True, separators=(",", ":")),
                            ),
                        )
                completed = worker_runner(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
'''
    text = _replace_once(text, prefix + anchor, prefix + replacement, "LQ worker timing transport")
    shape_anchor = '''        native_answer = output.get("answer")
        if not isinstance(native_answer, dict):
            if code == "LQ01":
'''
    text = _replace_once(text, shape_anchor, '        answer_shape_started_ns = time.perf_counter_ns() if code == "LQ01" else 0\n' + shape_anchor, "answer shape start")
    old_timer = '"answer_shape_validation", time.perf_counter_ns(),'
    if text.count(old_timer) != 2:
        raise RuntimeError("answer shape timer anchors changed")
    return text.replace(old_timer, '"answer_shape_validation", answer_shape_started_ns,')


def _instrument_service(text: str) -> str:
    imports = "from ai_chat.infrastructure.g2_phase_timing import timing_session, timed_phase\n\n"
    text = _replace_once(text, "from __future__ import annotations\n", "from __future__ import annotations\n\n" + imports, "service timing import")
    return _replace_once(text, '''        with request_validation_scope(binding):
            return self._run_in_request_scope(auth, turn)
''', '''        with timing_session(), timed_phase("service_total"):
            with request_validation_scope(binding):
                return self._run_in_request_scope(auth, turn)
''', "service timing session")


def prepare(target: Path, *, source_root: Path, phase_timing: bool = False) -> dict[str, object]:
    repository_root = Path(__file__).resolve().parents[1]
    source_root = source_root.resolve()
    if not source_root.is_dir():
        raise RuntimeError("source-root directory unavailable")
    evidence = source_root / "output" / "r3_g2_ui_20261008" / "full_runtime_enable001" / "ts07_pt03_combined_runtime_candidate001" / "evidence"
    p189 = evidence / "current_chat_rollout_preparation189" / "lq01_source_artifact_transport005" / "backend" / "ai_chat" / "infrastructure"
    p232 = evidence / "current_chat_rollout_preparation232" / "lq_native_projection_contract_binding_successor001" / "backend" / "ai_chat" / "application" / "service.py"
    p235 = evidence / "current_chat_rollout_preparation235" / "lq_executor_worker_phase_successor002" / "backend" / "ai_chat" / "infrastructure" / "g2_test_snapshot_repository.py"
    inputs = {
        "contract": p189 / "lq01_current_chat_contract004.py",
        "adapter": p189 / "lq01_current_chat_adapter004.py",
        "manifest": p189 / "lq01_current_chat_manifest_candidate002.json",
        "worker": p189 / "lq01_snapshot_native_worker004.py",
        "service": p232,
        "repository": p235,
    }
    for name, path in inputs.items():
        if not path.is_file() or _sha(path) != PINS[name]:
            actual = _sha(path) if path.is_file() else "MISSING"
            raise RuntimeError(f"frozen input pin unavailable: {name}; expected={PINS[name]}; actual={actual}")

    output_root = source_root / "output" / "chat_integration_p1_p2_20261016" / "lq_pt_runtime"
    resolved_target = target.resolve()
    if resolved_target == output_root.resolve() or not resolved_target.is_relative_to(output_root.resolve()):
        raise RuntimeError("target must be a new directory beneath output/chat_integration_p1_p2_20261016/lq_pt_runtime")
    if resolved_target.exists() and (not resolved_target.is_dir() or any(resolved_target.iterdir())):
        raise RuntimeError("target must be a new or empty directory; existing contents are never overwritten")

    infrastructure = resolved_target / "backend" / "ai_chat" / "infrastructure"
    application = resolved_target / "backend" / "ai_chat" / "application"
    infrastructure.mkdir(parents=True, exist_ok=True)
    application.mkdir(parents=True, exist_ok=True)
    contract_target = infrastructure / "lq01_current_chat_contract004.py"
    adapter_target = infrastructure / "lq01_current_chat_adapter004.py"
    manifest_target = infrastructure / "lq01_current_chat_manifest_candidate002.json"
    worker_target = infrastructure / "lq01_snapshot_native_worker004.py"
    repository_target = infrastructure / "g2_test_snapshot_repository.py"
    service_target = application / "service.py"

    contract_text = _patch_contract(inputs["contract"].read_text(encoding="utf-8"))
    adapter_text = _patch_adapter(inputs["adapter"].read_text(encoding="utf-8"))
    worker_text = _patch_worker_request_scope(inputs["worker"].read_text(encoding="utf-8"))
    repository_text = _patch_repository(inputs["repository"].read_text(encoding="utf-8"), infrastructure)
    if phase_timing:
        contract_text = _instrument_lq01(contract_text, "contract")
        adapter_text = _instrument_lq01(adapter_text, "adapter")
        worker_text = _instrument_lq01(worker_text, "worker")
        repository_text = _instrument_repository(repository_text)
    contract_target.write_text(contract_text, encoding="utf-8")
    adapter_target.write_text(adapter_text, encoding="utf-8")
    manifest_target.write_bytes(inputs["manifest"].read_bytes())
    worker_target.write_text(worker_text, encoding="utf-8")
    repository_target.write_text(repository_text, encoding="utf-8")
    contract_sha256 = hashlib.sha256(contract_target.read_bytes()).hexdigest()
    service_text = _patch_service(inputs["service"].read_text(encoding="utf-8"), contract_target, contract_sha256)
    if phase_timing:
        service_text = _instrument_service(service_text)
    service_target.write_text(service_text, encoding="utf-8")
    helper_source = repository_root / "backend" / "ai_chat" / "infrastructure" / "g2_request_validation.py"
    if not helper_source.is_file():
        raise RuntimeError("tracked request-validation helper missing")
    shutil.copyfile(helper_source, infrastructure / helper_source.name)
    if phase_timing:
        timing_source = repository_root / "backend" / "ai_chat" / "infrastructure" / "g2_phase_timing.py"
        shutil.copyfile(timing_source, infrastructure / timing_source.name)
    for package in (
        resolved_target / "backend" / "ai_chat" / "__init__.py",
        application / "__init__.py",
        infrastructure / "__init__.py",
    ):
        _write_package_init(package)

    output_hashes = {
        str(path.relative_to(resolved_target)): _sha(path)
        for path in sorted(resolved_target.rglob("*"))
        if path.is_file()
    }
    receipt = {
        "schema": "lq-pt-runtime-successor-preparation/v1",
        "mode": "static_copy_and_patch_only",
        "source_runtime_imported": False,
        "network_used": False,
        "database_touched": False,
        "source_or_historical_files_modified": False,
        "input_pins": PINS,
        "output_hashes": output_hashes,
        "contract_sha256": contract_sha256,
        "target": str(resolved_target),
        "runtime_acceptance": "NOT_RUN",
        "pt03_performance": "NOT_PROVEN",
        "worker_request_cache_scope": True,
        "phase_timing_enabled_in_prepared_worker": phase_timing,
        "native_gate_pins_updated": False,
    }
    (resolved_target / "PREPARE_RECEIPT.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )
    return receipt


def main(argv: list[str] | None = None) -> int:
    repository_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=repository_root)
    parser.add_argument("--target", type=Path)
    parser.add_argument("--phase-timing", action="store_true", help="Prepare opt-in child phase timing; does not execute or activate the worker.")
    args = parser.parse_args(argv)
    source_root = args.source_root.resolve()
    target = args.target or (
        source_root / "output" / "chat_integration_p1_p2_20261016" / "lq_pt_runtime" / "successor_reproduced"
    )
    receipt = prepare(target, source_root=source_root, phase_timing=args.phase_timing)
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
