# Big Snapshot Tab — Backend Design Notes

Companion to [the implementation plan](../plans/2026-06-16-big-snapshot-tab.md). This file documents the schema assumptions made during the backend build (Tasks 0-7) since the live VPS Postgres is not reachable from the agent's environment. Every assumption is cross-checked against the existing `backend/clawdata/*_queries.py` modules that already query the same database in production; anything that cannot be verified by existing module SQL is flagged below.

> **Current scope decision (2026-07-02):** Big Snapshot intentionally omits the macro heatmap because the Macro tab owns that workflow. Backend responses keep `macro: null` for compatibility and should be evaluated against the seven non-macro content sections.

## Sources of truth

The assumptions below are grounded in the SQL these modules already issue against the canonical CLAW DB:

- `backend/clawdata/macro_queries.py`
- `backend/clawdata/moneyflow_queries.py`
- `backend/clawdata/queries.py`
- `backend/clawdata/index_groups.py`
- `backend/clawdata/intraday_queries.py`
- `backend/clawdata/microstructure_queries.py`
- `backend/clawdata/derivatives_queries.py`
- `backend/clawdata/footprint_queries.py`

If those modules ship a query against a column, the column exists in production. If they don't, the column is "new" and may need verification against the live DB before merging.

## Tables and columns assumed by `big_snapshot_queries.py`

| Table | Columns used | Verified by |
| --- | --- | --- |
| `core_macro.macro_summary_monthly` | `period_start`, all fields listed in `_MACRO_ROW_DEFS` (yoy_real_gdp_total, yoy_rt_total, yoy_exp_total, yoy_imp_total, yoy_iip_all, pmi, cpi_mom, cpi_yoy, cpi_core_yoy, yoy_int_visitors, yoy_fdi_disbursement, public_invest_cap_yoy, social_investment_yoy, term_on, credit_outstanding, m2) | `macro_queries.MACRO_GROUPS` already references the same column set. |
| `core_macro.macro_observation_fact` | `metric_code`, `period_start`, `value` for `export_tong_xuat_khau_gia_tri_thang`, `import_tong_nhap_khau_gia_tri_thang`, `fx_ban_vnd_usd_vcb`, `fx_ban_vnd_usd_free_market` | `macro_queries._fetch_fact_metric_values` queries the same fact table; FX metric codes match the legacy `build_report.macro_heatmap`. |
| `equity_core.stock_profile` | `symbol`, `organ_short_name`, `organ_name`, `com_group_code`, `icb_code`, `icb_code_l3` | `moneyflow_queries`, `queries.fetch_stock_overview`, `queries.fetch_company_detail` all join here on the same columns. |
| `equity_core.icb_industry` | `icb_code`, `icb_name`, `icb_level` | `queries.fetch_icb_levels` and `moneyflow_queries.fetch_sector_moneyflow` use these columns. |
| `equity_ratios.stock_ratios` | `symbol`, `frequency`, `year`, `period`, `revenue`, `net_income`, `pe`, `pb`, `roe`, `roa`, `market_cap`, plus the sector-detail metric columns (nim, casa, cost_of_fund, loan_deposit, npl_ratio, coverage_ratio, cost_to_income, credit_growth, deposit_growth, nii_growth, gross_margin, net_margin, ebit_margin, roic, current_ratio, debt_equity, revenue_growth, ev_ebitda, asset_turnover, receivables_days, inventory_days, payables_days, cash_cycle) | `queries.fetch_fundamental_analysis` already projects revenue, net_income, roe, roa, pe, pb, eps, bvps, market_cap, shares_out, equity, all the bank metrics, and all corporate metrics from this exact table. `coverage_ratio`, `nii_growth`, `cost_of_fund`, and `cash_cycle` are **new** assumptions for this module — flagged with `# TODO(verify)` in code. |
| `equity_ratios.icb_ratios` | `icb_code`, `frequency`, `year`, plus the same sector-detail metric columns | `queries.fetch_fundamental_analysis` projects icb.roe/roa/pe/pb/ev_ebitda/revenue_growth/gross_margin/ebit_margin/net_margin/debt_equity/current_ratio/receivables_days/inventory_days/asset_turnover/nim/npl_ratio/casa/cost_to_income/loan_deposit/credit_growth from this table. `coverage_ratio`, `cost_of_fund`, `cash_cycle`, `nii_growth`, and `payables_days` are not used by `queries.py` and are **new** — also flagged with `# TODO(verify)`. |
| `market_daily.price_history` | `symbol`, `trading_date`, `open_price`, `high_price`, `low_price`, `close_price`, `volume` | All current modules read these columns. |
| `market_daily.equity_trading_stats` | `symbol`, `trading_date`, `total_value`, `total_volume`, `pct_price_change`, `foreign_buy_value`, `foreign_sell_value`, `foreign_buy_volume`, `foreign_sell_volume` | `moneyflow_queries` reads exactly these. |
| `market_daily.valuation_snapshot` | `symbol`, `trading_date`, `market_cap`, `outstanding_shares`, `free_float`, `foreign_room`, `foreign_pct` | `queries.fetch_company_detail` and `moneyflow_queries.fetch_sector_moneyflow` reference market_cap, foreign_room, foreign_pct, free_float. `outstanding_shares` is a column we infer from the screener (it returns `outstanding_shares` from `val.outstanding_shares`); see `queries.fetch_stock_overview`. Confirmed. |
| `market_daily.proprietary_trading_daily` | `symbol`, `trading_date`, `total_buy_value`, `total_sell_value`, `total_buy_volume`, `total_sell_volume`, `net_value`, `market` | `moneyflow_queries.fetch_proprietary_moneyflow` reads these columns; the `market` filter is set to `'ALL'`. |
| `market_daily.proprietary_trading_top_daily` | `symbol`, `trading_date`, `side`, `total_value`, `total_volume`, `match_price`, `ref_price`, `exchange`, `rank` | `moneyflow_queries._fetch_top_proprietary` and `_fetch_proprietary_top` already query this table with `exchange = 'ALL'` and `side = 'BUY'/'SELL'`. |

## Index group / VN30 / VNINDEX membership

The plan considered two options. Decision: **use the static membership map from `clawdata/index_groups.py`** for VN30/VN100/VNFIN/etc, and use `equity_core.stock_profile.com_group_code = 'VNINDEX'` for the broader VNINDEX universe.

Reasoning:

- `moneyflow_queries.HOSE_GROUP_CODE = 'VNINDEX'` already uses `com_group_code = 'VNINDEX'` to mean "all HOSE-listed stocks tracked by VNINDEX". This is consistent with how the existing money flow tab works in production.
- `index_groups.py` ships a frozen list of VN30/VNX50/VN100/VNDIAMOND/VNFIN/etc constituents (last refreshed when the file was committed). The plan's Task 2 SQL aggregates per `com_group_code` — but the only group code recorded in `stock_profile` for HOSE rows is `VNINDEX`. The other index groups must be filtered by membership list.
- For Phase 1 the index returns table iterates the 13 indices in `INDEXES`. We compute their values as a market-cap-weighted aggregate over the static membership rather than relying on a column that does not exist.

Implementation note: `_fetch_index_returns_and_liquidity` constructs a per-index symbol filter from `index_groups.STATIC_INDEX_GROUP_SYMBOLS`. VNINDEX itself is computed from `com_group_code = 'VNINDEX'`. Both feed through the same `_compute_index_returns` helper.

## Index closing series

There is **no** `market_daily.index_history` table in the existing modules; nothing in `clawdata/` reads such a table. So the plan's fallback applies: compute index value as `SUM(close_price * market_cap) / SUM(market_cap)` per (group, trading_date). This is what the plan already proposed in Task 2; documented here as the chosen approach.

Caveat: this aggregate is not the official VNINDEX value — it drifts from the published index during corporate actions because we do not apply the official adjustment factors. Acceptable for Phase 1; documented in the panel subtitle when the frontend renders.

## Liquidity history

`SUM(equity_trading_stats.total_value)` over the VNINDEX universe per trading day. This is exactly what `moneyflow_queries._fetch_summary_kpi` does for the latest date; `_fetch_index_returns_and_liquidity` extends the same pattern over a 60-trading-day window.

## EMA200 breadth

No dedicated breadth fact table exists. The breadth computation reads `price_history` for ~420 calendar days × VNINDEX universe and computes EMA200 in Python. This is heavy (~10 MB of rows per request before cache); the 15-minute cache TTL absorbs it. If P95 latency exceeds 2s we should materialize a daily breadth table — out of scope for this plan.

## Latest trading date / latest quarter

- Latest trading date: `MAX(trading_date) FROM market_daily.equity_trading_stats`. Same approach as `moneyflow_queries._fetch_latest_trading_date`.
- Latest quarter: `MAX(year, period) FROM equity_ratios.stock_ratios WHERE frequency='quarter'`. Used for Q1 earnings + VN30 earnings sections.

## Cache behavior

`TTL_BIG_SNAPSHOT = 15 * 60` (15 minutes). The DB updates EOD; 15 min lets late corrections propagate without doing 10 SQL statements on every page load.

## Open assumptions flagged in code

`# TODO(verify)` markers near these spots — please double-check against the live DB before merging:

1. `equity_ratios.stock_ratios.coverage_ratio`, `nii_growth`, `cost_of_fund`, `cash_cycle` — not referenced by any other module, but listed in the Plan's Task 5 metric set.
2. `equity_ratios.icb_ratios.coverage_ratio`, `cost_of_fund`, `cash_cycle`, `nii_growth`, `payables_days` — same, plus several extra industry-level columns referenced for the sector benchmark band.
3. `market_daily.proprietary_trading_top_daily.exchange` filter — confirmed in `moneyflow_queries`. No flag.

If any of these columns turns out not to exist, the relevant helper either skips that row or returns `None` for the metric — the response shape stays valid. Tests cover `coverage = {}` and missing-column paths.

## Out of scope (deferred to frontend tasks 8-10)

Everything UI: hooks, components, route registration, i18n labels. The backend ships a fully-typed JSON payload covering all eight sections of the Plan's Data Contract; frontend wiring follows in a separate PR.
