-- ============================================================
-- DERIVED METRICS ENGINE
-- Tính chỉ số tài chính (CSTC) từ báo cáo tài chính gốc
-- Nguồn: CDKT (Bảng CĐKT), KQKD (Kết quả KD), LCTT (Lưu chuyển tiền tệ)
-- 
-- Mục đích: Backfill 490+ mã thiếu CSTC
--
-- ★ MULTI-FORMAT ARCHITECTURE:
--   v_derived_general    → DN thường (TT 200/2014)
--   v_derived_bank       → Ngân hàng (VAS 22)
--   v_derived_insurance  → Bảo hiểm (TT 232/2012)
--   v_derived_securities → Chứng khoán
-- ============================================================

-- ============================================================
-- 1. HELPER: Lấy giá trị 1 norm từ 1 report
-- ============================================================
CREATE OR REPLACE FUNCTION get_norm_value(
    p_company_id    BIGINT,
    p_report_type   VARCHAR(10),   -- 'CDKT','KQKD','LCTT'
    p_year          INTEGER,
    p_period        VARCHAR(10),   -- 'YEAR','Q1'...'Q4'
    p_norm_name     VARCHAR(255)   -- Tên chỉ tiêu trong report_norm_definition
) RETURNS NUMERIC AS $$
    SELECT frv.value::NUMERIC
    FROM financial_report_value frv
    JOIN financial_report fr ON frv.report_id = fr.id
    JOIN report_norm_definition rnd ON frv.norm_id = rnd.id
    WHERE fr.company_id = p_company_id
      AND fr.report_type = p_report_type
      AND fr.year = p_year
      AND fr.period = p_period
      AND rnd.name = p_norm_name
    LIMIT 1;
$$ LANGUAGE sql STABLE;

-- ============================================================
-- 2A. DERIVED METRICS — DN THƯỜNG (TT 200/2014)
-- Covers: Công nghiệp, Tiêu dùng, BĐS, Công nghệ, Vật liệu...
-- ============================================================
CREATE OR REPLACE VIEW v_derived_general AS
WITH base AS (
    -- Lấy danh sách company + period cần tính
    SELECT DISTINCT 
        c.id AS company_id,
        c.ticker,
        c.icb_level2_id AS industry_id,
        fr.year,
        fr.period
    FROM financial_report fr
    JOIN companies c ON fr.company_id = c.id
    WHERE fr.report_type IN ('CDKT', 'KQKD', 'LCTT')
),
raw_values AS (
    SELECT 
        b.company_id, b.ticker, b.industry_id, b.year, b.period,

        -- ===== CDKT (Bảng cân đối kế toán) =====
        get_norm_value(b.company_id, 'CDKT', b.year, b.period, 'Tổng cộng tài sản') AS tong_tai_san,
        get_norm_value(b.company_id, 'CDKT', b.year, b.period, 'TÀI SẢN NGẮN HẠN') AS tai_san_ngan_han,
        get_norm_value(b.company_id, 'CDKT', b.year, b.period, 'Hàng tồn kho') AS hang_ton_kho,
        get_norm_value(b.company_id, 'CDKT', b.year, b.period, 'VỐN CHỦ SỞ HỮU') AS von_chu_so_huu,
        get_norm_value(b.company_id, 'CDKT', b.year, b.period, 'NỢ PHẢI TRẢ') AS no_phai_tra,
        get_norm_value(b.company_id, 'CDKT', b.year, b.period, 'Nợ ngắn hạn') AS no_ngan_han,
        get_norm_value(b.company_id, 'CDKT', b.year, b.period, 'Nợ dài hạn') AS no_dai_han,
        get_norm_value(b.company_id, 'CDKT', b.year, b.period, 'Các khoản phải thu ngắn hạn') AS phai_thu_ngan_han,
        get_norm_value(b.company_id, 'CDKT', b.year, b.period, 'Tài sản cố định') AS tai_san_co_dinh,
        get_norm_value(b.company_id, 'CDKT', b.year, b.period, 'Tiền và các khoản tương đương tiền') AS tien_mat,

        -- ===== Kỳ trước (cho tính bình quân & tăng trưởng) =====
        get_norm_value(b.company_id, 'CDKT', b.year - 1, b.period, 'Tổng cộng tài sản') AS tong_tai_san_prev,
        get_norm_value(b.company_id, 'CDKT', b.year - 1, b.period, 'VỐN CHỦ SỞ HỮU') AS vcsh_prev,
        get_norm_value(b.company_id, 'CDKT', b.year - 1, b.period, 'Hàng tồn kho') AS htk_prev,
        get_norm_value(b.company_id, 'CDKT', b.year - 1, b.period, 'Các khoản phải thu ngắn hạn') AS phai_thu_prev,

        -- ===== KQKD (Kết quả kinh doanh) =====
        get_norm_value(b.company_id, 'KQKD', b.year, b.period, 'Doanh thu thuần') AS doanh_thu_thuan,
        get_norm_value(b.company_id, 'KQKD', b.year, b.period, 'Giá vốn hàng bán') AS gia_von_hang_ban,
        get_norm_value(b.company_id, 'KQKD', b.year, b.period, 'Lợi nhuận gộp') AS loi_nhuan_gop,
        get_norm_value(b.company_id, 'KQKD', b.year, b.period, 'Chi phí bán hàng') AS chi_phi_ban_hang,
        get_norm_value(b.company_id, 'KQKD', b.year, b.period, 'Chi phí quản lý doanh nghiệp') AS chi_phi_qldn,
        get_norm_value(b.company_id, 'KQKD', b.year, b.period, 'Chi phí lãi vay') AS chi_phi_lai_vay,
        get_norm_value(b.company_id, 'KQKD', b.year, b.period, 'Lợi nhuận thuần từ hoạt động kinh doanh') AS lntt_hdkd,
        get_norm_value(b.company_id, 'KQKD', b.year, b.period, 'Tổng lợi nhuận kế toán trước thuế') AS ln_truoc_thue,
        get_norm_value(b.company_id, 'KQKD', b.year, b.period, 'Lợi nhuận sau thuế thu nhập doanh nghiệp') AS ln_sau_thue,
        get_norm_value(b.company_id, 'KQKD', b.year, b.period, 'Lợi nhuận sau thuế của cổ đông công ty mẹ') AS ln_co_dong_me,
        -- Kỳ trước
        get_norm_value(b.company_id, 'KQKD', b.year - 1, b.period, 'Doanh thu thuần') AS doanh_thu_prev,
        get_norm_value(b.company_id, 'KQKD', b.year - 1, b.period, 'Lợi nhuận sau thuế của cổ đông công ty mẹ') AS ln_co_dong_me_prev,
        get_norm_value(b.company_id, 'KQKD', b.year - 1, b.period, 'Lợi nhuận gộp') AS ln_gop_prev,

        -- ===== LCTT (Lưu chuyển tiền tệ) =====
        get_norm_value(b.company_id, 'LCTT', b.year, b.period, 'Lưu chuyển tiền thuần từ hoạt động kinh doanh') AS ocf,
        get_norm_value(b.company_id, 'LCTT', b.year, b.period, 'Khấu hao tài sản cố định') AS khau_hao

    FROM base b
)
SELECT 
    rv.company_id, rv.ticker, rv.industry_id, rv.year, rv.period,

    -- ============ PROFITABILITY ============

    -- ROE = LN sau thuế / VCSH bình quân
    CASE WHEN NULLIF((rv.von_chu_so_huu + COALESCE(rv.vcsh_prev, rv.von_chu_so_huu)) / 2.0, 0) IS NOT NULL
         THEN ROUND(rv.ln_sau_thue / ((rv.von_chu_so_huu + COALESCE(rv.vcsh_prev, rv.von_chu_so_huu)) / 2.0) * 100, 4)
    END AS roe,

    -- ROA = LN sau thuế / Tổng TS bình quân
    CASE WHEN NULLIF((rv.tong_tai_san + COALESCE(rv.tong_tai_san_prev, rv.tong_tai_san)) / 2.0, 0) IS NOT NULL
         THEN ROUND(rv.ln_sau_thue / ((rv.tong_tai_san + COALESCE(rv.tong_tai_san_prev, rv.tong_tai_san)) / 2.0) * 100, 4)
    END AS roa,

    -- Tỷ suất LN gộp biên = LN gộp / Doanh thu thuần
    CASE WHEN NULLIF(rv.doanh_thu_thuan, 0) IS NOT NULL
         THEN ROUND(rv.loi_nhuan_gop / rv.doanh_thu_thuan * 100, 4)
    END AS gross_profit_margin,

    -- Tỷ suất LN thuần = LN sau thuế / Doanh thu thuần
    CASE WHEN NULLIF(rv.doanh_thu_thuan, 0) IS NOT NULL
         THEN ROUND(rv.ln_sau_thue / rv.doanh_thu_thuan * 100, 4)
    END AS net_profit_margin,

    -- EBIT = LN trước thuế + Chi phí lãi vay
    rv.ln_truoc_thue + COALESCE(rv.chi_phi_lai_vay, 0) AS ebit,

    -- EBITDA = EBIT + Khấu hao
    rv.ln_truoc_thue + COALESCE(rv.chi_phi_lai_vay, 0) + COALESCE(rv.khau_hao, 0) AS ebitda,

    -- Tỷ lệ lãi EBIT = EBIT / Doanh thu thuần
    CASE WHEN NULLIF(rv.doanh_thu_thuan, 0) IS NOT NULL AND rv.ln_truoc_thue IS NOT NULL
         THEN ROUND((rv.ln_truoc_thue + COALESCE(rv.chi_phi_lai_vay, 0)) / rv.doanh_thu_thuan * 100, 4)
    END AS ebit_margin,

    -- Tỷ lệ lãi EBITDA
    CASE WHEN NULLIF(rv.doanh_thu_thuan, 0) IS NOT NULL AND rv.ln_truoc_thue IS NOT NULL
         THEN ROUND((rv.ln_truoc_thue + COALESCE(rv.chi_phi_lai_vay, 0) + COALESCE(rv.khau_hao, 0)) / rv.doanh_thu_thuan * 100, 4)
    END AS ebitda_margin,

    -- ============ LEVERAGE ============

    -- D/E = Nợ phải trả / VCSH
    CASE WHEN NULLIF(rv.von_chu_so_huu, 0) IS NOT NULL
         THEN ROUND(rv.no_phai_tra / rv.von_chu_so_huu, 4)
    END AS debt_to_equity,

    -- D/A = Nợ phải trả / Tổng TS
    CASE WHEN NULLIF(rv.tong_tai_san, 0) IS NOT NULL
         THEN ROUND(rv.no_phai_tra / rv.tong_tai_san, 4)
    END AS debt_to_assets,

    -- Equity/Assets = VCSH / Tổng TS
    CASE WHEN NULLIF(rv.tong_tai_san, 0) IS NOT NULL
         THEN ROUND(rv.von_chu_so_huu / rv.tong_tai_san, 4)
    END AS equity_to_assets,

    -- Current Ratio = TSNH / Nợ ngắn hạn
    CASE WHEN NULLIF(rv.no_ngan_han, 0) IS NOT NULL
         THEN ROUND(rv.tai_san_ngan_han / rv.no_ngan_han, 4)
    END AS current_ratio,

    -- Quick Ratio = (TSNH - HTK) / Nợ ngắn hạn
    CASE WHEN NULLIF(rv.no_ngan_han, 0) IS NOT NULL
         THEN ROUND((rv.tai_san_ngan_han - COALESCE(rv.hang_ton_kho, 0)) / rv.no_ngan_han, 4)
    END AS quick_ratio,

    -- Khả năng thanh toán lãi vay = EBIT / Chi phí lãi vay
    CASE WHEN NULLIF(rv.chi_phi_lai_vay, 0) IS NOT NULL AND rv.ln_truoc_thue IS NOT NULL
         THEN ROUND((rv.ln_truoc_thue + rv.chi_phi_lai_vay) / rv.chi_phi_lai_vay, 4)
    END AS interest_coverage,

    -- ============ EFFICIENCY ============

    -- Vòng quay tổng TS = Doanh thu / Tổng TS bình quân
    CASE WHEN NULLIF((rv.tong_tai_san + COALESCE(rv.tong_tai_san_prev, rv.tong_tai_san)) / 2.0, 0) IS NOT NULL
         THEN ROUND(rv.doanh_thu_thuan / ((rv.tong_tai_san + COALESCE(rv.tong_tai_san_prev, rv.tong_tai_san)) / 2.0), 4)
    END AS asset_turnover,

    -- Vòng quay HTK = COGS / HTK bình quân
    CASE WHEN NULLIF((rv.hang_ton_kho + COALESCE(rv.htk_prev, rv.hang_ton_kho)) / 2.0, 0) IS NOT NULL
              AND rv.gia_von_hang_ban IS NOT NULL
         THEN ROUND(rv.gia_von_hang_ban / ((rv.hang_ton_kho + COALESCE(rv.htk_prev, rv.hang_ton_kho)) / 2.0), 4)
    END AS inventory_turnover,

    -- Thời gian tồn kho BQ = 365 / Vòng quay HTK
    CASE WHEN NULLIF((rv.hang_ton_kho + COALESCE(rv.htk_prev, rv.hang_ton_kho)) / 2.0, 0) IS NOT NULL
              AND NULLIF(rv.gia_von_hang_ban, 0) IS NOT NULL
         THEN ROUND(365.0 / (rv.gia_von_hang_ban / ((rv.hang_ton_kho + COALESCE(rv.htk_prev, rv.hang_ton_kho)) / 2.0)), 2)
    END AS days_inventory,

    -- Vòng quay phải thu KH = Doanh thu / Phải thu BQ
    CASE WHEN NULLIF((rv.phai_thu_ngan_han + COALESCE(rv.phai_thu_prev, rv.phai_thu_ngan_han)) / 2.0, 0) IS NOT NULL
         THEN ROUND(rv.doanh_thu_thuan / ((rv.phai_thu_ngan_han + COALESCE(rv.phai_thu_prev, rv.phai_thu_ngan_han)) / 2.0), 4)
    END AS receivable_turnover,

    -- Thời gian thu tiền BQ = 365 / Vòng quay phải thu
    CASE WHEN NULLIF((rv.phai_thu_ngan_han + COALESCE(rv.phai_thu_prev, rv.phai_thu_ngan_han)) / 2.0, 0) IS NOT NULL
              AND NULLIF(rv.doanh_thu_thuan, 0) IS NOT NULL
         THEN ROUND(365.0 / (rv.doanh_thu_thuan / ((rv.phai_thu_ngan_han + COALESCE(rv.phai_thu_prev, rv.phai_thu_ngan_han)) / 2.0)), 2)
    END AS days_receivable,

    -- OCF / Tổng TS
    CASE WHEN NULLIF(rv.tong_tai_san, 0) IS NOT NULL AND rv.ocf IS NOT NULL
         THEN ROUND(rv.ocf / rv.tong_tai_san * 100, 4)
    END AS ocf_to_assets,

    -- Vòng quay TSCĐ = Doanh thu / TSCĐ
    CASE WHEN NULLIF(rv.tai_san_co_dinh, 0) IS NOT NULL
         THEN ROUND(rv.doanh_thu_thuan / rv.tai_san_co_dinh, 4)
    END AS fixed_asset_turnover,

    -- ============ COST STRUCTURE ============

    -- COGS/Revenue
    CASE WHEN NULLIF(rv.doanh_thu_thuan, 0) IS NOT NULL AND rv.gia_von_hang_ban IS NOT NULL
         THEN ROUND(rv.gia_von_hang_ban / rv.doanh_thu_thuan * 100, 4)
    END AS cogs_to_revenue,

    -- SGA/Revenue
    CASE WHEN NULLIF(rv.doanh_thu_thuan, 0) IS NOT NULL
         THEN ROUND((COALESCE(rv.chi_phi_ban_hang, 0) + COALESCE(rv.chi_phi_qldn, 0)) / rv.doanh_thu_thuan * 100, 4)
    END AS sga_to_revenue,

    -- Chi phí lãi vay / Doanh thu
    CASE WHEN NULLIF(rv.doanh_thu_thuan, 0) IS NOT NULL AND rv.chi_phi_lai_vay IS NOT NULL
         THEN ROUND(rv.chi_phi_lai_vay / rv.doanh_thu_thuan * 100, 4)
    END AS interest_to_revenue,

    -- ============ GROWTH ============

    -- Tăng trưởng doanh thu thuần
    CASE WHEN NULLIF(rv.doanh_thu_prev, 0) IS NOT NULL
         THEN ROUND((rv.doanh_thu_thuan - rv.doanh_thu_prev) / ABS(rv.doanh_thu_prev) * 100, 4)
    END AS revenue_growth,

    -- Tăng trưởng LN sau thuế CĐ mẹ
    CASE WHEN NULLIF(rv.ln_co_dong_me_prev, 0) IS NOT NULL
         THEN ROUND((rv.ln_co_dong_me - rv.ln_co_dong_me_prev) / ABS(rv.ln_co_dong_me_prev) * 100, 4)
    END AS net_income_growth,

    -- Tăng trưởng LN gộp
    CASE WHEN NULLIF(rv.ln_gop_prev, 0) IS NOT NULL
         THEN ROUND((rv.loi_nhuan_gop - rv.ln_gop_prev) / ABS(rv.ln_gop_prev) * 100, 4)
    END AS gross_profit_growth,

    -- Tăng trưởng tổng TS
    CASE WHEN NULLIF(rv.tong_tai_san_prev, 0) IS NOT NULL
         THEN ROUND((rv.tong_tai_san - rv.tong_tai_san_prev) / ABS(rv.tong_tai_san_prev) * 100, 4)
    END AS asset_growth,

    -- Tăng trưởng VCSH
    CASE WHEN NULLIF(rv.vcsh_prev, 0) IS NOT NULL
         THEN ROUND((rv.von_chu_so_huu - rv.vcsh_prev) / ABS(rv.vcsh_prev) * 100, 4)
    END AS equity_growth,

    -- ============ BALANCE SHEET STRUCTURE ============

    -- TSNH/Tổng TS
    CASE WHEN NULLIF(rv.tong_tai_san, 0) IS NOT NULL
         THEN ROUND(rv.tai_san_ngan_han / rv.tong_tai_san * 100, 4)
    END AS current_assets_ratio,

    -- HTK/TSNH
    CASE WHEN NULLIF(rv.tai_san_ngan_han, 0) IS NOT NULL AND rv.hang_ton_kho IS NOT NULL
         THEN ROUND(rv.hang_ton_kho / rv.tai_san_ngan_han * 100, 4)
    END AS inventory_to_current,

    -- Tiền/TSNH
    CASE WHEN NULLIF(rv.tai_san_ngan_han, 0) IS NOT NULL AND rv.tien_mat IS NOT NULL
         THEN ROUND(rv.tien_mat / rv.tai_san_ngan_han * 100, 4)
    END AS cash_to_current,

    -- OCF / Doanh thu thuần
    CASE WHEN NULLIF(rv.doanh_thu_thuan, 0) IS NOT NULL AND rv.ocf IS NOT NULL
         THEN ROUND(rv.ocf / rv.doanh_thu_thuan * 100, 4)
    END AS ocf_to_revenue

FROM raw_values rv
WHERE rv.doanh_thu_thuan IS NOT NULL OR rv.tong_tai_san IS NOT NULL;
-- Chỉ tính khi có ít nhất 1 báo cáo gốc

-- ============================================================
-- 3. NORM NAME MAPPING — Map derived metrics → CSTC norm names
-- ============================================================
CREATE TABLE IF NOT EXISTS derived_metric_mapping (
    derived_column  VARCHAR(50) PRIMARY KEY,      -- column name trong v_derived_general
    cstc_norm_name  VARCHAR(255) NOT NULL,         -- tên chuẩn trong report_norm_definition
    source_reports  VARCHAR(20) NOT NULL            -- 'CDKT','KQKD+CDKT', etc.
);

INSERT INTO derived_metric_mapping VALUES
    ('roe',                 'ROE bình quân 4 quý gần nhất',                             'KQKD+CDKT'),
    ('roa',                 'ROA bình quân 4 quý gần nhất',                             'KQKD+CDKT'),
    ('gross_profit_margin', 'Tỷ suất lợi nhuận gộp biên',                              'KQKD'),
    ('net_profit_margin',   'Tỷ suất sinh lợi trên doanh thu thuần',                    'KQKD'),
    ('ebit_margin',         'Tỷ lệ lãi EBIT',                                          'KQKD'),
    ('ebitda_margin',       'Tỷ lệ lãi EBITDA',                                        'KQKD+LCTT'),
    ('debt_to_equity',      'Tỷ số Nợ trên Vốn chủ sở hữu',                            'CDKT'),
    ('debt_to_assets',      'Tỷ số Nợ trên Tổng tài sản',                               'CDKT'),
    ('equity_to_assets',    'Tỷ số Vốn chủ sở hữu trên Tổng tài sản',                  'CDKT'),
    ('current_ratio',       'Tỷ số thanh toán hiện hành (ngắn hạn)',                     'CDKT'),
    ('quick_ratio',         'Tỷ số thanh toán nhanh',                                    'CDKT'),
    ('interest_coverage',   'Khả năng thanh toán lãi vay',                               'KQKD'),
    ('asset_turnover',      'Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)', 'KQKD+CDKT'),
    ('inventory_turnover',  'Vòng quay hàng tồn kho',                                   'KQKD+CDKT'),
    ('days_inventory',      'Thời gian tồn kho bình quân',                              'Derived'),
    ('receivable_turnover', 'Vòng quay phải thu khách hàng',                             'KQKD+CDKT'),
    ('days_receivable',     'Thời gian thu tiền khách hàng bình quân',                   'Derived'),
    ('ocf_to_assets',       'Dòng tiền từ HĐKD trên Tổng tài sản',                      'LCTT+CDKT'),
    ('fixed_asset_turnover','Vòng quay tài sản cố định (Hiệu suất sử dụng tài sản cố định)', 'KQKD+CDKT'),
    ('cogs_to_revenue',     'Giá vốn hàng bán/Doanh thu thuần',                         'KQKD'),
    ('sga_to_revenue',      'Chi phí bán hàng/Doanh thu thuần',                          'KQKD'),
    ('interest_to_revenue', 'Chi phí lãi vay/Doanh thu thuần',                           'KQKD'),
    ('revenue_growth',      'Tăng trưởng  doanh thu thuần',                              'KQKD'),
    ('net_income_growth',   'Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ',         'KQKD'),
    ('gross_profit_growth', 'Tăng trưởng  lợi nhuận gộp',                               'KQKD'),
    ('asset_growth',        'Tăng trưởng tổng tài sản',                                 'CDKT'),
    ('equity_growth',       'Tăng trưởng vốn chủ sở hữu',                               'CDKT'),
    ('inventory_to_current','Hàng tồn kho/Tài sản ngắn hạn',                            'CDKT'),
    ('cash_to_current',     'Tiền/Tài sản ngắn hạn',                                    'CDKT'),
    ('ocf_to_revenue',      'Tỷ số dòng tiền HĐKD trên doanh thu thuần',                'LCTT+KQKD')
ON CONFLICT (derived_column) DO NOTHING;

-- ============================================================
-- 4. BACKFILL: Insert derived CSTC vào financial_report_value
-- Chỉ insert khi CSTC gốc KHÔNG tồn tại
-- ============================================================
CREATE OR REPLACE PROCEDURE backfill_missing_cstc(
    p_year      INTEGER DEFAULT NULL,   -- NULL = all years
    p_period    VARCHAR DEFAULT NULL     -- NULL = all periods
)
LANGUAGE plpgsql AS $$
DECLARE
    v_count     INTEGER := 0;
    v_skipped   INTEGER := 0;
    rec         RECORD;
    v_report_id BIGINT;
    v_norm_id   BIGINT;
    v_value     NUMERIC;
    v_col       VARCHAR;
BEGIN
    RAISE NOTICE 'Starting CSTC backfill...';

    -- Loop qua từng company/period trong derived view
    FOR rec IN 
        SELECT d.company_id, d.year, d.period,
               d.roe, d.roa, d.gross_profit_margin, d.net_profit_margin,
               d.ebit_margin, d.ebitda_margin,
               d.debt_to_equity, d.debt_to_assets, d.equity_to_assets,
               d.current_ratio, d.quick_ratio, d.interest_coverage,
               d.asset_turnover, d.inventory_turnover, d.days_inventory,
               d.receivable_turnover, d.days_receivable,
               d.ocf_to_assets, d.fixed_asset_turnover,
               d.cogs_to_revenue, d.sga_to_revenue, d.interest_to_revenue,
               d.revenue_growth, d.net_income_growth, d.gross_profit_growth,
               d.asset_growth, d.equity_growth,
               d.inventory_to_current, d.cash_to_current, d.ocf_to_revenue
        FROM v_derived_general d
        WHERE (p_year IS NULL OR d.year = p_year)
          AND (p_period IS NULL OR d.period = p_period)
          -- Chỉ chạy cho DN thường (loại NH/BH/CK)
          AND NOT EXISTS (
              SELECT 1 FROM companies c2 
              JOIN industry_profile_mapping ipm ON c2.icb_level2_id = ipm.icb_level2_id
              WHERE c2.id = d.company_id 
                AND ipm.profile_name IN ('ngan_hang','bao_hiem','dich_vu_tai_chinh')
          )
    LOOP
        -- Tìm hoặc tạo CSTC report header
        SELECT id INTO v_report_id
        FROM financial_report
        WHERE company_id = rec.company_id
          AND report_type = 'CSTC'
          AND year = rec.year
          AND period = rec.period
        LIMIT 1;
        
        IF v_report_id IS NULL THEN
            INSERT INTO financial_report (company_id, report_type, year, period, business_type, unit, source, crawled_at, updated_at)
            VALUES (
                rec.company_id, 
                'CSTC', 
                rec.year, 
                rec.period,
                COALESCE((SELECT business_type FROM financial_report WHERE company_id = rec.company_id AND business_type IS NOT NULL LIMIT 1), 1),
                COALESCE((SELECT unit FROM financial_report WHERE company_id = rec.company_id AND unit IS NOT NULL LIMIT 1), 1),
                'DERIVED',
                CURRENT_TIMESTAMP,
                CURRENT_TIMESTAMP
            )
            RETURNING id INTO v_report_id;
        END IF;

        -- Loop qua từng derived metric
        FOR v_col, v_value IN 
            SELECT * FROM (VALUES
                ('roe', rec.roe), ('roa', rec.roa),
                ('gross_profit_margin', rec.gross_profit_margin),
                ('net_profit_margin', rec.net_profit_margin),
                ('ebit_margin', rec.ebit_margin), ('ebitda_margin', rec.ebitda_margin),
                ('debt_to_equity', rec.debt_to_equity), ('debt_to_assets', rec.debt_to_assets),
                ('equity_to_assets', rec.equity_to_assets),
                ('current_ratio', rec.current_ratio), ('quick_ratio', rec.quick_ratio),
                ('interest_coverage', rec.interest_coverage),
                ('asset_turnover', rec.asset_turnover),
                ('inventory_turnover', rec.inventory_turnover),
                ('days_inventory', rec.days_inventory),
                ('receivable_turnover', rec.receivable_turnover),
                ('days_receivable', rec.days_receivable),
                ('ocf_to_assets', rec.ocf_to_assets),
                ('fixed_asset_turnover', rec.fixed_asset_turnover),
                ('cogs_to_revenue', rec.cogs_to_revenue),
                ('sga_to_revenue', rec.sga_to_revenue),
                ('interest_to_revenue', rec.interest_to_revenue),
                ('revenue_growth', rec.revenue_growth),
                ('net_income_growth', rec.net_income_growth),
                ('gross_profit_growth', rec.gross_profit_growth),
                ('asset_growth', rec.asset_growth), ('equity_growth', rec.equity_growth),
                ('inventory_to_current', rec.inventory_to_current),
                ('cash_to_current', rec.cash_to_current),
                ('ocf_to_revenue', rec.ocf_to_revenue)
            ) AS t(col_name, col_value)
        LOOP
            CONTINUE WHEN v_value IS NULL;

            -- Tìm norm_id từ mapping
            SELECT rnd.id INTO v_norm_id
            FROM derived_metric_mapping dmm
            JOIN report_norm_definition rnd ON rnd.name = dmm.cstc_norm_name
            WHERE dmm.derived_column = v_col
            LIMIT 1;

            CONTINUE WHEN v_norm_id IS NULL;

            -- CHỈ insert nếu chưa có giá trị gốc (không ghi đè CSTC từ API)
            INSERT INTO financial_report_value (report_id, norm_id, value, is_derived)
            VALUES (v_report_id, v_norm_id, v_value::BIGINT, TRUE)
            ON CONFLICT (report_id, norm_id) DO NOTHING;
            -- DO NOTHING = ưu tiên data gốc từ API

            v_count := v_count + 1;
        END LOOP;
    END LOOP;

    RAISE NOTICE 'Backfill complete: % values processed', v_count;
END;
$$;

-- ============================================================
-- 5. CROSS-VALIDATION: So sánh CSTC gốc vs Derived
-- ============================================================
CREATE OR REPLACE VIEW v_derived_vs_original AS
SELECT 
    c.ticker,
    d.year, d.period,
    dmm.cstc_norm_name AS metric,
    
    -- Original CSTC value (từ API crawl)
    orig.value AS original_value,
    
    -- Derived value (tự tính) — ĐẦY ĐỦ 30 metrics
    CASE dmm.derived_column
        WHEN 'roe' THEN d.roe
        WHEN 'roa' THEN d.roa
        WHEN 'gross_profit_margin' THEN d.gross_profit_margin
        WHEN 'net_profit_margin' THEN d.net_profit_margin
        WHEN 'ebit_margin' THEN d.ebit_margin
        WHEN 'ebitda_margin' THEN d.ebitda_margin
        WHEN 'debt_to_equity' THEN d.debt_to_equity
        WHEN 'debt_to_assets' THEN d.debt_to_assets
        WHEN 'equity_to_assets' THEN d.equity_to_assets
        WHEN 'current_ratio' THEN d.current_ratio
        WHEN 'quick_ratio' THEN d.quick_ratio
        WHEN 'interest_coverage' THEN d.interest_coverage
        WHEN 'asset_turnover' THEN d.asset_turnover
        WHEN 'inventory_turnover' THEN d.inventory_turnover
        WHEN 'days_inventory' THEN d.days_inventory
        WHEN 'receivable_turnover' THEN d.receivable_turnover
        WHEN 'days_receivable' THEN d.days_receivable
        WHEN 'ocf_to_assets' THEN d.ocf_to_assets
        WHEN 'fixed_asset_turnover' THEN d.fixed_asset_turnover
        WHEN 'cogs_to_revenue' THEN d.cogs_to_revenue
        WHEN 'sga_to_revenue' THEN d.sga_to_revenue
        WHEN 'interest_to_revenue' THEN d.interest_to_revenue
        WHEN 'revenue_growth' THEN d.revenue_growth
        WHEN 'net_income_growth' THEN d.net_income_growth
        WHEN 'gross_profit_growth' THEN d.gross_profit_growth
        WHEN 'asset_growth' THEN d.asset_growth
        WHEN 'equity_growth' THEN d.equity_growth
        WHEN 'inventory_to_current' THEN d.inventory_to_current
        WHEN 'cash_to_current' THEN d.cash_to_current
        WHEN 'ocf_to_revenue' THEN d.ocf_to_revenue
    END AS derived_value,
    
    -- Sai lệch %
    CASE WHEN orig.value != 0 THEN
        ROUND(ABS(
            CASE dmm.derived_column
                WHEN 'roe' THEN d.roe
                WHEN 'roa' THEN d.roa
                WHEN 'gross_profit_margin' THEN d.gross_profit_margin
                WHEN 'net_profit_margin' THEN d.net_profit_margin
                WHEN 'ebit_margin' THEN d.ebit_margin
                WHEN 'ebitda_margin' THEN d.ebitda_margin
                WHEN 'debt_to_equity' THEN d.debt_to_equity
                WHEN 'debt_to_assets' THEN d.debt_to_assets
                WHEN 'equity_to_assets' THEN d.equity_to_assets
                WHEN 'current_ratio' THEN d.current_ratio
                WHEN 'quick_ratio' THEN d.quick_ratio
                WHEN 'interest_coverage' THEN d.interest_coverage
                WHEN 'asset_turnover' THEN d.asset_turnover
                WHEN 'inventory_turnover' THEN d.inventory_turnover
                WHEN 'days_inventory' THEN d.days_inventory
                WHEN 'receivable_turnover' THEN d.receivable_turnover
                WHEN 'days_receivable' THEN d.days_receivable
                WHEN 'ocf_to_assets' THEN d.ocf_to_assets
                WHEN 'fixed_asset_turnover' THEN d.fixed_asset_turnover
                WHEN 'cogs_to_revenue' THEN d.cogs_to_revenue
                WHEN 'sga_to_revenue' THEN d.sga_to_revenue
                WHEN 'interest_to_revenue' THEN d.interest_to_revenue
                WHEN 'revenue_growth' THEN d.revenue_growth
                WHEN 'net_income_growth' THEN d.net_income_growth
                WHEN 'gross_profit_growth' THEN d.gross_profit_growth
                WHEN 'asset_growth' THEN d.asset_growth
                WHEN 'equity_growth' THEN d.equity_growth
                WHEN 'inventory_to_current' THEN d.inventory_to_current
                WHEN 'cash_to_current' THEN d.cash_to_current
                WHEN 'ocf_to_revenue' THEN d.ocf_to_revenue
            END - orig.value
        ) / ABS(orig.value) * 100, 2)
    END AS deviation_pct

FROM v_derived_general d
JOIN companies c ON d.company_id = c.id
CROSS JOIN derived_metric_mapping dmm
-- Tìm CSTC report gốc
LEFT JOIN financial_report fr_orig 
    ON fr_orig.company_id = d.company_id 
    AND fr_orig.report_type = 'CSTC' 
    AND fr_orig.year = d.year 
    AND fr_orig.period = d.period
LEFT JOIN report_norm_definition rnd 
    ON rnd.name = dmm.cstc_norm_name
LEFT JOIN financial_report_value orig 
    ON orig.report_id = fr_orig.id 
    AND orig.norm_id = rnd.id
WHERE orig.value IS NOT NULL  -- Chỉ so sánh khi có data gốc
ORDER BY c.ticker, d.year, dmm.cstc_norm_name;
