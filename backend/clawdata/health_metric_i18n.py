"""
i18n labels for financial ratio metric field codes used in the health-score pillars.

The keys match the ratio field codes read from equity_ratios.stock_ratios
(see AVAILABLE_RATIO_METRICS in health_scoring.py). Vietnamese labels mirror
RATIO_FIELD_DEFINITIONS in clawdata/queries.py; en/cn/tw use standard financial
terminology, kept consistent with the Chinese terms used in the screener filter
(毛利率, 净利率, 负债/股东权益, 流动比率, 股息率...).
"""

RATIO_FIELD_I18N: dict[str, dict[str, str]] = {
    # Profitability
    'roe': {'vi': 'ROE', 'en': 'ROE', 'cn': 'ROE', 'tw': 'ROE'},
    'roa': {'vi': 'ROA', 'en': 'ROA', 'cn': 'ROA', 'tw': 'ROA'},
    'roic': {'vi': 'ROIC', 'en': 'ROIC', 'cn': 'ROIC', 'tw': 'ROIC'},
    'eps': {'vi': 'EPS', 'en': 'EPS', 'cn': 'EPS', 'tw': 'EPS'},
    'gross_margin': {'vi': 'Biên lợi nhuận gộp', 'en': 'Gross Margin', 'cn': '毛利率', 'tw': '毛利率'},
    'ebit_margin': {'vi': 'Biên EBIT', 'en': 'EBIT Margin', 'cn': 'EBIT利润率', 'tw': 'EBIT利潤率'},
    'net_margin': {'vi': 'Biên lợi nhuận ròng', 'en': 'Net Margin', 'cn': '净利率', 'tw': '淨利率'},
    'ebit': {'vi': 'EBIT', 'en': 'EBIT', 'cn': 'EBIT', 'tw': 'EBIT'},
    'nim': {'vi': 'NIM', 'en': 'NIM', 'cn': '净息差 (NIM)', 'tw': '淨利差 (NIM)'},
    'net_fee_margin': {'vi': 'Biên phí thuần', 'en': 'Net Fee Margin', 'cn': '净手续费率', 'tw': '淨手續費率'},

    # Growth
    'profit_growth': {'vi': 'Tăng trưởng lợi nhuận', 'en': 'Profit Growth', 'cn': '利润增长率', 'tw': '利潤增長率'},
    'revenue_growth': {'vi': 'Tăng trưởng doanh thu', 'en': 'Revenue Growth', 'cn': '营收增长率', 'tw': '營收增長率'},
    'credit_growth': {'vi': 'Tăng trưởng tín dụng', 'en': 'Credit Growth', 'cn': '信贷增长率', 'tw': '信貸增長率'},
    'deposit_growth': {'vi': 'Tăng trưởng tiền gửi', 'en': 'Deposit Growth', 'cn': '存款增长率', 'tw': '存款增長率'},
    'nii_growth': {'vi': 'Tăng trưởng thu nhập lãi thuần', 'en': 'Net Interest Income Growth', 'cn': '净利息收入增长率', 'tw': '淨利息收入增長率'},

    # Leverage / financial safety
    'debt_equity': {'vi': 'Nợ trên vốn chủ sở hữu', 'en': 'Debt/Equity', 'cn': '负债/股东权益', 'tw': '負債/股東權益'},
    'borrowing_equity': {'vi': 'Vay nợ trên vốn chủ sở hữu', 'en': 'Borrowings/Equity', 'cn': '借款/股东权益', 'tw': '借款/股東權益'},
    'financial_leverage': {'vi': 'Đòn bẩy tài chính', 'en': 'Financial Leverage', 'cn': '财务杠杆', 'tw': '財務槓桿'},
    'interest_coverage': {'vi': 'Khả năng thanh toán lãi vay', 'en': 'Interest Coverage', 'cn': '利息保障倍数', 'tw': '利息保障倍數'},
    'current_ratio': {'vi': 'Hệ số thanh toán hiện hành', 'en': 'Current Ratio', 'cn': '流动比率', 'tw': '流動比率'},
    'cash_ratio': {'vi': 'Hệ số thanh toán tiền mặt', 'en': 'Cash Ratio', 'cn': '现金比率', 'tw': '現金比率'},
    'quick_ratio': {'vi': 'Hệ số thanh toán nhanh', 'en': 'Quick Ratio', 'cn': '速动比率', 'tw': '速動比率'},
    'car': {'vi': 'Hệ số an toàn vốn (CAR)', 'en': 'Capital Adequacy Ratio (CAR)', 'cn': '资本充足率 (CAR)', 'tw': '資本適足率 (CAR)'},
    'npl_ratio': {'vi': 'Tỷ lệ nợ xấu', 'en': 'NPL Ratio', 'cn': '不良贷款率', 'tw': '不良貸款率'},
    'coverage_ratio': {'vi': 'Tỷ lệ bao phủ nợ xấu', 'en': 'NPL Coverage Ratio', 'cn': '拨备覆盖率', 'tw': '撥備覆蓋率'},
    'loan_deposit': {'vi': 'Dư nợ trên tiền gửi (LDR)', 'en': 'Loan-to-Deposit Ratio', 'cn': '存贷比 (LDR)', 'tw': '存放比 (LDR)'},
    'provision_loan_ratio': {'vi': 'Dự phòng trên dư nợ', 'en': 'Provision/Loans', 'cn': '拨备/贷款', 'tw': '撥備/貸款'},
    'provision_expense_ratio': {'vi': 'Chi phí dự phòng trên thu nhập', 'en': 'Provision Expense/Income', 'cn': '拨备费用/收入', 'tw': '撥備費用/收入'},

    # Efficiency
    'cost_to_income': {'vi': 'Chi phí trên thu nhập (CIR)', 'en': 'Cost-to-Income Ratio', 'cn': '成本收入比 (CIR)', 'tw': '成本收入比 (CIR)'},
    'asset_turnover': {'vi': 'Vòng quay tài sản', 'en': 'Asset Turnover', 'cn': '总资产周转率', 'tw': '總資產週轉率'},
    'fa_turnover': {'vi': 'Vòng quay tài sản cố định', 'en': 'Fixed Asset Turnover', 'cn': '固定资产周转率', 'tw': '固定資產週轉率'},
    'receivables_days': {'vi': 'Số ngày phải thu', 'en': 'Days Sales Outstanding', 'cn': '应收账款周转天数', 'tw': '應收帳款週轉天數'},
    'inventory_days': {'vi': 'Số ngày tồn kho', 'en': 'Days Inventory Outstanding', 'cn': '存货周转天数', 'tw': '存貨週轉天數'},
    'payables_days': {'vi': 'Số ngày phải trả', 'en': 'Days Payables Outstanding', 'cn': '应付账款周转天数', 'tw': '應付帳款週轉天數'},
    'cash_cycle': {'vi': 'Chu kỳ chuyển đổi tiền mặt', 'en': 'Cash Conversion Cycle', 'cn': '现金循环周期', 'tw': '現金循環週期'},
    'yield_earn_asset': {'vi': 'Lợi suất tài sản sinh lãi', 'en': 'Yield on Earning Assets', 'cn': '生息资产收益率', 'tw': '生息資產收益率'},
    'cost_of_fund': {'vi': 'Chi phí vốn', 'en': 'Cost of Funds', 'cn': '资金成本', 'tw': '資金成本'},
    'non_interest_ratio': {'vi': 'Tỷ lệ thu nhập ngoài lãi', 'en': 'Non-Interest Income Ratio', 'cn': '非利息收入占比', 'tw': '非利息收入佔比'},
    'casa': {'vi': 'CASA', 'en': 'CASA', 'cn': 'CASA (活期存款占比)', 'tw': 'CASA (活期存款佔比)'},

    # Valuation
    'pe': {'vi': 'P/E', 'en': 'P/E', 'cn': '市盈率 (P/E)', 'tw': '本益比 (P/E)'},
    'pb': {'vi': 'P/B', 'en': 'P/B', 'cn': '市净率 (P/B)', 'tw': '股價淨值比 (P/B)'},
    'ps': {'vi': 'P/S', 'en': 'P/S', 'cn': '市销率 (P/S)', 'tw': '股價營收比 (P/S)'},
    'ev_ebitda': {'vi': 'EV/EBITDA', 'en': 'EV/EBITDA', 'cn': 'EV/EBITDA', 'tw': 'EV/EBITDA'},
    'peg': {'vi': 'PEG', 'en': 'PEG', 'cn': 'PEG', 'tw': 'PEG'},

    # Size
    'revenue': {'vi': 'Doanh thu', 'en': 'Revenue', 'cn': '营业收入', 'tw': '營業收入'},
    'net_income': {'vi': 'Lợi nhuận sau thuế', 'en': 'Net Income', 'cn': '净利润', 'tw': '淨利潤'},
    'market_cap': {'vi': 'Vốn hóa thị trường', 'en': 'Market Cap', 'cn': '市值', 'tw': '市值'},
    'shares_out': {'vi': 'Số cổ phiếu lưu hành', 'en': 'Shares Outstanding', 'cn': '流通股数', 'tw': '流通股數'},
    'total_assets': {'vi': 'Tổng tài sản', 'en': 'Total Assets', 'cn': '总资产', 'tw': '總資產'},
    'total_liab': {'vi': 'Tổng nợ phải trả', 'en': 'Total Liabilities', 'cn': '总负债', 'tw': '總負債'},
    'equity': {'vi': 'Vốn chủ sở hữu', 'en': 'Equity', 'cn': '股东权益', 'tw': '股東權益'},
    'total_loans': {'vi': 'Tổng dư nợ cho vay', 'en': 'Total Loans', 'cn': '贷款总额', 'tw': '貸款總額'},
    'total_deposits': {'vi': 'Tổng tiền gửi', 'en': 'Total Deposits', 'cn': '存款总额', 'tw': '存款總額'},

    # Derived ratio metrics (computed from stock_ratios columns)
    'equity_to_assets': {'vi': 'Vốn chủ sở hữu trên tổng tài sản', 'en': 'Equity/Assets', 'cn': '股东权益/总资产', 'tw': '股東權益/總資產'},
    'equity_turnover': {'vi': 'Vòng quay vốn chủ sở hữu', 'en': 'Equity Turnover', 'cn': '股东权益周转率', 'tw': '股東權益週轉率'},
    'equity_to_deposits': {'vi': 'Vốn chủ sở hữu trên tổng vốn huy động', 'en': 'Equity/Deposits', 'cn': '股东权益/存款总额', 'tw': '股東權益/存款總額'},

    # Statement-derived cash-flow metrics (from stock_statements cfa18)
    'cfo_to_assets': {'vi': 'Dòng tiền HĐKD trên tổng tài sản', 'en': 'Operating Cash Flow/Assets', 'cn': '经营现金流/总资产', 'tw': '營運現金流/總資產'},
    'cfo_to_debt': {'vi': 'Khả năng trả nợ từ dòng tiền HĐKD', 'en': 'Operating Cash Flow/Debt', 'cn': '经营现金流/总负债', 'tw': '營運現金流/總負債'},
    'cfo_to_revenue': {'vi': 'Dòng tiền HĐKD trên doanh thu', 'en': 'Operating Cash Flow/Revenue', 'cn': '经营现金流/营收', 'tw': '營運現金流/營收'},

    # Event-sourced metric (from cash_dividend_yield)
    'dividend_yield': {'vi': 'Tỷ suất cổ tức', 'en': 'Dividend Yield', 'cn': '股息率', 'tw': '股息率'},
}


def get_metric_i18n(field_code: str) -> dict[str, str]:
    """Return the i18n label dict for a ratio field code, or empty dict."""
    return RATIO_FIELD_I18N.get(field_code, {})
