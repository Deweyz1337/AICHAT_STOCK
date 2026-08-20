from decimal import Decimal

from django.test import SimpleTestCase

from ai_knowledge.domain.financial_vocabulary import (
    canonical_financial_concept,
    fold_financial_text,
    unit_multiplier,
)


class FinancialVocabularyTests(SimpleTestCase):
    def test_ngan_and_nghin_vnd_have_the_same_multiplier(self):
        self.assertEqual(unit_multiplier("Ngàn VND"), Decimal("1000"))
        self.assertEqual(unit_multiplier("Nghìn VND"), Decimal("1000"))

    def test_vas_aliases_map_to_stable_domain_concepts(self):
        self.assertEqual(
            canonical_financial_concept("Tổng cộng"),
            "total",
        )
        self.assertEqual(
            canonical_financial_concept("Giá trị hao mòn lũy kế"),
            "accumulated_depreciation",
        )

    def test_financial_fold_handles_vietnamese_d_stably(self):
        self.assertEqual(
            fold_financial_text("Đơn vị: Ngàn đồng"),
            "don vi ngan dong",
        )
