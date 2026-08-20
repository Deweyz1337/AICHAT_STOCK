# Công thức chấm điểm sức khỏe: Trước và Sau

## Phạm vi
Tài liệu này so sánh công thức tính điểm trong pipeline `health_scoring_pipeline.sql` trước và sau bản sửa gần nhất.

## 1) Điểm trụ cột (`mv_pillar_scores`)

### Trước (có thể làm điểm > 5)
Trong CTE `pillar_raw`:

- `weighted_score_sum = SUM(bucket(percentile_adj) * mpm.weight)`
- `available_weight = SUM(mpm.weight)`
- `total_expected_weight = SUM(weight)` của trụ cột theo profile

Công thức cũ:

```sql
pillar_score = ROUND(((weighted_score_sum / available_weight) * total_expected_weight)::NUMERIC, 4)
```

Vấn đề:

- `bucket(percentile_adj)` đã nằm trong thang `0.5 -> 5.0`.
- Nhân thêm `total_expected_weight` làm phình điểm trụ cột.
- Hệ quả: một số `pillar_score` > 5, kéo theo `health_score` cũng có thể > 5.

### Sau (đã sửa)
Công thức mới:

```sql
pillar_score = LEAST(5.0, ROUND((weighted_score_sum / available_weight)::NUMERIC, 4))
```

Ý nghĩa:

- Giữ điểm trụ cột trong thang chuẩn: `0.5 -> 5.0`.
- Bỏ hệ số nhân gây phình điểm.
- Chặn trần 5.0 để an toàn cho hiển thị và xếp hạng.

## 2) Điểm sức khỏe tổng (`mv_final_scores`)

Công thức điểm sức khỏe không đổi, vẫn là trung bình có trọng số của các trụ cột có dữ liệu:

```sql
health_score =
ROUND(
  (COALESCE(profitability_score * w_prof, 0) +
   COALESCE(growth_score        * w_growth, 0) +
   COALESCE(leverage_score      * w_lev, 0) +
   COALESCE(efficiency_score    * w_eff, 0) +
   COALESCE(valuation_score     * w_val, 0))
  /
  NULLIF(
    (CASE WHEN profitability_score IS NOT NULL THEN w_prof   ELSE 0 END +
     CASE WHEN growth_score        IS NOT NULL THEN w_growth ELSE 0 END +
     CASE WHEN leverage_score      IS NOT NULL THEN w_lev    ELSE 0 END +
     CASE WHEN efficiency_score    IS NOT NULL THEN w_eff    ELSE 0 END +
     CASE WHEN valuation_score     IS NOT NULL THEN w_val    ELSE 0 END),
    0
  ),
2)
```

Lưu ý:

- Nếu `pillar_count < 3` thì `health_score = NULL`.
- Sau khi sửa điểm trụ cột, `health_score` tự động về đúng thang điểm và không vượt quá 5.

## 3) Kết quả sau khi sửa (đã kiểm tra trên DB)

- `mv_pillar_scores`: không còn trụ cột nào > 5.
- `mv_final_scores`: không còn dòng nào có `health_score > 5`.

## 4) Tệp SQL liên quan

- `backend/financials/sql/health_scoring_pipeline.sql`
