"""Regression cases from the 79-question audit; all amounts are synthetic."""
from dataclasses import replace
from datetime import date

from django.test import SimpleTestCase

from ai_chat.application.answer_validation import validate_answer_obligations
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.routing import EntityResolver
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import Answer, AnswerRequirements, AuthorizationContext, EvidenceReceipt, Obligation, RequiredFacet, TurnRequest
from ai_chat import tests_semantic_planner as semantic_tests


def observations(tickers=("HPG", "HPG"), metric="financial_expenses", periods=("2025-12-31", "2024-12-31")):
    claims, receipts = [], []
    for index, (ticker, period) in enumerate(zip(tickers, periods)):
        eid = f"synthetic-{index}"
        claims.append({"ticker": ticker, "metric": metric, "period": period, "unit": "VND", "scope": "consolidated",
                       "value": str(100-index*20), "evidence_ids": [eid]})
        receipts.append(EvidenceReceipt(eid, "financial_note_cell", "fixture://regression", eid,
            {"ticker": ticker, "period": period, "unit": "VND", "scope": "consolidated", "period_kind": "annual"}))
    return Answer("full", "Synthetic observations", "financial_fact", tuple(claims), tuple(receipts))


class RequestRefinementTests(SimpleTestCase):
    def test_shs_is_retained_as_requested_candidate_without_corpus_coverage(self):
        resolver = EntityResolver({"VIX", "SSI", "HCM"}, preserve_uncovered=True)
        self.assertEqual(resolver.resolve_tickers("Danh mục VIX, SHS, SSI và HCM?"), ("VIX", "SHS", "SSI", "HCM"))
        self.assertEqual(resolver.resolve_tickers("ROE và BCTC là gì?"), ())
        self.assertEqual(resolver.resolve_tickers("DOI SANG DOANH THU"), ())
        self.assertEqual(resolver.resolve_tickers("Doanh thu của SHS năm 2025?"), ("SHS",))

    def test_exchange_is_never_a_company_even_if_present_in_universe(self):
        resolver = EntityResolver({"HOSE", "HNX", "FPT"}, preserve_uncovered=True)
        self.assertEqual(resolver.resolve_tickers("Các doanh nghiệp HOSE và HNX"), ())
        self.assertEqual(resolver.resolve_tickers("", "HOSE"), ())

    def test_dropped_planner_entity_remains_an_unanswered_obligation(self):
        request = TurnRequest("Tổng tài sản SSI và SHS năm 2025", "missing", context={"requested_tickers": ("SSI", "SHS")})
        normalized = normalize_obligations(request, (Obligation("assets", "structured_fact", ("SSI",), concept_id="total_assets"),))
        self.assertEqual(normalized[-1].entities, ("SHS",))
        self.assertIn("entity_requirement_unassigned", normalized[-1].requirements.unresolved)

    def test_two_lookups_keep_their_own_annual_and_quarter_dates(self):
        request = TurnRequest("Danh mục VIX cuối 2025 và quý I/2026", "dates")
        items = normalize_obligations(request, tuple(Obligation(str(i), "structured_fact", ("VIX",),
            concept_id="total_assets", period=period) for i, period in enumerate(("2025-12-31", "2026-03-31"))))
        self.assertEqual([i.requirements.requested_periods for i in items], [(date(2025,12,31),), (date(2026,3,31),)])
        self.assertTrue(all(i.requirements.requested_period_from is None for i in items))

    def test_comparison_keeps_bare_year_alongside_quarter(self):
        items = normalize_obligations(TurnRequest("So sánh tổng tài sản VIX cuối 2025 và quý I/2026", "comparison"),
            (Obligation("assets", "comparison", ("VIX",), concept_id="total_assets", operation="comparison"),))
        self.assertEqual(items[0].requirements.requested_periods, (date(2025,12,31), date(2026,3,31)))

    def test_latest_does_not_collapse_into_named_year(self):
        items = normalize_obligations(TurnRequest("Dư nợ margin SSI mới nhất và cuối 2025", "latest"),
            tuple(Obligation(str(i), "structured_fact", ("SSI",), concept_id="margin_lending", period=p)
                  for i,p in enumerate(("latest", "2025"))))
        self.assertEqual(len(items), 2)
        self.assertIsNone(items[0].requirements.requested_period)
        self.assertEqual(items[0].requirements.requested_periods, ())
        self.assertIn("latest_period_unverified", items[0].requirements.unresolved)
        self.assertNotIn("latest_period_unverified", items[1].requirements.unresolved)

    def test_margin_alias_has_executable_metric_for_each_obligation(self):
        items = normalize_obligations(TurnRequest("Dư nợ margin SSI năm 2024 và năm 2025", "alias"),
            tuple(Obligation(str(i), "structured_fact", ("SSI",), concept_id="margin_lending_balance", period=p)
                  for i,p in enumerate(("2024", "2025"))))
        self.assertTrue(all(i.requirements.metric_keys == ("margin_lending",) for i in items))
        self.assertTrue(all(not i.requirements.unresolved for i in items))

    def test_expense_pair_cannot_answer_profit_attribution(self):
        request = TurnRequest("HPG có lợi nhuận tăng chủ yếu do giá bán, sản lượng, biên gộp hay giảm chi phí tài chính?", "attribution")
        items = normalize_obligations(request, (Obligation("profit", "structured_fact", ("HPG",), concept_id="profit_attribution", operation="breakdown"),))
        result = validate_answer_obligations(request, observations(), obligations=items)
        self.assertEqual(result.state, "insufficient")
        self.assertFalse(result.claims)
        self.assertIn("chưa hỗ trợ", result.text)
        self.assertFalse(result.routing_metadata['semantic_validation']['passed'])

    def test_new_unsupported_concept_cannot_borrow_a_known_metric(self):
        request = TurnRequest("Phân tích chỉ tiêu mới cùng chi phí tài chính HPG", "unknown")
        items = normalize_obligations(request, (Obligation("new", "structured_fact", ("HPG",), concept_id="unimplemented_analysis"),))
        self.assertIn("unsupported_concept", items[0].requirements.unresolved)

    def test_deterministic_fallback_also_rejects_causal_surrogate(self):
        request = TurnRequest("HPG có lợi nhuận tăng chủ yếu do giá bán hay giảm chi phí tài chính?", "fallback")
        items = normalize_obligations(request, (Obligation("fallback", "document_fact", ("HPG",)),))
        result = validate_answer_obligations(request, observations(), obligations=items)
        self.assertEqual(result.state, "insufficient")
        self.assertFalse(result.claims)

    def test_dependent_partner_status_rejects_generic_related_party_table(self):
        request = TurnRequest("Khoản phải thu lớn nhất của MSN hiện đến từ đối tác nào? Có phải bên liên quan không?", "dependent")
        items = normalize_obligations(request, (Obligation("fallback", "document_fact", ("MSN",)),))
        answer = Answer("partial", "Các giao dịch bên liên quan", "document_explanation",
            ({"ticker":"MSN", "concept_id":"related_parties", "quote":"Thù lao ban quản lý", "evidence_ids":["related"]},),
            (EvidenceReceipt("related", "document", "fixture://related", "related", {"ticker":"MSN"}),))
        result = validate_answer_obligations(request, answer, obligations=items)
        self.assertEqual(result.state, "insufficient")
        self.assertFalse(result.claims)
        self.assertIn("dependent_subject_unverified", result.routing_metadata['semantic_validation']['rejected_claims'][0]['reasons'])

    def test_tcb_path_cannot_be_answered_by_related_party_deposits(self):
        request = TurnRequest("Từ TCB: ngân hàng → khách hàng vay → ngành nghề → tài sản bảo đảm → bên liên quan", "path")
        items = normalize_obligations(request, (Obligation("path", "relationship", ("TCB",), operation="list", relation_predicates=("HAS_ASSOCIATE",)),))
        answer = Answer("partial", "Bảng tiền gửi", "document_explanation",
            ({"ticker":"TCB", "concept_id":"related_parties", "quote":"Tiền gửi", "evidence_ids":["deposit"]},),
            (EvidenceReceipt("deposit", "document", "fixture://deposit", "deposit", {"ticker":"TCB"}),))
        result = validate_answer_obligations(request, answer, obligations=items)
        self.assertEqual(result.state, "insufficient")
        self.assertFalse(result.claims)
        self.assertIn("chuỗi quan hệ", result.text)

    def test_one_company_cannot_satisfy_two_company_obligation(self):
        item = Obligation("assets", "structured_fact", ("SSI", "SHS"),
            requirements=AnswerRequirements(metric_keys=("total_assets",), requested_period=date(2025,12,31)))
        answer = observations(("SSI",), "total_assets", ("2025-12-31",))
        result = validate_answer_obligations(TurnRequest("Tổng tài sản SSI và SHS", "entities"), answer, obligations=(item,))
        self.assertEqual(result.state, "partial")
        self.assertIn("SHS", result.text)
        both = observations(("SSI", "SHS"), "total_assets", ("2025-12-31", "2025-12-31"))
        self.assertEqual(validate_answer_obligations(TurnRequest("", "both"), both, obligations=(item,)).state, "full")

    def test_supported_simple_metric_is_still_publishable(self):
        request = TurnRequest("Chi phí tài chính HPG năm 2025", "positive")
        items = normalize_obligations(request, (Obligation("expense", "structured_fact", ("HPG",), concept_id="financial_expenses", period="2025"),))
        result = validate_answer_obligations(request, observations(("HPG",), periods=("2025-12-31",)), obligations=items)
        self.assertEqual(result.state, "full", result)

    def test_two_observations_are_not_a_verified_breakdown(self):
        item = Obligation("expense", "structured_fact", ("HPG",),
            requirements=AnswerRequirements(metric_keys=("financial_expenses",), operation="breakdown"))
        result = validate_answer_obligations(TurnRequest("", "breakdown"), observations(), obligations=(item,))
        self.assertEqual(result.state, "partial")
        self.assertIn("operation_incomplete", result.routing_metadata['semantic_validation']['failures'])

    def test_breakdown_with_all_declared_components_remains_publishable(self):
        item = Obligation("components", "document_fact", ("HPG",), requirements=AnswerRequirements(
            facets=(RequiredFacet("raw", ("Nguyên liệu",), "VND"), RequiredFacet("finished", ("Thành phẩm",), "VND")),
            operation="breakdown", requested_period=date(2025,12,31)))
        answer = observations(("HPG", "HPG"), periods=("2025-12-31", "2025-12-31"))
        answer = replace(answer, claims=tuple({**c,"metric":None,"subject":label} for c,label in zip(answer.claims, ("Nguyên liệu", "Thành phẩm"))))
        result = validate_answer_obligations(TurnRequest("", "complete-breakdown"), answer, obligations=(item,))
        self.assertEqual(result.state, "full", result)

    def test_clarification_is_published_without_retrieval(self):
        result = replace(semantic_tests.SemanticPlannerServiceTests._result(), clarification="Bạn muốn kiểm tra doanh nghiệp A và B nào?")
        executor = semantic_tests._Executor()
        service = ChatApplicationService(semantic_tests._Repository(), executor, semantic_planner=semantic_tests._Planner(result), semantic_planner_mode="primary")
        turn = service.run(AuthorizationContext("tenant", "principal"), semantic_tests.SemanticPlannerServiceTests._turn())
        self.assertEqual(turn.answer.state, "clarify")
        self.assertEqual(turn.answer.text, result.clarification)
        self.assertIsNone(executor.plan)

    def test_insufficient_explains_contract_failure_instead_of_missing_source(self):
        item = Obligation("missing", "document_fact", requirements=AnswerRequirements(unresolved=("financial_requirement_unresolved",)))
        result = validate_answer_obligations(TurnRequest("", "gap"), Answer("insufficient", "Chưa có nguồn", "financial_fact"), obligations=(item,))
        self.assertIn("chưa thể kết luận rằng nguồn không có dữ liệu", result.text)
