from __future__ import annotations

import pandas as pd
from django.test import SimpleTestCase

from clawdata.factor_ic.ranking import custom_combo_rank, single_factor_rank


class SingleFactorRankTests(SimpleTestCase):
    def test_positive_ic_ranks_high_zscore_first(self):
        signals = pd.DataFrame(
            {
                "symbol": ["AAA", "BBB", "CCC"],
                "z_score": [1.2, -0.4, 0.6],
            }
        )

        result = single_factor_rank(
            signals=signals,
            factor="CF150",
            rank_ic_mean=0.08,
            ic_ir=0.9,
            status="STABLE",
        )

        self.assertEqual(result.iloc[0]["symbol"], "AAA")
        self.assertEqual(result.iloc[0]["rank"], 1)
        self.assertAlmostEqual(result.iloc[0]["score"], 1.2)

    def test_negative_ic_reverses_direction(self):
        signals = pd.DataFrame(
            {
                "symbol": ["AAA", "BBB", "CCC"],
                "z_score": [1.2, -0.4, 0.6],
            }
        )

        result = single_factor_rank(
            signals=signals,
            factor="GTJA129",
            rank_ic_mean=-0.05,
            ic_ir=-0.7,
            status="STABLE",
        )

        self.assertEqual(result.iloc[0]["symbol"], "BBB")
        self.assertEqual(result.iloc[0]["rank"], 1)
        self.assertAlmostEqual(result.iloc[0]["score"], 0.4)


class CustomComboRankTests(SimpleTestCase):
    def test_custom_combo_applies_user_weights_direction_and_quality(self):
        signals = pd.DataFrame(
            [
                {"symbol": "AAA", "factor": "CF150", "z_score": 1.0},
                {"symbol": "BBB", "factor": "CF150", "z_score": 0.2},
                {"symbol": "AAA", "factor": "GTJA129", "z_score": 0.5},
                {"symbol": "BBB", "factor": "GTJA129", "z_score": -1.0},
            ]
        )
        factor_quality = {
            "CF150": {"rank_ic_mean": 0.08, "ic_ir": 1.0, "status": "STABLE"},
            "GTJA129": {"rank_ic_mean": -0.04, "ic_ir": -0.5, "status": "STABLE"},
        }
        combo = [
            {"factor": "CF150", "weight": 0.3},
            {"factor": "GTJA129", "weight": 0.7},
        ]

        result, meta = custom_combo_rank(signals, factor_quality, combo)

        self.assertEqual(meta["excluded_factors"], [])
        self.assertEqual(result.iloc[0]["symbol"], "BBB")
        self.assertEqual(result.iloc[0]["rank"], 1)

    def test_custom_combo_reports_missing_factor(self):
        signals = pd.DataFrame(
            [{"symbol": "AAA", "factor": "CF150", "z_score": 1.0}]
        )
        factor_quality = {
            "CF150": {"rank_ic_mean": 0.08, "ic_ir": 1.0, "status": "STABLE"},
        }
        combo = [
            {"factor": "CF150", "weight": 1.0},
            {"factor": "MISSING", "weight": 1.0},
        ]

        result, meta = custom_combo_rank(signals, factor_quality, combo)

        self.assertEqual(meta["excluded_factors"], ["MISSING"])
        self.assertEqual(len(result), 1)
