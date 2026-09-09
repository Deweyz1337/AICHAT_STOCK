from __future__ import annotations

from django.test import SimpleTestCase

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.answer_validation import validate_answer_obligations
from ai_chat.application.qualitative_documents import (
    QUALITATIVE_INTENTS,
    _extractor_features,
    _qualitative_evidence_matches_request,
)
from ai_chat.application.service import ChatApplicationService
from ai_chat.application.structured_handlers import MacroSeriesHandler
from ai_chat.domain.contracts import (
    Answer,
    AuthorizationContext,
    EvidenceReceipt,
    TurnRequest,
)
from ai_chat.domain.intent import resolve_temporal_intent
from ai_chat.infrastructure.knowledge import _typed_claim_guard_failure


AUTH = AuthorizationContext("public", "p0-test")


class _Financial:
    ticker_universe = {"FPT", "HPG"}

    def __init__(self, *, metrics=(), facts=()):
        self.metrics = list(metrics)
        self.facts = list(facts)

    def resolve_metric_keys(self, _text):
        return self.metrics, []

    def fetch_facts(self, _ticker, metric_keys, _as_of):
        return {
            "facts": self.facts,
            "missing_metrics": metric_keys if not self.facts else [],
            "period_resolution": {"fallback_applied": False},
        }


class _Document:
    corpus_id = "p0-corpus"

    def __init__(self, coverage=True, answer=None):
        self.coverage = coverage
        self.answer_calls = 0
        self._answer = answer or Answer(
            "full",
            "R2 document answer",
            "document_explanation",
            ({"ticker": "FPT", "metric": "total_assets", "period": "2025-12-31", "unit": "VND"},),
            (EvidenceReceipt(
                "doc:p0",
                "document",
                "fixture",
                "total_assets",
                {"period": "2025-12-31"},
            ),),
        )

    def probe_coverage(self, _obligation, **_kwargs):
        return self.coverage

    def answer(self, _text, *, ticker, auth):
        self.answer_calls += 1
        return self._answer


class _Turn:
    class Status:
        COMPLETED = "completed"
        FAILED = "failed"
        CANCELLED = "cancelled"
        CANCEL_REQUESTED = "cancel_requested"

    status = "queued"
    request_payload = {}
    input_text = "Tổng tài sản FPT năm 2025 là bao nhiêu?"
    idempotency_key = "p0-fallback"
    conversation_id = "conversation-p0"


class _Turns:
    def mark_running(self, turn):
        turn.status = "running"
        return turn, True

    def publish(self, turn, answer):
        turn.answer = answer
        turn.status = "completed"
        return turn

    def fail(self, turn, code, detail, **_kwargs):
        turn.failure = (code, detail)
        return turn

    def request_cancel(self, turn):
        return turn


class R1DiagnosticTests(SimpleTestCase):
    def test_known_ticker_and_unknown_metric_are_reported_separately(self):
        answer = DeterministicExecutor(_Financial()).execute(
            TurnRequest("Phải trả người bán của FPT?", "unknown-metric"), AUTH
        )
        self.assertEqual(answer.degradation, "unknown_metric")
        self.assertIn("Đã nhận diện mã FPT", answer.text)
        self.assertNotIn("cần mã cổ phiếu", answer.text.casefold())

    def test_missing_ticker_has_a_typed_entity_diagnostic(self):
        answer = DeterministicExecutor(_Financial(metrics=("total_assets",))).execute(
            TurnRequest("Tổng tài sản năm 2025?", "missing-entity"), AUTH
        )
        self.assertEqual(answer.degradation, "missing_entity")
        self.assertIn("mã cổ phiếu", answer.text)


class ResultAwareFallbackTests(SimpleTestCase):
    def test_automatic_r1_insufficient_falls_back_to_covered_r2(self):
        document = _Document(coverage=True)
        service = ChatApplicationService(
            _Turns(),
            DeterministicExecutor(
                _Financial(metrics=("total_assets",)),
                document_repository=document,
            ),
            document_allowed_plans=frozenset({"free"}),
        )
        turn = service.run(AUTH, _Turn())
        self.assertFalse(hasattr(turn, "failure"))
        self.assertEqual(turn.answer.text, "R2 document answer")
        self.assertEqual(turn.answer.routing_metadata["selected_routes"], ["R1", "R2"])
        self.assertEqual(turn.answer.routing_metadata["attempted_routes"], ["R1", "R2"])
        self.assertEqual(turn.answer.routing_metadata["coverage_qualified_routes"], ["R1", "R2"])
        self.assertEqual(turn.answer.routing_metadata["answering_routes"], ["R2"])
        self.assertEqual(turn.answer.routing_metadata["plan_version"], "coverage-first-v2")
        self.assertEqual(turn.answer.routing_metadata["fallback_from"]["state"], "insufficient")
        self.assertEqual(document.answer_calls, 1)

    def test_r1_does_not_fallback_when_document_probe_denies_coverage(self):
        document = _Document(coverage=False)
        service = ChatApplicationService(
            _Turns(),
            DeterministicExecutor(
                _Financial(metrics=("total_assets",)),
                document_repository=document,
            ),
            document_allowed_plans=frozenset({"free"}),
        )
        turn = service.run(AUTH, _Turn())
        self.assertEqual(turn.answer.state, "insufficient")
        self.assertEqual(turn.answer.routing_metadata["selected_routes"], ["R1"])
        self.assertEqual(turn.answer.routing_metadata["attempted_routes"], ["R1"])
        self.assertEqual(turn.answer.routing_metadata["coverage_qualified_routes"], ["R1"])
        self.assertEqual(turn.answer.routing_metadata["answering_routes"], [])
        self.assertEqual(document.answer_calls, 0)


class R2SemanticGuardTests(SimpleTestCase):
    def test_net_revenue_cannot_use_a_tax_subject(self):
        failure = _typed_claim_guard_failure(
            "Doanh thu thuần của DCM trong 2025 là bao nhiêu?",
            ({"subject": "Thuế thu nhập doanh nghiệp", "period": "2025-12-31"},),
        )
        self.assertEqual(failure, "metric_mismatch")

    def test_inventory_total_cannot_use_one_component(self):
        failure = _typed_claim_guard_failure(
            "Giá trị hàng tồn kho cuối 2025 là bao nhiêu?",
            ({"subject": "Hàng hóa", "period": "2025-12-31"},),
        )
        self.assertEqual(failure, "metric_mismatch")

    def test_future_period_cannot_answer_an_annual_request(self):
        failure = _typed_claim_guard_failure(
            "Giá trị hàng tồn kho cuối 2025 là bao nhiêu?",
            ({"subject": "Hàng tồn kho", "period": "2026-01-01"},),
        )
        self.assertEqual(failure, "period_mismatch")

    def test_qualitative_role_and_shareholder_subtype_must_match(self):
        intents = {intent.concept_id: intent for intent in QUALITATIVE_INTENTS}
        self.assertFalse(
            _qualitative_evidence_matches_request(
                "Chủ tịch Hội đồng quản trị MWG là ai?",
                intents["board_of_directors"],
                "| Ông A | Thành viên HĐQT |",
            )
        )
        self.assertFalse(
            _qualitative_evidence_matches_request(
                "Cơ cấu cổ đông lớn của PVD như thế nào?",
                intents["ownership_shareholders"],
                "| Tên công ty con | Tỷ lệ sở hữu |\n| PVD Well | 100% |",
            )
        )
        self.assertTrue(
            _qualitative_evidence_matches_request(
                "Tổng giám đốc ANV là ai?",
                intents["executive_management"],
                "| Ông Doãn Tới | Tổng Giám đốc |",
            )
        )

    def test_independent_role_and_compound_roster_require_direct_evidence(self):
        intents = {intent.concept_id: intent for intent in QUALITATIVE_INTENTS}
        self.assertFalse(
            _qualitative_evidence_matches_request(
                "Thành viên HĐQT độc lập của BMP gồm những ai?",
                intents["board_of_directors"],
                "| Ông A | Chủ tịch |\n| Bà B | Thành viên |",
            )
        )
        self.assertFalse(
            _qualitative_evidence_matches_request(
                "Ai vừa đồng thời nằm trong HĐQT và ban điều hành của PVD?",
                intents["executive_management"],
                "| Ông A | Tổng Giám đốc |",
            )
        )

    def test_company_related_to_chairman_is_not_a_board_member_row(self):
        intents = {intent.concept_id: intent for intent in QUALITATIVE_INTENTS}
        quote = "| Coast Beacon Inc. | Công ty liên quan của Chủ tịch Hội đồng Quản trị |"

        features = _extractor_features(
            quote,
            quote,
            intents["board_of_directors"],
        )

        self.assertEqual(features["member_rows"], 0)
        self.assertFalse(features["supported"])


class AnswerObligationValidatorTests(SimpleTestCase):
    @staticmethod
    def _answer(subject, *, unit="VND", period="2025-12-31", metric=None, quote=None):
        claim = {
            "subject": subject,
            "unit": unit,
            "period": period,
        }
        if metric:
            claim["metric"] = metric
        if quote:
            claim["quote"] = quote
        return Answer(
            "full",
            f"- Đã xác minh — {subject}: 1 {unit}",
            "document_explanation",
            (claim,),
            (EvidenceReceipt(
                "p0:evidence",
                "typed_financial_table_cell",
                "fixture",
                "p0",
                {"period": period},
            ),),
        )

    def test_component_cannot_be_full_for_total_finance_expense(self):
        result = validate_answer_obligations(
            TurnRequest("Chi phí tài chính của REE là bao nhiêu?", "p0-finance-expense"),
            self._answer("Chi phí tài chính khác"),
        )
        self.assertEqual(result.state, "insufficient")
        self.assertEqual(result.degradation, "semantic_validation_failed")
        self.assertFalse(result.claims)
        self.assertIn("metric_mismatch", result.routing_metadata["semantic_validation"]["failures"])

    def test_wrong_table_subject_cannot_be_full_for_operating_profit(self):
        result = validate_answer_obligations(
            TurnRequest("Lợi nhuận từ hoạt động kinh doanh của HPG năm 2025 là bao nhiêu?", "p0-op-profit"),
            self._answer("Từ 1 năm trở xuống"),
        )
        self.assertEqual(result.state, "insufficient")
        self.assertFalse(result.evidence)

    def test_multi_metric_answer_is_partial_when_one_operand_is_missing(self):
        result = validate_answer_obligations(
            TurnRequest(
                "Nợ phải trả hợp nhất của VIC tại 31/12/2025 gồm nợ ngắn hạn và dài hạn bao nhiêu?",
                "p0-liabilities",
            ),
            self._answer("Nợ ngắn hạn", metric="current_liabilities"),
        )
        self.assertEqual(result.state, "partial")
        self.assertEqual(
            set(result.routing_metadata["semantic_validation"]["missing_metrics"]),
            {"total_liabilities", "non_current_liabilities"},
        )
        self.assertTrue(result.claims)

    def test_aggregation_needs_every_operand_and_a_derived_result(self):
        result = validate_answer_obligations(
            TurnRequest("Tính tổng vay ngắn hạn và dài hạn của HPG.", "p0-borrowings"),
            self._answer("Vay ngắn hạn", metric="short_term_borrowings"),
        )
        self.assertEqual(result.state, "partial")
        failures = result.routing_metadata["semantic_validation"]["failures"]
        self.assertIn("missing_facets", failures)
        self.assertIn("operation_incomplete", failures)

    def test_share_count_rejects_currency_unit(self):
        result = validate_answer_obligations(
            TurnRequest(
                "Số lượng cổ phiếu lưu hành bình quân dùng tính EPS của HPG là bao nhiêu?",
                "p0-shares",
            ),
            self._answer("Số lượng cổ phiếu phổ thông lưu hành bình quân", unit="VND"),
        )
        self.assertEqual(result.state, "insufficient")
        self.assertIn("unit_mismatch", result.routing_metadata["semantic_validation"]["failures"])

    def test_future_period_is_rejected_not_presented_as_fallback(self):
        result = validate_answer_obligations(
            TurnRequest("Giá vốn của PNJ thay đổi ra sao trong 2025?", "p0-period"),
            self._answer(
                "Giá vốn hàng bán",
                period="2026-03-31",
                metric="cost_of_goods_sold",
            ),
        )
        self.assertEqual(result.state, "insufficient")
        self.assertIn("period_mismatch", result.routing_metadata["semantic_validation"]["failures"])

    def test_prior_period_is_visible_but_not_full(self):
        result = validate_answer_obligations(
            TurnRequest("Tiền và tương đương tiền của GAS cuối 2025 là bao nhiêu?", "p0-prior"),
            self._answer(
                "Tiền và tương đương tiền",
                period="2024-12-31",
                metric="cash_and_equivalents",
            ),
        )
        self.assertEqual(result.state, "partial")
        self.assertIn("period_not_exact", result.routing_metadata["semantic_validation"]["failures"])

    def test_qualitative_year_accepts_latest_verified_period_inside_year(self):
        quote = "Công ty con: Công ty TNHH Chứng khoán ACB — 100%."
        result = validate_answer_obligations(
            TurnRequest("Các công ty con của ACB ở năm 2026 là gì?", "p0-year-window"),
            Answer(
                "partial",
                quote,
                "document_explanation",
                ({
                    "concept_id": "subsidiaries",
                    "quote": quote,
                    "period": "2026-03-31",
                    "evidence_ids": ["p0:year-window"],
                },),
                (EvidenceReceipt(
                    "p0:year-window",
                    "document_chunk",
                    "fixture",
                    "subsidiaries",
                    {"period_end": "2026-03-31"},
                ),),
                degradation="partial_structured_block",
            ),
        )

        self.assertNotIn(
            "period_not_exact",
            result.routing_metadata["semantic_validation"]["failures"],
        )

    def test_qualitative_slash_quarter_is_exact_quarter_end(self):
        quote = "Hội đồng quản trị: Bà Nguyễn Bạch Điệp — Chủ tịch."
        result = validate_answer_obligations(
            TurnRequest(
                "Hội đồng quản trị của FRT tại quý 1/2026 gồm những ai?",
                "p0-quarter-slash",
            ),
            Answer(
                "full",
                quote,
                "relationship_graph",
                ({
                    "concept_id": "board_of_directors",
                    "quote": quote,
                    "period": "2026-03-31",
                    "evidence_ids": ["p0:quarter-slash"],
                },),
                (EvidenceReceipt(
                    "p0:quarter-slash",
                    "graph_relation",
                    "fixture",
                    "board_of_directors",
                    {"period_end": "2026-03-31"},
                ),),
                routing_metadata={"complete": True},
            ),
        )
        self.assertEqual(result.state, "full")
        self.assertNotIn(
            "period_not_exact",
            result.routing_metadata["semantic_validation"]["failures"],
        )

    def test_compound_qualitative_question_cannot_drop_key_audit_matters(self):
        quote = "Ý kiến của Kiểm toán viên: Báo cáo phản ánh trung thực và hợp lý."
        claim = {
            "concept_id": "audit_opinion",
            "quote": quote,
            "period": "2025-12-31",
        }
        answer = Answer(
            "full",
            quote,
            "document_explanation",
            (claim,),
            (EvidenceReceipt(
                "p0:audit",
                "document_chunk",
                "fixture",
                "audit_opinion",
                {"period_end": "2025-12-31"},
            ),),
        )
        result = validate_answer_obligations(
            TurnRequest(
                "Ý kiến kiểm toán và vấn đề kiểm toán trọng yếu của VIC trong 2025 là gì?",
                "p0-audit",
            ),
            answer,
        )
        self.assertEqual(result.state, "partial")
        self.assertEqual(
            result.routing_metadata["semantic_validation"]["missing_facets"],
            ["key_audit_matters"],
        )

    def test_exact_direct_metric_keeps_full(self):
        result = validate_answer_obligations(
            TurnRequest("EPS cơ bản của MWG quý 1 2026 là bao nhiêu?", "p0-valid"),
            self._answer(
                "Lãi cơ bản trên cổ phiếu",
                unit="VND/share",
                period="2026-03-31",
                metric="basic_eps",
            ),
        )
        self.assertEqual(result.state, "full")
        self.assertTrue(result.routing_metadata["semantic_validation"]["passed"])

    def test_valuation_bundle_fields_satisfy_requested_metrics(self):
        answer = Answer(
            "full",
            "FPT: P/E 11,2 lần; P/B 1,8 lần.",
            "valuation_snapshot",
            ({
                "ticker": "FPT",
                "trading_date": "2026-07-17",
                "pe_ttm": "11.2",
                "pb": "1.8",
            },),
            (EvidenceReceipt(
                "p0:valuation",
                "valuation_snapshot",
                "fixture",
                "FPT",
                {"trading_date": "2026-07-17"},
            ),),
        )

        result = validate_answer_obligations(
            TurnRequest("Định giá FPT hiện tại", "p0-valuation"),
            answer,
        )

        self.assertEqual(result.state, "full")
        self.assertTrue(result.routing_metadata["semantic_validation"]["passed"])

    def test_screener_row_fields_satisfy_requested_metrics(self):
        answer = Answer(
            "full",
            "FPT thỏa điều kiện: ROE 18,1%; P/E 11 lần.",
            "screener",
            ({
                "ticker": "FPT",
                "pe_ratio": "11",
                "roe": "18.1",
            },),
            (EvidenceReceipt(
                "p0:screener",
                "screener_result",
                "fixture",
                "FPT",
                {},
            ),),
        )

        result = validate_answer_obligations(
            TurnRequest("Lọc cổ phiếu ROE > 15 và P/E < 12", "p0-screener"),
            answer,
        )

        self.assertEqual(result.state, "full")
        self.assertTrue(result.routing_metadata["semantic_validation"]["passed"])

    def test_child_cost_row_cannot_answer_total_cost_of_goods_sold(self):
        claim = {
            "subject": "Tổng giá vốn hàng bán và dịch vụ cung cấp / Giá vốn khác",
            "unit": "VND",
            "period": "2025-12-31",
            "claim_id": "p0:cogs-claim",
            "source_cell_ids": ["cogs-child"],
        }
        answer = Answer(
            "full",
            "Giá vốn: 151 tỷ VND",
            "document_explanation",
            (claim,),
            (EvidenceReceipt(
                "p0:cogs-child",
                "typed_financial_table_cell",
                "fixture",
                "p0:cogs-claim",
                {
                    "period": "2025-12-31",
                    "row_path": [
                        "Tổng giá vốn hàng bán và dịch vụ cung cấp",
                        "Giá vốn khác",
                    ],
                },
            ),),
        )

        result = validate_answer_obligations(
            TurnRequest("Giá vốn hàng bán của VNM trong 2025 là bao nhiêu?", "p0-cogs-child"),
            answer,
        )

        self.assertEqual(result.state, "insufficient")
        self.assertIn(
            "metric_hierarchy_mismatch",
            result.routing_metadata["semantic_validation"]["failures"],
        )

    def test_governed_descendant_cannot_answer_total_assets(self):
        answer = Answer(
            "full",
            "Tổng tài sản: 100 tỷ VND",
            "document_explanation",
            ({
                "subject": "Tổng tài sản / Phải thu khách hàng",
                "unit": "VND",
                "period": "2025-12-31",
                "claim_id": "p0:asset-child-claim",
            },),
            (EvidenceReceipt(
                "p0:asset-child",
                "typed_financial_table_cell",
                "fixture",
                "p0:asset-child-claim",
                {
                    "period": "2025-12-31",
                    "row_path": ["Tổng tài sản", "Phải thu khách hàng"],
                },
            ),),
        )

        result = validate_answer_obligations(
            TurnRequest("Tổng tài sản của FPT năm 2025 là bao nhiêu?", "p0-asset-child"),
            answer,
        )

        self.assertEqual(result.state, "insufficient")
        self.assertIn(
            "metric_hierarchy_mismatch",
            result.routing_metadata["semantic_validation"]["failures"],
        )

    def test_board_executive_intersection_needs_both_sets_and_operation(self):
        answer = Answer(
            "full",
            "Ban Tổng Giám đốc: Ông A",
            "document_explanation",
            ({
                "concept_id": "executive_management",
                "quote": "| Ông A | Tổng Giám đốc |",
            },),
            (EvidenceReceipt(
                "p0:executives",
                "document_chunk",
                "fixture",
                "executive_management",
                {"concept_id": "executive_management"},
            ),),
            routing_metadata={"closed": True},
        )

        result = validate_answer_obligations(
            TurnRequest(
                "Ai vừa đồng thời nằm trong HĐQT và ban điều hành của PVD?",
                "p0-intersection",
            ),
            answer,
        )

        self.assertEqual(result.state, "partial")
        validation = result.routing_metadata["semantic_validation"]
        self.assertEqual(validation["operation"], "set_intersection")
        self.assertIn("board_of_directors", validation["missing_concepts"])
        self.assertIn("operation_incomplete", validation["failures"])

    def test_independent_board_member_requires_independent_role_evidence(self):
        answer = Answer(
            "full",
            "Hội đồng quản trị: Ông A - Chủ tịch; Bà B - Thành viên",
            "document_explanation",
            ({
                "concept_id": "board_of_directors",
                "quote": "| Ông A | Chủ tịch |\n| Bà B | Thành viên |",
            },),
            (EvidenceReceipt(
                "p0:board",
                "document_chunk",
                "fixture",
                "board_of_directors",
                {"concept_id": "board_of_directors"},
            ),),
            routing_metadata={"closed": True},
        )

        result = validate_answer_obligations(
            TurnRequest("Thành viên HĐQT độc lập của BMP gồm những ai?", "p0-independent"),
            answer,
        )

        self.assertEqual(result.state, "partial")
        self.assertIn(
            "independent_board_member",
            result.routing_metadata["semantic_validation"]["missing_facets"],
        )

    def test_partial_irrelevant_related_party_row_is_rejected(self):
        answer = Answer(
            "partial",
            "| Coast Beacon Inc. | Công ty liên quan của Chủ tịch Hội đồng Quản trị |",
            "document_explanation",
            ({
                "concept_id": "related_parties",
                "quote": "| Coast Beacon Inc. | Công ty liên quan của Chủ tịch Hội đồng Quản trị |",
            },),
            (EvidenceReceipt(
                "p0:related-party",
                "document_chunk",
                "fixture",
                "related_parties",
                {"concept_id": "related_parties"},
            ),),
            routing_metadata={"closed": False},
        )

        result = validate_answer_obligations(
            TurnRequest(
                "Hãy trả lời danh sách HĐQT của VHC chỉ khi có bằng chứng cho thấy danh sách là đầy đủ.",
                "p0-complete-board",
            ),
            answer,
        )

        self.assertEqual(result.state, "insufficient")
        validation = result.routing_metadata["semantic_validation"]
        self.assertIn("board_of_directors", validation["missing_concepts"])
        self.assertIn("concept_mismatch", validation["failures"])

    def test_incomplete_current_roster_stays_partial_with_explicit_reason(self):
        answer = Answer(
            "partial",
            "Ban Tổng Giám đốc: Ông A; Ông B đã miễn nhiệm",
            "document_explanation",
            ({
                "concept_id": "executive_management",
                "quote": "| Ông A | Tổng Giám đốc |\n| Ông B | Miễn nhiệm |",
            },),
            (EvidenceReceipt(
                "p0:management",
                "document_chunk",
                "fixture",
                "executive_management",
                {"concept_id": "executive_management"},
            ),),
            routing_metadata={"closed": False},
        )

        result = validate_answer_obligations(
            TurnRequest("Ban điều hành của SSI trong báo cáo gần nhất gồm những ai?", "p0-roster"),
            answer,
        )

        self.assertEqual(result.state, "partial")
        self.assertIn(
            "completeness_unverified",
            result.routing_metadata["semantic_validation"]["failures"],
        )


class MacroImpactSafetyTests(SimpleTestCase):
    def test_company_impact_question_is_not_promoted_from_one_macro_fact(self):
        class Repository:
            called = False

            def fetch_snapshot(self, *_args, **_kwargs):
                self.called = True
                return {"facts": [{"metric": "term_on", "value": "4.1"}]}

        repository = Repository()
        answer = MacroSeriesHandler(repository).try_execute(
            "Lãi suất ảnh hưởng thế nào đến chi phí vốn của SAB?",
            resolve_temporal_intent("", "2026-08-30"),
        )
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.degradation, "company_exposure_evidence_required")
        self.assertFalse(repository.called)
