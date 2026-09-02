from __future__ import annotations

from unittest.mock import patch

from django.test import SimpleTestCase

from clawdata.factor_ic_queries import fetch_factor_ranking


class _Cursor:
    def __init__(self, results):
        self.results = list(results)
        self.description = []
        self.executed = []
        self.current_rows = []

    def execute(self, sql, params=None):
        self.executed.append((str(sql), params))
        if str(sql).strip().upper().startswith("SET "):
            return
        if self.results:
            self.description, self.current_rows = self.results.pop(0)
        else:
            self.description, self.current_rows = [], []

    def fetchall(self):
        return self.current_rows


class _Connection:
    def __init__(self, cursor):
        self.cursor_obj = cursor

    def cursor(self):
        cursor = self.cursor_obj

        class _Ctx:
            def __enter__(self_inner):
                return cursor

            def __exit__(self_inner, exc_type, exc, tb):
                return False

        return _Ctx()


def _desc(*names):
    return [(name,) for name in names]


class FactorRankingQueryModeTests(SimpleTestCase):
    def test_single_mode_requires_factor(self):
        with self.assertRaises(ValueError):
            fetch_factor_ranking(mode="single", horizon=20, factor=None)

    def test_custom_mode_requires_combo(self):
        with self.assertRaises(ValueError):
            fetch_factor_ranking(mode="custom", horizon=20, combo=[])

    def test_composite_mode_uses_signal_table_for_requested_horizon(self):
        cursor = _Cursor(
            [
                (
                    _desc("trading_date", "symbol", "factor", "z_score", "family"),
                    [("2026-06-29", "AAA", "CF150", 1.2, "custom_cf")],
                ),
                (
                    _desc("factor", "rank_ic_mean", "ic_ir", "status", "family"),
                    [("CF150", 0.08, 1.0, "STABLE", "custom_cf")],
                ),
                (_desc("trading_date"), [("2026-06-29",)]),
            ]
        )

        with patch(
            "clawdata.factor_ic_queries.structured_connection",
            return_value=_Connection(cursor),
        ):
            result = fetch_factor_ranking(mode="composite", horizon=20)

        self.assertEqual(result["mode"], "composite")
        self.assertEqual(result["rows"][0]["symbol"], "AAA")
        self.assertIn("FROM tradingweb_ref.factor_stock_signal", cursor.executed[1][0])
