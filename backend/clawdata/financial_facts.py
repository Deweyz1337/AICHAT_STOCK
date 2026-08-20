"""Canonical, read-only financial fact retrieval for the AI chat product.

This is intentionally a small semantic layer over the VPS canonical schemas.
The LLM selects a canonical metric; it never selects a raw field code or
constructs SQL.  Add a metric here only after its field mapping is verified.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from django.db import connection


@dataclass(frozen=True)
class FinancialMetric:
    key: str
    label: str
    aliases: tuple[str, ...]
    source: str  # statement | ratio
    statement_type: str | None = None
    field_code: str | None = None
    ratio_column: str | None = None
    unit: str = "VND"


METRICS: tuple[FinancialMetric, ...] = (
    FinancialMetric("operating_revenue", "Doanh thu hoạt động", ("doanh thu", "doanh thu hoạt động", "operating revenue", "营业收入", "營業收入"), "statement", "income_statement", "isa1"),
    FinancialMetric("net_revenue", "Doanh thu thuần", ("doanh thu thuần", "net revenue", "净收入", "营收"), "statement", "income_statement", "isa3"),
    FinancialMetric("profit_before_tax", "Lợi nhuận trước thuế", ("lợi nhuận trước thuế", "lntt", "profit before tax", "pbt"), "statement", "income_statement", "isa16"),
    FinancialMetric("net_income_after_tax", "Lợi nhuận sau thuế", ("lợi nhuận sau thuế", "lnst", "net income", "net profit", "profit after tax", "税后利润", "净利润", "稅後利潤", "淨利"), "statement", "income_statement", "isa20"),
    FinancialMetric("net_income_attributable", "LNST cổ đông công ty mẹ", ("lợi nhuận sau thuế cổ đông công ty mẹ", "lợi nhuận thuộc cổ đông công ty mẹ", "net income attributable"), "statement", "income_statement", "isa22"),
    FinancialMetric("basic_eps", "EPS cơ bản", ("eps", "basic eps", "lãi cơ bản trên cổ phiếu", "每股收益"), "statement", "income_statement", "isa23", unit="VND/share"),
    FinancialMetric("net_interest_income", "Thu nhập lãi thuần", ("thu nhập lãi thuần", "net interest income", "nii"), "statement", "income_statement", "isb27"),
    FinancialMetric("total_operating_income", "Tổng thu nhập hoạt động", ("tổng thu nhập hoạt động", "total operating income"), "statement", "income_statement", "isb38"),
    FinancialMetric("operating_profit", "Lợi nhuận hoạt động", ("lợi nhuận hoạt động", "operating profit"), "statement", "income_statement", "isb40"),
    FinancialMetric("brokerage_revenue", "Doanh thu môi giới", ("doanh thu môi giới", "brokerage revenue"), "statement", "income_statement", "iss42"),
    FinancialMetric("total_assets", "Tổng tài sản", ("tổng tài sản", "total assets", "总资产"), "statement", "balance_sheet", "bsa53"),
    FinancialMetric("current_assets", "Tài sản ngắn hạn", ("tài sản ngắn hạn", "current assets"), "statement", "balance_sheet", "bsa1"),
    FinancialMetric("total_liabilities", "Tổng nợ phải trả", ("tổng nợ", "nợ phải trả", "total liabilities"), "statement", "balance_sheet", "bsa54"),
    FinancialMetric("equity", "Vốn chủ sở hữu", ("vốn chủ sở hữu", "equity", "shareholders equity"), "statement", "balance_sheet", "bsa78"),
    FinancialMetric("retained_earnings", "Lợi nhuận chưa phân phối", ("lợi nhuận chưa phân phối", "retained earnings"), "statement", "balance_sheet", "bsa90"),
    FinancialMetric("cash_and_equivalents", "Tiền và tương đương tiền", ("tiền và tương đương tiền", "cash and cash equivalents"), "statement", "balance_sheet", "bsa2"),
    FinancialMetric("customer_loans", "Dư nợ khách hàng", ("dư nợ", "customer loans", "loans"), "statement", "balance_sheet", "bsb103"),
    FinancialMetric("customer_deposits", "Tiền gửi khách hàng", ("tiền gửi khách hàng", "customer deposits", "deposits"), "statement", "balance_sheet", "bsb113"),
    FinancialMetric("margin_lending", "Cho vay margin", ("cho vay margin", "margin lending"), "statement", "balance_sheet", "bss215"),
    FinancialMetric("short_term_borrowings", "Vay ngắn hạn", ("vay ngắn hạn", "short-term borrowings"), "statement", "balance_sheet", "bss238"),
    FinancialMetric("operating_cash_flow", "Dòng tiền từ hoạt động kinh doanh", ("dòng tiền kinh doanh", "dòng tiền từ hoạt động kinh doanh", "operating cash flow", "cfo", "经营现金流", "经营活动现金流", "營業現金流", "營業活動現金流"), "statement", "cash_flow", "cfa18"),
    FinancialMetric("investing_cash_flow", "Dòng tiền đầu tư", ("dòng tiền đầu tư", "investing cash flow", "cfi"), "statement", "cash_flow", "cfa26"),
    FinancialMetric("financing_cash_flow", "Dòng tiền tài chính", ("dòng tiền tài chính", "financing cash flow", "cff"), "statement", "cash_flow", "cfa34"),
    FinancialMetric("cash_flow_net_change", "Lưu chuyển tiền thuần", ("lưu chuyển tiền thuần", "net cash flow"), "statement", "cash_flow", "cfa35"),
    FinancialMetric("ending_cash", "Tiền cuối kỳ", ("tiền cuối kỳ", "ending cash", "cash at period end", "cash and cash equivalents at period end"), "statement", "cash_flow", "cfa38"),
    FinancialMetric("change_customer_loans", "Thay đổi dư nợ khách hàng", ("thay đổi dư nợ", "change in customer loans"), "statement", "cash_flow", "cfb52"),
    FinancialMetric("change_customer_deposits", "Thay đổi tiền gửi khách hàng", ("thay đổi tiền gửi", "change in customer deposits"), "statement", "cash_flow", "cfb58"),
    FinancialMetric("credit_provision_expense", "Chi phí dự phòng tín dụng", ("chi phí dự phòng", "credit provision expense"), "statement", "income_statement", "isb41"),
    FinancialMetric("insurance_premium_revenue", "Doanh thu phí bảo hiểm", ("doanh thu phí bảo hiểm", "premium revenue"), "statement", "income_statement", "isi103"),
    FinancialMetric("minority_interest", "Lợi ích cổ đông thiểu số", ("lợi ích cổ đông thiểu số", "minority interest"), "statement", "income_statement", "isa21"),
    FinancialMetric("pe", "P/E", ("p/e", "pe", "price earnings"), "ratio", ratio_column="pe", unit="x"),
    FinancialMetric("pb", "P/B", ("p/b", "pb", "price book"), "ratio", ratio_column="pb", unit="x"),
    FinancialMetric("roe", "ROE", ("roe", "return on equity"), "ratio", ratio_column="roe", unit="%"),
    FinancialMetric("roa", "ROA", ("roa", "return on assets"), "ratio", ratio_column="roa", unit="%"),
    FinancialMetric("gross_margin", "Biên lợi nhuận gộp", ("biên lợi nhuận gộp", "gross margin", "毛利率"), "ratio", ratio_column="gross_margin", unit="%"),
    FinancialMetric("net_margin", "Biên lợi nhuận ròng", ("biên lợi nhuận ròng", "net margin", "净利率", "淨利率"), "ratio", ratio_column="net_margin", unit="%"),
    FinancialMetric("nim", "Biên lãi ròng (NIM)", ("nim", "biên lãi ròng", "net interest margin"), "ratio", ratio_column="nim", unit="%"),
    FinancialMetric("cost_to_income", "Tỷ lệ chi phí/thu nhập (CIR)", ("cir", "cost to income", "cost-to-income", "tỷ lệ chi phí thu nhập"), "ratio", ratio_column="cost_to_income", unit="%"),
    FinancialMetric("npl_ratio", "Tỷ lệ nợ xấu", ("npl", "nợ xấu", "tỷ lệ nợ xấu", "npl ratio"), "ratio", ratio_column="npl_ratio", unit="%"),
    FinancialMetric("coverage_ratio", "Tỷ lệ bao phủ nợ xấu", ("bao phủ nợ xấu", "tỷ lệ bao phủ nợ xấu", "npl coverage", "coverage ratio"), "ratio", ratio_column="coverage_ratio", unit="%"),
)
_BY_KEY = {item.key: item for item in METRICS}

# Bounded business-language families map broad investor concepts to governed
# metric keys. They never expose raw columns or let an LLM construct SQL.
METRIC_FAMILIES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("dinh gia", "valuation", "估值"), ("pe", "pb")),
    (("bien loi nhuan", "margin outlook", "profit margin"), ("gross_margin",)),
    (("chat luong sinh loi", "kha nang sinh loi", "profitability quality", "profitability"), ("roe", "roa")),
    (("hieu qua hoat dong", "operating efficiency"), ("roe", "roa", "net_margin")),
    (("ba dong tien", "3 dong tien", "cash flow components"),
     ("operating_cash_flow", "investing_cash_flow", "financing_cash_flow")),
)


def _fold(value: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFKD", value or "")
        if not unicodedata.combining(char)
    ).casefold().replace("đ", "d")


def resolve_metric_keys(requested: list[str] | None, *, user_message: str = "") -> tuple[list[str], list[str]]:
    """Resolve declared canonical keys or safe multilingual aliases, preserving order."""
    resolved: list[str] = []
    unknown: list[str] = []
    # A natural-language question can request several facts. Do not stop at
    # the first match; short Latin abbreviations (PE/PB/ROE/...) stay bounded
    # by token edges so they cannot match unrelated prose.
    if not requested:
        text = _fold(user_message)
        for item in METRICS:
            aliases = (item.key, *item.aliases)
            if any(
                re.search(rf"(?<![a-z0-9]){re.escape(_fold(alias))}(?![a-z0-9])", text)
                if len(_fold(alias)) <= 3
                else _fold(alias) in text
                for alias in aliases
                if _fold(alias)
            ):
                resolved.append(item.key)
        for aliases, family_keys in METRIC_FAMILIES:
            if any(_fold(alias) in text for alias in aliases):
                resolved.extend(family_keys)
        cash_flow_mentions = sum(
            bool(re.search(pattern, text))
            for pattern in (
                r"\b(?:cfo|kinh doanh|operating)\b",
                r"\b(?:cfi|dau tu|investing)\b",
                r"\b(?:cff|tai chinh|financing)\b",
            )
        )
        if ("dong tien" in text or "cash flow" in text or "cfo" in text) and cash_flow_mentions >= 2:
            resolved.extend(("operating_cash_flow", "investing_cash_flow", "financing_cash_flow"))
        return list(dict.fromkeys(resolved))[:8], unknown

    candidates = list(requested)
    for raw in candidates:
        text = _fold(str(raw or "").strip())
        match = _BY_KEY.get(str(raw or "").strip())
        if match is None:
            match = next((item for item in METRICS if text in {_fold(item.key), *(_fold(alias) for alias in item.aliases)}), None)
        if match is None and text:
            match = next((item for item in METRICS if any(_fold(alias) in text for alias in item.aliases)), None)
        if match is None:
            if raw:
                unknown.append(str(raw)[:80])
            continue
        if match.key not in resolved:
            resolved.append(match.key)
    return resolved[:8], unknown[:8]


def latest_completed_report_period(as_of: date) -> tuple[int, int]:
    """Return the latest completed fiscal quarter for a normal as-of date.

    An exact calendar quarter-end is treated as an explicit report-period
    request.  Other dates in an in-progress quarter must not label that
    unfinished quarter as the requested financial period.
    """
    quarter = ((as_of.month - 1) // 3) + 1
    end_month = quarter * 3
    next_month = 1 if end_month == 12 else end_month + 1
    next_year = as_of.year + (1 if end_month == 12 else 0)
    quarter_end = date(next_year, next_month, 1) - timedelta(days=1)
    if as_of == quarter_end:
        return as_of.year, quarter
    if quarter == 1:
        return as_of.year - 1, 4
    return as_of.year, quarter - 1


def fetch_financial_facts(symbol: str, metric_keys: list[str], curr_date: str) -> dict[str, Any]:
    """Fetch report facts, falling back only to the latest available prior period.

    A missing requested quarter must never be presented as a value for that
    quarter.  Each returned fact therefore carries its actual report period and
    the response explicitly records whether a prior-period fallback occurred.
    """
    as_of = datetime.fromisoformat(str(curr_date)[:10]).date()
    year, period = latest_completed_report_period(as_of)
    specs = [_BY_KEY[key] for key in metric_keys if key in _BY_KEY]
    facts: list[dict[str, Any]] = []
    missing: list[str] = []
    statement_specs = [item for item in specs if item.source == "statement"]
    ratio_specs = [item for item in specs if item.source == "ratio"]
    fallback_metrics: list[str] = []
    actual_periods: set[tuple[int, int]] = set()
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '8s'")
        for spec in statement_specs:
            cursor.execute(
                """SELECT value, year, period FROM equity_core.stock_statements
                   WHERE symbol=%s AND frequency='quarter' AND stmt_type=%s AND field_code=%s
                     AND (year < %s OR (year = %s AND period <= %s))
                   ORDER BY year DESC, period DESC LIMIT 1""",
                [symbol.upper(), spec.statement_type, spec.field_code, year, year, period],
            )
            row = cursor.fetchone()
            if row is None or row[0] is None:
                missing.append(spec.key)
                continue
            actual_year, actual_quarter = int(row[1]), int(row[2])
            if (actual_year, actual_quarter) != (year, period):
                fallback_metrics.append(spec.key)
            actual_periods.add((actual_year, actual_quarter))
            # Keep PostgreSQL numerics exact across the Chat boundary.  The
            # executor formats this string with Decimal; converting through a
            # float can silently change high-value VND statement facts.
            facts.append({"metric": spec.key, "label": spec.label, "value": str(row[0]), "unit": spec.unit,
                          "year": actual_year, "period": f"Q{actual_quarter}", "field_code": spec.field_code,
                          "statement_type": spec.statement_type, "source": "equity_core.stock_statements",
                          "source_authority": "governed_structured_data"})
        for spec in ratio_specs:
            # Column name comes solely from the static catalog above.
            cursor.execute(
                f"""SELECT {spec.ratio_column}, year, period FROM equity_ratios.stock_ratios
                    WHERE symbol=%s AND frequency='quarter'
                      AND (year < %s OR (year = %s AND period <= %s))
                    ORDER BY year DESC, period DESC LIMIT 1""",
                [symbol.upper(), year, year, period],
            )
            row = cursor.fetchone()
            if row is None or row[0] is None:
                missing.append(spec.key)
                continue
            value = Decimal(str(row[0]))
            if spec.unit == "%":
                value *= Decimal("100")
            actual_year, actual_quarter = int(row[1]), int(row[2])
            if (actual_year, actual_quarter) != (year, period):
                fallback_metrics.append(spec.key)
            actual_periods.add((actual_year, actual_quarter))
            facts.append({"metric": spec.key, "label": spec.label, "value": str(value), "unit": spec.unit,
                          "year": actual_year, "period": f"Q{actual_quarter}", "field_code": spec.ratio_column,
                          "statement_type": "ratio", "source": "equity_ratios.stock_ratios",
                          "source_authority": "governed_structured_data"})
    requested_period = f"Q{period} {year}"
    actual_period = (
        f"Q{next(iter(actual_periods))[1]} {next(iter(actual_periods))[0]}"
        if len(actual_periods) == 1 else None
    )
    return {
        "ok": True,
        "ticker": symbol.upper(),
        "curr_date": as_of.isoformat(),
        "period": actual_period or requested_period,
        "requested_period": requested_period,
        "period_resolution": {
            "requested_period": requested_period,
            "fallback_applied": bool(fallback_metrics),
            "fallback_metrics": fallback_metrics,
            "actual_periods": [f"Q{quarter} {fact_year}" for fact_year, quarter in sorted(actual_periods, reverse=True)],
            "policy": "latest_available_on_or_before_requested_period",
        },
        "facts": facts,
        "missing_metrics": missing,
        "available_metrics": [item.key for item in METRICS],
    }
