"""Deterministic data adapters used only by the disposable browser-E2E profile.

They intentionally implement the same ports as the CLAW adapters.  This gives
the browser a small, governed data surface without a VPS connection or SQL
schema emulation.  Production settings never enable this module.
"""

from __future__ import annotations

from typing import Any

from clawdata.financial_facts import resolve_metric_keys as resolve_financial_metric_keys


class LocalFixtureFinancialRepository:
    _values: dict[str, tuple[str, str, str]] = {
        "roe": ("ROE", "15.2", "%"),
        "roa": ("ROA", "2.1", "%"),
        "pe": ("P/E", "7.4", "x"),
        "pb": ("P/B", "1.3", "x"),
        "gross_margin": ("Biên lợi nhuận gộp", "24.5", "%"),
        "operating_revenue": ("Doanh thu hoạt động", "4500000000000", "VND"),
        "net_income_after_tax": ("Lợi nhuận sau thuế", "1200000000000", "VND"),
        "operating_cash_flow": ("Dòng tiền từ hoạt động kinh doanh", "-21438814000000", "VND"),
        "investing_cash_flow": ("Dòng tiền đầu tư", "-300000000000", "VND"),
        "financing_cash_flow": ("Dòng tiền tài chính", "100000000000", "VND"),
    }
    _ticker_overrides: dict[str, dict[str, str]] = {
        "FPT": {"roe": "18.1", "roa": "8.2", "pe": "11.0", "pb": "1.8"},
        "HPG": {"roe": "16.0", "roa": "6.1", "pe": "8.5", "pb": "1.2"},
        "VNM": {"roe": "21.4", "roa": "14.8", "pe": "16.2", "pb": "3.5", "gross_margin": "42.7"},
    }

    def resolve_metric_keys(self, text: str) -> tuple[list[str], list[str]]:
        # Fixtures and the real CLAW adapter must compile user wording through
        # the same governed alias registry.  A second hand-written alias list
        # previously made "LNST" work while rejecting the equivalent phrase
        # "lợi nhuận sau thuế" only in the local R2 evaluation profile.
        return resolve_financial_metric_keys(None, user_message=text)

    def probe_coverage(self, obligation) -> bool:
        metrics, _unknown = self.resolve_metric_keys(
            str(getattr(obligation, "query_text", "") or "")
        )
        return bool(metrics)

    def fetch_facts(self, ticker: str, metric_keys: list[str], as_of: str) -> dict[str, Any]:
        if ticker not in {"ACB", "FPT", "HPG", "VNM"}:
            return {"facts": [], "missing_metrics": metric_keys, "period_resolution": {"fallback_applied": False}}
        overrides = self._ticker_overrides.get(ticker, {})
        facts = [
            {
                "metric": metric,
                "label": self._values[metric][0],
                "value": overrides.get(metric, self._values[metric][1]),
                "unit": self._values[metric][2],
                "year": 2025,
                "period": "Q4",
                "source": "local_fixture.structured_financial",
            }
            for metric in metric_keys
            if metric in self._values
        ]
        found = {str(fact["metric"]) for fact in facts}
        return {
            "facts": facts,
            "missing_metrics": [metric for metric in metric_keys if metric not in found],
            "period_resolution": {"fallback_applied": False},
        }


class LocalFixtureMarketRepository:
    def fetch_candles(self, ticker: str, limit: int = 60) -> list[dict[str, Any]]:
        if ticker not in {"ACB", "FPT", "HPG"}:
            return []
        return [
            {"date": "2026-07-17", "close": "23.55"},
            {"date": "2026-07-16", "close": "23.75"},
        ][:max(2, limit)]


class LocalFixtureMarketSnapshotRepository:
    def fetch_daily_summary(self, as_of: str) -> dict[str, Any]:
        return {
            "ok": True, "requested_date": as_of, "trading_date": "2026-07-17",
            "used_previous_trading_session": as_of != "2026-07-17",
            "vn_index": {"close": "1320.5", "change_pct": "0.42"},
            "breadth": {"advances": 210, "declines": 105, "unchanged": 32},
            "liquidity": {"total_value": "21500000000000", "total_volume": "780000000"},
            "foreign_net": "320000000000",
            "source": "local_fixture.market_daily",
        }


class LocalFixtureMacroRepository:
    _values = {
        "yoy_real_gdp_total": ("Tăng trưởng GDP thực", 7.09, "%", "2025-01-01"),
        "cpi_yoy": ("CPI YoY", 3.63, "%", "2025-12-01"),
        "term_on": ("Lãi suất qua đêm", 4.10, "%", "2026-07-01"),
        "fx_ban_vnd_usd_vcb": ("Tỷ giá bán USD VCB", 26100, "VND/USD", "2026-07-01"),
        "credit_outstanding": ("Dư nợ tín dụng", 17000000000000000, "VND", "2025-12-01"),
        "yoy_fdi_disbursement": ("FDI giải ngân YoY", 8.1, "%", "2025-12-01"),
        "yoy_exp_total": ("Xuất khẩu YoY", 14.3, "%", "2025-12-01"),
        "yoy_imp_total": ("Nhập khẩu YoY", 16.7, "%", "2025-12-01"),
        "pmi": ("PMI", 52.4, "index", "2026-07-01"),
    }

    def fetch_snapshot(self, observation_as_of: str, knowledge_as_of: str, metric_codes: list[str]) -> dict[str, Any]:
        keys = metric_codes or ["yoy_real_gdp_total", "cpi_yoy", "pmi"]
        facts = []
        for key in keys:
            if key not in self._values:
                continue
            label, value, unit, period = self._values[key]
            facts.append({
                "metric": key, "label": label, "value": value, "unit": unit,
                "source_unit": unit, "observation_period": period, "observation_end": None,
                "frequency": "monthly", "release_date": period, "vintage_date": period,
                "revision_status": "fixture", "confidence": "high", "source_id": "local_fixture.macro",
                "source_location": "fixture",
            })
        return {
            "ok": bool(facts),
            "observation_as_of": observation_as_of,
            "knowledge_as_of": knowledge_as_of,
            "facts": facts,
            "source": "local_fixture.core_macro",
        }


class LocalFixtureFactorRepository:
    def fetch_summary(self, horizon: int | None = None, family: str | None = None) -> dict[str, Any]:
        return {"rows": [{"factor": "value", "ic_mean": 0.08, "ic_ir": 0.7, "horizon": 20}]}


class LocalFixtureScreenerRepository:
    def screen(self, filters: dict[str, Any]) -> dict[str, Any]:
        rows = [
            {"ticker": "FPT", "pe_ratio": 11.0, "pb_ratio": 1.8, "roe": 18.1, "roa": 8.2, "market_cap": 1_000_000_000},
            {"ticker": "HPG", "pe_ratio": 8.5, "pb_ratio": 1.2, "roe": 16.0, "roa": 6.1, "market_cap": 900_000_000},
        ]
        return {"results": rows, "count": len(rows), "source": "local_fixture.screener"}


class LocalFixturePerformanceRepository:
    def fetch_summary(self, ticker: str, as_of: str) -> dict[str, Any]:
        financial = LocalFixtureFinancialRepository()
        metrics = ["operating_revenue", "net_income_after_tax", "operating_cash_flow"]
        return {**financial.fetch_facts(ticker, metrics, as_of), "source": "local_fixture.structured_financial"}


class LocalFixtureValuationRepository:
    def fetch_snapshot(self, ticker: str, as_of: str) -> dict[str, Any]:
        if ticker not in {"FPT", "HPG", "VNM", "ACB"}:
            return {"ok": False}
        trading_date = "2026-07-17"
        # A point-in-time query must never receive a future fixture row.  The
        # production repository applies ``trading_date <= requested_as_of``;
        # mirror that fail-closed contract even though this fixture has only
        # one bounded snapshot.
        if str(as_of) < trading_date:
            return {
                "ok": False,
                "ticker": ticker,
                "requested_date": as_of,
                "error": "VALUATION_NOT_FOUND",
            }
        return {"ok": True, "ticker": ticker, "requested_date": as_of, "trading_date": trading_date, "values": {"symbol": ticker, "market_cap": "190000000000000", "pe_ttm": "11.2", "pb": "1.8", "sales_per_share": "21000", "book_value_per_share": "22000", "free_float_rate": "65", "foreign_pct": "18.5"}, "source": "local_fixture.valuation_snapshot"}


class LocalFixtureProfileRepository:
    _profiles = {
        "FPT": {"organ_name": "Công ty Cổ phần FPT", "com_type": "CTCP", "icb_name_path": "Công nghệ > Phần mềm", "updated_at": "2026-07-01"},
        "HPG": {"organ_name": "Công ty Cổ phần Tập đoàn Hòa Phát", "com_type": "CTCP", "icb_name_path": "Nguyên vật liệu > Thép", "updated_at": "2026-07-01"},
        "VNM": {"organ_name": "Công ty Cổ phần Sữa Việt Nam", "com_type": "CTCP", "icb_name_path": "Hàng tiêu dùng > Thực phẩm", "updated_at": "2026-07-01"},
    }

    def fetch_profile(self, ticker: str) -> dict[str, Any] | None:
        row = self._profiles.get(ticker)
        return {"symbol": ticker, **row, "company_name_i18n": {"vi": row["organ_name"], "en": f"{ticker} Corporation", "zh-CN": f"{ticker} 公司", "zh-TW": f"{ticker} 公司"}, "industry_name_i18n": {"vi": row["icb_name_path"], "en": "Fixture industry", "zh-CN": "示例行业", "zh-TW": "範例產業"}, "source": "local_fixture.stock_profile"} if row else None


class LocalFixtureCorporateActionRepository:
    def fetch_history(self, ticker: str, as_of: str, limit: int = 20, *, action_types: tuple[str, ...] = (), fetch_all: bool = False) -> dict[str, Any]:
        if ticker != "FPT":
            return {"ok": False, "rows": []}
        rows = [{"action_id": "fixture-1", "action_type": "cash_dividend", "event_title": "Trả cổ tức bằng tiền", "event_title_i18n": {"vi": "Trả cổ tức bằng tiền", "en": "Cash dividend payment", "zh-CN": "派发现金股息", "zh-TW": "派發現金股利"}, "exright_date": "2026-06-10", "cash_amount_vnd": "1000", "source": "local_fixture.corporate_action", "parse_status": "parsed", "parser_version": "fixture-v1", "parse_confidence": "1", "translation_status": "verified"}]
        if action_types:
            rows = [row for row in rows if row.get("action_type") in action_types]
        return {"ok": True, "ticker": ticker, "as_of": as_of, "rows": rows[:limit], "source": "local_fixture.corporate_action", "future_events_included": False, "complete": False}


class LocalFixtureFactorRankingRepository:
    def fetch_ranking(self, as_of: str, limit: int = 10) -> dict[str, Any]:
        rows = [{"trading_date": "2026-07-17", "symbol": "FPT", "ic_score": "0.82", "rank": 1, "quintile": 5, "top_factors": ["quality", "momentum"], "eval_horizon": 20}]
        return {"ok": True, "requested_date": as_of, "trading_date": "2026-07-17", "rows": rows[:limit], "universe_size": 100, "eval_horizon": 20, "source": "local_fixture.factor_stock_rank"}


def fixture_service_components() -> tuple[Any, ...]:
    """Create fresh port adapters; keeps request handling state-free."""
    return (
        LocalFixtureFinancialRepository(),
        LocalFixtureMarketRepository(),
        LocalFixtureMarketSnapshotRepository(),
        LocalFixtureMacroRepository(),
        LocalFixtureFactorRepository(),
        LocalFixtureScreenerRepository(),
        LocalFixturePerformanceRepository(),
        LocalFixtureValuationRepository(),
        LocalFixtureProfileRepository(),
        LocalFixtureCorporateActionRepository(),
        LocalFixtureFactorRankingRepository(),
    )
