from __future__ import annotations

import sys
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from build_r2_sealed60y_decisions import (  # noqa: E402
    GOLDEN_EXPECTATION_CORRECTIONS,
    PRODUCT_DEFECTS,
    SOURCE_OR_METADATA_DEFECTS,
    validate_decision_partition,
)


class Sealed60YDecisionContractTests(SimpleTestCase):
    def test_exceptional_decisions_are_disjoint_and_in_range(self):
        validate_decision_partition()
        self.assertEqual(PRODUCT_DEFECTS, {2, 3, 23, 35})
        self.assertEqual(SOURCE_OR_METADATA_DEFECTS, {4, 10, 37, 40})
        self.assertEqual(GOLDEN_EXPECTATION_CORRECTIONS, {59, 60})
