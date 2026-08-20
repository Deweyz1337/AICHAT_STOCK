# Thiết kế: Tab "Phân tích cơ bản 15 năm" trong CompanyDetail

**Ngày:** 2026-06-10
**Trạng thái:** Đã duyệt thiết kế, chờ review spec

## 1. Mục tiêu

Thêm một tab **"Phân tích cơ bản"** vào trang chi tiết công ty (`CompanyDetail.tsx`), hiển thị chuỗi dữ liệu tài chính ~15 năm dưới dạng các biểu đồ tự giải thích (self-contained chart cards), lấy cảm hứng từ dashboard của TurtleTrading.

Tab tập trung vào **3 trụ**:

1. **Tình trạng cổ phiếu trên thị trường** — vốn hóa, P/E, P/B, EV/EBITDA, PEG, EPS, tỷ suất cổ tức.
2. **Kết quả kinh doanh & sức khỏe tài chính** — doanh thu, lợi nhuận, FCF, biên lợi nhuận, ROE/ROA/ROIC, đòn bẩy, thanh khoản, cổ tức/payout.
3. **Hiệu quả vận hành** — DSO, DIO, payables days, cash cycle, vòng quay tài sản.

Mỗi chỉ số có thể so sánh với **giá trị trung bình ngành L3** (lấy từ `equity_ratios.icb_ratios`) khi dữ liệu ngành tồn tại.

## 2. Nguyên tắc cốt lõi

- **Data-driven, không hardcode panel theo schema.** Backend trả tất cả metric trong catalog kèm chuỗi giá trị; metric nào toàn null cho ticker đó thì lược bỏ khỏi payload. Bộ chỉ số tự thích ứng theo từng ngành L3 (vd ngành Ngân hàng hiện NIM/NPL/CASA; các ngành khác hiện biên gộp/DIO).
- **Catalog là nguồn chân lý duy nhất** (`metricCatalog.ts` ở frontend): khai báo loại chart, đơn vị, hệ số scale, decimals, nhóm trụ, ngưỡng đánh giá, cờ so ngành, key i18n.
- **Backend scale sẵn số** (ratio→%, VND→tỷ); frontend chỉ format hiển thị, không tính lại đơn vị.
- **Chọn đúng loại chart theo bản chất dữ liệu:** đại lượng tích lũy (doanh thu, lợi nhuận, vốn hóa…) → bar; tỷ lệ/trạng thái (biên, ROE, D/E, số ngày…) → line; dòng tiền (FCF) → bar có trục 0 cho giá trị âm/dương.

## 3. Nguồn dữ liệu (đã xác minh)

| Nguồn | Schema.table | Dùng cho |
|---|---|---|
| Chỉ số công ty | `equity_ratios.stock_ratios` | Hầu hết metric, 16 năm (2010–2025) annual + quarter |
| Chỉ số ngành L3 | `equity_ratios.icb_ratios` | So sánh ngành (36 ngành L3, cùng dải năm, key year/period/frequency) |
| Báo cáo LCTT | `equity_core.stock_statements` | FCF = `cfa18` (CFO) + `cfa23` (capex), cash_flow annual 2011–2025 |
| Cổ tức tiền mặt | `tradingweb_events.corporate_action_normalized` | DPS & payout (action_type='cash_dividend', `cash_amount_vnd` = đồng/cp) |
| ICB lookup | `equity_core.stock_profile` + `equity_core.icb_industry` | Tra L3 code từ icb_code path |

**Lưu ý dữ liệu:**
- `icb_ratios` chỉ tính ở **cấp L3** (icb_code 4 ký tự). L3 code = **segment thứ 3** của `icb_code_path` (path dạng `L1/L2/L3/L4`, vd `2000/2700/2750/2757` → L3 = `2750`).
- `icb_ratios` **không có** cột `car`, `cash_ratio`, `quick_ratio`, `interest_coverage`, `financial_leverage`, `peg`, `fa_turnover`, `cash_cycle`, `payables_days` → các metric này không so ngành được.
- Trong 36 ngành L3, chỉ ngành **Ngân hàng (8350)** có NIM/NPL/CASA non-null; còn lại dùng bộ corporate.
- `cfa23` theo phương pháp trực tiếp (gộp cả đầu tư vào đơn vị khác) → FCF là xấp xỉ hợp lý, đã đối chiếu khớp pattern reference của VEA.

## 4. Kiến trúc & luồng dữ liệu

```
CompanyDetail (ticker, icb_code/path đã có sẵn)
  └─ Tab "Phân tích cơ bản"
       └─ useFundamentalAnalysis(ticker, freq)   ← React Query hook
            └─ GET /api/companies/{ticker}/fundamental/?freq=annual
                 backend: fetch_fundamental_analysis(ticker, freq)
                   1. tra icb_code → L3 code (segment thứ 3 của path)
                   2. CTE JOIN theo year:
                        stock_ratios (công ty) + icb_ratios (ngành L3)
                        + stock_statements (CFO cfa18, capex cfa23)
                        + corporate_action_normalized (Σ cash_amount_vnd/năm)
                   3. tính phái sinh: fcf, dps, payout, cash_cycle
                   4. scale theo catalog, lược bỏ metric toàn-null
                   5. trả payload contract (mục 7)
```

**Tách module rõ ràng:**

- *Backend:* `fetch_fundamental_analysis()` + builder response thuần (test được không cần DB như các hàm hiện có trong queries.py).
- *Frontend:* `metricCatalog.ts` (config) · `useFundamentalAnalysis` (hook) · `<FundamentalTab>` (container) · `<FundamentalChartCard>` (1 panel) · `<MetricChart>` (recharts bar/line).

## 5. Metric Catalog

Cấu trúc một metric định nghĩa ở frontend (`lib/screener/metricCatalog.ts`):

```ts
type Pillar = 'market' | 'business' | 'operations';
type ChartKind = 'bar' | 'line';
type Unit = 'tyVND' | 'pct' | 'lan' | 'ngay' | 'VND_CP' | 'trieuCP';
type SchemaScope = 'all' | 'corporate' | 'banking';

interface MetricDef {
  key: string;                 // 'revenue', 'roe', 'dso'...
  pillar: Pillar;
  chart: ChartKind;
  unit: Unit;
  decimals: number;
  compareIndustry: boolean;    // có vẽ đường ngành chồng lên không
  schemaScope: SchemaScope;    // bộ chỉ số nào áp dụng
  thresholds?: {               // tô màu điểm/cột theo ngưỡng
    good?: number; ok?: number; bad?: number;
    dir: 'high' | 'low';       // 'high' = cao tốt, 'low' = thấp tốt
  };
  showCagr: boolean;           // metric "khối lượng" mới tính CAGR
  labelKey: string;            // key i18n cho tên panel
  noteKey: string;             // key i18n cho câu diễn giải ngưỡng
}
```

Lưu ý: việc scale (vd ratio→%, VND→tỷ) thực hiện ở **backend** theo bảng metric tương ứng; `unit`/`decimals` ở catalog chỉ phục vụ hiển thị. Backend giữ một bảng map song song (key → cột nguồn + scale) để build SQL.

### 5.1 Danh sách metric — bộ corporate

**Trụ 1 — Tình trạng thị trường (`market`):**

| key | chart | nguồn | scale | so ngành | CAGR |
|---|---|---|---|---|---|
| market_cap | bar | stock_ratios.market_cap | ÷1e9 | – | ✓ |
| pe | line | stock_ratios.pe | – | ✓ icb_ratios.pe | – |
| pb | line | stock_ratios.pb | – | ✓ icb_ratios.pb | – |
| ev_ebitda | line | stock_ratios.ev_ebitda | – | ✓ icb_ratios.ev_ebitda | – |
| peg | line | stock_ratios.peg | – | – | – |
| eps | bar | stock_ratios.eps | – | – | ✓ |
| dividend_yield | bar | cash_dividend_yield TTM | – | – | – |

**Trụ 2 — Kết quả KD & sức khỏe (`business`):**

| key | chart | nguồn | scale | so ngành | CAGR |
|---|---|---|---|---|---|
| revenue | bar | stock_ratios.revenue | ÷1e9 | – | ✓ |
| net_income | bar | stock_ratios.net_income | ÷1e9 | – | ✓ |
| fcf | bar | stock_statements cfa18+cfa23 | ÷1e9 | – | – |
| revenue_growth | line | stock_ratios.revenue_growth | ×100 | ✓ | – |
| gross_margin | line | stock_ratios.gross_margin | ×100 | ✓ | – |
| ebit_margin | line | stock_ratios.ebit_margin | ×100 | ✓ | – |
| net_margin | line | stock_ratios.net_margin | ×100 | ✓ | – |
| roe | line | stock_ratios.roe | ×100 | ✓ | – |
| roa | line | stock_ratios.roa | ×100 | ✓ | – |
| roic | line | stock_ratios.roic | ×100 | ✓ icb_ratios.roic | – |
| interest_coverage | line | stock_ratios.interest_coverage | – | – | – |
| debt_equity | line | stock_ratios.debt_equity | – | ✓ | – |
| financial_leverage | line | stock_ratios.financial_leverage | – | – | – |
| current_ratio | line | stock_ratios.current_ratio | – | ✓ | – |
| quick_ratio | line | stock_ratios.quick_ratio | – | – | – |
| equity | bar | stock_ratios.equity | ÷1e9 | – | ✓ |
| shares_out | bar | stock_ratios.shares_out | ÷1e6 | – | ✓ |
| dividend_per_share | bar | corporate_action_normalized Σ | – | – | – |
| payout_ratio | bar | DPS×shares_out / net_income | ×100 | – | – |

**Trụ 3 — Hiệu quả vận hành (`operations`):**

| key | chart | nguồn | scale | so ngành | CAGR |
|---|---|---|---|---|---|
| receivables_days (DSO) | line | stock_ratios.receivables_days | – | ✓ | – |
| inventory_days (DIO) | line | stock_ratios.inventory_days | – | ✓ | – |
| payables_days | line | stock_ratios.payables_days | – | – | – |
| cash_cycle | line | dso + dio − payables_days | – | – | – |
| asset_turnover | line | stock_ratios.asset_turnover | – | ✓ | – |
| fa_turnover | line | stock_ratios.fa_turnover | – | – | – |

### 5.2 Danh sách metric — bộ banking (L3 = 8350)

Thay nhóm biên lợi nhuận & vận hành bằng:

| key | chart | nguồn | scale | so ngành |
|---|---|---|---|---|
| nim | line | stock_ratios.nim | ×100 | ✓ icb_ratios.nim |
| npl_ratio | line | stock_ratios.npl_ratio | ×100 | ✓ icb_ratios.npl_ratio |
| casa | line | stock_ratios.casa | ×100 | ✓ icb_ratios.casa |
| cost_to_income | line | stock_ratios.cost_to_income | ×100 | ✓ icb_ratios.cost_to_income |
| loan_deposit | line | stock_ratios.loan_deposit | – | ✓ icb_ratios.loan_deposit |
| credit_growth | line | stock_ratios.credit_growth | ×100 | ✓ icb_ratios.credit_growth |
| car | line | stock_ratios.car | ×100 | – |

Các metric chung (market_cap, pe, pb, roe, roa, revenue, net_income, eps, dividend_yield, equity, shares_out, dividend_per_share, payout_ratio) vẫn áp dụng cho banking (`schemaScope: 'all'`).

## 6. Component & trình bày trực quan

```
<FundamentalTab ticker icbCode />
  ├─ header: "Phân tích cơ bản 15 năm" + dòng tóm tắt ngành L3
  ├─ toggle "Hiện đường ngành" (1 switch chung cấp tab)
  ├─ pillar section × 3 (Thị trường / Kết quả KD / Vận hành)
  │    └─ grid 2 cột (max-lg: 1 cột)
  │         └─ <FundamentalChartCard metric data showIndustry />
  │              ├─ tiêu đề đánh số + tên chỉ số
  │              ├─ <MetricChart>
  │              ├─ "Mới nhất: X · CAGR N năm: Y%"
  │              └─ câu diễn giải ngưỡng (i18n)
  └─ loading skeleton / empty state
```

**`<MetricChart>` — recharts:**
- `bar` → `<BarChart>`; FCF dùng bar có giá trị âm/dương quanh trục 0.
- `line` → `<LineChart>`.
- Khi `compareIndustry` và `showIndustry`: vẽ **đường ngành dashed màu mờ** chồng lên series công ty.
- Năm dự phóng (nếu có): màu mờ + nét đứt phân tách.

**Cải tiến so với reference:**
1. **Màu theo ngưỡng:** điểm/cột vi phạm ngưỡng `bad` → đỏ, `good` → xanh (lấy từ `thresholds`).
2. **Trục thời gian gọn:** rút nhãn năm hoặc thưa mốc khi ≥12 năm.
3. **Tooltip thống nhất:** "Năm Y · Công ty: X · Ngành: Z" khi có so sánh.
4. **Đơn vị trên trục Y**, format số theo locale (dùng `formatNumber` sẵn có).

**Tái sử dụng:** màu/đơn vị dùng token theme (`--term-up`, `--term-down`, `--primary`); nhãn i18n cắm vào `translations.ts`. Card tự chứa, không phụ thuộc state ngoài ngoài props.

**Tương tác phase 1 (tối giản, YAGNI):** hover tooltip + toggle ẩn/hiện đường ngành. Không zoom/brush/export. Toggle quý/năm để phase 2.

## 7. Backend API & contract

**Endpoint:** `GET /api/companies/{ticker}/fundamental/?freq=annual`
- `freq`: `annual` (mặc định) | `quarter`. Phase 1 mặc định annual.
- View mỏng `FundamentalAnalysisView` (APIView), decorate `@cached_view('fundamental', TTL_FUNDAMENTAL, key_args=['ticker'])`.
- Thêm `TTL_FUNDAMENTAL = 6 * 60 * 60` vào `cache.py`.

**Response shape:**

```jsonc
{
  "ticker": "VEA",
  "frequency": "annual",
  "schema": "corporate",          // 'corporate' | 'banking' — gợi ý bộ catalog
  "industry": {
    "l3_code": "2750",
    "l3_name": "Công nghiệp nặng",
    "l3_name_en": "...", "l3_name_cn": "...", "l3_name_tw": "..."
  },
  "years": [2011, 2012, ..., 2025],
  "metrics": {
    "roe":     { "company": [14.5, ...], "industry": [21.1, ...], "latest": 26.44, "cagr": null },
    "revenue": { "company": [6800, ...], "industry": null,        "latest": 4466, "cagr": -3.2 },
    "fcf":     { "company": [-784, ...], "industry": null,        "latest": -83,  "cagr": null }
    // ... chỉ những metric có ít nhất 1 giá trị non-null
  }
}
```

**Nguyên tắc contract:**
- Mỗi metric: `company`/`industry` là mảng **đồng độ dài với `years`** (null cho năm thiếu) → frontend zip thẳng.
- `industry: null` khi metric không so ngành được.
- Backend **đã scale sẵn** theo bảng metric. `latest` = giá trị mới nhất non-null. `cagr` = tăng trưởng kép N năm, chỉ cho metric `showCagr`, ngược lại null.
- **Lược bỏ** metric toàn-null khỏi `metrics` để payload gọn.
- `schema` suy từ L3 code (8350 → banking, còn lại → corporate); frontend dùng để chọn tập catalog, nhưng quyết định ẩn/hiện cuối cùng vẫn theo metric có mặt trong payload.

**Hiệu năng & an toàn:** `SET statement_timeout`; `LEFT JOIN` theo year; React Query `staleTime` 6h. Tham số `ticker` upper-case hóa, `freq` whitelist (`annual`/`quarter`).

## 8. File sẽ tạo / sửa

**Backend:**
- `clawdata/queries.py` — `FundamentalParams` dataclass + `fetch_fundamental_analysis()` + builder response + bảng map metric→cột/scale.
- `clawdata/views.py` — `FundamentalAnalysisView` (APIView) + decorator cache.
- `clawdata/cache.py` — thêm `TTL_FUNDAMENTAL`.
- `clawdata/urls.py` — route `companies/<str:ticker>/fundamental/`.
- `clawdata/tests.py` — test SQL-construction + builder shape.

**Frontend:**
- `lib/screener/metricCatalog.ts` *(mới)* — catalog metric (nguồn chân lý).
- `lib/hooks/useFundamentalAnalysis.ts` *(mới)* — React Query hook + types.
- `components/company/FundamentalTab.tsx` *(mới)* — container.
- `components/company/FundamentalChartCard.tsx` *(mới)* — 1 panel.
- `components/company/MetricChart.tsx` *(mới)* — recharts bar/line.
- `pages/CompanyDetail.tsx` — đăng ký tab mới.
- `lib/i18n/translations.ts` — key nhãn + câu diễn giải ngưỡng (vi/en/cn/tw).

## 9. Testing

- **Backend:** theo pattern `tests.py` hiện có (SimpleTestCase, không cần DB) — assert SQL chứa đúng CTE/cột, builder trả contract đúng (mảng đồng độ dài years, null cho năm thiếu), tính đúng `fcf`/`payout`/`cash_cycle` từ input giả, lược bỏ metric toàn-null.
- **Frontend:** `tsc -b` + `vite build` pass; test catalog (mỗi metric có labelKey/unit hợp lệ, key trùng nhau bị bắt); test hàm format/scale.
- **Verify thủ công (VEA):** đối chiếu revenue, roe, fcf, payout với reference TurtleTrading.

## 10. Phạm vi & quyết định chốt

**Trong phase 1:**
- Bộ corporate + banking, data-driven theo L3 (lọc metric non-null).
- Tất cả metric đã liệt kê mục 5.1 & 5.2, gồm FCF, payout_ratio, dividend_per_share, ROIC, EBIT margin, cash_cycle, quick_ratio, financial_leverage, PEG, fa_turnover, payables_days — **đã xác minh nguồn**.
- So sánh ngành cấp L3 bằng đường dashed mờ.
- Backend scale sẵn; frontend chỉ format. Lược bỏ metric toàn-null.

**Ngoài phase 1 (để sau):**
- Tối ưu panel riêng cho securities/insurance (sẽ tự hiện theo dữ liệu non-null nhưng chưa tinh chỉnh nhóm/ngưỡng).
- Toggle quý/năm, zoom/brush, export ảnh.
- Năm dự phóng (forecast) — chỉ chuẩn bị chỗ trong visual, chưa có nguồn forecast.

**Rủi ro đã biết:**
- FCF dùng `cfa23` trực tiếp (gộp đầu tư đơn vị khác) → xấp xỉ; chấp nhận cho phase 1.
- payout_ratio gom cổ tức theo `exright_date` năm → có thể lệch nhẹ ở năm có nhiều đợt chi trả; đối chiếu reference cho thấy sai số chấp nhận được.
- Một số ngành L3 có ít doanh nghiệp → giá trị trung bình ngành nhiễu; vẫn hiển thị nhưng là dữ liệu thật từ `icb_ratios`.




