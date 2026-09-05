import json
from decimal import Decimal
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, override_settings
from django.http import JsonResponse

from clawdata import ai_services
from clawdata.financial_field_registry import (
    build_registry_from_rows,
    normalize_field_code,
)
from clawdata.financial_facts import (
    METRICS,
    fetch_financial_facts,
    metric_descendant_keys,
    resolve_metric_keys,
)
from clawdata.chat_macro_facts import fetch_macro_series_snapshot
from clawdata.chat_market_facts import fetch_market_daily_summary
from clawdata.middleware import ApiSessionGateMiddleware
from clawdata.intraday_queries import IntradayStatisticsParams
from clawdata.footprint_queries import (
    FootprintParams,
    _build_session_profile,
    _fetch_interval_bars,
    _rows_to_bars,
    calculate_value_area,
    detect_price_step,
    fetch_footprint,
)
from clawdata.macro_queries import FACT_FIELD_METRICS, MACRO_GROUPS, MacroHeatmapParams
from clawdata.management.commands.audit_financial_field_registry import find_missing_catalog_codes
from clawdata.management.commands.sync_financial_field_registry import (
    build_layout_records,
    build_translation_records,
)
from clawdata.management.commands.sync_event_title_i18n import (
    read_translation_records,
    validate_coverage_report,
)
from clawdata.ssi_backfill.adjustments import (
    aggregate_price_adjusting_terms,
    cash_dividend_yield,
    compute_group_adjustment,
)
from clawdata.ssi_backfill.parsers import adapt_ssi_corporate_action, parse_ssi_history_window
from clawdata.ssi_backfill.psycopg_writers import _divide_price, round_vietnam_equity_price_vnd
from clawdata.queries import (
    CompanyEventParams,
    DailyCandleParams,
    FinancialReportParams,
    RANGE_FILTERS,
    StockOverviewParams,
    build_bctt_summary_response,
    build_adjustment_status_response,
    build_company_detail_response,
    build_company_events_response,
    build_daily_candle_response,
    build_financial_report_response,
    build_ratio_report_response,
    build_stock_overview_response,
    detect_financial_schema,
    fetch_adjustment_status,
    _build_chat_stock_screen_sql,
    _build_stock_overview_sql_parts,
    _build_where,
)


class FinancialFactsTemporalPrecisionTests(SimpleTestCase):
    def test_metric_registry_parent_links_are_valid_and_acyclic(self):
        by_key = {metric.key: metric for metric in METRICS}
        self.assertTrue(all(
            metric.parent_key is None or metric.parent_key in by_key
            for metric in METRICS
        ))
        for metric in METRICS:
            self.assertNotIn(metric.key, metric_descendant_keys(metric.key))

    def test_metric_registry_exposes_statement_hierarchy(self):
        self.assertEqual(
            metric_descendant_keys("net_inventories"),
            ("inventory_at_cost", "inventory_allowance"),
        )
        self.assertIn("trade_receivables", metric_descendant_keys("total_assets"))
        self.assertIn("interest_expense", metric_descendant_keys("financial_expenses"))

    def test_generic_vietnamese_revenue_alias_resolves_to_governed_metric(self):
        metric_keys, unknown = resolve_metric_keys(None, user_message="Doanh thu của FPT quý gần nhất")
        self.assertEqual(metric_keys, ["operating_revenue"])
        self.assertEqual(unknown, [])

    @patch("clawdata.financial_facts.structured_connection")
    def test_known_as_of_fallback_preserves_decimal_and_unit(self, mocked_connection):
        cursor = mocked_connection.return_value.cursor.return_value.__enter__.return_value
        # Both metrics are available only in Q4/2025 although the request is
        # after Q2/2026.  This mimics a late/restated source without claiming
        # that the value belongs to the requested quarter.
        cursor.fetchone.side_effect = [
            (Decimal("123456789012.125"), 2025, 4),
            (Decimal("0.1525"), 2025, 4),
        ]

        payload = fetch_financial_facts(
            "ACB",
            ["net_income_after_tax", "roe"],
            "2026-07-17",
        )

        self.assertEqual(payload["requested_period"], "Q2 2026")
        self.assertTrue(payload["period_resolution"]["fallback_applied"])
        self.assertEqual(
            payload["period_resolution"]["fallback_metrics"],
            ["net_income_after_tax", "roe"],
        )
        by_metric = {item["metric"]: item for item in payload["facts"]}
        self.assertEqual(by_metric["net_income_after_tax"]["value"], "123456789012.125")
        self.assertEqual(by_metric["net_income_after_tax"]["unit"], "VND")
        self.assertEqual(by_metric["roe"]["value"], "15.2500")
        self.assertEqual(by_metric["roe"]["unit"], "%")

    @patch("clawdata.chat_macro_facts.structured_connection")
    def test_macro_period_and_knowledge_cutoffs_are_distinct_and_decimal_safe(self, mocked_connection):
        cursor = mocked_connection.return_value.cursor.return_value.__enter__.return_value
        cursor.description = [
            (name,) for name in (
                "metric_code", "period_start", "period_end", "frequency", "value",
                "unit_standard", "source_id", "source_location", "release_date",
                "vintage_date", "revision_status", "confidence",
            )
        ]
        from datetime import date
        cursor.fetchall.return_value = [(
            "yoy_real_gdp_total", date(2025, 1, 1), date(2025, 12, 31), "annual",
            Decimal("7.090000"), "%", "gso", "official", date(2026, 1, 6),
            date(2026, 1, 6), "published", "high",
        )]

        payload = fetch_macro_series_snapshot(
            observation_as_of="2025-12-31",
            knowledge_as_of="2026-07-17",
            metric_codes=["yoy_real_gdp_total"],
        )

        query_params = cursor.execute.call_args_list[-1].args[1]
        self.assertEqual(query_params[1:4], ["2025-12-31", "2026-07-17", "2026-07-17"])
        self.assertEqual(payload["facts"][0]["value"], "7.090000")
        self.assertEqual(payload["observation_as_of"], "2025-12-31")
        self.assertEqual(payload["knowledge_as_of"], "2026-07-17")

    @patch("clawdata.chat_market_facts.structured_connection")
    def test_market_snapshot_preserves_decimal_strings(self, mocked_connection):
        cursor = mocked_connection.return_value.cursor.return_value.__enter__.return_value
        cursor.description = [
            (name,) for name in (
                "trading_date", "close_price", "previous_close", "advances", "declines",
                "unchanged", "total_value", "total_volume", "foreign_net",
            )
        ]
        from datetime import date
        cursor.fetchall.return_value = [(
            date(2026, 7, 17), Decimal("1320.5000"), Decimal("1315.2500"),
            210, 105, 32, Decimal("21500000000000.125"), Decimal("780000000"),
            Decimal("320000000000.375"),
        )]

        payload = fetch_market_daily_summary("2026-07-17")

        self.assertEqual(payload["vn_index"]["close"], "1320.5000")
        self.assertEqual(payload["liquidity"]["total_value"], "21500000000000.125")
        self.assertEqual(payload["foreign_net"], "320000000000.375")


class BigSnapshotContractTests(SimpleTestCase):
    def test_endpoint_contract_exposes_snapshot_sections_and_new_sector_fields(self):
        from django.core.cache import cache
        from clawdata.views import ClawBigSnapshotView

        cache.clear()
        payload = {
            "trading_date": "2026-06-30",
            "latest_quarter": {"year": 2026, "period": 1},
            "macro": None,
            "index_returns": {"indexes": []},
            "liquidity": {},
            "valuation": {},
            "earnings_q1": {},
            "vn30_earnings": [],
            "top10_market_cap": [],
            "icb_l3_sectors": [{
                "icb_code": "8350",
                "change_1w": 0.01,
                "change_1m": 0.02,
                "change_6m": 0.03,
                "change_ytd": 0.04,
                "change_1y": 0.05,
                "change_2y": 0.06,
                "change_5y": 0.07,
            }],
            "sector_details": [{
                "icb_code": "8350",
                "companies": [{
                    "symbol": "VCB",
                    "price_low_1y": 78.2,
                    "price_high_1y": 105.3,
                    "foreign_room_pct": 0.27,
                    "free_float_pct": 0.31,
                }],
            }],
            "market_watch": {},
        }

        with patch("clawdata.views.fetch_big_snapshot", return_value=payload):
            request = RequestFactory().get("/api/v1/snapshot/big/?contract_test=1")
            response = ClawBigSnapshotView.as_view()(request)

        self.assertEqual(response.status_code, 200)
        for key in [
            "trading_date", "latest_quarter", "macro", "index_returns",
            "liquidity", "valuation", "earnings_q1", "vn30_earnings",
            "top10_market_cap", "icb_l3_sectors", "sector_details",
            "market_watch",
        ]:
            self.assertIn(key, response.data)

        sector = response.data["icb_l3_sectors"][0]
        for key in ("change_6m", "change_2y", "change_5y"):
            self.assertIn(key, sector)

        company = response.data["sector_details"][0]["companies"][0]
        for key in ("price_low_1y", "price_high_1y", "foreign_room_pct", "free_float_pct"):
            self.assertIn(key, company)

    def test_sector_period_refs_include_long_horizons(self):
        from datetime import date

        from clawdata.big_snapshot_queries import _sector_period_refs

        refs = _sector_period_refs(date(2026, 6, 30))

        self.assertEqual(
            set(refs),
            {
                "change_1w",
                "change_1m",
                "change_6m",
                "change_ytd",
                "change_1y",
                "change_2y",
                "change_5y",
            },
        )

    def test_sector_detail_company_contract_includes_ranges_and_float_fields(self):
        from clawdata.big_snapshot_queries import _build_sector_detail_company

        row = {
            "symbol": "VCB",
            "name": "Vietcombank",
            "market_cap": Decimal("500000000000000"),
            "price": Decimal("92.5"),
            "price_low_1y": Decimal("78.2"),
            "price_high_1y": Decimal("105.3"),
            "pe": Decimal("12.4"),
            "pb": Decimal("2.1"),
            "foreign_room": Decimal("270"),
            "free_float": Decimal("310"),
            "outstanding_shares": Decimal("1000"),
            "nim": Decimal("0.034"),
        }

        out = _build_sector_detail_company(
            row,
            sector_mcap=1_000_000_000_000_000,
            chosen_metrics=[("NIM", "nim", "pct")],
            ranges={
                "pe_range": {"min": 8.1, "max": 16.7},
                "pb_range": {"min": 1.4, "max": 3.3},
            },
        )

        self.assertEqual(out["symbol"], "VCB")
        self.assertEqual(out["price_low_1y"], 78.2)
        self.assertEqual(out["price_high_1y"], 105.3)
        self.assertAlmostEqual(out["foreign_room_pct"], 0.27)
        self.assertAlmostEqual(out["free_float_pct"], 0.31)
        self.assertAlmostEqual(out["sector_weight"], 0.5)
        self.assertEqual(out["metrics"], {"nim": 0.034})


class StockOverviewParamsTests(SimpleTestCase):
    def test_defaults_limit_to_small_page(self):
        params = StockOverviewParams.from_query({})

        self.assertEqual(params.limit, 100)
        self.assertEqual(params.offset, 0)
        self.assertEqual(params.ordering, "ticker")

    def test_rejects_bulk_dump_limit(self):
        with self.assertRaisesMessage(ValueError, "limit must be between 1 and 2000"):
            StockOverviewParams.from_query({"limit": "5000"})

    def test_rejects_unknown_ordering(self):
        with self.assertRaisesMessage(ValueError, "unsupported ordering"):
            StockOverviewParams.from_query({"ordering": "updated_at"})

    def test_accepts_free_float_rate_ordering(self):
        params = StockOverviewParams.from_query({"ordering": "-free_float_rate"})

        self.assertEqual(params.ordering, "-free_float_rate")

    def test_maps_frontend_exchange_to_canonical_code(self):
        params = StockOverviewParams.from_query({"exchange": "HOSE"})

        self.assertEqual(params.exchange, "VNINDEX")

    def test_maps_frontend_exchange_list_to_canonical_codes(self):
        params = StockOverviewParams.from_query({"exchange__in": "HOSE,HNX,UPCOM"})

        self.assertIsNone(params.exchange)
        self.assertEqual(params.exchanges, ("VNINDEX", "HNXIndex", "UpcomIndex"))

    def test_single_exchange_takes_precedence_over_exchange_list(self):
        params = StockOverviewParams.from_query({"exchange": "HOSE", "exchange__in": "HNX,UPCOM"})

        self.assertEqual(params.exchange, "VNINDEX")
        self.assertEqual(params.exchanges, ())

    def test_parses_industry_code_list_for_screener(self):
        params = StockOverviewParams.from_query({"industry__code__in": "8355,8777"})

        self.assertEqual(params.industry_codes, ("8355", "8777"))

    def test_parses_ticker_list_for_index_filters(self):
        params = StockOverviewParams.from_query({"ticker__in": "fpt, vnm,acb"})

        self.assertEqual(params.symbols, ("FPT", "VNM", "ACB"))

    def test_l4_filter_matches_leaf_stock_profile_code(self):
        params = StockOverviewParams.from_query({"icb_level4": "0533"})

        where_sql, sql_params = _build_where(params)

        self.assertIn("sp.icb_code = %s", where_sql)
        self.assertEqual(sql_params[-1], "0533")

    def test_parses_pe_ratio_range_filters(self):
        params = StockOverviewParams.from_query({"pe_ratio_min": "10", "pe_ratio_max": "20"})

        self.assertIn("pe_ratio_min", params.ranges)
        self.assertIn("pe_ratio_max", params.ranges)
        self.assertEqual(params.ranges["pe_ratio_min"], Decimal("10"))
        self.assertEqual(params.ranges["pe_ratio_max"], Decimal("20"))

    def test_exchange_in_parses_two_exchanges(self):
        params = StockOverviewParams.from_query({"exchange__in": "HOSE,HNX"})

        self.assertEqual(params.exchanges, ("VNINDEX", "HNXIndex"))
        self.assertIsNone(params.exchange)

    def test_ignores_unsupported_legacy_filter_keys(self):
        """sector__code and industry__code are accepted without error even though
        they only affect the param object — they should not crash the parser."""
        params = StockOverviewParams.from_query({
            "sector__code": "OLDCODE",
            "industry__code": "OLDIND",
        })
        # Legacy keys are silently consumed — they map to sector_code/industry_code
        # and don't crash. The key point: no ValueError is raised.
        self.assertIsNotNone(params)

    def test_empty_range_values_are_skipped(self):
        params = StockOverviewParams.from_query({"pe_ratio_min": "", "pe_ratio_max": ""})

        self.assertEqual(params.ranges, {})

    def test_new_screener_range_filters_are_supported(self):
        expected_keys = {
            "vol_min", "vol_max", "ff_min", "ff_max", "eps_min", "eps_max",
            "avg_trade_value_30d_min", "avg_trade_value_30d_max",
            "ps_min", "ps_max", "ev_ebitda_min", "ev_ebitda_max", "peg_min",
            "peg_max", "debt_equity_min", "debt_equity_max", "gross_margin_min",
            "gross_margin_max", "net_margin_min", "net_margin_max",
            "revenue_growth_min", "revenue_growth_max", "profit_growth_min",
            "profit_growth_max", "current_ratio_min", "current_ratio_max",
            "div_yield_min", "div_yield_max",
            "valuation_discount_3y_pct_min", "valuation_discount_3y_pct_max",
            "valuation_obs_3y_min", "valuation_obs_3y_max",
        }

        self.assertTrue(expected_keys.issubset(RANGE_FILTERS.keys()))

    def test_builds_conditional_price_change_and_technical_ctes(self):
        params = StockOverviewParams.from_query({
            "chg_period": "1m",
            "chg_min": "5",
            "rsi_min": "30",
            "ma_type": "SMA_20",
            "ma_dir": "above",
            "macd_signal": "bullish",
            "bb_pos": "between",
        })

        parts = _build_stock_overview_sql_parts(params)
        data_sql = parts["data_sql"]

        self.assertIn("price_change_data AS", data_sql)
        self.assertIn("JOIN price_change_data pcd", data_sql)
        self.assertIn("latest_technicals AS", data_sql)
        self.assertIn("JOIN latest_technicals tech_filter", data_sql)
        self.assertIn("macdf ON macdf.symbol = sp.symbol", data_sql)
        self.assertIn("macd_signal_calc AS", data_sql)
        self.assertIn("tech_filter.rsi_14 >= %s", data_sql)
        self.assertIn("tech_filter.close_price > tech_filter.ma_value", data_sql)
        self.assertIn("tech_filter.bb_position = %s", data_sql)
        self.assertNotIn("LAG(AVG(", data_sql)

    def test_chat_screen_query_is_minimal_and_keeps_chat_filters(self):
        params = StockOverviewParams.from_query({
            "exchange": "HOSE", "pb_ratio_max": "1.5", "ordering": "pb_ratio", "limit": "15",
        })
        sql, values = _build_chat_stock_screen_sql(params)

        self.assertIn("latest_ratios", sql)
        self.assertIn("rat.pb IS NOT NULL AND rat.pb <= %s", sql)
        self.assertIn("ORDER BY rat.pb ASC NULLS LAST", sql)
        self.assertNotIn("valuation_3y_stats", sql)
        self.assertNotIn("technical_base", sql)
        self.assertEqual(values[-1], 15)

    def test_extended_ratio_filters_exclude_null_values(self):
        params = StockOverviewParams.from_query({"ps_min": "1.2", "div_yield_max": "6"})

        where_sql, sql_params = _build_where(params)

        self.assertIn("rat.ps IS NOT NULL AND rat.ps >= %s", where_sql)
        self.assertIn("dy.dividend_yield IS NOT NULL AND dy.dividend_yield <= %s", where_sql)
        self.assertEqual(sql_params, [Decimal("1.2"), Decimal("6")])

class StockOverviewResponseTests(SimpleTestCase):
    def test_adapts_canonical_rows_to_frontend_shape(self):
        rows = [
            {
                "symbol": "MSN",
                "organ_short_name": "Masan",
                "exchange": "HOSE",
                "icb_code": "3570",
                "icb_name": "Food Producers",
                "icb_code_path": "3000/3500/3570/3573",
                "icb_name_path": "Consumer Goods/Food & Beverage/Food Producers/Farming & Fishing",
                "market_cap": 1000000000000.0,
                "pe": 12.5,
                "pb": 2.1,
                "valuation_pe_ttm": 10.0,
                "valuation_pb": 1.5,
                "pe_median_3y": 15.0,
                "pb_median_3y": 2.0,
                "pe_obs_3y": 700,
                "pb_obs_3y": 710,
                "pe_discount_3y_pct": -33.3333,
                "pb_discount_3y_pct": -25.0,
                "valuation_discount_3y_pct": -33.3333,
                "roe": 0.18,
                "roa": 0.08,
                "eps": 1234.0,
                "ps": 2.5,
                "ev_ebitda": 8.7,
                "peg": 1.1,
                "debt_equity": 0.45,
                "gross_margin": 0.31,
                "net_margin": 0.12,
                "revenue_growth": 0.095,
                "profit_growth": -0.042,
                "current_ratio": 1.8,
                "pct_price_change": 1.25,
                "volume": 123456.0,
                "avg_trade_value_30d": 12_345_000_000.0,
                "dividend_yield": 6.5,
                "cash_dividend_ttm_per_share": 1500.0,
                "dividend_years_paid_3y": 2,
                "free_float": 0.55,
                "free_float_rate": 0.55,
                "outstanding_shares": 1000000.0,
                "foreign_room": 120000.0,
                "foreign_pct": 0.18,
                "max_foreign_pct": 0.49,
                "rsi_14": 62.5,
                "ma_value": 10100.0,
                "macd_line": 12.3,
                "macd_signal_line": 10.1,
                "bb_position": "between",
            }
        ]

        payload = build_stock_overview_response(rows, count=1)

        self.assertEqual(payload["count"], 1)
        stock = payload["results"][0]
        self.assertEqual(stock["ticker"], "MSN")
        self.assertEqual(stock["name"], "Masan")
        self.assertEqual(stock["sector_code"], "3570")
        self.assertEqual(stock["sector_name"], "Food Producers")
        self.assertEqual(stock["icb_level3"]["code"], "3570")
        self.assertEqual(stock["icb_level3"]["name"], "Food Producers")
        self.assertEqual(stock["icb_level4"]["code"], "3573")
        self.assertEqual(stock["roe"], "18.00")
        self.assertEqual(stock["roa"], "8.00")
        self.assertEqual(stock["valuation_pe_ttm"], "10.0")
        self.assertEqual(stock["valuation_pb"], "1.5")
        self.assertEqual(stock["pe_median_3y"], "15.0")
        self.assertEqual(stock["pb_median_3y"], "2.0")
        self.assertEqual(stock["pe_obs_3y"], 700)
        self.assertEqual(stock["pb_obs_3y"], 710)
        self.assertEqual(stock["pe_discount_3y_pct"], "-33.3333")
        self.assertEqual(stock["pb_discount_3y_pct"], "-25.0")
        self.assertEqual(stock["valuation_discount_3y_pct"], "-33.3333")
        self.assertEqual(stock["eps"], "1234.0")
        self.assertEqual(stock["ps"], "2.5")
        self.assertEqual(stock["ev_ebitda"], "8.7")
        self.assertEqual(stock["peg"], "1.1")
        self.assertEqual(stock["debt_equity"], "0.45")
        self.assertEqual(stock["gross_margin"], "31.00")
        self.assertEqual(stock["net_margin"], "12.00")
        self.assertEqual(stock["revenue_growth"], "9.50")
        self.assertEqual(stock["profit_growth"], "-4.20")
        self.assertEqual(stock["current_ratio"], "1.8")
        self.assertEqual(stock["change_1d"], 1.25)
        self.assertEqual(stock["avg_volume_30d"], 123456)
        self.assertEqual(stock["avg_trade_value_30d"], 12_345_000_000.0)
        self.assertEqual(stock["dividend_yield"], "6.5")
        self.assertEqual(stock["cash_dividend_ttm_per_share"], "1500.0")
        self.assertEqual(stock["dividend_years_paid_3y"], 2)
        self.assertEqual(stock["free_float_rate"], "55.00")
        self.assertEqual(stock["foreign_room"], "120000.0")
        self.assertEqual(stock["foreign_room_pct"], "12.00")
        self.assertEqual(stock["foreign_ownership_pct"], "18.00")
        self.assertEqual(stock["max_foreign_pct"], "49.00")
        self.assertEqual(stock["rsi_14"], 62.5)
        self.assertEqual(stock["ma_value"], 10100.0)
        self.assertEqual(stock["macd_line"], 12.3)
        self.assertEqual(stock["macd_signal_line"], 10.1)
        self.assertEqual(stock["bb_position"], "between")


class CompanyDetailResponseTests(SimpleTestCase):
    def test_adapts_canonical_company_row_to_frontend_shape(self):
        payload = build_company_detail_response(
            {
                "symbol": "AAA",
                "organ_name": "Cong ty AAA",
                "organ_short_name": "AAA Corp",
                "com_group_code": "VNINDEX",
                "icb_code": "2720",
                "icb_name": "General Industrials",
                "description": None,
                "market_cap": 10_000_000_000.0,
                "pe": 8.5,
                "pb": 1.2,
                "roe": 0.1234,
                "roa": 0.0456,
                "eps": 1200.0,
                "bvps": 15000.0,
                "total_volume": 123000.0,
                "foreign_room": 10000.0,
                "foreign_buy_volume": 200.0,
                "foreign_sell_volume": 150.0,
                "foreign_pct": 12.5,
                "close_price": 10100.0,
                "price_change": 100.0,
                "pct_price_change": 0.99,
                "high_52w": 12000.0,
                "low_52w": 9000.0,
            }
        )

        self.assertEqual(payload["ticker"], "AAA")
        self.assertEqual(payload["name"], "AAA Corp")
        self.assertEqual(payload["exchange"], "HOSE")
        self.assertEqual(payload["icb_level1"]["code"], "2720")
        self.assertEqual(payload["market_cap"], "10000000000.0")
        self.assertEqual(payload["roe"], "12.34")
        self.assertEqual(payload["last_price"], "10100.0")
        self.assertEqual(payload["change_1d"], "0.99")
        self.assertEqual(payload["foreign_buy"], "200.0")


class DailyCandleTests(SimpleTestCase):
    def test_rejects_large_candle_limit(self):
        with self.assertRaisesMessage(ValueError, "limit must be between 1 and 500"):
            DailyCandleParams.from_query({"limit": "5000"})

    def test_rejects_non_numeric_candle_limit(self):
        with self.assertRaisesMessage(ValueError, "limit must be an integer"):
            DailyCandleParams.from_query({"limit": "abc"})

    def test_rejects_negative_candle_limit(self):
        with self.assertRaisesMessage(ValueError, "limit must be between 1 and 500"):
            DailyCandleParams.from_query({"limit": "-1"})

    def test_rejects_zero_candle_limit(self):
        with self.assertRaisesMessage(ValueError, "limit must be between 1 and 500"):
            DailyCandleParams.from_query({"limit": "0"})

    def test_adapts_canonical_candle_row_to_frontend_shape(self):
        payload = build_daily_candle_response(
            "AAA",
            [
                {
                    "trading_date": "2026-06-02",
                    "open_price": 10.0,
                    "high_price": 12.0,
                    "low_price": 9.5,
                    "close_price": 11.0,
                    "volume": 12345.0,
                }
            ],
        )

        self.assertEqual(payload[0]["ticker"], "AAA")
        self.assertEqual(payload[0]["date"], "2026-06-02")
        self.assertEqual(payload[0]["open"], 10.0)
        self.assertEqual(payload[0]["volume"], 12345)
        self.assertNotIn("price_type", payload[0])

    def test_adapts_unadjusted_candle_with_metadata(self):
        params = DailyCandleParams(price_mode="unadjusted", include_adjustment_meta=True)
        payload = build_daily_candle_response(
            "SSI",
            [
                {
                    "trading_date": "2024-09-20",
                    "open_price": 23.3,
                    "high_price": 23.5,
                    "low_price": 23.1,
                    "close_price": 23.3,
                    "volume": 100,
                    "unadjusted_open_price": 33.6,
                    "unadjusted_high_price": 33.9,
                    "unadjusted_low_price": 33.3,
                    "unadjusted_close_price": 33.6,
                    "adjustment_factor": 0.6934,
                    "adjustment_policy": "forward_adjusted_ssi_v1",
                    "adjustment_quality": "inferred",
                    "adjustment_version": "ssi_inferred_v1",
                }
            ],
            params=params,
        )

        self.assertEqual(payload[0]["open"], 33.6)
        self.assertEqual(payload[0]["close"], 33.6)
        self.assertEqual(payload[0]["price_type"], "unadjusted")
        self.assertEqual(payload[0]["adjustment_version"], "ssi_inferred_v1")

    def test_rejects_unknown_price_mode(self):
        with self.assertRaisesMessage(ValueError, "price must be adjusted or unadjusted"):
            DailyCandleParams.from_query({"price": "raw"})

    def test_adjustment_status_allows_partial_materialization_without_review_failures(self):
        payload = build_adjustment_status_response(
            "SSI",
            (4824, 4704, "2007-01-02", "2026-06-05", 13, 0, "sample_verified", 490),
        )

        self.assertTrue(payload["available"])
        self.assertEqual(payload["price_rows_total"], 4824)
        self.assertEqual(payload["price_rows_materialized"], 4704)

    def test_adjustment_status_blocks_factor_review_failures(self):
        payload = build_adjustment_status_response(
            "AAA",
            (100, 80, "2020-01-02", "2026-06-05", 2, 1, "sample_verified", 0),
        )

        self.assertFalse(payload["available"])

    def test_adjustment_status_counts_current_unadjusted_materialization_policy(self):
        class FakeCursor:
            description = []

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def execute(self, sql, params=None):
                self.sql = sql

            def fetchone(self):
                materialized = 4704 if "ssi_adjusted_to_unadjusted_v1" in self.sql else 0
                return (4824, materialized, "2007-01-02", "2026-06-05", 13, 0, "sample_verified", 0)

        class FakeConnection:
            def cursor(self):
                return FakeCursor()

        with patch("clawdata.queries.structured_connection", return_value=FakeConnection()):
            payload = fetch_adjustment_status("SSI")

        self.assertTrue(payload["available"])
        self.assertEqual(payload["price_rows_materialized"], 4704)

    def test_company_event_tooltip_json_string_becomes_object(self):
        payload = build_company_events_response([
            {
                "symbol": "SSI",
                "event_date": "2025-09-25",
                "event_type": "cash_dividend",
                "event_code": "DIV",
                "event_title": "SSI dividend",
                "marker_label": "cash_dividend",
                "marker_color": "#2563eb",
                "marker_priority": 90,
                "tooltip_payload": '{"is_price_adjusting": true, "cash_amount_vnd": "1000.0000"}',
                "source": "ssi",
            }
        ])

        self.assertEqual(payload[0]["tooltip"]["is_price_adjusting"], True)
        self.assertEqual(payload[0]["tooltip"]["cash_amount_vnd"], "1000.0000")

    def test_company_event_params_accepts_supported_language(self):
        params = CompanyEventParams.from_query({"lang": "cn"})

        self.assertEqual(params.language, "cn")

    def test_company_event_response_includes_multilingual_titles(self):
        payload = build_company_events_response([
            {
                "symbol": "VIC",
                "event_date": "2026-04-21",
                "event_type": "agm",
                "event_code": "AGME",
                "event_title": "VIC - 2026 Annual General Meeting",
                "event_title_vi": "VIC - Tổ chức ĐHĐCĐ thường niên 2026",
                "event_title_en": "VIC - 2026 Annual General Meeting",
                "event_title_cn": "VIC - 2026年年度股东大会",
                "event_title_tw": "VIC - 2026年年度股東大會",
                "marker_label": "agm",
                "marker_color": "#f59e0b",
                "marker_priority": 50,
                "tooltip_payload": {},
                "source": "ssi",
            }
        ])

        self.assertEqual(payload[0]["event_title"], "VIC - 2026 Annual General Meeting")
        self.assertEqual(payload[0]["event_title_i18n"]["vi"], "VIC - Tổ chức ĐHĐCĐ thường niên 2026")
        self.assertEqual(payload[0]["event_title_i18n"]["en"], "VIC - 2026 Annual General Meeting")
        self.assertEqual(payload[0]["event_title_i18n"]["cn"], "VIC - 2026年年度股东大会")
        self.assertEqual(payload[0]["event_title_i18n"]["tw"], "VIC - 2026年年度股東大會")


class EventTitleI18nSyncTests(SimpleTestCase):
    def test_reads_translation_jsonl_and_validates_coverage(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            jsonl = root / "event_title_translations.jsonl"
            coverage = root / "coverage_report.json"
            jsonl.write_text(
                json.dumps({
                    "translation_id": "timeline-1",
                    "timeline_id": 1,
                    "action_id": 10,
                    "symbol": "VIC",
                    "event_date": "2026-04-21",
                    "event_type": "agm",
                    "event_code": "AGME",
                    "event_title_vi": "VIC - Tổ chức ĐHĐCĐ thường niên 2026",
                    "title_en": "VIC - 2026 Annual General Meeting",
                    "title_cn": "VIC - 2026年年度股东大会",
                    "title_tw": "VIC - 2026年年度股東大會",
                    "title_hash": "abc",
                    "numeric_tokens": "2026",
                    "confidence": 0.95,
                    "needs_review": False,
                    "translation_notes": "",
                    "source": "ssi",
                }, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            coverage.write_text(
                json.dumps({
                    "source_count": 1,
                    "translated_count": 1,
                    "merged_count": 1,
                    "missing_count": 0,
                    "duplicate_count": 0,
                    "extra_count": 0,
                    "invalid_count": 0,
                }),
                encoding="utf-8",
            )

            records, source_hash = read_translation_records(jsonl)
            report = validate_coverage_report(coverage, len(records))

        self.assertEqual(len(records), 1)
        self.assertEqual(len(source_hash), 64)
        self.assertEqual(report["merged_count"], 1)

    def test_rejects_unclean_coverage_report(self):
        import tempfile
        from pathlib import Path
        from django.core.management.base import CommandError

        with tempfile.TemporaryDirectory() as temp_dir:
            coverage = Path(temp_dir) / "coverage_report.json"
            coverage.write_text(
                json.dumps({
                    "source_count": 1,
                    "translated_count": 1,
                    "merged_count": 1,
                    "missing_count": 1,
                    "duplicate_count": 0,
                    "extra_count": 0,
                    "invalid_count": 0,
                }),
                encoding="utf-8",
            )

            with self.assertRaises(CommandError):
                validate_coverage_report(coverage, 1)


class SSIBackfillParserTests(SimpleTestCase):
    def test_history_window_parser_emits_all_dates(self):
        payload = {
            "data": {
                "t": [1726704000, 1726790400, 1727049600],
                "o": [23.41, 23.44, 23.85],
                "h": [23.51, 23.48, 23.94],
                "l": [23.27, 23.16, 23.5],
                "c": [23.3, 23.3, 23.63],
                "v": [24638000, 31676100, 19233700],
            }
        }

        rows = parse_ssi_history_window("ssi", payload)

        self.assertEqual(len(rows), 3)
        self.assertEqual([row.trading_date.isoformat() for row in rows], ["2024-09-19", "2024-09-20", "2024-09-23"])
        self.assertEqual(rows[0].symbol, "SSI")
        self.assertEqual(rows[0].source, "ssi_charts_history")
        self.assertEqual(rows[0].close_price, 23.3)

    def test_ssi_adapter_parses_grouped_dividend_bonus_and_rights(self):
        raw_events = [
            {
                "symbol": "SSI",
                "eventListCode": "DIV",
                "eventName": "Tra co tuc bang tien mat",
                "eventTitle": "SSI - Tra co tuc Ca nam nam 2023 bang tien 1000 dong/co phieu",
                "exrightDate": "23/09/2024",
                "recordDate": "24/09/2024",
                "issueDate": "18/10/2024",
                "publicDate": "09/09/2024",
                "value": "1000",
                "ratio": "0.1",
            },
            {
                "symbol": "SSI",
                "eventListCode": "ISS",
                "eventName": "Phat hanh co phieu",
                "eventTitle": "SSI - Phat hanh co phieu thuong ty le 20%",
                "exrightDate": "23/09/2024",
                "recordDate": "24/09/2024",
                "issueDate": "23/09/2024",
                "value": "0",
                "ratio": "0.2",
            },
            {
                "symbol": "SSI",
                "eventListCode": "ISS",
                "eventName": "Phat hanh co phieu",
                "eventTitle": "SSI - Phat hanh co phieu cho co dong hien huu ty le 100 : 10 gia 15.000 dong/cp",
                "exrightDate": "23/09/2024",
                "recordDate": "24/09/2024",
                "issueDate": "23/09/2024",
                "value": "0",
                "ratio": "0.1",
            },
        ]

        normalized = [adapt_ssi_corporate_action(item)[1] for item in raw_events]
        by_type = {item.action_type: item for item in normalized}

        self.assertEqual(by_type["cash_dividend"].cash_amount_vnd, Decimal("1000"))
        self.assertEqual(by_type["bonus_issue"].stock_ratio, Decimal("0.2"))
        self.assertEqual(by_type["rights_issue"].rights_ratio, Decimal("0.1"))
        self.assertEqual(by_type["rights_issue"].rights_issue_price_vnd, Decimal("15000"))
        self.assertTrue(all(item.parse_status == "parsed" for item in normalized))

        terms = aggregate_price_adjusting_terms(normalized)
        self.assertEqual(terms["cash_amount_vnd"], Decimal("1000"))
        self.assertEqual(terms["stock_ratio"], Decimal("0.2"))
        self.assertEqual(terms["rights_ratio"], Decimal("0.1"))
        self.assertEqual(terms["rights_issue_price_vnd"], Decimal("15000"))

    def test_ssi_adapter_recovers_cash_amount_from_legacy_description(self):
        _raw, normalized = adapt_ssi_corporate_action({
            "symbol": "AAA",
            "eventListCode": "DIV",
            "eventName": "Trả cổ tức bằng tiền mặt",
            "eventTitle": "AAA-Trả cổ tức bằng tiền năm 2015 700 đồng/cổ phiếu",
            "eventDescription": "Tỷ lệ thực hiện: 07%/cổ phiếu (01 cổ phiếu được nhận 700 đồng)",
            "exrightDate": "07/04/2016",
            "recordDate": "08/04/2016",
            "issueDate": "22/04/2016",
            "value": "0",
            "ratio": "0",
        })

        self.assertEqual(normalized.action_type, "cash_dividend")
        self.assertEqual(normalized.cash_amount_vnd, Decimal("700"))
        self.assertEqual(normalized.parse_status, "parsed")

    def test_ssi_adapter_classifies_stock_dividend_before_rights_keywords(self):
        _raw, normalized = adapt_ssi_corporate_action({
            "symbol": "ACB",
            "eventListCode": "ISS",
            "eventName": "Phát hành cổ phiếu",
            "eventTitle": "ACB-Trả cổ tức bằng cổ phiếu cho cổ đông hiện hữu tỷ lệ 10%",
            "eventDescription": "Tỷ lệ thực hiện: Đối với cổ phiếu phổ thông: 10%",
            "exrightDate": "20/03/2018",
            "recordDate": "21/03/2018",
            "issueDate": "20/03/2018",
            "value": "0",
            "ratio": "0.1",
        })

        self.assertEqual(normalized.action_type, "stock_dividend")
        self.assertEqual(normalized.stock_ratio, Decimal("0.1"))
        self.assertEqual(normalized.parse_status, "parsed")

    def test_ssi_adapter_parses_stock_ratio_from_pair_text(self):
        _raw, normalized = adapt_ssi_corporate_action({
            "symbol": "ABC",
            "eventListCode": "ISS",
            "eventName": "Phát hành cổ phiếu",
            "eventTitle": "ABC-Phát hành cổ phiếu trả cổ tức năm 2011 tỷ lệ 1:1",
            "eventDescription": "Tỷ lệ thực hiện: 1:1.",
            "exrightDate": "10/05/2012",
            "recordDate": "10/05/2012",
            "issueDate": "10/05/2012",
            "value": "0",
            "ratio": "0",
        })

        self.assertEqual(normalized.action_type, "stock_dividend")
        self.assertEqual(normalized.stock_ratio, Decimal("1"))
        self.assertEqual(normalized.parse_status, "parsed")

    def test_ssi_adapter_parses_rights_price_from_price_phrase(self):
        _raw, normalized = adapt_ssi_corporate_action({
            "symbol": "AAA",
            "eventListCode": "ISS",
            "eventName": "Phát hành cổ phiếu",
            "eventTitle": "AAA-Phát hành cổ phiếu cho CĐHH tỷ lệ 1:1",
            "eventDescription": "Tỷ lệ thực hiện: 1:1. Giá phát hành: 14.000 đồng/cổ phiếu",
            "exrightDate": "09/04/2018",
            "recordDate": "10/04/2018",
            "issueDate": "09/04/2018",
            "value": "0",
            "ratio": "1",
        })

        self.assertEqual(normalized.action_type, "rights_issue")
        self.assertEqual(normalized.rights_ratio, Decimal("1"))
        self.assertEqual(normalized.rights_issue_price_vnd, Decimal("14000"))
        self.assertEqual(normalized.parse_status, "parsed")

    def test_ssi_adapter_parses_fractional_cash_dividend_comma(self):
        _raw, normalized = adapt_ssi_corporate_action({
            "symbol": "HWS",
            "eventListCode": "DIV",
            "eventName": "Trả cổ tức bằng tiền mặt",
            "eventTitle": "HWS - Trả cổ tức Cả năm, 2019 bằng tiền 802,7766 VND/CP",
            "eventDescription": "Trả cổ tức Cả năm năm 2019 bằng tiền 802,7766 VND/CP",
            "exrightDate": "05/06/2020",
            "recordDate": "08/06/2020",
            "issueDate": "30/06/2020",
            "value": "802,7766",
            "ratio": "0",
        })

        self.assertEqual(normalized.cash_amount_vnd, Decimal("802.7766"))
        self.assertEqual(normalized.parse_status, "parsed")

    def test_ssi_adapter_preserves_decimal_dot_amount(self):
        _raw, normalized = adapt_ssi_corporate_action({
            "symbol": "VNX",
            "eventListCode": "DIV",
            "eventName": "Trả cổ tức bằng tiền mặt",
            "eventTitle": "VNX - Trả cổ tức Cả năm năm 2025 bằng tiền 13000 đồng/cổ phiếu",
            "eventDescription": "Trả cổ tức Cả năm năm 2025 bằng tiền 13000 đồng/cổ phiếu",
            "exrightDate": "13/04/2026",
            "recordDate": "14/04/2026",
            "issueDate": "20/04/2026",
            "value": "13000.0000",
            "ratio": "0",
        })

        self.assertEqual(normalized.cash_amount_vnd, Decimal("13000.0000"))
        self.assertEqual(normalized.parse_status, "parsed")

    def test_ssi_adapter_prefers_text_when_cash_payload_loses_decimal_comma(self):
        _raw, normalized = adapt_ssi_corporate_action({
            "symbol": "TA6",
            "eventListCode": "DIV",
            "eventName": "Trả cổ tức bằng tiền mặt",
            "eventTitle": "TA6 - Trả cổ tức Cả năm, 2018 bằng tiền 1073,437 VND/CP",
            "eventDescription": "Trả cổ tức Cả năm năm 2018 bằng tiền 1073,437 VND/CP",
            "exrightDate": "23/09/2019",
            "recordDate": "24/09/2019",
            "issueDate": "15/10/2019",
            "value": "1073437",
            "ratio": "0",
        })

        self.assertEqual(normalized.cash_amount_vnd, Decimal("1073.437"))
        self.assertEqual(normalized.parse_status, "parsed")

    def test_ssi_adapter_parses_three_digit_fractional_cash_dividend(self):
        _raw, normalized = adapt_ssi_corporate_action({
            "symbol": "HWS",
            "eventListCode": "DIV",
            "eventName": "Trả cổ tức bằng tiền mặt",
            "eventTitle": "HWS - Trả cổ tức Đợt 2, 2018 bằng tiền 349,799 VND/CP",
            "eventDescription": "Trả cổ tức Đợt 2, 2018 bằng tiền 349,799 VND/CP",
            "exrightDate": "11/07/2019",
            "recordDate": "12/07/2019",
            "issueDate": "31/07/2019",
            "value": "349,799",
            "ratio": "0",
        })

        self.assertEqual(normalized.cash_amount_vnd, Decimal("349.799"))
        self.assertEqual(normalized.parse_status, "parsed")

    def test_ssi_adapter_parses_vietnamese_thousand_ratio_pair(self):
        _raw, normalized = adapt_ssi_corporate_action({
            "symbol": "MSB",
            "eventListCode": "ISS",
            "eventName": "Phát hành cổ phiếu",
            "eventTitle": "MSB - Thực hiện quyền mua cổ phiếu quỹ cho CĐHH tỷ lệ 10.100:775,7 giá 11.500 đồng/cp",
            "eventDescription": "Tỷ lệ thực hiện: 10.100:775,7. Giá phát hành: 11.500 đồng/cp",
            "exrightDate": "28/01/2021",
            "recordDate": "29/01/2021",
            "issueDate": "28/01/2021",
            "value": "0",
            "ratio": "0",
        })

        self.assertEqual(normalized.rights_ratio.quantize(Decimal("0.0000000001")), Decimal("0.0768019802"))
        self.assertEqual(normalized.rights_issue_price_vnd, Decimal("11500"))
        self.assertEqual(normalized.parse_status, "parsed")

    def test_ssi_adapter_parses_decimal_dot_ratio_pair(self):
        _raw, normalized = adapt_ssi_corporate_action({
            "symbol": "LPB",
            "eventListCode": "ISS",
            "eventName": "Phát hành cổ phiếu",
            "eventTitle": "LPB - Phát hành cổ phiếu cho cổ đông hiện hữu tỷ lệ 100 : 21.395 giá 10.000 đồng/cp",
            "eventDescription": "Tỷ lệ thực hiện: 100:21.395. Giá phát hành: 10.000 đồng/cp",
            "exrightDate": "05/04/2022",
            "recordDate": "06/04/2022",
            "issueDate": "14/04/2022",
            "value": "0",
            "ratio": "0",
        })

        self.assertEqual(normalized.rights_ratio, Decimal("0.21395"))
        self.assertEqual(normalized.rights_issue_price_vnd, Decimal("10000"))
        self.assertEqual(normalized.parse_status, "parsed")

    def test_group_adjustment_reconstructs_ssi_previous_close(self):
        result = compute_group_adjustment(
            prev_adjusted_close_vnd=Decimal("23300"),
            cash_amount_vnd=Decimal("1000"),
            stock_ratio=Decimal("0.2"),
            rights_ratio=Decimal("0.1"),
            rights_issue_price_vnd=Decimal("15000"),
        )

        self.assertEqual(result.prev_unadjusted_close_vnd, Decimal("29790.0"))
        self.assertAlmostEqual(float(result.single_event_factor), 23300 / 29790, places=8)
        self.assertAlmostEqual(float(cash_dividend_yield(Decimal("1000"), result.prev_unadjusted_close_vnd)), 1000 / 29790, places=8)

    def test_group_adjustment_ignores_out_of_money_rights_issue(self):
        result = compute_group_adjustment(
            prev_adjusted_close_vnd=Decimal("4760"),
            rights_ratio=Decimal("0.943410406684874"),
            rights_issue_price_vnd=Decimal("10000"),
        )

        self.assertEqual(result.prev_unadjusted_close_vnd, Decimal("4760"))
        self.assertEqual(result.single_event_factor, Decimal("1"))
        self.assertEqual(result.rights_ratio, Decimal("0.943410406684874"))
        self.assertEqual(result.rights_issue_price_vnd, Decimal("10000"))

    def test_group_adjustment_keeps_cash_when_rights_issue_is_out_of_money(self):
        result = compute_group_adjustment(
            prev_adjusted_close_vnd=Decimal("6000"),
            cash_amount_vnd=Decimal("300"),
            rights_ratio=Decimal("1.5"),
            rights_issue_price_vnd=Decimal("10000"),
        )

        self.assertEqual(result.prev_unadjusted_close_vnd, Decimal("6300"))
        self.assertAlmostEqual(float(result.single_event_factor), 6000 / 6300, places=8)


class VietnameseEquityPriceRoundingTests(SimpleTestCase):
    def test_rounds_reconstructed_prices_to_tradable_vietnamese_tick(self):
        self.assertEqual(round_vietnam_equity_price_vnd(Decimal("9994")), Decimal("9990"))
        self.assertEqual(round_vietnam_equity_price_vnd(Decimal("9995")), Decimal("10000"))
        self.assertEqual(round_vietnam_equity_price_vnd(Decimal("38747.1471")), Decimal("38750"))
        self.assertEqual(round_vietnam_equity_price_vnd(Decimal("49690.2577")), Decimal("49700"))
        self.assertEqual(round_vietnam_equity_price_vnd(Decimal("50049")), Decimal("50000"))
        self.assertEqual(round_vietnam_equity_price_vnd(Decimal("50050")), Decimal("50100"))
        self.assertEqual(round_vietnam_equity_price_vnd(Decimal("38747.1471"), "HNXIndex"), Decimal("38700"))

    def test_unadjusted_price_materialization_returns_thousand_vnd_after_tick_rounding(self):
        unadjusted = _divide_price(Decimal("22.99"), Decimal("0.4626661458591981"))

        self.assertEqual(unadjusted, 49.7)


class IntradayStatisticsParamsTests(SimpleTestCase):
    def test_rejects_bulk_intraday_limit(self):
        with self.assertRaisesMessage(ValueError, "limit must be between 1 and 100"):
            IntradayStatisticsParams.from_query({"limit": "1000"})

    def test_accepts_optional_date_and_offset(self):
        params = IntradayStatisticsParams.from_query({"date": "2026-06-02", "offset": "10"})

        self.assertEqual(params.date, "2026-06-02")
        self.assertEqual(params.offset, 10)


class FootprintParamsTests(SimpleTestCase):
    def test_requires_symbol(self):
        with self.assertRaises(ValueError):
            FootprintParams.from_query({})

    def test_defaults_to_1d(self):
        params = FootprintParams.from_query({"symbol": "fpt"})

        self.assertEqual(params.symbol, "FPT")
        self.assertEqual(params.mode, "1d")
        self.assertEqual(params.interval_minutes, 15)
        self.assertEqual(params.sessions, 7)

    def test_accepts_15m_mode_with_three_session_default(self):
        params = FootprintParams.from_query({"symbol": "FPT", "mode": "15m"})

        self.assertEqual(params.mode, "15m")
        self.assertEqual(params.sessions, 3)

    def test_accepts_1d_mode_with_seven_session_default(self):
        params = FootprintParams.from_query({"symbol": "FPT", "mode": "1d"})

        self.assertEqual(params.mode, "1d")
        self.assertEqual(params.sessions, 7)

    def test_rejects_invalid_sessions(self):
        with self.assertRaises(ValueError):
            FootprintParams.from_query({"symbol": "FPT", "sessions": "0"})

    def test_rejects_invalid_interval(self):
        with self.assertRaises(ValueError):
            FootprintParams.from_query({"symbol": "FPT", "interval": "7"})

    def test_rejects_invalid_date(self):
        with self.assertRaisesMessage(ValueError, "date must use YYYY-MM-DD format"):
            FootprintParams.from_query({"symbol": "FPT", "date": "not-a-date"})


class FootprintMathTests(SimpleTestCase):
    def test_detect_price_step_prefers_smallest_common_difference(self):
        self.assertEqual(detect_price_step([23900, 23950, 24000, 24050]), 50)
        self.assertEqual(detect_price_step([75500, 75600, 75700]), 100)

    def test_detect_price_step_ignores_dirty_values(self):
        self.assertEqual(detect_price_step([None, "", "bad", 23900, "23950", 24000]), 50)
        self.assertIsNone(detect_price_step([None, "", "bad", 23900]))

    def test_calculate_value_area_returns_poc_vah_val(self):
        profile = [
            {"price": 100, "total": 10},
            {"price": 101, "total": 50},
            {"price": 102, "total": 30},
            {"price": 103, "total": 10},
        ]

        value_area = calculate_value_area(profile, coverage=0.7)

        self.assertEqual(value_area["poc_price"], 101)
        self.assertEqual(value_area["val"], 101)
        self.assertEqual(value_area["vah"], 102)

    def test_rows_to_bars_groups_cells_and_calculates_poc(self):
        rows = [
            {
                "local_bar_time": "2026-06-02T09:15:00",
                "open_price": Decimal("100"),
                "high_price": Decimal("102"),
                "low_price": Decimal("100"),
                "close_price": Decimal("101"),
                "price": Decimal("100"),
                "buy_volume": Decimal("10"),
                "sell_volume": Decimal("4"),
                "total_volume": Decimal("14"),
            },
            {
                "local_bar_time": "2026-06-02T09:15:00",
                "open_price": Decimal("100"),
                "high_price": Decimal("102"),
                "low_price": Decimal("100"),
                "close_price": Decimal("101"),
                "price": Decimal("101"),
                "buy_volume": Decimal("3"),
                "sell_volume": Decimal("20"),
                "total_volume": Decimal("23"),
            },
        ]

        bars, prices = _rows_to_bars(rows)

        self.assertEqual(prices, [100.0, 101.0])
        self.assertEqual(len(bars), 1)
        bar = bars[0]
        self.assertEqual(bar["time"], "2026-06-02T09:15:00")
        self.assertEqual(bar["buy_volume"], 13.0)
        self.assertEqual(bar["sell_volume"], 24.0)
        self.assertEqual(bar["total_volume"], 37.0)
        self.assertEqual(bar["delta"], -11.0)
        self.assertEqual(bar["poc_price"], 101.0)
        self.assertEqual([cell["price"] for cell in bar["cells"]], [100.0, 101.0])

    def test_build_session_profile_aggregates_bars(self):
        bars = [
            {
                "cells": [
                    {"price": 100.0, "buy": 10.0, "sell": 5.0, "total": 15.0},
                    {"price": 101.0, "buy": 2.0, "sell": 20.0, "total": 22.0},
                ]
            },
            {
                "cells": [
                    {"price": 100.0, "buy": 4.0, "sell": 1.0, "total": 5.0},
                ]
            },
        ]

        profile = _build_session_profile(bars)

        self.assertEqual(profile["buy_volume"], 16.0)
        self.assertEqual(profile["sell_volume"], 26.0)
        self.assertEqual(profile["total_volume"], 42.0)
        self.assertEqual(profile["delta"], -10.0)
        self.assertEqual(profile["poc_price"], 101.0)
        self.assertEqual(profile["vah"], 101.0)
        self.assertEqual(profile["val"], 100.0)

    def test_fetch_footprint_returns_empty_response_without_latest_date(self):
        params = FootprintParams(symbol="FPT")

        with patch("clawdata.footprint_queries._fetch_session_dates", return_value=[]):
            payload = fetch_footprint(params)

        self.assertEqual(payload["symbol"], "FPT")
        self.assertIsNone(payload["date"])
        self.assertEqual(payload["mode"], "1d")
        self.assertEqual(payload["interval_minutes"], 15)
        self.assertEqual(payload["sessions"], 7)
        self.assertIsNone(payload["price_step"])
        self.assertEqual(payload["bars"], [])
        self.assertIsNone(payload["session_profile"])

    def test_interval_query_uses_stable_tick_order_for_ohlc(self):
        class FakeCursor:
            description = []

            def __init__(self):
                self.sql = ""

            def execute(self, sql, params):
                self.sql = sql

            def fetchall(self):
                return []

        cursor = FakeCursor()

        _fetch_interval_bars(cursor, "FPT", ["2026-06-05"], 15)

        self.assertIn("ORDER BY trunc_time ASC, ingest_sequence ASC NULLS LAST", cursor.sql)
        self.assertIn("ORDER BY trunc_time DESC, ingest_sequence DESC NULLS LAST", cursor.sql)


class MacroHeatmapParamsTests(SimpleTestCase):
    def test_defaults_to_latest_complete_period(self):
        params = MacroHeatmapParams.from_query({})

        self.assertEqual(params.period, "latest_complete")

    def test_normalizes_month_period_to_first_day(self):
        params = MacroHeatmapParams.from_query({"period": "2026-04"})

        self.assertEqual(params.period, "2026-04-01")

    def test_accepts_full_date_period(self):
        params = MacroHeatmapParams.from_query({"period": "2026-04-01"})

        self.assertEqual(params.period, "2026-04-01")

    def test_rejects_invalid_period(self):
        with self.assertRaisesMessage(ValueError, "period must be"):
            MacroHeatmapParams.from_query({"period": "2026"})

    def test_macro_groups_replace_stale_one_year_rate_with_fx_sell_rates(self):
        fields = [field for group in MACRO_GROUPS for field, _, _ in group["fields"]]

        self.assertNotIn("term_1y", fields)
        self.assertIn("fx_ban_vnd_usd_vcb", fields)
        self.assertIn("fx_ban_vnd_usd_free_market", fields)
        self.assertIn("fx_ban_vnd_usd_vcb", FACT_FIELD_METRICS)
        self.assertIn("fx_ban_vnd_usd_free_market", FACT_FIELD_METRICS)


class FinancialReportParamsTests(SimpleTestCase):
    def test_requires_ticker(self):
        with self.assertRaisesMessage(ValueError, "ticker is required"):
            FinancialReportParams.from_query({"type": "BCTT"})

    def test_maps_quarterly_term_type(self):
        params = FinancialReportParams.from_query({"ticker": "aaa", "type": "BCTT", "term_type": "2"})

        self.assertEqual(params.ticker, "AAA")
        self.assertEqual(params.report_type, "BCTT")
        self.assertEqual(params.frequency, "quarter")
        self.assertEqual(params.term_type, 2)

    def test_rejects_bulk_financial_limit(self):
        with self.assertRaisesMessage(ValueError, "limit must be between 1 and 12"):
            FinancialReportParams.from_query({"ticker": "AAA", "limit": "100"})

    def test_rejects_unknown_report_type(self):
        with self.assertRaisesMessage(ValueError, "unsupported report type"):
            FinancialReportParams.from_query({"ticker": "AAA", "type": "UNKNOWN"})

    def test_rejects_non_numeric_term_type(self):
        with self.assertRaisesMessage(ValueError, "term_type must be an integer"):
            FinancialReportParams.from_query({"ticker": "AAA", "type": "CDKT", "term_type": "abc"})

    def test_rejects_out_of_range_term_type(self):
        with self.assertRaisesMessage(ValueError, "term_type must be 1 or 2"):
            FinancialReportParams.from_query({"ticker": "AAA", "type": "CDKT", "term_type": "5"})

class FinancialFieldRegistryTests(SimpleTestCase):
    def test_normalize_field_code_lowercases_and_strips(self):
        self.assertEqual(normalize_field_code(" bsI141 "), "bsi141")
        self.assertEqual(normalize_field_code("otherAssetBank"), "otherassetbank")
        self.assertEqual(normalize_field_code(None), "")

    def test_build_registry_from_rows_uses_translation_columns(self):
        rows = [
            {
                "field_code": "bsI141",
                "label_vi": "Tài sản bảo hiểm",
                "label_en": "Insurance assets",
                "label_zh_cn": "保险资产",
                "label_zh_tw": "保險資產",
                "verification_status": "verified",
            }
        ]

        registry = build_registry_from_rows(rows)

        self.assertEqual(registry["bsi141"]["vi"], "Tài sản bảo hiểm")
        self.assertEqual(registry["bsi141"]["en"], "Insurance assets")
        self.assertEqual(registry["bsi141"]["zh_cn"], "保险资产")
        self.assertEqual(registry["bsi141"]["zh_tw"], "保險資產")
        self.assertEqual(registry["bsi141"]["verification_status"], "verified")

    def test_build_registry_skips_inactive_rows(self):
        rows = [
            {
                "field_code": "isa3",
                "label_vi": "Doanh thu thuần",
                "label_en": "Net revenue",
                "label_zh_cn": "净收入",
                "label_zh_tw": "淨收入",
                "verification_status": "verified",
                "is_active": False,
            }
        ]

        registry = build_registry_from_rows(rows)

        self.assertNotIn("isa3", registry)


class FinancialFieldRegistrySyncTests(SimpleTestCase):
    def test_build_translation_records_requires_vietnamese_label(self):
        seed = {
            "isa3": {
                "en": "Net revenue",
                "zh_cn": "净收入",
                "zh_tw": "淨收入",
            }
        }

        with self.assertRaisesMessage(ValueError, "missing vi label for isa3"):
            build_translation_records(seed)

    def test_build_translation_records_maps_ratio_to_stmt_type_ratios(self):
        seed = {
            "roe": {
                "vi": "ROE",
                "en": "ROE",
                "zh_cn": "净资产收益率",
                "zh_tw": "股東權益報酬率",
            }
        }

        records = build_translation_records(seed)

        self.assertEqual(records[0]["stmt_type"], "ratios")
        self.assertEqual(records[0]["field_code"], "roe")
        self.assertEqual(records[0]["label_vi"], "ROE")


class FinancialFieldRegistryAuditTests(SimpleTestCase):
    def test_find_missing_catalog_codes_normalizes_case(self):
        catalog = [
            {"stmt_type": "balance_sheet", "field_code": "bsI141", "row_count": 10},
            {"stmt_type": "income_statement", "field_code": "isa3", "row_count": 20},
        ]
        registry = {"bsi141": {"vi": "Tài sản bảo hiểm"}}

        missing = find_missing_catalog_codes(catalog, registry)

        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0]["field_code"], "isa3")


class FinancialFieldLayoutSyncTests(SimpleTestCase):
    def test_build_layout_records_normalizes_field_code(self):
        records = build_layout_records([
            {
                "stmt_type": "balance_sheet",
                "financial_schema": "all",
                "field_code": " BSA53 ",
                "display_order": 53,
            }
        ])

        self.assertEqual(records[0]["field_code"], "bsa53")
        self.assertEqual(records[0]["section"], "universal")
        self.assertEqual(records[0]["indent_level"], 0)


class FinancialReportResponseTests(SimpleTestCase):
    def assertCanonicalField(self, item):
        self.assertIn("field_code", item)
        self.assertIn("label", item)
        self.assertIn("label_en", item)
        self.assertIn("label_cn", item)
        self.assertIn("label_tw", item)
        self.assertIn("unit", item)
        self.assertIn("source_table", item)
        self.assertIn("section", item)
        self.assertIn("display_order", item)
        self.assertIn("verified_status", item)
        self.assertNotIn("report_norm_id", item)
        for key in item:
            self.assertFalse(key.startswith("norm_"), key)

    def test_builds_statement_report_from_canonical_eav_rows(self):
        payload = build_financial_report_response(
            "AAA",
            "KQKD",
            [
                {
                    "year": 2026,
                    "period": 1,
                    "field_code": "isa3",
                    "value": Decimal("1000000000"),
                    "label": "Doanh thu thuần",
                    "unit_note": "raw_vnd_except_per_share_fields",
                    "is_key_field": True,
                },
                {
                    "year": 2026,
                    "period": 1,
                    "field_code": "isa22",
                    "value": Decimal("120000000"),
                    "label": "LNST cổ đông công ty mẹ",
                    "unit_note": "raw_vnd_except_per_share_fields",
                    "is_key_field": True,
                },
            ],
            term_type=2,
            financial_schema="banking",
        )

        self.assertEqual(len(payload), 1)
        report = payload[0]
        self.assertEqual(report["ticker"], "AAA")
        self.assertEqual(report["report_type"], "KQKD")
        self.assertEqual(report["period"], "Q1")
        self.assertEqual(report["unit"], 1)
        self.assertCanonicalField(report["values"][0])
        self.assertEqual(report["values"][0]["field_code"], "isa3")
        self.assertEqual(report["values"][0]["label"], "Doanh thu thuần về hoạt động kinh doanh")
        self.assertEqual(report["values"][0]["unit"], "VND")
        self.assertEqual(report["values"][0]["source_table"], "stock_statements")
        self.assertEqual(report["values"][0]["section"], "universal")
        self.assertEqual(report["values"][0]["value1"], 1000000000.0)

    def test_statement_report_filters_incompatible_prefixes(self):
        payload = build_financial_report_response(
            "AAA",
            "KQKD",
            [
                {"year": 2026, "period": 1, "field_code": "cfa2", "value": Decimal("999"), "label": "Wrong"},
                {"year": 2026, "period": 1, "field_code": "isa3", "value": Decimal("100"), "label": "Right"},
            ],
            term_type=2,
            financial_schema="banking",
        )

        self.assertEqual([item["field_code"] for item in payload[0]["values"]], ["isa3"])

    def test_statement_report_filters_fields_not_present_in_verified_mapping_file(self):
        payload = build_financial_report_response(
            "AAA",
            "CDKT",
            [
                {"year": 2026, "period": 1, "field_code": "bsa159", "value": Decimal("1"), "label": "Unverified"},
                {"year": 2026, "period": 1, "field_code": "bsa53", "value": Decimal("2"), "label": "Verified"},
            ],
            term_type=2,
        )

        self.assertEqual([item["field_code"] for item in payload[0]["values"]], ["bsa53"])
        self.assertEqual(payload[0]["values"][0]["verified_status"], "verified")

    def test_statement_report_orders_universal_fields_before_auxiliary_fields(self):
        payload = build_financial_report_response(
            "AAA",
            "KQKD",
            [
                {"year": 2026, "period": 1, "field_code": "ebit", "value": Decimal("1"), "label": "EBIT"},
                {"year": 2026, "period": 1, "field_code": "isa1", "value": Decimal("2"), "label": "ISA"},
                {"year": 2026, "period": 1, "field_code": "isb25", "value": Decimal("3"), "label": "ISB"},
            ],
            term_type=2,
            financial_schema="banking",
        )

        self.assertEqual([item["field_code"] for item in payload[0]["values"]], ["isa1", "isb25", "ebit"])

    def test_detects_financial_schema_from_icb_codes(self):
        self.assertEqual(detect_financial_schema("8355", "8350"), "banking")
        self.assertEqual(detect_financial_schema("8777", "8770"), "securities")
        self.assertEqual(detect_financial_schema("8575", "8570"), "insurance")
        self.assertEqual(detect_financial_schema("1353", "1350"), "corporate")

    def test_statement_report_filters_fields_by_financial_schema(self):
        rows = [
            {"year": 2026, "period": 1, "field_code": "isa1", "value": Decimal("1"), "label": "Universal"},
            {"year": 2026, "period": 1, "field_code": "isb25", "value": Decimal("2"), "label": "Banking"},
            {"year": 2026, "period": 1, "field_code": "isi51", "value": Decimal("3"), "label": "Insurance"},
            {"year": 2026, "period": 1, "field_code": "iss42", "value": Decimal("4"), "label": "Securities"},
        ]

        banking = build_financial_report_response("BID", "KQKD", rows, term_type=2, financial_schema="banking")
        securities = build_financial_report_response("SSI", "KQKD", rows, term_type=2, financial_schema="securities")
        insurance = build_financial_report_response("BVH", "KQKD", rows, term_type=2, financial_schema="insurance")
        corporate = build_financial_report_response("FPT", "KQKD", rows, term_type=2, financial_schema="corporate")

        self.assertEqual([item["field_code"] for item in banking[0]["values"]], ["isa1", "isb25"])
        self.assertEqual([item["field_code"] for item in securities[0]["values"]], ["isa1", "iss42"])
        self.assertEqual([item["field_code"] for item in insurance[0]["values"]], ["isa1", "isi51"])
        self.assertEqual([item["field_code"] for item in corporate[0]["values"]], ["isa1"])
        self.assertEqual(banking[0]["financial_schema"], "banking")

    def test_statement_report_uses_verified_registry_label_when_catalog_label_missing(self):
        payload = build_financial_report_response(
            "BID",
            "KQKD",
            [
                {"year": 2026, "period": 1, "field_code": "isb27", "value": Decimal("1"), "label": None},
                {"year": 2026, "period": 1, "field_code": "isa22", "value": Decimal("2"), "label": None},
            ],
            term_type=2,
            financial_schema="banking",
        )

        values = {item["field_code"]: item for item in payload[0]["values"]}
        self.assertEqual(values["isb27"]["label"], "Thu nhập lãi thuần")
        self.assertEqual(values["isa22"]["label"], "Lợi nhuận sau thuế của cổ đông công ty mẹ")
        self.assertNotIn("stock_ratios", values["isa22"]["label"])

    def test_statement_report_includes_multilingual_labels(self):
        payload = build_financial_report_response(
            "AAA",
            "CDKT",
            [
                {
                    "year": 2026,
                    "period": 1,
                    "field_code": "bsa4",
                    "value": Decimal("100"),
                    "label": "TĐ Tiền",
                    "unit_note": "raw_vnd",
                }
            ],
            term_type=2,
        )
        item = payload[0]["values"][0]
        self.assertEqual(item["label"], "Các khoản tương đương tiền")
        self.assertEqual(item["label_en"], "Cash equivalents")
        self.assertEqual(item["label_cn"], "现金等价物")
        self.assertEqual(item["label_tw"], "現金等價物")

    def test_builds_ratio_report_from_wide_stock_ratio_row(self):
        payload = build_ratio_report_response(
            "AAA",
            [
                {
                    "year": 2026,
                    "period": 1,
                    "revenue": Decimal("1000000000"),
                    "net_income": Decimal("120000000"),
                    "roe": Decimal("0.1234"),
                    "pe": Decimal("8.5"),
                    "market_cap": Decimal("2768011391900"),
                }
            ],
            term_type=2,
        )

        self.assertEqual(len(payload), 1)
        report = payload[0]
        self.assertEqual(report["report_type"], "CSTC")
        self.assertEqual(report["period"], "Q1")
        values = {item["field_code"]: item for item in report["values"]}
        self.assertCanonicalField(values["roe"])
        self.assertEqual(values["roe"]["value"], 12.34)
        self.assertEqual(values["roe"]["unit"], "%")
        self.assertEqual(values["roe"]["source_table"], "stock_ratios")
        self.assertEqual(values["pe"]["value"], 8.5)
        self.assertEqual(values["market_cap"]["unit"], "VND")

    def test_groups_bctt_by_year_and_period(self):
        kqkd = build_financial_report_response(
            "AAA",
            "KQKD",
            [{"year": 2026, "period": 1, "field_code": "isa3", "value": Decimal("1"), "label": "Doanh thu"}],
            term_type=2,
        )
        cdkt = build_financial_report_response(
            "AAA",
            "CDKT",
            [{"year": 2026, "period": 1, "field_code": "bsa53", "value": Decimal("2"), "label": "Tổng tài sản"}],
            term_type=2,
        )
        cstc = build_ratio_report_response(
            "AAA",
            [{"year": 2026, "period": 1, "roe": Decimal("0.1")}],
            term_type=2,
        )

        payload = build_bctt_summary_response("AAA", {"KQKD": kqkd, "CDKT": cdkt, "CSTC": cstc})

        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["year"], 2026)
        self.assertEqual(payload[0]["period"], "Q1")
        self.assertEqual(set(payload[0]["reports"].keys()), {"KQKD", "CDKT", "CSTC"})


class ApiSessionGateMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @override_settings(API_SESSION_GATE_ENABLED=True, DEBUG=False)
    def test_issues_session_token_for_bootstrap_endpoint(self):
        middleware = ApiSessionGateMiddleware(lambda request: JsonResponse({"ok": True}))
        request = self.factory.get("/api/v1/core/health/")

        response = middleware(request)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.cookies.get("tw_api_session").value)

    @override_settings(API_SESSION_GATE_ENABLED=True, DEBUG=False)
    def test_rejects_api_request_without_session_token(self):
        middleware = ApiSessionGateMiddleware(lambda request: JsonResponse({"ok": True}))
        request = self.factory.get("/api/v1/stocks/overview/")

        response = middleware(request)

        self.assertEqual(response.status_code, 403)
        payload = json.loads(response.content.decode("utf-8"))
        self.assertEqual(payload["error"]["code"], "api_session_required")


class HealthScoringPercentileTests(SimpleTestCase):
    """Tests for percentile calculation logic."""

    def test_percentile_of_highest_value_is_100(self):
        from clawdata.health_scoring import _compute_percentile

        result = _compute_percentile(10.0, [1.0, 5.0, 7.0, 10.0], is_inverse=False)
        self.assertEqual(result, 100.0)

    def test_percentile_of_lowest_value_is_0(self):
        from clawdata.health_scoring import _compute_percentile

        result = _compute_percentile(1.0, [1.0, 5.0, 7.0, 10.0], is_inverse=False)
        self.assertEqual(result, 0.0)

    def test_percentile_of_median_value(self):
        from clawdata.health_scoring import _compute_percentile

        result = _compute_percentile(5.0, [1.0, 5.0, 7.0, 10.0], is_inverse=False)
        self.assertAlmostEqual(result, 33.3333, places=2)

    def test_inverse_percentile_highest_is_0(self):
        from clawdata.health_scoring import _compute_percentile

        # For inverse metrics, highest value is worst (percentile 0)
        result = _compute_percentile(10.0, [1.0, 5.0, 7.0, 10.0], is_inverse=True)
        self.assertEqual(result, 0.0)

    def test_inverse_percentile_lowest_is_100(self):
        from clawdata.health_scoring import _compute_percentile

        # For inverse metrics, lowest value is best (percentile 100)
        result = _compute_percentile(1.0, [1.0, 5.0, 7.0, 10.0], is_inverse=True)
        self.assertEqual(result, 100.0)

    def test_single_peer_returns_50(self):
        from clawdata.health_scoring import _compute_percentile

        result = _compute_percentile(5.0, [5.0], is_inverse=False)
        self.assertEqual(result, 50.0)

    def test_empty_peers_returns_none(self):
        from clawdata.health_scoring import _compute_percentile

        result = _compute_percentile(5.0, [], is_inverse=False)
        self.assertIsNone(result)


class HealthScoringScoreConversionTests(SimpleTestCase):
    """Tests for percentile-to-score mapping."""

    def test_0_percentile_maps_to_0_5(self):
        from clawdata.health_scoring import _percentile_to_score

        self.assertEqual(_percentile_to_score(0), 0.5)

    def test_100_percentile_maps_to_5_0(self):
        from clawdata.health_scoring import _percentile_to_score

        self.assertEqual(_percentile_to_score(100), 5.0)

    def test_50_percentile_maps_to_2_75(self):
        from clawdata.health_scoring import _percentile_to_score

        self.assertEqual(_percentile_to_score(50), 2.75)

    def test_none_returns_none(self):
        from clawdata.health_scoring import _percentile_to_score

        self.assertIsNone(_percentile_to_score(None))


class HealthScoringProfileTests(SimpleTestCase):
    """Tests for scoring profile weight loading."""

    def test_banking_weights_sum_to_100(self):
        from clawdata.health_scoring import _get_profile_weights

        weights = _get_profile_weights('banking')
        self.assertEqual(sum(weights.values()), 100)

    def test_corporate_weights_sum_to_100(self):
        from clawdata.health_scoring import _get_profile_weights

        weights = _get_profile_weights('corporate')
        self.assertEqual(sum(weights.values()), 100)

    def test_securities_weights_sum_to_100(self):
        from clawdata.health_scoring import _get_profile_weights

        weights = _get_profile_weights('securities')
        self.assertEqual(sum(weights.values()), 100)

    def test_insurance_weights_sum_to_100(self):
        from clawdata.health_scoring import _get_profile_weights

        weights = _get_profile_weights('insurance')
        self.assertEqual(sum(weights.values()), 100)

    def test_banking_leverage_weight_is_highest(self):
        from clawdata.health_scoring import _get_profile_weights

        weights = _get_profile_weights('banking')
        self.assertEqual(weights['leverage'], 30)
        self.assertTrue(
            weights['leverage'] >= max(weights['profitability'], weights['growth'], weights['valuation']),
        )

    def test_all_five_pillars_present(self):
        from clawdata.health_scoring import _get_profile_weights, PILLAR_KEYS

        weights = _get_profile_weights('corporate')
        for pillar in PILLAR_KEYS:
            self.assertIn(pillar, weights)

    def test_van_tai_profile_exists_and_sums_100(self):
        from clawdata.health_scoring import _SCORING_PROFILES, _get_profile_weights

        self.assertIn('van_tai', _SCORING_PROFILES)
        self.assertEqual(sum(_get_profile_weights('van_tai').values()), 100)

    def test_quy_dau_tu_profile_exists_and_sums_100(self):
        from clawdata.health_scoring import _SCORING_PROFILES, _get_profile_weights

        self.assertIn('quy_dau_tu', _SCORING_PROFILES)
        self.assertEqual(sum(_get_profile_weights('quy_dau_tu').values()), 100)

    def test_van_tai_and_quy_dau_tu_mapped_from_l3(self):
        from clawdata.health_scoring import ICB_L3_TO_PROFILE

        self.assertEqual(ICB_L3_TO_PROFILE.get('van tai'), 'van_tai')
        self.assertEqual(ICB_L3_TO_PROFILE.get('quy dau tu'), 'quy_dau_tu')

    def test_all_profiles_sum_to_100(self):
        from clawdata.health_scoring import _SCORING_PROFILES, _get_profile_weights

        for key in _SCORING_PROFILES:
            if key.startswith('_'):
                continue
            self.assertEqual(
                sum(_get_profile_weights(key).values()), 100,
                f'{key} pillar weights do not sum to 100',
            )


class HealthScoringSchemaDetectionTests(SimpleTestCase):
    """Tests for ICB-based industry schema detection."""

    def test_detects_banking_schema(self):
        from clawdata.health_scoring import _detect_financial_schema

        self.assertEqual(_detect_financial_schema('8355', '8350'), 'banking')

    def test_detects_securities_schema(self):
        from clawdata.health_scoring import _detect_financial_schema

        self.assertEqual(_detect_financial_schema('8777', '8770'), 'securities')

    def test_detects_insurance_schema(self):
        from clawdata.health_scoring import _detect_financial_schema

        self.assertEqual(_detect_financial_schema('8575', '8570'), 'insurance')

    def test_detects_corporate_schema(self):
        from clawdata.health_scoring import _detect_financial_schema

        self.assertEqual(_detect_financial_schema('1353', '1350'), 'corporate')

    def test_fallback_to_corporate_for_unknown_icb(self):
        from clawdata.health_scoring import _detect_financial_schema

        self.assertEqual(_detect_financial_schema('9999', None), 'corporate')


class HealthScoringInverseMetricsTests(SimpleTestCase):
    """Tests for inverse metric handling."""

    def _inverse_by_field(self):
        """Map field -> inverse flag as declared across all v2 profiles."""
        from clawdata.health_scoring import _SCORING_PROFILES, PILLAR_KEYS
        result = {}
        for key, profile in _SCORING_PROFILES.items():
            if key.startswith('_'):
                continue
            for pillar in PILLAR_KEYS:
                pd = profile.get('pillars', {}).get(pillar)
                if not pd:
                    continue
                for m in pd.get('metrics', []):
                    result[m['field']] = bool(m.get('inverse'))
        return result

    def test_debt_equity_is_inverse(self):
        self.assertTrue(self._inverse_by_field().get('debt_equity'))

    def test_pe_is_inverse(self):
        self.assertTrue(self._inverse_by_field().get('pe'))

    def test_roe_is_not_inverse(self):
        self.assertFalse(self._inverse_by_field().get('roe'))

    def test_inverse_scoring_lower_is_better(self):
        from clawdata.health_scoring import _compute_percentile, _percentile_to_score

        # For D/E ratio: lower is better
        low_de = _compute_percentile(0.5, [0.5, 1.0, 2.0, 3.0], is_inverse=True)
        high_de = _compute_percentile(3.0, [0.5, 1.0, 2.0, 3.0], is_inverse=True)

        low_score = _percentile_to_score(low_de)
        high_score = _percentile_to_score(high_de)

        self.assertGreater(low_score, high_score)


class HealthScoringResponseShapeTests(SimpleTestCase):
    """Tests for the API response structure."""

    def test_build_health_score_response_has_expected_keys(self):
        from clawdata.health_scoring import (
            HealthScoreResult,
            MetricScore,
            PillarResult,
            build_health_score_response,
        )

        pillars = {}
        for pillar_name in ('profitability', 'growth', 'leverage', 'efficiency', 'valuation'):
            pillars[pillar_name] = PillarResult(
                pillar=pillar_name,
                score=3.0,
                previous_score=2.5,
                weight=20,
                metric_count=3,
                metrics_available=2,
                metrics=[
                    MetricScore(
                        metric_name='roe',
                        field_name='roe',
                        current_value=0.15,
                        previous_value=0.12,
                        percentile=65.0,
                        score=3.43,
                        previous_score=2.92,
                        weight=0.333,
                        is_inverse=False,
                    ),
                ],
            )

        result = HealthScoreResult(
            ticker='FPT',
            year=2026,
            period='Q1',
            financial_schema='corporate',
            industry_name='Technology',
            icb_code='9537',
            health_score=3.25,
            previous_health_score=2.80,
            confidence_level='HIGH',
            pillar_count=5,
            avg_metric_coverage=0.75,
            pillars=pillars,
            industry_rank=3,
            industry_total=15,
        )

        response = build_health_score_response(result)

        # Top-level keys
        self.assertIn('available', response)
        self.assertIn('industry', response)
        self.assertIn('current', response)
        self.assertIn('previous', response)
        self.assertIn('delta_vs_previous', response)
        self.assertIn('industry_rank', response)
        self.assertIn('pillar_details', response)
        self.assertIn('pillar_weights', response)

        self.assertTrue(response['available'])

        # Current snapshot
        current = response['current']
        self.assertEqual(current['year'], 2026)
        self.assertEqual(current['period'], 'Q1')
        self.assertEqual(current['health_score'], 3.25)
        self.assertEqual(current['confidence_level'], 'HIGH')
        self.assertIn('pillars', current)

        # All 5 pillars present
        for pillar_name in ('profitability', 'growth', 'leverage', 'efficiency', 'valuation'):
            self.assertIn(pillar_name, current['pillars'])
            self.assertEqual(current['pillars'][pillar_name], 3.0)

        # Industry rank
        self.assertEqual(response['industry_rank']['rank'], 3)
        self.assertEqual(response['industry_rank']['total'], 15)

        # Delta
        self.assertEqual(response['delta_vs_previous'], 0.45)

        # Pillar details have metrics
        for pillar_name in ('profitability', 'growth', 'leverage', 'efficiency', 'valuation'):
            detail = response['pillar_details'][pillar_name]
            self.assertIn('score', detail)
            self.assertIn('metrics', detail)
            self.assertTrue(len(detail['metrics']) > 0)

    def test_response_unavailable_when_no_score(self):
        from clawdata.health_scoring import (
            HealthScoreResult,
            PillarResult,
            build_health_score_response,
        )

        pillars = {}
        for pillar_name in ('profitability', 'growth', 'leverage', 'efficiency', 'valuation'):
            pillars[pillar_name] = PillarResult(
                pillar=pillar_name,
                score=None,
                previous_score=None,
                weight=20,
                metric_count=0,
                metrics_available=0,
            )

        result = HealthScoreResult(
            ticker='XXX',
            year=2026,
            period='Q1',
            financial_schema='corporate',
            industry_name=None,
            icb_code=None,
            health_score=None,
            previous_health_score=None,
            confidence_level='LOW',
            pillar_count=0,
            avg_metric_coverage=0,
            pillars=pillars,
            industry_rank=None,
            industry_total=None,
        )

        response = build_health_score_response(result)

        self.assertFalse(response['available'])
        self.assertIsNone(response['current']['health_score'])
        self.assertIsNone(response['industry_rank'])


class HealthScoringConfidenceTests(SimpleTestCase):
    """Tests for confidence level calculation logic."""

    def test_high_confidence_thresholds(self):
        from clawdata.health_scoring import (
            MIN_PILLARS_HIGH,
            MIN_AVG_METRICS_HIGH,
        )

        self.assertEqual(MIN_PILLARS_HIGH, 4)
        self.assertEqual(MIN_AVG_METRICS_HIGH, 0.6)

    def test_medium_confidence_thresholds(self):
        from clawdata.health_scoring import (
            MIN_PILLARS_MEDIUM,
            MIN_AVG_METRICS_MEDIUM,
        )

        self.assertEqual(MIN_PILLARS_MEDIUM, 3)
        self.assertEqual(MIN_AVG_METRICS_MEDIUM, 0.4)

    def test_score_clamp_at_0_5_minimum(self):
        from clawdata.health_scoring import _percentile_to_score

        score = _percentile_to_score(0)
        self.assertGreaterEqual(score, 0.5)

    def test_score_clamp_at_5_0_maximum(self):
        from clawdata.health_scoring import _percentile_to_score

        score = _percentile_to_score(100)
        self.assertLessEqual(score, 5.0)


class FundamentalMetricsTests(SimpleTestCase):
    def test_metric_map_has_core_metrics_with_sources(self):
        from clawdata.queries import FUNDAMENTAL_METRICS
        assert FUNDAMENTAL_METRICS['revenue'].company_col == 'rat.revenue'
        assert FUNDAMENTAL_METRICS['revenue'].scale == 1e-9
        assert FUNDAMENTAL_METRICS['revenue'].industry_col is None
        assert FUNDAMENTAL_METRICS['roe'].industry_col == 'icb.roe'
        assert FUNDAMENTAL_METRICS['roe'].scale == 100.0
        assert FUNDAMENTAL_METRICS['fcf'].company_col is None
        assert FUNDAMENTAL_METRICS['payout_ratio'].company_col is None
        assert FUNDAMENTAL_METRICS['cash_cycle'].company_col is None

    def test_fundamental_params_defaults_to_annual(self):
        from clawdata.queries import FundamentalParams
        p = FundamentalParams.from_query({})
        assert p.frequency == 'annual'

    def test_fundamental_params_rejects_bad_freq(self):
        from clawdata.queries import FundamentalParams
        p = FundamentalParams.from_query({'freq': 'weekly'})
        assert p.frequency == 'annual'

    def test_fundamental_params_accepts_quarter(self):
        from clawdata.queries import FundamentalParams
        p = FundamentalParams.from_query({'freq': 'quarter'})
        assert p.frequency == 'quarter'


class FundamentalSqlTests(SimpleTestCase):
    def test_sql_joins_all_four_sources(self):
        from clawdata.queries import _build_fundamental_sql, FundamentalParams
        sql = _build_fundamental_sql(FundamentalParams(frequency='annual'))
        assert 'equity_ratios.stock_ratios' in sql
        assert 'equity_ratios.icb_ratios' in sql
        assert 'equity_core.stock_statements' in sql
        assert "field_code IN ('cfa18','cfa23')" in sql
        assert 'tradingweb_events.corporate_action_normalized' in sql
        assert "action_type = 'cash_dividend'" in sql
        assert 'frequency' in sql

    def test_sql_uses_annual_l3_join_on_year(self):
        from clawdata.queries import _build_fundamental_sql, FundamentalParams
        sql = _build_fundamental_sql(FundamentalParams(frequency='annual'))
        assert 'icb.icb_code = %(l3_code)s' in sql
        assert 'LEFT JOIN industry i ON i.year = c.year' in sql


class FundamentalBuilderTests(SimpleTestCase):
    def _rows(self):
        return [
            {
                'year': 2023, 'revenue': 5_000_000_000_000.0, 'net_income': 1_000_000_000_000.0,
                'roe': 0.25, 'roa': 0.10, 'roic': 0.18, 'pe': 12.0, 'pb': 1.5, 'ev_ebitda': 8.0,
                'peg': 1.1, 'eps': 4000.0, 'market_cap': 40_000_000_000_000.0,
                'shares_out': 1_329_000_000.0, 'equity': 27_000_000_000_000.0,
                'revenue_growth': 0.10, 'gross_margin': 0.15, 'ebit_margin': 0.12, 'net_margin': 0.20,
                'interest_coverage': 100.0, 'debt_equity': 0.05, 'financial_leverage': 1.3,
                'current_ratio': 15.0, 'quick_ratio': 12.0,
                'receivables_days': 339.0, 'inventory_days': 109.0, 'payables_days': 50.0,
                'asset_turnover': 0.16, 'fa_turnover': 2.0,
                'nim': None, 'npl_ratio': None, 'casa': None, 'cost_to_income': None,
                'loan_deposit': None, 'credit_growth': None, 'car': None,
                'ind_roe': 0.21, 'ind_roa': None, 'ind_roic': 0.17, 'ind_pe': 13.0, 'ind_pb': 1.2,
                'ind_ev_ebitda': 9.0, 'ind_revenue_growth': 0.06, 'ind_gross_margin': 0.09,
                'ind_ebit_margin': 0.08, 'ind_net_margin': 0.28, 'ind_debt_equity': 0.57,
                'ind_current_ratio': 2.2, 'ind_receivables_days': 102.0, 'ind_inventory_days': 92.0,
                'ind_asset_turnover': 0.54, 'ind_nim': None, 'ind_npl_ratio': None, 'ind_casa': None,
                'ind_cost_to_income': None, 'ind_loan_deposit': None, 'ind_credit_growth': None,
                'fcf_value': 31_000_000_000.0, 'dps': 4186.0,
            },
            {
                'year': 2024, 'revenue': 5_500_000_000_000.0, 'net_income': 1_100_000_000_000.0,
                'roe': 0.2644, 'roa': None, 'roic': None, 'pe': None, 'pb': None, 'ev_ebitda': None,
                'peg': None, 'eps': None, 'market_cap': None, 'shares_out': 1_329_000_000.0,
                'equity': None, 'revenue_growth': None, 'gross_margin': None, 'ebit_margin': None,
                'net_margin': None, 'interest_coverage': None, 'debt_equity': None,
                'financial_leverage': None, 'current_ratio': None, 'quick_ratio': None,
                'receivables_days': None, 'inventory_days': None, 'payables_days': None,
                'asset_turnover': None, 'fa_turnover': None,
                'nim': None, 'npl_ratio': None, 'casa': None, 'cost_to_income': None,
                'loan_deposit': None, 'credit_growth': None, 'car': None,
                'ind_roe': 0.249, 'ind_roa': None, 'ind_roic': None, 'ind_pe': None, 'ind_pb': None,
                'ind_ev_ebitda': None, 'ind_revenue_growth': None, 'ind_gross_margin': None,
                'ind_ebit_margin': None, 'ind_net_margin': None, 'ind_debt_equity': None,
                'ind_current_ratio': None, 'ind_receivables_days': None, 'ind_inventory_days': None,
                'ind_asset_turnover': None, 'ind_nim': None, 'ind_npl_ratio': None, 'ind_casa': None,
                'ind_cost_to_income': None, 'ind_loan_deposit': None, 'ind_credit_growth': None,
                'fcf_value': None, 'dps': 5035.0,
            },
        ]

    def test_builds_years_and_scaled_company_series(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'Công nghiệp nặng'},
                                          self._rows(), [])
        assert resp['years'] == [2023, 2024]
        assert resp['metrics']['revenue']['company'] == [5000.0, 5500.0]
        assert resp['metrics']['roe']['company'][0] == 25.0
        assert round(resp['metrics']['roe']['company'][1], 2) == 26.44
        assert resp['metrics']['roe']['industry'][0] == 21.0

    def test_latest_is_most_recent_non_null(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        assert resp['metrics']['roa']['latest'] == 10.0

    def test_derived_fcf_payout_cash_cycle(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        assert resp['metrics']['fcf']['company'][0] == 31.0
        expected_payout = 4186.0 * 1_329_000_000.0 / 1_000_000_000_000.0 * 100
        assert round(resp['metrics']['payout_ratio']['company'][0], 2) == round(expected_payout, 2)
        assert resp['metrics']['cash_cycle']['company'][0] == 398.0

    def test_dividend_yield_derived_from_dps_and_price(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        price = 40_000_000_000_000.0 / 1_329_000_000.0
        expected = 4186.0 / price * 100
        assert round(resp['metrics']['dividend_yield']['company'][0], 2) == round(expected, 2)

    def test_cagr_only_for_volume_metrics(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        assert resp['metrics']['revenue']['cagr'] is not None
        assert resp['metrics']['roe']['cagr'] is None

    def test_quarter_series_does_not_mislabel_observation_growth_as_cagr(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('quarter'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        assert resp['metrics']['revenue']['cagr'] is None

    def test_drops_all_null_metrics(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        assert 'nim' not in resp['metrics']
        assert resp['schema'] == 'corporate'

    def test_empty_rows_returns_empty_payload(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('XXX', FundamentalParams('annual'), None, [], [])
        assert resp['years'] == []
        assert resp['metrics'] == {}
        assert resp['industry'] is None


class FundamentalUrlTests(SimpleTestCase):
    def test_fundamental_route_resolves(self):
        from django.urls import reverse
        url = reverse('claw-fundamental', kwargs={'ticker': 'VEA'})
        assert url.endswith('/companies/VEA/fundamental/')


class MarketTabTradingColumnsTests(SimpleTestCase):
    def test_adapt_stock_row_splits_outstanding_and_free_float_shares(self):
        from clawdata.queries import _adapt_stock_row
        row = {
            'symbol': 'ACB', 'organ_short_name': 'ACB', 'exchange': 'HOSE',
            'free_float': 2_235_000_000,
            'outstanding_shares': 4_470_000_000,
            'volume': 62_010_000,
        }
        out = _adapt_stock_row(row)
        assert out['outstanding_shares'] == 4_470_000_000
        assert out['free_float_shares'] == 2_235_000_000

    def test_adapt_stock_row_emits_trade_value(self):
        from clawdata.queries import _adapt_stock_row
        row = {
            'symbol': 'ACB', 'organ_short_name': 'ACB', 'exchange': 'HOSE',
            'trade_value': 1_234_500_000_000,
        }
        out = _adapt_stock_row(row)
        assert out['trade_value'] == 1_234_500_000_000.0

    def test_adapt_stock_row_emits_deal_value(self):
        from clawdata.queries import _adapt_stock_row
        row = {
            'symbol': 'ACB', 'organ_short_name': 'ACB', 'exchange': 'HOSE',
            'deal_value': 987_000_000_000,
        }
        out = _adapt_stock_row(row)
        assert out['deal_value'] == 987_000_000_000.0

    def test_stock_overview_sql_uses_match_only_trading_columns(self):
        from clawdata.queries import _build_stock_overview_sql_parts, StockOverviewParams
        parts = _build_stock_overview_sql_parts(StockOverviewParams())
        data_sql = parts['data_sql']
        assert 'COALESCE(ets.total_match_volume, ph.volume) AS volume' in data_sql
        assert 'COALESCE(ets.total_match_value, ph.close_price * ph.volume) AS trade_value' in data_sql
        assert 'ets.total_deal_value AS deal_value' in data_sql
        assert 'avg_trade_value_30d AS (' in data_sql
        assert 'avg(total_match_value) AS avg_trade_value_30d' in data_sql
        assert 'atv30.avg_trade_value_30d' in data_sql

    def test_stock_overview_sql_exposes_theme_support_fields(self):
        from clawdata.queries import _build_stock_overview_sql_parts, StockOverviewParams
        data_sql = _build_stock_overview_sql_parts(StockOverviewParams())['data_sql']

        expected_fragments = [
            'dividend_history_3y AS',
            'exright_date <= (SELECT trading_date FROM latest_trading_date)',
            'dh3.cash_dividend_ttm_per_share',
            'dh3.dividend_years_paid_3y',
            'rat.revenue_growth',
            'rat.profit_growth',
            'rat.debt_equity',
            'rat.gross_margin',
            'rat.net_margin',
            'val.foreign_room',
            'val.foreign_pct',
            'val.max_foreign_pct',
            'val.free_float_rate',
            'valuation_3y_stats AS',
            'valuation_3y_discount AS',
            'percentile_cont(0.5) WITHIN GROUP (ORDER BY hist.pe_ttm)',
            'percentile_cont(0.5) WITHIN GROUP (ORDER BY hist.pb)',
            'val3.pe_median_3y',
            'val3.pb_median_3y',
            'val3.pe_discount_3y_pct',
            'val3.pb_discount_3y_pct',
        ]
        for fragment in expected_fragments:
            assert fragment in data_sql

    def test_adapt_stock_row_computes_turnover_rates(self):
        from clawdata.queries import _adapt_stock_row
        row = {
            'symbol': 'ACB', 'organ_short_name': 'ACB', 'exchange': 'HOSE',
            'volume': 100_000_000,
            'outstanding_shares': 4_000_000_000,
            'free_float': 2_000_000_000,
        }
        out = _adapt_stock_row(row)
        assert abs(out['turnover_rate'] - 0.025) < 1e-9
        assert abs(out['free_float_turnover_rate'] - 0.05) < 1e-9

    def test_adapt_stock_row_returns_null_turnover_when_shares_missing(self):
        from clawdata.queries import _adapt_stock_row
        row = {
            'symbol': 'XYZ', 'organ_short_name': 'XYZ', 'exchange': 'HOSE',
            'volume': 100_000, 'outstanding_shares': None, 'free_float': None,
        }
        out = _adapt_stock_row(row)
        assert out['turnover_rate'] is None
        assert out['free_float_turnover_rate'] is None

    def test_adapt_stock_row_computes_amplitude(self):
        from clawdata.queries import _adapt_stock_row
        # close=100, prev_close=99 (pct=1/99), high=101, low=98 -> amp=(3/99)
        row = {
            'symbol': 'ACB', 'organ_short_name': 'ACB', 'exchange': 'HOSE',
            'high_price': 101.0, 'low_price': 98.0, 'close_price': 100.0,
            'pct_price_change': 1.0 / 99,
        }
        out = _adapt_stock_row(row)
        assert abs(out['amplitude'] - (3.0 / 99)) < 1e-6

    def test_adapt_stock_row_amplitude_null_when_missing_inputs(self):
        from clawdata.queries import _adapt_stock_row
        row = {
            'symbol': 'X', 'organ_short_name': 'X', 'exchange': 'HOSE',
            'high_price': None, 'low_price': None, 'close_price': None,
            'pct_price_change': None,
        }
        out = _adapt_stock_row(row)
        assert out['amplitude'] is None

    def test_change_5d_cte_present_in_data_sql(self):
        from clawdata.queries import _build_stock_overview_sql_parts, StockOverviewParams
        parts = _build_stock_overview_sql_parts(StockOverviewParams())
        assert 'change_5d_data' in parts['data_sql']
        assert 'change_5d' in parts['data_sql']

    def test_ordering_supports_trade_value_and_change_5d(self):
        from clawdata.queries import ORDERING_COLUMNS
        assert 'trade_value' in ORDERING_COLUMNS
        assert 'change_5d' in ORDERING_COLUMNS
        assert 'dividend_yield' in ORDERING_COLUMNS
        assert 'valuation_discount_3y_pct' in ORDERING_COLUMNS
        assert 'pe_median_3y' in ORDERING_COLUMNS

    def test_adapt_stock_row_emits_change_5d(self):
        from clawdata.queries import _adapt_stock_row
        row = {
            'symbol': 'ACB', 'organ_short_name': 'ACB', 'exchange': 'HOSE',
            'change_5d': 0.0312,
        }
        out = _adapt_stock_row(row)
        assert abs(out['change_5d'] - 0.0312) < 1e-9


class HealthScoringV2ConfigTests(SimpleTestCase):
    """Tests for the v2 source-aware scoring profile config."""

    def test_every_metric_is_v2_object(self):
        from clawdata.health_scoring import _SCORING_PROFILES, PILLAR_KEYS

        for key, profile in _SCORING_PROFILES.items():
            if key.startswith('_'):
                continue
            for pillar in PILLAR_KEYS:
                pd = profile.get('pillars', {}).get(pillar)
                if not pd:
                    continue
                for m in pd.get('metrics', []):
                    self.assertIsInstance(m, dict, f'{key}/{pillar}: metric not an object')
                    self.assertIn('field', m)
                    self.assertIn('source', m)
                    self.assertIn(m['source'], {'ratios', 'derived', 'statement', 'event'})
                    self.assertIsInstance(m.get('inverse'), bool)

    def test_ratio_source_fields_are_available(self):
        from clawdata.health_scoring import _SCORING_PROFILES, PILLAR_KEYS, AVAILABLE_RATIO_METRICS

        for key, profile in _SCORING_PROFILES.items():
            if key.startswith('_'):
                continue
            for pillar in PILLAR_KEYS:
                pd = profile.get('pillars', {}).get(pillar)
                if not pd:
                    continue
                for m in pd.get('metrics', []):
                    if m.get('source') == 'ratios':
                        self.assertIn(
                            m['field'], AVAILABLE_RATIO_METRICS,
                            f"{key}/{pillar}: ratios field {m['field']} not available",
                        )

    def test_derived_source_fields_are_known(self):
        from clawdata.health_scoring import _SCORING_PROFILES, PILLAR_KEYS, DERIVED_RATIO_METRICS

        for key, profile in _SCORING_PROFILES.items():
            if key.startswith('_'):
                continue
            for pillar in PILLAR_KEYS:
                pd = profile.get('pillars', {}).get(pillar)
                if not pd:
                    continue
                for m in pd.get('metrics', []):
                    if m.get('source') == 'derived':
                        self.assertIn(
                            m['field'], DERIVED_RATIO_METRICS,
                            f"{key}/{pillar}: derived field {m['field']} not defined",
                        )

class ClawAiServicesTests(SimpleTestCase):
    @patch("clawdata.ai_services.fetch_daily_candles")
    def test_get_ai_ohlcv_uses_daily_candle_boundary(self, fetch_mock):
        fetch_mock.return_value = [{"date": "2026-07-07", "close": 101.0}]
        rows = ai_services.get_ai_ohlcv("vnm", "2026-07-01", "2026-07-07")
        self.assertEqual(rows, [{"date": "2026-07-07", "close": 101.0}])
        args, _kwargs = fetch_mock.call_args
        self.assertEqual(args[0], "VNM")
        self.assertEqual(args[1].from_date, "2026-07-01")
        self.assertEqual(args[1].to_date, "2026-07-07")

    @patch("clawdata.ai_services.fetch_company_events")
    @patch("clawdata.ai_services.fetch_company_dividends")
    def test_get_ai_corporate_events_combines_events_and_dividends(self, dividends_mock, events_mock):
        events_mock.return_value = [{"title": "AGM"}]
        dividends_mock.return_value = [{"title": "Dividend"}]
        rows = ai_services.get_ai_corporate_events("VNM", "2026-07-07", lookback_days=30)
        self.assertEqual(rows, [{"title": "AGM"}, {"title": "Dividend"}])
