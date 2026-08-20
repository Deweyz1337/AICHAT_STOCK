from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase

from clawdata.factor_ic.tests.test_compute_factor_ic_write_mode import (
    _FakeConnection,
    _FakeCursor,
    _decay_record,
    _ic_daily_record,
    _ic_summary_record,
    _stock_rank_record,
)
from clawdata.management.commands.compute_factor_ic import Command


class FactorStockSignalWriteTests(SimpleTestCase):
    def test_write_to_db_creates_and_replaces_signal_rows_for_recomputed_dates(self):
        cursor = _FakeCursor()
        command = Command()
        signal_records = [
            {
                "trading_date": date(2026, 6, 29),
                "symbol": "AAA",
                "factor": "CF150",
                "z_score": 1.25,
                "raw_value": None,
                "family": "custom_cf",
            },
            {
                "trading_date": date(2026, 6, 28),
                "symbol": "AAA",
                "factor": "CF150",
                "z_score": 1.0,
                "raw_value": None,
                "family": "custom_cf",
            },
        ]

        with patch("clawdata.management.commands.compute_factor_ic.connection", _FakeConnection(cursor)):
            command._write_to_db(
                [_ic_daily_record(date(2026, 6, 29), horizon=0)],
                [_ic_summary_record(horizon=0)],
                [_decay_record(lag=0)],
                [_stock_rank_record(date(2026, 6, 29))],
                signal_records,
                mode="daily",
            )

        executed_sql = "\n".join(sql for sql, _ in cursor.executed)
        self.assertIn("CREATE TABLE IF NOT EXISTS tradingweb_ref.factor_stock_signal", executed_sql)
        self.assertIn("DELETE FROM tradingweb_ref.factor_stock_signal", executed_sql)

        inserts = [
            (sql, values)
            for sql, values in cursor.executemany_calls
            if "INSERT INTO tradingweb_ref.factor_stock_signal" in sql
        ]
        self.assertEqual(len(inserts), 1)
        self.assertEqual(
            inserts[0][1],
            [
                (date(2026, 6, 29), "AAA", "CF150", 1.25, None, "custom_cf"),
                (date(2026, 6, 28), "AAA", "CF150", 1.0, None, "custom_cf"),
            ],
        )
