"""Bounded Vietnamese intent helpers for deterministic R1 capabilities.

These functions compile user wording into typed, allowlisted execution inputs.
They do not retrieve data or make policy decisions on behalf of a capability.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class TemporalIntent:
    """Separate the requested observation period from the knowledge horizon."""

    requested_as_of: str
    knowledge_as_of: str
    period_explicit: bool

    @property
    def explicit(self) -> bool:
        """Backward-compatible alias for callers that only care about period wording."""
        return self.period_explicit


_QUARTER_RE = re.compile(r"\b(?:quý|quy|q|quarter)\s*([1-4])\s*(?:năm|nam|of|year)?\s*(20\d{2})\b", re.IGNORECASE)
_QUARTER_ZH_RE = re.compile(r"(20\d{2})\s*年\s*第?\s*([1-4])\s*(?:季度|季)", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(?:năm|nam|year)\s*(20\d{2})\b", re.IGNORECASE)
_YEAR_ZH_RE = re.compile(r"(20\d{2})\s*年", re.IGNORECASE)


def resolve_temporal_intent(text: str, explicit_as_of: str | None = None) -> TemporalIntent:
    """Resolve the narrow period vocabulary R1 can represent safely.

    ``known_as_of`` is the latest information the answer may use; it is not the
    observation period requested in the sentence. Quarter and annual wording
    therefore remain effective even when the API pins a later knowledge
    horizon for a reproducible evaluation.
    """
    knowledge_as_of = explicit_as_of or date.today().isoformat()
    quarter = _QUARTER_RE.search(text)
    if quarter:
        value, year = int(quarter.group(1)), int(quarter.group(2))
        month = value * 3
        requested_as_of = date(year, month, calendar.monthrange(year, month)[1]).isoformat()
        return TemporalIntent(requested_as_of, knowledge_as_of, True)
    quarter_zh = _QUARTER_ZH_RE.search(text)
    if quarter_zh:
        year, value = int(quarter_zh.group(1)), int(quarter_zh.group(2))
        month = value * 3
        requested_as_of = date(year, month, calendar.monthrange(year, month)[1]).isoformat()
        return TemporalIntent(requested_as_of, knowledge_as_of, True)
    year = _YEAR_RE.search(text)
    if year:
        requested_as_of = date(int(year.group(1)), 12, 31).isoformat()
        return TemporalIntent(requested_as_of, knowledge_as_of, True)
    year_zh = _YEAR_ZH_RE.search(text)
    if year_zh:
        requested_as_of = date(int(year_zh.group(1)), 12, 31).isoformat()
        return TemporalIntent(requested_as_of, knowledge_as_of, True)
    return TemporalIntent(knowledge_as_of, knowledge_as_of, False)


def narrow_metric_obligations(text: str, metrics: list[str]) -> list[str]:
    """Prevent a specific requested metric from expanding to adjacent metrics."""
    folded = text.casefold()
    if any(term in folded for term in ("biên lợi nhuận ròng", "bien loi nhuan rong", "net margin", "净利率", "淨利率")):
        return [metric for metric in metrics if metric != "gross_margin"]
    if any(term in folded for term in ("biên lợi nhuận gộp", "bien loi nhuan gop", "gross margin", "毛利率")):
        return [metric for metric in metrics if metric != "net_margin"]
    return list(dict.fromkeys(metrics))


def is_macro_request(text: str) -> bool:
    folded = text.casefold()
    # Only the curated series mapped below are publishable. Broader macro
    # interpretation is recognized so it can degrade within macro_series
    # instead of being misrouted to a ticker-based capability.
    return any(term in folded for term in (
        "gdp",
        "lạm phát", "lam phat",
        "tăng trưởng kinh tế", "tang truong kinh te",
        "lãi suất", "lai suat",
        "tỷ giá", "ty gia", "usd/vnd", "usd vnd",
        "tăng trưởng tín dụng", "tang truong tin dung",
        "fdi", "giải ngân fdi", "giai ngan fdi",
        "cán cân thương mại", "can can thuong mai",
        "chính sách tiền tệ", "chinh sach tien te",
        "triển vọng kinh tế", "trien vong kinh te",
        "pmi",
        "inflation", "interest rate", "exchange rate", "credit growth", "monetary policy", "economic outlook",
        "通胀", "通脹", "利率", "汇率", "匯率", "信贷增长", "信貸成長", "货币政策", "貨幣政策", "经济展望", "經濟展望",
    ))


def resolve_macro_metric_codes(text: str) -> list[str]:
    """Map bounded investor wording to the curated macro observation allowlist."""
    folded = text.casefold()
    rules = (
        (("gdp", "tăng trưởng kinh tế", "tang truong kinh te"), "yoy_real_gdp_total"),
        (("lạm phát", "lam phat", "cpi", "inflation", "通胀", "通脹"), "cpi_yoy"),
        (("lãi suất", "lai suat", "qua đêm", "qua dem", "interest rate", "利率"), "term_on"),
        (("tỷ giá", "ty gia", "usd/vnd", "usd vnd", "exchange rate", "汇率", "匯率"), "fx_ban_vnd_usd_vcb"),
        (("tăng trưởng tín dụng", "tang truong tin dung", "tín dụng", "tin dung"), "credit_outstanding"),
        (("fdi",), "yoy_fdi_disbursement"),
        (("xuất khẩu", "xuat khau"), "yoy_exp_total"),
        (("nhập khẩu", "nhap khau"), "yoy_imp_total"),
        (("pmi",), "pmi"),
    )
    return [code for phrases, code in rules if any(phrase in folded for phrase in phrases)]


def is_market_snapshot_request(text: str) -> bool:
    folded = text.casefold()
    return any(phrase in folded for phrase in (
        "vn-index", "vnindex", "thị trường hôm nay", "thi truong hom nay",
        "thị trường chứng khoán", "thi truong chung khoan", "độ rộng thị trường",
        "do rong thi truong", "khối ngoại", "khoi ngoai", "thanh khoản thị trường",
        "thanh khoan thi truong",
        "market today", "market breadth", "foreign investors", "market liquidity",
        "今日市场", "今日市場", "市场广度", "市場廣度", "外资", "外資", "市场流动性", "市場流動性",
    ))


def is_financial_results_summary_request(text: str) -> bool:
    folded = text.casefold()
    return any(term in folded for term in ("kết quả kinh doanh", "ket qua kinh doanh", "kqkd"))


def financial_document_metadata_obligations(text: str) -> list[str]:
    """Return document-level obligations unavailable in the structured dataset."""
    folded = text.casefold()
    rules = (
        (("hợp nhất", "hop nhat", "riêng lẻ", "rieng le", "consolidated", "standalone", "合并", "合併", "单体", "個別"), "consolidation_scope"),
        (("kiểm toán", "kiem toan", "soát xét", "soat xet", "audited"), "audit_status"),
        (("ngày công bố", "ngay cong bo", "published at", "publication date"), "publication_date"),
        (("điều chỉnh", "dieu chinh", "restated", "restatement", "superseded"), "revision_history"),
    )
    return [name for phrases, name in rules if any(phrase in folded for phrase in phrases)]


def is_performance_summary_request(text: str) -> bool:
    folded = text.casefold()
    return any(term in folded for term in ("kết quả kinh doanh", "ket qua kinh doanh", "kqkd", "tổng quan tài chính", "tong quan tai chinh", "financial performance", "financial overview", "业绩", "業績", "财务概览", "財務概覽"))


def is_valuation_snapshot_request(text: str) -> bool:
    folded = text.casefold()
    return any(term in folded for term in ("định giá", "dinh gia", "valuation", "valuation snapshot", "snapshot định giá", "snapshot dinh gia", "估值", "估值快照"))


def is_profile_comparison_request(text: str) -> bool:
    folded = text.casefold()
    return any(term in folded for term in ("so sánh ngành", "so sanh nganh", "thuộc ngành", "thuoc nganh", "hồ sơ doanh nghiệp", "ho so doanh nghiep", "industry comparison", "company profile", "which industry", "行业比较", "行業比較", "的行业", "的產業", "公司档案", "公司檔案", "属于哪个行业", "屬於哪個產業"))


def is_corporate_action_request(text: str) -> bool:
    folded = text.casefold()
    return any(term in folded for term in ("cổ tức", "co tuc", "quyền mua", "quyen mua", "chia cổ phiếu", "chia co phieu", "đại hội", "dai hoi", "corporate action", "dividend", "rights issue", "stock split", "股息", "股利", "配股", "拆股", "公司行动", "公司行動"))


def is_factor_ranking_request(text: str) -> bool:
    folded = text.casefold()
    return any(term in folded for term in ("xếp hạng factor", "xep hang factor", "factor ranking", "top factor", "xếp hạng cổ phiếu theo factor", "xep hang co phieu theo factor", "因子排名", "因子排行"))
