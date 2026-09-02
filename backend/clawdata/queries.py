import json
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from typing import Any

from clawdata.db import structured_connection

from clawdata.financial_field_registry import get_financial_field_registry

MAX_STOCK_OVERVIEW_LIMIT = 2000
MAX_DAILY_CANDLE_LIMIT = 500
MAX_FINANCIAL_REPORT_LIMIT = 12


def fetch_icb_levels(level: int, parent_code: str | None = None) -> list[dict[str, Any]]:
    clauses = ['icb.icb_level = %s']
    params: list[Any] = [level]
    if parent_code:
        clauses.append('icb.parent_icb_code = %s')
        params.append(parent_code)

    sql = f"""
        SELECT
            icb.icb_code,
            COALESCE(i18n.name_vi, icb.icb_name) AS icb_name,
            icb.parent_icb_code,
            i18n.name_en,
            i18n.name_zh_cn,
            i18n.name_zh_tw
        FROM equity_core.icb_industry icb
        LEFT JOIN tradingweb_ref.icb_i18n i18n
          ON i18n.icb_code = icb.icb_code
         AND i18n.is_active = true
        WHERE {' AND '.join(clauses)}
        ORDER BY icb.icb_code
    """
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql, params)
        rows = cursor.fetchall()

    return [
        {
            'id': row[0],
            'name': row[1],
            'name_en': row[3],
            'name_cn': row[4],
            'name_tw': row[5],
            'names': {
                'vn': row[1],
                'en': row[3],
                'cn': row[4],
                'tw': row[5],
            },
            'parent_icb_code': row[2],
        }
        for row in rows
    ]

STATEMENT_REPORT_TYPES = {
    'KQKD': 'income_statement',
    'CDKT': 'balance_sheet',
    'LCTT': 'cash_flow',
}

STATEMENT_ALLOWED_PREFIXES = {
    'KQKD': ('isa', 'isb', 'isi', 'iss', 'ebi', 'rtq'),
    'CDKT': ('bsa', 'bsb', 'bsi', 'bss'),
    'LCTT': ('cfa', 'cfb', 'cfi', 'cfs', 'ope'),
}

STATEMENT_PREFIX_RANK = {
    'KQKD': {'isa': 1, 'isb': 2, 'isi': 3, 'iss': 4, 'ebi': 5, 'rtq': 6},
    'CDKT': {'bsa': 1, 'bsb': 2, 'bsi': 3, 'bss': 4},
    'LCTT': {'cfa': 1, 'cfb': 2, 'cfi': 3, 'cfs': 4, 'ope': 5},
}

FINANCIAL_SCHEMA_PREFIXES = {
    'banking': {
        'KQKD': ('isa', 'isb', 'ebi', 'rtq'),
        'CDKT': ('bsa', 'bsb'),
        'LCTT': ('cfa', 'cfb', 'ope'),
    },
    'securities': {
        'KQKD': ('isa', 'iss', 'ebi', 'rtq'),
        'CDKT': ('bsa', 'bss'),
        'LCTT': ('cfa', 'cfs', 'ope'),
    },
    'insurance': {
        'KQKD': ('isa', 'isi', 'ebi', 'rtq'),
        'CDKT': ('bsa', 'bsi'),
        'LCTT': ('cfa', 'cfi', 'ope'),
    },
    'corporate': {
        'KQKD': ('isa', 'ebi', 'rtq'),
        'CDKT': ('bsa',),
        'LCTT': ('cfa', 'ope'),
    },
}

BANKING_RATIO_FIELDS = {
    'nim', 'cost_to_income', 'non_interest_ratio', 'casa', 'credit_growth',
    'deposit_growth', 'nii_growth', 'npl_ratio', 'coverage_ratio', 'loan_deposit',
    'provision_loan_ratio', 'provision_expense_ratio', 'car', 'yield_earn_asset',
    'cost_of_fund', 'net_fee_margin', 'total_loans', 'total_deposits',
}

NON_BANK_RATIO_FIELDS = {
    'current_ratio', 'cash_ratio', 'quick_ratio', 'debt_equity', 'borrowing_equity',
    'financial_leverage', 'interest_coverage', 'gross_margin', 'ebit_margin',
    'net_margin', 'roic', 'ebit', 'revenue_growth', 'asset_turnover', 'fa_turnover',
    'receivables_days', 'inventory_days', 'payables_days', 'ps', 'ev_ebitda', 'peg',
    'cash_cycle',
}

UNIVERSAL_RATIO_FIELDS = {
    'revenue', 'net_income', 'roe', 'roa', 'profit_growth', 'pe', 'pb', 'bvps',
    'eps', 'market_cap', 'shares_out', 'total_assets', 'total_liab', 'equity',
    'cf_lending_out', 'cf_lending_in',
}

RESERVED_RATIO_FIELDS = {'ryq54_reserved', 'ryq55_reserved'}

VERIFIED_STATEMENT_FIELD_CODES = {
    'CDKT': {
        'bsa1', 'bsa10', 'bsa11', 'bsa12', 'bsa13', 'bsa14', 'bsa15', 'bsa16',
        'bsa165', 'bsa17', 'bsa178', 'bsa18', 'bsa2', 'bsa209', 'bsa210',
        'bsa23', 'bsa24', 'bsa27', 'bsa29', 'bsa3', 'bsa30', 'bsa31', 'bsa32',
        'bsa36', 'bsa37', 'bsa38', 'bsa4', 'bsa40', 'bsa43', 'bsa45', 'bsa46',
        'bsa47', 'bsa49', 'bsa5', 'bsa50', 'bsa51', 'bsa52', 'bsa53', 'bsa54',
        'bsa55', 'bsa56', 'bsa57', 'bsa58', 'bsa59', 'bsa6', 'bsa60', 'bsa61',
        'bsa64', 'bsa66', 'bsa67', 'bsa7', 'bsa70', 'bsa72', 'bsa76', 'bsa78',
        'bsa79', 'bsa8', 'bsa80', 'bsa81', 'bsa82', 'bsa85', 'bsa86', 'bsa88',
        'bsa89', 'bsa9', 'bsa90', 'bsa96', 'bsb100', 'bsb101', 'bsb102',
        'bsb103', 'bsb104', 'bsb105', 'bsb106', 'bsb107', 'bsb108', 'bsb109',
        'bsb110', 'bsb111', 'bsb112', 'bsb113', 'bsb115', 'bsb116', 'bsb117',
        'bsb118', 'bsb121', 'bsb97', 'bsb98', 'bsb99', 'bss135', 'bss189',
        'bss212', 'bss214', 'bss215', 'bss216', 'bss217', 'bss224', 'bss226',
        'bss227', 'bss231', 'bss236', 'bss238', 'bss252', 'bss253', 'bss254',
        'bss255',
    },
    'KQKD': {
        'ebit', 'ebitda', 'isa1', 'isa10', 'isa102', 'isa11', 'isa12', 'isa13',
        'isa14', 'isa15', 'isa16', 'isa17', 'isa18', 'isa19', 'isa2', 'isa20',
        'isa21', 'isa22', 'isa23', 'isa24', 'isa3', 'isa4', 'isa5', 'isa6',
        'isa7', 'isa8', 'isa9', 'isb25', 'isb26', 'isb27', 'isb28', 'isb29',
        'isb30', 'isb31', 'isb32', 'isb33', 'isb34', 'isb35', 'isb36', 'isb37',
        'isb38', 'isb39', 'isb40', 'isb41', 'isi100', 'isi103', 'isi105',
        'isi106', 'isi107', 'isi108', 'isi109', 'isi111', 'isi114', 'isi176',
        'isi177', 'isi51', 'isi52', 'isi53', 'isi54', 'isi55', 'isi59', 'isi64',
        'isi65', 'isi66', 'isi67', 'isi71', 'isi75', 'isi76', 'isi77', 'isi86',
        'isi87', 'isi91', 'isi92', 'isi93', 'isi94', 'isi97', 'isi99', 'iss115',
        'iss116', 'iss117', 'iss118', 'iss119', 'iss120', 'iss121', 'iss122',
        'iss123', 'iss124', 'iss125', 'iss126', 'iss127', 'iss132', 'iss133',
        'iss134', 'iss135', 'iss137', 'iss138', 'iss139', 'iss141', 'iss142',
        'iss143', 'iss145', 'iss146', 'iss147', 'iss148', 'iss151', 'iss153',
        'iss154', 'iss155', 'iss157', 'iss164', 'iss165', 'iss168', 'iss42',
        'iss44', 'iss46', 'iss47', 'iss50', 'rtq29',
    },
    'LCTT': {
        'cfa1', 'cfa10', 'cfa105', 'cfa11', 'cfa12', 'cfa13', 'cfa14', 'cfa15',
        'cfa16', 'cfa17', 'cfa18', 'cfa19', 'cfa2', 'cfa20', 'cfa21', 'cfa22',
        'cfa23', 'cfa24', 'cfa25', 'cfa26', 'cfa27', 'cfa29', 'cfa3', 'cfa30',
        'cfa31', 'cfa32', 'cfa34', 'cfa35', 'cfa36', 'cfa37', 'cfa38', 'cfa4',
        'cfa43', 'cfa6', 'cfa7', 'cfa8', 'cfa9', 'cfb106', 'cfb48', 'cfb49',
        'cfb50', 'cfb51', 'cfb52', 'cfb54', 'cfb55', 'cfb56', 'cfb57', 'cfb58',
        'cfb59', 'cfb60', 'cfb61', 'cfb62', 'cfb63', 'cfb64', 'cfb67', 'cfb71',
        'cfb72', 'cfb75', 'cfb76', 'cfb77', 'cfb78', 'cfb79', 'cfb80', 'cfb81',
        'operating',
    },
}

SUPPORTED_FINANCIAL_REPORT_TYPES = {'BCTT', 'CSTC', 'CTKH', *STATEMENT_REPORT_TYPES.keys()}

RATIO_PERCENT_FIELDS = {
    'roe', 'roa', 'profit_growth', 'nim', 'cost_to_income', 'non_interest_ratio', 'casa',
    'credit_growth', 'deposit_growth', 'nii_growth', 'npl_ratio', 'coverage_ratio',
    'loan_deposit', 'provision_loan_ratio', 'provision_expense_ratio', 'car',
    'yield_earn_asset', 'cost_of_fund', 'net_fee_margin', 'gross_margin', 'ebit_margin',
    'net_margin', 'roic', 'revenue_growth',
}

RATIO_FIELD_DEFINITIONS = [
    ('revenue', 'Doanh thu', 'VND'),
    ('net_income', 'Lợi nhuận sau thuế', 'VND'),
    ('roe', 'ROE', '%'),
    ('roa', 'ROA', '%'),
    ('profit_growth', 'Tăng trưởng lợi nhuận', '%'),
    ('pe', 'P/E', 'x'),
    ('pb', 'P/B', 'x'),
    ('bvps', 'Giá trị sổ sách mỗi cổ phiếu', 'VND'),
    ('eps', 'EPS', 'VND'),
    ('market_cap', 'Vốn hóa thị trường', 'VND'),
    ('shares_out', 'Số cổ phiếu lưu hành', 'shares'),
    ('nim', 'NIM', '%'),
    ('cost_to_income', 'Chi phí trên thu nhập', '%'),
    ('non_interest_ratio', 'Tỷ lệ thu nhập ngoài lãi', '%'),
    ('casa', 'CASA', '%'),
    ('credit_growth', 'Tăng trưởng tín dụng', '%'),
    ('deposit_growth', 'Tăng trưởng tiền gửi', '%'),
    ('nii_growth', 'Tăng trưởng thu nhập lãi thuần', '%'),
    ('npl_ratio', 'Tỷ lệ nợ xấu', '%'),
    ('coverage_ratio', 'Tỷ lệ bao phủ nợ xấu', '%'),
    ('loan_deposit', 'Dư nợ trên tiền gửi', '%'),
    ('provision_loan_ratio', 'Dự phòng trên dư nợ', '%'),
    ('provision_expense_ratio', 'Chi phí dự phòng trên thu nhập', '%'),
    ('car', 'CAR', '%'),
    ('yield_earn_asset', 'Lợi suất tài sản sinh lãi', '%'),
    ('cost_of_fund', 'Chi phí vốn', '%'),
    ('net_fee_margin', 'Biên phí thuần', '%'),
    ('total_loans', 'Tổng dư nợ cho vay', 'VND'),
    ('total_deposits', 'Tổng tiền gửi', 'VND'),
    ('current_ratio', 'Hệ số thanh toán hiện hành', 'x'),
    ('cash_ratio', 'Hệ số thanh toán tiền mặt', 'x'),
    ('quick_ratio', 'Hệ số thanh toán nhanh', 'x'),
    ('debt_equity', 'Nợ phải trả trên vốn chủ sở hữu', 'x'),
    ('borrowing_equity', 'Vay nợ trên vốn chủ sở hữu', 'x'),
    ('financial_leverage', 'Đòn bẩy tài chính', 'x'),
    ('interest_coverage', 'Khả năng thanh toán lãi vay', 'x'),
    ('gross_margin', 'Biên lợi nhuận gộp', '%'),
    ('ebit_margin', 'Biên EBIT', '%'),
    ('net_margin', 'Biên lợi nhuận ròng', '%'),
    ('roic', 'ROIC', '%'),
    ('ebit', 'EBIT', 'VND'),
    ('revenue_growth', 'Tăng trưởng doanh thu', '%'),
    ('asset_turnover', 'Vòng quay tài sản', 'x'),
    ('fa_turnover', 'Vòng quay tài sản cố định', 'x'),
    ('receivables_days', 'Số ngày phải thu', 'days'),
    ('inventory_days', 'Số ngày tồn kho', 'days'),
    ('payables_days', 'Số ngày phải trả', 'days'),
    ('ps', 'P/S', 'x'),
    ('ev_ebitda', 'EV/EBITDA', 'x'),
    ('peg', 'PEG', 'x'),
    ('cash_cycle', 'Chu kỳ chuyển đổi tiền mặt', 'days'),
    ('total_assets', 'Tổng tài sản', 'VND'),
    ('total_liab', 'Tổng nợ phải trả', 'VND'),
    ('equity', 'Vốn chủ sở hữu', 'VND'),
    ('cf_lending_out', 'Tiền chi cho vay/mua công cụ nợ', 'VND'),
    ('cf_lending_in', 'Tiền thu từ cho vay/bán công cụ nợ', 'VND'),
]

ORDERING_COLUMNS = {
    'ticker': 'sp.symbol',
    'name': 'sp.organ_short_name',
    'market_cap': 'val.market_cap',
    'pe_ratio': 'rat.pe',
    'pb_ratio': 'rat.pb',
    'valuation_pe_ttm': 'val.pe_ttm',
    'valuation_pb': 'val.pb',
    'eps': 'rat.eps',
    'ps': 'rat.ps',
    'ev_ebitda': 'rat.ev_ebitda',
    'peg': 'rat.peg',
    'debt_equity': 'rat.debt_equity',
    'gross_margin': 'rat.gross_margin',
    'net_margin': 'rat.net_margin',
    'revenue_growth': 'rat.revenue_growth',
    'profit_growth': 'rat.profit_growth',
    'current_ratio': 'rat.current_ratio',
    'roe': 'rat.roe',
    'roa': 'rat.roa',
    'volume': 'COALESCE(ets.total_match_volume, ph.volume)',
    'change_1d': 'ets.pct_price_change',
    'trade_value': 'COALESCE(ets.total_match_value, ph.close_price * ph.volume)',
    'avg_trade_value_30d': 'atv30.avg_trade_value_30d',
    'dividend_yield': 'dy.dividend_yield',
    'cash_dividend_ttm_per_share': 'dh3.cash_dividend_ttm_per_share',
    'dividend_years_paid_3y': 'dh3.dividend_years_paid_3y',
    'free_float_rate': 'val.free_float_rate',
    'foreign_room': 'val.foreign_room',
    'foreign_room_pct': 'CASE WHEN val.outstanding_shares > 0 THEN val.foreign_room / val.outstanding_shares * 100 END',
    'foreign_ownership_pct': 'val.foreign_pct',
    'max_foreign_pct': 'val.max_foreign_pct',
    'pe_median_3y': 'val3.pe_median_3y',
    'pb_median_3y': 'val3.pb_median_3y',
    'pe_obs_3y': 'val3.pe_obs_3y',
    'pb_obs_3y': 'val3.pb_obs_3y',
    'pe_discount_3y_pct': 'val3.pe_discount_3y_pct',
    'pb_discount_3y_pct': 'val3.pb_discount_3y_pct',
    'valuation_discount_3y_pct': 'LEAST(val3.pe_discount_3y_pct, val3.pb_discount_3y_pct)',
    'deal_value': 'ets.total_deal_value',
    'change_5d': 'c5.change_5d',
    'amplitude': 'CASE WHEN ph.close_price > 0 AND (1 + ets.pct_price_change) > 0 THEN (ph.high_price - ph.low_price) / (ph.close_price / (1 + ets.pct_price_change)) END',
    'turnover_rate': 'CASE WHEN val.outstanding_shares > 0 THEN COALESCE(ets.total_match_volume, ph.volume)::float / val.outstanding_shares END',
    'free_float_turnover_rate': 'CASE WHEN val.free_float > 0 THEN COALESCE(ets.total_match_volume, ph.volume)::float / val.free_float END',
    'free_float_rate': 'val.free_float_rate',
    'rsi_14': 'tech.rsi_14',
    'ma_value': 'tech.ma_value',
    'macd_line': 'tech.macd_line',
    'macd_signal_line': 'tech.macd_signal_line',
    'bb_position': 'tech.bb_position',
}

FRONTEND_TO_CANONICAL_EXCHANGE = {
    'HOSE': 'VNINDEX',
    'HNX': 'HNXIndex',
    'UPCOM': 'UpcomIndex',
}

CANONICAL_TO_FRONTEND_EXCHANGE = {
    'VNINDEX': 'HOSE',
    'HNXINDEX': 'HNX',
    'UPCOMINDEX': 'UPCOM',
}

RANGE_FILTERS = {
    'pe_ratio_min': ('rat.pe', '>='),
    'pe_ratio_max': ('rat.pe', '<='),
    'pb_ratio_min': ('rat.pb', '>='),
    'pb_ratio_max': ('rat.pb', '<='),
    'market_cap_min': ('val.market_cap', '>='),
    'market_cap_max': ('val.market_cap', '<='),
    'roe_min': ('(rat.roe * 100)', '>='),
    'roe_max': ('(rat.roe * 100)', '<='),
    'roa_min': ('(rat.roa * 100)', '>='),
    'roa_max': ('(rat.roa * 100)', '<='),
    # Volume filter
    'vol_min': ('av30.avg_volume_30d', '>='),
    'vol_max': ('av30.avg_volume_30d', '<='),
    'avg_trade_value_30d_min': ('atv30.avg_trade_value_30d', '>='),
    'avg_trade_value_30d_max': ('atv30.avg_trade_value_30d', '<='),
    # Free float filter
    'ff_min': ('(val.free_float_rate * 100)', '>='),
    'ff_max': ('(val.free_float_rate * 100)', '<='),
    # Extended ratios
    'eps_min': ('rat.eps', '>='),
    'eps_max': ('rat.eps', '<='),
    'ps_min': ('rat.ps', '>='),
    'ps_max': ('rat.ps', '<='),
    'ev_ebitda_min': ('rat.ev_ebitda', '>='),
    'ev_ebitda_max': ('rat.ev_ebitda', '<='),
    'peg_min': ('rat.peg', '>='),
    'peg_max': ('rat.peg', '<='),
    'debt_equity_min': ('rat.debt_equity', '>='),
    'debt_equity_max': ('rat.debt_equity', '<='),
    'gross_margin_min': ('(rat.gross_margin * 100)', '>='),
    'gross_margin_max': ('(rat.gross_margin * 100)', '<='),
    'net_margin_min': ('(rat.net_margin * 100)', '>='),
    'net_margin_max': ('(rat.net_margin * 100)', '<='),
    'revenue_growth_min': ('(rat.revenue_growth * 100)', '>='),
    'revenue_growth_max': ('(rat.revenue_growth * 100)', '<='),
    'profit_growth_min': ('(rat.profit_growth * 100)', '>='),
    'profit_growth_max': ('(rat.profit_growth * 100)', '<='),
    'current_ratio_min': ('rat.current_ratio', '>='),
    'current_ratio_max': ('rat.current_ratio', '<='),
    'div_yield_min': ('dy.dividend_yield', '>='),
    'div_yield_max': ('dy.dividend_yield', '<='),
    'valuation_discount_3y_pct_min': ('LEAST(val3.pe_discount_3y_pct, val3.pb_discount_3y_pct)', '>='),
    'valuation_discount_3y_pct_max': ('LEAST(val3.pe_discount_3y_pct, val3.pb_discount_3y_pct)', '<='),
    'valuation_obs_3y_min': ('GREATEST(COALESCE(val3.pe_obs_3y, 0), COALESCE(val3.pb_obs_3y, 0))', '>='),
    'valuation_obs_3y_max': ('GREATEST(COALESCE(val3.pe_obs_3y, 0), COALESCE(val3.pb_obs_3y, 0))', '<='),
}


@dataclass(frozen=True)
class FundamentalMetric:
    key: str
    company_col: str | None
    industry_col: str | None
    scale: float | None
    show_cagr: bool
    schema_scope: str


FUNDAMENTAL_METRICS: dict[str, FundamentalMetric] = {
    'market_cap':         FundamentalMetric('market_cap', 'rat.market_cap', None, 1e-9, True, 'all'),
    'pe':                 FundamentalMetric('pe', 'rat.pe', 'icb.pe', None, False, 'all'),
    'pb':                 FundamentalMetric('pb', 'rat.pb', 'icb.pb', None, False, 'all'),
    'ev_ebitda':          FundamentalMetric('ev_ebitda', 'rat.ev_ebitda', 'icb.ev_ebitda', None, False, 'corporate'),
    'peg':                FundamentalMetric('peg', 'rat.peg', None, None, False, 'corporate'),
    'eps':                FundamentalMetric('eps', 'rat.eps', None, None, True, 'all'),
    'dividend_yield':     FundamentalMetric('dividend_yield', None, None, None, False, 'all'),
    'revenue':            FundamentalMetric('revenue', 'rat.revenue', None, 1e-9, True, 'all'),
    'net_income':         FundamentalMetric('net_income', 'rat.net_income', None, 1e-9, True, 'all'),
    'fcf':                FundamentalMetric('fcf', None, None, 1e-9, False, 'corporate'),
    'revenue_growth':     FundamentalMetric('revenue_growth', 'rat.revenue_growth', 'icb.revenue_growth', 100.0, False, 'corporate'),
    'gross_margin':       FundamentalMetric('gross_margin', 'rat.gross_margin', 'icb.gross_margin', 100.0, False, 'corporate'),
    'ebit_margin':        FundamentalMetric('ebit_margin', 'rat.ebit_margin', 'icb.ebit_margin', 100.0, False, 'corporate'),
    'net_margin':         FundamentalMetric('net_margin', 'rat.net_margin', 'icb.net_margin', 100.0, False, 'corporate'),
    'roe':                FundamentalMetric('roe', 'rat.roe', 'icb.roe', 100.0, False, 'all'),
    'roa':                FundamentalMetric('roa', 'rat.roa', 'icb.roa', 100.0, False, 'all'),
    'roic':               FundamentalMetric('roic', 'rat.roic', 'icb.roic', 100.0, False, 'corporate'),
    'interest_coverage':  FundamentalMetric('interest_coverage', 'rat.interest_coverage', None, None, False, 'corporate'),
    'debt_equity':        FundamentalMetric('debt_equity', 'rat.debt_equity', 'icb.debt_equity', None, False, 'corporate'),
    'financial_leverage': FundamentalMetric('financial_leverage', 'rat.financial_leverage', None, None, False, 'corporate'),
    'current_ratio':      FundamentalMetric('current_ratio', 'rat.current_ratio', 'icb.current_ratio', None, False, 'corporate'),
    'quick_ratio':        FundamentalMetric('quick_ratio', 'rat.quick_ratio', None, None, False, 'corporate'),
    'equity':             FundamentalMetric('equity', 'rat.equity', None, 1e-9, True, 'all'),
    'shares_out':         FundamentalMetric('shares_out', 'rat.shares_out', None, 1e-6, True, 'all'),
    'dividend_per_share': FundamentalMetric('dividend_per_share', None, None, None, False, 'all'),
    'payout_ratio':       FundamentalMetric('payout_ratio', None, None, None, False, 'all'),
    'receivables_days':   FundamentalMetric('receivables_days', 'rat.receivables_days', 'icb.receivables_days', None, False, 'corporate'),
    'inventory_days':     FundamentalMetric('inventory_days', 'rat.inventory_days', 'icb.inventory_days', None, False, 'corporate'),
    'payables_days':      FundamentalMetric('payables_days', 'rat.payables_days', None, None, False, 'corporate'),
    'cash_cycle':         FundamentalMetric('cash_cycle', None, None, None, False, 'corporate'),
    'asset_turnover':     FundamentalMetric('asset_turnover', 'rat.asset_turnover', 'icb.asset_turnover', None, False, 'corporate'),
    'fa_turnover':        FundamentalMetric('fa_turnover', 'rat.fa_turnover', None, None, False, 'corporate'),
    'nim':                FundamentalMetric('nim', 'rat.nim', 'icb.nim', 100.0, False, 'banking'),
    'npl_ratio':          FundamentalMetric('npl_ratio', 'rat.npl_ratio', 'icb.npl_ratio', 100.0, False, 'banking'),
    'casa':               FundamentalMetric('casa', 'rat.casa', 'icb.casa', 100.0, False, 'banking'),
    'cost_to_income':     FundamentalMetric('cost_to_income', 'rat.cost_to_income', 'icb.cost_to_income', 100.0, False, 'banking'),
    'loan_deposit':       FundamentalMetric('loan_deposit', 'rat.loan_deposit', 'icb.loan_deposit', None, False, 'banking'),
    'credit_growth':      FundamentalMetric('credit_growth', 'rat.credit_growth', 'icb.credit_growth', 100.0, False, 'banking'),
    'car':                FundamentalMetric('car', 'rat.car', None, 100.0, False, 'banking'),
}


@dataclass(frozen=True)
class FundamentalParams:
    frequency: str = 'annual'

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'FundamentalParams':
        freq = str(query.get('freq') or 'annual').strip().lower()
        if freq not in ('annual', 'quarter'):
            freq = 'annual'
        return cls(frequency=freq)


@dataclass(frozen=True)
class StockOverviewParams:
    limit: int = 100
    offset: int = 0
    ordering: str = 'ticker'
    search: str | None = None
    symbols: tuple[str, ...] = ()
    exchange: str | None = None
    exchanges: tuple[str, ...] = ()
    sector_code: str | None = None
    icb_level2: str | None = None
    icb_level3: str | None = None
    icb_level4: str | None = None
    industry_code: str | None = None
    industry_codes: tuple[str, ...] = ()
    ranges: dict[str, Decimal] | None = None
    # Price change filter
    chg_period: str | None = None  # '1d', '1w', '1m', '6m', '1y', '3y'
    chg_min: Decimal | None = None
    chg_max: Decimal | None = None
    # Technical indicator filters
    rsi_min: Decimal | None = None
    rsi_max: Decimal | None = None
    ma_type: str | None = None      # 'SMA_20', 'SMA_50', 'EMA_20'
    ma_direction: str | None = None  # 'above', 'below'
    macd_signal: str | None = None   # 'bullish', 'bearish'
    bb_position: str | None = None   # 'above_upper', 'below_lower', 'between'

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'StockOverviewParams':
        limit = _parse_int(query.get('limit', 100), 'limit')
        offset = _parse_int(query.get('offset', 0), 'offset')
        if limit < 1 or limit > MAX_STOCK_OVERVIEW_LIMIT:
            raise ValueError(f'limit must be between 1 and {MAX_STOCK_OVERVIEW_LIMIT}')
        if offset < 0:
            raise ValueError('offset must be greater than or equal to 0')

        ordering = str(query.get('ordering') or 'ticker').strip()
        ordering_key = ordering[1:] if ordering.startswith('-') else ordering
        if ordering_key not in ORDERING_COLUMNS:
            raise ValueError(f'unsupported ordering: {ordering}')

        symbols = tuple(item.upper() for item in _parse_csv_values(query.get('ticker__in') or query.get('symbol__in')))

        ranges = {}
        for key in RANGE_FILTERS:
            if query.get(key) not in (None, ''):
                ranges[key] = _parse_decimal(query.get(key), key)

        exchange = _canonical_exchange(_blank_to_none(query.get('exchange')))
        exchanges = _parse_csv_values(query.get('exchange__in'))
        canonical_exchanges = tuple(
            value
            for value in (_canonical_exchange(item) for item in exchanges)
            if value
        )
        if exchange:
            canonical_exchanges = ()

        industry_code = _blank_to_none(query.get('industry__code'))
        industry_codes = _parse_csv_values(query.get('industry__code__in'))
        if industry_code:
            industry_codes = ()

        # Price change filter params
        chg_period = _blank_to_none(query.get('chg_period'))
        if chg_period and chg_period not in ('1d', '1w', '1m', '6m', '1y', '3y'):
            chg_period = None
        chg_min = _parse_decimal(query['chg_min'], 'chg_min') if query.get('chg_min') not in (None, '') else None
        chg_max = _parse_decimal(query['chg_max'], 'chg_max') if query.get('chg_max') not in (None, '') else None

        # Technical indicator filter params
        rsi_min = _parse_decimal(query['rsi_min'], 'rsi_min') if query.get('rsi_min') not in (None, '') else None
        rsi_max = _parse_decimal(query['rsi_max'], 'rsi_max') if query.get('rsi_max') not in (None, '') else None
        ma_type = _blank_to_none(query.get('ma_type'))
        if ma_type and ma_type not in ('SMA_20', 'SMA_50', 'EMA_20'):
            ma_type = None
        ma_direction = _blank_to_none(query.get('ma_dir'))
        if ma_direction and ma_direction not in ('above', 'below'):
            ma_direction = None
        macd_signal = _blank_to_none(query.get('macd_signal'))
        if macd_signal and macd_signal not in ('bullish', 'bearish'):
            macd_signal = None
        bb_position = _blank_to_none(query.get('bb_pos'))
        if bb_position and bb_position not in ('above_upper', 'below_lower', 'between'):
            bb_position = None

        return cls(
            limit=limit,
            offset=offset,
            ordering=ordering,
            search=_blank_to_none(query.get('search') or query.get('q')),
            symbols=symbols,
            exchange=exchange,
            exchanges=canonical_exchanges,
            sector_code=_blank_to_none(query.get('sector__code') or query.get('icb_level1')),
            icb_level2=_blank_to_none(query.get('icb_level2')),
            icb_level3=_blank_to_none(query.get('icb_level3')),
            icb_level4=_blank_to_none(query.get('icb_level4')),
            industry_code=industry_code,
            industry_codes=industry_codes,
            ranges=ranges,
            chg_period=chg_period,
            chg_min=chg_min,
            chg_max=chg_max,
            rsi_min=rsi_min,
            rsi_max=rsi_max,
            ma_type=ma_type,
            ma_direction=ma_direction,
            macd_signal=macd_signal,
            bb_position=bb_position,
        )


@dataclass(frozen=True)
class DailyCandleParams:
    limit: int = 300
    from_date: str | None = None
    to_date: str | None = None
    price_mode: str = 'adjusted'
    include_adjustment_meta: bool = False
    allow_partial: bool = False

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'DailyCandleParams':
        limit = _parse_int(query.get('limit', 300), 'limit')
        if limit < 1 or limit > MAX_DAILY_CANDLE_LIMIT:
            raise ValueError(f'limit must be between 1 and {MAX_DAILY_CANDLE_LIMIT}')
        price_mode = str(query.get('price') or 'adjusted').strip().lower()
        if price_mode not in {'adjusted', 'unadjusted'}:
            raise ValueError('price must be adjusted or unadjusted')
        return cls(
            limit=limit,
            from_date=_blank_to_none(query.get('from_date')),
            to_date=_blank_to_none(query.get('to_date')),
            price_mode=price_mode,
            include_adjustment_meta=_parse_bool(query.get('include_adjustment_meta'), default=False),
            allow_partial=_parse_bool(query.get('allow_partial'), default=False),
        )


@dataclass(frozen=True)
class CompanyEventParams:
    from_date: str | None = None
    to_date: str | None = None
    types: tuple[str, ...] = ()
    price_adjusting: bool | None = None
    limit: int = 200
    language: str = 'vi'

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'CompanyEventParams':
        limit = _parse_int(query.get('limit', 200), 'limit')
        if limit < 1 or limit > 500:
            raise ValueError('limit must be between 1 and 500')
        raw_types = _blank_to_none(query.get('types'))
        types = tuple(item.strip() for item in raw_types.split(',') if item.strip()) if raw_types else ()
        raw_price_adjusting = _blank_to_none(query.get('price_adjusting'))
        language = str(query.get('lang') or query.get('language') or 'vi').strip().lower()
        if language not in {'vi', 'en', 'cn', 'tw'}:
            raise ValueError('lang must be one of vi, en, cn, tw')
        return cls(
            from_date=_blank_to_none(query.get('from_date')),
            to_date=_blank_to_none(query.get('to_date')),
            types=types,
            price_adjusting=_parse_bool(raw_price_adjusting) if raw_price_adjusting is not None else None,
            limit=limit,
            language=language,
        )


@dataclass(frozen=True)
class FinancialReportParams:
    ticker: str
    report_type: str = 'BCTT'
    limit: int = 12
    term_type: int = 2
    frequency: str = 'quarter'
    year: int | None = None
    period: int | None = None

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'FinancialReportParams':
        ticker = _blank_to_none(query.get('ticker'))
        if not ticker:
            raise ValueError('ticker is required')

        report_type = str(query.get('type') or query.get('report_type') or 'BCTT').strip().upper()
        if report_type not in SUPPORTED_FINANCIAL_REPORT_TYPES:
            raise ValueError(f'unsupported report type: {report_type}')

        limit = _parse_int(query.get('limit', MAX_FINANCIAL_REPORT_LIMIT), 'limit')
        if limit < 1 or limit > MAX_FINANCIAL_REPORT_LIMIT:
            raise ValueError(f'limit must be between 1 and {MAX_FINANCIAL_REPORT_LIMIT}')

        term_type = _parse_int(query.get('term_type', 2), 'term_type')
        if term_type not in (1, 2):
            raise ValueError('term_type must be 1 or 2')

        return cls(
            ticker=ticker.upper(),
            report_type=report_type,
            limit=limit,
            term_type=term_type,
            frequency='annual' if term_type == 1 else 'quarter',
            year=_parse_optional_int(query.get('year'), 'year'),
            period=_parse_period(query.get('period')),
        )


def _build_stock_overview_sql_parts(params: StockOverviewParams) -> dict[str, Any]:
    where_sql, sql_params = _build_where(params)
    order_sql, order_params = _build_order(params)
    ma_window = {'SMA_20': 20, 'SMA_50': 50, 'EMA_20': 20}.get(params.ma_type or 'SMA_20', 20)

    base_ctes = """
        WITH latest_ratios AS (
            SELECT DISTINCT ON (symbol)
                symbol, revenue, net_income, roe, roa, pe, pb, eps, bvps, market_cap, shares_out,
                ps, ev_ebitda, peg, debt_equity, gross_margin, net_margin,
                revenue_growth, profit_growth, current_ratio,
                year, period, frequency
            FROM equity_ratios.stock_ratios
            WHERE frequency = 'quarter'
            ORDER BY symbol, year DESC, period DESC
        ),
        latest_trading_date AS (
            SELECT max(trading_date) AS trading_date
            FROM market_daily.equity_trading_stats
        ),
        latest_stats AS (
            SELECT ets.*
            FROM market_daily.equity_trading_stats ets
            JOIN latest_trading_date ltd ON ltd.trading_date = ets.trading_date
        ),
        latest_valuation AS (
            SELECT val.*
            FROM market_daily.valuation_snapshot val
            JOIN latest_trading_date ltd ON ltd.trading_date = val.trading_date
        ),
        valuation_3y_stats AS (
            SELECT
                hist.symbol,
                percentile_cont(0.5) WITHIN GROUP (ORDER BY hist.pe_ttm)
                    FILTER (WHERE hist.pe_ttm IS NOT NULL AND hist.pe_ttm > 0) AS pe_median_3y,
                percentile_cont(0.5) WITHIN GROUP (ORDER BY hist.pb)
                    FILTER (WHERE hist.pb IS NOT NULL AND hist.pb > 0) AS pb_median_3y,
                count(*) FILTER (WHERE hist.pe_ttm IS NOT NULL AND hist.pe_ttm > 0) AS pe_obs_3y,
                count(*) FILTER (WHERE hist.pb IS NOT NULL AND hist.pb > 0) AS pb_obs_3y
            FROM market_daily.valuation_snapshot hist
            WHERE hist.trading_date >= (
                SELECT trading_date - interval '3 years'
                FROM latest_trading_date
            )
              AND hist.trading_date <= (SELECT trading_date FROM latest_trading_date)
            GROUP BY hist.symbol
        ),
        valuation_3y_discount AS (
            SELECT
                val.symbol,
                val3.pe_median_3y,
                val3.pb_median_3y,
                val3.pe_obs_3y,
                val3.pb_obs_3y,
                CASE
                    WHEN val3.pe_median_3y > 0 AND val.pe_ttm > 0
                    THEN (val.pe_ttm / val3.pe_median_3y - 1) * 100
                END AS pe_discount_3y_pct,
                CASE
                    WHEN val3.pb_median_3y > 0 AND val.pb > 0
                    THEN (val.pb / val3.pb_median_3y - 1) * 100
                END AS pb_discount_3y_pct
            FROM latest_valuation val
            LEFT JOIN valuation_3y_stats val3 ON val3.symbol = val.symbol
        ),
        avg_volume_30d AS (
            SELECT symbol, avg(volume) AS avg_volume_30d
            FROM market_daily.price_history
            WHERE trading_date >= (
                SELECT trading_date - interval '30 days'
                FROM latest_trading_date
            )
            GROUP BY symbol
        ),
        avg_trade_value_30d AS (
            SELECT symbol, avg(total_match_value) AS avg_trade_value_30d
            FROM market_daily.equity_trading_stats
            WHERE trading_date >= (
                SELECT trading_date - interval '30 days'
                FROM latest_trading_date
            )
            GROUP BY symbol
        ),
        dividend_yield_ttm AS (
            SELECT symbol, SUM(yield_pct) * 100 AS dividend_yield
            FROM tradingweb_events.cash_dividend_yield
            WHERE exright_date >= (
                SELECT trading_date - interval '365 days'
                FROM latest_trading_date
            )
            GROUP BY symbol
        ),
        dividend_history_3y AS (
            SELECT
                symbol,
                SUM(cash_amount_vnd) FILTER (
                    WHERE exright_date >= (
                        SELECT trading_date - interval '365 days'
                        FROM latest_trading_date
                    )
                ) AS cash_dividend_ttm_per_share,
                COUNT(DISTINCT EXTRACT(YEAR FROM exright_date)) AS dividend_years_paid_3y
            FROM tradingweb_events.corporate_action_normalized
            WHERE action_type = 'cash_dividend'
              AND cash_amount_vnd IS NOT NULL
              AND cash_amount_vnd > 0
              AND exright_date IS NOT NULL
              AND exright_date <= (SELECT trading_date FROM latest_trading_date)
              AND exright_date >= (
                  SELECT trading_date - interval '3 years'
                  FROM latest_trading_date
              )
            GROUP BY symbol
        ),
        change_5d_data AS (
            SELECT
                symbol,
                EXP(SUM(LN(1 + pct_price_change))) - 1 AS change_5d
            FROM (
                SELECT symbol, pct_price_change, trading_date,
                    ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY trading_date DESC) AS rn
                FROM market_daily.equity_trading_stats
                WHERE trading_date <= (SELECT trading_date FROM latest_trading_date)
                  AND pct_price_change IS NOT NULL
            ) ranked
            WHERE rn <= 5
            GROUP BY symbol
        ),
        technical_base AS (
            SELECT
                symbol,
                trading_date,
                close_price,
                close_price - LAG(close_price) OVER (PARTITION BY symbol ORDER BY trading_date) AS price_delta,
                ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY trading_date DESC) AS rn_desc,
                AVG(close_price) OVER (PARTITION BY symbol ORDER BY trading_date ROWS BETWEEN {ma_window_minus_one} PRECEDING AND CURRENT ROW) AS ma_value,
                AVG(close_price) OVER (PARTITION BY symbol ORDER BY trading_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS sma_20,
                STDDEV_POP(close_price) OVER (PARTITION BY symbol ORDER BY trading_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS stddev_20,
                AVG(close_price) OVER (PARTITION BY symbol ORDER BY trading_date ROWS BETWEEN 11 PRECEDING AND CURRENT ROW) AS ema_12,
                AVG(close_price) OVER (PARTITION BY symbol ORDER BY trading_date ROWS BETWEEN 25 PRECEDING AND CURRENT ROW) AS ema_26
            FROM market_daily.price_history
            WHERE trading_date >= (SELECT trading_date - interval '220 days' FROM latest_trading_date)
        ),
        rsi_latest AS (
            SELECT
                symbol,
                CASE
                    WHEN avg_loss = 0 AND avg_gain > 0 THEN 100.0
                    WHEN avg_gain = 0 THEN 0.0
                    ELSE 100.0 - (100.0 / (1.0 + avg_gain / NULLIF(avg_loss, 0)))
                END AS rsi_14
            FROM (
                SELECT
                    symbol,
                    AVG(CASE WHEN price_delta > 0 THEN price_delta ELSE 0 END) AS avg_gain,
                    AVG(CASE WHEN price_delta < 0 THEN ABS(price_delta) ELSE 0 END) AS avg_loss
                FROM technical_base
                WHERE rn_desc <= 15 AND price_delta IS NOT NULL
                GROUP BY symbol
            ) gains
        ),
        macd_lines AS (
            SELECT
                symbol,
                trading_date,
                rn_desc,
                ema_12 - ema_26 AS macd_line
            FROM technical_base
        ),
        macd_signal_values AS (
            SELECT
                symbol,
                trading_date,
                rn_desc,
                macd_line,
                AVG(macd_line) OVER (PARTITION BY symbol ORDER BY trading_date ROWS BETWEEN 8 PRECEDING AND CURRENT ROW) AS signal_line
            FROM macd_lines
        ),
        macd_signal_calc AS (
            SELECT
                symbol,
                trading_date,
                rn_desc,
                macd_line,
                signal_line,
                LAG(macd_line) OVER (PARTITION BY symbol ORDER BY trading_date) AS prev_macd_line,
                LAG(signal_line) OVER (PARTITION BY symbol ORDER BY trading_date) AS prev_signal_line
            FROM macd_signal_values
        ),
        latest_technicals AS (
            SELECT
                tb.symbol,
                rsi.rsi_14,
                tb.close_price,
                tb.ma_value,
                macd.macd_line,
                macd.signal_line AS macd_signal_line,
                CASE
                    WHEN tb.close_price > tb.sma_20 + 2 * tb.stddev_20 THEN 'above_upper'
                    WHEN tb.close_price < tb.sma_20 - 2 * tb.stddev_20 THEN 'below_lower'
                    WHEN tb.close_price BETWEEN tb.sma_20 - 2 * tb.stddev_20 AND tb.sma_20 + 2 * tb.stddev_20 THEN 'between'
                    ELSE NULL
                END AS bb_position
            FROM technical_base tb
            LEFT JOIN rsi_latest rsi ON rsi.symbol = tb.symbol
            LEFT JOIN macd_signal_calc macd ON macd.symbol = tb.symbol AND macd.rn_desc = 1
            WHERE tb.rn_desc = 1
        )
    """.format(ma_window_minus_one=ma_window - 1)

    # Conditional CTEs and JOINs for price change filter
    price_change_cte = ""
    price_change_join = ""
    price_change_where = ""
    price_change_params: list[Any] = []

    if params.chg_period and (params.chg_min is not None or params.chg_max is not None):
        period_interval_map = {
            '1d': '1 day',
            '1w': '7 days',
            '1m': '30 days',
            '6m': '180 days',
            '1y': '365 days',
            '3y': '1095 days',
        }
        interval = period_interval_map.get(params.chg_period)
        if interval:
            price_change_cte = f""",
        price_change_data AS (
            SELECT
                ph_now.symbol,
                CASE WHEN ph_past.close_price > 0 THEN
                    (ph_now.close_price - ph_past.close_price) / ph_past.close_price * 100
                ELSE NULL END AS pct_change
            FROM (
                SELECT DISTINCT ON (symbol) symbol, close_price
                FROM market_daily.price_history
                WHERE trading_date <= (SELECT trading_date FROM latest_trading_date)
                ORDER BY symbol, trading_date DESC
            ) ph_now
            LEFT JOIN LATERAL (
                SELECT close_price
                FROM market_daily.price_history ph2
                WHERE ph2.symbol = ph_now.symbol
                  AND ph2.trading_date <= (SELECT trading_date - interval '{interval}' FROM latest_trading_date)
                ORDER BY ph2.trading_date DESC
                LIMIT 1
            ) ph_past ON true
            WHERE ph_past.close_price IS NOT NULL
        )"""
            price_change_join = "\n        JOIN price_change_data pcd ON pcd.symbol = sp.symbol"
            conditions = []
            if params.chg_min is not None:
                conditions.append("pcd.pct_change >= %s")
                price_change_params.append(params.chg_min)
            if params.chg_max is not None:
                conditions.append("pcd.pct_change <= %s")
                price_change_params.append(params.chg_max)
            if conditions:
                price_change_where = " AND " + " AND ".join(conditions)

    # Conditional JOINs for technical indicator filters
    tech_join = ""
    tech_params: list[Any] = []
    technical_conditions: list[str] = []

    # RSI filter
    if params.rsi_min is not None or params.rsi_max is not None:
        if params.rsi_min is not None:
            technical_conditions.append("tech_filter.rsi_14 >= %s")
            tech_params.append(params.rsi_min)
        if params.rsi_max is not None:
            technical_conditions.append("tech_filter.rsi_14 <= %s")
            tech_params.append(params.rsi_max)

    # MA Position filter
    if params.ma_type and params.ma_direction:
        ma_op = '>' if params.ma_direction == 'above' else '<'
        technical_conditions.append(f"tech_filter.close_price {ma_op} tech_filter.ma_value")

    # MACD Signal filter
    if params.macd_signal:
        cross_condition = "macd_line > signal_line AND prev_macd_line <= prev_signal_line" if params.macd_signal == 'bullish' else "macd_line < signal_line AND prev_macd_line >= prev_signal_line"
        tech_join += f"""
        JOIN (
            SELECT DISTINCT symbol FROM (
                SELECT symbol, macd_line, signal_line, prev_macd_line, prev_signal_line, rn_desc
                FROM macd_signal_calc
            ) macd_sub
            WHERE rn_desc <= 3 AND {cross_condition}
        ) macdf ON macdf.symbol = sp.symbol"""

    # Bollinger Band Position filter
    if params.bb_position:
        technical_conditions.append("tech_filter.bb_position = %s")
        tech_params.append(params.bb_position)

    if technical_conditions:
        tech_join += "\n        JOIN latest_technicals tech_filter ON tech_filter.symbol = sp.symbol AND " + " AND ".join(technical_conditions)

    # Combine all CTEs
    full_ctes = base_ctes + price_change_cte

    from_sql = f"""
        FROM equity_core.stock_profile sp
        LEFT JOIN tradingweb_ref.company_i18n ci
          ON ci.ticker = sp.symbol
         AND ci.is_active = true
        LEFT JOIN equity_core.icb_industry icb ON icb.icb_code = sp.icb_code
        LEFT JOIN latest_ratios rat ON rat.symbol = sp.symbol
        LEFT JOIN latest_stats ets ON ets.symbol = sp.symbol
        LEFT JOIN latest_valuation val ON val.symbol = sp.symbol
        LEFT JOIN valuation_3y_discount val3 ON val3.symbol = sp.symbol
        LEFT JOIN avg_volume_30d av30 ON av30.symbol = sp.symbol
        LEFT JOIN avg_trade_value_30d atv30 ON atv30.symbol = sp.symbol
        LEFT JOIN dividend_yield_ttm dy ON dy.symbol = sp.symbol
        LEFT JOIN dividend_history_3y dh3 ON dh3.symbol = sp.symbol
        LEFT JOIN change_5d_data c5 ON c5.symbol = sp.symbol
        LEFT JOIN latest_technicals tech ON tech.symbol = sp.symbol
        LEFT JOIN market_daily.price_history ph
          ON ph.symbol = sp.symbol
         AND ph.trading_date = (SELECT trading_date FROM latest_trading_date){price_change_join}{tech_join}
        {where_sql}{price_change_where}
    """

    all_where_params = [*sql_params, *price_change_params, *tech_params]

    count_sql = f"{full_ctes} SELECT count(*) {from_sql}"
    data_sql = f"""
        {full_ctes}
        SELECT
            sp.symbol,
            COALESCE(ci.name_vi, sp.organ_short_name, sp.organ_name) AS organ_short_name,
            ci.name_vi,
            ci.name_en,
            ci.name_zh_cn,
            ci.name_zh_tw,
            sp.com_group_code AS exchange,
            sp.icb_code,
            icb.icb_name,
            icb.icb_code_path,
            icb.icb_name_path,
            COALESCE(val.market_cap, rat.market_cap) AS market_cap,
            rat.pe,
            rat.pb,
            val.pe_ttm AS valuation_pe_ttm,
            val.pb AS valuation_pb,
            rat.roe,
            rat.roa,
            rat.eps,
            rat.ps,
            rat.ev_ebitda,
            rat.peg,
            rat.debt_equity,
            rat.gross_margin,
            rat.net_margin,
            rat.revenue_growth,
            rat.profit_growth,
            rat.current_ratio,
            ets.pct_price_change,
            COALESCE(ets.total_match_volume, ph.volume) AS volume,
            av30.avg_volume_30d,
            atv30.avg_trade_value_30d,
            dy.dividend_yield,
            dh3.cash_dividend_ttm_per_share,
            dh3.dividend_years_paid_3y,
            COALESCE(ets.total_match_value, ph.close_price * ph.volume) AS trade_value,
            ets.total_deal_value AS deal_value,
            ph.high_price,
            ph.low_price,
            ph.close_price,
            c5.change_5d,
            val.free_float,
            val.outstanding_shares,
            val.free_float_rate,
            val.foreign_room,
            val.total_foreign_room,
            val.foreign_pct,
            val.max_foreign_pct,
            val3.pe_median_3y,
            val3.pb_median_3y,
            val3.pe_obs_3y,
            val3.pb_obs_3y,
            val3.pe_discount_3y_pct,
            val3.pb_discount_3y_pct,
            LEAST(val3.pe_discount_3y_pct, val3.pb_discount_3y_pct) AS valuation_discount_3y_pct,
            tech.rsi_14,
            tech.ma_value,
            tech.macd_line,
            tech.macd_signal_line,
            tech.bb_position
        {from_sql}
        {order_sql}
        LIMIT %s OFFSET %s
    """

    all_where_params = [*sql_params, *price_change_params, *tech_params]
    return {
        'count_sql': count_sql,
        'data_sql': data_sql,
        'count_params': all_where_params,
        'data_params': [*all_where_params, *order_params, params.limit, params.offset],
    }


def fetch_stock_overview(params: StockOverviewParams) -> dict[str, Any]:
    parts = _build_stock_overview_sql_parts(params)

    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '60s'")
        cursor.execute(parts['count_sql'], parts['count_params'])
        count = cursor.fetchone()[0]
        cursor.execute(parts['data_sql'], parts['data_params'])
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    _attach_icb_translations(rows)
    return build_stock_overview_response(rows, count)


_CHAT_SCREEN_ORDER_COLUMNS = {
    'ticker': 'sp.symbol',
    'pe_ratio': 'rat.pe',
    'pb_ratio': 'rat.pb',
    'market_cap': 'rat.market_cap',
    'roe': 'rat.roe',
}


def _build_chat_stock_screen_sql(params: StockOverviewParams) -> tuple[str, list[Any]]:
    """Build the deliberately small read-model used by chat ``screen_stocks``.

    ``fetch_stock_overview`` powers a rich dashboard and therefore computes
    multi-year valuation statistics, dividend history and technical indicators.
    Those fields are neither exposed nor needed by the governed chat screener.
    Keep this query limited to the chat whitelist so a conversational request
    cannot accidentally pay dashboard-query cost.
    """
    ordering = params.ordering or 'ticker'
    direction = 'DESC' if ordering.startswith('-') else 'ASC'
    order_key = ordering[1:] if ordering.startswith('-') else ordering
    order_column = _CHAT_SCREEN_ORDER_COLUMNS.get(order_key)
    if order_column is None:
        raise ValueError('unsupported chat screen ordering')

    clauses: list[str] = []
    sql_params: list[Any] = []
    if params.exchange:
        clauses.append('sp.com_group_code = %s')
        sql_params.append(params.exchange)
    elif params.exchanges:
        clauses.append(f"sp.com_group_code IN ({', '.join(['%s'] * len(params.exchanges))})")
        sql_params.extend(params.exchanges)

    if params.industry_code:
        clauses.append('(icb.icb_code_path = %s OR icb.icb_code_path LIKE %s OR sp.icb_code = %s)')
        sql_params.extend([params.industry_code, f'{params.industry_code}/%', params.industry_code])
    elif params.industry_codes:
        clauses.append(f"sp.icb_code IN ({', '.join(['%s'] * len(params.industry_codes))})")
        sql_params.extend(params.industry_codes)

    supported_ranges = {
        'pe_ratio_min': ('rat.pe', '>='),
        'pe_ratio_max': ('rat.pe', '<='),
        'pb_ratio_min': ('rat.pb', '>='),
        'pb_ratio_max': ('rat.pb', '<='),
        # Chat displays percentage ratios (see SELECT below), so compare
        # against the same 0-100 scale users type in natural language.
        'roe_min': ('rat.roe * 100', '>='),
        'roe_max': ('rat.roe * 100', '<='),
        'roa_min': ('rat.roa * 100', '>='),
        'roa_max': ('rat.roa * 100', '<='),
    }
    for key, value in (params.ranges or {}).items():
        column_operator = supported_ranges.get(key)
        if column_operator is None:
            raise ValueError('unsupported chat screen filter')
        column, operator = column_operator
        clauses.append(f'{column} IS NOT NULL AND {column} {operator} %s')
        sql_params.append(value)

    where_sql = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
    sql = f"""
        WITH latest_ratios AS (
            SELECT DISTINCT ON (symbol)
                symbol, pe, pb, roe, roa, market_cap
            FROM equity_ratios.stock_ratios
            WHERE frequency = 'quarter'
            ORDER BY symbol, year DESC, period DESC
        )
        SELECT
            sp.symbol AS ticker,
            COALESCE(ci.name_vi, sp.organ_short_name, sp.organ_name) AS name,
            sp.com_group_code AS exchange,
            rat.pe AS pe_ratio,
            rat.pb AS pb_ratio,
            rat.roe * 100 AS roe,
            rat.roa * 100 AS roa,
            rat.market_cap AS market_cap,
            icb.icb_name AS industry_name,
            sp.icb_code AS industry_code,
            COUNT(*) OVER() AS total_matched
        FROM equity_core.stock_profile sp
        LEFT JOIN tradingweb_ref.company_i18n ci
          ON ci.ticker = sp.symbol AND ci.is_active = true
        LEFT JOIN equity_core.icb_industry icb ON icb.icb_code = sp.icb_code
        LEFT JOIN latest_ratios rat ON rat.symbol = sp.symbol
        {where_sql}
        ORDER BY {order_column} {direction} NULLS LAST, sp.symbol ASC
        LIMIT %s
    """
    return sql, [*sql_params, params.limit]


def fetch_chat_stock_screen(params: StockOverviewParams) -> dict[str, Any]:
    """Return a bounded minimal row set for the Chatbot stock screener."""
    sql, sql_params = _build_chat_stock_screen_sql(params)
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '15s'")
        cursor.execute(sql, sql_params)
        columns = [column[0] for column in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    total_matched = int(rows[0].pop('total_matched', 0) or 0) if rows else 0
    for row in rows[1:]:
        row.pop('total_matched', None)
    return {'results': rows, 'count': total_matched, 'source': 'claw_chat_screen'}


def fetch_company_detail(ticker: str) -> dict[str, Any] | None:
    sql = """
        WITH latest_ratio AS (
            SELECT DISTINCT ON (symbol)
                symbol, roe, roa, pe, pb, eps, bvps, market_cap, shares_out, year, period
            FROM equity_ratios.stock_ratios
            WHERE symbol = %s AND frequency = 'quarter'
            ORDER BY symbol, year DESC, period DESC
        ),
        latest_trading_date AS (
            SELECT max(trading_date) AS trading_date
            FROM market_daily.equity_trading_stats
            WHERE symbol = %s
        ),
        high_low AS (
            SELECT
                symbol,
                max(high_price) AS high_52w,
                min(low_price) AS low_52w
            FROM market_daily.price_history
            WHERE symbol = %s
              AND trading_date >= (
                  SELECT max(trading_date) - interval '365 days'
                  FROM market_daily.price_history
                  WHERE symbol = %s
              )
            GROUP BY symbol
        ),
        avg_volume_30d AS (
            SELECT symbol, avg(volume) AS avg_volume_30d
            FROM market_daily.price_history
            WHERE symbol = %s
              AND trading_date >= (
                  SELECT max(trading_date) - interval '30 days'
                  FROM market_daily.price_history
                  WHERE symbol = %s
              )
            GROUP BY symbol
        ),
        dividend_yield_ttm AS (
            SELECT symbol, SUM(yield_pct) * 100 AS dividend_yield
            FROM tradingweb_events.cash_dividend_yield
            WHERE symbol = %s
              AND exright_date >= (
                  SELECT max(trading_date) - interval '365 days'
                  FROM market_daily.equity_trading_stats
                  WHERE symbol = %s
              )
            GROUP BY symbol
        )
        SELECT
            sp.symbol,
            sp.organ_name,
            COALESCE(ci.name_vi, sp.organ_short_name) AS organ_short_name,
            ci.name_vi,
            ci.name_en,
            ci.name_zh_cn,
            ci.name_zh_tw,
            sp.com_group_code,
            sp.icb_code,
            icb.icb_name,
            icb.icb_code_path,
            icb.icb_name_path,
            '' AS description,
            COALESCE(val.market_cap, rat.market_cap) AS market_cap,
            rat.pe,
            rat.pb,
            rat.roe,
            rat.roa,
            rat.eps,
            rat.bvps,
            rat.shares_out,
            COALESCE(NULLIF(ets.total_volume, 0), ph.volume) AS total_volume,
            av30.avg_volume_30d,
            ets.foreign_buy_volume,
            ets.foreign_sell_volume,
            val.foreign_room,
            val.foreign_pct,
            ph.close_price,
            ets.price_change,
            ets.pct_price_change,
            hl.high_52w,
            hl.low_52w,
            dy.dividend_yield
        FROM equity_core.stock_profile sp
        LEFT JOIN tradingweb_ref.company_i18n ci
          ON ci.ticker = sp.symbol
         AND ci.is_active = true
        LEFT JOIN equity_core.icb_industry icb ON icb.icb_code = sp.icb_code
        LEFT JOIN latest_ratio rat ON rat.symbol = sp.symbol
        LEFT JOIN latest_trading_date ltd ON true
        LEFT JOIN market_daily.equity_trading_stats ets
          ON ets.symbol = sp.symbol AND ets.trading_date = ltd.trading_date
        LEFT JOIN market_daily.valuation_snapshot val
          ON val.symbol = sp.symbol AND val.trading_date = ltd.trading_date
        LEFT JOIN market_daily.price_history ph
          ON ph.symbol = sp.symbol AND ph.trading_date = ltd.trading_date
        LEFT JOIN high_low hl ON hl.symbol = sp.symbol
        LEFT JOIN avg_volume_30d av30 ON av30.symbol = sp.symbol
        LEFT JOIN dividend_yield_ttm dy ON dy.symbol = sp.symbol
        WHERE sp.symbol = %s
        LIMIT 1
    """

    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute(sql, [ticker, ticker, ticker, ticker, ticker, ticker, ticker, ticker, ticker])
        row = cursor.fetchone()
        if not row:
            return None
        columns = [col[0] for col in cursor.description]
    payload_row = dict(zip(columns, row))
    _attach_icb_translations([payload_row])
    return build_company_detail_response(payload_row)


def fetch_daily_candles(ticker: str, params: DailyCandleParams) -> list[dict[str, Any]]:
    clauses = ['symbol = %s']
    sql_params: list[Any] = [ticker]
    if params.from_date:
        clauses.append('trading_date >= %s')
        sql_params.append(params.from_date)
    if params.to_date:
        clauses.append('trading_date <= %s')
        sql_params.append(params.to_date)

    sql = f"""
        SELECT trading_date, open_price, high_price, low_price, close_price, volume,
               unadjusted_open_price, unadjusted_high_price, unadjusted_low_price,
               unadjusted_close_price, adjustment_factor, adjustment_policy,
               adjustment_quality, adjustment_version
        FROM market_daily.price_history
        WHERE {' AND '.join(clauses)}
        ORDER BY trading_date DESC
        LIMIT %s
    """
    sql_params.append(params.limit)

    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute(sql, sql_params)
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    if params.price_mode == 'unadjusted' and not params.allow_partial:
        missing = [
            row for row in rows
            if any(row.get(key) is None for key in (
                'unadjusted_open_price',
                'unadjusted_high_price',
                'unadjusted_low_price',
                'unadjusted_close_price',
            ))
        ]
        if missing:
            raise ValueError('unadjusted price data is incomplete for the requested range')

    return build_daily_candle_response(ticker, rows, params=params)


def fetch_company_events(ticker: str, params: CompanyEventParams) -> list[dict[str, Any]]:
    clauses = ['t.symbol = %s']
    sql_params: list[Any] = [ticker]
    if params.from_date:
        clauses.append('t.event_date >= %s')
        sql_params.append(params.from_date)
    if params.to_date:
        clauses.append('t.event_date <= %s')
        sql_params.append(params.to_date)
    if params.types:
        clauses.append('t.event_type = ANY(%s)')
        sql_params.append(list(params.types))
    if params.price_adjusting is not None:
        clauses.append("(t.tooltip_payload->>'is_price_adjusting')::boolean = %s")
        sql_params.append(params.price_adjusting)

    title_expr = {
        'vi': 't.event_title',
        'en': 'COALESCE(i18n.title_en, t.event_title)',
        'cn': 'COALESCE(i18n.title_zh_cn, t.event_title)',
        'tw': 'COALESCE(i18n.title_zh_tw, t.event_title)',
    }[params.language]

    sql = f"""
        SELECT t.symbol, t.event_date, t.event_type, t.event_code,
               {title_expr} AS event_title,
               t.event_title AS event_title_vi,
               i18n.title_en AS event_title_en,
               i18n.title_zh_cn AS event_title_cn,
               i18n.title_zh_tw AS event_title_tw,
               t.marker_label, t.marker_color, t.marker_priority, t.tooltip_payload, t.source
        FROM tradingweb_events.company_event_timeline t
        LEFT JOIN tradingweb_ref.company_event_title_i18n i18n
          ON i18n.timeline_id = t.timeline_id
         AND i18n.is_active = true
        WHERE {' AND '.join(clauses)}
        ORDER BY t.event_date DESC, t.marker_priority DESC, t.timeline_id DESC
        LIMIT %s
    """
    sql_params.append(params.limit)
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql, sql_params)
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return build_company_events_response(rows)


def fetch_company_dividends(ticker: str, params: CompanyEventParams) -> list[dict[str, Any]]:
    clauses = ['y.symbol = %s']
    sql_params: list[Any] = [ticker]
    if params.from_date:
        clauses.append('y.exright_date >= %s')
        sql_params.append(params.from_date)
    if params.to_date:
        clauses.append('y.exright_date <= %s')
        sql_params.append(params.to_date)

    sql = f"""
        SELECT y.symbol, y.exright_date, n.record_date, n.payment_or_issue_date,
               y.cash_amount_vnd, y.prev_trading_date, y.prev_unadjusted_close_vnd,
               y.yield_pct, y.audit_status, n.source
        FROM tradingweb_events.cash_dividend_yield y
        LEFT JOIN tradingweb_events.corporate_action_normalized n
          ON n.action_id = y.action_id
        WHERE {' AND '.join(clauses)}
        ORDER BY y.exright_date DESC, y.dividend_yield_id DESC
        LIMIT %s
    """
    sql_params.append(params.limit)
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql, sql_params)
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return build_company_dividends_response(rows)


def fetch_adjustment_status(ticker: str) -> dict[str, Any]:
    sql = """
        WITH prices AS (
            SELECT
                count(*) AS price_rows_total,
                count(*) FILTER (
                    WHERE adjustment_policy IN ('forward_adjusted_ssi_v1', 'ssi_adjusted_to_unadjusted_v1')
                      AND unadjusted_close_price IS NOT NULL
                ) AS price_rows_materialized,
                min(trading_date) AS earliest_price_date,
                max(trading_date) AS latest_price_date
            FROM market_daily.price_history
            WHERE symbol = %s
              AND instrument_type = 'equity'
        ),
        factors AS (
            SELECT
                count(*) FILTER (WHERE audit_status IN ('inferred', 'sample_verified', 'verified')) AS factor_count,
                count(*) FILTER (WHERE audit_status IN ('failed', 'needs_review')) AS factor_review_count,
                max(audit_status) FILTER (WHERE audit_status IN ('inferred', 'sample_verified', 'verified')) AS quality
            FROM tradingweb_events.price_adjustment_factor
            WHERE symbol = %s
              AND formula_version = 'ssi_inferred_v1'
        ),
        issues AS (
            SELECT count(*) AS parse_issues
            FROM tradingweb_events.parse_issue issue
            WHERE issue.symbol = %s
              AND issue.issue_type = 'parse_needs_review'
              AND NOT EXISTS (
                  SELECT 1
                  FROM tradingweb_events.parse_issue superseded
                  WHERE superseded.action_id = issue.action_id
                    AND superseded.issue_type = 'manual_superseded'
              )
        )
        SELECT prices.price_rows_total, prices.price_rows_materialized,
               prices.earliest_price_date, prices.latest_price_date,
               factors.factor_count, factors.factor_review_count, factors.quality,
               issues.parse_issues
        FROM prices, factors, issues
    """
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql, [ticker, ticker, ticker])
        row = cursor.fetchone()
    return build_adjustment_status_response(ticker, row)


def fetch_financial_reports(params: FinancialReportParams) -> list[dict[str, Any]]:
    financial_schema = _fetch_financial_schema(params.ticker)
    if params.report_type == 'CTKH':
        return []
    if params.report_type == 'BCTT':
        reports = {
            'KQKD': _fetch_statement_reports(params, 'KQKD', financial_schema),
            'CDKT': _fetch_statement_reports(params, 'CDKT', financial_schema),
            'CSTC': _fetch_ratio_reports(params, financial_schema),
        }
        return build_bctt_summary_response(params.ticker, reports)
    if params.report_type == 'CSTC':
        return _fetch_ratio_reports(params, financial_schema)
    return _fetch_statement_reports(params, params.report_type, financial_schema)


def fetch_company_peers(ticker: str, limit: int = 5) -> list[dict[str, Any]]:
    """Return same-ICB-L3 peers ranked by market-cap comparability.

    ICB L3 gives a usable universe across the existing CLAW dataset.  The
    ranking prefers the same ICB L4 business and then the smallest logarithmic
    market-cap distance.  A ratio/warning is returned because some industries
    (for example large-cap technology) have no genuinely size-comparable peer.
    """
    symbol = ticker.strip().upper()
    safe_limit = max(1, min(int(limit), 10))
    sql = """
        WITH latest AS (
            SELECT DISTINCT ON (symbol)
                symbol, year, period, market_cap, pe, pb, roe,
                gross_margin, net_margin, revenue_growth
            FROM equity_ratios.stock_ratios
            WHERE frequency = 'quarter'
            ORDER BY symbol, year DESC, period DESC
        ), target AS (
            SELECT sp.symbol, sp.icb_code, sp.icb_code_l3, l.market_cap
            FROM equity_core.stock_profile sp
            JOIN latest l ON l.symbol = sp.symbol
            WHERE sp.symbol = %s
        )
        SELECT
            p.symbol, p.organ_short_name, p.icb_code, p.icb_code_l3,
            l.year, l.period, l.market_cap, l.pe, l.pb, l.roe,
            l.gross_margin, l.net_margin, l.revenue_growth,
            CASE WHEN t.market_cap > 0 THEN l.market_cap / t.market_cap END AS market_cap_ratio,
            (p.icb_code = t.icb_code) AS same_icb_l4
        FROM target t
        JOIN equity_core.stock_profile p
          ON p.icb_code_l3 = t.icb_code_l3 AND p.symbol <> t.symbol
        JOIN latest l ON l.symbol = p.symbol
        WHERE l.market_cap > 0
        ORDER BY
            (p.icb_code = t.icb_code) DESC,
            abs(ln(l.market_cap / NULLIF(t.market_cap, 0))) ASC,
            p.symbol ASC
        LIMIT %s
    """
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '15s'")
        cursor.execute(sql, [symbol, safe_limit])
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    payload: list[dict[str, Any]] = []
    for row in rows:
        ratio = _number_to_float(row.get('market_cap_ratio'))
        payload.append({
            'ticker': row.get('symbol'),
            'name': row.get('organ_short_name'),
            'icb_code': row.get('icb_code'),
            'icb_code_l3': row.get('icb_code_l3'),
            'year': row.get('year'),
            'period': row.get('period'),
            'market_cap': _number_to_float(row.get('market_cap')),
            'market_cap_ratio': ratio,
            'same_icb_l4': bool(row.get('same_icb_l4')),
            'size_comparable': ratio is not None and 0.25 <= ratio <= 4.0,
            'pe': _number_to_float(row.get('pe')),
            'pb': _number_to_float(row.get('pb')),
            'roe': _number_to_float(row.get('roe')),
            'gross_margin': _number_to_float(row.get('gross_margin')),
            'net_margin': _number_to_float(row.get('net_margin')),
            'revenue_growth': _number_to_float(row.get('revenue_growth')),
        })
    return payload


# Map metric key -> raw row key for the company value (None = derived).
_FUND_ROW_KEY = {
    k: (v.company_col.split('.')[-1] if v.company_col else None)
    for k, v in FUNDAMENTAL_METRICS.items()
}
# Map metric key -> raw row key for the industry value (None = no industry).
_FUND_IND_KEY = {
    k: ('ind_' + v.industry_col.split('.')[-1] if v.industry_col else None)
    for k, v in FUNDAMENTAL_METRICS.items()
}


def _scaled(value: Any, scale: float | None) -> float | None:
    f = _number_to_float(value)
    if f is None:
        return None
    if scale is not None:
        return round(f * scale, 10)
    return f


def _cagr(series: list[float | None]) -> float | None:
    """Compound annual growth rate between first and last non-null positive values, in %."""
    pts = [(i, v) for i, v in enumerate(series) if v is not None and v > 0]
    if len(pts) < 2:
        return None
    (i0, v0), (i1, v1) = pts[0], pts[-1]
    n = i1 - i0
    if n <= 0:
        return None
    return ((v1 / v0) ** (1.0 / n) - 1.0) * 100.0


def _latest(series: list[float | None]) -> float | None:
    for v in reversed(series):
        if v is not None:
            return v
    return None


def build_fundamental_response(
    symbol: str,
    params: FundamentalParams,
    industry: dict[str, Any] | None,
    rows: list[dict[str, Any]],
    _reserved: list[Any],
) -> dict[str, Any]:
    years = [int(r['year']) for r in rows]
    periods = [int(r.get('period') or 0) for r in rows]

    metrics: dict[str, Any] = {}
    has_banking = False

    for key, mdef in FUNDAMENTAL_METRICS.items():
        company: list[float | None] = []
        industry_series: list[float | None] = []
        has_industry = _FUND_IND_KEY[key] is not None

        for r in rows:
            if key == 'fcf':
                company.append(_scaled(r.get('fcf_value'), mdef.scale))
            elif key == 'dividend_per_share':
                company.append(_number_to_float(r.get('dps')))
            elif key == 'payout_ratio':
                dps = _number_to_float(r.get('dps'))
                sh = _number_to_float(r.get('shares_out'))
                ni = _number_to_float(r.get('net_income'))
                if dps and sh and ni and ni != 0:
                    company.append(dps * sh / ni * 100.0)
                else:
                    company.append(None)
            elif key == 'dividend_yield':
                dps = _number_to_float(r.get('dps'))
                mc = _number_to_float(r.get('market_cap'))
                sh = _number_to_float(r.get('shares_out'))
                if dps and mc and sh and mc != 0:
                    company.append(dps * sh / mc * 100.0)
                else:
                    company.append(None)
            elif key == 'cash_cycle':
                dso = _number_to_float(r.get('receivables_days'))
                dio = _number_to_float(r.get('inventory_days'))
                dpo = _number_to_float(r.get('payables_days'))
                if dso is not None and dio is not None and dpo is not None:
                    company.append(dso + dio - dpo)
                else:
                    company.append(None)
            else:
                company.append(_scaled(r.get(_FUND_ROW_KEY[key]), mdef.scale))

            if has_industry:
                industry_series.append(_scaled(r.get(_FUND_IND_KEY[key]), mdef.scale))

        if all(v is None for v in company):
            continue

        if mdef.schema_scope == 'banking':
            has_banking = True

        # `_cagr` advances one unit per observation.  It is valid for annual
        # rows, but treating each quarterly observation as a year materially
        # understates growth and previously polluted the AI pack.
        cagr_val = _cagr(company) if mdef.show_cagr and params.frequency == 'annual' else None
        metrics[key] = {
            'company': company,
            'industry': industry_series if has_industry else None,
            'latest': _latest(company),
            'cagr': round(cagr_val, 2) if cagr_val is not None else None,
        }

    industry_payload = None
    if industry and industry.get('l3_code'):
        industry_payload = {
            'l3_code': industry['l3_code'],
            'l3_name': industry.get('l3_name'),
            'l3_name_en': industry.get('l3_name_en'),
            'l3_name_cn': industry.get('l3_name_cn'),
            'l3_name_tw': industry.get('l3_name_tw'),
        }

    return {
        'ticker': symbol,
        'frequency': params.frequency,
        'schema': 'banking' if has_banking else 'corporate',
        'industry': industry_payload,
        'years': years,
        'periods': periods,
        'metrics': metrics,
    }


def _build_fundamental_sql(params: FundamentalParams) -> str:
    """Construct the fundamental-analysis SQL. Pure function (no DB) for testing."""
    return """
        WITH company AS (
            SELECT
                rat.year,
                rat.period,
                rat.revenue, rat.net_income, rat.roe, rat.roa, rat.roic,
                rat.pe, rat.pb, rat.ev_ebitda, rat.peg, rat.eps,
                rat.market_cap, rat.shares_out, rat.equity,
                rat.revenue_growth, rat.gross_margin, rat.ebit_margin, rat.net_margin,
                rat.interest_coverage, rat.debt_equity, rat.financial_leverage,
                rat.current_ratio, rat.quick_ratio,
                rat.receivables_days, rat.inventory_days, rat.payables_days, rat.asset_turnover, rat.fa_turnover,
                rat.nim, rat.npl_ratio, rat.casa, rat.cost_to_income, rat.loan_deposit, rat.credit_growth, rat.car
            FROM equity_ratios.stock_ratios rat
            WHERE rat.symbol = %(symbol)s AND rat.frequency = %(freq)s
        ),
        industry AS (
            SELECT
                icb.year,
                icb.period,
                icb.roe, icb.roa, icb.roic, icb.pe, icb.pb, icb.ev_ebitda,
                icb.revenue_growth, icb.gross_margin, icb.ebit_margin, icb.net_margin,
                icb.debt_equity, icb.current_ratio,
                icb.receivables_days, icb.inventory_days, icb.asset_turnover,
                icb.nim, icb.npl_ratio, icb.casa, icb.cost_to_income, icb.loan_deposit, icb.credit_growth
            FROM equity_ratios.icb_ratios icb
            WHERE icb.icb_code = %(l3_code)s AND icb.frequency = %(freq)s
        ),
        fcf AS (
            SELECT
                year,
                period,
                SUM(CASE WHEN field_code = 'cfa18' THEN value ELSE 0 END)
                  + SUM(CASE WHEN field_code = 'cfa23' THEN value ELSE 0 END) AS fcf_value
            FROM equity_core.stock_statements
            WHERE symbol = %(symbol)s AND stmt_type = 'cash_flow' AND frequency = %(freq)s
              AND field_code IN ('cfa18','cfa23')
            GROUP BY year, period
        ),
        dividends AS (
            SELECT
                EXTRACT(YEAR FROM exright_date)::int AS year,
                SUM(cash_amount_vnd) AS dps
            FROM tradingweb_events.corporate_action_normalized
            WHERE symbol = %(symbol)s
              AND action_type = 'cash_dividend'
              AND cash_amount_vnd IS NOT NULL AND cash_amount_vnd > 0
              AND exright_date IS NOT NULL
            GROUP BY 1
        )
        SELECT
            c.*,
            i.roe AS ind_roe, i.roa AS ind_roa, i.roic AS ind_roic,
            i.pe AS ind_pe, i.pb AS ind_pb, i.ev_ebitda AS ind_ev_ebitda,
            i.revenue_growth AS ind_revenue_growth, i.gross_margin AS ind_gross_margin,
            i.ebit_margin AS ind_ebit_margin, i.net_margin AS ind_net_margin,
            i.debt_equity AS ind_debt_equity, i.current_ratio AS ind_current_ratio,
            i.receivables_days AS ind_receivables_days, i.inventory_days AS ind_inventory_days,
            i.asset_turnover AS ind_asset_turnover,
            i.nim AS ind_nim, i.npl_ratio AS ind_npl_ratio, i.casa AS ind_casa,
            i.cost_to_income AS ind_cost_to_income, i.loan_deposit AS ind_loan_deposit,
            i.credit_growth AS ind_credit_growth,
            f.fcf_value,
            d.dps
        FROM company c
        LEFT JOIN industry i ON i.year = c.year AND i.period = c.period
        LEFT JOIN fcf f ON f.year = c.year AND f.period = c.period
        LEFT JOIN dividends d ON d.year = c.year AND %(freq)s = 'annual'
        ORDER BY c.year, c.period
    """


def fetch_fundamental_analysis(ticker: str, params: FundamentalParams) -> dict[str, Any]:
    symbol = ticker.upper()
    profile_sql = """
        SELECT sp.icb_code, icb.icb_code_path, icb.icb_name_path
        FROM equity_core.stock_profile sp
        LEFT JOIN equity_core.icb_industry icb ON icb.icb_code = sp.icb_code
        WHERE sp.symbol = %s
    """
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute(profile_sql, [symbol])
        prow = cursor.fetchone()
        if prow is None:
            return build_fundamental_response(symbol, params, None, [], [])

        icb_code_path = prow[1] or ''
        icb_name_path = prow[2] or ''
        path_codes = icb_code_path.split('/')
        path_names = icb_name_path.split('/')
        l3_code = path_codes[2] if len(path_codes) >= 3 else None
        l3_name = path_names[2] if len(path_names) >= 3 else None
        industry = {'l3_code': l3_code, 'l3_name': l3_name} if l3_code else None

        # Localized L3 industry names (icb_i18n holds en/zh-cn/zh-tw; vi falls
        # back to the path name). Lets the frontend render the industry label
        # in the active language instead of always Vietnamese.
        if industry:
            cursor.execute(
                """
                SELECT name_vi, name_en, name_zh_cn, name_zh_tw
                FROM tradingweb_ref.icb_i18n
                WHERE icb_code = %s AND is_active = true
                LIMIT 1
                """,
                [l3_code],
            )
            i18n_row = cursor.fetchone()
            if i18n_row:
                industry['l3_name'] = i18n_row[0] or l3_name
                industry['l3_name_en'] = i18n_row[1]
                industry['l3_name_cn'] = i18n_row[2]
                industry['l3_name_tw'] = i18n_row[3]

        l3_for_sql = l3_code if l3_code else ''
        sql = _build_fundamental_sql(params)
        cursor.execute(sql, {'symbol': symbol, 'l3_code': l3_for_sql, 'freq': params.frequency})
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, r)) for r in cursor.fetchall()]

    return build_fundamental_response(symbol, params, industry, rows, [])


def build_stock_overview_response(rows: list[dict[str, Any]], count: int) -> dict[str, Any]:
    return {
        'count': count,
        'next': None,
        'previous': None,
        'results': [_adapt_stock_row(row) for row in rows],
    }


def build_company_detail_response(row: dict[str, Any]) -> dict[str, Any]:
    symbol = row.get('symbol')
    icb_levels = _icb_hierarchy_payloads(
        row.get('icb_code_path'),
        row.get('icb_name_path'),
        row.get('icb_code'),
        row.get('icb_name'),
        row.get('icb_translations'),
    )
    return {
        'ticker': symbol,
        'name': row.get('organ_short_name') or row.get('organ_name') or symbol,
        'name_en': row.get('name_en'),
        'name_cn': row.get('name_zh_cn'),
        'name_tw': row.get('name_zh_tw'),
        'names': {
            'vn': row.get('name_vi') or row.get('organ_short_name') or row.get('organ_name') or symbol,
            'en': row.get('name_en'),
            'cn': row.get('name_zh_cn'),
            'tw': row.get('name_zh_tw'),
        },
        'exchange': _normalize_exchange(row.get('com_group_code')),
        'icb_level1': icb_levels[0],
        'icb_level2': icb_levels[1],
        'icb_level3': icb_levels[2],
        'icb_level4': icb_levels[3],
        'description': row.get('description') or '',
        'history': '',
        'website': '',
        'market_cap': _number_to_string(row.get('market_cap')),
        'pe_ratio': _number_to_string(row.get('pe')),
        'pb_ratio': _number_to_string(row.get('pb')),
        'roe': _ratio_to_percent_string(row.get('roe')),
        'roa': _ratio_to_percent_string(row.get('roa')),
        'eps': _number_to_string(row.get('eps')),
        'bvps': _number_to_string(row.get('bvps')),
        'beta': None,
        'total_volume': _number_to_string(row.get('total_volume')),
        'avg_volume_30d': _number_to_string(row.get('avg_volume_30d')),
        'high_52w': _number_to_string(row.get('high_52w')),
        'low_52w': _number_to_string(row.get('low_52w')),
        'foreign_room': _number_to_string(row.get('foreign_room')),
        'foreign_buy': _number_to_string(row.get('foreign_buy_volume')),
        'foreign_sell': _number_to_string(row.get('foreign_sell_volume')),
        'foreign_ownership_pct': _number_to_string(row.get('foreign_pct')),
        'cash_dividend': None,
        'dividend_yield': _number_to_string(row.get('dividend_yield')),
        'last_price': _number_to_string(row.get('close_price')),
        'price_change': _number_to_string(row.get('price_change')),
        'change_1d': _number_to_string(row.get('pct_price_change')),
    }


def build_daily_candle_response(
    ticker: str,
    rows: list[dict[str, Any]],
    params: DailyCandleParams | None = None,
) -> list[dict[str, Any]]:
    params = params or DailyCandleParams()
    payload = []
    for idx, row in enumerate(rows):
        trading_date = row.get('trading_date')
        use_unadjusted = params.price_mode == 'unadjusted' and all(
            row.get(key) is not None for key in (
                'unadjusted_open_price',
                'unadjusted_high_price',
                'unadjusted_low_price',
                'unadjusted_close_price',
            )
        )
        price_prefix = 'unadjusted_' if use_unadjusted else ''
        item = {
            'id': idx + 1,
            'ticker': ticker,
            'date': trading_date.isoformat() if hasattr(trading_date, 'isoformat') else str(trading_date),
            'open': _number_to_float(row.get(f'{price_prefix}open_price')) or 0,
            'high': _number_to_float(row.get(f'{price_prefix}high_price')) or 0,
            'low': _number_to_float(row.get(f'{price_prefix}low_price')) or 0,
            'close': _number_to_float(row.get(f'{price_prefix}close_price')) or 0,
            'volume': _number_to_int(row.get('volume')) or 0,
        }
        if params.include_adjustment_meta or params.price_mode == 'unadjusted':
            item.update({
                'price_type': 'unadjusted' if use_unadjusted else 'adjusted',
                'price_unit': 'thousand_vnd',
                'adjustment_factor': _number_to_float(row.get('adjustment_factor')),
                'adjustment_policy': row.get('adjustment_policy'),
                'adjustment_quality': row.get('adjustment_quality'),
                'adjustment_version': row.get('adjustment_version'),
            })
        payload.append(item)
    return payload


def build_company_events_response(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    payload = []
    for row in rows:
        event_date = row.get('event_date')
        payload.append({
            'symbol': row.get('symbol'),
            'event_date': event_date.isoformat() if hasattr(event_date, 'isoformat') else str(event_date),
            'event_type': row.get('event_type'),
            'event_code': row.get('event_code'),
            'event_title': row.get('event_title'),
            'event_title_i18n': {
                'vi': row.get('event_title_vi') or row.get('event_title'),
                'en': row.get('event_title_en') or row.get('event_title_vi') or row.get('event_title'),
                'cn': row.get('event_title_cn') or row.get('event_title_vi') or row.get('event_title'),
                'tw': row.get('event_title_tw') or row.get('event_title_vi') or row.get('event_title'),
            },
            'marker_label': row.get('marker_label'),
            'marker_color': row.get('marker_color'),
            'marker_priority': row.get('marker_priority'),
            'tooltip': _json_object(row.get('tooltip_payload')),
            'source': row.get('source'),
        })
    return payload


def build_company_dividends_response(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    payload = []
    for row in rows:
        payload.append({
            'symbol': row.get('symbol'),
            'exright_date': _date_to_iso(row.get('exright_date')),
            'record_date': _date_to_iso(row.get('record_date')),
            'payment_date': _date_to_iso(row.get('payment_or_issue_date')),
            'cash_amount_vnd': _number_to_float(row.get('cash_amount_vnd')),
            'prev_trading_date': _date_to_iso(row.get('prev_trading_date')),
            'prev_unadjusted_close_vnd': _number_to_float(row.get('prev_unadjusted_close_vnd')),
            'yield_pct': _number_to_float(row.get('yield_pct')),
            'audit_status': row.get('audit_status'),
            'source': row.get('source'),
        })
    return payload


def build_adjustment_status_response(ticker: str, row: tuple[Any, ...] | None) -> dict[str, Any]:
    if row is None:
        return {
            'ticker': ticker,
            'formula_version': 'ssi_inferred_v1',
            'available': False,
            'quality': None,
            'price_rows_total': 0,
            'price_rows_materialized': 0,
            'factor_count': 0,
            'factor_review_count': 0,
            'parse_issues': 0,
            'earliest_price_date': None,
            'latest_price_date': None,
        }
    total, materialized, earliest, latest, factor_count, factor_review_count, quality, parse_issues = row
    total_i = int(total or 0)
    materialized_i = int(materialized or 0)
    return {
        'ticker': ticker,
        'formula_version': 'ssi_inferred_v1',
        'available': materialized_i > 0 and int(factor_review_count or 0) == 0,
        'quality': quality,
        'price_rows_total': total_i,
        'price_rows_materialized': materialized_i,
        'factor_count': int(factor_count or 0),
        'factor_review_count': int(factor_review_count or 0),
        'parse_issues': int(parse_issues or 0),
        'earliest_price_date': _date_to_iso(earliest),
        'latest_price_date': _date_to_iso(latest),
    }


def build_financial_report_response(
    ticker: str,
    report_type: str,
    rows: list[dict[str, Any]],
    term_type: int,
    financial_schema: str = 'corporate',
) -> list[dict[str, Any]]:
    grouped: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for row in rows:
        if not _is_allowed_statement_field(report_type, row.get('field_code'), financial_schema):
            continue
        grouped.setdefault((int(row['year']), int(row['period'])), []).append(row)

    reports = []
    for idx, ((year, period), report_rows) in enumerate(sorted(grouped.items(), reverse=True), start=1):
        reports.append(_base_financial_report(
            report_id=idx,
            ticker=ticker,
            report_type=report_type,
            financial_schema=financial_schema,
            year=year,
            period=period,
            term_type=term_type,
            values=[
                _financial_value(
                    field_code=row.get('field_code'),
                    label=_verified_field_label(row.get('field_code')) or row.get('label') or row.get('field_code'),
                    unit=_statement_unit(row.get('unit_note')),
                    value=_number_to_float(row.get('value')),
                    source_table='stock_statements',
                    display_order=_field_display_order(row.get('field_code')),
                    section=_field_section(row.get('field_code')),
                    verified_status='verified',
                    bold=1 if row.get('is_key_field') else 0,
                )
                for row in sorted(report_rows, key=lambda item: _statement_sort_key(report_type, item.get('field_code')))
                if row.get('value') is not None
            ],
        ))
    return reports


def build_ratio_report_response(
    ticker: str,
    rows: list[dict[str, Any]],
    term_type: int,
    financial_schema: str = 'corporate',
) -> list[dict[str, Any]]:
    reports = []
    for idx, row in enumerate(rows, start=1):
        year = int(row['year'])
        period = int(row['period'])
        values = []
        for field, label, unit in RATIO_FIELD_DEFINITIONS:
            if not _ratio_field_applies_to_schema(field, financial_schema):
                continue
            raw_value = row.get(field)
            if raw_value is None:
                continue
            value = _number_to_float(raw_value)
            if field in RATIO_PERCENT_FIELDS and value is not None:
                value = round(value * 100, 6)
            values.append(_financial_value(
                field_code=field,
                label=label,
                unit=unit,
                value=value,
                source_table='stock_ratios',
                display_order=len(values) + 1,
                section='ratio',
                verified_status='verified',
            ))

        reports.append(_base_financial_report(
            report_id=idx,
            ticker=ticker,
            report_type='CSTC',
            financial_schema=financial_schema,
            year=year,
            period=period,
            term_type=term_type,
            values=values,
        ))
    return reports


def build_bctt_summary_response(
    ticker: str,
    reports_by_type: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[int, str], dict[str, Any]] = {}
    for report_type, reports in reports_by_type.items():
        for report in reports:
            key = (int(report['year']), str(report['period']))
            grouped.setdefault(key, {'year': report['year'], 'period': report['period'], 'ticker': ticker, 'reports': {}})
            grouped[key]['reports'][report_type] = report

    return [
        payload
        for _, payload in sorted(
            grouped.items(),
            key=lambda item: (int(item[1]['year']), _period_sort_key(item[1]['period'])),
            reverse=True,
        )
    ]


def _adapt_stock_row(row: dict[str, Any]) -> dict[str, Any]:
    symbol = row.get('symbol')
    icb_levels = _icb_hierarchy_payloads(
        row.get('icb_code_path'),
        row.get('icb_name_path'),
        row.get('icb_code'),
        row.get('icb_name'),
        row.get('icb_translations'),
    )
    return {
        'ticker': symbol,
        'name': row.get('organ_short_name') or symbol,
        'name_en': row.get('name_en'),
        'name_cn': row.get('name_zh_cn'),
        'name_tw': row.get('name_zh_tw'),
        'names': {
            'vn': row.get('name_vi') or row.get('organ_short_name') or symbol,
            'en': row.get('name_en'),
            'cn': row.get('name_zh_cn'),
            'tw': row.get('name_zh_tw'),
        },
        'exchange': _normalize_exchange(row.get('exchange')),
        'sector_name': row.get('icb_name'),
        'sector_code': row.get('icb_code'),
        'industry_name': row.get('icb_name'),
        'industry_code': row.get('icb_code'),
        'icb_level1': icb_levels[0],
        'icb_level2': icb_levels[1],
        'icb_level3': icb_levels[2],
        'icb_level4': icb_levels[3],
        'market_cap': _number_to_string(row.get('market_cap')),
        'pe_ratio': _number_to_string(row.get('pe')),
        'pb_ratio': _number_to_string(row.get('pb')),
        'valuation_pe_ttm': _number_to_string(row.get('valuation_pe_ttm')),
        'valuation_pb': _number_to_string(row.get('valuation_pb')),
        'pe_median_3y': _number_to_string(row.get('pe_median_3y')),
        'pb_median_3y': _number_to_string(row.get('pb_median_3y')),
        'pe_obs_3y': _number_to_int(row.get('pe_obs_3y')),
        'pb_obs_3y': _number_to_int(row.get('pb_obs_3y')),
        'pe_discount_3y_pct': _number_to_string(row.get('pe_discount_3y_pct')),
        'pb_discount_3y_pct': _number_to_string(row.get('pb_discount_3y_pct')),
        'valuation_discount_3y_pct': _number_to_string(row.get('valuation_discount_3y_pct')),
        'roe': _ratio_to_percent_string(row.get('roe')),
        'roa': _ratio_to_percent_string(row.get('roa')),
        'eps': _number_to_string(row.get('eps')),
        'ps': _number_to_string(row.get('ps')),
        'ev_ebitda': _number_to_string(row.get('ev_ebitda')),
        'peg': _number_to_string(row.get('peg')),
        'debt_equity': _number_to_string(row.get('debt_equity')),
        'gross_margin': _ratio_to_percent_string(row.get('gross_margin')),
        'net_margin': _ratio_to_percent_string(row.get('net_margin')),
        'revenue_growth': _ratio_to_percent_string(row.get('revenue_growth')),
        'profit_growth': _ratio_to_percent_string(row.get('profit_growth')),
        'current_ratio': _number_to_string(row.get('current_ratio')),
        'change_1d': _number_to_float(row.get('pct_price_change')),
        'change_1w': None,
        'change_1m': None,
        'change_6m': None,
        'change_1y': None,
        'change_3y': None,
        'free_float': _number_to_string(row.get('free_float')),
        'free_float_rate': _ratio_to_percent_string(row.get('free_float_rate')),
        'outstanding_shares': _number_to_int(row.get('outstanding_shares')),
        'free_float_shares': _number_to_int(row.get('free_float')),
        'foreign_room': _number_to_string(row.get('foreign_room')),
        'foreign_room_pct': _ratio_to_percent_of_outstanding_string(row.get('foreign_room'), row.get('outstanding_shares')),
        'foreign_ownership_pct': _ratio_to_percent_string(row.get('foreign_pct')),
        'max_foreign_pct': _ratio_to_percent_string(row.get('max_foreign_pct')),
        'trade_value': _number_to_float(row.get('trade_value')),
        'avg_trade_value_30d': _number_to_float(row.get('avg_trade_value_30d')),
        'deal_value': _number_to_float(row.get('deal_value')),
        'turnover_rate': _safe_div(row.get('volume'), row.get('outstanding_shares')),
        'free_float_turnover_rate': _safe_div(row.get('volume'), row.get('free_float')),
        'amplitude': _compute_amplitude(row),
        'change_5d': _number_to_float(row.get('change_5d')),
        'rsi_14': _number_to_float(row.get('rsi_14')),
        'ma_value': _number_to_float(row.get('ma_value')),
        'macd_line': _number_to_float(row.get('macd_line')),
        'macd_signal_line': _number_to_float(row.get('macd_signal_line')),
        'bb_position': row.get('bb_position'),
        'volume': _number_to_int(row.get('volume')),
        'avg_volume_30d': _number_to_int(row.get('avg_volume_30d') if row.get('avg_volume_30d') is not None else row.get('volume')),
        'dividend_yield': _number_to_string(row.get('dividend_yield')),
        'cash_dividend_ttm_per_share': _number_to_string(row.get('cash_dividend_ttm_per_share')),
        'dividend_years_paid_3y': _number_to_int(row.get('dividend_years_paid_3y')),
    }


def _safe_div(num: Any, den: Any) -> float | None:
    n = _number_to_float(num)
    d = _number_to_float(den)
    if n is None or d is None or d == 0:
        return None
    return n / d


def _ratio_to_percent_of_outstanding_string(value: Any, outstanding_shares: Any) -> str | None:
    ratio = _safe_div(value, outstanding_shares)
    if ratio is None:
        return None
    return f'{ratio * 100:.2f}'


def _compute_amplitude(row: dict[str, Any]) -> float | None:
    high = _number_to_float(row.get('high_price'))
    low = _number_to_float(row.get('low_price'))
    close = _number_to_float(row.get('close_price'))
    pct = _number_to_float(row.get('pct_price_change'))
    if high is None or low is None or close is None or pct is None:
        return None
    denom = 1 + pct
    if denom == 0:
        return None
    prev_close = close / denom
    if prev_close == 0:
        return None
    return (high - low) / prev_close


@lru_cache(maxsize=1)
def _icb_i18n_registry() -> dict[str, dict[str, Any]]:
    sql = """
        SELECT icb_code, name_vi, name_en, name_zh_cn, name_zh_tw
        FROM tradingweb_ref.icb_i18n
        WHERE is_active = true
    """
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql)
        rows = cursor.fetchall()

    return {
        str(row[0]): {
            'name': row[1],
            'name_en': row[2],
            'name_cn': row[3],
            'name_tw': row[4],
        }
        for row in rows
    }


def _attach_icb_translations(rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    registry = _icb_i18n_registry()
    for row in rows:
        codes = [part for part in str(row.get('icb_code_path') or '').split('/') if part]
        if not codes and row.get('icb_code'):
            codes = [str(row.get('icb_code'))]
        row['icb_translations'] = {
            code: registry[code]
            for code in codes
            if code in registry
        }


def _icb_payload(code: Any, name: Any, translations: dict[str, dict[str, Any]] | None = None) -> dict[str, Any] | None:
    if not code and not name:
        return None
    clean_code = str(code) if code is not None else code
    translated = (translations or {}).get(clean_code) if clean_code else None
    clean_name = translated.get('name') if translated else (str(name).strip() if name is not None else name)
    name_en = translated.get('name_en') if translated else None
    name_cn = translated.get('name_cn') if translated else None
    name_tw = translated.get('name_tw') if translated else None
    return {
        'id': code,
        'code': code,
        'name': clean_name,
        'name_en': name_en,
        'name_cn': name_cn,
        'name_tw': name_tw,
        'names': {
            'vn': clean_name,
            'en': name_en,
            'cn': name_cn,
            'tw': name_tw,
        },
    }


def _icb_hierarchy_payloads(
    code_path: Any,
    name_path: Any,
    fallback_code: Any,
    fallback_name: Any,
    translations: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any] | None]:
    codes = [part for part in str(code_path or '').split('/') if part]
    names = [part for part in str(name_path or '').split('/') if part]
    if not codes:
        payload = _icb_payload(fallback_code, fallback_name, translations)
        return [payload, payload, payload, payload]

    payloads: list[dict[str, Any] | None] = []
    for index in range(4):
        code = codes[index] if index < len(codes) else None
        name = names[index] if index < len(names) else None
        payloads.append(_icb_payload(code, name, translations))
    return payloads


def _build_where(params: StockOverviewParams) -> tuple[str, list[Any]]:
    clauses = []
    sql_params: list[Any] = []

    if params.exchange:
        clauses.append('sp.com_group_code = %s')
        sql_params.append(params.exchange)
    elif params.exchanges:
        clauses.append(f"sp.com_group_code IN ({', '.join(['%s'] * len(params.exchanges))})")
        sql_params.extend(params.exchanges)
    if params.symbols:
        clauses.append(f"sp.symbol IN ({', '.join(['%s'] * len(params.symbols))})")
        sql_params.extend(params.symbols)
    if params.search:
        search = f'%{params.search}%'
        clauses.append('(sp.symbol ILIKE %s OR sp.organ_short_name ILIKE %s OR sp.organ_name ILIKE %s)')
        sql_params.extend([search, search, search])
    if params.sector_code:
        clauses.append('(icb.icb_code_path = %s OR icb.icb_code_path LIKE %s)')
        sql_params.extend([params.sector_code, f'{params.sector_code}/%'])
    if params.icb_level2:
        clauses.append('(icb.icb_code_path = %s OR icb.icb_code_path LIKE %s)')
        sql_params.extend([params.icb_level2, f'%/{params.icb_level2}/%'])
    if params.icb_level3:
        clauses.append('(icb.icb_code_path = %s OR icb.icb_code_path LIKE %s)')
        sql_params.extend([params.icb_level3, f'%/{params.icb_level3}/%'])
    if params.icb_level4:
        clauses.append('(icb.icb_code_path = %s OR icb.icb_code_path LIKE %s OR sp.icb_code = %s)')
        sql_params.extend([params.icb_level4, f'%/{params.icb_level4}/%', params.icb_level4])
    if params.industry_code:
        clauses.append('(icb.icb_code_path = %s OR icb.icb_code_path LIKE %s OR sp.icb_code = %s)')
        sql_params.extend([params.industry_code, f'%/{params.industry_code}/%', params.industry_code])
    elif params.industry_codes:
        clauses.append(f"sp.icb_code IN ({', '.join(['%s'] * len(params.industry_codes))})")
        sql_params.extend(params.industry_codes)
    for key, value in (params.ranges or {}).items():
        column, operator = RANGE_FILTERS[key]
        clauses.append(f'{column} IS NOT NULL AND {column} {operator} %s')
        sql_params.append(value)

    if not clauses:
        return '', sql_params
    return 'WHERE ' + ' AND '.join(clauses), sql_params


def _build_order(params: StockOverviewParams) -> tuple[str, list[Any]]:
    ordering = params.ordering
    direction = 'DESC' if ordering.startswith('-') else 'ASC'
    key = ordering[1:] if ordering.startswith('-') else ordering
    column = ORDERING_COLUMNS[key]
    order_params: list[Any] = []
    search_rank = ''
    if params.search:
        order_params.extend([params.search, f'{params.search}%', f'%{params.search}%', f'%{params.search}%'])
        search_rank = """
            CASE
                WHEN UPPER(sp.symbol) = UPPER(%s) THEN 0
                WHEN sp.symbol ILIKE %s THEN 1
                WHEN sp.organ_short_name ILIKE %s OR sp.organ_name ILIKE %s THEN 2
                ELSE 3
            END ASC,
        """
    return f'ORDER BY {search_rank} {column} {direction} NULLS LAST, sp.symbol ASC', order_params


def _fetch_statement_reports(
    params: FinancialReportParams,
    report_type: str,
    financial_schema: str,
) -> list[dict[str, Any]]:
    stmt_type = STATEMENT_REPORT_TYPES[report_type]
    allowed_prefixes = FINANCIAL_SCHEMA_PREFIXES[financial_schema][report_type]
    verified_codes = tuple(sorted(VERIFIED_STATEMENT_FIELD_CODES[report_type]))
    clauses = [
        'ss.symbol = %s',
        'ss.frequency = %s',
        'ss.stmt_type = %s',
        f"left(lower(ss.field_code), 3) IN ({', '.join(['%s'] * len(allowed_prefixes))})",
        f"lower(ss.field_code) IN ({', '.join(['%s'] * len(verified_codes))})",
    ]
    sql_params: list[Any] = [
        params.ticker,
        params.frequency,
        stmt_type,
        *allowed_prefixes,
        *verified_codes,
    ]
    _append_financial_period_filters(clauses, sql_params, params)

    periods_sql = f"""
        SELECT ss.year, ss.period
        FROM equity_core.stock_statements ss
        WHERE {' AND '.join(clauses)}
        GROUP BY ss.year, ss.period
        ORDER BY ss.year DESC, ss.period DESC
        LIMIT %s
    """

    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute(periods_sql, [*sql_params, params.limit])
        periods = cursor.fetchall()
        if not periods:
            return []

        period_clauses = ['(ss.year = %s AND ss.period = %s)' for _ in periods]
        period_params = [value for period in periods for value in period]
        data_sql = f"""
            SELECT
                ss.year,
                ss.period,
                ss.field_code,
                ss.value,
                fc.label,
                fc.unit_note,
                fc.is_key_field
            FROM equity_core.stock_statements ss
            LEFT JOIN equity_core.fiintrade_field_catalog fc
              ON fc.stmt_type = ss.stmt_type
             AND fc.field_code = ss.field_code
            WHERE ss.symbol = %s
              AND ss.frequency = %s
              AND ss.stmt_type = %s
              AND ({' OR '.join(period_clauses)})
            ORDER BY
                ss.year DESC,
                ss.period DESC,
                regexp_replace(lower(ss.field_code), '[0-9]+$', '') ASC,
                NULLIF(regexp_replace(lower(ss.field_code), '^[^0-9]+', ''), '')::int ASC,
                ss.field_code ASC
        """
        cursor.execute(data_sql, [params.ticker, params.frequency, stmt_type, *period_params])
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    return build_financial_report_response(
        params.ticker,
        report_type,
        rows,
        params.term_type,
        financial_schema=financial_schema,
    )


def _fetch_ratio_reports(params: FinancialReportParams, financial_schema: str) -> list[dict[str, Any]]:
    clauses = ['symbol = %s', 'frequency = %s']
    sql_params: list[Any] = [params.ticker, params.frequency]
    _append_financial_period_filters(clauses, sql_params, params)
    columns = ', '.join(field for field, _, _ in RATIO_FIELD_DEFINITIONS)
    sql = f"""
        SELECT year, period, {columns}
        FROM equity_ratios.stock_ratios
        WHERE {' AND '.join(clauses)}
        ORDER BY year DESC, period DESC
        LIMIT %s
    """

    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute(sql, [*sql_params, params.limit])
        column_names = [col[0] for col in cursor.description]
        rows = [dict(zip(column_names, row)) for row in cursor.fetchall()]

    return build_ratio_report_response(
        params.ticker,
        rows,
        params.term_type,
        financial_schema=financial_schema,
    )


def _append_financial_period_filters(
    clauses: list[str],
    sql_params: list[Any],
    params: FinancialReportParams,
) -> None:
    if params.year is not None:
        clauses.append('year = %s' if not clauses[0].startswith('ss.') else 'ss.year = %s')
        sql_params.append(params.year)
    if params.period is not None:
        clauses.append('period = %s' if not clauses[0].startswith('ss.') else 'ss.period = %s')
        sql_params.append(params.period)


def _base_financial_report(
    report_id: int,
    ticker: str,
    report_type: str,
    financial_schema: str,
    year: int,
    period: int,
    term_type: int,
    values: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        'id': report_id,
        'ticker': ticker,
        'report_type': report_type,
        'financial_schema': financial_schema,
        'business_type': 1,
        'year': year,
        'period': _format_period(period, term_type),
        'term_type': term_type,
        'united': None,
        'audited_status': None,
        'period_begin': None,
        'period_end': None,
        'report_date': None,
        'unit': 1,
        'values': values,
    }


def _financial_value(
    field_code: Any,
    label: Any,
    unit: str | None,
    value: float | None,
    source_table: str,
    display_order: int,
    section: str,
    verified_status: str,
    bold: int = 0,
) -> dict[str, Any]:
    entry = get_financial_field_registry().get(str(field_code or '').lower()) or {}
    vi_label = entry.get('vi') or label
    en_label = entry.get('en')
    zh_cn_label = entry.get('zh_cn')
    zh_tw_label = entry.get('zh_tw')
    return {
        'field_code': str(field_code),
        'label': vi_label,
        'label_en': en_label,
        'label_cn': zh_cn_label,
        'label_tw': zh_tw_label,
        'unit': unit,
        'source_table': source_table,
        'section': section,
        'display_order': display_order,
        'verified_status': verified_status,
        'style': None,
        'bold': bold,
        'level': 0,
        'component': None,
        'value_decimals': None,
        'value': value,
        'value1': value,
        'value2': None,
        'value3': None,
        'value4': None,
        'is_derived': False,
    }


def _field_display_order(field_code: Any) -> int:
    text = str(field_code or '')
    suffix = ''
    for char in reversed(text):
        if char.isdigit():
            suffix = char + suffix
        else:
            break
    if suffix:
        return int(suffix)
    return 0


def _verified_field_label(field_code: Any) -> str | None:
    entry = get_financial_field_registry().get(str(field_code or '').lower())
    if not entry:
        return None
    return entry.get('vi')


def _is_allowed_statement_field(
    report_type: str,
    field_code: Any,
    financial_schema: str = 'corporate',
) -> bool:
    prefixes = FINANCIAL_SCHEMA_PREFIXES.get(financial_schema, FINANCIAL_SCHEMA_PREFIXES['corporate']).get(report_type)
    if not prefixes:
        return True
    text = str(field_code or '').lower()
    return text[:3] in prefixes and text in VERIFIED_STATEMENT_FIELD_CODES.get(report_type, set())


def _ratio_field_applies_to_schema(field: str, financial_schema: str) -> bool:
    if field in UNIVERSAL_RATIO_FIELDS:
        return True
    if field in RESERVED_RATIO_FIELDS:
        return False
    if financial_schema == 'banking':
        return field in BANKING_RATIO_FIELDS
    return field in NON_BANK_RATIO_FIELDS


def _fetch_financial_schema(ticker: str) -> str:
    sql = """
        SELECT icb_code, icb_code_l3
        FROM equity_core.stock_profile
        WHERE symbol = %s
        LIMIT 1
    """
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql, [ticker])
        row = cursor.fetchone()
    if not row:
        return 'corporate'
    return detect_financial_schema(row[0], row[1])


def detect_financial_schema(icb_code: Any, icb_code_l3: Any = None) -> str:
    code = str(icb_code or '')
    code_l3 = str(icb_code_l3 or '')
    if code_l3.startswith('835') or code.startswith('835'):
        return 'banking'
    if code_l3.startswith('877') or code.startswith('877'):
        return 'securities'
    if code_l3.startswith(('853', '857')) or code.startswith(('853', '857')):
        return 'insurance'
    return 'corporate'


def _statement_sort_key(report_type: str, field_code: Any) -> tuple[int, int, str]:
    text = str(field_code or '')
    prefix = text.lower()[:3]
    return (
        STATEMENT_PREFIX_RANK.get(report_type, {}).get(prefix, 99),
        _field_display_order(text),
        text.lower(),
    )


def _field_section(field_code: Any) -> str:
    text = str(field_code or '').lower()
    if text.startswith(('bsa', 'isa', 'cfa')):
        return 'universal'
    if text.startswith(('bsb', 'isb', 'cfb')):
        return 'banking'
    if text.startswith(('bsi', 'isi', 'cfi')):
        return 'insurance'
    if text.startswith(('bss', 'iss', 'cfs')):
        return 'securities'
    return 'other'


def _format_period(period: int, term_type: int) -> str:
    if term_type == 2:
        return f'Q{period}'
    return 'Y'


def _period_sort_key(period: Any) -> int:
    text = str(period)
    if text.upper().startswith('Q'):
        return _parse_int(text[1:], 'period')
    return 0


def _statement_unit(unit_note: Any) -> str | None:
    text = str(unit_note or '').lower()
    if 'raw_vnd' in text:
        return 'VND'
    return None


def _parse_int(value: Any, field: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f'{field} must be an integer')


def _parse_optional_int(value: Any, field: str) -> int | None:
    if value in (None, ''):
        return None
    return _parse_int(value, field)


def _parse_period(value: Any) -> int | None:
    if value in (None, ''):
        return None
    text = str(value).strip().upper()
    if text.startswith('Q'):
        text = text[1:]
    return _parse_int(text, 'period')


def _parse_decimal(value: Any, field: str) -> Decimal:
    try:
        return Decimal(str(value))
    except Exception:
        raise ValueError(f'{field} must be numeric')


def _parse_bool(value: Any, default: bool | None = None) -> bool:
    if value in (None, ''):
        if default is not None:
            return default
        raise ValueError('boolean value is required')
    text = str(value).strip().lower()
    if text in {'1', 'true', 'yes', 'y', 'on'}:
        return True
    if text in {'0', 'false', 'no', 'n', 'off'}:
        return False
    raise ValueError('boolean value must be 0 or 1')


def _blank_to_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_csv_values(value: Any) -> tuple[str, ...]:
    if value in (None, ''):
        return ()
    return tuple(item for item in (part.strip() for part in str(value).split(',')) if item)


def _number_to_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


def _number_to_int(value: Any) -> int | None:
    if value is None:
        return None
    return int(float(value))


def _date_to_iso(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, 'isoformat') else str(value)


def _json_object(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _number_to_string(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _ratio_to_percent_string(value: Any) -> str | None:
    if value is None:
        return None
    return f'{float(value) * 100:.2f}'


def _normalize_exchange(value: Any) -> str:
    text = (str(value).strip().upper() if value is not None else '')
    return CANONICAL_TO_FRONTEND_EXCHANGE.get(text, {'HSX': 'HOSE'}.get(text, text or 'UNKNOWN'))


def _canonical_exchange(value: str | None) -> str | None:
    if value is None:
        return None
    return FRONTEND_TO_CANONICAL_EXCHANGE.get(value.upper(), value)
