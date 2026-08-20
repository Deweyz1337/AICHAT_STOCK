# Hệ thống Factor IC Ranking — Multi-factor (47 factor) cho TRADINGWEB

> **Standalone plan** — đủ để thực thi mà không cần mở file ngoài. Công thức 47 factor, operator, code IC/IR/ranking, mapping cột, và baseline để verify đều nhúng trong Phụ lục cuối file. Các tham chiếu `panda_*` chỉ là xuất xứ, không bắt buộc đọc.

## Context

Người dùng muốn xây hệ thống **IC ranking / IC-IR / factor decay / stock ranking** kiểu multi-factor trong TRADINGWEB, mô phỏng 2 report mẫu của hệ panda_quantflow:
- `panda_quantflow/Everyday/monitor/reports/2026-05-17_ic_decay_full_zoo.md`
- `panda_quantflow/Everyday/portfolio_reports/2026-05-15_IC_Portfolio.md`

Tập factor = **47 factor** trong `panda_quantflow/Everyday/monitor/factor_registry_trainonly.json` (4 family: alpha101, gtja191, custom CF, fundamental Fund). Công thức nằm ở `panda_quantflow/docs/{alpha101,gtja191factor,custom_factor,fundamental}` **và** dạng Python class-string sẵn trong `panda_quantflow/scripts/analysis/batch_run_{alphas,gtja,customs}.py`.

Vấn đề cần giải: TRADINGWEB hiện chỉ hiển thị dữ liệu cơ bản; chưa có lớp định lượng đánh giá sức mạnh dự báo của factor (IC) theo thời gian. Mục tiêu: có một tab Thống kê mới hiển thị bảng IC/IC-IR theo nhiều horizon, decay, và xếp hạng cổ phiếu theo điểm tổng hợp factor — chạy trên dữ liệu PostgreSQL `openclaw` hiện có.

Kết quả mong muốn: pipeline tính IC offline (reproducible, point-in-time, chống look-ahead) → bảng materialized → DRF endpoint → tab UI dùng lại bộ component statistics sẵn có.

## Quyết định đã chốt

Qua AskUserQuestion:
- **Phạm vi:** đủ **47 factor**, **universe VN100**. pe/pb/market_cap daily 10 năm có từ file FiinProX (enrich vào DB) → không còn nghẽn lịch sử.
- **Nguồn dữ liệu valuation:** enrich thẳng `market_daily.valuation_snapshot` từ 7 file FiinProX (`C:\Users\WE\Downloads\FIIN_SNAPSHOT`, 2016→2026). Cần role ghi (chốt chặn).
- **Factor engine:** **Operator lib gọn** — tự viết ~30 operator (RANK, DELTA, CORRELATION, DECAY_LINEAR, TS_RANK, REGBETA, STDDEV, SIGNEDPOWER, SCALE, TS_ARGMAX...) bằng numpy/pandas thuần, giữ nguyên 47 class-string công thức, chạy qua `exec` trong namespace an toàn. KHÔNG port nguyên `MacroFactor` (vì nó cột chặt vào `PandaDataProvider`/Mongo + nhiều lớp wrapper).
- **Tính & lưu:** **Management command → bảng materialized**. Command (theo precedent `sync_financial_field_registry`, `fetch_rates`) đọc openclaw, tính IC, ghi vào bảng mới trong schema ghi được; DRF endpoint đọc lại + cache Redis. Chạy thủ công / cron ngoài (repo chưa có celery).

## Dữ liệu nguồn (đã xác minh trực tiếp DB)

Kết nối: `127.0.0.1:15432` db `openclaw`, role `claw_readonly` (psycopg3 — `import psycopg` có trong base env; psycopg2 KHÔNG). Probe: `scripts/db_deep_dive.py`.

**47 factor quy về 8 input thô.** Bản chất: ~44/47 là alpha price/volume daily (KHÔNG phải fundamental quý) → phương pháp rolling-60d Spearman IC áp thẳng được.

Mapping input → bảng:

| Input | Bảng.cột | Ghi chú |
|---|---|---|
| open/high/low/close, volume | `market_daily.price_history` (`open_price…close_price`, `volume`; có cả `unadjusted_*` + `adjustment_factor`) | **Dùng giá điều chỉnh** cho momentum/return |
| amount (→ vwap) | `market_daily.equity_trading_stats.total_value` / `total_match_value` | vwap = total_value/total_volume |
| market_cap | `market_daily.valuation_snapshot.market_cap` | cho IndNeutralize/scale |
| **pe, pb (DAILY)** | `market_daily.valuation_snapshot.pe_ttm`, `.pb`, `.ps`, `.book_value_per_share`, `.outstanding_shares` | ✅ **CÓ SẴN daily** — code cũ chưa SELECT tới |
| ICB ngành | `equity_core.stock_profile.icb_code`, `.icb_code_l3` + `equity_core.icb_industry` | neutralize theo ngành (L3) |
| Universe/sàn | `equity_core.stock_profile.com_group_code` (`VNINDEX`=HOSE…) | lọc rổ |

**Độ sâu dữ liệu trong DB hiện tại (cập nhật 2026-06-11 SAU enrich):**
- `price_history` (OHLCV+volume): **SÂU** — 2000-07-28 → 2026-06-10, ~1500 mã.
- `valuation_snapshot` (pe_ttm/pb/ps/market_cap daily): **✅ ĐÃ SÂU cho VN100** — sau khi enrich: **VN100 có 251,198 dòng, 2016-01-04 → 2026-06-10, liên tục theo phiên** (xem khối "✅ ĐÃ GHI XONG" bên dưới). Mã ngoài VN100 vẫn chỉ 13 phiên gần đây.
- `equity_trading_stats.total_value` (amount→vwap, foreign flow): **NÔNG** — vẫn chỉ ~13 phiên (2026-05-22 →). Đây là khoảng trống vwap còn lại.

**✅ NGUỒN ENRICH (gỡ nghẽn Nhóm B): `C:\Users\WE\Downloads\FIIN_SNAPSHOT`** — 7 file xlsx FiinProX "DE — Dữ liệu giao dịch doanh nghiệp theo ngày". Đã kiểm tra (2026-06-11):
- Phủ **liên tục daily 2016-01-04 → 2026-05-15** (~2588 phiên, ~10 năm), **đúng 100 mã (VN100)**, không trùng ngày giữa các file.
- Cột khớp `valuation_snapshot`: Mã, Ngày, Giá đóng cửa điều chỉnh, Giá trị NĐTNN mua/bán khớp, **Số CP lưu hành** (→outstanding_shares), **Free Float** (→free_float), **P/E cơ bản** (→pe_ttm), **P/B** (→pb), **Vốn hóa** (→market_cap). Header ở dòng 8, data từ dòng 9, sheet `Sheet1`.
- Thiếu: `book_value_per_share` (suy ra = market_cap/pb/shares), `ps` (cần revenue — bỏ qua v1). "P/E pha loãng" = "P/E cơ bản" trong file → bỏ.

**Quyết định (AskUserQuestion 2026-06-11):**
- **Universe v1 = VN100** — đúng phạm vi 2 report mẫu panda, khớp baseline registry.
- **Enrich thẳng vào `market_daily.valuation_snapshot`** bằng management command import 7 file (upsert ON CONFLICT theo `(symbol, trading_date)` — nhớ `instrument_type/organ_code` nếu là phần PK).

**✅ ĐÃ GHI XONG — enrich hoàn tất (2026-06-11):** Đã convert 7 file FiinProX → `backend/data/fiinprox_valuation.jsonl` (JSONL, 249,898 record) và **ghi thành công vào `market_daily.valuation_snapshot` trên VPS production**. Chi tiết thực thi:
- **Postgres NATIVE trên VPS** (host `23.142.84.61`, ubuntu sudo qua SSH key — không mật khẩu; pg lắng nghe `127.0.0.1:5432`, tunnel sang local `15432`). KHÔNG docker, KHÔNG psycopg trên VPS.
- **Role ghi = `openclaw`** (OWNER schema market_daily + bảng, full write). `claw_writer` tên gây hiểu nhầm — KHÔNG có quyền gì trên market_daily, vô dụng. `claw_readonly` chỉ SELECT. Đường ghi: `sudo -u postgres psql -d openclaw` → `SET ROLE openclaw`.
- **Quy trình an toàn đã dùng:** pg_dump backup (VPS `/tmp/valuation_snapshot_backup_20260611.sql` + local `backend/data/db_backups/`) → staging table cô lập `_stg_fiinprox_valuation` (`\copy` từ TSV) → validate (0 trùng PK, **0 va chạm với prod**) → `BEGIN; SET ROLE openclaw; INSERT … ON CONFLICT (symbol,trading_date) DO NOTHING; COMMIT`. Dùng **DO NOTHING** (không phải DO UPDATE) vì 0 va chạm → không bao giờ đè dữ liệu crawl live. Staging đã drop sau merge.
- **Kết quả:** `valuation_snapshot` tổng 258,580 dòng (VN100: **251,198 dòng, 2016-01-04 → 2026-06-10, liên tục theo phiên**). Source: `fiinprox_xlsx_backfill` 249,898 + `fiintrade_snapshot_summary` 8,682 (crawl gốc nguyên vẹn). Bảng 44 MB. DB `openclaw` tổng 16 GB, đĩa VPS còn trống 112G.

→ **Phase 0.5 (import FiinProX) coi như XONG.** Khi execute: KHÔNG cần chạy lại import; pe/pb/market_cap đã có 10 năm daily trên VN100. Nếu muốn tái lập trên môi trường khác, dùng lại JSONL + quy trình staging ở trên. `import_fiinprox_valuation.py` ở plan giờ là tùy chọn (đã làm thủ công qua psql `\copy`).

→ Với enrich này, **cả 47 factor backfill IC 10 năm trên VN100 được ngay** (không còn phân tầng A/B theo lịch sử). Registry JSON có sẵn IC/IC-IR baseline train-only + ngưỡng admission (ic_ir_min 0.1, monotonicity 0.7, max_corr 0.6) làm giá trị tham chiếu/đối chiếu.

**⚠️ Khoảng trống còn lại — vwap/amount:** **vwap = amount/volume** (định nghĩa chuẩn, đã chốt). Nhưng `amount` (`equity_trading_stats.total_value`) chỉ có 13 phiên; file FiinProX không có cột này; `price_history` cũng không có amount. → Các factor dùng vwap/adv-value (Alpha011/025/061/067/069/086/094/096, GTJA124/179, CF132/150) **chỉ có IC từ 2026-05-22** (vùng amount=null bị loại khỏi tính IC), tức `insufficient_history` cho quá khứ — kết quả trung thực, KHÔNG độn proxy. IC dày dần khi `equity_trading_stats` tích lũy. UI đánh dấu rõ trạng thái này.

## Kiến trúc tổng thể

```
┌─ OFFLINE (management command, chạy cron/thủ công) ───────────────────┐
│  clawdata loader (Postgres, read-only)                               │
│    → DataFrame panel [date × symbol] giá điều chỉnh + vwap + pe/pb…   │
│  factor engine (operator lib + 47 class-string)                      │
│    → factor value [date × symbol × factor]                           │
│  neutralize (market-cap + industry L3) + winsorize/zscore            │
│  forward returns (T+2 VN) cho các horizon P1,P2,P3,P5,P10,P20,P60,P120│
│  IC engine: Spearman cross-sectional theo ngày → rolling mean/IR/decay│
│  ranking: tổng hợp điểm factor (IC-weighted) → xếp hạng mã            │
│    → GHI vào bảng materialized (schema ghi được)                     │
└──────────────────────────────────────────────────────────────────────┘
                              │  đọc
┌─ ONLINE (Django request) ───┴────────────────────────────────────────┐
│  DRF APIView /statistics/factor-ic/...  (đọc bảng, @cached_view Redis)│
└──────────────────────────────────────────────────────────────────────┘
                              │  HTTP
┌─ FRONTEND ──────────────────┴────────────────────────────────────────┐
│  tab "Factor IC" trong StatisticsPage: bảng IC×horizon heatmap,       │
│  IC-IR ranking, decay curve, bảng xếp hạng mã                         │
└──────────────────────────────────────────────────────────────────────┘
```

Nguyên tắc: **toàn bộ phần nặng ở offline**; request chỉ đọc bảng đã tính + cache. Không tính IC trong request.

**Nơi chạy (DB ở VPS qua SSH tunnel — `127.0.0.1:15432` = Postgres trên VPS):**
- Mọi lệnh ghi vào thẳng DB VPS dù process chạy ở đâu → **không có bước đồng bộ/dump**. "Local vs VPS" chỉ là vị trí process Python.
- **Import FiinProX (một lần):** chạy ở **local** (file xlsx ở local), ghi qua tunnel vào VPS. ~260K dòng — nhẹ.
- **Phase 0–2 (dev: operator, đối chiếu baseline, backfill IC 10 năm):** chạy **local**, kéo panel qua tunnel (~vài chục MB, chấp nhận được; lặp nhanh khi dò sai).
- **Incremental mỗi phiên (production):** chạy **trên VPS** qua cron — cạnh DB, không phụ thuộc tunnel.
- **Năng lực:** VN100 = 100 mã × ~2588 phiên × 47 factor. Giữ toàn bộ factor panel ~100MB RAM; backfill chạy *phút* (2 vCPU đủ). 8GB/2vCPU thừa sức. (Chỉ cần xét lại nếu mở universe ~1500 mã → chi phí ~15×.)

Vị trí code mới (theo convention sẵn có):
- `backend/clawdata/factor_ic/` — package mới: `operators.py`, `factor_definitions.py`, `engine.py`, `ic.py`, `loader.py`.
- `backend/clawdata/management/commands/compute_factor_ic.py` — command.
- `backend/clawdata/factor_ic_queries.py` — đọc bảng materialized cho endpoint.
- `backend/clawdata/views.py` + `urls.py` — endpoint mới.
- `frontend/src/{lib/api/statisticsFactorIC.ts, lib/hooks/useFactorIC.ts, components/statistics/FactorICTab.tsx}` + đăng ký ở `pages/StatisticsPage.tsx` + i18n.

## Backend — Factor engine (operator lib)

**`operators.py`** — ~30 operator vectorized trên panel `DataFrame` (index=date, cols=symbol). Quy ước: hàm time-series `(X, d)` cuộn theo trục date trên mỗi cột mã; hàm cross-section áp theo từng hàng (ngày). Các operator dễ sai nhúng code thật dưới đây:

```python
import numpy as np, pandas as pd

def RANK(X):       return X.rank(axis=1, pct=True)                 # cross-section, 0..1
def DELAY(X, d):   return X.shift(d)
def DELTA(X, d):   return X - X.shift(d)
def RETURNS(X, d=1): return X / X.shift(d) - 1
def SUM(X, d):     return X.rolling(d).sum()
def MEAN(X, d):    return X.rolling(d).mean()
SMA = MEAN
def STDDEV(X, d):  return X.rolling(d).std()
STD = STDDEV
def TS_MAX(X, d):  return X.rolling(d).max()
def TS_MIN(X, d):  return X.rolling(d).min()
def TS_ARGMAX(X, d): return X.rolling(d).apply(lambda v: d - 1 - np.argmax(v), raw=True)
def TS_ARGMIN(X, d): return X.rolling(d).apply(lambda v: d - 1 - np.argmin(v), raw=True)
def TS_RANK(X, d): return X.rolling(d).apply(lambda v: pd.Series(v).rank(pct=True).iloc[-1], raw=False)
def PROD(X, d):    return X.rolling(d).apply(np.prod, raw=True)
def SIGN(X):       return np.sign(X)
def ABS(X):        return X.abs()
def LOG(X):        return np.log(X)
def SIGNEDPOWER(X, e): return np.sign(X) * (X.abs() ** e)
def MAX(a, b):     return a.where(a > b, b) if isinstance(b, pd.DataFrame) else a.clip(lower=b)
def MIN(a, b):     return a.where(a < b, b) if isinstance(b, pd.DataFrame) else a.clip(upper=b)
def IF(cond, a, b):
    a = a if isinstance(a, pd.DataFrame) else pd.DataFrame(a, index=cond.index, columns=cond.columns)
    b = b if isinstance(b, pd.DataFrame) else pd.DataFrame(b, index=cond.index, columns=cond.columns)
    return a.where(cond, b)
def WMA(X, d):     # trọng số tuyến tính tăng dần (mới nhất nặng nhất)
    w = np.arange(1, d + 1); 
    return X.rolling(d).apply(lambda v: np.dot(v, w) / w.sum(), raw=True)
def DECAY_LINEAR(X, d):   # = WMA chuẩn alpha101 (trọng số d,d-1,...,1 / tổng)
    w = np.arange(d, 0, -1)
    return X.rolling(d).apply(lambda v: np.dot(v, w[::-1]) / w.sum(), raw=True)
def CORRELATION(X, Y, d): return X.rolling(d).corr(Y)              # pairwise theo cột
def COVARIANCE(X, Y, d):  return X.rolling(d).cov(Y)
def SCALE(X, k=1):        return X.div(X.abs().sum(axis=1), axis=0) * k   # cross-section |sum|=k
def REGBETA(X, d):        # slope hồi quy X theo time-index trên cửa sổ d
    idx = np.arange(d)
    def slope(v):
        return np.polyfit(idx, v, 1)[0] if not np.isnan(v).any() else np.nan
    return X.rolling(d).apply(slope, raw=True)
def SEQUENCE(d):   return np.arange(1, d + 1)
def COUNT(cond, d): return cond.rolling(d).sum()
def HIGHDAY(X, d): return X.rolling(d).apply(lambda v: d - 1 - np.argmax(v), raw=True)
def LOWDAY(X, d):  return X.rolling(d).apply(lambda v: d - 1 - np.argmin(v), raw=True)
```
- `INDNEUTRALIZE(X, industry)` / market-cap neutralize: dùng `_ind_neut`/`_mcap_neut` trong `ic.py` (residual OLS per-date), không cần riêng.
- `RSI`, `ATR`, `CCI`: chỉ vài factor cần — implement chuẩn TA (RSI=100−100/(1+RS); ATR=MEAN(TrueRange,d); CCI=(TP−MA)/(0.015·MAD)). Chỉ thêm khi factor tương ứng dùng tới.
- VND đổi đơn vị: panel giá điều chỉnh dùng nguyên giá; mọi rolling bỏ qua NaN tự nhiên (min_periods mặc định = d).

**`factor_definitions.py`** — 47 class-string (Phụ lục A nhúng đủ ở cuối file). Mỗi factor là 1 class `Factor` có `calculate(self, factors)` với `factors['close']`… là DataFrame [date×symbol]; thân hàm chỉ gọi operator ở trên.

**`engine.py`** — chạy class-string an toàn:
- Guard AST allow-list: chỉ cho phép tên operator + builtin số học (`+ - * / ** < > & |`), chặn `import`/IO/dunder. Input là class-string nội bộ (không phải user) nhưng vẫn guard.
- `exec(class_code, namespace)` với `namespace = {**operators_dict, "np": np, "pd": pd}`; khởi tạo class, gọi `.calculate(panel_dict)`; trả factor DataFrame [date×symbol].
- Cache kết quả từng factor để IC engine tái dùng.

**Kiểm thử operator:** mỗi operator có unit test nhỏ (numpy oracle) — nơi dễ sai nhất: TS_RANK, DECAY_LINEAR, CORRELATION cửa sổ, REGBETA, TS_ARGMAX (quy ước index). Bổ sung `scipy>=1.11` vào `backend/requirements.txt` (cho `spearmanr`; chưa có sẵn).

## Backend — IC computation + management command

**`import_fiinprox_valuation.py`** (management command MỚI — chạy TRƯỚC pipeline IC, một lần backfill):
- Đọc 7 file xlsx trong `C:\Users\WE\Downloads\FIIN_SNAPSHOT` (openpyxl đã có trong requirements). Header dòng 8, data dòng 9, sheet `Sheet1`.
- Map cột → `valuation_snapshot`: Mã→symbol, Ngày→trading_date, P/E cơ bản→pe_ttm, P/B→pb, Vốn hóa→market_cap, Số CP lưu hành→outstanding_shares, Free Float→free_float; `book_value_per_share` suy ra. Set `source='fiinprox_xlsx_backfill'`.
- `INSERT … ON CONFLICT (symbol, trading_date, [organ_code]) DO UPDATE` trong `transaction.atomic()`. Cần **role ghi** (xem chốt chặn) — đọc credential từ env riêng, không dùng role read của web.
- `--dry-run` mặc định; `--write-db` để ghi thật. Validate: 100 mã, ~2588 phiên, cảnh báo dòng pe/pb null.

**`loader.py`** — đọc Postgres → panel DataFrame (dùng `from django.db import connection`, `SET statement_timeout`, theo pattern `moneyflow_queries.py`):
- Universe: **VN100** (qua `index_components` nếu có, hoặc danh sách 100 mã từ file). Lọc mã đủ lịch sử.
- Giá điều chỉnh: `close_price`… từ `price_history`. pe/pb/market_cap/shares/free_float từ `valuation_snapshot` (sau khi đã enrich → 10 năm). ICB từ `stock_profile`/`icb_industry`.
- vwap = `total_value/total_volume` từ `equity_trading_stats` khi có; vùng amount=null (quá khứ) để NaN → factor vwap tự động `insufficient_history` cho vùng đó. KHÔNG proxy.
- Trả dict panel `{close, open, high, low, volume, vwap, pe, pb, market_cap, ...}` index date × columns symbol.

**`ic.py`** — định nghĩa chuẩn, nhúng code thật dưới đây (xuất xứ: engine gốc panda_factor; KHÔNG cần đọc file ngoài). Mọi hàm chỉ dùng numpy/pandas/scipy.

```python
import numpy as np, pandas as pd
from scipy.stats import spearmanr, ttest_1samp

LAGS = [1, 2, 3, 5, 10, 20, 60, 120]

# 1) FORWARD RETURN T+2 VN — trên panel giá OPEN (index=date, cols=symbol).
#    fwd_ret_lagN = open[T+N+2]/open[T+1]-1. Mua mở cửa T+1, bán mở cửa T+lag+2.
def forward_returns(open_panel: pd.DataFrame, lags=LAGS) -> dict:
    out = {}
    for lag in lags:
        out[lag] = open_panel.shift(-(lag + 2)) / open_panel.shift(-1) - 1.0
    return out  # mỗi phần tử: DataFrame [date×symbol]

# 2) IC MỘT NGÀY — tính CẢ HAI: ic (Pearson) và rank_ic (Spearman).
def daily_ic(factor_row: pd.Series, ret_row: pd.Series) -> dict:
    s = pd.concat([factor_row, ret_row], axis=1).dropna()
    if len(s) <= 10:               # cần >10 mã/ngày
        return {"ic": np.nan, "rank_ic": np.nan, "n": len(s)}
    f, r = s.iloc[:, 0], s.iloc[:, 1]
    ic = f.corr(r)                              # Pearson
    rank_ic = f.rank().corr(r.rank())           # Spearman
    return {"ic": ic, "rank_ic": rank_ic, "ir": ic * np.sqrt(len(s)), "n": len(s)}

# 3) IC-IR — non-overlapping subsample (CHỖ DỄ SAI NHẤT).
#    tử = mean TOÀN BỘ chuỗi IC; mẫu = std của chuỗi đã lấy mẫu mỗi `period` ngày.
def ic_ir(ic_series: pd.Series, period: int) -> dict:
    ic_series = ic_series.dropna()
    step = max(1, period)
    sub = ic_series.iloc[::step]
    std_adj = sub.std()
    mean_all = ic_series.mean()
    return {
        "ic_mean": mean_all,
        "ic_std_adj": std_adj,
        "ic_ir": (mean_all / std_adj) if std_adj > 0 else 0.0,
        "t_stat": ttest_1samp(ic_series.fillna(0), 0).statistic,
        "p_ic_gt_002": float((ic_series > 0.02).mean()),
        "p_ic_lt_002": float((ic_series < -0.02).mean()),
    }
```

```python
# 4) NEUTRALIZATION — thứ tự TUẦN TỰ bắt buộc, áp per-date TRƯỚC khi tính IC.
#    MAD-clip → OLS log(mcap) resid → OLS industry-dummies resid → z-score → fillna(0).
#    Sai thứ tự (vd z-score trước OLS) ra số khác. df cột: date,symbol,factor_value,market_cap,industry.
import statsmodels.api as sm

def _mad_clip(g):
    f = g["factor_value"]; med = f.median(); mad = (f - med).abs().median()
    if mad == 0: return g
    s = 1.4826 * mad
    g["factor_value"] = f.clip(med - 3*s, med + 3*s)
    return g

def _ols_resid(y, X):
    X = sm.add_constant(X)
    return sm.OLS(y, X, missing="drop").fit().resid

def _mcap_neut(g):
    v = g["market_cap"].notna() & (g["market_cap"] > 0) & g["factor_value"].notna()
    if v.sum() < 3: return g
    r = _ols_resid(g.loc[v, "factor_value"].values, np.log(g.loc[v, "market_cap"].values))
    g["factor_value"] = np.nan; g.loc[g.index[v], "factor_value"] = r
    return g

def _ind_neut(g):
    v = g["factor_value"].notna()
    dummies = pd.get_dummies(g.loc[v, "industry"].fillna("UNK"), prefix="ind").astype(float)
    if v.sum() < dummies.shape[1] + 2: return g
    r = _ols_resid(g.loc[v, "factor_value"].values, dummies.values)
    g["factor_value"] = np.nan; g.loc[g.index[v], "factor_value"] = r
    return g

def _zscore(g):
    s = g["factor_value"].std()
    g["factor_value"] = (g["factor_value"] - g["factor_value"].mean()) / s if s > 0 else 0.0
    return g

def neutralize(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["factor_value"] = df["factor_value"].replace([np.inf, -np.inf], np.nan)
    for fn in (_mad_clip, _mcap_neut, _ind_neut, _zscore):
        df = df.groupby("date", group_keys=False).apply(fn)
    df["factor_value"] = df["factor_value"].fillna(0.0)
    return df

# 5) QUINTILE SPREAD + MONOTONICITY (5 nhóm theo rank factor mỗi ngày).
def quintile_metrics(df, factor_col, ret_col, n=5):
    d = df.dropna(subset=[factor_col, ret_col]).copy()
    def q(g):
        g["_q"] = pd.qcut(g[factor_col].rank(method="first"), n, labels=False) + 1
        return g
    d = d.groupby("date", group_keys=False).apply(q)
    qret = d.groupby("_q")[ret_col].mean()
    if len(qret) < n: return {"spread": 0.0, "monotonicity": 0.0}
    spread = float(qret.iloc[-1] - qret.iloc[0])
    mono = abs(pd.Series(np.arange(1, n+1)).corr(qret.reset_index(drop=True)))  # |Pearson|
    return {"spread": spread, "monotonicity": float(mono)}

# 6) ROLLING IC + STATUS (degradation theo THỜI GIAN, không phải theo lag).
def rolling_ic(ic_by_date: pd.Series, roll_days=60) -> float:
    s = ic_by_date.dropna()
    return float(s.iloc[-roll_days:].mean()) if len(s) else 0.0

def decay_status(rolling, baseline):
    if baseline == 0:  return "insufficient_history", 0.0
    drop_pct = (rolling - baseline) / abs(baseline) * 100
    if (rolling < 0) != (baseline < 0):     return "DIRECTION_FLIP", drop_pct   # trái dấu
    if abs(rolling) < 0.015:                return "CRITICAL_DECAY", drop_pct   # noise
    if drop_pct < -50:                      return "WARNING", drop_pct
    return ("STABLE" if abs(drop_pct) < 30 else "STRONG"), drop_pct
```

**HAI khái niệm "decay" KHÁC NHAU — đừng lẫn:**
1. *IC decay theo horizon* — mean rank_ic tại lag 0,1,…,20 → đường suy giảm theo độ trễ (dữ liệu cho **decay curve** UI, bảng `factor_ic_decay_curve`).
2. *IC degradation theo thời gian* (`rolling_ic`+`decay_status`) — so rolling rank_ic gần đây với baseline lịch sử → bảng DEGRADATION/HEALTHY.

**`ranking.py`** — composite IC score xếp hạng mã (code thật, nhúng inline):

```python
# ic_weights: dict {factor -> rolling rank_ic tại horizon đã chọn (P20 mặc định), CÓ DẤU}.
# z_panel: dict {factor -> DataFrame [date×symbol] factor đã neutralize+zscore}.
def composite_rank(ic_weights: dict, z_panel: dict, date) -> pd.DataFrame:
    contrib = {}  # factor -> Series[symbol] = weight * z(value)
    for f, w in ic_weights.items():
        if f not in z_panel: continue
        contrib[f] = w * z_panel[f].loc[date]
    C = pd.DataFrame(contrib)               # [symbol × factor]
    score = C.sum(axis=1)                   # ic_score mỗi mã
    out = pd.DataFrame({"ic_score": score})
    out["rank"] = out["ic_score"].rank(ascending=False, method="first").astype(int)
    out["quintile"] = pd.qcut(out["ic_score"].rank(method="first"), 5, labels=False) + 1
    # top 3 đóng góp |weight*z| lớn nhất, định dạng "FACTOR:+0.083"
    def top3(sym):
        s = C.loc[sym].dropna().reindex(C.loc[sym].abs().sort_values(ascending=False).index)
        return "|".join(f"{f}:{v:+.3f}" for f, v in s.head(3).items())
    out["top_factors"] = [top3(s) for s in out.index]
    return out.sort_values("rank")
```
- `ic_weight(factor)` = rolling rank_ic tại horizon chọn (report mẫu dùng **P20**); dấu + → Long, − → Short.
- Mode `expanding` (mean rank_ic toàn lịch sử tới ngày đó) mặc định, hoặc `rolling` (60d).

**`compute_factor_ic.py`** (management command, theo `sync_financial_field_registry`):
- Args: `--start-date`, `--end-date`, `--universe`, `--factors`, `--window` (roll_days, mặc định 60), `--eval-period` (mặc định 20), `--mode` (expanding/rolling), `--dry-run`, `--write-db`.
- handle(): load panel → engine tính 47 factor → neutralize tuần tự → IC+rank_ic theo ngày × horizon → IC-IR (subsample) + quintile + rolling/status + ranking → `INSERT … ON CONFLICT DO UPDATE` trong `transaction.atomic()`.
- Factor thiếu lịch sử (vwap-based) → `status='insufficient_history'` thay vì bỏ; log rõ (không "im lặng cắt").
- In bảng tóm tắt ra stdout giống report mẫu khi `--dry-run`; đối chiếu IC-IR với baseline registry.

## Backend — bảng materialized + DRF endpoint

**Schema ghi:** dùng `public.*` (theo precedent các bảng `intraday_feature_daily`… mà backend đọc) hoặc `tradingweb_ref.*` (theo precedent `sync_*`/`fetch_rates` ghi). Chọn `tradingweb_ref` vì là dữ liệu reference/precomputed do TRADINGWEB sinh ra. Tạo bảng bằng raw SQL `CREATE TABLE IF NOT EXISTS` trong command (repo không dùng migration cho dữ liệu tính toán).

Bảng đề xuất:
- `tradingweb_ref.factor_ic_daily` — `(factor, horizon, trading_date)` PK; `ic` (Pearson), `rank_ic` (Spearman), `n_symbols`. Chuỗi IC theo ngày (cho rolling + decay-by-time).
- `tradingweb_ref.factor_ic_summary` — `(factor, horizon)` PK; `ic_mean`, `rank_ic_mean`, `ic_std_adj`, `ic_ir` (subsample), `ir_mean` (ic·√N), `t_stat`, `p_value`, `p_ic_gt_002`, `monotonicity`, `quintile_spread`, `rolling_ic_60d`, `baseline_ic`, `baseline_ic_ir` (registry), `drop_pct`, `status` (DIRECTION_FLIP/CRITICAL_DECAY/WARNING/STABLE/STRONG/insufficient_history), `direction_ok`, `family`, `tier`, `in_f20`, `computed_at`. Bảng chính cho heatmap + bảng decay.
- `tradingweb_ref.factor_ic_decay_curve` — `(factor, lag)` PK; `rank_ic_mean` tại lag 0..20. Cho decay curve theo horizon (factor.py `ic_decay_to_chart_data`).
- `tradingweb_ref.factor_stock_rank` — `(trading_date, symbol)` PK; `ic_score` (composite), `rank`, `quintile`, `top_factors` (jsonb: 3 đóng góp `factor→ic_weight×z` lớn nhất), `mode`, `eval_horizon`. Cho bảng xếp hạng mã.

**`factor_ic_queries.py`** — `fetch_factor_ic_summary(universe, horizon)`, `fetch_factor_ic_decay(factor)`, `fetch_factor_stock_rank(date, limit)`. Pattern y hệt `moneyflow_queries.py`: `connection.cursor()`, `SET statement_timeout`, zip `cursor.description`, trả dict JSON-serializable.

**`views.py` + `urls.py`** — `APIView` mới, `permission_classes = []`, bọc `@cached_view` (TTL ~6–24h vì dữ liệu offline đổi theo phiên):
- `GET /api/v1/statistics/factor-ic/summary/?universe=&horizon=`
- `GET /api/v1/statistics/factor-ic/decay/?factor=`
- `GET /api/v1/statistics/factor-ic/ranking/?date=&limit=`

## Frontend — tab Factor IC

Theo đúng convention tab statistics hiện có (đã khảo sát):

- **`lib/api/statisticsFactorIC.ts`** — copy cấu trúc `statisticsDerivatives.ts`: interface response + hàm `fetchFactorICSummary/Decay/Ranking` gọi `apiClient.get<T>(path,{params})`.
- **`lib/hooks/useFactorIC.ts`** — copy `useDerivatives.ts`: `useQuery` với queryKey + staleTime.
- **`components/statistics/FactorICTab.tsx`** — bố cục:
  1. `SummaryStrip`/`SummaryCell` (tái dùng [StatisticsCommon.tsx](frontend/src/components/statistics/StatisticsCommon.tsx)): số factor active, số đạt ic_ir≥0.1, số direction-flip, horizon tốt nhất.
  2. **Heatmap rank_ic × horizon** — bảng HTML/Tailwind (factor theo hàng × P1…P120 theo cột), ô tô màu theo `toneForNumber`/độ lớn rank_ic (pattern màu ô đã dùng ở VPIN strip). Sort theo IC-IR; cột status (STRONG/STABLE/WARNING/CRITICAL_DECAY/DIRECTION_FLIP/insufficient_history) dùng `Badge`/`TagList`.
  3. **Decay curve** — chọn 1 factor → `ComposedChart` (recharts) rank_ic theo lag 0..20 (từ `factor_ic_decay_curve`) + đường baseline registry để so sánh.
  4. **Bảng xếp hạng mã** — top-N theo `ic_score`, `ScoreBar`, quintile badge, cột top_factors.
- **Đăng ký tab** ở [StatisticsPage.tsx](frontend/src/pages/StatisticsPage.tsx): thêm `'factoric'` vào union `StatisticsSubTab`, `labels` (vi/en/cn/tw), mảng `tabs` (icon lucide, vd `TrendingUp`), nhánh render (lazy + Suspense vì tab nặng).
- **i18n** ở [translations.ts](frontend/src/lib/i18n/translations.ts): block `const statisticsFactorIC: TranslationDict` namespace `fic.*`, spread vào `translations`. Mỗi entry `{vi, en?, cn, tw}`.
- **Số nhỏ:** IC thường rất nhỏ (0.0x) → dùng `formatSmallDecimal` (đã có) để tránh hiển thị 0.00, đồng nhất với bài học format ở tab Nội phiên.

## Phân kỳ triển khai (phases)

Chia nhỏ, mỗi phase tự kiểm chứng được trước khi sang phase sau (giảm rủi ro tích lũy):

**Phase 0 — Probe & xác thực (nửa ngày, chạy local).** Script đọc-only tính IC cho **1 factor đại diện** (vd Alpha034/GTJA048, IC-IR cao trong registry) trên DB thật (qua tunnel), đối chiếu IC/IC-IR với baseline registry. Xác nhận quy ước T+2 + giá điều chỉnh. *Gate: số khớp registry thì đi tiếp.*

**Phase 0.5 — ✅ ĐÃ XONG (2026-06-11).** Import FiinProX hoàn tất: đã ghi 249,898 record vào `market_daily.valuation_snapshot` trên VPS qua role `openclaw` + quy trình staging an toàn (xem khối "✅ ĐÃ GHI XONG" ở phần Dữ liệu nguồn). `valuation_snapshot` VN100 nay có 2016-01-04 → 2026-06-10 (251,198 dòng), spot-check khớp file. **Khi execute: bỏ qua phase này** (chỉ chạy lại nếu cần tái lập môi trường khác — dùng `backend/data/fiinprox_valuation.jsonl` + staging `\copy`).

**Phase 1 — Operator lib + engine + test (1–2 ngày, local).** Viết `operators.py` + unit test từng operator (oracle numpy). `engine.py` chạy được class-string an toàn. `factor_definitions.py` nạp đủ 47. *Gate: engine tính ra factor value cho cả 47 không lỗi parse/runtime.*

**Phase 2 — IC engine + command + bảng (1–2 ngày, local).** `loader.py`, `ic.py`, `compute_factor_ic.py`, tạo 3 bảng. Chạy `--dry-run` in bảng tóm tắt; rồi `--write-db` backfill **cả 47 factor trên VN100, 10 năm**. *Gate: bảng materialized có dữ liệu; factor vwap đánh dấu insufficient_history cho quá khứ.*

**Phase 3 — DRF endpoint (nửa ngày).** `factor_ic_queries.py` + 3 view + route + cache. *Gate: 3 endpoint trả JSON đúng shape.*

**Phase 4 — Frontend tab (1–2 ngày).** API client + hook + `FactorICTab` + đăng ký + i18n. *Gate: tsc sạch, build ok, tab render thật.*

**Phase 5 — Vận hành (incremental trên VPS).** Đẩy code lên VPS; cron mỗi phiên chạy `compute_factor_ic` chế độ incremental (thêm 1 ngày × 100 mã, cập nhật rolling IC) — tải gần 0, cạnh DB, không phụ thuộc tunnel. Backfill một lần làm ở local; từ đó trở đi VPS tự cập nhật. (Repo chưa có scheduler — dùng cron/systemd-timer trên VPS.)

## Verification

**Operator lib (Phase 1):**
- `cd backend && python -m pytest clawdata/factor_ic/tests/ -q` — mọi operator khớp oracle numpy (đặc biệt TS_RANK, DECAY_LINEAR, CORRELATION, REGBETA).

**Engine + IC khớp baseline (Phase 0/2):**
- Chạy probe cho vài factor IC-IR cao trong registry, đối chiếu với `factor_registry_trainonly.json` trên cùng cửa sổ train (2018-01-01 → OOS_SPLIT 2024-01-01) để khớp điều kiện baseline. Đối chiếu cả `ic_baselines[P_n]` (rank_ic mean) lẫn `ic_ir[P_n]` (subsample). Ví dụ neo: GTJA054 P1 ic_ir≈0.29, Fund201 P20 ic_ir≈0.20, GTJA165 P20 ic_ir≈−0.25.
- Sai số chấp nhận: ±5% tương đối (giống `check()` trong code gốc) — lệch do timestamp dữ liệu/universe. Lệch lớn hơn = sai operator, sai thứ tự neutralize, hoặc sai quy ước return (open vs close, T+2) → dừng soát lại.
- Điểm neo thứ hai (tùy chọn): chạy `panda_quantflow/tests/spot_check_independent.py` trên Mongo gốc cho 1 factor, lấy số làm chuẩn so với engine mới — nhưng nhớ spot_check chỉ là bản tái dựng verify, không phải định nghĩa nguồn.

**Command + bảng (Phase 2):**
- `python manage.py compute_factor_ic --write-db` chạy không lỗi; query `tradingweb_ref.factor_ic_summary` thấy 47 factor, nhóm B có `status='insufficient_history'`.

**Endpoint (Phase 3):**
- `curl /api/v1/statistics/factor-ic/summary/` trả JSON; lần 2 hit cache Redis.

**Frontend (Phase 4):**
- `cd frontend && npx tsc --noEmit` sạch; `npm run build` ok.
- Chạy app (skill `run`/`npm run dev`) → `/statistics` → tab **Factor IC**: heatmap IC×horizon hiển thị, sort theo IC-IR; chọn factor → decay curve có đường baseline; bảng xếp hạng mã có ScoreBar; đổi vi/en/cn/tw dịch đủ; IC nhỏ hiển thị qua `formatSmallDecimal` (không ra 0.00).

**Lưu ý an toàn:**
- Loader chỉ đọc (`claw_readonly`); command ghi vào `tradingweb_ref.*` — KHÔNG đụng schema canonical (`market_daily`, `equity_*`).
- Gate `--write-db` mặc định off để tránh ghi nhầm khi thử.
- Không log giá trị nhạy cảm; không gọi mạng ngoài.

## Câu hỏi mở / rủi ro còn lại

- **Quyền ghi (✅ ĐÃ GIẢI QUYẾT 2026-06-11):** role ghi = `openclaw` (owner schema market_daily), ghi qua `sudo -u postgres → SET ROLE openclaw` trên VPS. `claw_writer` vô dụng (không grant). Đã enrich xong valuation_snapshot. IC engine vẫn đọc bằng `claw_readonly`.
- **vwap lịch sử:** file FiinProX không có total_value → factor dùng vwap/adv-value vẫn thiếu lịch sử; chốt proxy=close hay insufficient_history ở Phase 0.
- **Industry neutralization** cần map symbol→ICB L3 đầy đủ cho 100 mã VN100; mã thiếu ICB → loại khỏi neutralize, không loại khỏi universe.
- **Chi phí tính:** 100 mã × 10 năm × 47 factor — nhẹ hơn nhiều so với 1500 mã; đo thời gian Phase 2.
- **Universe drift VN100:** rổ VN100 thay đổi theo thời gian; file là snapshot 100 mã hiện tại → có survivorship bias khi backfill lịch sử. Ghi nhận, chấp nhận cho v1 (report mẫu panda cũng vậy).

---

# Phụ lục — Nội dung nhúng để plan standalone

> Trích **trực tiếp** từ 4 file nguồn đã xác minh (2026-06-11):
> - Alpha101 → `panda_quantflow/scripts/analysis/batch_run_alphas.py`
> - GTJA191 → `panda_quantflow/scripts/analysis/batch_run_gtja.py`
> - Custom CF → `panda_quantflow/scripts/analysis/batch_run_customs_2.py` (CF100–CF178)
> - Fundamental → `panda_quantflow/scripts/analysis/batch_run_fundamentals.py`
>
> Tập 47 factor (từ `factor_registry_trainonly.json`): **Alpha (17)** 001 002 011 019 025 028 034 046 051 061 067 068 069 086 094 096 100 · **GTJA (15)** 002 048 054 069 084 112 116 124 129 137 157 165 172 179 183 · **CF (12)** 103 105 106 122 124 128 130 132 150 165 171 177 · **Fund (3)** 201 208 212.

## Phụ lục B0 — 3 điểm KHÔNG tương thích panel rộng (phải xử lý ở `engine.py`)

Source gốc chạy trên panel **MultiIndex `(date, symbol)`** qua `MacroFactor`/Mongo. Plan này dùng panel **rộng `[date×symbol]`**. Ba idiom sau sẽ **lỗi** nếu copy nguyên — `engine.py` phải chuẩn hoá trước khi `exec`:

1. **`.groupby(level='date').transform(lambda x: x - x.mean())`** — xuất hiện ở **Alpha067, Alpha069, Alpha100** (và nhiều alpha 58–99 không thuộc 47, bỏ qua). Trên panel rộng, "trừ trung bình theo ngày" = trừ **mean theo hàng**. Cung cấp operator `IND_DEMEAN(X) = X.sub(X.mean(axis=1), axis=0)` và **thay thế bằng AST** mọi `*.groupby(level='date').transform(lambda x: x - x.mean())` → `IND_DEMEAN(*)` trước khi exec. (3/47 factor cần — bắt buộc.)
2. **`pd.Series(left.values < right.values, index=left.index)`** — ở **Alpha068, Alpha086**. Trên panel rộng `left`/`right` đã là DataFrame cùng shape → so sánh trực tiếp `left < right` đúng. AST thay `pd.Series(A.values OP B.values, index=...)` → `(A OP B)`. (2/47 — bắt buộc.)
3. **`SLOPE`** (GTJA116) và **`DECAYLINEAR`** (GTJA spelling, vs `DECAY_LINEAR` của plan) và **`TS_MEAN`** (CF spelling, vs `MEAN`/`SMA` của plan) và **`ADV`** (Alpha) — chỉ là **alias tên**. Thêm vào namespace: `SLOPE = REGBETA`, `DECAYLINEAR = DECAY_LINEAR`, `TS_MEAN = MEAN`, `ADV = lambda V, d: MEAN(V, d)`. Không cần sửa class-string.

→ Quy tắc: **không sửa tay 47 class-string** (giữ nguyên xuất xứ để đối chiếu). Mọi khác biệt xử lý ở lớp alias namespace + 2 phép thay thế AST ở mục 1–2. Bổ sung 2 unit test riêng cho 2 phép thay thế AST.

## Phụ lục A1 — 17 Alpha101 (verbatim từ `batch_run_alphas.py`)

```python
class Alpha001(Factor):
    def calculate(self, factors):
        close = factors['close']
        ret = RETURNS(close, 1)
        inner = IF(ret < 0, STDDEV(ret, 20), close)
        signed_pow = SIGNEDPOWER(inner, 2)
        ts_argmax = TS_ARGMAX(signed_pow, 5)
        return RANK(ts_argmax) - 0.5

class Alpha002(Factor):
    def calculate(self, factors):
        close = factors['close']
        open_ = factors['open']
        volume = factors['volume']
        log_vol_delta = DELTA(LOG(volume), 2)
        intraday_ret = (close - open_) / open_
        return -1 * CORRELATION(RANK(log_vol_delta), RANK(intraday_ret), 6)

class Alpha011(Factor):
    def calculate(self, factors):
        close = factors['close']
        amount = factors['amount']
        volume = factors['volume']
        vwap = amount / volume
        spread = vwap - close
        part1 = RANK(TS_MAX(spread, 3)) + RANK(TS_MIN(spread, 3))
        part2 = RANK(DELTA(volume, 3))
        return part1 * part2

class Alpha019(Factor):
    def calculate(self, factors):
        close = factors['close']
        ret = RETURNS(close, 1)
        short_term = (close - DELAY(close, 7)) + DELTA(close, 7)
        long_term_rank = 1 + RANK(1 + SUM(ret, 250))
        return -1 * SIGN(short_term) * long_term_rank

class Alpha025(Factor):
    def calculate(self, factors):
        close = factors['close']
        high = factors['high']
        volume = factors['volume']
        amount = factors['amount']
        ret = RETURNS(close, 1)
        adv20 = ADV(volume, 20)
        vwap = amount / volume
        return RANK((-1 * ret) * adv20 * vwap * (high - close))

class Alpha028(Factor):
    def calculate(self, factors):
        close = factors['close']
        high = factors['high']
        low = factors['low']
        volume = factors['volume']
        adv20 = ADV(volume, 20)
        corr = CORRELATION(adv20, low, 5)
        mid = (high + low) / 2
        return SCALE(corr + mid - close)

class Alpha034(Factor):
    def calculate(self, factors):
        close = factors['close']
        ret = RETURNS(close, 1)
        vol_ratio = STDDEV(ret, 2) / STDDEV(ret, 5)
        return RANK((1 - RANK(vol_ratio)) + (1 - RANK(DELTA(close, 1))))

class Alpha046(Factor):
    def calculate(self, factors):
        close = factors['close']
        d10 = DELAY(close, 10)
        d20 = DELAY(close, 20)
        slope_old = (d20 - d10) / 10
        slope_new = (d10 - close) / 10
        diff = slope_old - slope_new
        delta1 = close - DELAY(close, 1)
        return IF(diff > 0.25, -1, IF(diff < 0, 1, -1 * delta1))

class Alpha051(Factor):
    def calculate(self, factors):
        close = factors['close']
        d10 = DELAY(close, 10)
        d20 = DELAY(close, 20)
        diff = (d20 - d10) / 10 - (d10 - close) / 10
        return IF(diff < -0.05, 1, -1 * (close - DELAY(close, 1)))

class Alpha061(Factor):
    def calculate(self, factors):
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / volume
        adv180 = ADV(volume, 180)
        left = RANK(vwap - TS_MIN(vwap, 16))
        right = RANK(CORRELATION(vwap, adv180, 18))
        return IF(left < right, 1, 0)

class Alpha067(Factor):
    def calculate(self, factors):
        high = factors['high']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / volume
        adv20 = ADV(volume, 20)
        vwap_neutral = vwap.groupby(level='date').transform(lambda x: x - x.mean())
        adv_neutral = adv20.groupby(level='date').transform(lambda x: x - x.mean())
        part1 = RANK(high - TS_MIN(high, 2))
        part2 = RANK(CORRELATION(vwap_neutral, adv_neutral, 6))
        return SIGNEDPOWER(part1, part2) * -1

class Alpha068(Factor):
    def calculate(self, factors):
        close = factors['close']
        high = factors['high']
        low = factors['low']
        volume = factors['volume']
        adv15 = ADV(volume, 15)
        left = TS_RANK(CORRELATION(RANK(high), RANK(adv15), 9), 14)
        weighted_cl = close * 0.518 + low * 0.482
        right = RANK(DELTA(weighted_cl, 1))
        cond = pd.Series(left.values < right.values, index=left.index)
        return IF(cond, -1, 0)

class Alpha069(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / volume
        adv20 = ADV(volume, 20)
        vwap_neutral = vwap.groupby(level='date').transform(lambda x: x - x.mean())
        part1 = RANK(TS_MAX(DELTA(vwap_neutral, 3), 5))
        weighted_cv = close * 0.491 + vwap * 0.509
        part2 = TS_RANK(CORRELATION(weighted_cv, adv20, 5), 9)
        return SIGNEDPOWER(part1, part2) * -1

class Alpha086(Factor):
    def calculate(self, factors):
        close = factors['close']
        open_ = factors['open']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / volume
        adv20 = ADV(volume, 20)
        left = TS_RANK(CORRELATION(close, SUM(adv20, 15), 6), 20)
        right = RANK((open_ + close) - (vwap + open_))
        cond = pd.Series(left.values < right.values, index=left.index)
        return IF(cond, -1, 0)

class Alpha094(Factor):
    def calculate(self, factors):
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / volume
        adv60 = ADV(volume, 60)
        p1 = RANK(vwap - TS_MIN(vwap, 12))
        p2 = TS_RANK(CORRELATION(TS_RANK(vwap, 20), TS_RANK(adv60, 4), 18), 3)
        return SIGNEDPOWER(p1, p2) * -1

class Alpha096(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / volume
        adv60 = ADV(volume, 60)
        p1 = TS_RANK(DECAY_LINEAR(CORRELATION(RANK(vwap), RANK(volume), 4), 4), 8)
        inner_corr = CORRELATION(TS_RANK(close, 7), TS_RANK(adv60, 4), 4)
        p2 = TS_RANK(DECAY_LINEAR(TS_ARGMAX(inner_corr, 13), 14), 13)
        return MAX(p1, p2) * -1

class Alpha100(Factor):
    def calculate(self, factors):
        close = factors['close']
        high = factors['high']
        low = factors['low']
        volume = factors['volume']
        adv20 = ADV(volume, 20)
        clv = ((close - low) - (high - close)) / (high - low + 1e-10)
        clv_vol = RANK(clv * volume)
        clv_neutral = clv_vol.groupby(level='date').transform(lambda x: x - x.mean())
        clv_neutral = clv_neutral.groupby(level='date').transform(lambda x: x - x.mean())
        part1 = 1.5 * SCALE(clv_neutral)
        corr_part = CORRELATION(close, RANK(adv20), 5) - RANK(TS_ARGMIN(close, 30))
        corr_neutral = corr_part.groupby(level='date').transform(lambda x: x - x.mean())
        part2 = SCALE(corr_neutral)
        return -1 * (part1 - part2) * (volume / adv20)
```
*Lưu ý: 067/069/100 chứa `.groupby(level='date')` và 068/086 chứa `pd.Series(...values...)` — engine xử lý theo Phụ lục B0 mục 1–2.*

## Phụ lục A2 — 15 GTJA191 (verbatim từ `batch_run_gtja.py`)

```python
class GTJA002(Factor):
    def calculate(self, factors):
        close = factors['close']
        high = factors['high']
        low = factors['low']
        ad_intensity = ((close - low) - (high - close)) / (high - low)
        return -1 * DELTA(ad_intensity, 1)

class GTJA048(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        d1 = SIGN(close - DELAY(close, 1))
        d2 = SIGN(DELAY(close, 1) - DELAY(close, 2))
        d3 = SIGN(DELAY(close, 2) - DELAY(close, 3))
        sum_signs = d1 + d2 + d3
        vol_ratio = SUM(volume, 5) / (SUM(volume, 20) + 1e-8)
        return -1 * RANK(sum_signs) * vol_ratio

class GTJA054(Factor):
    def calculate(self, factors):
        close = factors['close']
        open_ = factors['open']
        body = close - open_
        std10 = STDDEV(ABS(body), 10)
        corr10 = CORRELATION(close, open_, 10)
        return -1 * RANK(std10 + body + corr10)

class GTJA069(Factor):
    def calculate(self, factors):
        open_ = factors['open']
        high = factors['high']
        low = factors['low']
        delay_open = DELAY(open_, 1)
        h_o = high - open_
        o_do = open_ - delay_open
        o_l = open_ - low
        dtm = IF(open_ <= delay_open, 0, IF(h_o > o_do, h_o, o_do))
        dbm = IF(open_ >= delay_open, 0, IF(o_l > o_do, o_l, o_do))
        sum_dtm = SUM(dtm, 20)
        sum_dbm = SUM(dbm, 20)
        diff = sum_dtm - sum_dbm
        cond_gt = IF(sum_dtm > sum_dbm, diff / (sum_dtm + 1e-8), diff / (sum_dbm + 1e-8))
        res = IF(sum_dtm == sum_dbm, 0, cond_gt)
        return res

class GTJA084(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        delay1 = DELAY(close, 1)
        res = IF(close > delay1, volume, IF(close < delay1, -volume, 0))
        return SUM(res, 20)

class GTJA112(Factor):
    def calculate(self, factors):
        close = factors['close']
        delay1 = DELAY(close, 1)
        diff = close - delay1
        up = IF(diff > 0, diff, 0)
        dw = IF(diff < 0, ABS(diff), 0)
        sum_up = SUM(up, 12)
        sum_dw = SUM(dw, 12)
        return ((sum_up - sum_dw) / (sum_up + sum_dw + 1e-8)) * 100

class GTJA116(Factor):
    def calculate(self, factors):
        close = factors['close']
        # Beta hồi quy trên trục thời gian = Slope
        return SLOPE(close, 20)

class GTJA124(Factor):
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / (volume + 1e-8)
        diff = close - vwap
        den = DECAYLINEAR(RANK(TS_MAX(close, 30)), 2)
        return diff / (den + 1e-8)

class GTJA129(Factor):
    def calculate(self, factors):
        close = factors['close']
        diff = close - DELAY(close, 1)
        down_move = IF(diff < 0, ABS(diff), 0)
        return SUM(down_move, 12)

class GTJA137(Factor):
    def calculate(self, factors):
        close = factors['close']
        open_ = factors['open']
        high = factors['high']
        low = factors['low']
        delay_c = DELAY(close, 1)
        delay_o = DELAY(open_, 1)
        num = 16 * (close - delay_c + (close - open_)/2 + delay_c - delay_o)
        max_h_c = ABS(high - delay_c)
        max_l_c = ABS(low - delay_c)
        max_hl = IF(max_h_c > max_l_c, max_h_c, max_l_c)
        den = max_hl + (max_hl / 2) + (ABS(delay_c - delay_o) / 4) + 1e-8
        return (num / den) * max_hl

class GTJA157(Factor):
    def calculate(self, factors):
        close = factors['close']
        ret = RETURNS(close, 1)
        base_delta = -1 * RANK(DELTA(close - 1, 5))
        core = TS_MIN(RANK(base_delta), 2)
        log_core = LOG(core + 1e-8)
        part_1 = IF(RANK(log_core) < 5, RANK(log_core), 5)
        part_2 = TS_RANK(DELAY(-1 * ret, 6), 5)
        return part_1 + part_2

class GTJA165(Factor):
    def calculate(self, factors):
        close = factors['close']
        ma48 = SUM(close, 48) / 48
        resid = close - ma48
        cumsum_resid = SUM(resid, 48)
        r_range = TS_MAX(cumsum_resid, 48) - TS_MIN(cumsum_resid, 48)
        s_std = STDDEV(close, 48)
        return r_range / (s_std + 1e-8)

class GTJA172(Factor):
    def calculate(self, factors):
        high = factors['high']
        low = factors['low']
        close = factors['close']
        delay_c = DELAY(close, 1)
        delay_h = DELAY(high, 1)
        delay_l = DELAY(low, 1)
        tr = IF(IF(high - low > ABS(high - delay_c), high - low, ABS(high - delay_c)) > ABS(low - delay_c),
                IF(high - low > ABS(high - delay_c), high - low, ABS(high - delay_c)), ABS(low - delay_c))
        hd = high - delay_h
        ld = delay_l - low
        dm_plus = IF((hd > 0) & (hd > ld), hd, 0)
        dm_minus = IF((ld > 0) & (ld > hd), ld, 0)
        di_plus = (SUM(dm_plus, 14) / (SUM(tr, 14) + 1e-8)) * 100
        di_minus = (SUM(dm_minus, 14) / (SUM(tr, 14) + 1e-8)) * 100
        dx = ABS(di_minus - di_plus) / (di_minus + di_plus + 1e-8) * 100
        return SUM(dx, 6) / 6

class GTJA179(Factor):
    def calculate(self, factors):
        low = factors['low']
        volume = factors['volume']
        amount = factors['amount']
        vwap = amount / (volume + 1e-8)
        part1 = RANK(CORRELATION(vwap, volume, 4))
        mean_vol50 = SUM(volume, 50) / 50
        part2 = RANK(CORRELATION(RANK(low), RANK(mean_vol50), 12))
        return part1 * part2

class GTJA183(Factor):
    def calculate(self, factors):
        close = factors['close']
        ma24 = SUM(close, 24) / 24
        resid = close - ma24
        cumsum_resid = SUM(resid, 24)
        r_range = TS_MAX(cumsum_resid, 24) - TS_MIN(cumsum_resid, 24)
        s_std = STDDEV(close, 24)
        return r_range / (s_std + 1e-8)
```
*Lưu ý: GTJA116 dùng `SLOPE` (alias `REGBETA`); GTJA124 dùng `DECAYLINEAR` (alias `DECAY_LINEAR`). GTJA172 dùng toán tử bitwise `&` trong `IF` — operator `IF`/`MAX`/`MIN` của plan phải nhận DataFrame boolean. `cumsum_resid = SUM(resid, N)` trên panel rộng = rolling-sum theo cột, đúng ý "SUMAC" gốc.*

## Phụ lục A3 — 12 Custom CF (verbatim từ `batch_run_customs_2.py`)

> Nguồn chuẩn = `batch_run_customs_2.py` (CF100–CF178). **KHÁC** phỏng đoán GTJA của subagent: CF103=pe_zscore_reversion, CF105=graham_value_recovery, CF106=panic_absorption, CF122=drawdown_reversion, CF124=spread_compression — khớp khảo sát đầu hội thoại. Input mở rộng: `amount`, `foreign_net`, `turnover` (ngoài OHLCV+pe/pb/market_cap).

```python
class CF103(Factor):  # pe_zscore_reversion — value
    def calculate(self, factors):
        pe = factors['pe']
        z = (TS_MEAN(pe, 20) - pe) / (STDDEV(pe, 20) + 1e-8)
        return RANK(z)

class CF105(Factor):  # graham_value_recovery — value
    def calculate(self, factors):
        close, high, pe, pb = factors['close'], factors['high'], factors['pe'], factors['pb']
        graham = 1.0 / (pe.clip(lower=0.01) * pb.clip(lower=0.01) + 1e-8)
        dd = TS_MAX(high, 60) / (close + 1e-8)
        return RANK(graham) * RANK(dd)

class CF106(Factor):  # panic_absorption — value
    def calculate(self, factors):
        close, pb, amount = factors['close'], factors['pb'], factors['amount']
        bp = 1.0 / (pb.clip(lower=0.01) + 1e-8)
        return RANK(bp) * RANK(-1.0 * CORRELATION(amount, close, 20))

class CF122(Factor):  # drawdown_reversion — stat_arb
    def calculate(self, factors):
        close, high = factors['close'], factors['high']
        return RANK((TS_MAX(high, 10) - close) / (close + 1e-8))

class CF124(Factor):  # spread_compression — stat_arb
    def calculate(self, factors):
        high, low = factors['high'], factors['low']
        rng = high - low
        return RANK(-1.0 * rng / (TS_MEAN(rng, 10) + 1e-8))

class CF128(Factor):  # risk_adj_drop — stat_arb
    def calculate(self, factors):
        close = factors['close']
        return RANK(-1.0 * DELTA(close, 5) / (STDDEV(close, 15) + 0.001))

class CF130(Factor):  # sector_sharpe — low_vol
    def calculate(self, factors):
        close = factors['close']
        return RANK(DELTA(close, 20) / (STDDEV(close, 20) + 0.001))

class CF132(Factor):  # low_vol_book_value — low_vol
    def calculate(self, factors):
        pb = factors['pb']
        amount, volume = factors['amount'], factors['volume']
        vwap = amount / (volume + 1e-8)
        bp = 1.0 / (pb.clip(lower=0.01) + 1e-8)
        return RANK(bp / (STDDEV(vwap, 20) + 0.001))

class CF150(Factor):  # corwin_schultz_spread — micro
    def calculate(self, factors):
        high, low = factors['high'], factors['low']
        amount, volume = factors['amount'], factors['volume']
        vwap = amount / (volume + 1e-8)
        return RANK(-1.0 * TS_MEAN(high - low, 20) / (TS_MEAN(vwap, 20) + 0.001))

class CF165(Factor):  # quarterly_reversal — sector_rot
    def calculate(self, factors):
        close = factors['close']
        return RANK(-1.0 * (close / (DELAY(close, 60) + 1e-8) - 1.0))

class CF171(Factor):  # intraday_rev_stability — reversal
    def calculate(self, factors):
        close, open_ = factors['close'], factors['open']
        gap_up = SIGN(open_ - DELAY(close, 1))
        close_down = SIGN(open_ - close)
        return RANK(SUM(gap_up * close_down, 10))

class CF177(Factor):  # price_limit_freq — hose_limit
    def calculate(self, factors):
        close = factors['close']
        ret = DELTA(close, 1) / (DELAY(close, 1) + 1e-8)
        near_ceil = SUM(IF(ret > 0.05, 1.0, 0.0), 10)
        near_floor = SUM(IF(ret < -0.05, 1.0, 0.0), 10)
        return RANK(near_floor - near_ceil)
```
*Lưu ý: 12 CF đều dùng `TS_MEAN` (alias `MEAN`). CF132/CF150 dùng `vwap = amount/volume` → vùng amount=null (quá khứ) tự thành NaN → `insufficient_history`, đúng quyết định ở Context (KHÔNG proxy). CF103/105/106/122/124/128/130/165/171/177 chỉ cần OHLCV+pe/pb → backfill IC 10 năm được ngay.*

## Phụ lục A4 — 3 Fundamental (verbatim từ `batch_run_fundamentals.py`)

```python
class Fund201(Factor):  # val_pe_rank — earnings yield
    def calculate(self, factors):
        pe = factors['pe']
        ey = 1.0 / (pe.clip(lower=0.1) + 1e-8)
        return RANK(ey)

class Fund208(Factor):  # liq_amihud — Amihud illiquidity
    def calculate(self, factors):
        close = factors['close']
        volume = factors['volume']
        ret = close / DELAY(close, 1) - 1
        dollar_vol = volume * close
        amihud = ret.abs() / (dollar_vol.clip(lower=1.0))
        amihud_avg = SUM(amihud, 20) / 20
        return -1 * RANK(amihud_avg)

class Fund212(Factor):  # cross_val_mom — Value × Momentum
    def calculate(self, factors):
        pe = factors['pe']
        close = factors['close']
        ey = 1.0 / (pe.clip(lower=0.1) + 1e-8)
        val_rank = RANK(ey)
        ret_20 = close / DELAY(close, 20) - 1
        mom_rank = RANK(ret_20)
        return val_rank * mom_rank
```
*Lưu ý: Fund208 dùng `dollar_vol = volume * close` (KHÔNG cần amount/vwap) → backfill 10 năm được, không vướng nghẽn vwap. Cả 3 Fund chỉ cần close/volume/pe → đủ lịch sử ngay sau khi enrich pe daily.*

## Phụ lục B — Operator còn thiếu cần bổ sung vào `operators.py`

Ngoài ~30 operator đã liệt kê ở thân plan, các tên sau **bắt buộc** có trong namespace `engine.py` (47 class-string dùng tới):

```python
# Alias tên (cùng nghĩa, khác cách viết giữa 4 file nguồn)
TS_MEAN     = MEAN              # CF dùng TS_MEAN
DECAYLINEAR = DECAY_LINEAR      # GTJA dùng DECAYLINEAR (không underscore)
SLOPE       = REGBETA           # GTJA116/021/147 dùng SLOPE
def ADV(volume, d):  return MEAN(volume, d)   # Alpha dùng ADV(volume, d) = avg daily volume

# IND_DEMEAN: thay cho .groupby(level='date').transform(lambda x: x - x.mean())
def IND_DEMEAN(X):   return X.sub(X.mean(axis=1), axis=0)   # demean theo hàng (mỗi ngày)
```

**Phép thay thế AST trong `engine.py` (trước `exec`):**
1. Node `Attribute/Call` khớp mẫu `<EXPR>.groupby(level='date').transform(lambda x: x - x.mean())` → thay bằng `IND_DEMEAN(<EXPR>)`.
2. Node khớp `pd.Series(<A>.values <OP> <B>.values, index=...)` → thay bằng `(<A> <OP> <B>)`.

**Input panel cần load thêm (ngoài close/open/high/low/volume/pe/pb/market_cap):**
- `amount` — `equity_trading_stats.total_value` (vwap, adv-value). Nông (13 phiên) → factor dùng tới (CF132/CF150, các Alpha vwap) chịu `insufficient_history` quá khứ.
- `foreign_net` — FII net (chỉ CF nhóm inst_flow; **không** nằm trong 12 CF đã chọn → có thể bỏ load nếu chỉ chạy 47 factor registry).
- `turnover` — chỉ CF174/Fund206-207/213 (**không** trong 47) → bỏ qua.

→ Với đúng **47 factor registry**, input thực sự cần = OHLCV + pe + pb + market_cap + **amount** (cho vwap). `foreign_net`/`turnover` KHÔNG cần (các CF/Fund dùng chúng đều ngoài tập 47).
