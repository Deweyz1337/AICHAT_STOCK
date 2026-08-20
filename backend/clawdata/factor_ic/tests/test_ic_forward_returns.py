from __future__ import annotations

import math

import pandas as pd
from django.test import SimpleTestCase

from clawdata.factor_ic.ic import LAGS, forward_returns


class ForwardReturnsNextOpenProxyTests(SimpleTestCase):
    def test_lags_include_p0_and_exclude_p120(self):
        self.assertEqual(LAGS, [0, 1, 2, 3, 5, 10, 20, 60])

    def test_p0_is_intraday_close_over_open(self):
        dates = pd.date_range("2026-01-01", periods=3)
        open_panel = pd.DataFrame({"AAA": [100.0, 110.0, 120.0]}, index=dates)
        close_proxy = pd.DataFrame({"AAA": [105.0, 121.0, 132.0]}, index=dates)

        result = forward_returns(open_panel, close_proxy)

        self.assertAlmostEqual(result[0].loc[dates[0], "AAA"], 0.05)

    def test_p1_and_p2_use_future_proxy_close_over_current_proxy_close(self):
        dates = pd.date_range("2026-01-01", periods=4)
        open_panel = pd.DataFrame({"AAA": [100.0, 110.0, 120.0, 130.0]}, index=dates)
        close_proxy = pd.DataFrame({"AAA": [105.0, 115.5, 138.6, 152.46]}, index=dates)

        result = forward_returns(open_panel, close_proxy)

        self.assertAlmostEqual(result[1].loc[dates[0], "AAA"], 0.10)
        self.assertAlmostEqual(result[2].loc[dates[0], "AAA"], 0.32)
        self.assertTrue(math.isnan(result[1].loc[dates[-1], "AAA"]))

    def test_missing_prices_remain_nan(self):
        dates = pd.date_range("2026-01-01", periods=3)
        open_panel = pd.DataFrame({"AAA": [100.0, 110.0, 120.0]}, index=dates)
        close_proxy = pd.DataFrame({"AAA": [105.0, None, 132.0]}, index=dates)

        result = forward_returns(open_panel, close_proxy)

        self.assertTrue(math.isnan(result[1].loc[dates[0], "AAA"]))
        self.assertTrue(math.isnan(result[1].loc[dates[-1], "AAA"]))
