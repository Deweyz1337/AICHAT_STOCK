from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase

from clawdata.management.commands.compute_factor_ic import Command


class _FakeCursor:
    def __init__(self):
        self.executed: list[tuple[str, object | None]] = []
        self.executemany_calls: list[tuple[str, list[tuple]]] = []

    def execute(self, sql, params=None):
        self.executed.append((str(sql), params))

    def executemany(self, sql, values):
        self.executemany_calls.append((str(sql), list(values)))


class _FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        cursor = self._cursor

        class _CursorContext:
            def __enter__(self_inner):
                return cursor

            def __exit__(self_inner, exc_type, exc, tb):
                return False

        return _CursorContext()


class ComputeFactorICWriteModeTests(SimpleTestCase):
    def test_backfill_mode_uses_full_refresh_truncates(self):
        cursor = _FakeCursor()
        command = Command()

        with patch("clawdata.management.commands.compute_factor_ic.connection", _FakeConnection(cursor)):
            command._write_to_db(
                [_ic_daily_record(date(2026, 6, 27))],
                [_ic_summary_record()],
                [_decay_record()],
                [_stock_rank_record(date(2026, 6, 29))],
                mode="backfill",
            )

        executed_sql = "\n".join(sql for sql, _ in cursor.executed)
        self.assertIn("TRUNCATE tradingweb_ref.factor_ic_daily", executed_sql)
        self.assertIn("TRUNCATE tradingweb_ref.factor_ic_summary", executed_sql)
        self.assertIn("TRUNCATE tradingweb_ref.factor_ic_decay_curve", executed_sql)

    def test_daily_mode_replaces_only_recomputed_daily_date_range(self):
        cursor = _FakeCursor()
        command = Command()

        with patch("clawdata.management.commands.compute_factor_ic.connection", _FakeConnection(cursor)):
            command._write_to_db(
                [
                    _ic_daily_record(date(2026, 6, 27)),
                    _ic_daily_record(date(2026, 6, 29)),
                ],
                [_ic_summary_record()],
                [_decay_record()],
                [_stock_rank_record(date(2026, 6, 29))],
                mode="daily",
            )

        truncate_sql = "\n".join(
            sql for sql, _ in cursor.executed if "TRUNCATE tradingweb_ref.factor_ic_daily" in sql
        )
        self.assertEqual(truncate_sql, "")
        bounded_deletes = [
            params
            for sql, params in cursor.executed
            if "DELETE FROM tradingweb_ref.factor_ic_daily" in sql
            and "trading_date BETWEEN" in sql
        ]
        self.assertEqual(
            bounded_deletes,
            [[date(2026, 6, 27), date(2026, 6, 29), ["Alpha001"], [1]]],
        )

    def test_daily_mode_replaces_summary_and_decay_by_recomputed_horizons(self):
        cursor = _FakeCursor()
        command = Command()

        with patch("clawdata.management.commands.compute_factor_ic.connection", _FakeConnection(cursor)):
            command._write_to_db(
                [_ic_daily_record(date(2026, 6, 29), horizon=0)],
                [_ic_summary_record(horizon=0)],
                [_decay_record(lag=0)],
                [],
                mode="daily",
            )

        executed = [(sql, params) for sql, params in cursor.executed]
        self.assertIn(
            ("DELETE FROM tradingweb_ref.factor_ic_summary WHERE factor = %s AND horizon = %s", ["Alpha001", 0]),
            _normalized_sql_calls(executed),
        )
        self.assertIn(
            ("DELETE FROM tradingweb_ref.factor_ic_decay_curve WHERE factor = %s AND lag = %s", ["Alpha001", 0]),
            _normalized_sql_calls(executed),
        )


def _normalized_sql_calls(calls):
    return [(" ".join(sql.split()), params) for sql, params in calls]


def _ic_daily_record(trading_date: date, horizon: int = 1):
    return {
        "factor": "Alpha001",
        "horizon": horizon,
        "trading_date": trading_date,
        "ic": 0.1,
        "rank_ic": 0.2,
        "n_symbols": 50,
    }


def _ic_summary_record(horizon: int = 1):
    return {
        "factor": "Alpha001",
        "horizon": horizon,
        "ic_mean": 0.1,
        "rank_ic_mean": 0.1,
        "ic_std_adj": 0.05,
        "ic_ir": 2.0,
        "t_stat": 1.5,
        "p_ic_gt_002": 0.6,
        "p_ic_lt_002": 0.2,
        "rolling_ic_60d": 0.1,
        "baseline_ic": 0.0,
        "baseline_ic_ir": 0.0,
        "drop_pct": 0.0,
        "status": "STABLE",
        "family": "test",
    }


def _decay_record(lag: int = 1):
    return {"factor": "Alpha001", "lag": lag, "rank_ic_mean": 0.1}


def _stock_rank_record(trading_date: date):
    return {
        "trading_date": trading_date,
        "symbol": "AAA",
        "ic_score": 1.0,
        "rank": 1,
        "quintile": 1,
        "top_factors": "Alpha001",
        "eval_horizon": 20,
    }
