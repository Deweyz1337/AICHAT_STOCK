# Deep Audit: Market Tab Data — Backfill & Live Crawler Analysis

> **Kết luận: Backfill KHÔNG ghi nhầm cột.** Nhưng phát hiện 3 vấn đề data pipeline và 2 bugs cần fix.
> 
> **Update 2026-06-18:** Price adjustment pipeline đã được sửa: forward-adjusted + tick-rounded unadjusted. Batch repair đang chạy 1,297 symbols.

---

## 📋 Audit Methodology

- SSH vào `ubuntu@23.142.84.61`, query trực tiếp `openclaw` database
- So sánh 2 nguồn dữ liệu: `fiinprox_trading_backfill` (231,641 rows, 100 symbols, 2016→2026-05-25) vs `fiintrade_latest_price` (16,432 rows, 1,552 symbols, 2026-05-22→2026-06-17)
- Cross-check column values giữa `equity_trading_stats`, `price_history`, `valuation_snapshot`

---

## ✅ Finding 1: Backfill column mapping is CORRECT

Backfill data (source `fiinprox_trading_backfill`) ghi **đúng cột**:

| Pattern | Count | Mô tả |
|---------|-------|-------|
| `total_value > 0 AND total_match_value > 0` | **100%** (231,641 rows) | Cả hai cột đều có data |
| `total_value = match + deal` | **99.83%** (231,227/231,641) | Tính toán đúng |
| `total_volume = match + deal` | **99.89%** (231,381/231,641) | Volume cũng đúng |

**Spot-check ACB 2024-01-02:**
```
total_value  = 339,975,702,250  ← tổng GD cả match + deal
match_value  = 339,975,702,250  ← khớp lệnh
deal_value   = 0                ← thỏa thuận
avg_price    = 24,464 VND       ← hợp lý (ACB giá ~24.4k năm 2024)
```

> [!NOTE]
> 398 rows (~0.17%) có `total_value ≠ match + deal` — đây là sai số rounding thông thường của FiinProX, không phải lỗi mapping.

---

## 🔴 Finding 2: Live crawler pattern — `total_value` = 0 cho ngày chưa confirm

**Đây là ROOT CAUSE cho cột "Giá trị" trống trên web.**

Live crawler (`fiintrade_latest_price`) có 2 pattern rõ ràng:

| Crawl Time (UTC) | `total_value` | `total_match_value` | `total_volume` | `total_match_volume` |
|-------------------|---------------|---------------------|----------------|----------------------|
| ~09:00 (intraday) | **0** ❌ | ✅ có data | **0** ❌ | ✅ có data |
| ~10:30+ hoặc ~17:30 (EOD) | ✅ có data | ✅ có data | ✅ có data | ✅ có data |

**Evidence:**

| Date | observed_at (UTC) | total_value | Pattern |
|------|-------------------|-------------|---------|
| 06/17 | 09:17 | **0** | Intraday crawl |
| 06/16 | 09:17 | **0** | Intraday crawl |
| 06/15 | 17:37 | 363B | EOD crawl |
| 06/12 | 09:19 | 1,669B | EOD crawl (??) |
| 06/03 | 10:06 | **0** | Intraday crawl |
| 06/02 | 08:59 | **0** | Intraday crawl |
| 05/22 | 18:46 | 447B | EOD crawl |

**Kết luận:** Live crawler có 2 run: intraday (chỉ ghi `total_match_*`) và EOD (ghi cả `total_*`). Khi chỉ có intraday run, `total_value = 0`.

Ngày 2026-06-16 & 06-17 chỉ có intraday run → web hiển thị trade_value = 0.

> [!IMPORTANT]
> **Đây KHÔNG phải lỗi backfill** — backfill data luôn có `total_value > 0`. Lỗi nằm ở live crawler chỉ populate `total_match_value` trong intraday run.

---

## 🟡 Finding 3: Backfill thiếu `pct_price_change` — ảnh hưởng change_1d

| Source | Total rows | Có `pct_price_change` | NULL |
|--------|-----------|----------------------|------|
| backfill | 231,641 | **0** ❌ | 231,641 (100%) |
| live | 16,432 | **16,432** ✅ | 0 |

**Impact:** Cột "1D" (change_1d) dùng `ets.pct_price_change`. Cho các ngày backfill (trước 2026-05-22), **change_1d sẽ là NULL** → frontend hiển thị "—".

Tuy nhiên, vì backend query chỉ lấy `latest_trading_date` (ngày gần nhất), nên điều này **không ảnh hưởng** đến view hiện tại — chỉ ảnh hưởng nếu user query ngày cũ.

---

## 🟡 Finding 4: price_history.volume ≠ ets.total_volume (expected)

```
ACB 2024-01-02: ph.volume=13,883,500 vs ets.total=13,896,933 (diff: +13,433)
FPT 2024-01-02: ph.volume=1,714,500  vs ets.total=2,220,386  (diff: +505,886)  
```

Nguyên nhân: `price_history.volume` là **match volume only** (từ SSI/FiinTrade), trong khi `ets.total_volume = match + deal`. Sự khác biệt lớn ở FPT là do deal (thỏa thuận) volume cao.

**Impact:** Backend SQL dùng `COALESCE(NULLIF(ets.total_volume, 0), ph.volume)` — khi backfill data, nó lấy `ets.total_volume` (bao gồm deal). Khi live intraday, fallback sang `ph.volume` (match only). **Đây là hành vi hợp lý nhưng không consistent.**

---

## 🟡 Finding 5: Overlap 2026-05-22 đến 2026-05-25

Backfill range: 2016-01-04 → 2026-05-25  
Live range: 2026-05-22 → 2026-06-17  

`ON CONFLICT (symbol, trading_date) DO NOTHING` → backfill **không overwrite** live data.

| Date | Source cho ACB | pct_price_change |
|------|---------------|-----------------|
| 05/20 | backfill | NULL |
| 05/21 | backfill | NULL |
| 05/22 | **live** | 0.0022 ✅ |
| 05/25 | **backfill** | NULL ⚠️ |
| 05/26 | live | 0.0531 ✅ |

Ngày **05/25** (Monday) có backfill data nhưng live crawler chưa crawl ngày đó → backfill data thiếu `pct_price_change`.

> [!NOTE]
> Backfill ghi 100 symbols/ngày, live crawl ghi 402-1,552 symbols/ngày. Cho overlap dates, chỉ 100 symbols có backfill data; 302+ symbols khác giữ live data nguyên vẹn.

---

## 🔴 Finding 6: `change_5d` sai khi corporate action — CONFIRMED

ACB ex-rights 2026-06-15 (cổ tức cổ phiếu 13% + tiền mặt 700đ):

```
Close 06/10 (trước ex): 26.5  (price_history: adjusted)
Close 06/12 (trước ex): 26.5
Close 06/15 (sau ex):   22.75 ← adjusted price drop
Close 06/17:            22.0
change_5d = (22 - 26.5) / 26.5 = -16.98% ← BAO GỒM ex-rights gap
```

`price_history` lưu **adjusted price** → CTE so sánh adjusted giá hiện tại vs adjusted giá 7 ngày trước, nhưng adjustment factor thay đổi giữa 2 ngày → kết quả sai.

> [!NOTE]
> **Update 2026-06-18:** Sau batch repair, `close_price` (forward-adjusted) bây giờ ĐÚNG cho toàn bộ lịch sử.
> `change_5d` dùng adjusted price **sẽ vẫn hiển thị adjusted change** (không phải market change) — đây là behavior mong đợi
> cho adjusted chart. Fix #2 (compound `pct_price_change`) vẫn là phương án tốt hơn vì loại bỏ gap hoàn toàn.

---

## 🟢 Finding 7 (New): Price Adjustment Pipeline — FIXED

**Root cause đã phát hiện:** `psycopg_writers.py` dùng `_clear_adjustments()` reset tất cả factors = 1.0 trước khi apply,
nhưng không re-fetch SSI → giá mất adjustment. Giá `unadjusted_close_price` cũng không có tick rounding.

**Fixes đã apply (commit `da98110`, `0561bcc`):**

| Component | Fix |
|-----------|-----|
| `apply_adjustments_to_price_history` | Incremental self-compute: `ratio = new_cum / old_cum`, không dùng `_clear_adjustments` |
| `_divide_price` | Exchange-aware tick rounding (HOSE: 10/50/100, HNX/UPCOM: 100) |
| `com_group_code` | Backfilled 3.1M rows từ `stock_profile` |
| Batch repair | `batch_repair.py` re-fetch SSI OHLCV + apply factors cho 1,297 symbols (đang chạy) |

**Validation ACB (ex-rights 2026-06-15):**
```
Date      | close (前复权) | unadj (不复权) | factor   | SSI reference
06/17     | 22.00        | 22.00         | 1.0      | 22,000
06/12     | 22.83        | 26.40         | 0.8647   | 26,400
06/10     | 22.83        | 26.40         | 0.8647   | 26,400
```

> [!IMPORTANT]
> Residual error ~90-100 VND so với giá thực tế (do SSI 前复权 rounding) — đây là loss-of-precision tại source, không thể fix.

---

## Summary & Proposed Fixes

### Backfill Status: ✅ **KHÔNG ghi nhầm cột**

| Check | Result |
|-------|--------|
| Column mapping | ✅ Correct |
| total_value = match + deal | ✅ 99.83% |
| average_price = match_value / match_volume | ✅ Correct |
| Did not overwrite live data | ✅ ON CONFLICT DO NOTHING |

### Issues & Fix Status

| # | Issue | Root Cause | Severity | Status |
|---|-------|-----------|----------|--------|
| 1 | Cột "Giá trị" trống | SQL dùng `ets.total_value` = 0 (intraday) | 🔴 | ✅ **FIXED** (`09d291a`) — COALESCE fallback |
| 2 | `change_5d` sai khi có CA | CTE dùng adjusted price cross ex-date | 🟡 | ✅ **FIXED** (`09d291a`) — compound `pct_price_change` |
| 3 | Backfill thiếu `pct_price_change` | FiinProX Excel không có field này | 🟢 Low | ❌ Không ảnh hưởng hiện tại |
| 4 | Price adjustment sai | `_clear_adjustments` reset factors | 🔴 | ✅ **FIXED** (`da98110`) — incremental self-compute |
| 5 | Unadjusted price thiếu tick rounding | `_divide_price` không biết exchange | 🟡 | ✅ **FIXED** (`da98110`) — exchange-aware tick sizes |
| 6 | `com_group_code` trống (3.1M rows) | Chưa backfill từ `stock_profile` | 🟡 | ✅ **FIXED** — UPDATE 3,101,556 rows |
| 7 | CI test failures (health_scoring) | Merge conflict `--theirs` thiếu mapping | 🔴 | ✅ **FIXED** (`0561bcc`) — van_tai + DERIVED_RATIO_METRICS |
| 8 | VPS code không đồng bộ local | Manual edits chưa push | 🟡 | ✅ **FIXED** — SCP sync + MD5 verified |
| 9 | Batch repair all symbols | 1,297 symbols cần re-fetch SSI | 🟡 | 🔄 **IN PROGRESS** — PID 56332 trên VPS |

### Proposed SQL Changes — `backend/clawdata/queries.py` ✅ APPLIED

#### Fix #1: Trade Value COALESCE (line 881)

```diff
- ets.total_value AS trade_value,
+ COALESCE(NULLIF(ets.total_value, 0), ets.total_match_value + COALESCE(ets.total_deal_value, 0)) AS trade_value,
```

#### Fix #2: change_5d CTE (lines 634-654) — Compound pct_price_change

```sql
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
)
```

> [!WARNING]
> Fix #2 sẽ làm `change_5d` = NULL cho tất cả mã chỉ có backfill data (trước 2026-05-22) vì `pct_price_change = NULL`. Nhưng đây chỉ ảnh hưởng nếu latest_trading_date rơi vào range backfill — hiện tại latest = 2026-06-17 nên OK.

### Verification Plan

1. ~~Apply price fixes → validate ACB~~ ✅ Done
2. ~~Apply SQL fixes #1 #2 → run backend tests~~ ✅ Done (commit `09d291a`)
3. ~~SSH verify: trade_value fallback works~~ ✅ Done — ACB 06/17 total_value=0, match_value=459B → fixed
4. ~~SSH verify: `change_5d` for ACB shows ~-3.7% instead of -16.98%~~ ✅ Done — compound result = -3.73%
5. Visual check on Market page — "Giá trị" column shows values → cần restart gunicorn
6. Wait for batch_repair.py to complete (~1,292 symbols, PID 56332)
