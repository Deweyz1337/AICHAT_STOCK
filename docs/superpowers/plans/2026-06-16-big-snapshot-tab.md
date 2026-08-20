# Big Snapshot Tab Implementation Plan

> **Current scope decision (2026-07-02):** Big Snapshot no longer implements or renders the macro heatmap because TRADINGWEB already has a dedicated Macro tab. The `/api/v1/snapshot/big/` payload keeps `macro: null` for backward compatibility, and completion now means the seven non-macro sections render with complete data.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a new "Big Snapshot" tab in TRADINGWEB rendering the full content of [user_request/big_snapshot/output/big_snapshot_20260603.html](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/output/big_snapshot_20260603.html) as an interactive React page. Replace every Vietcap (`VietcapClient`) and FiinTrade (`FiinTradeClient`) live API call in [build_report.py](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py) with reads from the canonical CLAW PostgreSQL database (the same VPS-mirrored DB already used by `backend/clawdata/`).

**Architecture:** Add ONE consolidated backend endpoint `/api/v1/snapshot/big/` that assembles the entire snapshot payload from the CLAW PG DB in a single request: macro heatmap (`core_macro.macro_summary_monthly` + `core_macro.macro_observation_fact`), index returns/liquidity (`market_daily.price_history` filtered by `equity_core.stock_profile.com_group_code`), Q1 earnings pulse (`equity_ratios.stock_ratios`), VN30 earnings (priceboard symbols → DB lookup; replaced with `market_daily.price_history` symbol membership in HOSE/VN30 group), top-10 market cap + ICB L3 sector table + per-sector detail blocks (driven by `equity_ratios.stock_ratios`, `equity_ratios.icb_ratios`, `equity_core.stock_profile`, `equity_core.icb_industry`, `market_daily.valuation_snapshot`), valuation P/E and P/B series (`equity_ratios.stock_ratios` aggregated VNINDEX-weighted), and market-watch panels (foreign + proprietary flow from `market_daily.equity_trading_stats` + `market_daily.proprietary_trading_daily`, EMA200 breadth computed from `market_daily.price_history`, sector allocation from same flow tables grouped by ICB).

The Python `build_report.py` rendering code (SVG charts, range bars, heatmap CSS) is replaced by React components driven by a typed JSON payload. The backend NEVER hits Vietcap/FiinTrade — every chart's input data comes from the CLAW DB tables already mirrored on the VPS.

**Tech Stack:** Django + psycopg (raw SQL), DRF APIView, React 19 + TypeScript, TanStack Query 5, Tailwind v4 + CSS variables, recharts (sparklines, EMA200 breadth, P/E + P/B valuation panels), lightweight-charts (liquidity area chart), pure SVG (range bars, heatmap cells, mini-spark) hand-rolled to mirror the reference HTML look.

**Spec:** Reference HTML — `C:\Users\WE\PyCharmMiscProject\CLAW\user_request\big_snapshot\output\big_snapshot_20260603.html` (treat as visual + structural source of truth). Reference Python pipeline — `C:\Users\WE\PyCharmMiscProject\CLAW\user_request\big_snapshot\build_report.py`.

---

## Scope

In scope:

- New backend module `backend/clawdata/big_snapshot_queries.py` with one entry point `fetch_big_snapshot(params)` returning the full payload.
- New view `ClawBigSnapshotView` and URL `GET /api/v1/snapshot/big/`.
- New frontend page `frontend/src/pages/BigSnapshotPage.tsx` registered as a route under `/snapshot` (or as a sub-tab of an existing top-level page — see Task 9).
- Frontend components mirroring each section of the reference HTML: macro heatmap, market index returns table, liquidity + P/E + P/B + market-watch composite, Q1 earnings pulse, top-10 market cap, ICB L3 sector table, per-sector detail tables.
- i18n labels (vi/en/cn/tw) for headings + tooltips of every panel.
- Caching via `clawdata.cache` with a `TTL_BIG_SNAPSHOT` of 15 minutes (the underlying DB only updates EOD).

Out of scope (deferred):

- Macro heatmap inside Big Snapshot. Use the existing `/macro` page for macro heatmap workflows.

- Real-time priceboard / intraday updates. The reference report renders an EOD snapshot and `BigSnapshotPage` will too — sticking to daily granularity.
- FiinTrade-only fields with no CLAW mirror: `freeFloatRate`, `lowestPrice1Year`/`highestPrice1Year` (use `market_daily.price_history` 252-trading-day min/max instead — same semantic), `foreignerRoom`/`maximumForeignPercentage` (use `market_daily.valuation_snapshot.foreign_room` + `foreign_pct`).
- Vietcap "AllocatedICB" tree that includes intra-day stock-level up/down/flat counts. Phase 1 ships an EOD breadth approximation: per-ICB count of `pct_price_change > 0` / `< 0` / `= 0` from `market_daily.equity_trading_stats` joined by `icb_code`. Visually identical, semantically EOD-only.
- Vietcap "indexImpact" panel (top up/down contribution to VNINDEX). The DB has `market_cap` and `pct_price_change` per symbol on the latest trading day, so we compute it ourselves: `impact = market_cap_share × pct_price_change`. Documented as "computed locally" in the panel subtitle.
- Date picker for arbitrary historical snapshots in Phase 1. Endpoint accepts `?date=YYYY-MM-DD` but the UI defaults to the latest available trading date and exposes a date picker only as a Phase 2 follow-up.
- Per-stock FiinTrade snapshot fields (`rtd21` PE, `rtd25` PB) shown in top-10 / sector-detail tables. Replaced with `equity_ratios.stock_ratios.pe` / `pb` (latest quarter), which is what the local DB has.

Completion definition:

Current completion override (2026-07-02): Big Snapshot is complete when `/api/v1/snapshot/big/` returns `macro: null` plus the seven non-macro sections (`index_returns`, `liquidity`, `valuation`, `earnings_q1`, `vn30_earnings`, `top10_market_cap`, `icb_l3_sectors`, `sector_details`, `market_watch`) and the frontend renders those non-macro sections. Macro heatmap verification belongs to the existing Macro tab.

- `GET /api/v1/snapshot/big/` returns a JSON payload covering all eight sections of the reference HTML, with no live Vietcap/FiinTrade calls in the request path.
- `BigSnapshotPage` renders all eight sections with values that visually match the reference report for the same trading date (within rounding / replaced-field tolerance noted in Out of Scope).
- Every chart and table is interactive (hover tooltips, sortable columns where the reference is sortable, theme-aware via existing `theme.css` tokens).
- Backend tests pass; frontend `npm run build` succeeds with zero errors.
- Manual smoke: load the page, switch language to `cn`, confirm headings render Chinese; toggle dark mode, confirm chart colors update.

---

## File Structure

**Backend:**

- New: `backend/clawdata/big_snapshot_queries.py`
  - Top-level `fetch_big_snapshot(params: BigSnapshotParams) -> dict` with sub-functions per section: `_fetch_macro_block`, `_fetch_index_returns`, `_fetch_liquidity`, `_fetch_valuation_pe`, `_fetch_valuation_pb`, `_fetch_q1_earnings`, `_fetch_vn30_earnings`, `_fetch_top10_marketcap`, `_fetch_icb_l3_sectors`, `_fetch_sector_details`, `_fetch_foreign_flow`, `_fetch_proprietary_flow`, `_fetch_breadth_ema200`, `_fetch_index_impact`, `_fetch_sector_allocation`.
  - `BigSnapshotParams.from_query(query)` accepts `?date=` (defaults to latest) and `?lang=` (defaults to `vi`).
- Modify: `backend/clawdata/views.py` — add `ClawBigSnapshotView(APIView)` calling the query function with cache.
- Modify: `backend/clawdata/urls.py` — register `path('snapshot/big/', ClawBigSnapshotView.as_view(), name='claw-big-snapshot')`.
- Modify: `backend/clawdata/cache.py` — add `TTL_BIG_SNAPSHOT = 15 * 60`.
- Modify: `backend/clawdata/tests.py` — add `BigSnapshotQueriesTests` covering each `_fetch_*` helper with mocked cursor rows.

**Frontend:**

- New: `frontend/src/pages/BigSnapshotPage.tsx` — page-level container, owns the React Query call.
- New: `frontend/src/lib/hooks/useBigSnapshot.ts` — React Query hook + response types.
- New: `frontend/src/components/snapshot/` — one component per panel:
  - `MacroHeatmap.tsx`
  - `MarketIndexReturns.tsx`
  - `LiquidityValuationBlock.tsx` (composes liquidity area, P/E, P/B, market-watch)
  - `Q1EarningsPulse.tsx`
  - `Top10MarketCap.tsx`
  - `ICBL3SectorTable.tsx`
  - `SectorDetailBlock.tsx`
  - shared atoms: `RangeBar.tsx`, `MiniSparkline.tsx`, `HeatCell.tsx`, `KpiCard.tsx`
- Modify: `frontend/src/App.tsx` — add `<Route path="/snapshot" element={<BigSnapshotPage />} />`.
- Modify: `frontend/src/components/layout/TerminalLayout.tsx` (or whichever component renders the top tab list) — add a "Big Snapshot" tab.
- Modify: `frontend/src/lib/i18n/translations.ts` — add `bigSnapshot.*` keys for every visible label.

**Note on git:** This plan touches both backend and frontend. Make focused commits per task; `git add` only the listed files for that task — never `git add .`. When in doubt, run `git status` first.

---

## Data Contract

Current data-contract override (2026-07-02): `macro` is intentionally `null`; all other top-level non-macro sections remain in scope. Sector rows include `change_6m`, `change_2y`, and `change_5y`; sector-detail company rows include `price_low_1y`, `price_high_1y`, `foreign_room_pct`, and `free_float_pct`.

The endpoint returns one JSON document with the eight top-level sections below. All percent fields are returned as fractions (0.0125 = 1.25%) to keep parity with existing endpoints; the frontend multiplies by 100 for display.

```jsonc
{
  "trading_date": "2026-06-03",
  "latest_quarter": { "year": 2026, "period": 1 },
  "macro": {
    "months": ["2025-12", "2026-01", ..., "2026-06"],
    "rows": [
      {
        "label_key": "macro.real_gdp",
        "mode": "positive",
        "format": "pct_point",
        "values": [0.072, 0.071, ...],
        "class_values": [...]   // optional override; matches build_report.py macro_heatmap
      }
    ]
  },
  "index_returns": {
    "indexes": [
      { "code": "VNINDEX", "label": "VN INDEX",
        "monthly": { "01/2026": 0.012, "02/2026": -0.004, ... },
        "ytd": 0.083, "year_2025": 0.121 }
    ]
  },
  "liquidity": {
    "latest_value": 18234500000000,
    "ma20": 17900000000000,
    "ma60": 16500000000000,
    "vs_ma20": 0.018,
    "foreign_net": -245000000000,
    "history": [
      { "date": "2026-04-10", "value": 16234000000000 }, ...
    ]
  },
  "valuation": {
    "pe": { "values": [{"date":"...", "value": 14.2}, ...], "average": 13.8, "plus_one_sd": 15.3, ... },
    "pb": { "values": [...], "average": 1.9, ... }
  },
  "earnings_q1": {
    "reported_count": 412,
    "total_revenue": 1.23e15,
    "total_net_income": 0.89e14,
    "profit_yoy": 0.142,
    "positive_count": 245,
    "negative_count": 110,
    "loss_count": 32,
    "sectors": [{"sector":"Ngân hàng","count":18,"net_income":4.5e13,"profit_yoy":0.21,"positive_ratio":0.83}, ...],
    "top_pos": [{"symbol":"VPB","name":"VPBank","profit_yoy":2.4,"net_income":2.1e12}, ...],
    "top_neg": [...]
  },
  "vn30_earnings": [{"symbol":"ACB","name":"ACB","profit_yoy":0.18,"net_income":...,"revenue":...}],
  "top10_market_cap": [
    { "rank": 1, "symbol":"VCB", "name":"Vietcombank", "market_cap": 5.2e14,
      "pe": 12.4, "pe_min": 8.1, "pe_max": 16.7,
      "pb": 2.1, "pb_min": 1.4, "pb_max": 3.3,
      "price": 92.5, "price_low_1y": 78.2, "price_high_1y": 105.3,
      "foreign_room_pct": 0.27, "free_float_pct": 0.31,
      "sector_weight": 0.105 }
  ],
  "icb_l3_sectors": [
    { "icb_code": "8350", "icb_name": "Ngân hàng", "market_cap": 1.4e15, "weight": 0.31,
      "change_1d": 0.012, "change_1w": 0.018, "change_1m": 0.041,
      "change_6m": 0.097, "change_ytd": 0.082, "change_1y": 0.245, "change_2y": 0.41, "change_5y": 0.92,
      "last20_close": [1234.1, 1238.4, ...],
      "stock_count": 27,
      "pe": {"current":11.8, "min":8.2, "max":15.4},
      "pb": {"current":1.7, "min":1.1, "max":2.6},
      "roe": {"current":0.21, "min":0.16, "max":0.24},
      "roa": {"current":0.018, "min":0.012, "max":0.022} }
  ],
  "sector_details": [
    { "icb_code": "8350", "title": "Ngân hàng",
      "metrics": [{"label":"NIM","col":"nim","kind":"pct"}, ...],
      "companies": [{"symbol":"VCB","name":"Vietcombank","market_cap":...,"sector_weight":...,"price":...,"pe":...,"pb":...,"price_low_1y":...,"price_high_1y":...,"foreign_room_pct":...,"free_float_pct":...,"metrics":{"nim":0.034,"casa":0.31,...}}],
      "benchmark": {"market_cap":..., "pe":{"current":...,"min":...,"max":...}, "metrics":{"nim":{"current":...,"min":...,"max":...},...}} }
  ],
  "market_watch": {
    "index_impact": { "top_up": [...], "top_down": [...] },
    "foreign": { "history": [...], "top_net_buy": [...], "top_net_sell": [...] },
    "proprietary": { "history": [...], "top_net_buy": [...], "top_net_sell": [...] },
    "sector_allocation": [...],
    "breadth_ema200": { "history": [{"date":"...","percent":0.62,"count":238,"total":384}], "vnindex_history": [...] }
  }
}
```

`class_values` mirrors the optional override list in [build_report.py macro_heatmap](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py) for FX MoM coloring; absent for standard rows.

---

## Task 0: Pre-flight DB schema verification

Verify every table the plan assumes exists, lives where we claim, and exposes the columns we'll query. Skip this and you'll find out at integration time.

**Files:** none (read-only checks)

- [ ] **Step 1:** Connect to local CLAW DB tunnel (`127.0.0.1:15432` -> VPS, role `claw_readonly`, db `openclaw`) and confirm these tables exist with the listed columns:
  - `core_macro.macro_summary_monthly` — `period_start`, plus the columns listed in [macro_queries.py MACRO_GROUPS](../../backend/clawdata/macro_queries.py#L8).
  - `core_macro.macro_observation_fact` — `metric_code`, `period_start`, `value` (used in `build_report.macro_heatmap` for `export_*`, `import_*`, `fx_*`).
  - `equity_core.stock_profile` — `symbol`, `organ_short_name`, `organ_name`, `com_group_code`, `icb_code`.
  - `equity_core.icb_industry` — `icb_code`, `icb_name`, `icb_level`, `icb_code_path`, `icb_name_path`.
  - `equity_ratios.stock_ratios` — `symbol`, `frequency`, `year`, `period`, `revenue`, `net_income`, `pe`, `pb`, `roe`, `roa`, `market_cap`, plus the column set in [ICB_RATIO_METRICS](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L603) referenced by sector blocks (`nim`, `casa`, `cost_of_fund`, `loan_deposit`, `npl_ratio`, `coverage_ratio`, `cost_to_income`, `credit_growth`, `deposit_growth`, `nii_growth`, `gross_margin`, `net_margin`, `ebit_margin`, `roic`, `current_ratio`, `debt_equity`, `revenue_growth`, `ev_ebitda`, `asset_turnover`, `receivables_days`, `inventory_days`, `payables_days`, `cash_cycle`, `interest_coverage`).
  - `equity_ratios.icb_ratios` — same metric columns as above, plus `icb_code`, `frequency`, `year`.
  - `market_daily.price_history` — `symbol`, `trading_date`, `open_price`, `high_price`, `low_price`, `close_price`, `volume`.
  - `market_daily.equity_trading_stats` — `symbol`, `trading_date`, `total_value`, `total_volume`, `pct_price_change`, `foreign_buy_value`, `foreign_sell_value`, `foreign_buy_volume`, `foreign_sell_volume`.
  - `market_daily.valuation_snapshot` — `symbol`, `trading_date`, `market_cap`, `outstanding_shares`, `free_float`, `foreign_room`, `foreign_pct`.
  - `market_daily.proprietary_trading_daily` — `symbol`, `trading_date`, `net_value`, `total_buy_value`, `total_sell_value`, `total_buy_volume`, `total_sell_volume`.
  - `market_daily.proprietary_trading_top_daily` — `symbol`, `trading_date`, `side`, `total_value` (exists per `clawdata/moneyflow_queries.py`).
- [ ] **Step 2:** Identify the VN30 / VNINDEX index membership source. Two possibilities to check, in priority order:
  1. `equity_core.stock_profile.com_group_code` for HOSE/VN30/VN100. Run `SELECT DISTINCT com_group_code FROM equity_core.stock_profile;` and confirm the values in [INDEXES list](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L38) (`VNINDEX`, `VN100`, `VN30`, `VNDIAMOND`, `VNFIN`, `VNCOND`, `VNIND`, `VNMAT`, `VNENE`, `VNHEAL`, `VNIT`, `VNREAL`, `VNUTI`) are represented.
  2. If `com_group_code` only carries exchange-level codes (HOSE/HNX/UPCOM) and not VN30/VN100/etc, look for an index_membership table. `clawdata/index_groups.py` exists — read it and use its public function instead of inventing one.
- [ ] **Step 3:** Identify the source of "index history" (closing index value per day, per index) used by [index_returns()](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1089) and [render_breadth_panel()](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1819). Check whether the canonical DB has:
  - A dedicated `market_daily.index_history` (preferred), OR
  - We need to compute index value as a market-cap-weighted aggregate from `market_daily.price_history` × `market_daily.valuation_snapshot.market_cap`.

  If neither is available, document that "index returns" section will use VNINDEX-level only via aggregating market cap / price_history per `com_group_code` — and note this as a Phase 1 limitation in the panel subtitle.
- [ ] **Step 4:** Save findings as a short note to `docs/superpowers/specs/2026-06-16-big-snapshot-tab-design.md` (create file): list the verified tables, the chosen VN30/index source, and any per-section caveat that affects later tasks (e.g. "EMA200 breadth uses 200-row trailing window from price_history, no separate breadth fact table").

  This spec doc is referenced from the plan's `**Spec:**` line above; if Task 0 reveals the schema differs from this plan's assumptions, update the spec doc and the affected task before writing code.

Halt and ask the user before continuing if any required table is missing — do not invent schema.

---

## Task 1: Backend — macro heatmap section

Mirror [build_report.macro_heatmap()](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L924), but emit JSON instead of HTML. The existing `clawdata.macro_queries.fetch_macro_heatmap` returns a *single-period* snapshot for the Macro page; this section needs a *7-month rolling matrix* (latest month and 6 prior). Build a separate function — do not refactor the macro page's existing call.

**Files:**

- New: `backend/clawdata/big_snapshot_queries.py`
- Modify: `backend/clawdata/tests.py`

- [ ] **Step 1: Write the failing test**

```python
class BigSnapshotMacroTests(SimpleTestCase):
    def test_macro_block_returns_seven_months_of_rows(self):
        from clawdata.big_snapshot_queries import _MACRO_ROW_DEFS, _build_macro_block
        # _build_macro_block(summary_rows, fact_rows, latest_month) is a pure
        # function; we feed it minimal fixtures rather than hitting the DB.
        from datetime import date
        latest = date(2026, 6, 1)
        summary_rows = [{
            'period_start': date(2026, m, 1),
            'yoy_real_gdp_total': 0.072 + m * 0.001,
            'yoy_rt_total': 0.05, 'yoy_exp_total': 0.10, 'yoy_imp_total': 0.08,
            'yoy_iip_all': 0.06, 'pmi': 51.4 + m * 0.1,
            'cpi_all': 110.2, 'cpi_mom': 0.003, 'cpi_yoy': 0.038, 'cpi_core_yoy': 0.027,
            'yoy_int_visitors': 0.20, 'yoy_fdi_disbursement': 0.11,
            'public_invest_cap_yoy': 0.18, 'social_investment_yoy': 0.09,
            'term_on': 0.045, 'term_1y': 0.058,
            'credit_outstanding': 0.13, 'm2': 0.085,
        } for m in range(1, 7)]
        fact_rows = []  # FX/trade balance optional
        block = _build_macro_block(summary_rows, fact_rows, latest)
        assert len(block['months']) == 7
        assert block['months'][-1] == '2026-06'
        labels = [r['label_key'] for r in block['rows']]
        assert 'macro.real_gdp_yoy' in labels
        assert 'macro.pmi' in labels
        assert 'macro.cpi_yoy' in labels

    def test_macro_block_pmi_row_uses_pmi_mode(self):
        from clawdata.big_snapshot_queries import _build_macro_block
        from datetime import date
        block = _build_macro_block([], [], date(2026, 6, 1))
        pmi = next(r for r in block['rows'] if r['label_key'] == 'macro.pmi')
        assert pmi['mode'] == 'pmi'
        assert pmi['format'] == 'number'
```

- [ ] **Step 2: Run test to confirm failure** — `cd backend && ..\\.venv\\Scripts\\python.exe manage.py test clawdata.tests.BigSnapshotMacroTests -v2`. Expected: `ImportError: cannot import name '_build_macro_block'`.

- [ ] **Step 3: Implementation**

Create `backend/clawdata/big_snapshot_queries.py` and add:

```python
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from django.db import connection


def _add_months(d: date, months: int) -> date:
    idx = d.year * 12 + d.month - 1 + months
    return date(idx // 12, idx % 12 + 1, 1)


# (label_key, summary_field, mode, value_format)
# mode strings match build_report.macro_cell_class: 'positive', 'pmi',
# 'inverse', 'inverse_cpi_yoy', 'inverse_rate', 'inverse_fx_mom'.
_MACRO_ROW_DEFS: list[tuple[str, str | None, str, str]] = [
    ('macro.real_gdp_yoy',          'yoy_real_gdp_total',    'positive', 'pct_point'),
    ('macro.retail_yoy',            'yoy_rt_total',          'positive', 'pct_point'),
    ('macro.exports_yoy',           'yoy_exp_total',         'positive', 'pct_point'),
    ('macro.imports_yoy',           'yoy_imp_total',         'positive', 'pct_point'),
    ('macro.trade_balance',         None,                    'positive', 'usd_bn'),
    ('macro.iip_yoy',               'yoy_iip_all',           'positive', 'pct_point'),
    ('macro.pmi',                   'pmi',                   'pmi',      'number'),
    ('macro.cpi_mom',               'cpi_mom',               'inverse',          'pct_point'),
    ('macro.cpi_yoy',               'cpi_yoy',               'inverse_cpi_yoy',  'pct_point'),
    ('macro.cpi_core_yoy',          'cpi_core_yoy',          'inverse_cpi_yoy',  'pct_point'),
    ('macro.intl_visitors_yoy',     'yoy_int_visitors',      'positive', 'pct_point'),
    ('macro.fdi_disbursement_yoy',  'yoy_fdi_disbursement',  'positive', 'pct_point'),
    ('macro.public_invest_yoy',     'public_invest_cap_yoy', 'positive', 'pct_point'),
    ('macro.social_invest_yoy',     'social_investment_yoy', 'positive', 'pct_point'),
    ('macro.credit_yoy',            'credit_outstanding',    'positive', 'pct_point'),
    ('macro.m2_yoy',                'm2',                    'positive', 'pct_point'),
    ('macro.term_on',               'term_on',               'inverse_rate', 'pct_point'),
    ('macro.fx_vcb_sell',           None,                    'inverse_fx_mom', 'vnd'),
    ('macro.fx_free_sell',          None,                    'inverse_fx_mom', 'vnd'),
]


def _pct_points(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v) * 100
    except (TypeError, ValueError):
        return None


def _safe_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        x = float(v)
        return x
    except (TypeError, ValueError):
        return None


def _build_macro_block(summary_rows: list[dict], fact_rows: list[dict], latest: date) -> dict[str, Any]:
    months = [_add_months(latest, off) for off in range(-6, 1)]
    summary_by_month = {row['period_start']: row for row in summary_rows}

    # build per-metric_code lookup for FX + trade values
    fact_by_metric: dict[str, dict[date, float | None]] = {}
    for row in fact_rows:
        fact_by_metric.setdefault(row['metric_code'], {})[row['period_start']] = _safe_float(row['value'])

    def s(field: str | None) -> list[float | None]:
        if not field:
            return [None] * len(months)
        return [_pct_points((summary_by_month.get(m) or {}).get(field)) for m in months]

    rows = []
    for label_key, summary_field, mode, fmt in _MACRO_ROW_DEFS:
        if label_key == 'macro.trade_balance':
            exp = fact_by_metric.get('export_tong_xuat_khau_gia_tri_thang', {})
            imp = fact_by_metric.get('import_tong_nhap_khau_gia_tri_thang', {})
            values = []
            for m in months:
                e, i = exp.get(m), imp.get(m)
                values.append((e - i) / 1000 if e is not None and i is not None else None)
            rows.append({'label_key': label_key, 'mode': mode, 'format': fmt, 'values': values})
            continue
        if label_key in ('macro.fx_vcb_sell', 'macro.fx_free_sell'):
            metric = ('fx_ban_vnd_usd_vcb' if label_key == 'macro.fx_vcb_sell'
                      else 'fx_ban_vnd_usd_free_market')
            series = fact_by_metric.get(metric, {})
            values = [series.get(m) for m in months]
            class_values = []
            for m in months:
                cur, prev = series.get(m), series.get(_add_months(m, -1))
                class_values.append((cur / prev - 1) * 100 if cur is not None and prev else None)
            rows.append({'label_key': label_key, 'mode': mode, 'format': fmt,
                         'values': values, 'class_values': class_values})
            continue
        if label_key == 'macro.pmi':
            values = [_safe_float((summary_by_month.get(m) or {}).get('pmi')) for m in months]
            rows.append({'label_key': label_key, 'mode': mode, 'format': fmt, 'values': values})
            continue
        rows.append({'label_key': label_key, 'mode': mode, 'format': fmt, 'values': s(summary_field)})

    return {'months': [m.strftime('%Y-%m') for m in months], 'rows': rows}


def _fetch_macro_block(latest_trading_date: date) -> dict[str, Any]:
    # lock to month start of latest trading_date
    latest_month = date(latest_trading_date.year, latest_trading_date.month, 1)
    start = _add_months(latest_month, -6)
    obs_start = _add_months(start, -1)  # we need m-1 for FX MoM
    summary_fields = [f for _, f, _, _ in _MACRO_ROW_DEFS if f]
    cols = ', '.join(['period_start', *summary_fields])
    fx_codes = ['export_tong_xuat_khau_gia_tri_thang',
                'import_tong_nhap_khau_gia_tri_thang',
                'fx_ban_vnd_usd_vcb',
                'fx_ban_vnd_usd_free_market']

    with connection.cursor() as cur:
        cur.execute("SET statement_timeout TO '20s'")
        cur.execute(
            f"SELECT {cols} FROM core_macro.macro_summary_monthly "
            f"WHERE period_start BETWEEN %s AND %s ORDER BY period_start",
            [start, latest_month],
        )
        names = [c[0] for c in cur.description]
        summary_rows = [dict(zip(names, r)) for r in cur.fetchall()]
        cur.execute(
            "SELECT metric_code, period_start, value FROM core_macro.macro_observation_fact "
            "WHERE metric_code = ANY(%s) AND period_start BETWEEN %s AND %s",
            [fx_codes, obs_start, latest_month],
        )
        fact_rows = [{'metric_code': mc, 'period_start': ps, 'value': v} for mc, ps, v in cur.fetchall()]

    return _build_macro_block(summary_rows, fact_rows, latest_month)
```

- [ ] **Step 4: Re-run test** — should pass.

---

## Task 2: Backend — index returns table + liquidity panel

Replace [index_returns()](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1089) and [liquidity_snapshot()](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1119) using only CLAW DB tables.

Index closing values come from index_groups (Task 0 Step 2 selected the source). For `VNINDEX` we aggregate via the `com_group_code = 'VNINDEX'` membership across `market_daily.price_history` + `market_daily.valuation_snapshot.market_cap` (price-weighted close). Cache this aggregate in a CTE because the same series is reused by liquidity, breadth, and valuation panels.

Liquidity uses `SUM(market_daily.equity_trading_stats.total_value)` over the VNINDEX universe per trading day, then computes MA20 / MA60 in Python. Foreign net = `SUM(foreign_buy_value - foreign_sell_value)` for the latest day.

**Files:**

- Modify: `backend/clawdata/big_snapshot_queries.py`
- Modify: `backend/clawdata/tests.py`

- [ ] **Step 1: Write the failing test**

```python
class BigSnapshotIndexAndLiquidityTests(SimpleTestCase):
    def test_index_returns_computes_ytd_and_monthly(self):
        from clawdata.big_snapshot_queries import _compute_index_returns
        from datetime import date
        history = [
            (date(2024, 12, 31), 1200.0),
            (date(2025, 12, 31), 1300.0),
            (date(2026,  1, 31), 1320.0),
            (date(2026,  2, 28), 1290.0),
            (date(2026,  3, 31), 1335.0),
        ]
        out = _compute_index_returns(history)
        assert abs(out['monthly']['01/2026'] - (1320/1300 - 1)) < 1e-9
        assert abs(out['monthly']['02/2026'] - (1290/1320 - 1)) < 1e-9
        assert abs(out['ytd'] - (1335/1300 - 1)) < 1e-9
        assert abs(out['year_2025'] - (1300/1200 - 1)) < 1e-9

    def test_liquidity_snapshot_aggregates_ma(self):
        from clawdata.big_snapshot_queries import _compute_liquidity_snapshot
        from datetime import date, timedelta
        history = []
        base = date(2026, 4, 1)
        for i in range(60):
            history.append((base + timedelta(days=i), 1.0e13 + i * 1.0e11))
        foreign_net = -2.4e11
        snap = _compute_liquidity_snapshot(history, foreign_net)
        assert snap['latest_value'] == history[-1][1]
        assert abs(snap['ma20'] - sum(v for _, v in history[-20:]) / 20) < 1e-3
        assert abs(snap['ma60'] - sum(v for _, v in history) / 60) < 1e-3
        assert snap['foreign_net'] == foreign_net
        assert snap['history'][-1]['value'] == history[-1][1]
```

- [ ] **Step 2: Run test to confirm failure.**

- [ ] **Step 3: Implementation**

Add to `big_snapshot_queries.py`:

```python
def _compute_index_returns(history: list[tuple[date, float]]) -> dict[str, Any]:
    history = sorted(history)
    if not history:
        return {'monthly': {}, 'ytd': None, 'year_2025': None}
    by_month: dict[tuple[int, int], tuple[date, float]] = {}
    for d, v in history:
        by_month[(d.year, d.month)] = (d, v)
    last_d, last_v = history[-1]
    monthly: dict[str, float | None] = {}
    for m in range(1, last_d.month + 1):
        end = by_month.get((last_d.year, m))
        prev = by_month.get((last_d.year - 1, 12)) if m == 1 else by_month.get((last_d.year, m - 1))
        if end and prev and prev[1]:
            monthly[f"{m:02d}/{last_d.year}"] = end[1] / prev[1] - 1
    py = by_month.get((last_d.year - 1, 12))
    ytd = last_v / py[1] - 1 if py and py[1] else None
    end_2025 = by_month.get((2025, 12))
    end_2024 = by_month.get((2024, 12))
    year_2025 = end_2025[1] / end_2024[1] - 1 if end_2025 and end_2024 and end_2024[1] else None
    return {'monthly': monthly, 'ytd': ytd, 'year_2025': year_2025}


def _compute_liquidity_snapshot(history: list[tuple[date, float]], foreign_net: float | None) -> dict[str, Any]:
    history = sorted(history)
    if not history:
        return {'latest_value': None, 'ma20': None, 'ma60': None, 'vs_ma20': None,
                'foreign_net': foreign_net, 'history': []}
    vals = [v for _, v in history]
    ma20 = sum(vals[-20:]) / min(20, len(vals)) if vals else None
    ma60 = sum(vals[-60:]) / min(60, len(vals)) if vals else None
    latest = vals[-1]
    return {
        'latest_value': latest,
        'ma20': ma20,
        'ma60': ma60,
        'vs_ma20': latest / ma20 - 1 if ma20 else None,
        'foreign_net': foreign_net,
        'history': [{'date': d.isoformat(), 'value': v} for d, v in history[-60:]],
    }


def _fetch_index_returns_and_liquidity(con_cursor, latest_trading_date: date) -> tuple[list[dict], dict[str, Any]]:
    # Build a market-cap-weighted VNINDEX-style series per index group from
    # equity_core.stock_profile.com_group_code. If Task 0 found a dedicated
    # index_history table, swap this CTE out for a SELECT against it.
    index_codes = ['VNINDEX', 'VN100', 'VN30', 'VNDIAMOND', 'VNFIN', 'VNCOND',
                   'VNIND', 'VNMAT', 'VNENE', 'VNHEAL', 'VNIT', 'VNREAL', 'VNUTI']
    con_cursor.execute(
        """
        SELECT sp.com_group_code AS code,
               ph.trading_date AS d,
               SUM(ph.close_price * COALESCE(vs.market_cap, 0)) /
                   NULLIF(SUM(COALESCE(vs.market_cap, 0)), 0) AS index_value
        FROM equity_core.stock_profile sp
        JOIN market_daily.price_history ph ON ph.symbol = sp.symbol
        LEFT JOIN market_daily.valuation_snapshot vs
          ON vs.symbol = sp.symbol AND vs.trading_date = ph.trading_date
        WHERE sp.com_group_code = ANY(%s)
          AND ph.trading_date >= %s
        GROUP BY sp.com_group_code, ph.trading_date
        ORDER BY sp.com_group_code, ph.trading_date
        """,
        [index_codes, date(latest_trading_date.year - 2, 1, 1)],
    )
    series_by_code: dict[str, list[tuple[date, float]]] = {}
    for code, d, v in con_cursor.fetchall():
        if v is None:
            continue
        series_by_code.setdefault(code, []).append((d, float(v)))

    indexes = []
    INDEX_LABELS = {
        'VNINDEX': 'VN INDEX', 'VN100': 'VN 100', 'VN30': 'VN 30',
        'VNDIAMOND': 'VN DIAMOND', 'VNFIN': 'VN FINANCIAL',
        'VNCOND': 'VN CONSUMER', 'VNIND': 'VN INDUSTRIAL',
        'VNMAT': 'VN MATERIAL', 'VNENE': 'VN ENERGY',
        'VNHEAL': 'VN HEALTH CARE', 'VNIT': 'VN IT',
        'VNREAL': 'VN REAL ESTATE', 'VNUTI': 'VN UTILITIES',
    }
    for code in index_codes:
        ret = _compute_index_returns(series_by_code.get(code, []))
        indexes.append({'code': code, 'label': INDEX_LABELS[code], **ret})

    # Liquidity: VNINDEX universe daily total_value over latest 60 trading days
    con_cursor.execute(
        """
        SELECT ets.trading_date, SUM(ets.total_value) AS total_value
        FROM market_daily.equity_trading_stats ets
        JOIN equity_core.stock_profile sp ON sp.symbol = ets.symbol
        WHERE sp.com_group_code = 'VNINDEX'
          AND ets.trading_date BETWEEN %s AND %s
        GROUP BY ets.trading_date
        ORDER BY ets.trading_date
        """,
        [latest_trading_date - timedelta(days=120), latest_trading_date],
    )
    liq_history = [(d, float(v) if v is not None else 0.0) for d, v in con_cursor.fetchall()]

    con_cursor.execute(
        """
        SELECT SUM(COALESCE(foreign_buy_value, 0) - COALESCE(foreign_sell_value, 0))
        FROM market_daily.equity_trading_stats ets
        JOIN equity_core.stock_profile sp ON sp.symbol = ets.symbol
        WHERE sp.com_group_code = 'VNINDEX' AND ets.trading_date = %s
        """,
        [latest_trading_date],
    )
    row = con_cursor.fetchone()
    foreign_net = float(row[0]) if row and row[0] is not None else None
    liquidity = _compute_liquidity_snapshot(liq_history, foreign_net)
    return indexes, liquidity
```

- [ ] **Step 4: Re-run tests** — pure helpers should pass; the DB-touching `_fetch_index_returns_and_liquidity` is exercised in Task 7 integration test.

---

## Task 3: Backend — VNINDEX P/E and P/B valuation series

Replace [vnindex_valuation()](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1151) and [valuation_chart()](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1936). The reference fetches `index-valuation` from Vietcap; we synthesize the same VNINDEX-level series from `equity_ratios.stock_ratios` (frequency='quarter') aggregated as a market-cap-weighted median per quarter, then forward-filled to daily on the closest trading date so the chart's x-axis matches the liquidity panel.

For Phase 1 we accept *quarterly granularity* on the chart (one point per quarter, 5 years = 20 points) instead of daily — the reference chart visually shows daily but is driven by quarterly fundamentals anyway. This avoids inventing daily P/E we don't have.

Compute mean / +1SD / +2SD / -1SD / -2SD over the 20-point window so the chart's stat lines match.

**Files:**

- Modify: `backend/clawdata/big_snapshot_queries.py`
- Modify: `backend/clawdata/tests.py`

- [ ] **Step 1: Write the failing test**

```python
class BigSnapshotValuationTests(SimpleTestCase):
    def test_valuation_stats_band_from_series(self):
        from clawdata.big_snapshot_queries import _valuation_band
        vals = [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0, 19.0]
        band = _valuation_band([(None, v) for v in vals])
        assert abs(band['average'] - 14.5) < 1e-9
        assert band['plus_one_sd'] > band['average']
        assert band['minus_one_sd'] < band['average']
        assert band['plus_two_sd'] > band['plus_one_sd']

    def test_valuation_band_handles_empty(self):
        from clawdata.big_snapshot_queries import _valuation_band
        band = _valuation_band([])
        assert band['average'] is None
        assert band['values'] == []
```

- [ ] **Step 2: Run test to confirm failure.**

- [ ] **Step 3: Implementation**

```python
import statistics


def _valuation_band(points: list[tuple[Any, float]]) -> dict[str, Any]:
    values = [v for _, v in points if v is not None]
    if not values:
        return {'values': [], 'average': None,
                'plus_one_sd': None, 'plus_two_sd': None,
                'minus_one_sd': None, 'minus_two_sd': None}
    avg = statistics.fmean(values)
    sd = statistics.pstdev(values) if len(values) > 1 else 0.0
    return {
        'values': [{'date': d.isoformat() if d else None, 'value': v} for d, v in points if v is not None],
        'average': avg,
        'plus_one_sd':  avg + sd,
        'plus_two_sd':  avg + 2 * sd,
        'minus_one_sd': avg - sd,
        'minus_two_sd': avg - 2 * sd,
    }


def _fetch_valuation_pe_pb(con_cursor, latest_trading_date: date) -> dict[str, Any]:
    # Quarterly market-cap-weighted median P/E and P/B over the last 5 years
    # for the VNINDEX universe. We use median (not mean) to dampen outliers,
    # matching build_report.aggregate_sector_row's bounded_median pattern.
    con_cursor.execute(
        """
        WITH ranked AS (
            SELECT sr.year, sr.period, sr.symbol,
                   sr.pe, sr.pb, sr.market_cap,
                   make_date(sr.year, sr.period * 3, 1) AS qdate
            FROM equity_ratios.stock_ratios sr
            JOIN equity_core.stock_profile sp ON sp.symbol = sr.symbol
            WHERE sr.frequency = 'quarter'
              AND sp.com_group_code = 'VNINDEX'
              AND sr.year >= %s
              AND sr.pe BETWEEN 0 AND 200
              AND sr.pb BETWEEN 0 AND 20
        )
        SELECT qdate,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY pe) AS pe_med,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY pb) AS pb_med
        FROM ranked
        GROUP BY qdate
        ORDER BY qdate
        """,
        [latest_trading_date.year - 5],
    )
    pe_points: list[tuple[date, float]] = []
    pb_points: list[tuple[date, float]] = []
    for d, pe, pb in con_cursor.fetchall():
        if pe is not None:
            pe_points.append((d, float(pe)))
        if pb is not None:
            pb_points.append((d, float(pb)))
    return {'pe': _valuation_band(pe_points), 'pb': _valuation_band(pb_points)}
```

- [ ] **Step 4: Re-run tests** — should pass.

---

## Task 4: Backend — Q1 earnings pulse + VN30 earnings

Translate [q1_earnings_from_db()](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L353) and [vn30_earnings_from_db()](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L470) verbatim. The Python code already reads from PG via `claw_db.connect_report()` — we lift the SQL into Django's `connection` and emit JSON.

**Files:**

- Modify: `backend/clawdata/big_snapshot_queries.py`
- Modify: `backend/clawdata/tests.py`

- [ ] **Step 1: Write the failing test**

```python
class BigSnapshotEarningsTests(SimpleTestCase):
    def test_summarize_q1_earnings_groups_by_sector(self):
        from clawdata.big_snapshot_queries import _summarize_q1_earnings
        rows = [
            {'symbol': 'VCB', 'name': 'Vietcombank', 'sector': 'Ngân hàng',
             'revenue': 1.0e13, 'net_income': 3.0e12,
             'revenue_prev': 9.0e12, 'net_income_prev': 2.5e12},
            {'symbol': 'VPB', 'name': 'VPBank', 'sector': 'Ngân hàng',
             'revenue': 8.0e12, 'net_income': 2.0e12,
             'revenue_prev': 7.0e12, 'net_income_prev': 1.5e12},
            {'symbol': 'VHM', 'name': 'Vinhomes', 'sector': 'Bất động sản',
             'revenue': 5.0e12, 'net_income': 1.0e12,
             'revenue_prev': 6.0e12, 'net_income_prev': 1.5e12},
        ]
        out = _summarize_q1_earnings(rows)
        assert out['reported_count'] == 3
        sector_names = [s['sector'] for s in out['sectors']]
        assert 'Ngân hàng' in sector_names
        assert out['positive_count'] >= 1

    def test_summarize_q1_earnings_handles_empty(self):
        from clawdata.big_snapshot_queries import _summarize_q1_earnings
        out = _summarize_q1_earnings([])
        assert out['reported_count'] == 0
        assert out['sectors'] == []
        assert out['top_pos'] == []
```

- [ ] **Step 2: Run test to confirm failure.**

- [ ] **Step 3: Implementation**

```python
def _yoy(cur: float | None, prev: float | None) -> float | None:
    if cur is None or prev is None or abs(prev) < 1:
        return None
    return cur / prev - 1


def _summarize_q1_earnings(rows: list[dict]) -> dict[str, Any]:
    if not rows:
        return {
            'reported_count': 0, 'total_revenue': 0, 'total_net_income': 0,
            'revenue_yoy': None, 'profit_yoy': None,
            'positive_count': 0, 'negative_count': 0, 'loss_count': 0,
            'turnaround_count': 0, 'profit_to_loss_count': 0,
            'sectors': [], 'top_pos': [], 'top_neg': [],
        }
    for r in rows:
        r['profit_yoy'] = _yoy(r.get('net_income'), r.get('net_income_prev'))
        r['revenue_yoy'] = _yoy(r.get('revenue'), r.get('revenue_prev'))

    total_rev = sum(r.get('revenue') or 0 for r in rows)
    total_rev_prev = sum(r.get('revenue_prev') or 0 for r in rows)
    total_ni = sum(r.get('net_income') or 0 for r in rows)
    total_prev = sum(r.get('net_income_prev') or 0 for r in rows)

    sector_map: dict[str, list[dict]] = {}
    for r in rows:
        sector_map.setdefault(r.get('sector') or 'N/A', []).append(r)
    sectors = []
    for name, items in sector_map.items():
        ni = sum(x.get('net_income') or 0 for x in items)
        prev = sum(x.get('net_income_prev') or 0 for x in items)
        pos = sum(1 for x in items if (x.get('profit_yoy') or -999) > 0)
        sectors.append({
            'sector': name, 'count': len(items), 'net_income': ni,
            'profit_yoy': _yoy(ni, prev),
            'positive_ratio': pos / len(items) if items else None,
        })
    sectors.sort(key=lambda x: abs(x['net_income'] or 0), reverse=True)

    ranked = [r for r in rows if r['profit_yoy'] is not None and abs(r.get('net_income_prev') or 0) > 5e9]
    top_pos = sorted(ranked, key=lambda x: x['profit_yoy'], reverse=True)[:10]
    top_neg = sorted(ranked, key=lambda x: x['profit_yoy'])[:10]

    return {
        'reported_count': len(rows),
        'total_revenue': total_rev,
        'revenue_yoy': _yoy(total_rev, total_rev_prev),
        'total_net_income': total_ni,
        'profit_yoy': _yoy(total_ni, total_prev),
        'positive_count': sum(1 for r in rows if (r['profit_yoy'] or -999) > 0),
        'negative_count': sum(1 for r in rows if (r['profit_yoy'] or 999) < 0),
        'loss_count': sum(1 for r in rows if (r.get('net_income') or 0) < 0),
        'turnaround_count': sum(1 for r in rows
                                if (r.get('net_income') or 0) > 0 and (r.get('net_income_prev') or 0) < 0),
        'profit_to_loss_count': sum(1 for r in rows
                                    if (r.get('net_income') or 0) < 0 and (r.get('net_income_prev') or 0) > 0),
        'sectors': sectors[:12],
        'top_pos': top_pos,
        'top_neg': top_neg,
    }


def _fetch_q1_earnings(cur, year: int) -> dict[str, Any]:
    cur.execute(
        """
        WITH cur AS (
            SELECT sr.symbol, sr.revenue, sr.net_income,
                   sp.organ_short_name AS name, ii.icb_name AS sector
            FROM equity_ratios.stock_ratios sr
            LEFT JOIN equity_core.stock_profile sp USING(symbol)
            LEFT JOIN equity_core.icb_industry ii ON sp.icb_code = ii.icb_code
            WHERE sr.frequency = 'quarter' AND sr.year = %s AND sr.period = 1
        ),
        prev AS (
            SELECT symbol, revenue AS revenue_prev, net_income AS net_income_prev
            FROM equity_ratios.stock_ratios
            WHERE frequency = 'quarter' AND year = %s AND period = 1
        )
        SELECT cur.symbol, cur.name, cur.sector,
               cur.revenue, cur.net_income,
               prev.revenue_prev, prev.net_income_prev
        FROM cur LEFT JOIN prev USING(symbol)
        WHERE cur.net_income IS NOT NULL
        """,
        [year, year - 1],
    )
    cols = ['symbol', 'name', 'sector', 'revenue', 'net_income', 'revenue_prev', 'net_income_prev']
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    return _summarize_q1_earnings(rows)


def _fetch_vn30_earnings(cur, year: int) -> list[dict]:
    cur.execute(
        """
        WITH cur AS (
            SELECT sr.symbol, sr.revenue, sr.net_income, sr.market_cap,
                   sp.organ_short_name AS name
            FROM equity_ratios.stock_ratios sr
            JOIN equity_core.stock_profile sp ON sp.symbol = sr.symbol
            WHERE sr.frequency='quarter' AND sr.year=%s AND sr.period=1
              AND sp.com_group_code = 'VN30'
        ),
        prev AS (
            SELECT symbol, revenue AS revenue_prev, net_income AS net_income_prev
            FROM equity_ratios.stock_ratios
            WHERE frequency='quarter' AND year=%s AND period=1
        )
        SELECT cur.symbol, cur.name, cur.revenue, cur.net_income,
               prev.revenue_prev, prev.net_income_prev, cur.market_cap
        FROM cur LEFT JOIN prev USING(symbol)
        ORDER BY cur.net_income DESC NULLS LAST
        """,
        [year, year - 1],
    )
    cols = ['symbol', 'name', 'revenue', 'net_income', 'revenue_prev', 'net_income_prev', 'market_cap']
    out = []
    for r in cur.fetchall():
        d = dict(zip(cols, r))
        d['profit_yoy'] = _yoy(d['net_income'], d['net_income_prev'])
        d['revenue_yoy'] = _yoy(d['revenue'], d['revenue_prev'])
        out.append(d)
    return out
```

- [ ] **Step 4: Re-run tests** — should pass.

---

## Task 5: Backend — top-10 market cap + ICB L3 sector table + sector details

Replace the three biggest visual blocks of the reference report. All three pull from the same JOIN of `equity_core.stock_profile` + `market_daily.valuation_snapshot` (latest trading day) + `equity_ratios.stock_ratios` (latest quarter) + `equity_ratios.icb_ratios` (annual 5-year window for benchmark ranges) + `market_daily.price_history` (1Y price low/high + last-20-day mini-spark for the sector table).

The sector-detail "metrics" pick is preserved from [SECTOR_METRIC_CANDIDATES](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L813); copy that mapping into the new module verbatim — it's domain knowledge, not derivable from data.

**Files:**

- Modify: `backend/clawdata/big_snapshot_queries.py`
- Modify: `backend/clawdata/tests.py`

- [ ] **Step 1: Write the failing test**

```python
class BigSnapshotSectorTests(SimpleTestCase):
    def test_choose_sector_metrics_picks_bank_metrics_for_8350(self):
        from clawdata.big_snapshot_queries import (
            _choose_sector_metrics, SECTOR_METRIC_CANDIDATES,
        )
        coverage = {
            'nim': {'count': 5}, 'npl_ratio': {'count': 5},
            'coverage_ratio': {'count': 5}, 'cost_to_income': {'count': 5},
            'loan_deposit': {'count': 5}, 'credit_growth': {'count': 5},
        }
        chosen = _choose_sector_metrics('8350', coverage)
        cols = [m[1] for m in chosen]
        assert 'nim' in cols and 'npl_ratio' in cols
        assert len(chosen) <= 6

    def test_choose_sector_metrics_falls_back_when_coverage_low(self):
        from clawdata.big_snapshot_queries import _choose_sector_metrics
        chosen = _choose_sector_metrics('8350', {})
        assert chosen == []  # nothing meets the >=3 coverage bar

    def test_aggregate_sector_band_clips_outliers(self):
        from clawdata.big_snapshot_queries import _icb_metric_band
        # build 5 yearly rows; pe outlier (300) should be excluded by the
        # 0..200 clip mirroring build_report.sector_metric_ranges
        rows = [
            {'year': y, 'pe': pe, 'pb': 1.5}
            for y, pe in zip([2022, 2023, 2024, 2025, 2026], [12, 13, 300, 14, 15])
        ]
        band = _icb_metric_band(rows, 'pe', clip=(0, 200))
        assert band['min'] == 12 and band['max'] == 15
        assert band['count'] == 4
```

- [ ] **Step 2: Run test to confirm failure.**

- [ ] **Step 3: Implementation**

Copy the metric-candidate constants verbatim from `build_report.py` (BANK_METRICS, REAL_ESTATE_METRICS, ..., SECTOR_METRIC_CANDIDATES dict) into `big_snapshot_queries.py` as module-level constants. Add helper + fetchers:

```python
def _icb_metric_band(rows: list[dict], col: str,
                     clip: tuple[float, float] | None = None) -> dict[str, Any]:
    rows = sorted(rows, key=lambda r: r.get('year') or 0)
    vals: list[float] = []
    for r in rows:
        v = _safe_float(r.get(col))
        if v is None:
            continue
        if clip and not (clip[0] < v <= clip[1]):
            continue
        vals.append(v)
    return {
        'current': vals[-1] if vals else None,
        'min': min(vals) if vals else None,
        'max': max(vals) if vals else None,
        'count': len(vals),
    }


def _choose_sector_metrics(icb_code: str, coverage: dict[str, dict]) -> list[tuple[str, str, str]]:
    candidates = SECTOR_METRIC_CANDIDATES.get(icb_code, ASSET_LIGHT_METRICS)
    out = []
    for label, col, kind in candidates:
        if (coverage.get(col, {}).get('count') or 0) >= 3:
            out.append((label, col, kind))
        if len(out) >= 6:
            break
    return out


def _fetch_top10_market_cap(cur, latest_trading_date: date) -> list[dict]:
    cur.execute(
        """
        WITH lq AS (
            SELECT DISTINCT ON (symbol) symbol, pe, pb
            FROM equity_ratios.stock_ratios
            WHERE frequency = 'quarter'
            ORDER BY symbol, year DESC, period DESC
        ),
        py AS (
            SELECT symbol,
                   max(high_price) AS high_1y,
                   min(low_price) AS low_1y
            FROM market_daily.price_history
            WHERE trading_date BETWEEN %s AND %s
            GROUP BY symbol
        )
        SELECT vs.symbol, sp.organ_short_name AS name, vs.market_cap,
               lq.pe, lq.pb,
               ph.close_price AS price, py.low_1y, py.high_1y,
               vs.foreign_room, vs.outstanding_shares, vs.free_float
        FROM market_daily.valuation_snapshot vs
        JOIN equity_core.stock_profile sp USING(symbol)
        LEFT JOIN lq USING(symbol)
        LEFT JOIN py USING(symbol)
        LEFT JOIN market_daily.price_history ph
          ON ph.symbol = vs.symbol AND ph.trading_date = vs.trading_date
        WHERE vs.trading_date = %s
          AND vs.market_cap IS NOT NULL
        ORDER BY vs.market_cap DESC
        LIMIT 10
        """,
        [latest_trading_date - timedelta(days=400), latest_trading_date, latest_trading_date],
    )
    cols = ['symbol', 'name', 'market_cap', 'pe', 'pb', 'price',
            'price_low_1y', 'price_high_1y',
            'foreign_room', 'outstanding_shares', 'free_float']
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    # compute total market cap once for sector_weight
    cur.execute(
        "SELECT SUM(market_cap) FROM market_daily.valuation_snapshot WHERE trading_date = %s",
        [latest_trading_date],
    )
    total = _safe_float(cur.fetchone()[0]) or 0
    out = []
    for i, r in enumerate(rows, 1):
        room_pct = None
        if r['foreign_room'] is not None and r['outstanding_shares']:
            room_pct = float(r['foreign_room']) / float(r['outstanding_shares'])
        ff_pct = None
        if r['free_float'] is not None and r['outstanding_shares']:
            ff_pct = float(r['free_float']) / float(r['outstanding_shares'])
        out.append({
            'rank': i,
            'symbol': r['symbol'], 'name': r['name'],
            'market_cap': _safe_float(r['market_cap']),
            'pe': _safe_float(r['pe']), 'pb': _safe_float(r['pb']),
            'price': _safe_float(r['price']),
            'price_low_1y': _safe_float(r['price_low_1y']),
            'price_high_1y': _safe_float(r['price_high_1y']),
            'foreign_room_pct': room_pct,
            'free_float_pct': ff_pct,
            'sector_weight': float(r['market_cap']) / total if r['market_cap'] and total else None,
        })
    return out
```

The sector table + sector details share fetchers; document the exact SQL in this section but expect each `_fetch_icb_l3_sectors` and `_fetch_sector_details` to live in `big_snapshot_queries.py` returning the JSON shape from the Data Contract. Both can reuse a `_fetch_icb_metric_coverage` helper that runs the 5-year `equity_ratios.icb_ratios` aggregate once per request and is passed by reference.

- [ ] **Step 4: Re-run tests** — should pass.

---

## Task 6: Backend — market-watch panels (foreign / proprietary / breadth / impact / allocation)

Replace the five panels rendered by [render_foreign_panel](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1645), [render_proprietary_panel](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1661), [render_impact_panel](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1679), [render_allocation_panel](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1685), and [render_breadth_panel](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1819) with DB-driven equivalents.

The existing [moneyflow_queries.py](../../backend/clawdata/moneyflow_queries.py) already provides foreign + proprietary aggregates with the right shape — reuse `_fetch_top_foreign`, `_fetch_top_proprietary`, and the trend builder rather than rewriting them. Wrap them via thin adapters in `big_snapshot_queries.py` that also produce a 6-month historical series (one bar per month) for the combo charts.

**Files:**

- Modify: `backend/clawdata/big_snapshot_queries.py`
- Modify: `backend/clawdata/tests.py`

- [ ] **Step 1: Write the failing test**

```python
class BigSnapshotMarketWatchTests(SimpleTestCase):
    def test_compute_index_impact_weights_change_by_market_cap(self):
        from clawdata.big_snapshot_queries import _compute_index_impact
        rows = [
            {'symbol': 'A', 'market_cap': 100.0, 'pct_price_change': 0.02},
            {'symbol': 'B', 'market_cap': 100.0, 'pct_price_change': -0.01},
            {'symbol': 'C', 'market_cap':  50.0, 'pct_price_change': 0.04},
        ]
        out = _compute_index_impact(rows, top_n=2)
        # B is the only negative, so top_down has exactly one entry
        assert len(out['top_up']) == 2
        assert len(out['top_down']) == 1
        assert out['top_up'][0]['symbol'] in {'A', 'C'}

    def test_breadth_ema200_window_yields_pct(self):
        from clawdata.big_snapshot_queries import _compute_breadth_ema200
        # 4 symbols, 250 trading days each. Last close above EMA200 for 3/4.
        from datetime import date, timedelta
        history = []
        base = date(2025, 1, 1)
        for sym in ['A', 'B', 'C', 'D']:
            for i in range(250):
                close = 100 + (i if sym != 'D' else -i)
                history.append({'symbol': sym, 'trading_date': base + timedelta(days=i),
                                'close_price': float(close)})
        breadth = _compute_breadth_ema200(history)
        latest = breadth['history'][-1]
        assert latest['count'] == 3 and latest['total'] == 4
        assert abs(latest['percent'] - 0.75) < 1e-9

    def test_sector_allocation_groups_by_icb(self):
        from clawdata.big_snapshot_queries import _compute_sector_allocation
        rows = [
            {'icb_code': '8350', 'icb_name': 'Ngân hàng',
             'pct_price_change': 0.02, 'total_value': 1.0e12, 'count': 1, 'count_pos': 1, 'count_neg': 0, 'count_flat': 0},
            {'icb_code': '8630', 'icb_name': 'Bất động sản',
             'pct_price_change': -0.01, 'total_value': 0.5e12, 'count': 1, 'count_pos': 0, 'count_neg': 1, 'count_flat': 0},
        ]
        out = _compute_sector_allocation(rows)
        assert len(out) == 2
        assert out[0]['icb_change_percent'] >= out[1]['icb_change_percent']
```

- [ ] **Step 2: Run test to confirm failure.**

- [ ] **Step 3: Implementation outline**

```python
def _compute_index_impact(rows: list[dict], top_n: int = 10) -> dict[str, Any]:
    total_cap = sum(_safe_float(r.get('market_cap')) or 0 for r in rows) or 1
    enriched = []
    for r in rows:
        cap = _safe_float(r.get('market_cap')) or 0
        chg = _safe_float(r.get('pct_price_change')) or 0
        enriched.append({
            'symbol': r.get('symbol'),
            'impact': (cap / total_cap) * chg,
            'pct_price_change': chg,
        })
    up = sorted([e for e in enriched if e['impact'] > 0], key=lambda x: x['impact'], reverse=True)[:top_n]
    down = sorted([e for e in enriched if e['impact'] < 0], key=lambda x: x['impact'])[:top_n]
    return {'top_up': up, 'top_down': down}


def _compute_breadth_ema200(history: list[dict]) -> dict[str, Any]:
    by_symbol: dict[str, list[tuple[date, float]]] = {}
    for r in history:
        by_symbol.setdefault(r['symbol'], []).append((r['trading_date'], float(r['close_price'])))
    # build per-day counts of "close > EMA200"
    daily: dict[date, list[bool]] = {}
    for sym, points in by_symbol.items():
        points.sort()
        ema = None
        alpha = 2 / 201
        for d, c in points:
            ema = c if ema is None else ema + alpha * (c - ema)
            if len(points) >= 200:
                daily.setdefault(d, []).append(c > ema)
    out_history = []
    for d in sorted(daily.keys()):
        flags = daily[d]
        out_history.append({
            'date': d.isoformat(),
            'count': sum(1 for f in flags if f),
            'total': len(flags),
            'percent': sum(1 for f in flags if f) / len(flags) if flags else None,
        })
    return {'history': out_history}


def _compute_sector_allocation(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        out.append({
            'icb_code': r['icb_code'],
            'icb_name': r['icb_name'],
            'icb_change_percent': _safe_float(r.get('pct_price_change')),
            'total_value': _safe_float(r.get('total_value')),
            'count': r.get('count'), 'count_pos': r.get('count_pos'),
            'count_neg': r.get('count_neg'), 'count_flat': r.get('count_flat'),
        })
    out.sort(key=lambda r: r['icb_change_percent'] or -999, reverse=True)
    return out


def _fetch_market_watch(cur, latest_trading_date: date) -> dict[str, Any]:
    # Index impact — pulls latest trading day pct_price_change × market_cap
    cur.execute(
        """
        SELECT ets.symbol, ets.pct_price_change, vs.market_cap
        FROM market_daily.equity_trading_stats ets
        JOIN equity_core.stock_profile sp ON sp.symbol = ets.symbol
        LEFT JOIN market_daily.valuation_snapshot vs
          ON vs.symbol = ets.symbol AND vs.trading_date = ets.trading_date
        WHERE ets.trading_date = %s
          AND sp.com_group_code = 'VNINDEX'
        """,
        [latest_trading_date],
    )
    impact_rows = [{'symbol': s, 'pct_price_change': p, 'market_cap': mc} for s, p, mc in cur.fetchall()]

    # Foreign + proprietary 6-month monthly bars + top-net YTD lists
    six_months_ago = date(latest_trading_date.year, max(1, latest_trading_date.month - 5), 1)
    cur.execute(
        """
        SELECT date_trunc('month', trading_date)::date AS m,
               SUM(foreign_buy_value) AS buy_v, SUM(foreign_sell_value) AS sell_v,
               SUM(foreign_buy_volume) AS buy_q, SUM(foreign_sell_volume) AS sell_q
        FROM market_daily.equity_trading_stats
        WHERE trading_date BETWEEN %s AND %s
        GROUP BY m ORDER BY m
        """,
        [six_months_ago, latest_trading_date],
    )
    foreign_history = [
        {'date': m.isoformat(), 'buy_value': _safe_float(bv), 'sell_value': _safe_float(sv),
         'buy_volume': _safe_float(bq), 'sell_volume': _safe_float(sq)}
        for m, bv, sv, bq, sq in cur.fetchall()
    ]
    # YTD top net
    cur.execute(
        """
        SELECT symbol, SUM(foreign_buy_value - foreign_sell_value) AS net
        FROM market_daily.equity_trading_stats
        WHERE trading_date BETWEEN %s AND %s
        GROUP BY symbol ORDER BY net DESC NULLS LAST LIMIT 10
        """,
        [date(latest_trading_date.year, 1, 1), latest_trading_date],
    )
    top_net_buy = [{'symbol': s, 'net': float(n)} for s, n in cur.fetchall() if n is not None]
    cur.execute(
        """
        SELECT symbol, SUM(foreign_buy_value - foreign_sell_value) AS net
        FROM market_daily.equity_trading_stats
        WHERE trading_date BETWEEN %s AND %s
        GROUP BY symbol ORDER BY net ASC NULLS LAST LIMIT 10
        """,
        [date(latest_trading_date.year, 1, 1), latest_trading_date],
    )
    top_net_sell = [{'symbol': s, 'net': float(n)} for s, n in cur.fetchall() if n is not None]

    # Proprietary monthly bars
    cur.execute(
        """
        SELECT date_trunc('month', trading_date)::date AS m,
               SUM(total_buy_value) AS buy_v, SUM(total_sell_value) AS sell_v,
               SUM(total_buy_volume) AS buy_q, SUM(total_sell_volume) AS sell_q
        FROM market_daily.proprietary_trading_daily
        WHERE trading_date BETWEEN %s AND %s
        GROUP BY m ORDER BY m
        """,
        [six_months_ago, latest_trading_date],
    )
    prop_history = [
        {'date': m.isoformat(), 'buy_value': _safe_float(bv), 'sell_value': _safe_float(sv),
         'buy_volume': _safe_float(bq), 'sell_volume': _safe_float(sq)}
        for m, bv, sv, bq, sq in cur.fetchall()
    ]
    # Reuse moneyflow_queries top-list helpers if available; otherwise mirror
    # the SQL from market_daily.proprietary_trading_top_daily.
    from clawdata import moneyflow_queries as mf
    top_prop_buy = mf._fetch_proprietary_top(cur, latest_trading_date, side='BUY', limit=10)
    top_prop_sell = mf._fetch_proprietary_top(cur, latest_trading_date, side='SELL', limit=10)

    # Sector allocation: per-ICB L3 latest-day change + breadth counts
    cur.execute(
        """
        SELECT ii.icb_code, ii.icb_name,
               AVG(ets.pct_price_change) AS pct_change,
               SUM(ets.total_value) AS total_value,
               COUNT(*) AS cnt,
               SUM(CASE WHEN ets.pct_price_change > 0 THEN 1 ELSE 0 END) AS pos,
               SUM(CASE WHEN ets.pct_price_change < 0 THEN 1 ELSE 0 END) AS neg,
               SUM(CASE WHEN ets.pct_price_change = 0 THEN 1 ELSE 0 END) AS flat
        FROM market_daily.equity_trading_stats ets
        JOIN equity_core.stock_profile sp ON sp.symbol = ets.symbol
        JOIN equity_core.icb_industry ii ON ii.icb_code = sp.icb_code AND ii.icb_level = 3
        WHERE ets.trading_date = %s
        GROUP BY ii.icb_code, ii.icb_name
        """,
        [latest_trading_date],
    )
    alloc_rows = [{'icb_code': c, 'icb_name': n, 'pct_price_change': p,
                   'total_value': tv, 'count': cnt, 'count_pos': pos,
                   'count_neg': neg, 'count_flat': flat}
                  for c, n, p, tv, cnt, pos, neg, flat in cur.fetchall()]

    # Breadth EMA200: 250-trading-day window for VNINDEX universe
    cur.execute(
        """
        SELECT ph.symbol, ph.trading_date, ph.close_price
        FROM market_daily.price_history ph
        JOIN equity_core.stock_profile sp ON sp.symbol = ph.symbol
        WHERE sp.com_group_code = 'VNINDEX'
          AND ph.trading_date BETWEEN %s AND %s
        """,
        [latest_trading_date - timedelta(days=420), latest_trading_date],
    )
    breadth_rows = [{'symbol': s, 'trading_date': d, 'close_price': c} for s, d, c in cur.fetchall()]

    return {
        'index_impact': _compute_index_impact(impact_rows),
        'foreign': {'history': foreign_history,
                    'top_net_buy': top_net_buy, 'top_net_sell': top_net_sell},
        'proprietary': {'history': prop_history,
                        'top_net_buy': top_prop_buy, 'top_net_sell': top_prop_sell},
        'sector_allocation': _compute_sector_allocation(alloc_rows),
        'breadth_ema200': _compute_breadth_ema200(breadth_rows),
    }
```

- [ ] **Step 4: Re-run tests** — pure helpers should pass.

---

## Task 7: Backend — entry point, view, URL, cache

Wire all section helpers behind a single `fetch_big_snapshot()` entry point and expose it as a DRF APIView.

**Files:**

- Modify: `backend/clawdata/big_snapshot_queries.py`
- Modify: `backend/clawdata/views.py`
- Modify: `backend/clawdata/urls.py`
- Modify: `backend/clawdata/cache.py`
- Modify: `backend/clawdata/tests.py`

- [ ] **Step 1: Add `BigSnapshotParams` and `fetch_big_snapshot`** to `big_snapshot_queries.py`:

```python
@dataclass(frozen=True)
class BigSnapshotParams:
    date: date | None = None  # None = latest available trading date
    lang: str = 'vi'

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'BigSnapshotParams':
        raw = (query.get('date') or '').strip()
        d = None
        if raw:
            try:
                d = date.fromisoformat(raw)
            except ValueError:
                d = None
        lang = (query.get('lang') or 'vi').strip().lower()
        if lang not in ('vi', 'en', 'cn', 'tw'):
            lang = 'vi'
        return cls(date=d, lang=lang)


def _resolve_latest_trading_date(cur) -> date | None:
    cur.execute("SELECT MAX(trading_date) FROM market_daily.equity_trading_stats")
    row = cur.fetchone()
    return row[0] if row and row[0] else None


def _resolve_latest_quarter(cur) -> tuple[int, int] | None:
    cur.execute(
        """
        SELECT year, period
        FROM equity_ratios.stock_ratios
        WHERE frequency='quarter'
        GROUP BY year, period
        ORDER BY year DESC, period DESC LIMIT 1
        """
    )
    row = cur.fetchone()
    return (int(row[0]), int(row[1])) if row else None


def fetch_big_snapshot(params: BigSnapshotParams) -> dict[str, Any]:
    with connection.cursor() as cur:
        cur.execute("SET statement_timeout TO '60s'")
        latest = params.date or _resolve_latest_trading_date(cur)
        if latest is None:
            return {'trading_date': None, 'error': 'no trading data available'}
        quarter = _resolve_latest_quarter(cur)
        macro = _fetch_macro_block(latest)
        indexes, liquidity = _fetch_index_returns_and_liquidity(cur, latest)
        valuation = _fetch_valuation_pe_pb(cur, latest)
        earnings_q1 = _fetch_q1_earnings(cur, quarter[0]) if quarter else {}
        vn30_earnings = _fetch_vn30_earnings(cur, quarter[0]) if quarter else []
        top10 = _fetch_top10_market_cap(cur, latest)
        sectors = _fetch_icb_l3_sectors(cur, latest)
        sector_details = _fetch_sector_details(cur, latest, sectors)
        market_watch = _fetch_market_watch(cur, latest)

    return {
        'trading_date': latest.isoformat(),
        'latest_quarter': {'year': quarter[0], 'period': quarter[1]} if quarter else None,
        'macro': macro,
        'index_returns': {'indexes': indexes},
        'liquidity': liquidity,
        'valuation': valuation,
        'earnings_q1': earnings_q1,
        'vn30_earnings': vn30_earnings,
        'top10_market_cap': top10,
        'icb_l3_sectors': sectors,
        'sector_details': sector_details,
        'market_watch': market_watch,
    }
```

- [ ] **Step 2: Add cache TTL** in `backend/clawdata/cache.py`:

```python
TTL_BIG_SNAPSHOT = 15 * 60  # 15 minutes; data only changes EOD
```

- [ ] **Step 3: Add view** to `backend/clawdata/views.py`:

```python
class ClawBigSnapshotView(APIView):
    def get(self, request):
        try:
            params = BigSnapshotParams.from_query(request.query_params)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)
        cache_key = f'big_snapshot:{params.date or "latest"}:{params.lang}'
        cached = cache.get(cache_key)
        if cached:
            return Response(cached)
        data = fetch_big_snapshot(params)
        cache.set(cache_key, data, TTL_BIG_SNAPSHOT)
        return Response(data)
```

Add the necessary imports (`BigSnapshotParams`, `fetch_big_snapshot`, `TTL_BIG_SNAPSHOT`).

- [ ] **Step 4: Register URL** in `backend/clawdata/urls.py`:

```python
from clawdata.views import ClawBigSnapshotView
# ...
path('snapshot/big/', ClawBigSnapshotView.as_view(), name='claw-big-snapshot'),
```

- [ ] **Step 5: Integration test** in `tests.py` (uses real DB connection — gate with `@skipIf(not os.environ.get('CLAW_PG_DSN'), 'requires CLAW DB')`):

```python
class BigSnapshotIntegrationTests(SimpleTestCase):
    @skipIf(not os.environ.get('CLAW_PG_DSN'), 'requires CLAW DB')
    def test_endpoint_returns_all_sections(self):
        from clawdata.big_snapshot_queries import fetch_big_snapshot, BigSnapshotParams
        out = fetch_big_snapshot(BigSnapshotParams())
        assert 'trading_date' in out and out['trading_date']
        for key in ['macro', 'index_returns', 'liquidity', 'valuation',
                    'earnings_q1', 'vn30_earnings', 'top10_market_cap',
                    'icb_l3_sectors', 'sector_details', 'market_watch']:
            assert key in out, f'missing section: {key}'
```

- [ ] **Step 6: Smoke-check the endpoint** locally:

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py runserver
# in another shell:
curl http://127.0.0.1:8000/api/v1/snapshot/big/ | python -m json.tool | findstr /R "trading_date latest_quarter"
```

Expected: response status 200 with all top-level keys present.

---

## Task 8: Frontend — hook + page shell

Lay the foundation: types, the React Query hook, and a page shell that just dumps `JSON.stringify(data)` so we can confirm the wire format end-to-end before wiring components.

**Files:**

- New: `frontend/src/lib/hooks/useBigSnapshot.ts`
- New: `frontend/src/pages/BigSnapshotPage.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/layout/TerminalLayout.tsx` (or top-nav component)

- [ ] **Step 1: Add types and hook** in `useBigSnapshot.ts`:

```ts
import { useQuery } from '@tanstack/react-query'
import { apiClient } from '../api/client'

export interface BigSnapshotMacroRow {
  label_key: string
  mode: 'positive' | 'pmi' | 'inverse' | 'inverse_cpi_yoy' | 'inverse_rate' | 'inverse_fx_mom'
  format: 'pct_point' | 'number' | 'usd_bn' | 'vnd'
  values: (number | null)[]
  class_values?: (number | null)[]
}

export interface BigSnapshotIndex {
  code: string
  label: string
  monthly: Record<string, number | null>
  ytd: number | null
  year_2025: number | null
}

export interface BigSnapshotLiquidity {
  latest_value: number | null
  ma20: number | null
  ma60: number | null
  vs_ma20: number | null
  foreign_net: number | null
  history: { date: string; value: number }[]
}

export interface BigSnapshotValuationBand {
  values: { date: string; value: number }[]
  average: number | null
  plus_one_sd: number | null
  plus_two_sd: number | null
  minus_one_sd: number | null
  minus_two_sd: number | null
}

export interface BigSnapshotResponse {
  trading_date: string
  latest_quarter: { year: number; period: number } | null
  macro: { months: string[]; rows: BigSnapshotMacroRow[] }
  index_returns: { indexes: BigSnapshotIndex[] }
  liquidity: BigSnapshotLiquidity
  valuation: { pe: BigSnapshotValuationBand; pb: BigSnapshotValuationBand }
  earnings_q1: any  // refine later
  vn30_earnings: any[]
  top10_market_cap: any[]
  icb_l3_sectors: any[]
  sector_details: any[]
  market_watch: any
}

export function useBigSnapshot(date?: string) {
  return useQuery<BigSnapshotResponse>({
    queryKey: ['big-snapshot', date ?? 'latest'],
    queryFn: () => apiClient.get('/snapshot/big/', { params: date ? { date } : {} }),
    staleTime: 15 * 60 * 1000,
  })
}
```

- [ ] **Step 2: Add page shell** in `BigSnapshotPage.tsx`:

```tsx
import { useBigSnapshot } from '../lib/hooks/useBigSnapshot'

export default function BigSnapshotPage() {
  const { data, isLoading, error } = useBigSnapshot()
  if (isLoading) return <div className="p-4">Loading…</div>
  if (error) return <div className="p-4 text-red-500">Error: {String(error)}</div>
  if (!data) return null
  return (
    <div className="p-4 space-y-4">
      <h1 className="text-xl font-bold">Big Snapshot — {data.trading_date}</h1>
      <pre className="text-xs overflow-auto max-h-[600px] bg-neutral-900 p-2 rounded">
        {JSON.stringify(data, null, 2)}
      </pre>
    </div>
  )
}
```

- [ ] **Step 3: Register the route** in `App.tsx` (lazy import):

```tsx
const BigSnapshotPage = lazy(() => import('./pages/BigSnapshotPage'))
// inside <Routes>:
<Route path="/snapshot" element={<BigSnapshotPage />} />
```

- [ ] **Step 4: Add "Big Snapshot" tab** to the top navigation in `TerminalLayout.tsx`. Reuse the existing tab pattern (Market / Screener / Statistics / Macro / Policy).

- [ ] **Step 5: Smoke test**:

```powershell
cd frontend
npm run dev
# open http://localhost:5173/snapshot
```

Confirm the JSON dump shows all eight top-level sections.

---

## Task 9: Frontend — render each panel

Replace the JSON dump with real components, one panel at a time. Keep the same component structure as the reference HTML so visual diffing is straightforward.

**Files:**

- New: `frontend/src/components/snapshot/MacroHeatmap.tsx`
- New: `frontend/src/components/snapshot/MarketIndexReturns.tsx`
- New: `frontend/src/components/snapshot/LiquidityValuationBlock.tsx`
- New: `frontend/src/components/snapshot/Q1EarningsPulse.tsx`
- New: `frontend/src/components/snapshot/Top10MarketCap.tsx`
- New: `frontend/src/components/snapshot/ICBL3SectorTable.tsx`
- New: `frontend/src/components/snapshot/SectorDetailBlock.tsx`
- New: `frontend/src/components/snapshot/atoms/{RangeBar,MiniSparkline,HeatCell,KpiCard}.tsx`
- Modify: `frontend/src/pages/BigSnapshotPage.tsx`

- [ ] **Step 1: Build atoms first**:
  - `RangeBar` — receives `{ current, min, max, digits }`; renders the gradient bar + pin + bounds the way `range_bar()` in [build_report.py](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1174) does. Copy the gradient stops verbatim from the reference CSS so colors match.
  - `MiniSparkline` — receives `{ points, width, height, tone }`; renders an SVG polyline matching `mini_sparkline()` ([build_report.py:677](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L677)).
  - `HeatCell` — receives `{ value, mode, format }`; computes class via the same thresholds as [macro_cell_class](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1034) and applies one of the existing terminal `--heat-*` CSS variables.
  - `KpiCard` — `{ label, value, hint? }`; matches the reference `.kpi` block.

- [ ] **Step 2: `MacroHeatmap`** — renders a `<table>` with one row per `BigSnapshotMacroRow`, one column per month plus the header label cell. Looks up `t(row.label_key, language)` via the existing i18n hook.

- [ ] **Step 3: `MarketIndexReturns`** — table with index rows and monthly + YTD + 2025 columns, color via `value_class` thresholds (positive green / negative red, but inverted to match Chinese convention used elsewhere in TRADINGWEB — see [PROJECT.md color convention](../../PROJECT.md)).

- [ ] **Step 4: `LiquidityValuationBlock`** — composes:
  - 5 KPI cards across the top (matches `liquidity_cards` in build_report.py).
  - One liquidity area chart (use `lightweight-charts` Area; data from `liquidity.history`).
  - Two valuation panels (P/E + P/B) side-by-side. Build with recharts `LineChart` + `ReferenceLine` for the SD bands; or hand-rolled SVG mirroring [valuation_chart()](../../../../../PyCharmMiscProject/CLAW/user_request/big_snapshot/build_report.py#L1936) — pick whichever reads cleaner in TS.
  - Market-watch grid: index impact / foreign / proprietary / sector allocation / breadth EMA200, each in its own card.

- [ ] **Step 5: `Q1EarningsPulse`** — KPI grid + sector breadth table + top winners/losers table + VN30 earnings table.

- [ ] **Step 6: `Top10MarketCap`** — table mirroring `top_rows` in build_report.py with `RangeBar` cells for P/E, P/B, and 1-year price.

- [ ] **Step 7: `ICBL3SectorTable`** — sortable table with all sector rows; the 4 valuation columns (PE/PB/ROE/ROA 5Y) render in a second row similar to the JS-driven `valuation-row` split in the reference HTML. Re-implement that split in JSX rather than runtime DOM manipulation.

- [ ] **Step 8: `SectorDetailBlock`** — for each entry in `sector_details`, render a collapsible section (closed by default) with the sector-specific metric columns + benchmark row.

- [ ] **Step 9: Wire into the page** — replace the JSON dump in `BigSnapshotPage.tsx` with the component composition matching the reference HTML order.

- [ ] **Step 10: Smoke-test in browser**:
  - Confirm dark-mode toggle still works (all colors come from CSS variables).
  - Confirm `cn` / `tw` languages render Chinese headings.
  - Spot-check 3 numbers against the reference HTML for the same trading date — they should match within rounding tolerance.

---

## Task 10: i18n labels + verification

**Files:**

- Modify: `frontend/src/lib/i18n/translations.ts`

- [ ] **Step 1: Add labels** for every visible heading and tooltip used by the new components. Group under `bigSnapshot.*` and `macro.*` namespaces. Cover all four languages (vi/en/cn/tw). At minimum:
  - `bigSnapshot.title`, `bigSnapshot.subtitle`
  - Section titles (`bigSnapshot.section.macro`, `.indexReturns`, `.liquidity`, `.valuation`, `.earnings`, `.top10`, `.sectors`, `.marketWatch`)
  - Macro row labels (`macro.real_gdp_yoy`, `macro.pmi`, … one per `_MACRO_ROW_DEFS` entry)
  - Sector-detail metric labels reused from the reference (NIM, COF, CASA, ROE, Credit, Deposit, LDR, NPL, etc.) — many of these may already exist in `screener.*`; reuse rather than duplicate.

- [ ] **Step 2: Backend tests pass**:

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py test clawdata.tests -v2
```

- [ ] **Step 3: Frontend builds**:

```powershell
cd frontend
npm run build
```

- [ ] **Step 4: Manual end-to-end smoke test**:
  1. Run backend (`python manage.py runserver`) and frontend (`npm run dev`).
  2. Open `/snapshot`.
  3. Confirm all eight sections render with non-empty data.
  4. Toggle language vi → en → cn → tw — confirm all labels translate.
  5. Toggle theme light → dark — confirm chart colors update via CSS variables.
  6. Open the Network panel and confirm `/api/v1/snapshot/big/` is called exactly once on first load (cache hit on refresh within 15 minutes).

- [ ] **Step 5: Compare against reference HTML** — open `user_request/big_snapshot/output/big_snapshot_20260603.html` side-by-side with the new tab loaded for the same date. Spot-check:
  - Macro heatmap cell colors and values
  - Top-10 market cap order and values
  - At least one sector detail block (e.g. Ngân hàng) — symbol list and metric values
  - Valuation P/E line position relative to SD bands

  Differences should be limited to the items called out in **Out of scope** above. Any other discrepancy is a bug — file it before merging.

---

## Risks & Open Questions

- **Index closing series**: if Task 0 finds no `market_daily.index_history` table, the market-cap-weighted aggregate from `price_history` × `valuation_snapshot` is a usable proxy but will drift slightly from official VNINDEX values during corporate actions. Document the drift in the panel subtitle. If a dedicated table exists later, swap the CTE.
- **EMA200 breadth cost**: pulling 420 days × ~400 symbols of `price_history` per request may be slow without an index on `(symbol, trading_date)` (this index almost certainly exists; verify). If P95 latency exceeds 2s, materialize a daily breadth table and read from it instead.
- **VN30 / VNINDEX membership**: relies on `com_group_code`. If group codes drift over time (e.g. periodic VN30 reshuffles update `stock_profile.com_group_code` retroactively), historical snapshots may pick up stocks not in the index on that date. Acceptable for Phase 1; for strict historical accuracy, switch to a point-in-time membership table when one becomes available.
- **Quarterly P/E granularity**: the chart will look "stair-stepped" vs the reference's daily series. If users complain, compute daily P/E as `latest_price × shares_out / TTM_net_income` per symbol, then aggregate — but this requires shares_out and TTM income joined to every trading day, which is a heavier lift.
- **Concurrent render with macro page**: `clawdata.macro_queries.fetch_macro_heatmap` already returns a single-period snapshot; this plan adds a separate 7-month rolling fetcher. They MUST stay independent — no shared state — so concurrent loads of `/macro` and `/snapshot` don't fight over connection pool.
- **First load latency**: the consolidated endpoint runs ~10 SQL statements. With a warm cache the page is instant; cold cache may take 3-5s on the VPS. Acceptable for an EOD report; if not, split into two endpoints (`/snapshot/big/quick` covering macro + indexes + liquidity + valuation, `/snapshot/big/details` covering top10 + sectors + market_watch) and let the frontend render progressively.
