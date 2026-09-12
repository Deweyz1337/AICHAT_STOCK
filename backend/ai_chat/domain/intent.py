"""Bounded Vietnamese intent helpers for deterministic R1 capabilities.

These functions compile user wording into typed, allowlisted execution inputs.
They do not retrieve data or make policy decisions on behalf of a capability.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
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


_QUARTER_RE = re.compile(r"\b(?:quý|quy|q|quarter)\s*(IV|III|II|I|[1-4])\s*(?:[/\-]|năm|nam|of|year)?\s*(20\d{2})\b", re.IGNORECASE)
_QUARTER_ZH_RE = re.compile(r"(20\d{2})\s*年\s*第?\s*([1-4])\s*(?:季度|季)", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(?:năm|nam|year)\s*(20\d{2})\b", re.IGNORECASE)
_YEAR_ZH_RE = re.compile(r"(20\d{2})\s*年", re.IGNORECASE)
_DATE_DMY_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b")
_DATE_ISO_RE = re.compile(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b")
_YTD_RE = re.compile(r"\b(?:lũy\s+kế|luỹ\s+kế|luy\s+ke)\s*(\d{1,2})\s*(?:tháng|thang)\s*(?:năm|nam)?\s*(20\d{2})\b", re.IGNORECASE)

# A scope attaches to the report or legal entity. A request to return separate
# values, or a standalone quarter, does not request standalone statements.
_REPORT_SCOPE_RE = re.compile(
    r"(?P<scope>hợp\s+nhất|hop\s+nhat|consolidated|riêng\s+lẻ|rieng\s+le|standalone|separate)\b"
    r"|(?:bctc|báo\s+cáo(?:\s+tài\s+chính)?|bao\s+cao(?:\s+tai\s+chinh)?|phạm\s+vi|pham\s+vi)\s+(?P<report_scope>riêng|rieng)\b"
    r"|^(?:còn\s+|con\s+)?(?P<terse_scope>riêng|rieng)\s*(?:[.?!]|$)",
    re.IGNORECASE,
)


def _fold_text(value: str) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    return "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )


def reporting_scope_spans(text: str) -> tuple[tuple[int, int, str], ...]:
    matches = []
    for match in _REPORT_SCOPE_RE.finditer(text):
        group = next(key for key in ("scope", "report_scope", "terse_scope") if match.group(key))
        value = _fold_text(match.group(group))
        # English "standalone quarter" describes duration rather than entity.
        if value == "standalone" and re.match(r"\s+quarter\b", text[match.end():], re.IGNORECASE):
            continue
        matches.append((*match.span(group), "consolidated" if value in {"hop nhat", "consolidated"} else "separate"))
    # Preserve paired shorthand: "tổng tài sản riêng và hợp nhất".
    for match in re.finditer(r"\b(?:riêng|rieng)\b(?=\s+(?:và|va|hay|/)\s+(?:hợp\s+nhất|hop\s+nhat))", text, re.IGNORECASE):
        matches.append((*match.span(), "separate"))
    return tuple(sorted(set(matches)))


def reporting_scopes(text: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(scope for _, _, scope in reporting_scope_spans(text)))


def _source_cutoff_spans(text: str) -> tuple[tuple[int, int, str], ...]:
    folded = _fold_text(text)
    dates = r"(?:\d{1,2}[/-]\d{1,2}[/-]20\d{2}|20\d{2}-\d{1,2}-\d{1,2})"
    patterns = [rf"\b(?:cong bo|cong khai|published|disclosed)\s+(?:den|truoc|by|before)\s+(?:het\s+)?(?:ngay\s+)?(?P<date>{dates})"]
    if re.search(r"\b(?:cong bo|cong khai|published|disclosed)\b", folded):
        patterns.append(rf"\b(?:tai thoi diem|moc thong tin|as of)\s+(?:ngay\s+)?(?P<date>{dates})")
    found = []
    for pattern in patterns:
        for match in re.finditer(pattern, folded):
            raw = match.group("date")
            try:
                parts = re.split(r"[/-]", raw)
                parsed = date(*map(int, parts if len(parts[0]) == 4 else reversed(parts)))
            except ValueError:
                continue
            found.append((*match.span("date"), parsed.isoformat()))
    return tuple(sorted(set(found)))


def source_knowledge_cutoff(text: str, explicit: str | None = None) -> str | None:
    """Keep the strictest explicit source horizon, independent of observations."""
    values = [value for _, _, value in _source_cutoff_spans(text)]
    if explicit:
        values.append(explicit)
    return min(values) if values else None


def observation_text(text: str) -> str:
    """Mask only source-horizon dates before extracting financial periods."""
    for start, end, _ in reversed(_source_cutoff_spans(text)):
        text = text[:start] + " " * (end - start) + text[end:]
    return text


def resolve_temporal_intent(text: str, explicit_as_of: str | None = None) -> TemporalIntent:
    """Resolve the narrow period vocabulary R1 can represent safely.

    ``known_as_of`` is the latest information the answer may use; it is not the
    observation period requested in the sentence. Quarter and annual wording
    therefore remain effective even when the API pins a later knowledge
    horizon for a reproducible evaluation.
    """
    knowledge_as_of = source_knowledge_cutoff(text, explicit_as_of) or date.today().isoformat()
    text = observation_text(text)
    exact_dmy = _DATE_DMY_RE.search(text)
    if exact_dmy:
        day, month, year = map(int, exact_dmy.groups())
        try:
            requested_as_of = date(year, month, day).isoformat()
        except ValueError:
            pass
        else:
            return TemporalIntent(requested_as_of, knowledge_as_of, True)
    exact_iso = _DATE_ISO_RE.search(text)
    if exact_iso:
        year, month, day = map(int, exact_iso.groups())
        try:
            requested_as_of = date(year, month, day).isoformat()
        except ValueError:
            pass
        else:
            return TemporalIntent(requested_as_of, knowledge_as_of, True)
    quarter = _QUARTER_RE.search(text)
    if quarter:
        token = quarter.group(1).upper()
        value = int(token) if token.isdigit() else {"I": 1, "II": 2, "III": 3, "IV": 4}[token]
        year = int(quarter.group(2))
        month = value * 3
        requested_as_of = date(year, month, calendar.monthrange(year, month)[1]).isoformat()
        return TemporalIntent(requested_as_of, knowledge_as_of, True)
    quarter_zh = _QUARTER_ZH_RE.search(text)
    if quarter_zh:
        year, value = int(quarter_zh.group(1)), int(quarter_zh.group(2))
        month = value * 3
        requested_as_of = date(year, month, calendar.monthrange(year, month)[1]).isoformat()
        return TemporalIntent(requested_as_of, knowledge_as_of, True)
    ytd = _YTD_RE.search(text)
    if ytd and 1 <= int(ytd.group(1)) <= 12:
        month, year = map(int, ytd.groups())
        return TemporalIntent(date(year, month, calendar.monthrange(year, month)[1]).isoformat(), knowledge_as_of, True)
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
    # ``Vay ngân hàng ngắn hạn`` is a note-table child row, not the balance
    # sheet aggregate ``Vay ngắn hạn``.  Substring alias matching can discover
    # the aggregate, but it must not let R1 answer a more specific question
    # with the parent value (or an older parent value).
    if (
        any(term in folded for term in ("vay ngân hàng", "short-term bank borrowings", "short term bank borrowings"))
        and any(term in folded for term in ("ngắn hạn", "short-term", "short term"))
    ):
        metrics = [metric for metric in metrics if metric != "short_term_borrowings"]
    if any(term in folded for term in (
        "tỷ trọng tài sản dài hạn", "tài sản dài hạn chiếm bao nhiêu phần trăm",
        "non-current assets to total assets",
    )):
        return [metric for metric in metrics if metric == "non_current_assets_ratio"]
    if any(term in folded for term in (
        "nợ phải trả trên tổng tài sản", "tỷ lệ nợ trên tổng tài sản",
        "debt to assets",
    )):
        return [metric for metric in metrics if metric == "debt_to_assets"]
    if "doanh thu thuần" in folded or "net revenue" in folded:
        metrics = [metric for metric in metrics if metric != "operating_revenue"]
    if "doanh thu hoạt động tài chính" in folded or "financial income" in folded:
        metrics = [
            metric
            for metric in metrics
            if metric not in {"operating_revenue", "net_revenue"}
        ]
    if any(term in folded for term in (
        "dự phòng giảm giá hàng tồn kho", "inventory allowance",
        "allowance for decline in inventories",
    )):
        metrics = [metric for metric in metrics if metric != "net_inventories"]
    if any(term in folded for term in (
        "nguyên giá", "hao mòn lũy kế", "khấu hao lũy kế",
    )) and any(metric in metrics for metric in (
        "tangible_fixed_assets_cost", "tangible_fixed_assets_depreciation",
    )):
        metrics = [metric for metric in metrics if metric != "fixed_assets"]
    if any(term in folded for term in (
        "tài sản cố định hữu hình còn lại", "tscđ hữu hình còn lại",
        "net tangible fixed assets",
    )):
        metrics = [metric for metric in metrics if metric != "fixed_assets"]
    if "vòng quay hàng tồn kho" in folded or "inventory turnover" in folded:
        metrics = [metric for metric in metrics if metric != "net_inventories"]
    if "lợi nhuận sau thuế chưa phân phối" in folded:
        metrics = [metric for metric in metrics if metric != "net_income_after_tax"]
    if any(term in folded for term in (
        "lợi nhuận sau thuế thuộc về cổ đông công ty mẹ",
        "lợi nhuận sau thuế cổ đông công ty mẹ",
        "net income attributable",
    )):
        metrics = [metric for metric in metrics if metric != "net_income_after_tax"]
    if any(term in folded for term in (
        "mua sắm tài sản cố định", "chi mua tscđ", "capital expenditure", "capex",
        "thanh lý tài sản cố định", "disposals of fixed assets",
    )):
        metrics = [metric for metric in metrics if metric != "fixed_assets"]
    if any(term in folded for term in (
        "nợ vay trên vốn chủ sở hữu", "vay trên vốn chủ sở hữu",
        "borrowings to equity",
    )):
        metrics = [metric for metric in metrics if metric != "equity"]
    if any(term in folded for term in ("biên lợi nhuận ròng", "bien loi nhuan rong", "net margin", "净利率", "淨利率")):
        return [metric for metric in metrics if metric != "gross_margin"]
    if any(term in folded for term in ("biên lợi nhuận gộp", "bien loi nhuan gop", "gross margin", "毛利率")):
        return [metric for metric in metrics if metric not in {"net_margin", "gross_profit"}]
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
    folded = _fold_text(text)
    return any(term in folded for term in (
        "dinh gia", "valuation", "valuation snapshot", "snapshot dinh gia",
        "von hoa", "market cap", "market capitalization", "估值", "估值快照", "市值",
    ))


def is_macro_impact_request(text: str) -> bool:
    """Identify causal company-impact questions that a macro snapshot cannot answer."""
    folded = _fold_text(text)
    impact = any(term in folded for term in (
        "anh huong", "tac dong", "rui ro", "sensitivity", "impact", "exposure",
    ))
    company_context = any(term in folded for term in (
        "doanh nghiep", "cong ty", "chi phi von", "loi nhuan", "doanh thu",
    ))
    return impact and company_context and is_macro_request(text)


def is_profile_comparison_request(text: str) -> bool:
    folded = text.casefold()
    return any(term in folded for term in ("so sánh ngành", "so sanh nganh", "thuộc ngành", "thuoc nganh", "hồ sơ doanh nghiệp", "ho so doanh nghiep", "industry comparison", "company profile", "which industry", "行业比较", "行業比較", "的行业", "的產業", "公司档案", "公司檔案", "属于哪个行业", "屬於哪個產業"))


def is_corporate_action_request(text: str) -> bool:
    folded = text.casefold()
    return any(term in folded for term in ("cổ tức", "co tuc", "quyền mua", "quyen mua", "chia cổ phiếu", "chia co phieu", "đại hội", "dai hoi", "corporate action", "dividend", "rights issue", "stock split", "股息", "股利", "配股", "拆股", "公司行动", "公司行動"))


def is_factor_ranking_request(text: str) -> bool:
    folded = text.casefold()
    return any(term in folded for term in ("xếp hạng factor", "xep hang factor", "factor ranking", "top factor", "xếp hạng cổ phiếu theo factor", "xep hang co phieu theo factor", "因子排名", "因子排行"))
