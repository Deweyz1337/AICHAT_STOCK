# 📦 Developer Handoff — Financial Health Scoring Pipeline

## Danh sách file gửi cho developer

| # | File | Mục đích | Thứ tự chạy |
|---|------|----------|-------------|
| 1 | `scoring_profiles.json` | Config gốc: metric + weight theo từng ngành | Đọc để populate DB |
| 2 | `PERCENTILE_CALCULATION_GUIDE.md` | **Tài liệu chính** — giải thích toàn bộ pipeline | Đọc trước khi code |
| 3 | `scoring_incremental_pipeline.sql` | SQL tạo tables + materialized views + triggers | Chạy **đầu tiên** |
| 4 | `derived_metrics_engine.sql` | SQL tính CSTC từ BCTC gốc + backfill — **4 module theo ngành** | Chạy **sau** pipeline |

> ⚠️ **Multi-Format Architecture**: `derived_metrics_engine.sql` có 4 VIEW riêng theo định dạng BCTC:
> | VIEW | Ngành | Quy định | Metrics đặc thù |
> |------|-------|----------|-----------------|
> | `v_derived_general` | DN thường (~490 mã) | TT 200/2014 | 30 metrics: ROE, D/E, HTK... |
> | `v_derived_bank` | Ngân hàng (~83 mã) | VAS 22 | NIM, CIR, LDR, Tăng trưởng dư nợ |
> | `v_derived_insurance` | Bảo hiểm (~20 mã) | TT 232/2012 | Loss Ratio, Solvency |
> | `v_derived_securities` | Chứng khoán (~30 mã) | Riêng CTCK | Cost-to-Income, Net Margin |
>
> **Developer PHẢI chạy Discovery Query (section 7)** trong file SQL để verify tên norm trước khi deploy!

---

## Hướng dẫn cho developer

### Bước 1: Đọc hiểu kiến trúc (15 phút)

Đọc `PERCENTILE_CALCULATION_GUIDE.md` — tài liệu mô tả **toàn bộ** pipeline từ A→Z:

```
Data (CDKT/KQKD/LCTT/CSTC)
  → Percentile theo ngành (PERCENT_RANK)
  → Đảo inverse metrics (nợ cao = xấu)
  → Bucket score 0.5 → 5.0
  → Pillar score (5 trụ cột, metric KHÁC NHAU theo ngành)
  → Health score (trọng số KHÁC NHAU theo ngành)
  → Ranking trong ngành + confidence level
```

### Bước 2: Populate config tables

Từ `scoring_profiles.json`, developer cần viết script (Python/Node/SQL) để:

1. **Đọc JSON** → Insert vào `industry_profile_mapping`:
   ```sql
   -- Key = profile name, map sang icb_level2_id
   INSERT INTO industry_profile_mapping VALUES
   (8300, 'ngan_hang'),          -- Ngân hàng
   (8600, 'dich_vu_tai_chinh'),  -- Chứng khoán
   (8700, 'bao_hiem'),           -- Bảo hiểm
   ...
   ```

2. **Đọc JSON từng profile** → Insert vào `metric_pillar_mapping`:
   ```sql
   -- Mỗi profile có metrics + weights riêng
   INSERT INTO metric_pillar_mapping VALUES
   ('ngan_hang', 'Tỷ lệ thu nhập lãi thuần (NIM)', 'profitability', 0.30),
   ('ngan_hang', 'ROE bình quân 4 quý gần nhất',   'profitability', 0.30),
   ...
   ```

3. **Đọc JSON weights** → Insert vào `industry_weights`:
   ```sql
   -- Trọng số 5 pillar cho mỗi ngành (tổng = 100)
   INSERT INTO industry_weights VALUES
   (8300, 25, 10, 30, 25, 10),  -- Ngân hàng: Leverage 30% > Growth 10%
   (8600, 30, 25, 20, 15, 10),  -- Chứng khoán: Profitability 30%
   ...
   ```

4. **Insert `inverse_metrics`** — danh sách đầy đủ có trong guide section 3.

### Bước 3: Chạy SQL trên PostgreSQL

```bash
# 3a. Tạo pipeline (tables, triggers, materialized views)
psql -d financial_health -f scoring_incremental_pipeline.sql

# 3b. Tạo derived metrics engine
psql -d financial_health -f derived_metrics_engine.sql

# 3c. Backfill CSTC cho các mã thiếu
psql -c "CALL backfill_missing_cstc(2024, 'YEAR');"
psql -c "CALL backfill_missing_cstc(2025, 'YEAR');"

# 3d. Refresh toàn bộ scoring pipeline
psql -c "SELECT * FROM refresh_scores(force_all := TRUE);"
```

### Bước 4: Verify kết quả

```sql
-- Kiểm tra pipeline status
SELECT * FROM v_scoring_pipeline_status;

-- Cross-validate derived vs original CSTC
SELECT * FROM v_derived_vs_original 
WHERE deviation_pct > 5 
ORDER BY deviation_pct DESC LIMIT 20;

-- Xem final scores
SELECT ticker, health_score, confidence_level, pillar_count
FROM mv_final_scores 
WHERE health_score IS NOT NULL
ORDER BY health_score DESC LIMIT 20;
```

### Bước 5: Tích hợp Crawler

Khi crawler crawl data mới:
```sql
-- 1. Upsert report header
SELECT upsert_financial_report(company_id, 'CSTC', 2025, 'YEAR');

-- 2. Upsert từng metric
SELECT upsert_report_value(report_id, norm_id, value);
-- → Trigger tự động ghi log thay đổi

-- 3. Sau batch crawl → refresh scores
SELECT * FROM refresh_scores();
```

---

## ⚠️ Điểm quan trọng nhắc developer

| # | Điểm | Giải thích |
|---|------|-----------|
| 1 | **Mỗi ngành có metric riêng** | Ngân hàng dùng NIM/CIR/LDR, không dùng Gross Margin/HTK. Xem `scoring_profiles.json` |
| 2 | **KHÔNG dùng `COALESCE(score, 0)`** | Khi pillar thiếu data → dùng weight re-normalization, KHÔNG gán 0 |
| 3 | **Minimum 3/5 pillars** | Công ty có < 3 pillars data → không chấm điểm, hiển thị "N/A" |
| 4 | **Confidence level** | HIGH (5/5 pillars, ≥80% metrics), MEDIUM (3-4 pillars), LOW (< 3, skip) |
| 5 | **Minimum 5 peers** | Percentile chỉ tính khi ngành có ≥ 5 công ty có data cho metric đó |
| 6 | **API data ưu tiên** | Derived metrics dùng `ON CONFLICT DO NOTHING` — không ghi đè CSTC từ API |
| 7 | **Verify norm names** | Tên metric trong SQL phải **khớp chính xác** với `report_norm_definition.name` trong DB |
| 8 | **Default industry weights** | Ngành chưa config trong `industry_weights` → fallback **20/20/20/20/20** (phân bổ đều) |
| 9 | **YoY khi thiếu năm trước** | Mã mới (chưa có 2024) → yoy_change = NULL + trend = 🆕, **KHÔNG** giả vờ score cũ = 0 |

---

## Cấu trúc database tạo ra

```
┌─────────────────────────┐
│ industry_profile_mapping│  icb_level2_id → profile_name
├─────────────────────────┤
│ metric_pillar_mapping   │  profile_name + metric_name → pillar + weight
├─────────────────────────┤
│ industry_weights        │  icb_level2_id → 5 pillar weights (tổng 100)
├─────────────────────────┤
│ inverse_metrics         │  Danh sách metric "thấp = tốt"
├─────────────────────────┤
│ scoring_refresh_log     │  Track data changes cho incremental refresh
├─────────────────────────┤
│ derived_metric_mapping  │  Map derived column → CSTC norm name
└─────────────────────────┘

Materialized Views (auto-refresh):
  mv_financial_percentiles     → Percentile theo ngành
  mv_financial_percentiles_adj → Đảo inverse metrics
  mv_pillar_scores             → 5 pillar scores (per company)
  mv_final_scores              → Health score + confidence + ranking
```

---

## 📖 Giải thích chi tiết cơ chế

### Q1: Nếu chỉ số tài chính (CSTC) đã có giá trị từ API, có tính thủ công tiếp không?

**KHÔNG.** API data luôn được ưu tiên.

```
Luồng xử lý:
  Crawler crawl CSTC từ API → INSERT vào financial_report_value
  Derived Engine chạy       → tính từ CDKT/KQKD/LCTT
  Backfill gọi INSERT       → ON CONFLICT (report_id, norm_id) DO NOTHING
                                ↑ đã tồn tại → KHÔNG ghi đè
```

| Tình huống | Kết quả |
|------------|---------|
| API có ROE = 15.2%, Derived tính ROE = 14.8% | **Dùng 15.2%** (API gốc) |
| API không có ROE, Derived tính ROE = 14.8% | **Dùng 14.8%** (tự tính) |
| API không có ROE, Raw data cũng thiếu | **NULL** → metric này bị bỏ qua |

**Kỹ thuật**: `ON CONFLICT DO NOTHING` trong `backfill_missing_cstc()` — nếu `(report_id, norm_id)` đã tồn tại, INSERT bị skip hoàn toàn. Không cần kiểm tra thủ công.

---

### Q2: 5 Pillar đã apply đúng theo đặc thù ngành chưa?

**Có.** Hệ thống dùng **2 tầng cá nhân hoá** theo ngành:

#### Tầng 1: Metric khác nhau theo ngành

Mỗi ngành dùng **bộ metric riêng** (từ `scoring_profiles.json` → `metric_pillar_mapping`):

| Pillar | Công ty thường (`cong_ty_co_phan`) | Ngân hàng (`ngan_hang`) | BĐS (`bat_dong_san`) |
|--------|-----------------------------------|------------------------|---------------------|
| **Profitability** | ROE, ROA, Gross Margin, Net Margin, EPS | **NIM**, ROE, ROA, EPS | Gross Margin, ROE, Net Margin, EPS |
| **Growth** | DT, LNST, VCSH, Tổng TS | LNST, **Dư nợ cho vay**, **Huy động**, **TN lãi thuần** | DT, LNST, Tổng TS, VCSH |
| **Leverage** | D/E, D/A, Thanh toán lãi vay, Current, Quick | **VCSH/TTS**, **VCSH/Huy động**, **DPRRTD**, **LDR** | D/E, **Thanh toán lãi vay**, **Nợ vay/TTS**, VCSH/TTS |
| **Efficiency** | Vòng quay TS, HTK, Phải thu, OCF/TA | **CIR**, **TS sinh lãi/TTS**, **YOEA**, **COF** | **OCF/TA**, **OCF/Nợ**, **HTK/TSNH**, **OCF/DT** |
| **Valuation** | P/E, P/B, Cổ tức, EV/EBITDA | P/B, P/E, Cổ tức | P/B, EV/EBITDA, Cổ tức |

> **In đậm** = metric đặc thù ngành, khác với profile mặc định.

#### Tầng 2: Trọng số pillar khác nhau theo ngành

Mỗi ngành ưu tiên pillar khác nhau (từ `scoring_profiles.json` → `industry_weights`):

| Ngành | Prof | Growth | Leverage | Efficiency | Valuation | Trọng tâm |
|-------|------|--------|----------|------------|-----------|-----------|
| Ngân hàng | 25 | 10 | **30** | 25 | 10 | An toàn vốn (CAMELS) |
| Chứng khoán | **30** | 25 | 20 | 15 | 10 | Sinh lời |
| BĐS | 20 | 10 | **30** | **30** | 10 | Đòn bẩy + Cash Flow |
| Công nghệ | 15 | **35** | 10 | 20 | 20 | Growth |
| FMCG | 25 | 20 | 15 | **25** | 15 | Chuỗi cung ứng |

---

### Q3: Ngưỡng thiếu data — khi nào re-normalize, khi nào hiện N/A?

Có **3 tầng** xử lý, từ nhỏ đến lớn:

```
TẦNG 1: METRIC LEVEL (trong 1 pillar)
═══════════════════════════════════════
Pillar Profitability có 5 metrics, công ty chỉ có 3 → VẪN TÍNH

  Có: ROE(w=0.30) + ROA(w=0.25) + EPS(w=0.10) = weight 0.65
  Thiếu: Gross Margin(0.25) + Net Margin(0.10) = weight 0.35

  Pillar score = (tổng bucket×weight trên 3 metric) / 0.65 × 1.0
  → Re-normalize: weighted average trên metric có data, nhân scale gốc
  → metric_coverage = 3/5 = 0.60

  ⚠️ KHÔNG có ngưỡng minimum metric. Thậm chí 1/5 metric vẫn tính pillar.
     Nhưng metric_coverage thấp → ảnh hưởng confidence_level.


TẦNG 2: PILLAR LEVEL (trong health score)
═══════════════════════════════════════════
5 pillars, công ty có data cho 3 → VẪN CHẤM ĐIỂM

  Có: Profitability(w=25) + Growth(w=20) + Valuation(w=10) = 55
  Thiếu: Leverage(w=30) + Efficiency(w=15) = NULL

  Health score = (Prof×25 + Growth×20 + Val×10) / 55    ← chia cho 55, KHÔNG phải 100
  → Re-normalize: chỉ tính weight trên pillar có data
  → confidence = MEDIUM (3/5 pillars)

  ⚠️ Ngưỡng: >= 3 pillars → CHẤM | < 3 pillars → NULL (không chấm)


TẦNG 3: CONFIDENCE LEVEL
═══════════════════════════════════════════
  5/5 pillars + AVG metric_coverage >= 80% → HIGH    (tin cậy cao)
  3-4 pillars (bất kỳ coverage)            → MEDIUM  (cảnh báo thiếu data)
  < 3 pillars                              → LOW     (KHÔNG chấm, hiện "N/A")
```

**Tóm tắt quy tắc:**

| Số pillar có data | Health Score | Confidence | Hiển thị |
|-------------------|-------------|------------|----------|
| **5/5** + coverage ≥ 80% | ✅ Tính bình thường | `HIGH` | Score + 5 trục radar |
| **5/5** + coverage < 80% | ✅ Tính bình thường | `MEDIUM` | Score + cảnh báo |
| **3-4** | ✅ Re-normalize weight | `MEDIUM` | Score + pillar thiếu = "—" trên radar |
| **1-2** | ❌ NULL | `LOW` | **"N/A"** — không hiển thị score |
| **0** | ❌ NULL | `LOW` | **"N/A"** |

---

### Q4: Luồng chi tiết từ tính thủ công → chấm điểm pillar

Ví dụ thực tế: **VNM (Vinamilk)** — năm 2025, ngành Thực phẩm (`cong_ty_co_phan`)

#### Giai đoạn 1: Thu thập dữ liệu

```
API crawl CSTC: ROE=25.3%, Gross Margin=54.2%, P/E=18.5
               → INSERT vào financial_report_value
               → Nhưng thiếu: D/E, Current Ratio, Asset Turnover...

Derived Engine: Đọc CDKT → Nợ phải trả=8T, VCSH=48T → D/E = 8/48 = 0.167
                Đọc CDKT → TSNH=22T, Nợ NH=6T → Current Ratio = 22/6 = 3.67
                Đọc KQKD+CDKT → DT=60T, TTS BQ=56T → Asset Turnover = 1.07

Backfill:       D/E → INSERT ... ON CONFLICT DO NOTHING → thành công (chưa có)
                Current Ratio → INSERT → thành công
                ROE → INSERT ... ON CONFLICT → SKIP (API đã có 25.3%)
```

#### Giai đoạn 2: Percentile (xếp hạng trong ngành)

```
Ngành FMCG có 42 công ty có ROE → VNM ROE=25.3%:

PERCENT_RANK() = VNM xếp thứ 38/42 = 0.90 (top 10%)

Nhưng D/E là inverse metric (thấp = tốt):
  D/E=0.167, PERCENT_RANK()=0.05 (thấp nhất ngành)
  → percentile_adj = 1 - 0.05 = 0.95 (rất tốt!)

Peer count check: 42 >= 5 → OK, percentile có ý nghĩa thống kê
```

#### Giai đoạn 3: Bucket → Score 0.5–5.0

```
ROE:           percentile_adj = 0.90 → bucket(0.90) = 5.0  (Xuất sắc)
Gross Margin:  percentile_adj = 0.92 → bucket(0.92) = 5.0
D/E:           percentile_adj = 0.95 → bucket(0.95) = 5.0
Current Ratio: percentile_adj = 0.78 → bucket(0.78) = 4.0
...
```

#### Giai đoạn 4: Pillar Score (re-normalized)

```
Profile: cong_ty_co_phan
Pillar Profitability: 5 metrics, VNM có cả 5 (coverage=1.0)
  = (5.0×0.30 + 4.5×0.25 + 5.0×0.25 + 4.0×0.10 + 4.5×0.10)
  / (0.30 + 0.25 + 0.25 + 0.10 + 0.10) × 1.0
  = 4.225 / 1.0 × 1.0 = 4.225

Pillar Growth: 4 metrics, VNM có 4 → coverage=1.0
  = 3.00 (doanh thu tăng trưởng +5%, lợi nhuận -3%)

Pillar Leverage: 5 metrics, VNM có 4 (thiếu Quick Ratio) → coverage=0.80
  Weight có: 0.30+0.25+0.25+0.10 = 0.90
  = (5.0×0.30 + 5.0×0.25 + 3.5×0.25 + 4.0×0.10) / 0.90 × 1.0
  = 3.89 / 0.90 × 1.0 = 4.32

Pillar Efficiency: 6 metrics, VNM có 6 → coverage=1.0 → score=3.50
Pillar Valuation:  4 metrics, VNM có 4 → coverage=1.0 → score=3.00
```

#### Giai đoạn 5: Health Score (pillar re-normalization)

```
5/5 pillars có data → pillar_count=5
AVG coverage = (1.0+1.0+0.80+1.0+1.0)/5 = 0.96 → confidence=HIGH

Industry weights cho FMCG: Prof=25, Growth=20, Lev=15, Eff=25, Val=15

Health = (4.225×25 + 3.00×20 + 4.32×15 + 3.50×25 + 3.00×15)
       / (25+20+15+25+15)
       = (105.6 + 60 + 64.8 + 87.5 + 45) / 100
       = 362.9 / 100 = 3.63

→ VNM health_score = 3.63, confidence = HIGH, rank = 3/42
```

#### Tóm tắt VNM

| Pillar | Score | Coverage | Nguồn data |
|--------|-------|----------|-----------|
| Profitability | 4.23 | 5/5 (100%) | API + Derived |
| Growth | 3.00 | 4/4 (100%) | API |
| Leverage | 4.32 | 4/5 (80%) | Derived (D/E, Current Ratio từ CDKT) |
| Efficiency | 3.50 | 6/6 (100%) | API + Derived |
| Valuation | 3.00 | 4/4 (100%) | API |
| **Health Score** | **3.63** | **HIGH** | **5/5 pillars, avg coverage 96%** |
