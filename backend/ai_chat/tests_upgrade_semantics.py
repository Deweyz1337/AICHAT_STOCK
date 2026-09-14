"""Held-out semantic checks for the bounded semantic upgrade families."""

from datetime import date

from django.test import SimpleTestCase, TestCase

from ai_chat.application.answer_composition import compose_answer
from ai_chat.application.answer_validation import (
    EXPLANATION_CLAIM_TYPE,
    EXPLANATION_CONCEPT_ID,
    MARGIN_LENDING_INCOME_MEASURE_REASON,
    compile_answer_obligation,
    reconcile_answer_obligations,
    validate_answer_obligations,
)
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import (
    Answer, AnswerRequirements, AuthorizationContext, EvidenceReceipt, Obligation, TurnRequest,
)
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.tests_request_pipeline import _Financial


class MarginIncomeSemanticUpgradeTests(SimpleTestCase):
    def _request(self, text: str) -> TurnRequest:
        return TurnRequest(text=text, idempotency_key=f"upgrade:{abs(hash(text))}")

    def _planner_obligation(self, text: str, *, concept_id: str | None = "margin_lending") -> Obligation:
        return Obligation(
            "planner-1",
            "structured_fact",
            ("ABC",),
            concept_id=concept_id,
            operation="lookup",
            query_text=text,
        )

    def test_vietnamese_and_english_income_variants_do_not_use_balance_surrogate(self):
        variants = (
            "Thu nhập từ cho vay margin của ABC năm 2025 là bao nhiêu?",
            "Margin lending interest income for ABC in 2025?",
            "Doanh thu cho vay ký quỹ của ABC quý 1/2026 là bao nhiêu?",
        )
        for text in variants:
            with self.subTest(text=text):
                normalized = normalize_obligations(
                    self._request(text),
                    (self._planner_obligation(text),),
                )
                requirements = normalized[0].requirements
                self.assertIsNotNone(requirements)
                self.assertIn(MARGIN_LENDING_INCOME_MEASURE_REASON, requirements.unresolved)
                self.assertIn("margin_lending", requirements.metric_keys)

    def test_deterministic_fallback_keeps_explicit_gap_when_planner_omits_concept(self):
        text = "Interest income from margin lending for ABC in 2025?"
        normalized = normalize_obligations(
            self._request(text),
            (self._planner_obligation(text, concept_id=None),),
        )
        requirements = normalized[0].requirements
        self.assertIsNotNone(requirements)
        self.assertIn(MARGIN_LENDING_INCOME_MEASURE_REASON, requirements.unresolved)

    def test_standalone_validation_rejects_verified_balance_claim_for_income_request(self):
        text = "Thu nhập từ cho vay margin của ABC năm 2025 là bao nhiêu?"
        receipt = EvidenceReceipt(
            "e-balance",
            "structured",
            "fixture://margin-balance",
            "margin-balance",
            {
                "ticker": "ABC",
                "cell_period": "2025-12-31",
                "period_kind": "annual",
            },
        )
        answer = Answer(
            "full",
            "Dư nợ margin của ABC là 100 VND.",
            "financial_fact",
            claims=(
                {
                    "claim_id": "balance-claim",
                    "metric": "margin_lending",
                    "label": "Dư nợ cho vay ký quỹ",
                    "ticker": "ABC",
                    "value": "100",
                    "unit": "VND",
                    "period": "2025-12-31",
                    "evidence_ids": ["e-balance"],
                },
            ),
            evidence=(receipt,),
        )
        validated = validate_answer_obligations(self._request(text), answer)
        self.assertEqual(validated.state, "insufficient")
        self.assertEqual(validated.claims, ())
        self.assertIn("chỉ tiêu thu nhập hoặc doanh thu riêng", validated.text)
        self.assertIn(
            MARGIN_LENDING_INCOME_MEASURE_REASON,
            validated.routing_metadata["requirement_gaps"],
        )

    def test_margin_balance_control_remains_exact_and_publishable(self):
        text = "Dư nợ cho vay ký quỹ của ABC cuối quý 1/2026 là bao nhiêu?"
        obligation = self._planner_obligation(text)
        normalized = normalize_obligations(self._request(text), (obligation,))
        requirements = normalized[0].requirements
        self.assertEqual(requirements.metric_keys, ("margin_lending",))
        self.assertEqual(requirements.requested_period, date(2026, 3, 31))
        self.assertNotIn(MARGIN_LENDING_INCOME_MEASURE_REASON, requirements.unresolved)

        receipt = EvidenceReceipt(
            "e-control",
            "structured",
            "fixture://margin-balance",
            "margin-balance",
            {
                "ticker": "ABC",
                "cell_period": "2026-03-31",
                "period_kind": "quarter",
            },
        )
        answer = Answer(
            "full",
            "",
            "financial_fact",
            claims=(
                {
                    "claim_id": "control-claim",
                    "obligation_id": "planner-1",
                    "metric": "margin_lending",
                    "label": "Dư nợ cho vay ký quỹ",
                    "ticker": "ABC",
                    "value": "100",
                    "unit": "VND",
                    "period": "2026-03-31",
                    "evidence_ids": ["e-control"],
                },
            ),
            evidence=(receipt,),
        )
        validated = validate_answer_obligations(
            self._request(text),
            answer,
            obligations=normalized,
        )
        self.assertEqual(validated.state, "full")
        self.assertTrue(validated.routing_metadata["semantic_validation"]["passed"])

    def test_broad_interest_row_without_margin_scope_is_not_overclassified(self):
        text = "Lãi từ các khoản cho vay và phải thu của ABC năm 2025?"
        requirements = normalize_obligations(
            self._request(text),
            (Obligation("interest", "structured_fact", ("ABC",), concept_id="net_interest_income"),),
        )[0].requirements
        self.assertNotIn(MARGIN_LENDING_INCOME_MEASURE_REASON, requirements.unresolved)


class MarginIncomeFallbackServiceTests(TestCase):
    class _FailingPlanner:
        provider = "test"
        model = "forced-error"

        def plan(self, request, *, tickers):
            raise RuntimeError("forced_provider_error")

    def test_forced_planner_error_uses_deterministic_gap(self):
        financial = _Financial()
        financial.ticker_universe = {"ABC"}
        service = ChatApplicationService(
            ChatTurnRepository(),
            DeterministicExecutor(financial),
            semantic_planner=self._FailingPlanner(),
            semantic_planner_mode="primary",
        )
        request = TurnRequest(
            "Thu nhập từ cho vay margin của ABC năm 2025 là bao nhiêu?",
            "margin-fallback-service",
        )
        auth = AuthorizationContext("public", "margin-fallback-test", "internal")
        turn, _ = service.admit(auth, request)
        service.run(auth, turn)
        turn.refresh_from_db()

        self.assertEqual(turn.answer_payload["state"], "insufficient")
        self.assertEqual(turn.answer_payload["claims"], [])
        self.assertIn(
            "margin_lending_income_measure_unsupported",
            turn.answer_payload["routing"]["requirement_gaps"],
        )
        self.assertEqual(turn.answer_payload["routing"]["semantic_planner"]["status"], "fallback_error")
        self.assertIn("chỉ tiêu thu nhập hoặc doanh thu riêng", turn.answer_text)


class IssuerExplanationSemanticUpgradeTests(SimpleTestCase):
    """Validate typed issuer explanations independently from numeric facts."""

    def _request(self, text: str, *tickers: str) -> TurnRequest:
        return TurnRequest(
            text,
            f"explanation:{abs(hash(text))}",
            ticker=tickers[0] if tickers else None,
            context={"requested_tickers": list(tickers)},
        )

    def _document_obligation(self, text: str, *tickers: str) -> Obligation:
        return Obligation(
            "explanation",
            "document_fact",
            tuple(tickers),
            concept_id=EXPLANATION_CONCEPT_ID,
            operation="lookup",
            evidence_requirement="document",
            query_text=text,
        )

    def _normalized(self, text: str, *tickers: str):
        return normalize_obligations(
            self._request(text, *tickers),
            (self._document_obligation(text, *tickers),),
        )

    def _answer(self, ticker: str, metric: str, quote: str, **overrides) -> Answer:
        evidence_id = overrides.pop("evidence_id", f"evidence-{ticker.lower()}")
        source_ticker = overrides.pop("source_ticker", ticker)
        source_metric = overrides.pop("source_metric", metric)
        source_period = overrides.pop("source_period", "2026-03-31")
        source_scope = overrides.pop("source_scope", "consolidated")
        source_basis = overrides.pop("source_basis", "reported")
        claim = {
            "claim_id": f"claim-{ticker.lower()}",
            "claim_type": EXPLANATION_CLAIM_TYPE,
            "concept_id": EXPLANATION_CONCEPT_ID,
            "metric": metric,
            "ticker": ticker,
            "quote": quote,
            "period_end": source_period,
            "scope": source_scope,
            "comparability_basis": source_basis,
            "document_version_id": f"document-{source_ticker.lower()}",
            "evidence_ids": [evidence_id],
        }
        metadata = {
            "ticker": source_ticker,
            "metric": source_metric,
            "source_kind": "company_published",
            "period_end": source_period,
            "scope": source_scope,
            "comparability_basis": source_basis,
            "document_version_id": f"document-{source_ticker.lower()}",
            "quote": quote,
        }
        metadata.update(overrides)
        receipt = EvidenceReceipt(
            evidence_id,
            "document_chunk",
            f"chunk-{source_ticker.lower()}",
            EXPLANATION_CONCEPT_ID,
            metadata,
        )
        return Answer(
            "full",
            quote,
            "document_explanation",
            claims=(claim,),
            evidence=(receipt,),
        )

    def test_plain_metric_lookup_does_not_gain_unasked_explanation(self):
        text = "HDC doanh thu thuần hợp nhất quý 1/2026 là bao nhiêu?"
        normalized = normalize_obligations(
            self._request(text, "HDC"),
            (Obligation("amount", "structured_fact", ("HDC",), concept_id="net_revenue", query_text=text),),
        )
        self.assertEqual(len(normalized), 1)
        self.assertNotIn(EXPLANATION_CONCEPT_ID, {
            item.concept_id for item in normalized
        })

    def test_hallucinated_typed_explanation_is_removed_from_plain_lookup(self):
        # A provider may emit the closed qualitative type even though the raw
        # question asks only for a number. The provider label must not add an
        # unrequested R2 goal; the deterministic metric contract remains.
        text = "HDC doanh thu thuần hợp nhất quý 1/2026 là bao nhiêu?"
        normalized = normalize_obligations(
            self._request(text, "HDC"),
            (self._document_obligation(text, "HDC"),),
        )
        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0].kind, "structured_fact")
        self.assertEqual(normalized[0].concept_id, "net_revenue")
        self.assertNotEqual(normalized[0].concept_id, EXPLANATION_CONCEPT_ID)

    def test_explanation_uses_current_period_while_change_keeps_both_numeric_periods(self):
        text = (
            "HDC doanh thu thuần hợp nhất quý 1/2026 tăng bao nhiêu so với "
            "quý 1/2025 và công ty giải trình nguyên nhân gì?"
        )
        normalized = normalize_obligations(
            self._request(text, "HDC"),
            (self._document_obligation(text, "HDC"),),
        )
        explanation = next(item for item in normalized if item.concept_id == EXPLANATION_CONCEPT_ID)
        numeric = next(item for item in normalized if item.concept_id == "net_revenue")
        self.assertEqual(explanation.requirements.requested_periods, (date(2026, 3, 31),))
        self.assertEqual(
            numeric.requirements.requested_periods,
            (date(2026, 3, 31), date(2025, 3, 31)),
        )
        self.assertEqual(numeric.requirements.operation, "difference")

    def test_amount_and_change_goals_remain_direct_alongside_explanation(self):
        amount_text = "HDC doanh thu thuần hợp nhất quý 1/2026 là bao nhiêu và công ty giải trình nguyên nhân gì?"
        amount_items = normalize_obligations(
            self._request(amount_text, "HDC"),
            (
                Obligation("amount", "structured_fact", ("HDC",), concept_id="net_revenue", query_text=amount_text),
                Obligation("research", "research", ("HDC",), query_text=amount_text),
            ),
        )
        amount_numeric = [item for item in amount_items if item.concept_id == "net_revenue"]
        amount_explanation = [item for item in amount_items if item.concept_id == EXPLANATION_CONCEPT_ID]
        self.assertEqual(len(amount_numeric), 1)
        self.assertEqual(amount_numeric[0].requirements.operation, "lookup")
        self.assertEqual(amount_numeric[0].answer_role, "direct")
        self.assertEqual(len(amount_explanation), 1)

        change_text = "HDC doanh thu thuần hợp nhất quý 1/2026 tăng bao nhiêu so với quý 1/2025 và công ty giải trình nguyên nhân gì?"
        numeric = Obligation(
            "numeric", "structured_fact", ("HDC",), concept_id="net_revenue",
            operation="percentage_change", query_text=change_text,
        )
        change_items = normalize_obligations(
            self._request(change_text, "HDC"),
            (numeric, Obligation("research", "research", ("HDC",), query_text=change_text)),
        )
        direct = [item for item in change_items if item.concept_id == "net_revenue"]
        explanation = [item for item in change_items if item.concept_id == EXPLANATION_CONCEPT_ID]
        self.assertEqual(len(direct), 1)
        self.assertEqual(direct[0].requirements.operation, "percentage_change")
        self.assertEqual(direct[0].answer_role, "direct")
        self.assertEqual(len(explanation), 1)
        self.assertEqual(explanation[0].requirements.operation, "lookup")
        self.assertEqual(explanation[0].requirements.metric_keys, ())

    def test_hdc_revenue_and_vic_profit_have_distinct_typed_contracts(self):
        cases = (
            (
                "HDC doanh thu thuần hợp nhất quý 1/2026 công ty giải trình nguyên nhân gì?",
                "HDC", "net_revenue", "Doanh thu thuần tăng, nguyên nhân chủ yếu do thị trường phục hồi.",
            ),
            (
                "VIC lợi nhuận sau thuế hợp nhất quý 1/2026 công ty giải trình nguyên nhân gì?",
                "VIC", "net_income_after_tax", "Lợi nhuận sau thuế giảm, nguyên nhân chủ yếu do chi phí tăng.",
            ),
        )
        for text, ticker, metric, quote in cases:
            with self.subTest(ticker=ticker):
                obligations = self._normalized(text, ticker)
                requirement = obligations[0].requirements
                self.assertEqual(requirement.qualitative_concept, EXPLANATION_CONCEPT_ID)
                self.assertEqual(requirement.metric_keys, ())
                self.assertEqual(requirement.facets[0].facet_id, "issuer_performance_metric")
                answer = self._answer(ticker, metric, quote)
                validated = validate_answer_obligations(
                    self._request(text, ticker), answer, obligations=obligations,
                )
                self.assertEqual(validated.state, "full")
                final = reconcile_answer_obligations(validated, obligations)
                self.assertEqual(final.state, "full")

    def test_shared_cause_sentence_is_checked_by_the_adapter_linkage_rule(self):
        text = "HDC doanh thu thuần hợp nhất quý 1/2026 công ty giải trình nguyên nhân gì?"
        quote = "Doanh thu thuần và lợi nhuận sau thuế tăng, nguyên nhân chủ yếu do thị trường phục hồi."
        obligations = self._normalized(text, "HDC")
        validated = validate_answer_obligations(
            self._request(text, "HDC"),
            self._answer("HDC", "net_revenue", quote),
            obligations=obligations,
        )
        self.assertEqual(validated.state, "full")

    def test_real_hdc_adapter_claim_survives_normalization_and_validation(self):
        # This crosses the actual adapter contract so the validator cannot
        # accidentally accept only the synthetic claim shape used by the
        # boundary tests.
        from ai_chat.application.qualitative_documents import ExtractiveDocumentAdapter
        from ai_chat.tests_upgrade_explanation import AUTH, HDC_CONTENT, _Repo, _chunk

        text = "HDC doanh thu thuần hợp nhất quý 1/2026 công ty giải trình nguyên nhân gì?"
        chunk = _chunk(ticker="HDC", content=HDC_CONTENT, chunk_id="hdc-semantic-integration", page=48)
        source_answer = ExtractiveDocumentAdapter(
            _Repo(chunk), corpus_id="upgrade-corpus",
        ).answer(
            text,
            ticker="HDC",
            auth=AUTH,
            concept_id=EXPLANATION_CONCEPT_ID,
        )
        obligations = self._normalized(text, "HDC")
        validated = validate_answer_obligations(
            self._request(text, "HDC"), source_answer, obligations=obligations,
        )
        self.assertEqual(validated.state, "full")
        self.assertEqual(validated.claims[0]["claim_type"], EXPLANATION_CLAIM_TYPE)

    def test_wrong_bound_source_metric_cannot_be_masked_by_a_correct_claim(self):
        text = "HDC doanh thu thuần hợp nhất quý 1/2026 công ty giải trình nguyên nhân gì?"
        obligations = self._normalized(text, "HDC")
        answer = self._answer(
            "HDC", "net_revenue",
            "Doanh thu thuần tăng, nguyên nhân chủ yếu do thị trường phục hồi.",
            source_metric="net_income_after_tax",
        )
        validated = validate_answer_obligations(
            self._request(text, "HDC"), answer, obligations=obligations,
        )
        self.assertEqual(validated.state, "insufficient")
        self.assertEqual(validated.claims, ())
        self.assertIn("explanation_metric_mismatch", str(validated.routing_metadata))

    def test_wrong_source_issuer_cannot_be_masked_by_request_ticker_on_claim(self):
        text = "HDC doanh thu thuần hợp nhất quý 1/2026 công ty giải trình nguyên nhân gì?"
        obligations = self._normalized(text, "HDC")
        answer = self._answer(
            "HDC", "net_revenue",
            "Doanh thu thuần tăng, nguyên nhân chủ yếu do thị trường phục hồi.",
            source_ticker="VIC",
        )
        validated = validate_answer_obligations(
            self._request(text, "HDC"), answer, obligations=obligations,
        )
        self.assertEqual(validated.state, "insufficient")
        self.assertEqual(validated.claims, ())
        self.assertIn("explanation_issuer_mismatch", str(validated.routing_metadata))

    def test_standalone_validation_uses_request_issuer_for_explanation(self):
        text = "HDC doanh thu thuần hợp nhất quý 1/2026 công ty giải trình nguyên nhân gì?"
        answer = self._answer(
            "HDC", "net_revenue",
            "Doanh thu thuần tăng, nguyên nhân chủ yếu do thị trường phục hồi.",
            source_ticker="VIC",
        )
        validated = validate_answer_obligations(self._request(text, "HDC"), answer)
        self.assertEqual(validated.state, "insufficient")
        self.assertFalse(validated.claims)
        self.assertIn("explanation_issuer_mismatch", str(validated.routing_metadata))

    def test_hpg_profit_only_source_cannot_answer_revenue_explanation(self):
        text = "HPG doanh thu thuần hợp nhất quý 1/2026 công ty giải trình nguyên nhân gì?"
        obligations = self._normalized(text, "HPG")
        answer = self._answer(
            "HPG", "net_revenue",
            "Lợi nhuận sau thuế tăng do giá vốn giảm.",
            source_metric="net_income_after_tax",
        )
        validated = validate_answer_obligations(
            self._request(text, "HPG"), answer, obligations=obligations,
        )
        self.assertEqual(validated.state, "insufficient")
        self.assertEqual(validated.claims, ())

    def test_two_requested_issuers_remain_partial_when_one_explanation_is_missing(self):
        text = "HDC và VIC doanh thu thuần hợp nhất quý 1/2026 công ty giải trình nguyên nhân gì?"
        obligations = self._normalized(text, "HDC", "VIC")
        answer = self._answer(
            "HDC", "net_revenue",
            "Doanh thu thuần tăng, nguyên nhân chủ yếu do thị trường phục hồi.",
        )
        validated = validate_answer_obligations(
            self._request(text, "HDC", "VIC"), answer, obligations=obligations,
        )
        self.assertEqual(validated.state, "partial")
        self.assertIn("missing_entities", str(validated.routing_metadata))

    def test_adjusted_request_rejects_reported_basis_and_missing_dgw_stays_unanswered(self):
        text = "VIC doanh thu thuần hợp nhất quý 1/2026 giải trình theo số liệu điều chỉnh lại thế nào?"
        obligations = self._normalized(text, "VIC")
        self.assertIn("issuer_performance_basis", {
            facet.facet_id for facet in obligations[0].requirements.facets
        })
        answer = self._answer(
            "VIC", "net_revenue",
            "Doanh thu thuần tăng, nguyên nhân chủ yếu do thị trường phục hồi.",
            source_basis="reported",
        )
        validated = validate_answer_obligations(
            self._request(text, "VIC"), answer, obligations=obligations,
        )
        self.assertEqual(validated.state, "insufficient")

        missing_text = "DGW doanh thu thuần hợp nhất quý 1/2026 công ty giải trình nguyên nhân gì?"
        missing = validate_answer_obligations(
            self._request(missing_text, "DGW"),
            Answer("insufficient", "", "document_explanation"),
            obligations=self._normalized(missing_text, "DGW"),
        )
        self.assertNotEqual(missing.state, "full")


class PeriodComparisonAuthorityTests(SimpleTestCase):
    """Keep period comparisons distinct from their source amount evidence."""

    def _request(self, text: str) -> TurnRequest:
        return TurnRequest(text, f"period-comparison:{abs(hash(text))}", ticker="DGW")

    def _obligation(self, text: str, operation: str = "lookup") -> Obligation:
        return Obligation(
            "growth", "structured_fact", ("DGW",), concept_id="net_revenue",
            operation=operation, period="2025", query_text=text,
        )

    def _receipt(self, evidence_id: str, claim_id: str, period: str) -> EvidenceReceipt:
        return EvidenceReceipt(
            evidence_id, "structured_financial", f"fixture://{evidence_id}", claim_id,
            {
                "ticker": "DGW", "metric": "net_revenue", "period_end": period,
                "period": period, "period_kind": "annual", "scope": "consolidated",
                "unit": "VND",
            },
        )

    def _claim(self, claim_id: str, obligation_id: str, period: str) -> dict:
        return {
            "claim_id": claim_id, "obligation_id": obligation_id,
            "metric": "net_revenue", "label": "Doanh thu thuần", "ticker": "DGW",
            "value": "26631545770247", "unit": "VND", "period": period,
            "period_kind": "annual", "scope": "consolidated",
            "claim_type": "direct", "verification_status": "verified",
            "evidence_ids": [f"e-{claim_id}"],
        }

    def test_single_period_comparison_is_reference_with_specific_missing_period(self):
        text = "Doanh thu thuần DGW năm 2025 thay đổi thế nào so với năm 2024?"
        normalized = normalize_obligations(
            self._request(text), (self._obligation(text),),
        )
        self.assertEqual(normalized[0].operation, "lookup")
        self.assertEqual(normalized[0].requirements.operation, "period_comparison")
        answer = Answer(
            "partial", "Doanh thu thuần DGW năm 2025: 26.631,5 tỷ VND.",
            "financial_fact",
            claims=(self._claim("comparison-2025", "growth", "2025-12-31"),),
            evidence=(self._receipt("e-comparison-2025", "comparison-2025", "2025-12-31"),),
        )
        validated = validate_answer_obligations(
            self._request(text), answer, obligations=normalized,
        )
        final = compose_answer(
            reconcile_answer_obligations(validated, normalized), normalized,
        )
        authority = final.routing_metadata["answer_authority"]
        comparison = next(item for item in authority["obligations"] if item["obligation_id"] == "growth")
        self.assertEqual(final.state, "insufficient")
        self.assertEqual(comparison["operation"], "period_comparison")
        self.assertEqual(comparison["direct_claim_indices"], [])
        self.assertEqual(comparison["reference_claim_indices"], [0])
        self.assertIn("comparison_period_unresolved", comparison["reasons"])
        self.assertIn("comparison_period_unresolved", authority["residual_reasons"])
        self.assertIn("đủ hai kỳ báo cáo", final.text)

    def test_explicit_amount_plus_period_comparison_keeps_amount_direct(self):
        text = "Doanh thu thuần DGW năm 2025 là bao nhiêu và thay đổi thế nào so với năm 2024?"
        normalized = normalize_obligations(
            self._request(text), (self._obligation(text),),
        )
        comparison = next(item for item in normalized if item.obligation_id == "growth")
        amount = next(item for item in normalized if item.obligation_id == "growth:amount")
        self.assertEqual(comparison.requirements.operation, "period_comparison")
        self.assertEqual(amount.requirements.operation, "lookup")
        self.assertEqual(amount.requirements.requested_periods, (date(2025, 12, 31),))
        self.assertEqual(normalized, normalize_obligations(self._request(text), normalized))
        answer = Answer(
            "partial", "Doanh thu thuần DGW năm 2025: 26.631,5 tỷ VND.",
            "financial_fact",
            claims=(
                self._claim("comparison-2025", "growth", "2025-12-31"),
                self._claim("amount-2025", "growth:amount", "2025-12-31"),
            ),
            evidence=(
                self._receipt("e-comparison-2025", "comparison-2025", "2025-12-31"),
                self._receipt("e-amount-2025", "amount-2025", "2025-12-31"),
            ),
        )
        final = reconcile_answer_obligations(
            validate_answer_obligations(self._request(text), answer, obligations=normalized),
            normalized,
        )
        authority = final.routing_metadata["answer_authority"]
        by_id = {item["obligation_id"]: item for item in authority["obligations"]}
        self.assertEqual(final.state, "partial")
        self.assertEqual(by_id["growth"]["operation"], "period_comparison")
        self.assertEqual(by_id["growth"]["direct_claim_indices"], [])
        self.assertEqual(by_id["growth"]["reference_claim_indices"], [0])
        self.assertIn("growth:amount", authority["direct_obligation_ids"])
        self.assertIn(0, authority["reference_claim_indices"])
        self.assertNotIn("growth", authority["direct_obligation_ids"])

    def test_two_period_comparison_remains_direct_and_standalone_amount_stays_lookup(self):
        comparison_text = "Doanh thu thuần DGW năm 2025 thay đổi thế nào so với năm 2024?"
        normalized = normalize_obligations(
            self._request(comparison_text), (self._obligation(comparison_text),),
        )
        answer = Answer(
            "full", "Doanh thu thuần thay đổi qua hai năm.", "financial_fact",
            claims=(
                self._claim("comparison-2025", "growth", "2025-12-31"),
                self._claim("comparison-2024", "growth", "2024-12-31"),
            ),
            evidence=(
                self._receipt("e-comparison-2025", "comparison-2025", "2025-12-31"),
                self._receipt("e-comparison-2024", "comparison-2024", "2024-12-31"),
            ),
        )
        final = reconcile_answer_obligations(
            validate_answer_obligations(self._request(comparison_text), answer, obligations=normalized),
            normalized,
        )
        authority = final.routing_metadata["answer_authority"]
        self.assertEqual(final.state, "full")
        self.assertEqual(authority["direct_obligation_ids"], ["growth"])
        self.assertEqual(authority["reference_claim_indices"], [])
        self.assertEqual(authority["obligations"][0]["operation"], "period_comparison")

        amount_text = "Doanh thu thuần DGW năm 2025 là bao nhiêu?"
        amount_items = normalize_obligations(
            self._request(amount_text), (self._obligation(amount_text),),
        )
        self.assertEqual(len(amount_items), 1)
        self.assertEqual(amount_items[0].requirements.operation, "lookup")
