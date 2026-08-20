# Audit: Derived Metrics Pipeline (`derived_metrics_engine.sql`)

> **Ngày:** 2026-03-01  
> **Trạng thái:** Chờ xử lý (TODO)

---

## 1. Quy tắc nghiệp vụ (User-defined)

> [!IMPORTANT]
> **`business_type`** = trần (ceiling) — xác định **phạm vi toàn bộ norms** mà công ty có thể có.  
> **`icb_l2`** = xác định **bộ norm con + công thức tính** và **peer group xếp hạng** trong phạm vi đó.  
> → Derived norms từ `icb_l2` **KHÔNG ĐƯỢC vượt quá** phạm vi norms của `business_type`.

```
business_type (BT=1: CTCP, BT=3: Ngân hàng...)
  └── icb_l2 (Ngân hàng thương mại, Chứng khoán, Bảo hiểm...)
       └── Bộ norm + công thức cụ thể (ROE, NIM, CIR...)
           └── Chỉ derive những norm CHƯA CÓ trong báo cáo gốc
```

---

## 2. Pipeline hiện tại — Các vấn đề

### 2a. Không phân biệt `business_type` / `icb_l2`

```sql
-- v_derived_general (dòng 79-80):
FROM companies c
JOIN financial_report fr_cstc ON fr_cstc.company_id = c.id AND fr_cstc.report_type = 'CSTC';
-- KHÔNG CÓ WHERE business_type = ... HOẶC icb_level2 = ...
```

→ Áp **1 bộ công thức CTCP** cho **tất cả** business_type + icb_l2.

### 2b. INSERT chỉ ghi `report_norm_id` (string), KHÔNG set `norm_id` FK

```sql
-- Dòng 114:
INSERT INTO financial_report_value (report_id, report_norm_id, value, is_derived)
VALUES (v_report_id, v_norm_id, v_record.roe, true)
-- THIẾU: norm_id (FK vào report_norm_definition.id)
```

→ 34.803 derived records có `norm_id IS NULL`.

### 2c. `get_norm_value()` helper LẠI dùng `norm_id` FK

```sql
-- Dòng 18:
JOIN report_norm_definition rnd ON frv.norm_id = rnd.id
```

→ **Mâu thuẫn**: helper cần FK để đọc, nhưng INSERT không ghi FK. Derived records có `norm_id = NULL` → `get_norm_value()` không tìm được chính chúng.

### 2d. Norm lookup không filter `business_type`

```sql
SELECT rnd.report_norm_id INTO v_norm_id
FROM report_norm_definition rnd
WHERE rnd.name ILIKE '%ROE%bình quân%'
  AND rnd.report_type = 'CSTC'
LIMIT 1;
-- THIẾU: AND rnd.business_type = ...
```

### 2e. Derive hết tất cả 7 metrics cho mọi công ty

Pipeline derive cố định 7 metrics (ROE, ROA, Gross Margin, D/E, D/A, Asset Turnover, Current Ratio) cho **tất cả**, kể cả khi metric đó không thuộc phạm vi business_type/icb_l2.

---

## 3. API serializer — Tham chiếu `report_norm_id` (string), KHÔNG dùng `norm_id` (FK)

| Vị trí | Dùng gì | Chi tiết |
|--------|---------|----------|
| `_build_history_map()` | `val.report_norm_id` | Key của history map |
| `_history_for()` | `obj.report_norm_id` | Lookup history |
| `Meta.fields` | `'report_norm_id'` | Trả ra API response |
| `unique_together` | `['report', 'report_norm_id']` | DB constraint |
| `norm_definition` property | fallback query bằng `report_norm_id` + `business_type` | Khi `norm_id` FK null |

→ Toàn bộ API path dùng **string `report_norm_id`**, `norm_id` FK chỉ dùng trong `get_norm_value()` SQL.

---

## 4. TODO — Sửa pipeline

- [ ] **INSERT phải set `norm_id` FK** (vào `report_norm_definition.id`), không chỉ `report_norm_id` string
- [ ] **Thêm filter `business_type`** vào norm lookup: `AND rnd.business_type = fr_cstc.business_type`
- [ ] **Chỉ derive norms thuộc phạm vi** `business_type` + `icb_l2`, không derive hết 7 metrics cho mọi công ty
- [ ] **Fix `get_norm_value()`** để cũng hoạt động với records chưa có FK (hoặc chỉ fix sau khi backfill FK)
- [ ] **Backfill 34.803 orphan records**: `UPDATE financial_report_value SET norm_id = rnd.id FROM report_norm_definition rnd WHERE ... AND norm_id IS NULL AND is_derived = true`
- [ ] **Sửa công thức ROE/ROA**: hiện tính 1 kỳ nhưng gán vào norm "bình quân 4 quý"
- [ ] **Tạo VIEW/pipeline riêng** theo icb_l2 (Ngân hàng: NIM/CIR/LDR, Chứng khoán: ROEA/D/E...)

---

## 5. Files liên quan

| File | Vai trò |
|------|---------|
| `backend/financials/sql/derived_metrics_engine.sql` | Pipeline tính toán |
| `backend/financials/models.py` | Model `FinancialReportValue` (dòng 230-293) |
| `backend/financials/serializers.py` | Serializer — dùng `report_norm_id` |
| `docs/health_scoring/scoring_profiles.json` | Config metrics theo ngành |
| `docs/health_scoring/PERCENTILE_CALCULATION_GUIDE.md` | Hướng dẫn tính percentile |
