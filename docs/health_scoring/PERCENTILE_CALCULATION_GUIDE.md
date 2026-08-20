# Hướng dẫn tính Financial Health Score - PostgreSQL

## Kỳ tính toán: Năm 2025 và Năm 2024

---

## 1️⃣ Schema thực tế (từ database của bạn)

```sql
-- Bảng công ty
companies (
    id BIGINT PRIMARY KEY,
    ticker VARCHAR(10),
    name VARCHAR(255),
    exchange VARCHAR(10),
    icb_level1_id BIGINT,  -- Ngành cấp 1
    icb_level2_id BIGINT,  -- Ngành cấp 2
    icb_level3_id BIGINT,
    icb_level4_id BIGINT
);

-- Bảng báo cáo tài chính
financial_report (
    id BIGINT PRIMARY KEY,
    company_id BIGINT REFERENCES companies(id),
    report_type VARCHAR(10),      -- 'CDKT', 'KQKD', 'LCTT'
    business_type INTEGER,
    year INTEGER,
    period VARCHAR(10),           -- 'Q1', 'Q2', 'Q3', 'Q4', 'YEAR'
    term_type INTEGER,
    report_date DATE
);

-- Bảng giá trị chỉ số
financial_report_value (
    id BIGINT PRIMARY KEY,
    report_id BIGINT REFERENCES financial_report(id),
    norm_id BIGINT REFERENCES report_norm_definition(id),
    report_norm_id VARCHAR(20),
    value BIGINT
);

-- Bảng định nghĩa chỉ số
report_norm_definition (
    id BIGINT PRIMARY KEY,
    name VARCHAR(255),            -- 'ROE bình quân 4 quý gần nhất'
    report_norm_id VARCHAR(20),
    business_type INTEGER,
    parent_norm_id VARCHAR(20),
    unit VARCHAR(50)
);
```

---

## 2️⃣ Tính Percentile theo ngành (sử dụng schema thực tế)

```sql
CREATE VIEW financial_percentiles AS
WITH metric_data AS (
    SELECT 
        c.id AS company_id,
        c.ticker,
        c.icb_level2_id AS industry_id,  -- Dùng ngành cấp 2
        fr.year,
        fr.period,
        rnd.name AS metric_name,
        frv.value AS metric_value
    FROM financial_report_value frv
    JOIN financial_report fr ON frv.report_id = fr.id
    JOIN companies c ON fr.company_id = c.id
    JOIN report_norm_definition rnd ON frv.norm_id = rnd.id
    WHERE fr.period = 'YEAR'  -- Báo cáo năm
      AND fr.year IN (2024, 2025)
      AND frv.value IS NOT NULL
)
SELECT 
    md.*,
    PERCENT_RANK() OVER (
        PARTITION BY md.industry_id, md.year, md.metric_name 
        ORDER BY md.metric_value ASC
    ) AS percentile
FROM metric_data md;
```

---

## 3️⃣ Đảo ngược inverse metrics

```sql
-- Bảng inverse metrics (từ config)
CREATE TABLE inverse_metrics (
    metric_name VARCHAR(255) PRIMARY KEY
);

INSERT INTO inverse_metrics VALUES
('Tỷ số Nợ trên Vốn chủ sở hữu'),
('Tỷ số Nợ trên Tổng tài sản'),
('Thời gian thu tiền khách hàng bình quân'),
('Thời gian tồn kho bình quân'),
('Chỉ số giá thị trường trên thu nhập (P/E)'),
('Chỉ số giá thị trường trên giá trị sổ sách (P/B)'),
('Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)');

-- View với adjusted percentile
CREATE VIEW financial_percentiles_adj AS
SELECT 
    fp.*,
    CASE 
        WHEN fp.metric_name IN (SELECT metric_name FROM inverse_metrics)
        THEN 1 - fp.percentile
        ELSE fp.percentile
    END AS percentile_adj
FROM financial_percentiles fp;
```

---

## 4️⃣ Bucket mapping function

```sql
CREATE OR REPLACE FUNCTION bucket(p FLOAT) RETURNS FLOAT AS $$
BEGIN
    IF p >= 0.9 THEN RETURN 5.0;
    ELSIF p >= 0.8 THEN RETURN 4.5;
    ELSIF p >= 0.7 THEN RETURN 4.0;
    ELSIF p >= 0.6 THEN RETURN 3.5;
    ELSIF p >= 0.5 THEN RETURN 3.0;
    ELSIF p >= 0.4 THEN RETURN 2.5;
    ELSIF p >= 0.3 THEN RETURN 2.0;
    ELSIF p >= 0.2 THEN RETURN 1.5;
    ELSIF p >= 0.1 THEN RETURN 1.0;
    ELSE RETURN 0.5;
    END IF;
END;
$$ LANGUAGE plpgsql;
```

---

## 5️⃣ Pillar mapping (metric → pillar)

```sql
-- Bảng mapping metric vào pillar
CREATE TABLE metric_pillar_mapping (
    metric_name VARCHAR(255) PRIMARY KEY,
    pillar VARCHAR(50),
    weight DECIMAL(3,2)  -- Weight trong pillar (tổng = 1.0)
);

INSERT INTO metric_pillar_mapping VALUES
-- Profitability
('ROE bình quân 4 quý gần nhất', 'profitability', 0.30),
('ROA bình quân 4 quý gần nhất', 'profitability', 0.25),
('Tỷ suất lợi nhuận gộp biên', 'profitability', 0.25),
('Tỷ suất sinh lợi trên doanh thu thuần', 'profitability', 0.10),
('Thu nhập trên mỗi cổ phần của 4 quý gần nhất (EPS)', 'profitability', 0.10),
-- Growth
('Tăng trưởng  doanh thu thuần', 'growth', 0.35),
('Tăng trưởng lợi nhuận sau thuế của CĐ công ty mẹ', 'growth', 0.35),
('Tăng trưởng vốn chủ sở hữu', 'growth', 0.15),
('Tăng trưởng tổng tài sản', 'growth', 0.15),
-- Leverage
('Tỷ số Nợ trên Vốn chủ sở hữu', 'leverage', 0.30),
('Tỷ số Nợ trên Tổng tài sản', 'leverage', 0.25),
('Khả năng thanh toán lãi vay', 'leverage', 0.25),
('Tỷ số thanh toán hiện hành (ngắn hạn)', 'leverage', 0.10),
('Tỷ số thanh toán nhanh', 'leverage', 0.10),
-- Efficiency
('Vòng quay tổng tài sản (Hiệu suất sử dụng toàn bộ tài sản)', 'efficiency', 0.25),
('Vòng quay hàng tồn kho', 'efficiency', 0.20),
('Vòng quay phải thu khách hàng', 'efficiency', 0.20),
('Dòng tiền từ HĐKD trên Tổng tài sản', 'efficiency', 0.20),
('Thời gian thu tiền khách hàng bình quân', 'efficiency', 0.075),
('Thời gian tồn kho bình quân', 'efficiency', 0.075),
-- Valuation
('Chỉ số giá thị trường trên thu nhập (P/E)', 'valuation', 0.30),
('Chỉ số giá thị trường trên giá trị sổ sách (P/B)', 'valuation', 0.30),
('Tỷ suất cổ tức', 'valuation', 0.25),
('Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)', 'valuation', 0.15);
```

---

## 6️⃣ Pillar scores

```sql
CREATE VIEW pillar_scores AS
SELECT 
    fpa.company_id,
    fpa.ticker,
    fpa.industry_id,
    fpa.year,
    mpm.pillar,
    SUM(bucket(fpa.percentile_adj) * mpm.weight) AS pillar_score
FROM financial_percentiles_adj fpa
JOIN metric_pillar_mapping mpm ON fpa.metric_name = mpm.metric_name
GROUP BY fpa.company_id, fpa.ticker, fpa.industry_id, fpa.year, mpm.pillar;
```

---

## 7️⃣ Final score với industry weights

```sql
-- Bảng trọng số pillar theo ngành (từ scoring_profiles.json)
CREATE TABLE industry_weights (
    icb_level2_id BIGINT PRIMARY KEY,
    profitability_weight INT,
    growth_weight INT,
    leverage_weight INT,
    efficiency_weight INT,
    valuation_weight INT
);

-- Pivot pillar scores và tính final score
CREATE VIEW final_scores AS
WITH pivoted AS (
    SELECT 
        company_id, ticker, industry_id, year,
        MAX(CASE WHEN pillar = 'profitability' THEN pillar_score END) AS profitability_score,
        MAX(CASE WHEN pillar = 'growth' THEN pillar_score END) AS growth_score,
        MAX(CASE WHEN pillar = 'leverage' THEN pillar_score END) AS leverage_score,
        MAX(CASE WHEN pillar = 'efficiency' THEN pillar_score END) AS efficiency_score,
        MAX(CASE WHEN pillar = 'valuation' THEN pillar_score END) AS valuation_score
    FROM pillar_scores
    GROUP BY company_id, ticker, industry_id, year
)
SELECT 
    p.*,
    ROUND((
        COALESCE(p.profitability_score, 0) * iw.profitability_weight +
        COALESCE(p.growth_score, 0) * iw.growth_weight +
        COALESCE(p.leverage_score, 0) * iw.leverage_weight +
        COALESCE(p.efficiency_score, 0) * iw.efficiency_weight +
        COALESCE(p.valuation_score, 0) * iw.valuation_weight
    ) / 100.0, 2) AS health_score
FROM pivoted p
LEFT JOIN industry_weights iw ON p.industry_id = iw.icb_level2_id;
```

---

## 8️⃣ Output cho Radar Chart + Industry Ranking

```sql
WITH ranked AS (
    SELECT
        *,
        RANK() OVER (PARTITION BY industry_id, year ORDER BY health_score DESC) AS industry_rank,
        COUNT(*) OVER (PARTITION BY industry_id, year) AS industry_total
    FROM final_scores
)
SELECT
    y2025.ticker,
    y2025.industry_id,
    y2025.health_score AS score_2025,
    y2024.health_score AS score_2024,
    ROUND(y2025.health_score - COALESCE(y2024.health_score, 0), 2) AS yoy_change,
    CONCAT(y2025.industry_rank, '/', y2025.industry_total) AS rank_display,
    -- 5 Pillar scores cho Radar Chart
    y2025.profitability_score,
    y2025.growth_score,
    y2025.leverage_score,
    y2025.efficiency_score,
    y2025.valuation_score
FROM ranked y2025
LEFT JOIN ranked y2024 
    ON y2025.company_id = y2024.company_id 
    AND y2024.year = 2024
WHERE y2025.year = 2025
ORDER BY y2025.health_score DESC;
```

---

## 📊 Output mẫu

| ticker | score_2025 | yoy_change | rank_display | profitability | growth | leverage | efficiency | valuation |
|--------|------------|------------|--------------|---------------|--------|----------|------------|-----------|
| VCB | 4.25 | +0.15 | 2/27 | 4.5 | 3.5 | 4.0 | 4.5 | 3.0 |
| VNM | 4.00 | -0.20 | 3/42 | 4.5 | 3.0 | 4.0 | 4.5 | 3.5 |
| FPT | 4.50 | +0.20 | 1/15 | 4.0 | 5.0 | 4.0 | 4.0 | 4.0 |

---

## ⚠️ Lưu ý

- **industry_id**: Dùng `icb_level2_id` cho phân ngành
- **period**: Filter `period = 'YEAR'` cho báo cáo năm
- **NULL handling**: Dùng `COALESCE` cho các giá trị NULL

---

## 9️⃣ Logic sinh Text Highlights

### Bảng ngưỡng percentile → Text

```sql
CREATE TABLE highlight_templates (
    pillar VARCHAR(50),
    min_percentile DECIMAL(3,2),
    max_percentile DECIMAL(3,2),
    rating VARCHAR(20),
    text_template VARCHAR(500),
    recommendation VARCHAR(500)
);

INSERT INTO highlight_templates VALUES
-- Profitability
('profitability', 0.80, 1.00, 'Xuất sắc', 
 '{metric_name} đạt {value}, công ty có khả năng sinh lời vượt trội trong ngành.', NULL),
('profitability', 0.60, 0.80, 'Tốt', 
 '{metric_name} đạt {value}, khả năng sinh lời tốt hơn đa số doanh nghiệp cùng ngành.', NULL),
('profitability', 0.40, 0.60, 'Trung bình', 
 '{metric_name} ở mức {value}, ngang bằng trung bình ngành.', 
 'Cần cải thiện biên lợi nhuận hoặc tối ưu chi phí.'),
('profitability', 0.20, 0.40, 'Yếu', 
 '{metric_name} chỉ đạt {value}, thấp hơn đa số doanh nghiệp cùng ngành.', 
 'Ưu tiên: Xem xét cơ cấu chi phí, định giá sản phẩm, hoặc chuyển đổi mô hình kinh doanh.'),
('profitability', 0.00, 0.20, 'Rất yếu', 
 '{metric_name} chỉ đạt {value}, nằm trong nhóm thấp nhất ngành.', 
 'Cảnh báo: Cần đánh giá lại toàn bộ chiến lược kinh doanh.'),

-- Leverage (Inverse - thấp là tốt)
('leverage', 0.80, 1.00, 'An toàn', 
 'Tỷ lệ nợ chỉ {value}, cấu trúc tài chính rất an toàn.', NULL),
('leverage', 0.60, 0.80, 'Khá', 
 'Tỷ lệ nợ ở mức {value}, áp lực trả nợ khá thấp.', NULL),
('leverage', 0.40, 0.60, 'Trung bình', 
 'Tỷ lệ nợ {value}, mức đòn bẩy trung bình ngành.', 
 'Theo dõi khả năng trả nợ nếu lãi suất tăng.'),
('leverage', 0.20, 0.40, 'Cao', 
 'Tỷ lệ nợ lên tới {value}, đòn bẩy cao hơn đa số doanh nghiệp.', 
 'Cảnh báo: Cân nhắc giảm nợ hoặc tăng vốn chủ sở hữu.'),
('leverage', 0.00, 0.20, 'Rất cao', 
 'Tỷ lệ nợ {value}, rủi ro tài chính cao.', 
 'Khẩn cấp: Cần tái cơ cấu nợ hoặc tìm nguồn vốn mới.');
```

### Query sinh Highlights tự động

```sql
CREATE VIEW company_highlights AS
WITH metric_percentiles AS (
    SELECT 
        company_id, ticker, industry_id, year,
        metric_name, metric_value, percentile_adj,
        mpm.pillar
    FROM financial_percentiles_adj fpa
    JOIN metric_pillar_mapping mpm ON fpa.metric_name = mpm.metric_name
)
SELECT 
    mp.ticker,
    mp.pillar,
    mp.metric_name,
    mp.metric_value,
    mp.percentile_adj,
    ht.rating,
    REPLACE(REPLACE(ht.text_template, '{metric_name}', mp.metric_name), '{value}', mp.metric_value::TEXT) AS highlight_text,
    ht.recommendation
FROM metric_percentiles mp
JOIN highlight_templates ht 
    ON mp.pillar = ht.pillar 
    AND mp.percentile_adj >= ht.min_percentile 
    AND mp.percentile_adj < ht.max_percentile
WHERE mp.year = 2025;
```

### Tóm tắt logic (chỉ dựa trên percentile trong cùng ngành)

| Percentile | Rating | Màu sắc | Ý nghĩa |
|------------|--------|---------|---------|
| **≥80%** | Xuất sắc | 🟢 | Top 20% ngành |
| **60-80%** | Tốt | 🟢 | Trên trung bình ngành |
| **40-60%** | Trung bình | 🟡 | Ngang trung bình ngành |
| **20-40%** | Yếu | 🟠 | Dưới trung bình ngành |
| **<20%** | Rất yếu | 🔴 | Bottom 20% ngành |

> ⚠️ **Lưu ý:** Tất cả đánh giá đều dựa trên so sánh với các công ty **cùng ngành** (PARTITION BY industry_id), không dùng ngưỡng tuyệt đối.

### Output mẫu Highlights

| ticker | pillar | metric | value | percentile | rating | highlight_text |
|--------|--------|--------|-------|------------|--------|----------------|
| VNM | profitability | Biên LN gộp | 54.24% | 0.92 | Xuất sắc | Biên LN gộp đạt 54.24%, công ty có khả năng sinh lời vượt trội trong ngành |
| VNM | leverage | Nợ/Tài sản | 0.17% | 0.95 | An toàn | Tỷ lệ nợ chỉ 0.17%, cấu trúc tài chính rất an toàn |
| ABC | profitability | Biên LN gộp | 12.5% | 0.15 | Rất yếu | Biên LN gộp chỉ đạt 12.5%, nằm trong nhóm thấp nhất ngành |
