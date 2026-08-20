# Market Tab Trading Columns Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Trên tab Thị trường (`MarketPage`), default view bỏ các cột chỉ số tài chính (P/E, P/B, ROE, ROA) và thay bằng các cột dữ liệu giao dịch quen thuộc với nhà đầu tư Trung Quốc: 成交额 (Trade Value), 换手率 (Turnover Rate), 自由流通换手率 (Free-Float Turnover Rate), 振幅 (Amplitude), 5日涨跌 (5-Day Change). Người dùng vẫn có thể bật lại P/E·P/B·ROE·ROA qua **column picker** — preference được persist vào `localStorage` riêng cho desktop và mobile. Screener page giữ nguyên — đó là chỗ phân tích cơ bản.

**Architecture:** Phần lớn data đã có sẵn trong các nguồn đang JOIN của endpoint `/api/v1/stocks/overview/`:
- `market_daily.equity_trading_stats` (alias `ets`) — `total_value`, `pct_price_change`, `total_volume`
- `market_daily.valuation_snapshot` (alias `val`) — `outstanding_shares`, `free_float`
- `market_daily.price_history` (alias `ph`) — OHLC

Phase 1 mở rộng SQL SELECT thêm 4 trường (`ets.total_value`, `ph.high_price`, `ph.low_price`, `ph.close_price`) và tính turnover/amplitude trong `_adapt_stock_row`. 5-Day change cần thêm CTE (lateral lookup giống `price_change_data` đã có sẵn). Frontend cập nhật `Stock` interface, `columnToApiField`, render branches trong `StockTable`, column list cộng column picker trong `MarketPage`, và mobile-responsive layout.

**Tech Stack:** Django + psycopg (raw SQL), DRF APIView, React 19 + TypeScript, Tailwind v4, react-window virtualization, Zustand for column-preference persistence.

**Spec:** none — small UX-driven addition; design decisions documented inline.

---

## UX Decisions

### Default columns (left → right)

The default view mirrors 同花顺 / 东方财富 layout — identification first, then trading data, no fundamentals:

```
[#] [Mã] [Công ty] [Sàn] [1D] [5D] [振幅] [KL] [成交额] [换手率] [自由换手] [Vốn hóa]
```

Removed from default: P/E, P/B, ROE, ROA. They remain available in the column picker for users who want to mix-in fundamentals.

### Column picker

A "Cột" (Columns / 列) button sits at the top-right of the table, next to the existing index/exchange/ICB filters:

- Click → dropdown panel listing all columns with a checkbox.
- Checking/unchecking immediately re-renders the table.
- Frozen columns (#, ticker, company) are listed but their checkbox is disabled — they can't be hidden.
- A "Đặt lại mặc định / Reset" link at the bottom restores the default visibility set.
- The whole panel is keyboard-navigable (focus ring, Esc to close, click-outside to close — same pattern as `IndexDropdown` in `MarketPage.tsx:144-191`).

User preference persists in `localStorage` under `tradingweb-market-columns` (separate from Screener — those are different views). Stored as a `string[]` of visible column IDs. On load, if storage entry exists and is a non-empty subset of the registry, apply it; otherwise fall back to default.

### Mobile design (< 768px)

The mobile experience needs explicit thought because we're adding 5 columns to an already wide table.

**Approach:** stay with the same horizontal-scroll table (don't introduce a card layout — that diverges from desktop and breaks the 同花顺 mental model). Mitigations:

1. **Tighter mobile column defaults.** On `< 768px`, the default visible set drops to: `[#] [Mã] [Công ty] [1D] [5D] [振幅] [换手率] [自由换手] [Vốn hóa]`. The column picker still lets users add the rest. We detect viewport via a `useIsMobile()` hook (matches `(max-width: 767px)`); the default is computed at first mount and stored under `tradingweb-market-columns-mobile` to keep desktop and mobile preferences independent.
2. **Sticky frozen columns.** Already supported in `StockTable.tsx` (frozen offset code at line 460). Confirm `[#] [Mã] [Công ty]` stay sticky on mobile so the user always has the row label while scrolling horizontally.
3. **Column picker as full-width sheet on mobile.** Below `768px`, the picker dropdown becomes a bottom sheet (full-width, slides up) rather than a small dropdown — easier to tap. Same component, conditional class.
4. **Reduced cell padding.** On `< 768px` use `px-1.5` instead of `px-2` for cell content (tweak in `StockTable.tsx:629`); shaves ~32px across 8 columns and reduces horizontal scroll.
5. **Header gestures.** Don't add anything special — relying on native horizontal swipe of the table area is fine. The toolbar above (index dropdown, ICB, exchange chips) already wraps to multiple lines via `flex-wrap` (line 143 in `MarketPage.tsx`).
6. **Compact density auto on mobile.** `StockTable` already accepts `density="compact"` and `MarketPage` passes that. Verify row height (28px in compact, line 297) is comfortable on mobile or bump to 32px conditionally.

The toolbar's index/ICB/exchange controls already wrap reasonably on mobile; the column-picker button slots into the same wrap-row.

---

## Scope

In scope:

- Backend `/api/v1/stocks/overview/` adds 5 fields per stock row: `trade_value`, `turnover_rate`, `free_float_turnover_rate`, `amplitude`, `change_5d`.
- Backend bug fix: `free_float_shares` field currently mapped from `outstanding_shares` — split into two correct fields (`outstanding_shares`, `free_float_shares`).
- Frontend `MarketPage` default column set: trading-focused, no `pe`/`pb`/`roe`/`roa`. All 4 fundamentals available via column picker.
- Frontend column-picker UI on `MarketPage` with desktop dropdown + mobile bottom-sheet behavior.
- Persisted column visibility in `localStorage` keyed by viewport (desktop vs mobile).
- Mobile-responsive defaults (8 columns visible) and adjusted cell padding/density.
- `StockTable` adds render branches + sort field mapping for the new columns.
- i18n labels (vi/en/cn/tw) for new columns + the column picker.
- Color: amplitude neutral; 5D change red-up/green-down per Chinese convention.

Out of scope (deferred):

- Volume ratio (量比) — needs intraday data not yet exposed by canonical DB.
- 20-day / 60-day change — defer to a follow-up plan.
- Screener page column changes — financial ratios stay there for filtering.
- Drag-to-reorder columns — checkbox visibility only for Phase 1.
- Sortable on the new computed columns where the underlying SQL alias is non-trivial (turnover, amplitude). For now we only add server-side ORDER BY for `trade_value` and `change_5d` (cheap to alias); turnover/amplitude sort client-side only.

Completion definition:

- `GET /api/v1/stocks/overview/` response rows include the 5 new fields plus the corrected `free_float_shares` / `outstanding_shares` split.
- `MarketPage` default view shows trading-focused columns; PE/PB/ROE/ROA are toggleable via the picker.
- `localStorage` persistence works: refresh the page after toggling columns, the choice survives.
- Mobile: at viewport `< 768px`, default reduces to 8 columns; column picker opens as a bottom sheet; sticky frozen columns work during horizontal scroll.
- Backend tests pass (`backend/clawdata/tests.py`).
- Frontend build succeeds (`npm run build`).
- Manual smoke on desktop AND a mobile viewport (DevTools 375×812 iPhone preset).

---

## File Structure

**Backend:**

- Modify: `backend/clawdata/queries.py`
  - Extend `data_sql` SELECT in `_build_stock_overview_sql_parts` (~line 836).
  - Extend `_adapt_stock_row` (~line 1727) to compute and emit 5 new fields + fix the free-float labeling bug.
  - Add `change_5d` CTE following the existing `price_change_data` pattern (~line 651), unconditional.
  - Add `'trade_value'` and `'change_5d'` to `ORDERING_COLUMNS` (~line 243).
- Modify: `backend/clawdata/tests.py` — add `MarketTabTradingColumnsTests`.

**Frontend:**

- Modify: `frontend/src/types/stock.ts` — add new fields to `Stock` interface.
- Modify: `frontend/src/components/screener/StockTable.tsx` — types, mappings, render branches, mobile padding.
- Modify: `frontend/src/pages/MarketPage.tsx` — column registry + default visibility + column-picker UI + mobile responsive defaults.
- Create: `frontend/src/lib/hooks/useIsMobile.ts` — viewport detection hook (`matchMedia('(max-width: 767px)')`).
- Create: `frontend/src/components/screener/ColumnPickerDropdown.tsx` — reusable column picker component (desktop dropdown + mobile bottom-sheet).
- Modify: `frontend/src/lib/i18n/translations.ts` — add ~14 entries (5 labels + 5 tooltips for trading columns + 4 entries for column picker UI).

**Note on git:** Make focused commits per task; `git add` only the listed files for that task.

---

## Data Contract

### New API fields on `/api/v1/stocks/overview/` rows

```json
{
  "ticker": "ACB",
  // ...existing fields...
  "outstanding_shares": 4470000000,
  "free_float_shares": 2235000000,
  "trade_value": 1234500000000,
  "turnover_rate": 0.0125,
  "free_float_turnover_rate": 0.025,
  "amplitude": 0.0234,
  "change_5d": 0.0312
}
```

Field semantics:

- `outstanding_shares`: total shares outstanding from `valuation_snapshot.outstanding_shares` (CURRENTLY mislabeled as `free_float_shares` — Task 1 fixes this).
- `free_float_shares`: free-float shares from `valuation_snapshot.free_float`.
- `trade_value`: today's match value in VND from `equity_trading_stats.total_value`.
- `turnover_rate`: `volume / outstanding_shares` (fraction; multiply by 100 for percent display). Returns `null` if `outstanding_shares` is null or zero.
- `free_float_turnover_rate`: `volume / free_float_shares` (fraction). Returns `null` when free-float is missing.
- `amplitude`: `(high − low) / prev_close` (fraction). Returns `null` when any of high/low/close/`pct_price_change` is missing.
- `change_5d`: percent change vs. close 5 trading days ago, expressed as fraction (matches existing `change_1d` semantic).

Convention: `change_*` and the new ratio fields are returned as fractions (0.0125 = 1.25%) to match existing `change_1d` behavior, so `formatPercent` (which multiplies by 100) works without changes.

### Frontend column registry

Single source of truth in `MarketPage.tsx`. Each entry:

```ts
type ColumnDef = {
  id: string;
  labelKey: string;          // i18n key for header
  tooltipKey: string;        // i18n key for header tooltip
  align: "left" | "right" | "center";
  frozen?: boolean;
  defaultVisible: { desktop: boolean; mobile: boolean };
};
```

Default visibility table:

| Column ID            | Desktop | Mobile | Notes                              |
|----------------------|---------|--------|------------------------------------|
| `index`              | ✅      | ✅     | frozen                             |
| `ticker`             | ✅      | ✅     | frozen                             |
| `company`            | ✅      | ✅     | frozen                             |
| `exchange`           | ✅      | ❌     | hidden on mobile to save width     |
| `sector`             | ✅      | ❌     | hidden on mobile                   |
| `change1d`           | ✅      | ✅     |                                    |
| `change5d`           | ✅      | ✅     |                                    |
| `amplitude`          | ✅      | ✅     |                                    |
| `volume`             | ✅      | ❌     |                                    |
| `tradeValue`         | ✅      | ❌     |                                    |
| `turnoverRate`       | ✅      | ✅     |                                    |
| `freeFloatTurnover`  | ✅      | ❌     |                                    |
| `marketCap`          | ✅      | ✅     |                                    |
| `pe`                 | ❌      | ❌     | available via picker               |
| `pb`                 | ❌      | ❌     | available via picker               |
| `roe`                | ❌      | ❌     | available via picker               |
| `roa`                | ❌      | ❌     | available via picker               |

---

## Task 1: Backend — fix free-float labeling and emit `trade_value`, `outstanding_shares` ✅

> **Status:** Complete (2026-06-16). Tests `test_adapt_stock_row_splits_outstanding_and_free_float_shares` and `test_adapt_stock_row_emits_trade_value` added to `MarketTabTradingColumnsTests` and pass. Full clawdata suite has 1 unrelated pre-existing failure (`HealthScoringProfileTests.test_banking_leverage_weight_is_highest` — not touched by this task).

The current `_adapt_stock_row` mislabels `outstanding_shares` as `free_float_shares`. Fix that and add `total_value` from `equity_trading_stats`.

**Files:** `backend/clawdata/queries.py`, `backend/clawdata/tests.py`

- [x] **Step 1: Failing test** in `backend/clawdata/tests.py`:

```python
class MarketTabTradingColumnsTests(SimpleTestCase):
    def test_adapt_stock_row_splits_outstanding_and_free_float_shares(self):
        from clawdata.queries import _adapt_stock_row
        row = {
            'symbol': 'ACB', 'organ_short_name': 'ACB', 'exchange': 'HOSE',
            'free_float': 2_235_000_000,
            'outstanding_shares': 4_470_000_000,
            'volume': 62_010_000,
        }
        out = _adapt_stock_row(row)
        assert out['outstanding_shares'] == 4_470_000_000
        assert out['free_float_shares'] == 2_235_000_000

    def test_adapt_stock_row_emits_trade_value(self):
        from clawdata.queries import _adapt_stock_row
        row = {
            'symbol': 'ACB', 'organ_short_name': 'ACB', 'exchange': 'HOSE',
            'trade_value': 1_234_500_000_000,
        }
        out = _adapt_stock_row(row)
        assert out['trade_value'] == 1_234_500_000_000.0
```

- [ ] **Step 2: Run test — verify it fails:**

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py test clawdata.tests.MarketTabTradingColumnsTests -v2
```

- [ ] **Step 3: Implementation**

1. In `data_sql` SELECT (~line 836), add `ets.total_value AS trade_value,` after `dy.dividend_yield,` and before `val.free_float,`.

2. In `_adapt_stock_row` (~line 1727), replace:

   ```python
   'free_float': _number_to_string(row.get('free_float')),
   'free_float_shares': _number_to_int(row.get('outstanding_shares')),
   ```

   with:

   ```python
   'free_float': _number_to_string(row.get('free_float')),
   'outstanding_shares': _number_to_int(row.get('outstanding_shares')),
   'free_float_shares': _number_to_int(row.get('free_float')),
   'trade_value': _number_to_float(row.get('trade_value')),
   ```

- [ ] **Step 4: Re-run test — should pass.**

- [ ] **Step 5: Smoke-check the live endpoint**

```powershell
curl http://127.0.0.1:8000/api/v1/stocks/overview/?limit=5 | python -m json.tool
```

Expect each row to have `trade_value`, `outstanding_shares`, and `free_float_shares` (the latter two should be different numbers).

---

## Task 2: Backend — compute `turnover_rate`, `free_float_turnover_rate`, `amplitude` ✅ DONE

**Files:** `backend/clawdata/queries.py`, `backend/clawdata/tests.py`

**Implementation notes:**
- Added 4 tests covering happy paths (turnover math, amplitude math), null-input fallback, and missing-shares fallback.
- Added `ph.high_price`, `ph.low_price`, `ph.close_price` to the `data_sql` SELECT.
- Added module-level helpers `_safe_div` and `_compute_amplitude`.
- Wired the 3 new fields into `_adapt_stock_row` after `trade_value`.
- All 6 `MarketTabTradingColumnsTests` pass.

- [x] **Step 1: Failing test** — append to `MarketTabTradingColumnsTests`:

```python
def test_adapt_stock_row_computes_turnover_rates(self):
    from clawdata.queries import _adapt_stock_row
    row = {
        'symbol': 'ACB', 'organ_short_name': 'ACB', 'exchange': 'HOSE',
        'volume': 100_000_000,
        'outstanding_shares': 4_000_000_000,
        'free_float': 2_000_000_000,
    }
    out = _adapt_stock_row(row)
    assert abs(out['turnover_rate'] - 0.025) < 1e-9
    assert abs(out['free_float_turnover_rate'] - 0.05) < 1e-9

def test_adapt_stock_row_returns_null_turnover_when_shares_missing(self):
    from clawdata.queries import _adapt_stock_row
    row = {'symbol': 'XYZ', 'organ_short_name': 'XYZ', 'exchange': 'HOSE',
           'volume': 100_000, 'outstanding_shares': None, 'free_float': None}
    out = _adapt_stock_row(row)
    assert out['turnover_rate'] is None
    assert out['free_float_turnover_rate'] is None

def test_adapt_stock_row_computes_amplitude(self):
    from clawdata.queries import _adapt_stock_row
    # close=100, prev_close=99 (pct=1/99), high=101, low=98 → amp=(3/99)
    row = {
        'symbol': 'ACB', 'organ_short_name': 'ACB', 'exchange': 'HOSE',
        'high_price': 101.0, 'low_price': 98.0, 'close_price': 100.0,
        'pct_price_change': 1.0 / 99,
    }
    out = _adapt_stock_row(row)
    assert abs(out['amplitude'] - (3.0 / 99)) < 1e-6

def test_adapt_stock_row_amplitude_null_when_missing_inputs(self):
    from clawdata.queries import _adapt_stock_row
    row = {'symbol': 'X', 'organ_short_name': 'X', 'exchange': 'HOSE',
           'high_price': None, 'low_price': None, 'close_price': None, 'pct_price_change': None}
    out = _adapt_stock_row(row)
    assert out['amplitude'] is None
```

- [x] **Step 2: Run test — verify it fails.**

- [x] **Step 3: Implementation**

1. Extend `data_sql` SELECT (~line 836) — add `ph.high_price`, `ph.low_price`, `ph.close_price` (the JOIN to `ph` already exists at line 825).

2. Add helper near `_adapt_stock_row`:

   ```python
   def _safe_div(num: Any, den: Any) -> float | None:
       n, d = _number_to_float(num), _number_to_float(den)
       if n is None or d is None or d == 0:
           return None
       return n / d
   ```

3. In `_adapt_stock_row`, after the `'trade_value'` line:

   ```python
   'turnover_rate': _safe_div(row.get('volume'), row.get('outstanding_shares')),
   'free_float_turnover_rate': _safe_div(row.get('volume'), row.get('free_float')),
   'amplitude': _compute_amplitude(row),
   ```

4. Add helper:

   ```python
   def _compute_amplitude(row: dict[str, Any]) -> float | None:
       high = _number_to_float(row.get('high_price'))
       low = _number_to_float(row.get('low_price'))
       close = _number_to_float(row.get('close_price'))
       pct = _number_to_float(row.get('pct_price_change'))
       if high is None or low is None or close is None or pct is None:
           return None
       prev_close = close / (1 + pct) if (1 + pct) != 0 else None
       if prev_close is None or prev_close == 0:
           return None
       return (high - low) / prev_close
   ```

- [ ] **Step 4: Re-run test — should pass.**

---

## Task 3: Backend — add `change_5d` CTE + ordering ✅ DONE (2026-06-16)

**Implementation notes:**
- Added `change_5d_data` CTE inside `base_ctes` (queries.py:634) with lateral lookup over `interval '7 days'`
- Added `LEFT JOIN change_5d_data c5 ON c5.symbol = sp.symbol` in `from_sql`
- Added `c5.change_5d` to data_sql SELECT
- Added `'trade_value': 'ets.total_value'` and `'change_5d': 'c5.change_5d'` to `ORDERING_COLUMNS`
- Added `'change_5d': _number_to_float(row.get('change_5d'))` to `_adapt_stock_row`
- 9/9 tests pass; no regressions

**Files:** `backend/clawdata/queries.py`, `backend/clawdata/tests.py`

- [ ] **Step 1: Failing test:**

```python
def test_change_5d_cte_present_in_data_sql(self):
    from clawdata.queries import _build_stock_overview_sql_parts, StockOverviewParams
    parts = _build_stock_overview_sql_parts(StockOverviewParams())
    assert 'change_5d_data' in parts['data_sql']
    assert 'change_5d' in parts['data_sql']

def test_ordering_supports_trade_value_and_change_5d(self):
    from clawdata.queries import ORDERING_COLUMNS
    assert 'trade_value' in ORDERING_COLUMNS
    assert 'change_5d' in ORDERING_COLUMNS
```

- [ ] **Step 2: Run — verify it fails.**

- [ ] **Step 3: Implementation**

1. Append to `base_ctes` in `_build_stock_overview_sql_parts`:

   ```sql
   ,
   change_5d_data AS (
       SELECT
           ph_now.symbol,
           CASE WHEN ph_past.close_price > 0 THEN
               (ph_now.close_price - ph_past.close_price) / ph_past.close_price
           ELSE NULL END AS change_5d
       FROM (
           SELECT DISTINCT ON (symbol) symbol, close_price
           FROM market_daily.price_history
           WHERE trading_date <= (SELECT trading_date FROM latest_trading_date)
           ORDER BY symbol, trading_date DESC
       ) ph_now
       LEFT JOIN LATERAL (
           SELECT close_price
           FROM market_daily.price_history ph2
           WHERE ph2.symbol = ph_now.symbol
             AND ph2.trading_date <= (SELECT trading_date - interval '7 days' FROM latest_trading_date)
           ORDER BY ph2.trading_date DESC
           LIMIT 1
       ) ph_past ON true
   )
   ```

   `7 days` calendar interval reliably captures 5 trading days even across weekends. Acceptable ~1-day drift around major holidays (Tết); switch to positional `LAG` later if precision needed.

2. Add JOIN in `from_sql` (after `LEFT JOIN dividend_yield_ttm dy`):

   ```sql
   LEFT JOIN change_5d_data c5 ON c5.symbol = sp.symbol
   ```

3. Add `c5.change_5d` to `data_sql` SELECT.

4. Update `ORDERING_COLUMNS`:

   ```python
   'trade_value': 'ets.total_value',
   'change_5d': 'c5.change_5d',
   ```

5. Update `_adapt_stock_row`:

   ```python
   'change_5d': _number_to_float(row.get('change_5d')),
   ```

- [ ] **Step 4: Re-run test — should pass.**

- [ ] **Step 5: Verify query plan stays under 500ms for `limit=30`** via `EXPLAIN ANALYZE`. If `change_5d_data` becomes a hotspot, switch to `LAG(close_price, 5) OVER (PARTITION BY symbol ORDER BY trading_date)`.

---

## Task 4: Frontend — types + StockTable plumbing ✅ DONE (2026-06-16)

**Outcome:** Stock interface mở rộng, render branches + CSV export thêm `tradeValue` / `change5d` / `amplitude` / `turnoverRate` / `freeFloatTurnover`. `npm run build` pass. Step 9 (mobile padding) defer sang Task 5 sau khi có `useIsMobile`.



**Files:** `frontend/src/types/stock.ts`, `frontend/src/components/screener/StockTable.tsx`

- [ ] **Step 1: Extend `Stock` in `types/stock.ts`** — add after `avg_volume_30d`:

```ts
outstanding_shares?: number | null
trade_value?: number | null
turnover_rate?: number | null
free_float_turnover_rate?: number | null
amplitude?: number | null
change_5d?: number | null
```

- [ ] **Step 2: Extend local `Stock` row in `StockTable.tsx`** (~line 17):

```ts
tradeValue: number;
turnoverRate: number | null;
freeFloatTurnover: number | null;
amplitude: number | null;
change5d: number | null;
```

- [ ] **Step 3: Map fields in `allStocks` useMemo** (~line 168):

```ts
tradeValue: parseFloat(item.trade_value) || 0,
turnoverRate: item.turnover_rate != null ? parseFloat(item.turnover_rate) : null,
freeFloatTurnover: item.free_float_turnover_rate != null ? parseFloat(item.free_float_turnover_rate) : null,
amplitude: item.amplitude != null ? parseFloat(item.amplitude) : null,
change5d: item.change_5d != null ? parseFloat(item.change_5d) : null,
```

- [ ] **Step 4: Add to `columnToApiField`** (~line 84):

```ts
tradeValue: 'trade_value',
change5d: 'change_5d',
```

(Turnover/freeFloatTurnover/amplitude not added — sort would 400 since `ORDERING_COLUMNS` doesn't expose them. Acceptable; client-side sort or no-sort UX.)

- [ ] **Step 5: Add to `columnWidths` and `columnFlex`** (~line 396 / ~line 417):

```ts
// columnWidths
tradeValue: 120, turnoverRate: 90, freeFloatTurnover: 110, amplitude: 88, change5d: 88,
// columnFlex
tradeValue: 0.85, turnoverRate: 0.6, freeFloatTurnover: 0.7, amplitude: 0.6, change5d: 0.6,
```

- [ ] **Step 6: Add render branches in cell switch** (~line 564):

```tsx
case 'change5d':
  content = formatPercent(value as number);
  break;
case 'amplitude':
  content = value != null
    ? <span className="text-[#e2e2e2] font-data-primary">{((value as number) * 100).toFixed(2)}%</span>
    : '—';
  break;
case 'turnoverRate':
case 'freeFloatTurnover':
  content = value != null
    ? <span className="text-[#d5c4ab] font-data-primary">{((value as number) * 100).toFixed(2)}%</span>
    : '—';
  break;
case 'tradeValue': {
  const valNum = value as number;
  const formattedDisplay = formatMarketCapFromVND(valNum, { withSymbol: true, symbolSpacer: ' ', vndTrillionDecimals: 2, vndBillionDecimals: 0, fxBillionDecimals: 2, fxMillionDecimals: 2 });
  const convertedValue = convert(valNum);
  content = valNum > 0 ? (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className={`cursor-help whitespace-nowrap tabular-nums ${textDirectionColor}`}>{formattedDisplay}</span>
      </TooltipTrigger>
      <TooltipContent>{currencySymbol} {convertedValue.toLocaleString(locale, { maximumFractionDigits: 0 })}</TooltipContent>
    </Tooltip>
  ) : <span className={`whitespace-nowrap tabular-nums ${textDirectionColor}`}>{formattedDisplay}</span>;
  break;
}
```

- [x] **Step 7: Update `isColoredCol` list** (~line 623) — added `'change5d'` and `'tradeValue'`.

- [x] **Step 8: Update CSV export** (~line 363) — added format branches: `change5d` (percent), `amplitude/turnoverRate/freeFloatTurnover` (×100 + %), `tradeValue` (numeric, treated like marketCap).

- [x] **Step 9: Mobile cell padding tweak** — applied `${isMobile ? 'px-1.5' : 'px-2'}` to both header (StockTable.tsx:754) and data cells (StockTable.tsx:683); `isMobile` added to row-render `useMemo` deps. 28px row height kept (compact density already passed by MarketPage). Verified by `npm run build` — no TS errors.

**Status: ✅ Complete.** Frontend `npm run build` passes; types and render branches in place. Server-side sort wired for `tradeValue` and `change5d`; turnover/amplitude/freeFloatTurnover are display-only (no `ORDERING_COLUMNS` entry, will no-op gracefully or 400 if user clicks header — header click already filters via `columnToApiField` so absence = no sort triggered).

---

## Task 5: Frontend — `useIsMobile()` hook ✅

**Files:** `frontend/src/lib/hooks/useIsMobile.ts` (NEW)

- [x] **Step 1: Implementation:**

```ts
import { useEffect, useState } from "react";

const MOBILE_QUERY = "(max-width: 767px)";

export function useIsMobile(): boolean {
    const [isMobile, setIsMobile] = useState<boolean>(() => {
        if (typeof window === "undefined") return false;
        return window.matchMedia(MOBILE_QUERY).matches;
    });

    useEffect(() => {
        if (typeof window === "undefined") return;
        const mql = window.matchMedia(MOBILE_QUERY);
        const handler = (e: MediaQueryListEvent) => setIsMobile(e.matches);
        mql.addEventListener("change", handler);
        return () => mql.removeEventListener("change", handler);
    }, []);

    return isMobile;
}
```

- [ ] **Step 2: Quick smoke** — drop a `console.log(useIsMobile())` in `MarketPage`, resize Chrome DevTools, confirm value flips at 768px boundary. Remove the log.

---

## Task 6: Frontend — `ColumnPickerDropdown` component ✅ COMPLETED

A reusable column picker that handles desktop dropdown and mobile bottom-sheet variants.

**Files:** `frontend/src/components/screener/ColumnPickerDropdown.tsx` (NEW)

- [x] **Step 1: Implementation:**

Component contract:

```ts
interface ColumnPickerDropdownProps {
    columns: { id: string; label: string; visible: boolean; frozen?: boolean }[];
    onToggle: (columnId: string) => void;
    onResetDefault: () => void;
    triggerLabel?: string;     // i18n-resolved
    triggerClassName?: string; // match MarketPage button styling
}
```

Layout:

- Trigger button: matches existing index/ICB button styling in `MarketPage.tsx:144-156` — `h-7 min-w-[88px] px-3 text-xs font-semibold border` with gold-when-modified state. Icon: `Columns3` from `lucide-react`.
- Dropdown panel:
  - **Desktop** (`!isMobile`): `absolute right-0 top-full mt-1 w-[260px] bg-[#141414] border border-[#2a2a2a] shadow-xl p-2`. Same visual language as the index dropdown.
  - **Mobile** (`isMobile`): `fixed inset-x-0 bottom-0 z-50 bg-[#141414] border-t border-[#2a2a2a] p-4 max-h-[70vh] overflow-y-auto`. Backdrop: `fixed inset-0 bg-black/60 z-40`. A small drag-handle bar at the top (decorative, just `w-12 h-1 bg-[#2a2a2a] rounded-full mx-auto mb-3`).
- List items: checkbox + label, height ~36px on mobile (touch target), ~28px on desktop. Frozen columns have a disabled checkbox and a `(Cố định)` muted suffix.
- Reset link at bottom: `text-xs text-[#a8a8a8] hover:text-[#f4ead3] underline-offset-2 hover:underline`. Resets to default visibility for current viewport.

Close behavior:

- Click outside (use `useEffect` + `mousedown` listener pattern from `MarketPage.tsx:65-73`).
- Escape key.
- On mobile, tapping the backdrop closes the sheet.

Accessibility:

- Trigger button: `aria-expanded`, `aria-haspopup="menu"`.
- Panel: `role="menu"`, each checkbox row is a `role="menuitemcheckbox"` with `aria-checked`.
- Focus trap optional (Phase 1 skip — small panel, click-outside is the primary escape).

- [ ] **Step 2: Quick visual smoke** in isolation by mounting it on `MarketPage` with stub data; confirm trigger toggles, list renders, mobile bottom-sheet appears at small viewport.

---

## Task 7: Frontend — `MarketPage` column registry + persistence + picker integration

> **Status:** ✅ Implemented (commit pending). Replaced the inline `columns` useMemo with a module-scope `COLUMN_REGISTRY` (17 entries). Added persistence helpers (`loadVisibleIds`, `saveVisibleIds`, `defaultVisibleIds`) keyed by `tradingweb-market-columns` (desktop) / `tradingweb-market-columns-mobile`. Wired `useIsMobile` to switch storage key on viewport flip. Integrated `<ColumnPickerDropdown>` into the toolbar row alongside Index / ICB / Exchange chips. Frozen columns auto-included on load, regardless of stored value. Build green.

**Files:** `frontend/src/pages/MarketPage.tsx`

- [ ] **Step 1: Define the column registry** at module scope:

```ts
type ColumnDef = {
    id: string;
    labelKey: string;
    tooltipKey: string;
    align: "left" | "right" | "center";
    frozen?: boolean;
    defaultVisible: { desktop: boolean; mobile: boolean };
};

const COLUMN_REGISTRY: ColumnDef[] = [
    { id: "index",             labelKey: "screener.index",             tooltipKey: "screener.index.tip",             align: "center", frozen: true, defaultVisible: { desktop: true,  mobile: true  } },
    { id: "ticker",            labelKey: "screener.ticker",            tooltipKey: "screener.ticker.tip",            align: "center", frozen: true, defaultVisible: { desktop: true,  mobile: true  } },
    { id: "company",           labelKey: "screener.company",           tooltipKey: "screener.company.tip",           align: "left",   frozen: true, defaultVisible: { desktop: true,  mobile: true  } },
    { id: "exchange",          labelKey: "screener.exchange",          tooltipKey: "screener.exchange.tip",          align: "center",                defaultVisible: { desktop: true,  mobile: false } },
    { id: "sector",            labelKey: "screener.sector",            tooltipKey: "screener.sector.tip",            align: "left",                  defaultVisible: { desktop: true,  mobile: false } },
    { id: "change1d",          labelKey: "screener.1day",              tooltipKey: "screener.1day.tip",              align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "change5d",          labelKey: "screener.5day",              tooltipKey: "screener.5day.tip",              align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "amplitude",         labelKey: "screener.amplitude",         tooltipKey: "screener.amplitude.tip",         align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "volume",            labelKey: "screener.volume",            tooltipKey: "screener.volume.tip",            align: "right",                 defaultVisible: { desktop: true,  mobile: false } },
    { id: "tradeValue",        labelKey: "screener.tradeValue",        tooltipKey: "screener.tradeValue.tip",        align: "right",                 defaultVisible: { desktop: true,  mobile: false } },
    { id: "turnoverRate",      labelKey: "screener.turnoverRate",      tooltipKey: "screener.turnoverRate.tip",      align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "freeFloatTurnover", labelKey: "screener.freeFloatTurnover", tooltipKey: "screener.freeFloatTurnover.tip", align: "right",                 defaultVisible: { desktop: true,  mobile: false } },
    { id: "marketCap",         labelKey: "screener.marketCap",         tooltipKey: "screener.marketCap.tip",         align: "right",                 defaultVisible: { desktop: true,  mobile: true  } },
    { id: "pe",                labelKey: "stats.pe",                   tooltipKey: "stats.pe.tip",                   align: "right",                 defaultVisible: { desktop: false, mobile: false } },
    { id: "pb",                labelKey: "stats.pb",                   tooltipKey: "stats.pb.tip",                   align: "right",                 defaultVisible: { desktop: false, mobile: false } },
    { id: "roe",               labelKey: "stats.roe",                  tooltipKey: "stats.roe.tip",                  align: "right",                 defaultVisible: { desktop: false, mobile: false } },
    { id: "roa",               labelKey: "stats.roa",                  tooltipKey: "stats.roa.tip",                  align: "right",                 defaultVisible: { desktop: false, mobile: false } },
];

const STORAGE_KEY_DESKTOP = "tradingweb-market-columns";
const STORAGE_KEY_MOBILE  = "tradingweb-market-columns-mobile";
```

- [ ] **Step 2: Persistence helpers**:

```ts
function loadVisibleIds(storageKey: string, fallback: string[]): string[] {
    try {
        const raw = localStorage.getItem(storageKey);
        if (!raw) return fallback;
        const parsed = JSON.parse(raw);
        if (!Array.isArray(parsed) || !parsed.every(x => typeof x === "string")) return fallback;
        const valid = parsed.filter(id => COLUMN_REGISTRY.some(c => c.id === id));
        // Frozen columns must always be visible
        const withFrozen = Array.from(new Set([
            ...COLUMN_REGISTRY.filter(c => c.frozen).map(c => c.id),
            ...valid,
        ]));
        return withFrozen.length ? withFrozen : fallback;
    } catch {
        return fallback;
    }
}

function saveVisibleIds(storageKey: string, ids: string[]): void {
    try { localStorage.setItem(storageKey, JSON.stringify(ids)); } catch { /* quota / disabled */ }
}

function defaultVisibleIds(isMobile: boolean): string[] {
    return COLUMN_REGISTRY
        .filter(c => isMobile ? c.defaultVisible.mobile : c.defaultVisible.desktop)
        .map(c => c.id);
}
```

- [ ] **Step 3: Wire state in `MarketPage`**:

```ts
const isMobile = useIsMobile();
const storageKey = isMobile ? STORAGE_KEY_MOBILE : STORAGE_KEY_DESKTOP;
const [visibleIds, setVisibleIds] = useState<string[]>(() =>
    loadVisibleIds(storageKey, defaultVisibleIds(isMobile))
);

// Re-load when viewport flips (storageKey changes)
useEffect(() => {
    setVisibleIds(loadVisibleIds(storageKey, defaultVisibleIds(isMobile)));
}, [storageKey, isMobile]);

// Persist on change
useEffect(() => { saveVisibleIds(storageKey, visibleIds); }, [storageKey, visibleIds]);

const toggleColumn = useCallback((id: string) => {
    const def = COLUMN_REGISTRY.find(c => c.id === id);
    if (def?.frozen) return;
    setVisibleIds(curr => curr.includes(id) ? curr.filter(x => x !== id) : [...curr, id]);
}, []);

const resetColumns = useCallback(() => setVisibleIds(defaultVisibleIds(isMobile)), [isMobile]);
```

- [ ] **Step 4: Build `columns` array for `StockTable`**:

```ts
const columns = useMemo(() => {
    return COLUMN_REGISTRY
        .filter(c => visibleIds.includes(c.id))
        // Preserve registry order regardless of insertion order in visibleIds
        .map(c => ({
            id: c.id,
            label: t(c.labelKey, language),
            visible: true,
            frozen: c.frozen,
            align: c.align,
            tooltip: t(c.tooltipKey, language),
        }));
}, [visibleIds, language]);

// For the picker UI — keep registry order, show all rows with current visibility state
const pickerColumns = useMemo(() => {
    return COLUMN_REGISTRY.map(c => ({
        id: c.id,
        label: t(c.labelKey, language),
        visible: visibleIds.includes(c.id),
        frozen: c.frozen,
    }));
}, [visibleIds, language]);
```

- [ ] **Step 5: Add the `ColumnPickerDropdown` to the toolbar row** (alongside Index / ICB / Exchange chips, line ~143 area):

```tsx
<ColumnPickerDropdown
    columns={pickerColumns}
    onToggle={toggleColumn}
    onResetDefault={resetColumns}
    triggerLabel={t("screener.ui.columnsBtn", language)}
    triggerClassName="h-7 min-w-[88px] px-3 text-xs font-semibold rounded-none border bg-[#111111] text-[#a0a0a0] border-[#2a2a2a] hover:bg-[#1a1c1c] hover:text-foreground inline-flex items-center justify-between gap-2"
/>
```

- [ ] **Step 6: Pass `isMobile` to `StockTable`** (or read it inside via the hook) so cell padding and row height adapt. Smallest-blast-radius option: import `useIsMobile` inside `StockTable.tsx` directly — keeps the prop surface unchanged.

---

## Task 8: i18n labels — ✅ DONE 2026-06-16

**Status:** All trading-column labels, picker UI labels, and aria entries added (18 keys total: vi/en/cn/tw). `formatTranslation('screener.ui.columnToggle.aria', ...)` already wired in `ColumnPickerDropdown.tsx`. Frontend build passes.

**Files:** `frontend/src/lib/i18n/translations.ts`

- [x] **Step 1: Add entries to the `screener` section** (around line 213):

```ts
'screener.5day': { vi: '5D', en: '5D', cn: '5日', tw: '5日' },
'screener.5day.tip': { vi: 'Thay đổi giá trong 5 phiên', en: 'Five-session price change', cn: '5日涨跌幅', tw: '5日漲跌幅' },
'screener.amplitude': { vi: 'Biên độ', en: 'Amplitude', cn: '振幅', tw: '振幅' },
'screener.amplitude.tip': { vi: '(Cao - Thấp) / Giá tham chiếu', en: '(High − Low) / Reference price', cn: '(最高 − 最低) / 参考价', tw: '(最高 − 最低) / 參考價' },
'screener.tradeValue': { vi: 'Giá trị', en: 'Trade Value', cn: '成交额', tw: '成交額' },
'screener.tradeValue.tip': { vi: 'Tổng giá trị giao dịch trong phiên (VND)', en: 'Total session trade value (VND)', cn: '当日成交额 (越南盾)', tw: '當日成交額 (越南盾)' },
'screener.turnoverRate': { vi: 'Tỷ lệ vòng quay', en: 'Turnover', cn: '换手率', tw: '換手率' },
'screener.turnoverRate.tip': { vi: 'Khối lượng / Tổng cổ phiếu lưu hành', en: 'Volume / Outstanding shares', cn: '成交量 / 总股本', tw: '成交量 / 總股本' },
'screener.freeFloatTurnover': { vi: 'Vòng quay free-float', en: 'FF Turnover', cn: '自由换手', tw: '自由換手' },
'screener.freeFloatTurnover.tip': { vi: 'Khối lượng / Cổ phiếu free-float', en: 'Volume / Free-float shares', cn: '成交量 / 自由流通股', tw: '成交量 / 自由流通股' },
```

- [ ] **Step 2: Add column-picker UI labels** (likely under the same section — `screener.ui.columnsBtn` already exists at line 219):

```ts
'screener.ui.columnsReset': { vi: 'Đặt lại mặc định', en: 'Reset to default', cn: '恢复默认', tw: '恢復預設' },
'screener.ui.columnsTitle': { vi: 'Hiển thị cột', en: 'Show columns', cn: '显示列', tw: '顯示列' },
'screener.ui.columnsHint': { vi: 'Chọn các cột muốn hiển thị', en: 'Pick the columns to show', cn: '选择要显示的列', tw: '選擇要顯示的列' },
```

(`screener.ui.frozen` and `screener.ui.columns` already exist — reuse them.)

- [ ] **Step 3: Add accessibility labels** (used as `aria-label` / `title` so screen readers and keyboard users get descriptive context, even though the visible button is icon-only on mobile):

```ts
'screener.ui.columnsBtn.aria': { vi: 'Mở bảng chọn cột', en: 'Open column picker', cn: '打开列选择器', tw: '開啟欄位選擇器' },
'screener.ui.columnsReset.aria': { vi: 'Đặt lại danh sách cột về mặc định', en: 'Reset columns to default', cn: '将列恢复为默认设置', tw: '將欄位恢復為預設' },
'screener.ui.columnsClose.aria': { vi: 'Đóng bảng chọn cột', en: 'Close column picker', cn: '关闭列选择器', tw: '關閉欄位選擇器' },
'screener.ui.frozen.aria': { vi: 'Cột cố định, không thể ẩn', en: 'Frozen column, cannot be hidden', cn: '固定列，无法隐藏', tw: '固定欄位，無法隱藏' },
'screener.ui.columnToggle.aria': { vi: 'Bật/tắt hiển thị cột {column}', en: 'Toggle column {column}', cn: '切换 {column} 列显示', tw: '切換 {column} 欄位顯示' },
```

The `{column}` placeholder is filled with the column's localized label via `formatTranslation(...)` (already exported from `languageStore.ts:111`). Apply these in `MarketColumnPicker.tsx`:

```tsx
<button aria-label={t('screener.ui.columnsBtn.aria', language)} title={t('screener.ui.columnsBtn', language)}>
  <Columns3 className="w-4 h-4" />
  <span className="hidden md:inline">{t('screener.ui.columnsBtn', language)}</span>
</button>

<button aria-label={t('screener.ui.columnsReset.aria', language)} onClick={resetToDefault}>
  {t('screener.ui.columnsReset', language)}
</button>

<button aria-label={t('screener.ui.columnsClose.aria', language)} onClick={close}>
  <X className="w-4 h-4" />
</button>

<label aria-label={formatTranslation('screener.ui.columnToggle.aria', language, { column: t(col.labelKey, language) })}>
  <input type="checkbox" disabled={col.frozen} ... />
  <span>{t(col.labelKey, language)}</span>
  {col.frozen && (
    <span className="ml-auto text-xs text-muted-foreground" aria-label={t('screener.ui.frozen.aria', language)}>
      {t('screener.ui.frozen', language)}
    </span>
  )}
</label>
```

Notes:
- The icon-only button on mobile (`<span className="hidden md:inline">`) is the main reason `aria-label` is required — the visible icon alone gives screen readers nothing.
- `title` mirrors the visible label so desktop users hovering the icon get a tooltip; `aria-label` is the more verbose form for assistive tech.
- Disabled checkboxes for frozen columns rely on `disabled` HTML attribute; the `(Cố định)` suffix already conveys the reason visually, and `screener.ui.frozen.aria` makes that explicit for screen readers.

---

## Task 9: Verification

- [ ] **Backend tests**

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py test clawdata.tests.MarketTabTradingColumnsTests -v2
```

- [ ] **Frontend type-check + build**

```powershell
cd frontend
npm run build
```

- [ ] **Manual smoke — desktop**

1. Run dev backend (`python manage.py runserver`) and frontend (`npm run dev`).
2. Open Market page with VN30 selected — confirm new default columns visible, PE/PB/ROE/ROA hidden.
3. Click the "Cột" button → dropdown opens → toggle PE on → table reflows.
4. Refresh page → PE remains visible (persistence works).
5. Click "Reset" in picker → defaults restored.
6. Switch language to `cn`/`tw` — column headers and picker labels render Chinese.
7. Click sort on `change5d` and `tradeValue` — values reorder server-side.
8. Click sort on `turnoverRate` — graceful no-op or client-side sort (acceptable; document if disabled).
9. Toggle currency selector (USD/RMB/TWD) — `tradeValue` and `marketCap` reformat together.

- [ ] **Manual smoke — mobile (DevTools 375×812 iPhone preset)**

1. Default visible set is the mobile-trimmed list (8 columns, no exchange/sector/volume/tradeValue/freeFloatTurnover).
2. Frozen columns (`#`, mã, công ty) stick to the left during horizontal scroll.
3. Tap "Cột" → bottom sheet slides up; backdrop dims the page.
4. Tap a row → toggles. Tap backdrop → closes.
5. Add a column (e.g. `tradeValue`) → table reflows; refresh → still visible (mobile persistence works).
6. Resize browser to desktop width → mobile preference does NOT leak in (separate localStorage key).
7. Tap-targets feel large enough; no accidental sort triggers.

- [ ] **Sanity-check the data**

Pick 3 random VN30 tickers; confirm:
- `turnover_rate × 100` in 0.05% – 5% band for blue chips.
- `amplitude × 100` matches `(high − low) / prev_close × 100` from CafeF / SSI iBoard.
- `trade_value` matches public terminal value within rounding tolerance.

---

## Risks & Open Questions

- **Sort on derived columns**: turnover_rate / amplitude not in `ORDERING_COLUMNS` (computed in Python). Add later if requested — they're scalar arithmetic on already-selected columns and cheap to put in SQL.
- **5-day change drift around holidays**: `interval '7 days'` may hit 4 trading days during Tết. Switch to `LAG(close_price, 5) OVER (...)` if precision matters.
- **`free_float_shares` semantic change is breaking** for any consumer reading it as outstanding-shares. Pre-merge check:

  ```bash
  grep -rn "free_float_shares\|outstanding_shares" frontend/src
  ```

  Confirm no UI compares against `free_float_shares` expecting outstanding-magnitude numbers (would start showing roughly half).
- **localStorage quota / disabled**: `saveVisibleIds` swallows errors; user just won't get persistence. Acceptable.
- **Viewport flip mid-session**: if user resizes from desktop to mobile (or rotates a tablet), we re-load from the correct storage key. They keep one preference per viewport class. Acceptable; switching back-and-forth doesn't lose state.
- **Volume ratio (量比) deferred**: needs intraday volume baseline. Phase 2.
