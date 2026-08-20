# Factor IC — UI Redesign Plan

> **Ngày tạo**: 2026-06-19  
> **Trạng thái**: Draft — Chờ review

---

## 1. Tổng quan dữ liệu hiện có

### 1.1 Database tables (`tradingweb_ref`)

| Table | Rows | Content |
|-------|------|---------|
| `factor_ic_daily` | 981,360 | IC per factor × horizon × date |
| `factor_ic_summary` | 376 | Aggregate IC-IR, status per factor × horizon |
| `factor_ic_decay_curve` | 376 | Rank IC per factor × lag |
| `factor_stock_rank` | 424 | Composite score per stock (latest date) |

### 1.2 Dữ liệu daily IC

- **47 factors × 8 horizons** (P1, P2, P3, P5, P10, P20, P60, P120)
- **2,610 trading days** (2016-01-04 → 2026-06-17)
- **Valid data range**: phụ thuộc horizon:
  - P1: valid đến 2026-06-12
  - P20: valid đến 2026-05-18
  - P120: valid đến ~2026-01-xx
- **Rolling IC-IR**: tính on-the-fly: `AVG(rank_ic) / STDDEV(rank_ic)` qua window 60 ngày

---

## 2. Nghiên cứu NaN / Data Gaps

### 2.1 Phân tích NaN tại horizon P20

| Factor | NaN % | Valid rows | Nguyên nhân |
|--------|-------|-----------|-------------|
| **Alpha096** | **100%** | 0/2610 | n_symbols ≈ 0 → toàn bộ NaN (factor output quá sparse) |
| Alpha100 | 25.7% | 1940 | IND_DEMEAN ×2 → nhiều NaN từ industry neutral |
| Alpha019 | 17.2% | 2160 | Lookback 250 ngày → 1 năm đầu không có data |
| Alpha028 | 15.8% | 2178 | Lookback ADV(20) + CORR(5) → warm-up period |
| GTJA165 | 8.9% | 2378 | R/S ratio window 48 ngày + additional NaN propagation |
| Alpha061 | 7.6% | 2411 | ADV(180) → 180 ngày warm-up |
| Alpha094 | 6.0% | 2453 | ADV(60) + nested TS_RANK → compound NaN |

### 2.2 Root Causes

**Category A — Lookback warm-up (expected, không cần fix)**
- Factors dùng `ADV(180)` / `SUM(x, 250)` cần 180-250 ngày warm-up
- Các ngày đầu trong range 2016 sẽ NaN → OK
- Ảnh hưởng: Alpha019 (250d), Alpha061/094 (180d/60d), GTJA165/183 (48d)

**Category B — Industry neutralization (IND_DEMEAN)**
- `Alpha067`, `Alpha069`, `Alpha100` sử dụng `IND_DEMEAN()` → cần industry map
- Industry map hiện **chưa được load** (comment: `load_industry_map # unused`)
- `IND_DEMEAN()` fallback → trả NaN cho các symbol không có industry
- **Fix**: Load industry map hoặc sử dụng market-neutral (dùng chung cho tất cả) thay vì industry-neutral

**Category C — Factor output degenerate (Alpha096)**
- `Alpha096` sử dụng `DECAY_LINEAR` + `TS_RANK` + `TS_ARGMAX` lồng nhau
- Output gần như NaN toàn bộ → `n_symbols < 10` → IC = NaN
- **Fix**: Có thể loại factor này ra khỏi UI (nhưng giữ trong pipeline)

**Category D — Forward return boundary (expected)**
- Ngày gần nhất thiếu forward return (chưa có giá tương lai)
- P20: thiếu 20 ngày cuối → valid đến 2026-05-18
- **Không cần fix** — đây là bản chất

### 2.3 Đánh giá Factor quality

| Tier | Criteria | Factors | Count |
|------|----------|---------|-------|
| **A — Strong** | \|IC-IR\| ≥ 0.15, STRONG/STABLE | GTJA124, GTJA129, CF177, Fund201, CF124, GTJA054, CF106, CF150, CF132, Alpha061 | 10 |
| **B — Moderate** | \|IC-IR\| 0.05-0.15 | Fund212, GTJA069, CF122, Alpha002, CF130, CF165, Alpha034, GTJA137, Alpha067, GTJA112, GTJA179, CF105 | 12 |
| **C — Weak** | \|IC-IR\| < 0.05, insufficient_history | Alpha001, Alpha011, Alpha019, Alpha025, Alpha051, Alpha068, Alpha069, Alpha094, Alpha100, CF103, CF171, GTJA002, GTJA048, GTJA084, GTJA157 | 15 |
| **D — Dead** | 100% NaN / no signal | Alpha096 | 1 |
| **?? — Flipped** | DIRECTION_FLIP status | Fund212, GTJA069, CF130, CF165, GTJA112, GTJA116, GTJA165, CF128, GTJA048, Alpha019, CF103 | 11 |

---

## 3. Phân loại Factor theo bản chất kinh tế

### Taxonomy (7 categories)

#### 📉 Reversal (12 factors) — *Đảo chiều ngắn hạn*

| Factor | Logic | Signal |
|--------|-------|--------|
| Alpha001 | SIGNEDPOWER(negative returns) → argmax | Vol reversal |
| Alpha046 | Slope acceleration → contrarian | Slope reversal |
| Alpha051 | Slope diff < -0.05 → contrarian | Momentum exhaust |
| Alpha068 | TS_RANK(corr) vs RANK(delta) | Price-vol reversal |
| Alpha086 | TS_RANK(corr) vs RANK(vwap_diff) | VWAP reversal |
| CF128 | -DELTA(5)/STDDEV → rank | 5-day reversal |
| CF165 | -(close/close_60d - 1) | 60-day reversion |
| CF177 | floor_count - ceil_count | Limit reversal |
| CF171 | Gap-up × close-down | Gap fill |
| GTJA048 | -RANK(sum_signs) × vol | Direction reversal |
| GTJA129 | SUM(down_moves, 12) | Downside accumulation |
| GTJA157 | rank(delta) + ts_rank(delayed -ret) | Multi-TF reversal |

#### 📈 Momentum (6 factors) — *Xu hướng*

| Factor | Logic | Signal |
|--------|-------|--------|
| CF130 | DELTA(20)/STDDEV | 20d risk-adj momentum |
| GTJA069 | DTM vs DBM | Directional bias |
| GTJA084 | Signed volume sum | OBV momentum |
| GTJA112 | (up - down)/(up + down) | RSI-like |
| GTJA116 | SLOPE(close, 20) | Pure trend |
| GTJA172 | ADX calculation | Trend strength |

#### 💰 Value (6 factors) — *Định giá*

| Factor | Logic | Signal |
|--------|-------|--------|
| Fund201 | 1/PE | Earnings yield |
| Fund212 | 1/PE × 20d_momentum | Value × momentum |
| CF103 | Z-score PE deviation | PE reversion |
| CF105 | Graham number × drawdown | Deep value |
| CF106 | 1/PB × (-corr) | Book value + flow |
| CF132 | 1/PB / STDDEV(vwap) | Value / vol |

#### 💧 Volume & Liquidity (7 factors) — *Thanh khoản*

| Factor | Logic | Signal |
|--------|-------|--------|
| Alpha002 | CORR(vol_delta, intraday_ret) | Vol-ret divergence |
| Alpha028 | CORR(adv20, low) | Vol-price support |
| Alpha061 | VWAP breakout vs adv180 | Institutional flow |
| Alpha094 | VWAP relative + vol corr | VWAP-vol dynamics |
| Alpha096 | Decay(corr vwap-vol) | Volume decay (**dead**) |
| GTJA179 | CORR(vwap,vol) × CORR(low,avg_vol) | VWAP coupling |
| Fund208 | Amihud illiquidity | Market impact |

#### 🌊 Volatility (5 factors) — *Biến động*

| Factor | Logic | Signal |
|--------|-------|--------|
| Alpha034 | Vol ratio 2d/5d + delta | Vol regime change |
| CF122 | (max_10 - close)/close | Drawdown depth |
| CF124 | -range / mean_range | Range compression |
| CF150 | -mean(H-L)/mean(vwap) | Norm. spread |
| GTJA165 | R/S ratio 48d | Hurst proxy |
| GTJA183 | R/S ratio 24d | Short Hurst |

#### 🔬 Microstructure (6 factors) — *Vi cấu trúc*

| Factor | Logic | Signal |
|--------|-------|--------|
| Alpha011 | VWAP-close spread × vol delta | Inst. vs retail |
| Alpha025 | -ret × adv × vwap × (H-C) | Intraday weakness |
| Alpha067 | High breakout × VWAP-ADV corr | Block trade |
| Alpha069 | VWAP neutral delta × corr | Neutral dynamics |
| Alpha100 | CLV × volume (ind. neutral) | Close Location |
| GTJA002 | Delta(AD intensity) | A/D change |

#### ⚙️ Technical Composite (4 factors)

| Factor | Logic | Signal |
|--------|-------|--------|
| Alpha019 | Short vs long-term return mix | Relative position |
| GTJA054 | STDDEV(body) + body + corr | Candlestick |
| GTJA124 | (close - vwap) / decay(max30) | VWAP divergence |
| GTJA137 | Williams %R variant | OB/OS |

---

## 4. Thiết kế UI mới

### 4.1 Layout tổng thể

```
┌─────────────────────────────────────────────────────────────┐
│  [Summary Strip]                                            │
│  Active: 46  |  Strong: 10  |  Warning: 11  |  Dead: 1     │
├─────────────────────────────────────────────────────────────┤
│  [Category Filter Chips]                                    │
│  [All] [📉 Rev] [📈 Mom] [💰 Val] [💧 Liq] [🌊 Vol] ...   │
├──────────────────────────────┬──────────────────────────────┤
│                              │                              │
│  ▼ 📉 Reversal (12)         │   📊 IC Time-Series          │
│    IC-IR avg: 0.13           │   ┌──────────────────────┐   │
│  ┌──────────────────────┐    │   │  Daily IC line chart  │   │
│  │ Heatmap (12 rows)    │    │   │  + rolling IC-IR      │   │
│  └──────────────────────┘    │   └──────────────────────┘   │
│                              │                              │
│  ▼ 📈 Momentum (6)          │   📉 Decay Curve             │
│    IC-IR avg: 0.10           │   ┌──────────────────────┐   │
│  ┌──────────────────────┐    │   │  Bar + Line chart     │   │
│  │ Heatmap (6 rows)     │    │   └──────────────────────┘   │
│  └──────────────────────┘    │                              │
│                              ├──────────────────────────────┤
│  ▼ 💰 Value (6)             │   🏆 Stock Ranking           │
│    ...                       │   ┌──────────────────────┐   │
│                              │   │  Top 20 stocks table  │   │
│  ► 💧 Liquidity (7) ▸       │   └──────────────────────┘   │
│  ► 🌊 Volatility (5) ▸      │                              │
│  ► 🔬 Microstructure (6) ▸  │                              │
│  ► ⚙️ Technical (4) ▸       │                              │
└──────────────────────────────┴──────────────────────────────┘
```

### 4.2 Accordion nhóm

Mỗi category group hiển thị:
- **Header**: Icon + Tên + (n factors) + avg |IC-IR| + best factor badge
- **Expand**: Heatmap table cho group đó
- **Default state**: Top 3 categories (by avg IC-IR) mở, còn lại đóng

### 4.3 IC Time-Series Panel (MỚI)

Khi click factor → panel bên phải hiển thị:

1. **Daily IC Chart**: Line chart rank_ic hằng ngày (2016→present)
   - Y-axis: rank_ic (-0.3 → +0.3)
   - Hover tooltip: date + IC value
   - Vùng xanh nhạt khi IC > 0, đỏ nhạt khi IC < 0

2. **Rolling IC-IR Chart**: Line chart 60-day rolling IC-IR
   - Shows IC stability over time
   - Threshold lines at ±0.1 (strong threshold)

3. **Decay Curve**: Giữ nguyên bar chart hiện tại

### 4.4 Mobile Layout

- Accordion groups: chỉ best category expanded
- Heatmap → horizontal scroll hoặc chuyển sang card mode
- IC Time-Series → full-width below
- Stock ranking → collapsible section

---

## 5. Thay đổi cần thực hiện

### 5.1 Backend

#### API: `GET /statistics/factor-ic/daily-series/`
```
?factor=CF177&horizon=20&start_date=2025-01-01
→ { factor, horizon, dates: [...], rank_ic: [...], rolling_ic_ir: [...] }
```

Query:
```sql
SELECT trading_date, rank_ic,
       AVG(rank_ic) OVER w AS rolling_ic_60d,
       AVG(rank_ic) OVER w / NULLIF(STDDEV(rank_ic) OVER w, 0) AS rolling_ic_ir_60d
FROM tradingweb_ref.factor_ic_daily
WHERE factor = %s AND horizon = %s 
      AND rank_ic IS NOT NULL AND rank_ic::text != 'NaN'
WINDOW w AS (ORDER BY trading_date ROWS BETWEEN 59 PRECEDING AND CURRENT ROW)
ORDER BY trading_date
```

#### Factor category metadata
Thêm `FACTOR_CATEGORIES` dict trong `factor_definitions.py`  
Include category trong response của heatmap API

### 5.2 Frontend

#### `FactorICTab.tsx` — Major refactor:
1. Thay flat heatmap → accordion groups
2. Thêm IC time-series panel (recharts LineChart)
3. Thêm category filter chips
4. Mobile responsive layout

#### `useFactorIC.ts` — Thêm hooks:
- `useFactorICDailySeries(factor, horizon)` — fetch daily IC + rolling IR
- Update `useFactorICHeatmap` để include category

#### `statisticsFactorIC.ts` — Thêm API types + fetch:
- `FactorICDailySeries` type
- `fetchFactorICDailySeries()` function

### 5.3 Cron daily

Tạo systemd timer / cron:
```
# Chạy IC daily sau giờ đóng cửa (18:00 VN = 11:00 UTC)
0 11 * * 1-5 /opt/tradingweb/scripts/run_factor_ic_daily.sh
```

---

## 6. Câu hỏi cần review

1. **Fund212** (Value × Momentum composite): xếp vào Value hay Momentum?
2. **Alpha096** (100% NaN): ẩn khỏi UI hay hiện badge "Dead"?
3. **7 categories vs 5**: gộp Microstructure vào Liquidity, Technical vào nhóm gần nhất?
4. **IC time-series default range**: 1 năm gần nhất hay toàn bộ 10 năm?
5. **DIRECTION_FLIP factors**: cần cảnh báo rõ hơn trên UI? (IC dương overall nhưng gần đây đổi chiều)
