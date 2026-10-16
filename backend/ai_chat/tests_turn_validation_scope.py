import builtins
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from ai_chat.application.answer_validation import _g2_sh01_closed_table_coverage_binding
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.routing import EntityResolver, ObligationCompiler
from ai_chat.application.service import ChatApplicationService, _tc05_source_scope_state
from ai_chat.domain.contracts import (
    Answer,
    AuthorizationContext,
    EvidenceReceipt,
    TurnRequest,
)
from ai_chat.infrastructure import (
    tc05_msn_arrangers_chat_product_contract as tc05_contract,
)
from ai_chat.models import ChatTurn
from ai_chat.views import _tc05_explicit_selector_conflict

TC05_MODULE = "ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract"
REGISTRY_MODULE = "ai_chat.infrastructure.g2_ui_manifest_registry"
OPTIONAL_SOURCE_MODULES = (
    TC05_MODULE,
    "ai_chat.infrastructure.ftel20_chat_contract",
    "ai_chat.infrastructure.g2_test_financial_snapshot_repository",
    "ai_chat.infrastructure.g2_test_snapshot_repository",
    REGISTRY_MODULE,
    "ai_chat.infrastructure.g2_ui_snapshot_native_worker",
    "ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract",
    "ai_chat.infrastructure.vsh8_current_chat_contract",
    "ai_chat.infrastructure.tc08_distribution_agency_chat_adapter",
    "ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter",
    "ai_chat.infrastructure.tc03_debt_holding_chat_adapter",
    "ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract",
    "ai_chat.infrastructure.tc02_bank_branch_chat_adapter",
    "ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter",
)


def _deny_import(module_name):
    real_import = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name == module_name:
            raise AssertionError(f"unexpected optional contract import: {name}")
        return real_import(name, *args, **kwargs)

    return guarded


class Tc05ValidationScopeTests(SimpleTestCase):
    def test_unrelated_text_is_rejected_before_manifest_read(self):
        with patch.object(tc05_contract, "_product_manifest", side_effect=AssertionError("manifest read")) as read_manifest:
            self.assertFalse(tc05_contract.is_tc05_candidate_text("What are FOX's 2025 results?"))
        read_manifest.assert_not_called()

    def test_prefix_candidate_still_uses_manifest_derived_recognizer(self):
        text = "Theo thông cáo của Masan Group Corporation về khoản vay hợp vốn 2023."
        manifest = {"caller_contract": {"approved_text": text}}
        with patch.object(tc05_contract, "_product_manifest", return_value=(manifest, {})) as read_manifest:
            self.assertTrue(tc05_contract.is_tc05_candidate_text(text))
        read_manifest.assert_called_once_with()

    def test_service_g2_off_does_not_import_tc05_contract(self):
        with patch("builtins.__import__", side_effect=_deny_import(TC05_MODULE)):
            self.assertEqual(
                _tc05_source_scope_state(
                    enabled=False, text="ordinary turn", payload={}, prior_context={},
                    auth_service_plan="free",
                ),
                (False, False),
            )

    def test_unrelated_service_turn_never_runs_full_tc05_validation(self):
        with patch.object(tc05_contract, "_product_manifest", side_effect=AssertionError("manifest read")) as read_manifest, \
                patch.object(tc05_contract, "validate_original_turn") as validate:
            self.assertEqual(
                _tc05_source_scope_state(
                    enabled=True, text="What are FOX's 2025 results?", payload={}, prior_context={},
                    auth_service_plan="free",
                ),
                (False, False),
            )
        read_manifest.assert_not_called()
        validate.assert_not_called()

    def test_candidate_with_invalid_proof_is_still_rejected(self):
        with patch.object(tc05_contract, "is_tc05_candidate_text", return_value=True), \
                patch.object(tc05_contract, "validate_original_turn", return_value=None) as validate:
            state = _tc05_source_scope_state(
                enabled=True, text="locked question", payload={"text": "locked question"},
                prior_context={}, auth_service_plan="free",
            )
        self.assertEqual(state, (True, False))
        validate.assert_called_once()

    def test_candidate_with_valid_proof_keeps_full_validation_path(self):
        proof = ({"source": "verified"}, {"obligation": "bound"}, {"profile": "loaded"})
        with patch.object(tc05_contract, "is_tc05_candidate_text", return_value=True), \
                patch.object(tc05_contract, "validate_original_turn", return_value=proof) as validate:
            state = _tc05_source_scope_state(
                enabled=True, text="locked question", payload={"text": "locked question"},
                prior_context={}, auth_service_plan="free",
            )
        self.assertEqual(state, (True, True))
        validate.assert_called_once()

    def test_view_g2_off_does_not_import_tc05_contract(self):
        with patch("builtins.__import__", side_effect=_deny_import(TC05_MODULE)):
            self.assertFalse(_tc05_explicit_selector_conflict({}, "ordinary turn", enabled=False))


class ServiceRunScopeIntegrationTests(SimpleTestCase):
    def test_g2_off_ordinary_lq_pt03_and_general_turns_skip_source_contract_imports(self):
        texts = (
            (
                "LQ01",
                (
                    "Theo báo cáo tài chính năm 2025 của FPT Telecom Joint Stock Corporation (FOX), "
                    "nguồn công bố các bên liên quan và mô tả quan hệ nào trong bảng được chọn?"
                ),
            ),
            (
                "PT03",
                ("Theo hồ sơ nguồn, các quan sát nào được công bố cho VSH trong phạm vi được hỏi?"),
            ),
            ("general", "Giải thích hệ số P/E là gì?"),
        )
        attempted = []
        real_import = builtins.__import__

        def guarded_import(name, *args, **kwargs):
            if any(name == module or name.startswith(module + ".") for module in OPTIONAL_SOURCE_MODULES):
                attempted.append(name)
                raise AssertionError(f"unexpected G2-off source contract import: {name}")
            return real_import(name, *args, **kwargs)

        with self.settings(AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED=False):
            for index, (_case, text) in enumerate(texts):
                repository = _OfflineServiceRepository()
                executor = _OfflineServiceExecutor()
                service = ChatApplicationService(repository, executor)
                self.assertFalse(service.g2_test_enabled)
                turn = SimpleNamespace(
                    Status=ChatTurn.Status,
                    status=ChatTurn.Status.ADMITTED,
                    request_payload={},
                    input_text=text,
                    idempotency_key=f"offline-{index}",
                    conversation_id=f"conversation-{index}",
                    id=f"turn-{index}",
                )
                with patch("builtins.__import__", side_effect=guarded_import):
                    service.run(AuthorizationContext("public", f"guest:{index}"), turn)
                self.assertEqual(repository.published, 1)
                self.assertEqual(repository.failed, 0)
                self.assertEqual(executor.called, 1)

        self.assertEqual(attempted, [])


class _OfflineServiceRepository:
    def __init__(self):
        self.published = 0
        self.failed = 0

    def mark_running(self, turn):
        turn.status = ChatTurn.Status.RUNNING
        return turn, True

    def conversation_context(self, _turn):
        return {}

    def save_intent_context(self, _turn, _context):
        return None

    def publish(self, turn, answer):
        self.published += 1
        turn.answer = answer
        turn.status = ChatTurn.Status.COMPLETED
        return turn

    def fail(self, turn, _code, _detail, *, retryable=False):
        self.failed += 1
        turn.status = ChatTurn.Status.FAILED
        return turn


class _OfflineServiceExecutor:
    _financial = None
    _document = None
    _relationship = None

    def __init__(self):
        self.called = 0

    def execute(self, request, _auth, execution_plan=None):
        self.called += 1
        return Answer(
            state="insufficient",
            text="",
            capability_id=request.capability_id or "financial_fact",
        )


class G2SelectorScopeTests(SimpleTestCase):
    def test_ftel20_runtime_packet_is_not_consulted_when_g2_is_off(self):
        resolver = EntityResolver(set())
        with (
            patch.object(resolver, "_ts05_source_scoped_tickers", return_value=None),
            patch.object(resolver, "_qt06_source_scoped_tickers", return_value=None),
            patch.object(resolver, "_qt07_source_scoped_tickers", return_value=None),
            patch.object(ObligationCompiler, "_g2_snapshot_flag_enabled", return_value=False),
            patch.object(resolver, "_ftel20_source_scoped_tickers") as ftel20,
        ):
            resolver.resolve_tickers("FPT")
        ftel20.assert_not_called()

    def test_executor_loads_profile_only_after_g2_server_marker(self):
        executor = object.__new__(DeterministicExecutor)
        executor._g2_test_enabled = True
        request = TurnRequest("text", "key", context={})
        with patch("importlib.import_module") as import_module:
            self.assertIsNone(executor._source_tickerless_context(
                TC05_MODULE, "source_tickerless_context_profile", request,
                marker="g2_tc05_source_eligible_auto",
            ))
        import_module.assert_not_called()

    def test_executor_g2_off_skips_even_a_marked_profile(self):
        executor = object.__new__(DeterministicExecutor)
        executor._g2_test_enabled = False
        request = TurnRequest("text", "key", context={"g2_tc05_source_eligible_auto": True})
        with patch("importlib.import_module") as import_module:
            self.assertIsNone(executor._source_tickerless_context(
                TC05_MODULE, "source_tickerless_context_profile", request,
                marker="g2_tc05_source_eligible_auto",
            ))
        import_module.assert_not_called()

    def test_executor_preserves_marked_source_profile_validation(self):
        executor = object.__new__(DeterministicExecutor)
        executor._g2_test_enabled = True
        request = TurnRequest("text", "key", context={"g2_tc05_source_eligible_auto": True})
        profile = object()
        module = SimpleNamespace(source_tickerless_context_profile=Mock(return_value=profile))
        with patch("importlib.import_module", return_value=module) as import_module:
            result = executor._source_tickerless_context(
                TC05_MODULE, "source_tickerless_context_profile", request,
                marker="g2_tc05_source_eligible_auto",
            )
        self.assertIs(result, profile)
        import_module.assert_called_once_with(TC05_MODULE)
        module.source_tickerless_context_profile.assert_called_once_with(request)


class Sh01CoverageLookupScopeTests(SimpleTestCase):
    def test_unmarked_claim_is_rejected_before_registry_import(self):
        with patch("builtins.__import__", side_effect=_deny_import(REGISTRY_MODULE)):
            self.assertFalse(_g2_sh01_closed_table_coverage_binding({}, ()))

    def test_marked_sh01_claim_still_requires_full_source_coverage_binding(self):
        manifest_sha = "a" * 64
        coverage_id = "coverage-1"
        document_id = "document-1"
        version_id = "version-1"
        chunk_id = "chunk-1"
        day = "2024-12-31"
        assertion_ids = [f"assertion-{index}" for index in range(6)]
        object_ids = [f"object-{index}" for index in range(6)]
        object_names = [f"Entity {index}" for index in range(6)]
        scope = {
            "selected_assertion_ids": assertion_ids,
            "selected_object_ids": object_ids,
            "selected_object_names": object_names,
            "observed_as_of": day,
            "predicate": "HAS_SUBSIDIARY",
            "reporting_scope": "consolidated",
            "table_start_line": 5,
            "table_end_line": 14,
            "member_lines": [9, 10, 11, 12, 13, 14],
            "source_chunk_ids": [chunk_id],
            "coverage_id": coverage_id,
            "source_document_id": document_id,
            "source_version_id": version_id,
            "canonical_legal_subject_id": "subject-1",
            "reporting_entity_id": "entity-1",
        }
        claim = {
            "g2_test_snapshot": True,
            "test_business_code": "SH01",
            "ui_partition_ticker": "FOX",
            "native_source_ticker": "FOX",
            "g2_source_table_coverage_scope": scope,
            "g2_source_table_coverage_operation": "count",
            "test_manifest_sha256": manifest_sha,
            "evidence_ids": ["evidence-coverage"],
            "source_observed_as_of": day,
            "source_reporting_subject_id": "subject-1",
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "validity_status": "point_observation",
            "source_observed_as_of_precision": "day",
            "complete_source_coverage": True,
            "coverage_status": "complete_disclosed_list",
            "complete": True,
            "predicate": "HAS_SUBSIDIARY",
            "value": 6,
            "unit": "entities",
            "source_count_basis": "distinct_native_object_ids",
            "source_coverage_record_id": coverage_id,
            "source_observation_assertion_ids": assertion_ids,
            "object_id": None,
        }
        receipt = EvidenceReceipt(
            evidence_id="evidence-coverage",
            source_type="reviewed_source_evidence",
            source_ref="source-ref",
            claim_scope=coverage_id,
            metadata={
                "g2_test_snapshot": True,
                "test_business_code": "SH01",
                "test_manifest_sha256": manifest_sha,
                "test_source_document_id": document_id,
                "test_source_version_id": version_id,
                "source_document_id": document_id,
                "document_version_id": version_id,
                "source_chunk_id": chunk_id,
                "line_start": 9,
                "line_end": 14,
                "source_table_coverage_id": coverage_id,
                "source_observation_assertion_id": None,
            },
        )
        registry = SimpleNamespace(approved_chat_unit_rules=Mock(return_value=[{
            "sha256": manifest_sha,
            "source_table_query_operation": "count",
        }]))
        with patch.dict("sys.modules", {REGISTRY_MODULE: registry}):
            self.assertTrue(_g2_sh01_closed_table_coverage_binding(claim, (receipt,)))
        registry.approved_chat_unit_rules.assert_called_once_with(ticker="FOX", business_code="SH01")
        registry.approved_chat_unit_rules.reset_mock()

        with patch.dict("sys.modules", {REGISTRY_MODULE: registry}):
            claim["test_manifest_sha256"] = "b" * 64
            self.assertFalse(_g2_sh01_closed_table_coverage_binding(claim, (receipt,)))
            claim["test_manifest_sha256"] = manifest_sha

            claim["ui_partition_ticker"] = "MSN"
            self.assertFalse(_g2_sh01_closed_table_coverage_binding(claim, (receipt,)))
            claim["ui_partition_ticker"] = "FOX"

            claim["source_observed_as_of"] = "2025-12-31"
            self.assertFalse(_g2_sh01_closed_table_coverage_binding(claim, (receipt,)))
            claim["source_observed_as_of"] = day

            receipt.metadata["document_version_id"] = "wrong-version"
            self.assertFalse(_g2_sh01_closed_table_coverage_binding(claim, (receipt,)))
            receipt.metadata["document_version_id"] = version_id

            claim["evidence_ids"] = ["different-evidence"]
            self.assertFalse(_g2_sh01_closed_table_coverage_binding(claim, (receipt,)))

        self.assertGreaterEqual(registry.approved_chat_unit_rules.call_count, 3)
