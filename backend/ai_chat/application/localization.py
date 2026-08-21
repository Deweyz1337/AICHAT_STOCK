"""Locale boundary for deterministic Chat answers.

Facts, metric identifiers and evidence stay canonical. Only intent-facing copy
and presentation are localized, so every locale publishes the same numbers.
"""

from __future__ import annotations

from typing import Any

from ai_chat.domain.contracts import Answer


SUPPORTED_LOCALES = ("vi", "en", "zh-CN", "zh-TW")


def normalize_locale(value: str | None) -> str:
    folded = str(value or "vi").split(",", 1)[0].split(";", 1)[0].strip().replace("_", "-").casefold()
    aliases = {
        "vi": "vi", "vi-vn": "vi", "vn": "vi",
        "en": "en", "en-us": "en", "en-gb": "en",
        "cn": "zh-CN", "zh": "zh-CN", "zh-cn": "zh-CN", "zh-hans": "zh-CN",
        "tw": "zh-TW", "zh-tw": "zh-TW", "zh-hant": "zh-TW",
    }
    return aliases.get(folded, "vi")


_COPY = {
    "en": {
        "no_data": "Verified structured data is not sufficient for this request.",
        "clarify": "Please provide the stock ticker and a supported metric or task.",
        "disabled": "This capability is not enabled in the current environment.",
        "source_scope": "Figures and fiscal periods follow the CLAW structured dataset; document-level audit, consolidation, publication and revision metadata are not asserted.",
        "not_advice": "This is a published quantitative signal, not a return forecast or investment recommendation.",
        "current_profile": "This is the current master-data profile, not a historical point-in-time profile.",
        "historical_only": "Historical corporate actions (future events excluded):",
    },
    "zh-CN": {
        "no_data": "目前没有足够的已验证结构化数据回答此问题。",
        "clarify": "请提供股票代码以及系统支持的指标或任务。",
        "disabled": "当前环境尚未启用此功能。",
        "source_scope": "数值与财务期间以 CLAW 结构化数据为准；不推断审计、合并口径、发布日期或修订记录。",
        "not_advice": "该排名是已发布的量化信号，不代表收益预测或投资建议。",
        "current_profile": "这是当前主数据档案，不是历史时点档案。",
        "historical_only": "公司行动历史（不含未来事件）：",
    },
    "zh-TW": {
        "no_data": "目前沒有足夠的已驗證結構化資料回答此問題。",
        "clarify": "請提供股票代碼以及系統支援的指標或任務。",
        "disabled": "目前環境尚未啟用此功能。",
        "source_scope": "數值與財務期間以 CLAW 結構化資料為準；不推斷查核、合併口徑、發布日期或修訂紀錄。",
        "not_advice": "該排名是已發布的量化訊號，不代表報酬預測或投資建議。",
        "current_profile": "這是目前主資料檔案，不是歷史時點檔案。",
        "historical_only": "公司行動歷史（不含未來事件）：",
    },
}

_METRICS = {
    "operating_revenue": ("Operating revenue", "营业收入", "營業收入"),
    "net_revenue": ("Net revenue", "净收入", "淨收入"),
    "profit_before_tax": ("Profit before tax", "税前利润", "稅前利潤"),
    "net_income_after_tax": ("Net income after tax", "税后净利润", "稅後淨利"),
    "operating_cash_flow": ("Operating cash flow", "经营活动现金流", "營業活動現金流"),
    "investing_cash_flow": ("Investing cash flow", "投资活动现金流", "投資活動現金流"),
    "financing_cash_flow": ("Financing cash flow", "融资活动现金流", "籌資活動現金流"),
    "gross_margin": ("Gross margin", "毛利率", "毛利率"),
    "net_margin": ("Net margin", "净利率", "淨利率"),
    "roe": ("ROE", "净资产收益率（ROE）", "股東權益報酬率（ROE）"),
    "roa": ("ROA", "总资产收益率（ROA）", "總資產報酬率（ROA）"),
    "pe": ("P/E", "市盈率（P/E）", "本益比（P/E）"),
    "pb": ("P/B", "市净率（P/B）", "股價淨值比（P/B）"),
    "nim": ("Net interest margin (NIM)", "净息差（NIM）", "淨利差（NIM）"),
    "cost_to_income": ("Cost-to-income ratio (CIR)", "成本收入比（CIR）", "成本收入比（CIR）"),
    "npl_ratio": ("NPL ratio", "不良贷款率", "逾期放款比率"),
    "coverage_ratio": ("NPL coverage ratio", "拨备覆盖率", "備抵呆帳覆蓋率"),
    "yoy_real_gdp_total": ("Real GDP growth", "实际 GDP 增长", "實質 GDP 成長"),
    "cpi_yoy": ("CPI YoY", "CPI 同比", "CPI 年增率"),
    "pmi": ("PMI", "采购经理指数（PMI）", "採購經理人指數（PMI）"),
}


def localize_answer(answer: Answer, locale: str | None) -> Answer:
    locale = normalize_locale(locale)
    # Stable education is rendered from the localized, versioned registry.
    # Rewriting it here would discard the reviewed semantic content and would
    # also turn an unsupported education request into a ticker-centric prompt.
    if answer.capability_id == "stable_education":
        return answer
    # The executor localizes the structured half before composing it with a
    # localized curated explanation. Do not render the mixed answer a second
    # time and accidentally treat education metadata as numeric metric claims.
    if any(claim.get("output_type") == "education" for claim in answer.claims):
        return answer
    if locale == "vi":
        return answer
    copy = _COPY[locale]
    if answer.state in {"insufficient", "out_of_scope", "failed"}:
        text = copy["clarify"] if answer.degradation == "clarify" else copy["disabled"] if answer.degradation == "capability_clarification" else copy["no_data"]
        return _replace(answer, text)

    claims = list(answer.claims)
    capability = answer.capability_id
    if capability in {"financial_fact", "financial_ratio", "cash_flow", "financial_performance_summary", "comparison"}:
        title = {"en": "Verified structured financial data:", "zh-CN": "已验证的结构化财务数据：", "zh-TW": "已驗證的結構化財務資料："}[locale]
        lines = [title]
        for claim in claims:
            entity = f"{claim.get('ticker')} — " if claim.get("ticker") else ""
            lines.append(f"- {entity}{_metric_label(claim, locale)}: {_value(claim)} ({claim.get('period')} {claim.get('year')})")
        lines.append(copy["source_scope"])
        text = "\n".join(lines)
    elif capability == "macro_series":
        title = {"en": "Published macro data:", "zh-CN": "已发布的宏观数据：", "zh-TW": "已發布的總體經濟資料："}[locale]
        text = "\n".join([title, *[f"- {_metric_label(row, locale)}: {_value(row)} ({row.get('period')})" for row in claims]])
    elif capability == "market_snapshot":
        row = claims[0] if claims else {}
        title = {"en": "Market snapshot", "zh-CN": "市场快照", "zh-TW": "市場快照"}[locale]
        text = f"{title} {row.get('trading_date')}: VN-Index {row.get('vn_index_close')}, {row.get('vn_index_change_pct')}%; advances {row.get('advances')}, declines {row.get('declines')}."
    elif capability == "market_technical":
        row = claims[0] if claims else {}
        text = f"{row.get('ticker')}: close {row.get('close')} ({row.get('trading_date')}), change {row.get('change_pct')}%."
    elif capability == "screener":
        title = {"en": "Deterministic screener results:", "zh-CN": "确定性筛选结果：", "zh-TW": "確定性篩選結果："}[locale]
        text = title + " " + ", ".join(str(row.get("ticker")) for row in claims)
    elif capability == "factor_ic":
        text = "Factor IC: " + "; ".join(f"{row.get('factor')} IC {row.get('ic_mean')}, IC-IR {row.get('ic_ir')}, horizon {row.get('horizon')}" for row in claims)
    elif capability == "valuation_snapshot":
        row = claims[0] if claims else {}
        title = {"en": "Valuation snapshot", "zh-CN": "估值快照", "zh-TW": "估值快照"}[locale]
        sales_label = {"en": "sales/share", "zh-CN": "每股营收", "zh-TW": "每股營收"}[locale]
        text = f"{title} {row.get('ticker')} ({row.get('trading_date')}): P/E TTM {row.get('pe_ttm')}, P/B {row.get('pb')}, {sales_label} {row.get('sales_per_share')} VND, market cap {row.get('market_cap')} VND."
    elif capability == "company_profile_comparison":
        title = {"en": "Current company/industry profiles:", "zh-CN": "当前公司/行业档案：", "zh-TW": "目前公司/產業檔案："}[locale]
        text = "\n".join([title, *[f"- {row.get('symbol')}: {_i18n_value(row, 'company_name_i18n', locale, row.get('organ_name') or row.get('organ_short_name'))} — {_i18n_value(row, 'industry_name_i18n', locale, row.get('icb_name_path') or row.get('icb_name'))}" for row in claims], copy["current_profile"]])
    elif capability == "corporate_action_history":
        text = "\n".join([copy["historical_only"], *[f"- {row.get('exright_date') or row.get('public_date') or row.get('record_date')}: {_i18n_value(row, 'event_title_i18n', locale, row.get('event_title') or row.get('action_type'))}" for row in claims]])
    elif capability == "factor_ranking":
        title = {"en": "Published factor ranking:", "zh-CN": "已发布的因子排名：", "zh-TW": "已發布的因子排名："}[locale]
        text = "\n".join([title, *[f"- #{row.get('rank')} {row.get('symbol')}: {row.get('ic_score')} ({row.get('top_factors')})" for row in claims], copy["not_advice"]])
    elif capability == "document_explanation":
        # R2 is Vietnamese-only today. Preserve the verified grounded extract
        # rather than replacing it with an incorrect no-data response.
        text = answer.text
    else:
        text = copy["no_data"]
    return _replace(answer, text)


def _metric_label(claim: dict[str, Any], locale: str) -> str:
    labels = _METRICS.get(str(claim.get("metric")))
    if labels:
        return labels[{"en": 0, "zh-CN": 1, "zh-TW": 2}[locale]]
    return str(claim.get("label") or claim.get("metric") or "metric")


def _value(claim: dict[str, Any]) -> str:
    value = claim.get("value")
    unit = claim.get("unit")
    return f"{value} {unit}" if unit else str(value)


def _replace(answer: Answer, text: str) -> Answer:
    return Answer(answer.state, text, answer.capability_id, answer.claims, answer.evidence, answer.degradation)


def _i18n_value(row: dict[str, Any], field: str, locale: str, fallback: Any) -> str:
    values = row.get(field)
    if isinstance(values, dict):
        value = values.get(locale) or values.get("vi")
        if value:
            return str(value)
    return str(fallback or "")
