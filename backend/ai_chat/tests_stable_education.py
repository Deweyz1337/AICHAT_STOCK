"""Regression contract for the deterministic curated-education capability.

These tests deliberately exercise the public resolver and the R1 executor,
instead of implementation details such as a chain of keyword ``if`` clauses.
"""

from copy import deepcopy

from django.test import SimpleTestCase

from ai_chat.application.education import (
    CURATED_EDUCATION_REGISTRY,
    EducationRegistry,
    EducationResolver,
    resolve_education,
)
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest


AUTH = AuthorizationContext(tenant_key="public", principal_id="education-test")


class RecordingFinancialRepository:
    """Small deterministic source; it must be the only dependency used here."""

    def __init__(self):
        self.fetch_calls = []

    def resolve_metric_keys(self, text):
        folded = text.casefold()
        if "roe" in folded:
            return (["roe"], [])
        return ([], [])

    def fetch_facts(self, ticker, metric_keys, as_of):
        self.fetch_calls.append((ticker, tuple(metric_keys), as_of))
        return {
            "facts": [{
                "metric": "roe", "label": "ROE", "value": "18.5", "unit": "%",
                "year": 2025, "period": "Q4", "source": "test.structured",
            }],
            "missing_metrics": [],
            "period_resolution": {"fallback_applied": False},
        }


class RecordingDocumentRepository:
    def __init__(self):
        self.calls = []

    def answer(self, text, *, ticker, auth):
        self.calls.append((text, ticker, auth))
        return None


class RecordingValuationRepository:
    def __init__(self):
        self.calls = []

    def fetch_snapshot(self, ticker, as_of):
        self.calls.append((ticker, as_of))
        return {
            "ok": True,
            "trading_date": "2026-08-20",
            "values": {"market_cap": "123000000", "pe_ttm": "12.3"},
            "source": "test.valuation",
        }


class CuratedEducationRegistryContractTests(SimpleTestCase):
    REQUIRED_TOPICS = {
        "pe_ratio", "pb_ratio", "eps", "roe", "roa", "operating_cash_flow",
        "free_cash_flow", "profit_margin", "debt_ratio", "current_ratio",
        "dividend_yield", "market_cap", "ev_ebitda",
    }

    def test_registry_is_versioned_and_covers_required_finance_concepts(self):
        self.assertIsInstance(CURATED_EDUCATION_REGISTRY, dict)
        self.assertIn("schema_version", CURATED_EDUCATION_REGISTRY)
        self.assertTrue(CURATED_EDUCATION_REGISTRY["schema_version"])
        topics = CURATED_EDUCATION_REGISTRY["topics"]
        self.assertTrue(self.REQUIRED_TOPICS.issubset(topics))

        for topic_id in self.REQUIRED_TOPICS:
            topic = topics[topic_id]
            self.assertEqual(topic["topic_id"], topic_id)
            self.assertTrue(topic["aliases"])
            for locale in ("vi", "en", "zh-CN", "zh-TW"):
                self.assertTrue(topic["aliases"].get(locale), f"{topic_id} lacks {locale} aliases")
                for field in ("definition", "formula", "interpretation", "caveats"):
                    self.assertTrue(topic[field].get(locale), f"{topic_id}.{field} lacks {locale} copy")

    def test_aliases_resolve_across_vietnamese_english_and_chinese(self):
        cases = (
            ("P/E là gì?", "pe_ratio"),
            ("What is price to book ratio?", "pb_ratio"),
            ("EPS 是什么？", "eps"),
            ("ROE phản ánh điều gì?", "roe"),
            ("总资产回报率是什么？", "roa"),
            ("operating cash flow là gì?", "operating_cash_flow"),
            ("自由现金流是什么？", "free_cash_flow"),
            ("net profit margin là gì?", "profit_margin"),
            ("debt to equity ratio là gì?", "debt_ratio"),
            ("流动比率是什么？", "current_ratio"),
            ("dividend yield là gì?", "dividend_yield"),
            ("vốn hóa thị trường là gì?", "market_cap"),
            ("EV/EBITDA 是什么？", "ev_ebitda"),
        )
        for text, expected_topic in cases:
            with self.subTest(text=text):
                result = resolve_education(text, locale="vi")
                self.assertEqual(result.topic_ids, (expected_topic,))

    def test_resolver_supports_requested_sections_and_comparison(self):
        formula = resolve_education("P/E tính như thế nào?", locale="vi")
        caveat = resolve_education("P/E thấp có luôn tốt không?", locale="vi")
        comparison = resolve_education("P/E khác P/B như thế nào?", locale="en")
        self.assertIn("formula", formula.sections)
        self.assertIn("caveats", caveat.sections)
        self.assertEqual(set(comparison.topic_ids), {"pe_ratio", "pb_ratio"})
        self.assertTrue(comparison.comparison)

    def test_ticker_tokens_only_include_compact_acronym_aliases(self):
        registry = EducationRegistry(CURATED_EDUCATION_REGISTRY)
        self.assertEqual(registry.ticker_tokens(("market_cap",)), frozenset())
        self.assertNotIn("CAP", registry.ticker_tokens(("market_cap",)))
        self.assertNotIn("PRICE", registry.ticker_tokens(("pe_ratio",)))
        self.assertEqual(registry.ticker_tokens(("free_cash_flow",)), frozenset({"FCF"}))
        self.assertIn("EV", registry.ticker_tokens(("ev_ebitda",)))

    def test_unknown_concept_is_not_promoted_to_full_placeholder(self):
        result = resolve_education("Beneish M-score là gì?", locale="vi")
        self.assertFalse(result.topic_ids)
        self.assertNotEqual(result.state, "full")
        self.assertIn(result.degradation, {"unsupported_concept", "clarify"})

    def test_malformed_or_duplicate_registry_entries_fail_closed(self):
        malformed = {"schema_version": "v1", "topics": {"bad": {"topic_id": "bad"}}}
        duplicate_alias = deepcopy(CURATED_EDUCATION_REGISTRY)
        duplicate_alias["topics"]["pb_ratio"]["aliases"]["vi"] = ["p/e"]
        with self.assertRaises(ValueError):
            EducationRegistry(malformed)
        with self.assertRaises(ValueError):
            EducationRegistry(duplicate_alias)


class StableEducationExecutorContractTests(SimpleTestCase):
    def setUp(self):
        self.repository = RecordingFinancialRepository()
        self.executor = DeterministicExecutor(self.repository)

    def ask(self, text, **kwargs):
        return self.executor.execute(TurnRequest(text=text, idempotency_key=text, **kwargs), AUTH)

    def test_semantic_answer_contains_definition_formula_interpretation_and_caveat(self):
        answer = self.ask("P/E là gì và P/E thấp có luôn tốt không?")
        self.assertEqual(answer.state, "full")
        self.assertEqual(answer.capability_id, "stable_education")
        folded = answer.text.casefold()
        for phrase in ("p/e", "giá cổ phiếu", "eps", "không", "so sánh"):
            self.assertIn(phrase, folded)
        self.assertEqual(len(answer.evidence), 1)
        self.assertEqual(answer.evidence[0].source_type, "curated_education")
        self.assertIn("pe_ratio", answer.evidence[0].claim_scope)
        self.assertEqual(answer.evidence[0].source_ref, CURATED_EDUCATION_REGISTRY["authority"])
        self.assertEqual(answer.evidence[0].metadata["schema_version"], CURATED_EDUCATION_REGISTRY["schema_version"])
        self.assertEqual(self.repository.fetch_calls, [])

    def test_explicit_stable_education_uses_the_same_resolver(self):
        implicit = self.ask("ROA phản ánh điều gì?")
        explicit = self.ask("ROA phản ánh điều gì?", capability_id="stable_education")
        self.assertEqual(implicit.state, explicit.state)
        self.assertEqual(implicit.capability_id, "stable_education")
        self.assertEqual(implicit.text, explicit.text)

    def test_unknown_explicit_education_is_not_full_and_never_uses_placeholder(self):
        answer = self.ask("Beneish M-score là gì?", capability_id="stable_education")
        self.assertNotEqual(answer.state, "full")
        self.assertNotIn("Bạn có thể hỏi về P/E", answer.text)

    def test_required_fcf_and_ev_ebitda_topics_render_as_full_education(self):
        for text in ("FCF là gì?", "EV/EBITDA là gì?"):
            with self.subTest(text=text):
                answer = self.ask(text)
                self.assertEqual(answer.state, "full")
                self.assertEqual(answer.capability_id, "stable_education")
                self.assertTrue(any(item.source_type == "curated_education" for item in answer.evidence))

    def test_unknown_acronym_fails_closed(self):
        answer = self.ask("WACC là gì?")
        self.assertNotEqual(answer.state, "full")
        self.assertEqual(answer.capability_id, "stable_education")
        self.assertIn(answer.degradation, {"unsupported_concept", "clarify"})

    def test_customer_word_does_not_trigger_comparison_education_marker(self):
        answer = self.ask(
            "VCB có dư nợ khách hàng và tiền gửi khách hàng là bao nhiêu?"
        )
        self.assertNotEqual(answer.capability_id, "stable_education")

    def test_explicit_education_rejects_structured_value_obligation(self):
        answer = self.ask("ROE của FPT là bao nhiêu?", capability_id="stable_education")
        self.assertNotEqual(answer.state, "full")
        self.assertIn(answer.degradation, {"capability_mismatch", "clarify"})

    def test_explicit_education_rejects_mixed_issuer_obligation(self):
        answer = self.ask(
            "P/E là gì và ROE của FPT là bao nhiêu?",
            capability_id="stable_education",
        )
        self.assertEqual(answer.state, "out_of_scope")
        self.assertEqual(answer.degradation, "capability_mismatch")
        self.assertEqual(self.repository.fetch_calls, [])

    def test_explicit_mismatch_copy_is_localized(self):
        english = self.ask(
            "What is P/E for FPT?",
            capability_id="stable_education",
            locale="en",
        )
        chinese = self.ask(
            "FPT 的 P/E 是什么？",
            capability_id="stable_education",
            locale="zh-CN",
        )
        self.assertIn("issuer-specific", english.text)
        self.assertIn("结构化", chinese.text)

    def test_injected_registry_topic_routes_without_executor_acronym_changes(self):
        raw = deepcopy(CURATED_EDUCATION_REGISTRY)
        peg = deepcopy(raw["topics"]["pe_ratio"])
        peg["topic_id"] = "peg_ratio"
        peg["content_revision"] = "peg-r1"
        for locale in ("vi", "en", "zh-CN", "zh-TW"):
            peg["aliases"][locale] = ["peg"]
        raw["topics"]["peg_ratio"] = peg
        executor = DeterministicExecutor(
            self.repository,
            education_resolver=EducationResolver(EducationRegistry(raw)),
        )
        answer = executor.execute(TurnRequest(text="PEG là gì?", idempotency_key="injected-peg"), AUTH)
        self.assertEqual(answer.state, "full")
        self.assertEqual(answer.capability_id, "stable_education")
        self.assertTrue(any(claim.get("topic_id") == "peg_ratio" for claim in answer.claims))
        self.assertEqual(self.repository.fetch_calls, [])

    def test_mixed_education_and_structured_fact_is_deterministic_without_llm(self):
        answer = self.ask("P/E là gì và ROE của FPT là bao nhiêu?")
        self.assertEqual(answer.state, "full")
        self.assertIn("P/E", answer.text)
        structured_claim = next(claim for claim in answer.claims if claim.get("metric") == "roe")
        self.assertEqual(structured_claim["value"], "18.5")
        self.assertEqual(len(self.repository.fetch_calls), 1)
        self.assertEqual(answer.claims[0]["metric"], "roe")
        self.assertTrue(any(item.source_type == "curated_education" for item in answer.evidence))
        self.assertTrue(all(item.source_type != "llm" for item in answer.evidence))

    def test_mixed_education_composes_with_early_valuation_handler(self):
        valuation = RecordingValuationRepository()
        executor = DeterministicExecutor(self.repository, valuation_repository=valuation)
        answer = executor.execute(
            TurnRequest(
                text="P/E là gì và định giá FPT hiện tại?",
                idempotency_key="education-valuation",
            ),
            AUTH,
        )
        self.assertEqual(answer.capability_id, "valuation_snapshot")
        self.assertIn("P/E", answer.text)
        self.assertIn("12,3", answer.text)
        self.assertEqual(valuation.calls[0][0], "FPT")
        self.assertTrue(any(item.source_type == "curated_education" for item in answer.evidence))
        self.assertTrue(any(item.source_type == "structured_valuation" for item in answer.evidence))

    def test_market_cap_alias_does_not_remove_real_cap_ticker(self):
        valuation = RecordingValuationRepository()
        executor = DeterministicExecutor(self.repository, valuation_repository=valuation)
        answer = executor.execute(
            TurnRequest(
                text="What is market cap for CAP?",
                capability_id="valuation_snapshot",
                locale="en",
                idempotency_key="market-cap-ticker",
            ),
            AUTH,
        )
        self.assertEqual(answer.capability_id, "valuation_snapshot")
        self.assertEqual(valuation.calls[0][0], "CAP")
        self.assertIn("Market capitalization", answer.text)
        self.assertIn("123000000", answer.text)

    def test_mixed_localization_preserves_curated_and_structured_content(self):
        english = self.ask("What is P/E and what is FPT ROE?", locale="en")
        chinese = self.ask("P/E 是什么，FPT 的 ROE 是多少？", locale="zh-CN")
        for answer, education_token in ((english, "price"), (chinese, "市盈")):
            with self.subTest(locale=answer.text[:10]):
                self.assertEqual(answer.state, "full")
                self.assertIn(education_token, answer.text.casefold())
                self.assertTrue(any(claim.get("metric") == "roe" for claim in answer.claims))
                self.assertNotIn("pe_ratio:", answer.text.casefold())
                self.assertTrue(any(item.source_type == "curated_education" for item in answer.evidence))

    def test_document_obligation_is_not_swallowed_by_education(self):
        documents = RecordingDocumentRepository()
        executor = DeterministicExecutor(self.repository, document_repository=documents)
        answer = executor.execute(
            TurnRequest(
                text="P/E là gì, và trong thuyết minh BCTC 2025 của FPT vì sao lợi nhuận thay đổi?",
                idempotency_key="education-document",
            ),
            AUTH,
        )
        self.assertNotEqual(answer.capability_id, "stable_education")
        self.assertEqual(len(documents.calls), 1)

    def test_localization_keeps_curated_semantic_content_in_requested_language(self):
        vietnamese = self.ask("P/E là gì?", locale="vi")
        english = self.ask("What is P/E?", locale="en")
        chinese = self.ask("P/E 是什么？", locale="zh-CN")
        self.assertIn("giá", vietnamese.text.casefold())
        self.assertIn("price", english.text.casefold())
        self.assertTrue(any(token in chinese.text for token in ("市盈", "价格", "股价")))
        self.assertNotEqual(english.text, "I provide product-reviewed foundational finance explanations. You can ask about P/E, P/B, ROE, cash flow, or how to read financial statements.")
