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

from clawdata.db import structured_connection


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
    operand_keys: tuple[str, ...] = ()
    formula: str | None = None
    parent_key: str | None = None


METRICS: tuple[FinancialMetric, ...] = (
    FinancialMetric("operating_revenue", "Doanh thu hoạt động", ("doanh thu", "doanh thu hoạt động", "operating revenue", "营业收入", "營業收入"), "statement", "income_statement", "isa1"),
    FinancialMetric("net_revenue", "Doanh thu thuần", ("doanh thu thuần", "doanh thu thuần về bán hàng và cung cấp dịch vụ", "net revenue", "净收入", "营收"), "statement", "income_statement", "isa3"),
    FinancialMetric("profit_before_tax", "Lợi nhuận trước thuế", ("lợi nhuận trước thuế", "lntt", "profit before tax", "pbt"), "statement", "income_statement", "isa16"),
    FinancialMetric("net_income_after_tax", "Lợi nhuận sau thuế", ("lợi nhuận sau thuế", "lnst", "net income", "net profit", "profit after tax", "税后利润", "净利润", "稅後利潤", "淨利"), "statement", "income_statement", "isa20"),
    FinancialMetric("net_income_attributable", "LNST cổ đông công ty mẹ", ("lợi nhuận sau thuế cổ đông công ty mẹ", "lợi nhuận sau thuế thuộc về cổ đông công ty mẹ", "lợi nhuận sau thuế thuộc cổ đông công ty mẹ", "lợi nhuận thuộc cổ đông công ty mẹ", "net income attributable"), "statement", "income_statement", "isa22"),
    FinancialMetric("basic_eps", "EPS cơ bản", ("eps", "basic eps", "lãi cơ bản trên cổ phiếu", "每股收益"), "statement", "income_statement", "isa23", unit="VND/share"),
    FinancialMetric("net_interest_income", "Thu nhập lãi thuần", ("thu nhập lãi thuần", "net interest income", "nii"), "statement", "income_statement", "isb27"),
    FinancialMetric("total_operating_income", "Tổng thu nhập hoạt động", ("tổng thu nhập hoạt động", "total operating income"), "statement", "income_statement", "isb38"),
    FinancialMetric("operating_profit", "Lợi nhuận hoạt động", ("lợi nhuận hoạt động", "operating profit"), "statement", "income_statement", "isb40"),
    FinancialMetric("brokerage_revenue", "Doanh thu môi giới", ("doanh thu môi giới", "brokerage revenue"), "statement", "income_statement", "iss42"),
    FinancialMetric("total_assets", "Tổng tài sản", ("tổng tài sản", "total assets", "总资产"), "statement", "balance_sheet", "bsa53"),
    FinancialMetric("current_assets", "Tài sản ngắn hạn", ("tài sản ngắn hạn", "current assets"), "statement", "balance_sheet", "bsa1", parent_key="total_assets"),
    FinancialMetric("short_term_investments", "Đầu tư tài chính ngắn hạn", ("đầu tư tài chính ngắn hạn", "đầu tư ngắn hạn", "short-term financial investments"), "statement", "balance_sheet", "bsa5", parent_key="current_assets"),
    FinancialMetric("short_term_receivables", "Các khoản phải thu ngắn hạn", ("các khoản phải thu ngắn hạn", "short-term receivables"), "statement", "balance_sheet", "bsa8", parent_key="current_assets"),
    FinancialMetric("trade_receivables", "Phải thu khách hàng", ("phải thu khách hàng", "phải thu ngắn hạn của khách hàng", "trade receivables", "khoản phải thu khách hàng"), "statement", "balance_sheet", "bsa9", parent_key="short_term_receivables"),
    FinancialMetric("doubtful_receivables_allowance", "Dự phòng phải thu ngắn hạn khó đòi", ("dự phòng phải thu khó đòi", "dự phòng nợ phải thu khó đòi", "allowance for doubtful receivables"), "statement", "balance_sheet", "bsa14", parent_key="short_term_receivables"),
    FinancialMetric("net_inventories", "Hàng tồn kho thuần", ("hàng tồn kho", "hàng tồn kho thuần", "net inventories", "inventory"), "statement", "balance_sheet", "bsa15", parent_key="current_assets"),
    FinancialMetric("inventory_at_cost", "Hàng tồn kho theo giá gốc", ("hàng tồn kho theo giá gốc", "inventories at cost"), "statement", "balance_sheet", "bsa16", parent_key="net_inventories"),
    FinancialMetric("inventory_allowance", "Dự phòng giảm giá hàng tồn kho", ("dự phòng giảm giá hàng tồn kho", "inventory allowance", "allowance for decline in inventories"), "statement", "balance_sheet", "bsa17", parent_key="net_inventories"),
    FinancialMetric("non_current_assets", "Tài sản dài hạn", ("tài sản dài hạn", "non-current assets"), "statement", "balance_sheet", "bsa23", parent_key="total_assets"),
    FinancialMetric("fixed_assets", "Tài sản cố định", ("tài sản cố định", "fixed assets"), "statement", "balance_sheet", "bsa29", parent_key="non_current_assets"),
    FinancialMetric("tangible_fixed_assets_net", "TSCĐ hữu hình còn lại", ("giá trị còn lại tài sản cố định hữu hình", "giá trị tài sản cố định hữu hình còn lại", "tscđ hữu hình còn lại", "net tangible fixed assets"), "statement", "balance_sheet", "bsa30", parent_key="fixed_assets"),
    FinancialMetric("tangible_fixed_assets_cost", "Nguyên giá TSCĐ hữu hình", ("nguyên giá", "nguyên giá tài sản cố định hữu hình", "nguyên giá tscđ hữu hình", "tangible fixed assets cost"), "statement", "balance_sheet", "bsa31", parent_key="tangible_fixed_assets_net"),
    FinancialMetric("tangible_fixed_assets_depreciation", "Hao mòn lũy kế TSCĐ hữu hình", ("hao mòn lũy kế", "hao mòn lũy kế tài sản cố định hữu hình", "khấu hao lũy kế tscđ hữu hình", "accumulated depreciation"), "statement", "balance_sheet", "bsa32", parent_key="tangible_fixed_assets_net"),
    FinancialMetric("total_liabilities", "Tổng nợ phải trả", ("tổng nợ", "nợ phải trả", "total liabilities"), "statement", "balance_sheet", "bsa54"),
    FinancialMetric("current_liabilities", "Nợ ngắn hạn", ("nợ ngắn hạn", "current liabilities"), "statement", "balance_sheet", "bsa55", parent_key="total_liabilities"),
    FinancialMetric("short_term_borrowings_and_leases", "Vay và nợ thuê tài chính ngắn hạn", ("vay và nợ thuê tài chính ngắn hạn", "short-term borrowings and finance lease liabilities"), "statement", "balance_sheet", "bsa56", parent_key="current_liabilities"),
    FinancialMetric("trade_payables", "Phải trả người bán ngắn hạn", ("phải trả người bán", "phải trả người bán ngắn hạn", "trade payables"), "statement", "balance_sheet", "bsa57", parent_key="current_liabilities"),
    FinancialMetric("customer_advances", "Người mua trả tiền trước ngắn hạn", ("người mua trả tiền trước", "khách hàng trả tiền trước", "advances from customers"), "statement", "balance_sheet", "bsa58", parent_key="current_liabilities"),
    FinancialMetric("non_current_liabilities", "Nợ dài hạn", ("nợ dài hạn", "non-current liabilities"), "statement", "balance_sheet", "bsa67", parent_key="total_liabilities"),
    FinancialMetric("equity", "Vốn chủ sở hữu", ("vốn chủ sở hữu", "equity", "shareholders equity"), "statement", "balance_sheet", "bsa78"),
    FinancialMetric("contributed_capital", "Vốn góp của chủ sở hữu", ("vốn góp của chủ sở hữu", "vốn góp", "contributed capital"), "statement", "balance_sheet", "bsa80"),
    FinancialMetric("retained_earnings", "Lợi nhuận chưa phân phối", ("lợi nhuận chưa phân phối", "lợi nhuận sau thuế chưa phân phối", "retained earnings"), "statement", "balance_sheet", "bsa90"),
    FinancialMetric("cash_and_equivalents", "Tiền và tương đương tiền", ("tiền và tương đương tiền", "tiền và các khoản tương đương tiền", "cash and cash equivalents"), "statement", "balance_sheet", "bsa2"),
    FinancialMetric("customer_loans", "Dư nợ khách hàng", ("dư nợ khách hàng", "dư nợ cho vay", "customer loans", "loans to customers"), "statement", "balance_sheet", "bsb103"),
    FinancialMetric("customer_deposits", "Tiền gửi khách hàng", ("tiền gửi khách hàng", "customer deposits", "deposits"), "statement", "balance_sheet", "bsb113"),
    FinancialMetric("margin_lending", "Cho vay margin", ("cho vay margin", "margin lending", "dư nợ margin", "dư nợ cho vay ký quỹ", "cho vay ký quỹ", "cho vay hoạt động ký quỹ", "cho vay giao dịch ký quỹ"), "statement", "balance_sheet", "bss215"),
    FinancialMetric("short_term_borrowings", "Vay ngắn hạn", ("vay ngắn hạn", "short-term borrowings"), "statement", "balance_sheet", "bss238"),
    FinancialMetric("operating_cash_flow", "Dòng tiền từ hoạt động kinh doanh", ("dòng tiền kinh doanh", "dòng tiền từ hoạt động kinh doanh", "dòng tiền thuần từ hoạt động kinh doanh", "operating cash flow", "cfo", "经营现金流", "经营活动现金流", "營業現金流", "營業活動現金流"), "statement", "cash_flow", "cfa18"),
    FinancialMetric("investing_cash_flow", "Dòng tiền đầu tư", ("dòng tiền đầu tư", "dòng tiền thuần từ hoạt động đầu tư", "investing cash flow", "cfi"), "statement", "cash_flow", "cfa26"),
    FinancialMetric("financing_cash_flow", "Dòng tiền tài chính", ("dòng tiền tài chính", "dòng tiền thuần từ hoạt động tài chính", "financing cash flow", "cff"), "statement", "cash_flow", "cfa34"),
    FinancialMetric("cash_flow_net_change", "Lưu chuyển tiền thuần", ("lưu chuyển tiền thuần", "net cash flow"), "statement", "cash_flow", "cfa35"),
    FinancialMetric("ending_cash", "Tiền cuối kỳ", ("tiền cuối kỳ", "ending cash", "cash at period end", "cash and cash equivalents at period end"), "statement", "cash_flow", "cfa38"),
    FinancialMetric("change_customer_loans", "Thay đổi dư nợ khách hàng", ("thay đổi dư nợ", "change in customer loans"), "statement", "cash_flow", "cfb52"),
    FinancialMetric("change_customer_deposits", "Thay đổi tiền gửi khách hàng", ("thay đổi tiền gửi", "change in customer deposits"), "statement", "cash_flow", "cfb58"),
    FinancialMetric("credit_provision_expense", "Chi phí dự phòng tín dụng", ("chi phí dự phòng", "credit provision expense"), "statement", "income_statement", "isb41"),
    FinancialMetric("insurance_premium_revenue", "Doanh thu phí bảo hiểm", ("doanh thu phí bảo hiểm", "premium revenue"), "statement", "income_statement", "isi103"),
    FinancialMetric("minority_interest", "Lợi ích cổ đông thiểu số", ("lợi ích cổ đông thiểu số", "lợi ích cổ đông không kiểm soát", "cổ đông không kiểm soát", "non-controlling interests", "minority interest"), "statement", "income_statement", "isa21"),
    FinancialMetric("cost_of_goods_sold", "Giá vốn hàng bán", ("giá vốn hàng bán", "giá vốn", "cost of goods sold", "cogs"), "statement", "income_statement", "isa4"),
    FinancialMetric("gross_profit", "Lợi nhuận gộp", ("lợi nhuận gộp", "gross profit"), "statement", "income_statement", "isa5"),
    FinancialMetric("financial_income", "Thu nhập tài chính", ("doanh thu hoạt động tài chính", "thu nhập tài chính", "financial income"), "statement", "income_statement", "isa6"),
    FinancialMetric("financial_expenses", "Chi phí tài chính", ("chi phí tài chính", "financial expenses", "finance costs"), "statement", "income_statement", "isa7"),
    FinancialMetric("interest_expense", "Chi phí lãi vay", ("chi phí lãi vay", "interest expense"), "statement", "income_statement", "isa8", parent_key="financial_expenses"),
    FinancialMetric("selling_expenses", "Chi phí bán hàng", ("chi phí bán hàng", "selling expenses"), "statement", "income_statement", "isa9"),
    FinancialMetric("administrative_expenses", "Chi phí quản lý doanh nghiệp", ("chi phí quản lý doanh nghiệp", "chi phí quản lý", "general and administrative expenses", "g&a"), "statement", "income_statement", "isa10"),
    FinancialMetric("corporate_operating_profit", "Lợi nhuận từ hoạt động kinh doanh", ("lợi nhuận từ hoạt động kinh doanh", "lợi nhuận thuần từ hoạt động kinh doanh", "corporate operating profit"), "statement", "income_statement", "isa11"),
    FinancialMetric("other_income", "Thu nhập khác", ("thu nhập khác", "other income"), "statement", "income_statement", "isa12"),
    FinancialMetric("other_expenses", "Chi phí khác", ("chi phí khác", "other expenses"), "statement", "income_statement", "isa13"),
    FinancialMetric("current_income_tax_expense", "Chi phí thuế TNDN hiện hành", ("chi phí thuế thu nhập hiện hành", "chi phí thuế thu nhập doanh nghiệp hiện hành", "thuế tndn hiện hành", "current income tax expense"), "statement", "income_statement", "isa17"),
    FinancialMetric("deferred_income_tax_expense", "Chi phí thuế TNDN hoãn lại", ("chi phí thuế thu nhập hoãn lại", "thuế thu nhập doanh nghiệp hoãn lại", "thuế tndn hoãn lại", "deferred income tax expense"), "statement", "income_statement", "isa18"),
    FinancialMetric("diluted_eps", "EPS pha loãng", ("eps pha loãng", "lãi suy giảm trên cổ phiếu", "diluted eps"), "statement", "income_statement", "isa24", unit="VND/share"),
    FinancialMetric("ebit", "EBIT", ("ebit", "lợi nhuận trước lãi vay và thuế"), "statement", "income_statement", "ebit"),
    FinancialMetric("ebitda", "EBITDA", ("ebitda", "lợi nhuận trước lãi vay thuế khấu hao và phân bổ"), "statement", "income_statement", "ebitda"),
    FinancialMetric("capital_expenditure_cash_outflow", "Tiền chi mua TSCĐ và tài sản dài hạn", ("tiền chi mua tài sản cố định", "tiền chi để mua sắm tài sản cố định", "chi mua tscđ", "capital expenditure", "capex"), "statement", "cash_flow", "cfa23"),
    FinancialMetric("proceeds_from_fixed_asset_disposals", "Tiền thu từ thanh lý TSCĐ", ("tiền thu từ thanh lý tài sản cố định", "thu từ thanh lý tài sản cố định", "thanh lý tài sản cố định", "proceeds from disposals of fixed assets"), "statement", "cash_flow", "cfa20"),
    FinancialMetric("proceeds_from_borrowings", "Tiền vay nhận được", ("tiền thu từ đi vay", "tiền vay nhận được", "proceeds from borrowings"), "statement", "cash_flow", "cfa29"),
    FinancialMetric("repayments_of_borrowings", "Tiền trả nợ gốc vay", ("tiền trả nợ gốc vay", "nợ gốc vay", "trả nợ vay", "repayments of borrowings"), "statement", "cash_flow", "cfa30"),
    FinancialMetric("dividends_paid", "Cổ tức và lợi nhuận đã trả", ("cổ tức đã trả", "lợi nhuận đã trả cho chủ sở hữu", "dividends paid"), "statement", "cash_flow", "cfa32"),
    FinancialMetric("free_cash_flow", "Dòng tiền tự do (FCF)", ("dòng tiền tự do", "free cash flow", "fcf"), "derived", unit="VND", operand_keys=("operating_cash_flow", "capital_expenditure_cash_outflow"), formula="operating_cash_flow + capital_expenditure_cash_outflow"),
    FinancialMetric("non_current_assets_ratio", "Tỷ trọng tài sản dài hạn", ("tỷ trọng tài sản dài hạn", "tài sản dài hạn chiếm bao nhiêu phần trăm", "non-current assets to total assets"), "derived", unit="%", operand_keys=("non_current_assets", "total_assets"), formula="non_current_assets / total_assets * 100"),
    FinancialMetric("debt_to_assets", "Nợ phải trả trên tổng tài sản", ("nợ phải trả trên tổng tài sản", "tỷ lệ nợ trên tổng tài sản", "debt to assets"), "derived", unit="%", operand_keys=("total_liabilities", "total_assets"), formula="total_liabilities / total_assets * 100"),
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
    FinancialMetric("current_ratio", "Hệ số thanh toán hiện hành", ("hệ số thanh toán hiện hành", "khả năng thanh toán hiện hành", "current ratio"), "ratio", ratio_column="current_ratio", unit="x"),
    FinancialMetric("quick_ratio", "Hệ số thanh toán nhanh", ("hệ số thanh toán nhanh", "khả năng thanh toán nhanh", "quick ratio"), "ratio", ratio_column="quick_ratio", unit="x"),
    FinancialMetric("debt_equity", "Nợ phải trả trên vốn chủ sở hữu", ("nợ trên vốn chủ sở hữu", "debt to equity", "debt/equity", "d/e"), "ratio", ratio_column="debt_equity", unit="x"),
    FinancialMetric("borrowing_equity", "Nợ vay trên vốn chủ sở hữu", ("nợ vay trên vốn chủ sở hữu", "vay trên vốn chủ sở hữu", "borrowings to equity"), "ratio", ratio_column="borrowing_equity", unit="x"),
    FinancialMetric("interest_coverage", "Khả năng thanh toán lãi vay", ("khả năng thanh toán lãi vay", "interest coverage"), "ratio", ratio_column="interest_coverage", unit="x"),
    FinancialMetric("roic", "ROIC", ("roic", "return on invested capital"), "ratio", ratio_column="roic", unit="%"),
    FinancialMetric("asset_turnover", "Vòng quay tổng tài sản", ("vòng quay tổng tài sản", "vòng quay tài sản", "asset turnover"), "ratio", ratio_column="asset_turnover", unit="x"),
    FinancialMetric("receivables_days", "Số ngày phải thu", ("số ngày phải thu", "số ngày thu tiền bình quân", "receivables days", "dso"), "ratio", ratio_column="receivables_days", unit="days"),
    FinancialMetric("inventory_days", "Số ngày tồn kho", ("số ngày tồn kho", "inventory days", "dio"), "ratio", ratio_column="inventory_days", unit="days"),
    FinancialMetric("payables_days", "Số ngày phải trả", ("số ngày phải trả", "số ngày thanh toán bình quân", "payables days", "dpo"), "ratio", ratio_column="payables_days", unit="days"),
    FinancialMetric("cash_conversion_cycle", "Chu kỳ chuyển đổi tiền mặt", ("chu kỳ chuyển đổi tiền mặt", "cash conversion cycle", "ccc"), "derived", unit="days", operand_keys=("receivables_days", "inventory_days", "payables_days"), formula="receivables_days + inventory_days - payables_days"),
    FinancialMetric("inventory_turnover", "Vòng quay hàng tồn kho", ("vòng quay hàng tồn kho", "inventory turnover"), "derived", unit="x", operand_keys=("inventory_days",), formula="365 / inventory_days"),
    FinancialMetric("receivables_turnover", "Vòng quay khoản phải thu", ("vòng quay khoản phải thu", "receivables turnover"), "derived", unit="x", operand_keys=("receivables_days",), formula="365 / receivables_days"),
    FinancialMetric("ev_ebitda", "EV/EBITDA", ("ev/ebitda", "ev ebitda"), "ratio", ratio_column="ev_ebitda", unit="x"),
)
_BY_KEY = {item.key: item for item in METRICS}


def metric_descendant_keys(metric_key: str) -> tuple[str, ...]:
    """Return governed descendants in stable registry order.

    The registry stores only direct parents. Traversal is bounded by the
    registry size and fails closed if malformed metadata introduces a cycle.
    """
    if metric_key not in _BY_KEY:
        return ()
    descendants: list[str] = []
    frontier = [metric_key]
    visited = {metric_key}
    while frontier:
        parent = frontier.pop(0)
        for metric in METRICS:
            if metric.parent_key != parent or metric.key in visited:
                continue
            visited.add(metric.key)
            descendants.append(metric.key)
            frontier.append(metric.key)
    return tuple(descendants)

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
        matched_spans: dict[str, list[tuple[int, int]]] = {}
        for item in METRICS:
            aliases = (item.key, *item.aliases)
            spans = [
                match.span()
                for alias in aliases
                if _fold(alias)
                for match in re.finditer(
                    rf"(?<![a-z0-9]){re.escape(_fold(alias))}(?![a-z0-9])"
                    if re.fullmatch(r"[a-z0-9_./-]+", _fold(alias))
                    else re.escape(_fold(alias)),
                    text,
                )
            ]
            if spans:
                resolved.append(item.key)
                matched_spans[item.key] = spans
        # The total-income alias is also a prefix of attributable income.
        # It is a separate request only when it appears outside that longer
        # phrase; an explicit question asking for both metrics keeps both.
        total_spans = matched_spans.get("net_income_after_tax", ())
        attributable_spans = matched_spans.get("net_income_attributable", ())
        if total_spans and attributable_spans and all(
            any(owner_start <= start and end <= owner_end for owner_start, owner_end in attributable_spans)
            for start, end in total_spans
        ):
            resolved.remove("net_income_after_tax")
        loan_spans = matched_spans.get("customer_loans", ())
        margin_spans = matched_spans.get("margin_lending", ())
        if loan_spans and margin_spans and all(
            any(owner_start <= start and end <= owner_end for owner_start, owner_end in margin_spans)
            for start, end in loan_spans
        ):
            resolved.remove("customer_loans")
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
    derived_specs = [item for item in specs if item.source == "derived"]
    fallback_metrics: list[str] = []
    actual_periods: set[tuple[int, int]] = set()
    with structured_connection().cursor() as cursor:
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
        for spec in derived_specs:
            if spec.key == "free_cash_flow":
                cursor.execute(
                    """SELECT year, period,
                              MAX(value) FILTER (WHERE field_code='cfa18') AS operating_cash_flow,
                              MAX(value) FILTER (WHERE field_code='cfa23') AS capital_expenditure_cash_outflow
                       FROM equity_core.stock_statements
                       WHERE symbol=%s AND frequency='quarter' AND stmt_type='cash_flow'
                         AND field_code IN ('cfa18','cfa23')
                         AND (year < %s OR (year = %s AND period <= %s))
                       GROUP BY year, period
                       HAVING COUNT(*) FILTER (WHERE field_code='cfa18' AND value IS NOT NULL) > 0
                          AND COUNT(*) FILTER (WHERE field_code='cfa23' AND value IS NOT NULL) > 0
                       ORDER BY year DESC, period DESC LIMIT 1""",
                    [symbol.upper(), year, year, period],
                )
                row = cursor.fetchone()
                if row is None:
                    missing.append(spec.key)
                    continue
                actual_year, actual_quarter = int(row[0]), int(row[1])
                operands = {
                    "operating_cash_flow": str(row[2]),
                    "capital_expenditure_cash_outflow": str(row[3]),
                }
                value = Decimal(operands["operating_cash_flow"]) + Decimal(
                    operands["capital_expenditure_cash_outflow"]
                )
                source = "equity_core.stock_statements"
                field_codes = ("cfa18", "cfa23")
            elif spec.key == "cash_conversion_cycle":
                cursor.execute(
                    """SELECT year, period, receivables_days, inventory_days, payables_days
                       FROM equity_ratios.stock_ratios
                       WHERE symbol=%s AND frequency='quarter'
                         AND receivables_days IS NOT NULL
                         AND inventory_days IS NOT NULL
                         AND payables_days IS NOT NULL
                         AND (year < %s OR (year = %s AND period <= %s))
                       ORDER BY year DESC, period DESC LIMIT 1""",
                    [symbol.upper(), year, year, period],
                )
                row = cursor.fetchone()
                if row is None:
                    missing.append(spec.key)
                    continue
                actual_year, actual_quarter = int(row[0]), int(row[1])
                operands = {
                    "receivables_days": str(row[2]),
                    "inventory_days": str(row[3]),
                    "payables_days": str(row[4]),
                }
                value = (
                    Decimal(operands["receivables_days"])
                    + Decimal(operands["inventory_days"])
                    - Decimal(operands["payables_days"])
                )
                source = "equity_ratios.stock_ratios"
                field_codes = ("receivables_days", "inventory_days", "payables_days")
            elif spec.key in {"inventory_turnover", "receivables_turnover"}:
                days_column, days_key = (
                    ("inventory_days", "inventory_days")
                    if spec.key == "inventory_turnover"
                    else ("receivables_days", "receivables_days")
                )
                cursor.execute(
                    f"""SELECT year, period, {days_column}
                        FROM equity_ratios.stock_ratios
                        WHERE symbol=%s AND frequency='quarter'
                          AND {days_column} IS NOT NULL AND {days_column} <> 0
                          AND (year < %s OR (year = %s AND period <= %s))
                        ORDER BY year DESC, period DESC LIMIT 1""",
                    [symbol.upper(), year, year, period],
                )
                row = cursor.fetchone()
                if row is None:
                    missing.append(spec.key)
                    continue
                actual_year, actual_quarter = int(row[0]), int(row[1])
                operands = {days_key: str(row[2])}
                value = (Decimal("365") / Decimal(str(row[2]))).quantize(Decimal("0.01"))
                source = "equity_ratios.stock_ratios"
                field_codes = (days_column,)
            elif spec.key in {"non_current_assets_ratio", "debt_to_assets"}:
                numerator_code, numerator_key = (
                    ("bsa23", "non_current_assets")
                    if spec.key == "non_current_assets_ratio"
                    else ("bsa54", "total_liabilities")
                )
                cursor.execute(
                    f"""SELECT year, period,
                               MAX(value) FILTER (WHERE field_code='{numerator_code}') AS numerator,
                               MAX(value) FILTER (WHERE field_code='bsa53') AS total_assets
                        FROM equity_core.stock_statements
                        WHERE symbol=%s AND frequency='quarter' AND stmt_type='balance_sheet'
                          AND field_code IN ('{numerator_code}','bsa53')
                          AND (year < %s OR (year = %s AND period <= %s))
                        GROUP BY year, period
                        HAVING COUNT(*) FILTER (WHERE field_code='{numerator_code}' AND value IS NOT NULL) > 0
                           AND COUNT(*) FILTER (WHERE field_code='bsa53' AND value IS NOT NULL) > 0
                        ORDER BY year DESC, period DESC LIMIT 1""",
                    [symbol.upper(), year, year, period],
                )
                row = cursor.fetchone()
                if row is None or Decimal(str(row[3])) == 0:
                    missing.append(spec.key)
                    continue
                actual_year, actual_quarter = int(row[0]), int(row[1])
                operands = {numerator_key: str(row[2]), "total_assets": str(row[3])}
                value = (
                    Decimal(str(row[2])) / Decimal(str(row[3])) * Decimal("100")
                ).quantize(Decimal("0.01"))
                source = "equity_core.stock_statements"
                field_codes = (numerator_code, "bsa53")
            else:  # Every derived metric must have an explicit governed executor.
                missing.append(spec.key)
                continue
            if (actual_year, actual_quarter) != (year, period):
                fallback_metrics.append(spec.key)
            actual_periods.add((actual_year, actual_quarter))
            facts.append({
                "metric": spec.key,
                "label": spec.label,
                "value": str(value),
                "unit": spec.unit,
                "year": actual_year,
                "period": f"Q{actual_quarter}",
                "field_code": list(field_codes),
                "statement_type": "derived",
                "source": source,
                "source_authority": "calculated_from_governed_structured_data",
                "claim_type": "derived",
                "formula": spec.formula,
                "operands": operands,
            })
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
