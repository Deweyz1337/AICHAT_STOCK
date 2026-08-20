from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase

from clawdata.factor_ic.loader import load_panel


class _FakeCursor:
    def __init__(self):
        self.executed: list[tuple[str, object | None]] = []
        self._fetches = [
            [
                ("AAA", date(2026, 6, 29), 100.0, 95.0, 101.0, 99.0, 1000),
                ("BBB", date(2026, 6, 29), 200.0, 205.0, 206.0, 199.0, 2000),
            ],
            [],
            [],
        ]

    def execute(self, sql, params=None):
        self.executed.append((str(sql), params))

    def fetchall(self):
        return self._fetches.pop(0)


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


class PriceLoaderPrereferenceTests(SimpleTestCase):
    def test_close_panel_prefers_ic_prereference_close(self):
        cursor = _FakeCursor()

        with patch("clawdata.factor_ic.loader.connection", _FakeConnection(cursor)):
            panels = load_panel(["AAA", "BBB"], "2026-06-29", "2026-06-29")

        ohlcv_sql = cursor.executed[1][0]
        self.assertIn("COALESCE(ph.ic_prereference_close, ph.close_price)", ohlcv_sql)
        self.assertEqual(float(panels["close"].loc["2026-06-29", "AAA"]), 95.0)
        self.assertEqual(float(panels["close"].loc["2026-06-29", "BBB"]), 205.0)
