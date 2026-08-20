# Fundamental Analysis Tab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a "Phân tích cơ bản" tab in CompanyDetail showing ~15 years of financial metrics as self-contained chart cards, with L3 industry comparison.

**Architecture:** A single backend endpoint (`/companies/{ticker}/fundamental/`) assembles company series (`stock_ratios`), industry series (`icb_ratios`), FCF (`stock_statements`), and dividends (`corporate_action_normalized`) into one payload. The frontend renders panels driven by a metric catalog; metrics with no data are dropped server-side.

**Tech Stack:** Django + psycopg (raw SQL), DRF APIView, React + TypeScript, React Query, recharts, Tailwind v4.

**Spec:** `docs/superpowers/specs/2026-06-10-fundamental-analysis-tab-design.md`

---

## File Structure

**Backend:**
- `backend/clawdata/queries.py` — add `FUNDAMENTAL_METRICS` map, `FundamentalParams` dataclass, `fetch_fundamental_analysis()`, `build_fundamental_response()`.
- `backend/clawdata/cache.py` — add `TTL_FUNDAMENTAL`.
- `backend/clawdata/views.py` — add `ClawFundamentalView`.
- `backend/clawdata/urls.py` — add route + import.
- `backend/clawdata/tests.py` — add `FundamentalAnalysisTests`.

**Frontend:**
- `frontend/src/lib/screener/metricCatalog.ts` — metric definitions (source of truth).
- `frontend/src/lib/hooks/useFundamentalAnalysis.ts` — React Query hook + response types.
- `frontend/src/components/company/MetricChart.tsx` — recharts bar/line renderer.
- `frontend/src/components/company/FundamentalChartCard.tsx` — one panel.
- `frontend/src/components/company/FundamentalTab.tsx` — container.
- `frontend/src/pages/CompanyDetail.tsx` — register the new tab.
- `frontend/src/lib/i18n/translations.ts` — labels + threshold notes (vi/en/cn/tw).

**Note on git:** A parallel task is running on `main`. When committing, `git add` ONLY the specific files listed in each task — never `git add .` or `git add -A`. Do not switch branches.

---

## Task 1: Backend metric map + params

Defines the single source of truth on the backend side: which DB column feeds each metric, its scale factor, whether it has an industry series, and whether it gets a CAGR. Also the request params dataclass.

**Files:**
- Modify: `backend/clawdata/queries.py` (add near the other `@dataclass` definitions and module-level constants, e.g. after `RANGE_FILTERS` around line 307)
- Test: `backend/clawdata/tests.py`

- [ ] **Step 1: Write the failing test**

Add to `backend/clawdata/tests.py` (top-level imports already include `SimpleTestCase`; add the new imports to the existing `from clawdata.queries import (...)` block):

```python
class FundamentalMetricsTests(SimpleTestCase):
    def test_metric_map_has_core_metrics_with_sources(self):
        from clawdata.queries import FUNDAMENTAL_METRICS
        # spot-check representative metrics across pillars
        assert FUNDAMENTAL_METRICS['revenue'].company_col == 'rat.revenue'
        assert FUNDAMENTAL_METRICS['revenue'].scale == 1e-9
        assert FUNDAMENTAL_METRICS['revenue'].industry_col is None
        assert FUNDAMENTAL_METRICS['roe'].industry_col == 'icb.roe'
        assert FUNDAMENTAL_METRICS['roe'].scale == 100.0
        # derived metrics carry no direct column
        assert FUNDAMENTAL_METRICS['fcf'].company_col is None
        assert FUNDAMENTAL_METRICS['payout_ratio'].company_col is None
        assert FUNDAMENTAL_METRICS['cash_cycle'].company_col is None

    def test_fundamental_params_defaults_to_annual(self):
        from clawdata.queries import FundamentalParams
        p = FundamentalParams.from_query({})
        assert p.frequency == 'annual'

    def test_fundamental_params_rejects_bad_freq(self):
        from clawdata.queries import FundamentalParams
        p = FundamentalParams.from_query({'freq': 'weekly'})
        assert p.frequency == 'annual'  # falls back, never raises

    def test_fundamental_params_accepts_quarter(self):
        from clawdata.queries import FundamentalParams
        p = FundamentalParams.from_query({'freq': 'quarter'})
        assert p.frequency == 'quarter'
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && ../.venv/Scripts/python.exe manage.py test clawdata.tests.FundamentalMetricsTests -v2`
Expected: FAIL with `ImportError: cannot import name 'FUNDAMENTAL_METRICS'`

- [ ] **Step 3: Write minimal implementation**

Add to `backend/clawdata/queries.py` (after the `RANGE_FILTERS` dict, ~line 307). `company_col`/`industry_col` are qualified with the JOIN aliases `rat` (stock_ratios) and `icb` (icb_ratios) used in Task 2. `scale` multiplies the raw value (1e-9 = VND→tỷ, 100 = ratio→%, 1e-6 = CP→triệu CP, None = no scaling). `derived` metrics (fcf, payout_ratio, dividend_per_share, dividend_yield, cash_cycle) are computed in the builder, not pulled from a column.

```python
@dataclass(frozen=True)
class FundamentalMetric:
    key: str
    company_col: str | None          # qualified column, or None if derived
    industry_col: str | None         # icb_ratios column, or None
    scale: float | None              # multiplier applied to raw value
    show_cagr: bool
    schema_scope: str                # 'all' | 'corporate' | 'banking'


# key -> metric source definition. Order is display order within payload.
FUNDAMENTAL_METRICS: dict[str, FundamentalMetric] = {
    # --- market pillar ---
    'market_cap':         FundamentalMetric('market_cap', 'rat.market_cap', None, 1e-9, True, 'all'),
    'pe':                 FundamentalMetric('pe', 'rat.pe', 'icb.pe', None, False, 'all'),
    'pb':                 FundamentalMetric('pb', 'rat.pb', 'icb.pb', None, False, 'all'),
    'ev_ebitda':          FundamentalMetric('ev_ebitda', 'rat.ev_ebitda', 'icb.ev_ebitda', None, False, 'corporate'),
    'peg':                FundamentalMetric('peg', 'rat.peg', None, None, False, 'corporate'),
    'eps':                FundamentalMetric('eps', 'rat.eps', None, None, True, 'all'),
    'dividend_yield':     FundamentalMetric('dividend_yield', None, None, None, False, 'all'),
    # --- business pillar ---
    'revenue':            FundamentalMetric('revenue', 'rat.revenue', None, 1e-9, True, 'all'),
    'net_income':         FundamentalMetric('net_income', 'rat.net_income', None, 1e-9, True, 'all'),
    'fcf':                FundamentalMetric('fcf', None, None, 1e-9, False, 'corporate'),
    'revenue_growth':     FundamentalMetric('revenue_growth', 'rat.revenue_growth', 'icb.revenue_growth', 100.0, False, 'corporate'),
    'gross_margin':       FundamentalMetric('gross_margin', 'rat.gross_margin', 'icb.gross_margin', 100.0, False, 'corporate'),
    'ebit_margin':        FundamentalMetric('ebit_margin', 'rat.ebit_margin', 'icb.ebit_margin', 100.0, False, 'corporate'),
    'net_margin':         FundamentalMetric('net_margin', 'rat.net_margin', 'icb.net_margin', 100.0, False, 'corporate'),
    'roe':                FundamentalMetric('roe', 'rat.roe', 'icb.roe', 100.0, False, 'all'),
    'roa':                FundamentalMetric('roa', 'rat.roa', 'icb.roa', 100.0, False, 'all'),
    'roic':               FundamentalMetric('roic', 'rat.roic', 'icb.roic', 100.0, False, 'corporate'),
    'interest_coverage':  FundamentalMetric('interest_coverage', 'rat.interest_coverage', None, None, False, 'corporate'),
    'debt_equity':        FundamentalMetric('debt_equity', 'rat.debt_equity', 'icb.debt_equity', None, False, 'corporate'),
    'financial_leverage': FundamentalMetric('financial_leverage', 'rat.financial_leverage', None, None, False, 'corporate'),
    'current_ratio':      FundamentalMetric('current_ratio', 'rat.current_ratio', 'icb.current_ratio', None, False, 'corporate'),
    'quick_ratio':        FundamentalMetric('quick_ratio', 'rat.quick_ratio', None, None, False, 'corporate'),
    'equity':             FundamentalMetric('equity', 'rat.equity', None, 1e-9, True, 'all'),
    'shares_out':         FundamentalMetric('shares_out', 'rat.shares_out', None, 1e-6, True, 'all'),
    'dividend_per_share': FundamentalMetric('dividend_per_share', None, None, None, False, 'all'),
    'payout_ratio':       FundamentalMetric('payout_ratio', None, None, None, False, 'all'),
    # --- operations pillar ---
    'receivables_days':   FundamentalMetric('receivables_days', 'rat.receivables_days', 'icb.receivables_days', None, False, 'corporate'),
    'inventory_days':     FundamentalMetric('inventory_days', 'rat.inventory_days', 'icb.inventory_days', None, False, 'corporate'),
    'payables_days':      FundamentalMetric('payables_days', 'rat.payables_days', None, None, False, 'corporate'),
    'cash_cycle':         FundamentalMetric('cash_cycle', None, None, None, False, 'corporate'),
    'asset_turnover':     FundamentalMetric('asset_turnover', 'rat.asset_turnover', 'icb.asset_turnover', None, False, 'corporate'),
    'fa_turnover':        FundamentalMetric('fa_turnover', 'rat.fa_turnover', None, None, False, 'corporate'),
    # --- banking pillar (schema_scope='banking') ---
    'nim':                FundamentalMetric('nim', 'rat.nim', 'icb.nim', 100.0, False, 'banking'),
    'npl_ratio':          FundamentalMetric('npl_ratio', 'rat.npl_ratio', 'icb.npl_ratio', 100.0, False, 'banking'),
    'casa':               FundamentalMetric('casa', 'rat.casa', 'icb.casa', 100.0, False, 'banking'),
    'cost_to_income':     FundamentalMetric('cost_to_income', 'rat.cost_to_income', 'icb.cost_to_income', 100.0, False, 'banking'),
    'loan_deposit':       FundamentalMetric('loan_deposit', 'rat.loan_deposit', 'icb.loan_deposit', None, False, 'banking'),
    'credit_growth':      FundamentalMetric('credit_growth', 'rat.credit_growth', 'icb.credit_growth', 100.0, False, 'banking'),
    'car':                FundamentalMetric('car', 'rat.car', None, 100.0, False, 'banking'),
}


@dataclass(frozen=True)
class FundamentalParams:
    frequency: str = 'annual'

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'FundamentalParams':
        freq = str(query.get('freq') or 'annual').strip().lower()
        if freq not in ('annual', 'quarter'):
            freq = 'annual'
        return cls(frequency=freq)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ../.venv/Scripts/python.exe manage.py test clawdata.tests.FundamentalMetricsTests -v2`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/clawdata/queries.py backend/clawdata/tests.py
git commit -m "feat(fundamental): add metric source map and request params"
```

---

## Task 2: Backend fetch query

Builds and runs the SQL that assembles all four data sources into per-year rows. SQL construction is split into a pure helper (`_build_fundamental_sql`) so it can be tested without a database, matching the existing `_build_stock_overview_sql_parts` pattern.

**Files:**
- Modify: `backend/clawdata/queries.py` (add after `fetch_financial_reports`, ~line 1111)
- Test: `backend/clawdata/tests.py`

- [ ] **Step 1: Write the failing test**

Add to `backend/clawdata/tests.py`:

```python
class FundamentalSqlTests(SimpleTestCase):
    def test_sql_joins_all_four_sources(self):
        from clawdata.queries import _build_fundamental_sql, FundamentalParams
        sql = _build_fundamental_sql(FundamentalParams(frequency='annual'))
        # company ratios + industry ratios joined by year
        assert 'equity_ratios.stock_ratios' in sql
        assert 'equity_ratios.icb_ratios' in sql
        # cash flow CTE for FCF (CFO cfa18 + capex cfa23)
        assert 'equity_core.stock_statements' in sql
        assert "field_code IN ('cfa18','cfa23')" in sql
        # cash dividends for DPS/payout
        assert 'tradingweb_events.corporate_action_normalized' in sql
        assert "action_type = 'cash_dividend'" in sql
        # frequency is parameterized into the ratios filter
        assert 'frequency' in sql

    def test_sql_uses_annual_l3_join_on_year(self):
        from clawdata.queries import _build_fundamental_sql, FundamentalParams
        sql = _build_fundamental_sql(FundamentalParams(frequency='annual'))
        # industry joined on the L3 code param and year
        assert 'icb.icb_code = %(l3_code)s' in sql
        assert 'icb.year = rat.year' in sql
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && ../.venv/Scripts/python.exe manage.py test clawdata.tests.FundamentalSqlTests -v2`
Expected: FAIL with `ImportError: cannot import name '_build_fundamental_sql'`

- [ ] **Step 3: Write minimal implementation**

Add to `backend/clawdata/queries.py`. The SQL pulls ALL columns referenced in `FUNDAMENTAL_METRICS` from `stock_ratios` (alias `rat`) and `icb_ratios` (alias `icb`), plus FCF and dividend CTEs. `%(l3_code)s` / `%(symbol)s` / `%(freq)s` are named params bound at execute time. For `quarter` frequency, dividends/FCF (annual-only events) are matched by year and attached to Q4 rows; phase 1 default is annual, so the simple year-grain join is correct for the default path.

```python
def _build_fundamental_sql(params: FundamentalParams) -> str:
    """Construct the fundamental-analysis SQL. Pure function (no DB) for testing."""
    return """
        WITH company AS (
            SELECT
                rat.year,
                rat.revenue, rat.net_income, rat.roe, rat.roa, rat.roic,
                rat.pe, rat.pb, rat.ev_ebitda, rat.peg, rat.eps,
                rat.market_cap, rat.shares_out, rat.equity,
                rat.revenue_growth, rat.gross_margin, rat.ebit_margin, rat.net_margin,
                rat.interest_coverage, rat.debt_equity, rat.financial_leverage,
                rat.current_ratio, rat.quick_ratio,
                rat.receivables_days, rat.inventory_days, rat.payables_days, rat.asset_turnover, rat.fa_turnover,
                rat.nim, rat.npl_ratio, rat.casa, rat.cost_to_income, rat.loan_deposit, rat.credit_growth, rat.car
            FROM equity_ratios.stock_ratios rat
            WHERE rat.symbol = %(symbol)s AND rat.frequency = %(freq)s
        ),
        industry AS (
            SELECT
                icb.year,
                icb.roe, icb.roa, icb.roic, icb.pe, icb.pb, icb.ev_ebitda,
                icb.revenue_growth, icb.gross_margin, icb.ebit_margin, icb.net_margin,
                icb.debt_equity, icb.current_ratio,
                icb.receivables_days, icb.inventory_days, icb.asset_turnover,
                icb.nim, icb.npl_ratio, icb.casa, icb.cost_to_income, icb.loan_deposit, icb.credit_growth
            FROM equity_ratios.icb_ratios icb
            WHERE icb.icb_code = %(l3_code)s AND icb.frequency = %(freq)s
        ),
        fcf AS (
            SELECT
                year,
                SUM(CASE WHEN field_code = 'cfa18' THEN value ELSE 0 END)
                  + SUM(CASE WHEN field_code = 'cfa23' THEN value ELSE 0 END) AS fcf_value
            FROM equity_core.stock_statements
            WHERE symbol = %(symbol)s AND stmt_type = 'cash_flow' AND frequency = 'annual'
              AND field_code IN ('cfa18','cfa23')
            GROUP BY year
        ),
        dividends AS (
            SELECT
                EXTRACT(YEAR FROM exright_date)::int AS year,
                SUM(cash_amount_vnd) AS dps
            FROM tradingweb_events.corporate_action_normalized
            WHERE symbol = %(symbol)s
              AND action_type = 'cash_dividend'
              AND cash_amount_vnd IS NOT NULL AND cash_amount_vnd > 0
              AND exright_date IS NOT NULL
            GROUP BY 1
        )
        SELECT
            c.*,
            i.roe AS ind_roe, i.roa AS ind_roa, i.roic AS ind_roic,
            i.pe AS ind_pe, i.pb AS ind_pb, i.ev_ebitda AS ind_ev_ebitda,
            i.revenue_growth AS ind_revenue_growth, i.gross_margin AS ind_gross_margin,
            i.ebit_margin AS ind_ebit_margin, i.net_margin AS ind_net_margin,
            i.debt_equity AS ind_debt_equity, i.current_ratio AS ind_current_ratio,
            i.receivables_days AS ind_receivables_days, i.inventory_days AS ind_inventory_days,
            i.asset_turnover AS ind_asset_turnover,
            i.nim AS ind_nim, i.npl_ratio AS ind_npl_ratio, i.casa AS ind_casa,
            i.cost_to_income AS ind_cost_to_income, i.loan_deposit AS ind_loan_deposit,
            i.credit_growth AS ind_credit_growth,
            f.fcf_value,
            d.dps
        FROM company c
        LEFT JOIN industry i ON i.year = c.year
        LEFT JOIN fcf f ON f.year = c.year
        LEFT JOIN dividends d ON d.year = c.year
        ORDER BY c.year
    """


def fetch_fundamental_analysis(ticker: str, params: FundamentalParams) -> dict[str, Any]:
    symbol = ticker.upper()
    # 1. Resolve L3 code + names from the ICB path
    profile_sql = """
        SELECT sp.icb_code, icb.icb_code_path, icb.icb_name_path
        FROM equity_core.stock_profile sp
        LEFT JOIN equity_core.icb_industry icb ON icb.icb_code = sp.icb_code
        WHERE sp.symbol = %s
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute(profile_sql, [symbol])
        prow = cursor.fetchone()
        if prow is None:
            return build_fundamental_response(symbol, params, None, [], [])

        icb_code_path = prow[1] or ''
        icb_name_path = prow[2] or ''
        path_codes = icb_code_path.split('/')
        path_names = icb_name_path.split('/')
        l3_code = path_codes[2] if len(path_codes) >= 3 else None
        l3_name = path_names[2] if len(path_names) >= 3 else None
        industry = {'l3_code': l3_code, 'l3_name': l3_name} if l3_code else None

        # 2. Pull the assembled series
        rows: list[dict[str, Any]] = []
        if l3_code is not None:
            sql = _build_fundamental_sql(params)
            cursor.execute(sql, {'symbol': symbol, 'l3_code': l3_code, 'freq': params.frequency})
            columns = [col[0] for col in cursor.description]
            rows = [dict(zip(columns, r)) for r in cursor.fetchall()]
        else:
            # No L3 — still return company series without industry comparison
            sql = _build_fundamental_sql(params).replace('icb.icb_code = %(l3_code)s', "icb.icb_code = ''")
            cursor.execute(sql, {'symbol': symbol, 'l3_code': '', 'freq': params.frequency})
            columns = [col[0] for col in cursor.description]
            rows = [dict(zip(columns, r)) for r in cursor.fetchall()]

    return build_fundamental_response(symbol, params, industry, rows, [])
```

Note: `build_fundamental_response` is defined in Task 3. The fifth argument (currently `[]`) is reserved for i18n industry names resolved in Task 3; pass `[]` for now and Task 3 updates the signature to use `industry` dict directly.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ../.venv/Scripts/python.exe manage.py test clawdata.tests.FundamentalSqlTests -v2`
Expected: PASS (2 tests). (The `fetch_fundamental_analysis` body references `build_fundamental_response` which doesn't exist yet — that's fine, these tests only call `_build_fundamental_sql`. Do NOT run `fetch_fundamental_analysis` until Task 3.)

- [ ] **Step 5: Commit**

```bash
git add backend/clawdata/queries.py backend/clawdata/tests.py
git commit -m "feat(fundamental): add SQL assembly for company + industry + fcf + dividends"
```

---

## Task 3: Backend response builder

Transforms raw rows into the API contract: per-metric arrays aligned to `years`, scaled, with derived metrics (fcf, dps, payout, cash_cycle), CAGR for volume metrics, schema detection, and dropping all-null metrics. Pure function — fully unit-testable without a DB.

**Files:**
- Modify: `backend/clawdata/queries.py` (add directly ABOVE `fetch_fundamental_analysis` so it is defined before use; order doesn't matter at runtime but keep related code together)
- Test: `backend/clawdata/tests.py`

- [ ] **Step 1: Write the failing test**

Add to `backend/clawdata/tests.py`:

```python
class FundamentalBuilderTests(SimpleTestCase):
    def _rows(self):
        # two years, one with full data, one partial
        return [
            {
                'year': 2023, 'revenue': 5_000_000_000_000.0, 'net_income': 1_000_000_000_000.0,
                'roe': 0.25, 'roa': 0.10, 'roic': 0.18, 'pe': 12.0, 'pb': 1.5, 'ev_ebitda': 8.0,
                'peg': 1.1, 'eps': 4000.0, 'market_cap': 40_000_000_000_000.0,
                'shares_out': 1_329_000_000.0, 'equity': 27_000_000_000_000.0,
                'revenue_growth': 0.10, 'gross_margin': 0.15, 'ebit_margin': 0.12, 'net_margin': 0.20,
                'interest_coverage': 100.0, 'debt_equity': 0.05, 'financial_leverage': 1.3,
                'current_ratio': 15.0, 'quick_ratio': 12.0,
                'receivables_days': 339.0, 'inventory_days': 109.0, 'payables_days': 50.0,
                'asset_turnover': 0.16, 'fa_turnover': 2.0,
                'nim': None, 'npl_ratio': None, 'casa': None, 'cost_to_income': None,
                'loan_deposit': None, 'credit_growth': None, 'car': None,
                'ind_roe': 0.21, 'ind_roa': None, 'ind_roic': 0.17, 'ind_pe': 13.0, 'ind_pb': 1.2,
                'ind_ev_ebitda': 9.0, 'ind_revenue_growth': 0.06, 'ind_gross_margin': 0.09,
                'ind_ebit_margin': 0.08, 'ind_net_margin': 0.28, 'ind_debt_equity': 0.57,
                'ind_current_ratio': 2.2, 'ind_receivables_days': 102.0, 'ind_inventory_days': 92.0,
                'ind_asset_turnover': 0.54, 'ind_nim': None, 'ind_npl_ratio': None, 'ind_casa': None,
                'ind_cost_to_income': None, 'ind_loan_deposit': None, 'ind_credit_growth': None,
                'fcf_value': 31_000_000_000.0, 'dps': 4186.0,
            },
            {
                'year': 2024, 'revenue': 5_500_000_000_000.0, 'net_income': 1_100_000_000_000.0,
                'roe': 0.2644, 'roa': None, 'roic': None, 'pe': None, 'pb': None, 'ev_ebitda': None,
                'peg': None, 'eps': None, 'market_cap': None, 'shares_out': 1_329_000_000.0,
                'equity': None, 'revenue_growth': None, 'gross_margin': None, 'ebit_margin': None,
                'net_margin': None, 'interest_coverage': None, 'debt_equity': None,
                'financial_leverage': None, 'current_ratio': None, 'quick_ratio': None,
                'receivables_days': None, 'inventory_days': None, 'payables_days': None,
                'asset_turnover': None, 'fa_turnover': None,
                'nim': None, 'npl_ratio': None, 'casa': None, 'cost_to_income': None,
                'loan_deposit': None, 'credit_growth': None, 'car': None,
                'ind_roe': 0.249, 'ind_roa': None, 'ind_roic': None, 'ind_pe': None, 'ind_pb': None,
                'ind_ev_ebitda': None, 'ind_revenue_growth': None, 'ind_gross_margin': None,
                'ind_ebit_margin': None, 'ind_net_margin': None, 'ind_debt_equity': None,
                'ind_current_ratio': None, 'ind_receivables_days': None, 'ind_inventory_days': None,
                'ind_asset_turnover': None, 'ind_nim': None, 'ind_npl_ratio': None, 'ind_casa': None,
                'ind_cost_to_income': None, 'ind_loan_deposit': None, 'ind_credit_growth': None,
                'fcf_value': None, 'dps': 5035.0,
            },
        ]

    def test_builds_years_and_scaled_company_series(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'Công nghiệp nặng'},
                                          self._rows(), [])
        assert resp['years'] == [2023, 2024]
        # revenue scaled VND -> tỷ
        assert resp['metrics']['revenue']['company'] == [5000.0, 5500.0]
        # roe scaled ratio -> %
        assert resp['metrics']['roe']['company'][0] == 25.0
        assert round(resp['metrics']['roe']['company'][1], 2) == 26.44
        # industry series present + scaled
        assert resp['metrics']['roe']['industry'][0] == 21.0

    def test_latest_is_most_recent_non_null(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        # roa 2024 is null -> latest falls back to 2023 (0.10 -> 10.0)
        assert resp['metrics']['roa']['latest'] == 10.0

    def test_derived_fcf_payout_cash_cycle(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        # fcf scaled to tỷ
        assert resp['metrics']['fcf']['company'][0] == 31.0
        # payout = dps * shares_out / net_income * 100; 2023: 4186*1.329e9/1e12*100
        expected_payout = 4186.0 * 1_329_000_000.0 / 1_000_000_000_000.0 * 100
        assert round(resp['metrics']['payout_ratio']['company'][0], 2) == round(expected_payout, 2)
        # cash_cycle = dso + dio - payables_days = 339+109-50
        assert resp['metrics']['cash_cycle']['company'][0] == 398.0

    def test_dividend_yield_derived_from_dps_and_price(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        # 2023: dps=4186, price = market_cap/shares = 40e12/1.329e9 ; yield = dps/price*100
        price = 40_000_000_000_000.0 / 1_329_000_000.0
        expected = 4186.0 / price * 100
        assert round(resp['metrics']['dividend_yield']['company'][0], 2) == round(expected, 2)

    def test_cagr_only_for_volume_metrics(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        assert resp['metrics']['revenue']['cagr'] is not None   # volume
        assert resp['metrics']['roe']['cagr'] is None           # ratio

    def test_drops_all_null_metrics(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('VEA', FundamentalParams('annual'),
                                          {'l3_code': '2750', 'l3_name': 'X'}, self._rows(), [])
        # nim is all-null in fixture -> dropped
        assert 'nim' not in resp['metrics']
        # schema is corporate (no banking data)
        assert resp['schema'] == 'corporate'

    def test_empty_rows_returns_empty_payload(self):
        from clawdata.queries import build_fundamental_response, FundamentalParams
        resp = build_fundamental_response('XXX', FundamentalParams('annual'), None, [], [])
        assert resp['years'] == []
        assert resp['metrics'] == {}
        assert resp['industry'] is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && ../.venv/Scripts/python.exe manage.py test clawdata.tests.FundamentalBuilderTests -v2`
Expected: FAIL with `ImportError: cannot import name 'build_fundamental_response'`

- [ ] **Step 3: Write minimal implementation**

Add to `backend/clawdata/queries.py` (above `fetch_fundamental_analysis`). The builder maps each `FUNDAMENTAL_METRICS` entry to a row key: for direct metrics the column alias's bare name (e.g. `rat.revenue` → `revenue`, `icb.roe` → `ind_roe`); derived metrics computed inline.

```python
# Map metric key -> raw row key for the company value (None = derived).
_FUND_ROW_KEY = {
    k: (v.company_col.split('.')[-1] if v.company_col else None)
    for k, v in FUNDAMENTAL_METRICS.items()
}
# Map metric key -> raw row key for the industry value (None = no industry).
_FUND_IND_KEY = {
    k: ('ind_' + v.industry_col.split('.')[-1] if v.industry_col else None)
    for k, v in FUNDAMENTAL_METRICS.items()
}


def _scaled(value: Any, scale: float | None) -> float | None:
    f = _number_to_float(value)
    if f is None:
        return None
    return f * scale if scale is not None else f


def _cagr(series: list[float | None]) -> float | None:
    """Compound annual growth rate between first and last non-null positive values, in %."""
    pts = [(i, v) for i, v in enumerate(series) if v is not None and v > 0]
    if len(pts) < 2:
        return None
    (i0, v0), (i1, v1) = pts[0], pts[-1]
    n = i1 - i0
    if n <= 0:
        return None
    return ((v1 / v0) ** (1.0 / n) - 1.0) * 100.0


def _latest(series: list[float | None]) -> float | None:
    for v in reversed(series):
        if v is not None:
            return v
    return None


def build_fundamental_response(
    symbol: str,
    params: FundamentalParams,
    industry: dict[str, Any] | None,
    rows: list[dict[str, Any]],
    _reserved: list[Any],
) -> dict[str, Any]:
    years = [int(r['year']) for r in rows]

    metrics: dict[str, Any] = {}
    has_banking = False

    for key, mdef in FUNDAMENTAL_METRICS.items():
        company: list[float | None] = []
        industry_series: list[float | None] = []
        has_industry = _FUND_IND_KEY[key] is not None

        for r in rows:
            # --- company value ---
            if key == 'fcf':
                company.append(_scaled(r.get('fcf_value'), mdef.scale))
            elif key == 'dividend_per_share':
                company.append(_number_to_float(r.get('dps')))
            elif key == 'payout_ratio':
                dps = _number_to_float(r.get('dps'))
                sh = _number_to_float(r.get('shares_out'))
                ni = _number_to_float(r.get('net_income'))
                if dps and sh and ni and ni != 0:
                    company.append(dps * sh / ni * 100.0)
                else:
                    company.append(None)
            elif key == 'dividend_yield':
                # yield = DPS / price = dps / (market_cap / shares_out)
                dps = _number_to_float(r.get('dps'))
                mc = _number_to_float(r.get('market_cap'))
                sh = _number_to_float(r.get('shares_out'))
                if dps and mc and sh and mc != 0:
                    company.append(dps * sh / mc * 100.0)
                else:
                    company.append(None)
            elif key == 'cash_cycle':
                dso = _number_to_float(r.get('receivables_days'))
                dio = _number_to_float(r.get('inventory_days'))
                dpo = _number_to_float(r.get('payables_days'))
                if dso is not None and dio is not None and dpo is not None:
                    company.append(dso + dio - dpo)
                else:
                    company.append(None)
            else:
                company.append(_scaled(r.get(_FUND_ROW_KEY[key]), mdef.scale))

            # --- industry value ---
            if has_industry:
                industry_series.append(_scaled(r.get(_FUND_IND_KEY[key]), mdef.scale))

        # drop all-null metric
        if all(v is None for v in company):
            continue

        if mdef.schema_scope == 'banking':
            has_banking = True

        cagr_val = _cagr(company) if mdef.show_cagr else None
        metrics[key] = {
            'company': company,
            'industry': industry_series if has_industry else None,
            'latest': _latest(company),
            'cagr': round(cagr_val, 2) if cagr_val is not None else None,
        }

    industry_payload = None
    if industry and industry.get('l3_code'):
        industry_payload = {
            'l3_code': industry['l3_code'],
            'l3_name': industry.get('l3_name'),
        }

    return {
        'ticker': symbol,
        'frequency': params.frequency,
        'schema': 'banking' if has_banking else 'corporate',
        'industry': industry_payload,
        'years': years,
        'metrics': metrics,
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ../.venv/Scripts/python.exe manage.py test clawdata.tests.FundamentalBuilderTests -v2`
Expected: PASS (6 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/clawdata/queries.py backend/clawdata/tests.py
git commit -m "feat(fundamental): add response builder with scaling, derived metrics, cagr"
```

---

## Task 4: Backend view + URL + cache TTL

Wires the endpoint: cache constant, DRF view, URL route. After this task the API is callable end-to-end.

**Files:**
- Modify: `backend/clawdata/cache.py:26` (after `TTL_MACRO`)
- Modify: `backend/clawdata/views.py` (imports + new view class)
- Modify: `backend/clawdata/urls.py` (import + route)
- Test: `backend/clawdata/tests.py`

- [ ] **Step 1: Add cache TTL constant**

In `backend/clawdata/cache.py`, after the line `TTL_MACRO = 4 * 60 * 60           # 4 hours — monthly data` (line 26), add:

```python
TTL_FUNDAMENTAL = 6 * 60 * 60     # 6 hours — annual/quarterly data
```

- [ ] **Step 2: Add the view**

In `backend/clawdata/views.py`, add `TTL_FUNDAMENTAL` to the cache import block (after `TTL_MACRO,` on line 14) and add `FundamentalParams, fetch_fundamental_analysis` to the `.queries` import block (keep alphabetical-ish ordering, e.g. add `FundamentalParams,` after `FinancialReportParams,` and `fetch_fundamental_analysis,` after `fetch_financial_reports,`).

Then add this view class (place it after `ClawCompanyDividendsView`, ~line 161):

```python
class ClawFundamentalView(APIView):
    permission_classes = []

    @cached_view('fundamental', TTL_FUNDAMENTAL, key_args=['ticker'])
    def get(self, request, ticker):
        params = FundamentalParams.from_query(request.query_params)
        return Response(fetch_fundamental_analysis(ticker, params))
```

- [ ] **Step 3: Add the URL route**

In `backend/clawdata/urls.py`, add `ClawFundamentalView` to the import block (after `ClawFinancialReportsView,` on line 9), then add this route after the dividends route (line 38):

```python
    path('companies/<str:ticker>/fundamental/', ClawFundamentalView.as_view(), name='claw-fundamental'),
```

- [ ] **Step 4: Write the failing test**

Add to `backend/clawdata/tests.py`:

```python
from django.urls import reverse

class FundamentalUrlTests(SimpleTestCase):
    def test_fundamental_route_resolves(self):
        url = reverse('claw-fundamental', kwargs={'ticker': 'VEA'})
        assert url.endswith('/companies/VEA/fundamental/')
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd backend && ../.venv/Scripts/python.exe manage.py test clawdata.tests.FundamentalUrlTests -v2`
Expected: PASS (1 test). If it fails with `NoReverseMatch`, the route/import in Step 3 is wrong — fix before continuing.

- [ ] **Step 6: Smoke-test the full endpoint against the live DB (manual)**

Run:
```bash
cd backend && ../.venv/Scripts/python.exe -c "import os,django;os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings');django.setup();from clawdata.queries import fetch_fundamental_analysis,FundamentalParams;import json;r=fetch_fundamental_analysis('VEA',FundamentalParams('annual'));print('years',r['years']);print('schema',r['schema']);print('industry',r['industry']);print('metric keys',list(r['metrics'].keys()));print('revenue',r['metrics'].get('revenue'));print('roe industry',r['metrics']['roe']['industry'][:3]);print('fcf',r['metrics'].get('fcf',{}).get('company'));print('payout',r['metrics'].get('payout_ratio',{}).get('latest'))"
```
Expected: `years` is a list ~2010–2025; `schema` = `corporate`; `industry` has `l3_code` `2750`; `revenue.company` non-empty scaled to thousands; `roe.industry` has ~20-25 values; `fcf.company` shows the −784…+4983…−83 pattern; `payout` latest is a plausible %. If `metrics` is empty or `industry` is None, debug the SQL/L3 resolution before committing.

- [ ] **Step 7: Commit**

```bash
git add backend/clawdata/cache.py backend/clawdata/views.py backend/clawdata/urls.py backend/clawdata/tests.py
git commit -m "feat(fundamental): expose /companies/{ticker}/fundamental/ endpoint"
```

---

## Task 5: Frontend metric catalog

The display source of truth: chart kind, unit, decimals, pillar, thresholds, i18n keys per metric. Drives panel rendering and ordering.

**Files:**
- Create: `frontend/src/lib/screener/metricCatalog.ts`
- Test: `frontend/tests/metricCatalog.test.ts`

- [ ] **Step 1: Write the catalog**

Create `frontend/src/lib/screener/metricCatalog.ts`:

```ts
export type Pillar = 'market' | 'business' | 'operations';
export type ChartKind = 'bar' | 'line';
export type Unit = 'tyVND' | 'pct' | 'lan' | 'ngay' | 'VND_CP' | 'trieuCP';
export type SchemaScope = 'all' | 'corporate' | 'banking';

export interface ThresholdDef {
  good?: number;
  bad?: number;
  dir: 'high' | 'low'; // 'high' = higher is better, 'low' = lower is better
}

export interface MetricDef {
  key: string;
  pillar: Pillar;
  chart: ChartKind;
  unit: Unit;
  decimals: number;
  compareIndustry: boolean;
  schemaScope: SchemaScope;
  thresholds?: ThresholdDef;
  labelKey: string; // i18n key for panel title
  noteKey: string;  // i18n key for threshold explanation line
}

// Order = display order within each pillar.
export const METRIC_CATALOG: MetricDef[] = [
  // --- market ---
  { key: 'market_cap', pillar: 'market', chart: 'bar', unit: 'tyVND', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.market_cap', noteKey: 'fund.market_cap.note' },
  { key: 'pe', pillar: 'market', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'all', labelKey: 'fund.pe', noteKey: 'fund.pe.note' },
  { key: 'pb', pillar: 'market', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'all', labelKey: 'fund.pb', noteKey: 'fund.pb.note' },
  { key: 'ev_ebitda', pillar: 'market', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'corporate', labelKey: 'fund.ev_ebitda', noteKey: 'fund.ev_ebitda.note' },
  { key: 'peg', pillar: 'market', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.peg', noteKey: 'fund.peg.note' },
  { key: 'eps', pillar: 'market', chart: 'bar', unit: 'VND_CP', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.eps', noteKey: 'fund.eps.note' },
  { key: 'dividend_yield', pillar: 'market', chart: 'bar', unit: 'pct', decimals: 2, compareIndustry: false, schemaScope: 'all', thresholds: { good: 5, dir: 'high' }, labelKey: 'fund.dividend_yield', noteKey: 'fund.dividend_yield.note' },
  // --- business ---
  { key: 'revenue', pillar: 'business', chart: 'bar', unit: 'tyVND', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.revenue', noteKey: 'fund.revenue.note' },
  { key: 'net_income', pillar: 'business', chart: 'bar', unit: 'tyVND', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.net_income', noteKey: 'fund.net_income.note' },
  { key: 'fcf', pillar: 'business', chart: 'bar', unit: 'tyVND', decimals: 0, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.fcf', noteKey: 'fund.fcf.note' },
  { key: 'revenue_growth', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'corporate', labelKey: 'fund.revenue_growth', noteKey: 'fund.revenue_growth.note' },
  { key: 'gross_margin', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 30, dir: 'high' }, labelKey: 'fund.gross_margin', noteKey: 'fund.gross_margin.note' },
  { key: 'ebit_margin', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'corporate', labelKey: 'fund.ebit_margin', noteKey: 'fund.ebit_margin.note' },
  { key: 'net_margin', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'corporate', labelKey: 'fund.net_margin', noteKey: 'fund.net_margin.note' },
  { key: 'roe', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'all', thresholds: { good: 20, bad: 10, dir: 'high' }, labelKey: 'fund.roe', noteKey: 'fund.roe.note' },
  { key: 'roa', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'all', labelKey: 'fund.roa', noteKey: 'fund.roa.note' },
  { key: 'roic', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'corporate', labelKey: 'fund.roic', noteKey: 'fund.roic.note' },
  { key: 'interest_coverage', pillar: 'business', chart: 'line', unit: 'lan', decimals: 1, compareIndustry: false, schemaScope: 'corporate', thresholds: { good: 5, bad: 2, dir: 'high' }, labelKey: 'fund.interest_coverage', noteKey: 'fund.interest_coverage.note' },
  { key: 'debt_equity', pillar: 'business', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 0.5, bad: 2, dir: 'low' }, labelKey: 'fund.debt_equity', noteKey: 'fund.debt_equity.note' },
  { key: 'financial_leverage', pillar: 'business', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.financial_leverage', noteKey: 'fund.financial_leverage.note' },
  { key: 'current_ratio', pillar: 'business', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 1.5, bad: 1, dir: 'high' }, labelKey: 'fund.current_ratio', noteKey: 'fund.current_ratio.note' },
  { key: 'quick_ratio', pillar: 'business', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.quick_ratio', noteKey: 'fund.quick_ratio.note' },
  { key: 'equity', pillar: 'business', chart: 'bar', unit: 'tyVND', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.equity', noteKey: 'fund.equity.note' },
  { key: 'shares_out', pillar: 'business', chart: 'bar', unit: 'trieuCP', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.shares_out', noteKey: 'fund.shares_out.note' },
  { key: 'dividend_per_share', pillar: 'business', chart: 'bar', unit: 'VND_CP', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.dividend_per_share', noteKey: 'fund.dividend_per_share.note' },
  { key: 'payout_ratio', pillar: 'business', chart: 'bar', unit: 'pct', decimals: 1, compareIndustry: false, schemaScope: 'all', thresholds: { bad: 100, dir: 'low' }, labelKey: 'fund.payout_ratio', noteKey: 'fund.payout_ratio.note' },
  // --- operations ---
  { key: 'receivables_days', pillar: 'operations', chart: 'line', unit: 'ngay', decimals: 0, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 60, bad: 120, dir: 'low' }, labelKey: 'fund.receivables_days', noteKey: 'fund.receivables_days.note' },
  { key: 'inventory_days', pillar: 'operations', chart: 'line', unit: 'ngay', decimals: 0, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 60, bad: 180, dir: 'low' }, labelKey: 'fund.inventory_days', noteKey: 'fund.inventory_days.note' },
  { key: 'payables_days', pillar: 'operations', chart: 'line', unit: 'ngay', decimals: 0, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.payables_days', noteKey: 'fund.payables_days.note' },
  { key: 'cash_cycle', pillar: 'operations', chart: 'line', unit: 'ngay', decimals: 0, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.cash_cycle', noteKey: 'fund.cash_cycle.note' },
  { key: 'asset_turnover', pillar: 'operations', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 1, bad: 0.3, dir: 'high' }, labelKey: 'fund.asset_turnover', noteKey: 'fund.asset_turnover.note' },
  { key: 'fa_turnover', pillar: 'operations', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.fa_turnover', noteKey: 'fund.fa_turnover.note' },
  // --- banking (replaces margin/ops bucket for L3=8350) ---
  { key: 'nim', pillar: 'business', chart: 'line', unit: 'pct', decimals: 2, compareIndustry: true, schemaScope: 'banking', labelKey: 'fund.nim', noteKey: 'fund.nim.note' },
  { key: 'npl_ratio', pillar: 'business', chart: 'line', unit: 'pct', decimals: 2, compareIndustry: true, schemaScope: 'banking', thresholds: { bad: 3, dir: 'low' }, labelKey: 'fund.npl_ratio', noteKey: 'fund.npl_ratio.note' },
  { key: 'casa', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'banking', labelKey: 'fund.casa', noteKey: 'fund.casa.note' },
  { key: 'cost_to_income', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'banking', thresholds: { good: 40, bad: 60, dir: 'low' }, labelKey: 'fund.cost_to_income', noteKey: 'fund.cost_to_income.note' },
  { key: 'loan_deposit', pillar: 'business', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'banking', labelKey: 'fund.loan_deposit', noteKey: 'fund.loan_deposit.note' },
  { key: 'credit_growth', pillar: 'operations', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'banking', labelKey: 'fund.credit_growth', noteKey: 'fund.credit_growth.note' },
  { key: 'car', pillar: 'business', chart: 'line', unit: 'pct', decimals: 2, compareIndustry: false, schemaScope: 'banking', labelKey: 'fund.car', noteKey: 'fund.car.note' },
];

export const METRIC_BY_KEY: Record<string, MetricDef> = Object.fromEntries(
  METRIC_CATALOG.map((m) => [m.key, m]),
);

export const PILLAR_ORDER: Pillar[] = ['market', 'business', 'operations'];
```

- [ ] **Step 2: Write the test**

Create `frontend/tests/metricCatalog.test.ts`:

```ts
import assert from 'node:assert';
import { METRIC_CATALOG, METRIC_BY_KEY, PILLAR_ORDER } from '../src/lib/screener/metricCatalog';

// keys are unique
const keys = METRIC_CATALOG.map((m) => m.key);
assert.strictEqual(new Set(keys).size, keys.length, 'metric keys must be unique');

// every metric has label + note keys
for (const m of METRIC_CATALOG) {
  assert.ok(m.labelKey && m.noteKey, `${m.key} missing i18n keys`);
  assert.ok(PILLAR_ORDER.includes(m.pillar), `${m.key} invalid pillar`);
  assert.ok(['bar', 'line'].includes(m.chart), `${m.key} invalid chart`);
}

// lookup map agrees with array
assert.strictEqual(METRIC_BY_KEY['roe'].pillar, 'business');
assert.strictEqual(METRIC_BY_KEY['market_cap'].chart, 'bar');

console.log('metricCatalog tests passed');
```

- [ ] **Step 3: Run the test**

Run: `cd frontend && npx tsx tests/metricCatalog.test.ts`
Expected: prints `metricCatalog tests passed`, exit 0.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/lib/screener/metricCatalog.ts frontend/tests/metricCatalog.test.ts
git commit -m "feat(fundamental): add frontend metric catalog"
```

---

## Task 6: Frontend data hook

React Query hook + response types matching the backend contract.

**Files:**
- Create: `frontend/src/lib/hooks/useFundamentalAnalysis.ts`

- [ ] **Step 1: Write the hook**

Create `frontend/src/lib/hooks/useFundamentalAnalysis.ts`:

```ts
import { useQuery } from '@tanstack/react-query';
import { buildApiUrl } from '../api/base';

export interface MetricSeries {
  company: (number | null)[];
  industry: (number | null)[] | null;
  latest: number | null;
  cagr: number | null;
}

export interface FundamentalResponse {
  ticker: string;
  frequency: 'annual' | 'quarter';
  schema: 'corporate' | 'banking';
  industry: { l3_code: string; l3_name: string | null } | null;
  years: number[];
  metrics: Record<string, MetricSeries>;
}

async function fetchFundamental(ticker: string, freq: string): Promise<FundamentalResponse> {
  const res = await fetch(buildApiUrl(`/companies/${ticker}/fundamental/?freq=${freq}`));
  if (!res.ok) throw new Error(`API error: ${res.status}`);
  return res.json();
}

interface Options {
  ticker: string;
  freq?: 'annual' | 'quarter';
  enabled?: boolean;
}

export function useFundamentalAnalysis({ ticker, freq = 'annual', enabled = true }: Options) {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['fundamental', ticker, freq],
    queryFn: () => fetchFundamental(ticker, freq),
    enabled: enabled && !!ticker,
    staleTime: 6 * 60 * 60 * 1000, // 6 hours
  });

  return {
    data: data ?? null,
    isLoading,
    error: error ? (error instanceof Error ? error.message : 'Unknown error') : null,
    refetch: () => { refetch(); },
  };
}
```

- [ ] **Step 2: Verify it type-checks**

Run: `cd frontend && npx tsc -b`
Expected: exit 0, no errors. (Hook is unused so far; this just confirms it compiles.)

- [ ] **Step 3: Commit**

```bash
git add frontend/src/lib/hooks/useFundamentalAnalysis.ts
git commit -m "feat(fundamental): add useFundamentalAnalysis data hook"
```

---

## Task 7: MetricChart component

recharts renderer that switches bar/line, overlays the dashed industry series, formats axes by unit, and colors points/bars by threshold.

**Files:**
- Create: `frontend/src/components/company/MetricChart.tsx`

- [ ] **Step 1: Write the component**

Create `frontend/src/components/company/MetricChart.tsx`. It receives the metric def, the aligned years/company/industry arrays, and a flag to show the industry line. Threshold coloring: for bars, fill per-bar via `<Cell>`; for lines, a single accent color (per-point coloring on lines is deferred — keep phase 1 simple, color the whole line by the latest value's status).

```tsx
import {
  Bar, BarChart, Cell, CartesianGrid, Line, LineChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import type { MetricDef } from '../../lib/screener/metricCatalog';

const UP = '#22c55e';      // good / positive
const DOWN = '#ef4444';    // bad / negative
const NEUTRAL = '#3b82f6'; // default company color
const INDUSTRY = '#9ca3af'; // dashed industry overlay

function statusColor(value: number | null, def: MetricDef): string {
  const th = def.thresholds;
  if (value == null || !th) return NEUTRAL;
  if (th.dir === 'high') {
    if (th.bad != null && value < th.bad) return DOWN;
    if (th.good != null && value >= th.good) return UP;
  } else {
    if (th.bad != null && value > th.bad) return DOWN;
    if (th.good != null && value <= th.good) return UP;
  }
  return NEUTRAL;
}

function fmtAxis(unit: MetricDef['unit'], v: number): string {
  if (unit === 'tyVND' || unit === 'trieuCP') {
    if (Math.abs(v) >= 1000) return `${(v / 1000).toFixed(0)}k`;
    return `${v}`;
  }
  return `${v}`;
}

interface Props {
  def: MetricDef;
  years: number[];
  company: (number | null)[];
  industry: (number | null)[] | null;
  showIndustry: boolean;
}

export function MetricChart({ def, years, company, industry, showIndustry }: Props) {
  const data = years.map((year, i) => ({
    year,
    company: company[i],
    industry: industry ? industry[i] : null,
  }));
  const includeIndustry = def.compareIndustry && showIndustry && !!industry;
  const tickFmt = (y: number) => (years.length >= 12 ? `'${String(y).slice(2)}` : String(y));

  return (
    <ResponsiveContainer width="100%" height={220}>
      {def.chart === 'bar' ? (
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#2a2a2a" vertical={false} />
          <XAxis dataKey="year" tickFormatter={tickFmt} tick={{ fontSize: 10, fill: '#9ca3af' }} angle={-45} textAnchor="end" height={42} />
          <YAxis tickFormatter={(v) => fmtAxis(def.unit, v)} tick={{ fontSize: 10, fill: '#9ca3af' }} width={48} />
          <Tooltip contentStyle={{ background: '#141414', border: '1px solid #2a2a2a', fontSize: 12 }} />
          <Bar dataKey="company" isAnimationActive={false}>
            {data.map((d, i) => (
              <Cell key={i} fill={statusColor(d.company ?? null, def)} />
            ))}
          </Bar>
        </BarChart>
      ) : (
        <LineChart data={data} margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#2a2a2a" vertical={false} />
          <XAxis dataKey="year" tickFormatter={tickFmt} tick={{ fontSize: 10, fill: '#9ca3af' }} angle={-45} textAnchor="end" height={42} />
          <YAxis tickFormatter={(v) => fmtAxis(def.unit, v)} tick={{ fontSize: 10, fill: '#9ca3af' }} width={48} />
          <Tooltip contentStyle={{ background: '#141414', border: '1px solid #2a2a2a', fontSize: 12 }} />
          <Line type="monotone" dataKey="company" stroke={NEUTRAL} strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} connectNulls />
          {includeIndustry && (
            <Line type="monotone" dataKey="industry" stroke={INDUSTRY} strokeWidth={1.5} strokeDasharray="4 3" dot={false} isAnimationActive={false} connectNulls />
          )}
        </LineChart>
      )}
    </ResponsiveContainer>
  );
}
```

- [ ] **Step 2: Verify it type-checks**

Run: `cd frontend && npx tsc -b`
Expected: exit 0. If recharts `Tooltip`/`Cell` types complain, confirm import names against installed recharts version with `cat frontend/node_modules/recharts/package.json | grep version`.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/company/MetricChart.tsx
git commit -m "feat(fundamental): add MetricChart recharts renderer"
```

---

## Task 8: FundamentalChartCard component

One self-contained panel: numbered title, chart, "latest + CAGR" line, threshold note. Formats the latest value by unit.

**Files:**
- Create: `frontend/src/components/company/FundamentalChartCard.tsx`

- [ ] **Step 1: Write the component**

Create `frontend/src/components/company/FundamentalChartCard.tsx`:

```tsx
import { MetricChart } from './MetricChart';
import type { MetricDef } from '../../lib/screener/metricCatalog';
import type { MetricSeries } from '../../lib/hooks/useFundamentalAnalysis';
import { t, type Language } from '../../lib/store/languageStore';

const UNIT_SUFFIX: Record<MetricDef['unit'], string> = {
  tyVND: ' tỷ', pct: '%', lan: 'x', ngay: ' ngày', VND_CP: ' đ/cp', trieuCP: ' tr CP',
};

function fmtLatest(value: number | null, def: MetricDef): string {
  if (value == null) return '—';
  return `${value.toLocaleString('vi-VN', { maximumFractionDigits: def.decimals })}${UNIT_SUFFIX[def.unit]}`;
}

interface Props {
  index: number;
  def: MetricDef;
  series: MetricSeries;
  years: number[];
  showIndustry: boolean;
  language: Language;
}

export function FundamentalChartCard({ index, def, series, years, showIndustry, language }: Props) {
  const title = t(def.labelKey, language) || def.key;
  const note = t(def.noteKey, language) || '';

  return (
    <div className="rounded-lg border border-grid-line bg-surface-dim p-3">
      <div className="mb-2 text-sm font-semibold text-on-surface">
        {index}. {title}
      </div>
      <MetricChart
        def={def}
        years={years}
        company={series.company}
        industry={series.industry}
        showIndustry={showIndustry}
      />
      <div className="mt-2 text-xs text-on-surface">
        {t('fund.latest', language) || 'Mới nhất'}: <span className="font-semibold text-[#ffb800]">{fmtLatest(series.latest, def)}</span>
        {series.cagr != null && (
          <span className="text-on-surface-variant">
            {' · '}{t('fund.cagr', language) || 'CAGR'}: {series.cagr.toFixed(1)}%
          </span>
        )}
      </div>
      {note && <div className="mt-1 text-[11px] leading-snug text-on-surface-variant">{note}</div>}
    </div>
  );
}
```

**NOTE for implementer:** The card formats numbers with `toLocaleString` and needs no extra import. If you prefer the project's `formatNumber` helper (exported from `FilterWorkbench.tsx`), it's optional — `toLocaleString` is sufficient for phase 1.

- [ ] **Step 2: Verify it type-checks**

Run: `cd frontend && npx tsc -b`
Expected: exit 0. If `t`/`Language` import path is wrong, confirm with: `grep -n "export.*\(t\b\|Language\)" frontend/src/lib/store/languageStore.ts`. Adjust the import to match the real export (the screener uses `import { ..., t } from "../../lib/store/languageStore"`).

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/company/FundamentalChartCard.tsx
git commit -m "feat(fundamental): add FundamentalChartCard panel"
```

---

## Task 9a: i18n translations

Add a `fundamental` translation dict and wire it into the merged `translations` export. Every catalog `labelKey`/`noteKey` plus tab/UI keys must exist.

**Files:**
- Modify: `frontend/src/lib/i18n/translations.ts`

- [ ] **Step 1: Add the dict (UI + market pillar keys)**

In `frontend/src/lib/i18n/translations.ts`, add a new dict near the other domain dicts (e.g. after the `screener` dict). Start with UI + market keys:

```ts
const fundamental: TranslationDict = {
  // tab + UI
  'company.fundamental': { vi: 'Phân tích cơ bản', en: 'Fundamentals', cn: '基本面', tw: '基本面' },
  'fund.title': { vi: 'Phân tích cơ bản 15 năm', en: '15-Year Fundamentals', cn: '15年基本面', tw: '15年基本面' },
  'fund.pillar.market': { vi: 'Thị trường', en: 'Market', cn: '市场', tw: '市場' },
  'fund.pillar.business': { vi: 'Kết quả kinh doanh & sức khỏe', en: 'Performance & Health', cn: '经营与健康', tw: '經營與健康' },
  'fund.pillar.operations': { vi: 'Hiệu quả vận hành', en: 'Operating Efficiency', cn: '运营效率', tw: '營運效率' },
  'fund.latest': { vi: 'Mới nhất', en: 'Latest', cn: '最新', tw: '最新' },
  'fund.cagr': { vi: 'CAGR', en: 'CAGR', cn: '复合增速', tw: '複合增速' },
  'fund.showIndustry': { vi: 'Hiện đường ngành', en: 'Show industry line', cn: '显示行业线', tw: '顯示行業線' },
  'fund.industryLabel': { vi: 'Ngành', en: 'Industry', cn: '行业', tw: '行業' },
  'fund.empty': { vi: 'Chưa có dữ liệu phân tích cơ bản cho mã này.', en: 'No fundamental data for this ticker.', cn: '暂无该股票的基本面数据。', tw: '暫無該股票的基本面數據。' },
  // market pillar
  'fund.market_cap': { vi: 'Vốn hóa', en: 'Market Cap', cn: '市值', tw: '市值' },
  'fund.market_cap.note': { vi: 'Số CP lưu hành × giá cuối kỳ. Đo quy mô công ty.', en: 'Shares × period-end price. Company size.', cn: '流通股×期末价。公司规模。', tw: '流通股×期末價。公司規模。' },
  'fund.pe': { vi: 'P/E', en: 'P/E', cn: '市盈率', tw: '本益比' },
  'fund.pe.note': { vi: 'Giá / EPS. So với ngành để thấy đắt/rẻ.', en: 'Price / EPS. Compare to industry.', cn: '股价/每股收益。与行业比较。', tw: '股價/每股盈餘。與行業比較。' },
  'fund.pb': { vi: 'P/B', en: 'P/B', cn: '市净率', tw: '股價淨值比' },
  'fund.pb.note': { vi: 'Giá / Giá trị sổ sách.', en: 'Price / Book value.', cn: '股价/账面价值。', tw: '股價/帳面價值。' },
  'fund.ev_ebitda': { vi: 'EV/EBITDA', en: 'EV/EBITDA', cn: 'EV/EBITDA', tw: 'EV/EBITDA' },
  'fund.ev_ebitda.note': { vi: 'Giá trị doanh nghiệp / EBITDA.', en: 'Enterprise value / EBITDA.', cn: '企业价值/EBITDA。', tw: '企業價值/EBITDA。' },
  'fund.peg': { vi: 'PEG', en: 'PEG', cn: 'PEG', tw: 'PEG' },
  'fund.peg.note': { vi: 'P/E so tăng trưởng. <1 hấp dẫn.', en: 'P/E vs growth. <1 attractive.', cn: '市盈率/增长。<1有吸引力。', tw: '本益比/成長。<1具吸引力。' },
  'fund.eps': { vi: 'EPS — Lãi cơ bản trên cổ phiếu', en: 'EPS', cn: '每股收益', tw: '每股盈餘' },
  'fund.eps.note': { vi: 'Lợi nhuận trên mỗi cổ phiếu.', en: 'Earnings per share.', cn: '每股净利润。', tw: '每股淨利。' },
  'fund.dividend_yield': { vi: 'Tỷ suất cổ tức', en: 'Dividend Yield', cn: '股息率', tw: '股息率' },
  'fund.dividend_yield.note': { vi: 'Cổ tức / Giá. >5% cao.', en: 'Dividend / price. >5% high.', cn: '股息/股价。>5%高。', tw: '股息/股價。>5%高。' },
};
```

- [ ] **Step 2: Verify dict parses**

Run: `cd frontend && npx tsc -b`
Expected: exit 0 (dict not yet merged — just confirms syntax). Continue to Step 3 even though keys aren't wired.

- [ ] **Step 3: Add business pillar keys to the `fundamental` dict**

Add these entries inside the same `fundamental` dict (before the closing `};`):

```ts
  // business pillar
  'fund.revenue': { vi: 'Doanh thu', en: 'Revenue', cn: '营业收入', tw: '營業收入' },
  'fund.revenue.note': { vi: 'Doanh thu thuần. Tăng đều >10%/năm = thị phần mở rộng.', en: 'Net revenue. Steady >10%/yr = share gains.', cn: '净营收。年增>10%=份额扩大。', tw: '淨營收。年增>10%=份額擴大。' },
  'fund.net_income': { vi: 'Lợi nhuận sau thuế', en: 'Net Income', cn: '净利润', tw: '淨利潤' },
  'fund.net_income.note': { vi: 'LNST cho cổ đông công ty mẹ.', en: 'Net profit to parent shareholders.', cn: '归母净利润。', tw: '歸母淨利。' },
  'fund.fcf': { vi: 'Dòng tiền tự do (FCF)', en: 'Free Cash Flow', cn: '自由现金流', tw: '自由現金流' },
  'fund.fcf.note': { vi: 'Tiền HĐKD − chi đầu tư TSCĐ. Dương bền = khỏe.', en: 'Operating cash − capex. Sustained positive = healthy.', cn: '经营现金−资本开支。持续为正=健康。', tw: '經營現金−資本開支。持續為正=健康。' },
  'fund.revenue_growth': { vi: 'Tăng trưởng doanh thu', en: 'Revenue Growth', cn: '营收增长', tw: '營收成長' },
  'fund.revenue_growth.note': { vi: 'So cùng kỳ năm trước.', en: 'Year-over-year.', cn: '同比。', tw: '同比。' },
  'fund.gross_margin': { vi: 'Biên lợi nhuận gộp', en: 'Gross Margin', cn: '毛利率', tw: '毛利率' },
  'fund.gross_margin.note': { vi: 'Lãi gộp / Doanh thu. >30% bền = lợi thế cạnh tranh.', en: 'Gross profit / revenue. >30% = moat.', cn: '毛利/营收。>30%=护城河。', tw: '毛利/營收。>30%=護城河。' },
  'fund.ebit_margin': { vi: 'Biên EBIT', en: 'EBIT Margin', cn: 'EBIT利润率', tw: 'EBIT利潤率' },
  'fund.ebit_margin.note': { vi: 'Lợi nhuận lõi trước lãi vay & thuế.', en: 'Core margin before interest & tax.', cn: '息税前核心利润率。', tw: '息稅前核心利潤率。' },
  'fund.net_margin': { vi: 'Biên lợi nhuận ròng', en: 'Net Margin', cn: '净利率', tw: '淨利率' },
  'fund.net_margin.note': { vi: 'LNST / Doanh thu.', en: 'Net income / revenue.', cn: '净利/营收。', tw: '淨利/營收。' },
  'fund.roe': { vi: 'ROE', en: 'ROE', cn: '净资产收益率', tw: '股東權益報酬率' },
  'fund.roe.note': { vi: 'Lợi nhuận / Vốn chủ. >20% xuất sắc · 15–20% tốt · <10% yếu.', en: 'Profit / equity. >20% excellent · <10% weak.', cn: '净利/净资产。>20%优秀·<10%弱。', tw: '淨利/淨值。>20%優秀·<10%弱。' },
  'fund.roa': { vi: 'ROA', en: 'ROA', cn: '总资产收益率', tw: '資產報酬率' },
  'fund.roa.note': { vi: 'Lợi nhuận / Tổng tài sản.', en: 'Profit / total assets.', cn: '净利/总资产。', tw: '淨利/總資產。' },
  'fund.roic': { vi: 'ROIC', en: 'ROIC', cn: '投资回报率', tw: '投資回報率' },
  'fund.roic.note': { vi: 'Hiệu quả vốn đầu tư, không nhiễu đòn bẩy.', en: 'Return on invested capital.', cn: '投入资本回报率。', tw: '投入資本回報率。' },
  'fund.interest_coverage': { vi: 'Khả năng trả lãi (EBIT/Lãi)', en: 'Interest Coverage', cn: '利息保障倍数', tw: '利息保障倍數' },
  'fund.interest_coverage.note': { vi: '>5x an toàn · 2–5x mỏng · <2x rủi ro.', en: '>5x safe · <2x risky.', cn: '>5倍安全·<2倍风险。', tw: '>5倍安全·<2倍風險。' },
  'fund.debt_equity': { vi: 'Nợ / Vốn CSH (D/E)', en: 'Debt / Equity', cn: '负债权益比', tw: '負債權益比' },
  'fund.debt_equity.note': { vi: '<0.5 an toàn · 0.5–1 bình thường · >2 rủi ro.', en: '<0.5 safe · >2 risky.', cn: '<0.5安全·>2风险。', tw: '<0.5安全·>2風險。' },
  'fund.financial_leverage': { vi: 'Đòn bẩy tài chính', en: 'Financial Leverage', cn: '财务杠杆', tw: '財務槓桿' },
  'fund.financial_leverage.note': { vi: 'Tổng tài sản / Vốn chủ.', en: 'Total assets / equity.', cn: '总资产/净资产。', tw: '總資產/淨值。' },
  'fund.current_ratio': { vi: 'Current Ratio', en: 'Current Ratio', cn: '流动比率', tw: '流動比率' },
  'fund.current_ratio.note': { vi: 'TS ngắn hạn / Nợ ngắn hạn. >1.5 an toàn · <1 thiếu thanh khoản.', en: '>1.5 safe · <1 illiquid.', cn: '>1.5安全·<1缺乏流动性。', tw: '>1.5安全·<1缺乏流動性。' },
  'fund.quick_ratio': { vi: 'Quick Ratio', en: 'Quick Ratio', cn: '速动比率', tw: '速動比率' },
  'fund.quick_ratio.note': { vi: 'Thanh khoản nhanh (trừ tồn kho).', en: 'Liquidity excl. inventory.', cn: '速动流动性(不含存货)。', tw: '速動流動性(不含存貨)。' },
  'fund.equity': { vi: 'Vốn chủ sở hữu', en: 'Equity', cn: '股东权益', tw: '股東權益' },
  'fund.equity.note': { vi: 'Tăng đều (giữ lại lợi nhuận) = tích lũy tốt.', en: 'Steady growth = good retention.', cn: '稳定增长=良好留存。', tw: '穩定成長=良好留存。' },
  'fund.shares_out': { vi: 'Số cổ phiếu lưu hành', en: 'Shares Outstanding', cn: '流通股本', tw: '流通股本' },
  'fund.shares_out.note': { vi: 'Tăng = pha loãng; giảm = mua lại CP quỹ.', en: 'Up = dilution; down = buyback.', cn: '增=稀释;减=回购。', tw: '增=稀釋;減=回購。' },
  'fund.dividend_per_share': { vi: 'Cổ tức tiền mặt / CP', en: 'Dividend / Share', cn: '每股现金股息', tw: '每股現金股息' },
  'fund.dividend_per_share.note': { vi: 'Tiền mặt chi trả mỗi cổ phiếu.', en: 'Cash paid per share.', cn: '每股现金派息。', tw: '每股現金派息。' },
  'fund.payout_ratio': { vi: 'Tỷ lệ trả cổ tức', en: 'Payout Ratio', cn: '派息率', tw: '派息率' },
  'fund.payout_ratio.note': { vi: 'Cổ tức / LNST. <30% giữ tái đầu tư · >100% không bền.', en: 'Dividend / net income. >100% unsustainable.', cn: '股息/净利。>100%不可持续。', tw: '股息/淨利。>100%不可持續。' },
```

- [ ] **Step 4: Add operations + banking pillar keys**

Add these inside the same `fundamental` dict (before closing `};`):

```ts
  // operations pillar
  'fund.receivables_days': { vi: 'DSO — Số ngày thu tiền', en: 'DSO', cn: '应收账款周转天数', tw: '應收帳款週轉天數' },
  'fund.receivables_days.note': { vi: '<60 tốt · 60–120 bình thường · >120 đỏ flag.', en: '<60 good · >120 red flag.', cn: '<60好·>120警示。', tw: '<60好·>120警示。' },
  'fund.inventory_days': { vi: 'DIO — Số ngày tồn kho', en: 'DIO', cn: '存货周转天数', tw: '存貨週轉天數' },
  'fund.inventory_days.note': { vi: '<60 nhanh · 60–180 bình thường · tăng nhanh = hàng kẹt.', en: '<60 fast · rising = stuck stock.', cn: '<60快·上升=积压。', tw: '<60快·上升=積壓。' },
  'fund.payables_days': { vi: 'DPO — Số ngày trả tiền', en: 'DPO', cn: '应付账款周转天数', tw: '應付帳款週轉天數' },
  'fund.payables_days.note': { vi: 'Số ngày trả nhà cung cấp.', en: 'Days to pay suppliers.', cn: '付供应商天数。', tw: '付供應商天數。' },
  'fund.cash_cycle': { vi: 'Chu kỳ tiền mặt (CCC)', en: 'Cash Conversion Cycle', cn: '现金循环周期', tw: '現金循環週期' },
  'fund.cash_cycle.note': { vi: 'DSO + DIO − DPO. Thấp = vốn xoay nhanh.', en: 'DSO+DIO−DPO. Lower = faster.', cn: 'DSO+DIO−DPO。越低越快。', tw: 'DSO+DIO−DPO。越低越快。' },
  'fund.asset_turnover': { vi: 'Vòng quay tài sản', en: 'Asset Turnover', cn: '资产周转率', tw: '資產週轉率' },
  'fund.asset_turnover.note': { vi: 'Doanh thu / Tổng tài sản. >1 tốt · <0.3 nặng vốn.', en: 'Revenue / assets. >1 good.', cn: '营收/资产。>1好。', tw: '營收/資產。>1好。' },
  'fund.fa_turnover': { vi: 'Vòng quay TSCĐ', en: 'Fixed Asset Turnover', cn: '固定资产周转率', tw: '固定資產週轉率' },
  'fund.fa_turnover.note': { vi: 'Doanh thu / TSCĐ.', en: 'Revenue / fixed assets.', cn: '营收/固定资产。', tw: '營收/固定資產。' },
  // banking
  'fund.nim': { vi: 'NIM — Biên lãi thuần', en: 'NIM', cn: '净息差', tw: '淨息差' },
  'fund.nim.note': { vi: 'Thu nhập lãi thuần / Tài sản sinh lãi.', en: 'Net interest margin.', cn: '净利息收益率。', tw: '淨利息收益率。' },
  'fund.npl_ratio': { vi: 'Tỷ lệ nợ xấu (NPL)', en: 'NPL Ratio', cn: '不良贷款率', tw: '不良貸款率' },
  'fund.npl_ratio.note': { vi: 'Nợ xấu / Tổng dư nợ. >3% cảnh báo.', en: 'Bad loans / total. >3% alert.', cn: '不良/总贷款。>3%警示。', tw: '不良/總貸款。>3%警示。' },
  'fund.casa': { vi: 'CASA — Tiền gửi không kỳ hạn', en: 'CASA Ratio', cn: '活期存款比', tw: '活期存款比' },
  'fund.casa.note': { vi: 'Tỷ lệ tiền gửi không kỳ hạn. Cao = chi phí vốn rẻ.', en: 'Demand deposit ratio. High = cheap funding.', cn: '活期存款占比。高=低成本。', tw: '活期存款占比。高=低成本。' },
  'fund.cost_to_income': { vi: 'CIR — Chi phí / Thu nhập', en: 'Cost-to-Income', cn: '成本收入比', tw: '成本收入比' },
  'fund.cost_to_income.note': { vi: '<40% tốt · >60% kém hiệu quả.', en: '<40% good · >60% inefficient.', cn: '<40%好·>60%低效。', tw: '<40%好·>60%低效。' },
  'fund.loan_deposit': { vi: 'LDR — Cho vay / Huy động', en: 'Loan-to-Deposit', cn: '存贷比', tw: '存貸比' },
  'fund.loan_deposit.note': { vi: 'Dư nợ / Tiền gửi.', en: 'Loans / deposits.', cn: '贷款/存款。', tw: '貸款/存款。' },
  'fund.credit_growth': { vi: 'Tăng trưởng tín dụng', en: 'Credit Growth', cn: '信贷增长', tw: '信貸成長' },
  'fund.credit_growth.note': { vi: 'Tăng trưởng dư nợ cho vay.', en: 'Loan book growth.', cn: '贷款增长。', tw: '貸款成長。' },
  'fund.car': { vi: 'CAR — Hệ số an toàn vốn', en: 'CAR', cn: '资本充足率', tw: '資本充足率' },
  'fund.car.note': { vi: 'Vốn tự có / Tài sản rủi ro. >8% theo chuẩn.', en: 'Capital / risk-weighted assets. >8%.', cn: '资本/风险加权资产。>8%。', tw: '資本/風險加權資產。>8%。' },
};
```

(When pasting, ensure only ONE closing `};` remains for the dict — the market-pillar block in Step 1 ended with `};`; Steps 3-4 insert their entries BEFORE that closing brace, so remove the duplicate closing braces and keep a single one at the very end.)

- [ ] **Step 5: Wire the dict into the merged export**

In `frontend/src/lib/i18n/translations.ts`, in the `export const translations: TranslationDict = { ... }` block (~line 835), add after `...screener,`:

```ts
    ...fundamental,
```

- [ ] **Step 6: Verify**

Run: `cd frontend && npx tsc -b`
Expected: exit 0.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/lib/i18n/translations.ts
git commit -m "feat(fundamental): add i18n labels and threshold notes"
```

---

## Task 9b: FundamentalTab container

Fetches data, filters the catalog to metrics present in the payload, groups by pillar, renders the industry toggle + grid of cards.

**Files:**
- Create: `frontend/src/components/company/FundamentalTab.tsx`

- [ ] **Step 1: Write the container**

Create `frontend/src/components/company/FundamentalTab.tsx`:

```tsx
import { useMemo, useState } from 'react';
import { useFundamentalAnalysis } from '../../lib/hooks/useFundamentalAnalysis';
import { METRIC_CATALOG, PILLAR_ORDER, type Pillar } from '../../lib/screener/metricCatalog';
import { FundamentalChartCard } from './FundamentalChartCard';
import { t, useLanguageStore } from '../../lib/store/languageStore';

interface Props {
  ticker: string;
}

export function FundamentalTab({ ticker }: Props) {
  const language = useLanguageStore((s) => s.language);
  const [showIndustry, setShowIndustry] = useState(true);
  const { data, isLoading, error } = useFundamentalAnalysis({ ticker });

  // metrics actually present in payload, in catalog order, grouped by pillar
  const byPillar = useMemo(() => {
    const groups: Record<Pillar, typeof METRIC_CATALOG> = { market: [], business: [], operations: [] };
    if (!data) return groups;
    for (const def of METRIC_CATALOG) {
      if (data.metrics[def.key]) groups[def.pillar].push(def);
    }
    return groups;
  }, [data]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-16">
        <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary border-t-transparent" />
      </div>
    );
  }
  if (error || !data || data.years.length === 0) {
    return <div className="py-16 text-center text-sm text-on-surface-variant">{t('fund.empty', language)}</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-bold text-on-surface">
          {t('fund.title', language)}
          {data.industry?.l3_name && (
            <span className="ml-2 text-xs font-normal text-on-surface-variant">· {data.industry.l3_name}</span>
          )}
        </h2>
        <label className="flex items-center gap-2 text-xs text-on-surface-variant">
          <input type="checkbox" checked={showIndustry} onChange={(e) => setShowIndustry(e.target.checked)} className="h-4 w-4 accent-[#ffb800]" />
          {t('fund.showIndustry', language)}
        </label>
      </div>

      {PILLAR_ORDER.map((pillar) => {
        const defs = byPillar[pillar];
        if (defs.length === 0) return null;
        return (
          <section key={pillar}>
            <h3 className="mb-2 border-l-2 border-[#ffb800] pl-2 text-sm font-semibold text-on-surface">
              {t(`fund.pillar.${pillar}`, language)}
            </h3>
            <div className="grid grid-cols-2 gap-3 max-lg:grid-cols-1">
              {defs.map((def, i) => (
                <FundamentalChartCard
                  key={def.key}
                  index={i + 1}
                  def={def}
                  series={data.metrics[def.key]}
                  years={data.years}
                  showIndustry={showIndustry}
                  language={language}
                />
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
```

- [ ] **Step 2: Verify it type-checks**

Run: `cd frontend && npx tsc -b`
Expected: exit 0. If `useLanguageStore((s) => s.language)` typing differs, match the screener usage: `const language = useLanguageStore((state) => state.language);`.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/company/FundamentalTab.tsx
git commit -m "feat(fundamental): add FundamentalTab container"
```

---

## Task 9c: Register the tab in CompanyDetail + full build

Adds the tab to `CompanyTab`, the tabs array, and the render switch, then verifies the whole frontend builds.

**Files:**
- Modify: `frontend/src/pages/CompanyDetail.tsx` (4 edits)

- [ ] **Step 1: Import the tab**

In `frontend/src/pages/CompanyDetail.tsx`, after line 46 (`import { CompanyCorporateEventsTab } ...`), add:

```ts
import { FundamentalTab } from '../components/company/FundamentalTab';
```

- [ ] **Step 2: Extend the CompanyTab type**

On line 55, change:

```ts
type CompanyTab = 'chart' | 'financials' | 'health' | 'dividends' | 'events' | 'profile';
```
to:
```ts
type CompanyTab = 'chart' | 'fundamental' | 'financials' | 'health' | 'dividends' | 'events' | 'profile';
```

- [ ] **Step 3: Add the tab to the tabs array**

In the `tabs` array (~line 775), add this entry after the `chart` entry (line 776):

```tsx
        { id: 'fundamental', labelFull: t('company.fundamental', language) || 'Phân tích cơ bản', labelMobile: language === 'vi' ? <span>Phân tích<br />cơ bản</span> : t('company.fundamental', language) || 'Fundamentals' },
```

- [ ] **Step 4: Add the render block**

After the `chart` render block ends and before the `financials` block (`{activeTab === 'financials' && (` ~line 1156), add:

```tsx
                            {activeTab === 'fundamental' && (
                                <FundamentalTab ticker={effectiveTicker} />
                            )}
```

Note: `effectiveTicker` is the variable already used by sibling tabs (e.g. `CompanyDividendsTab ticker={effectiveTicker}`). Use it exactly.

- [ ] **Step 5: Type-check**

Run: `cd frontend && npx tsc -b`
Expected: exit 0.

- [ ] **Step 6: Full production build**

Run: `cd frontend && npx vite build`
Expected: `✓ built in ...`, no errors. Recharts is already a dependency, so no install needed.

- [ ] **Step 7: Manual verification in the app**

Start the dev server, open a company page (e.g. VEA), click the "Phân tích cơ bản" tab. Confirm:
- Three pillar sections render with numbered cards.
- Bar charts for revenue/net_income/eps/market_cap; line charts for ratios; FCF shows positive/negative bars.
- Toggling "Hiện đường ngành" shows/hides the dashed industry line on comparable metrics.
- "Mới nhất" + CAGR line and the threshold note appear under each chart.
- Switching language updates labels/notes.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/pages/CompanyDetail.tsx
git commit -m "feat(fundamental): register Phân tích cơ bản tab in CompanyDetail"
```

---

## Done

All backend tests pass (`cd backend && ../.venv/Scripts/python.exe manage.py test clawdata.tests -v1`), frontend builds clean, and the tab is live. Run the full backend suite once more as a final gate before merging.












