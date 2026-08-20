# R1 v2 Evaluator — r1-v2-eval-0038aceeaf

- Generated: `2026-07-18T15:52:38.896095+00:00`
- Endpoint: `http://127.0.0.1:8005`
- Data: real CLAW reads via VPS PostgreSQL tunnel

## Summary

- Route cases: **30/30**
- Route accuracy: **100.00%**
- Hard-zero forbidden payload: **PASS**
- Cleanup: **pass**; empty after cleanup: **True**
- Evaluator gate: **PASS**

## Route results

| Case | Pass | Capability | State | Claims | Evidence | Failures |
|---|---:|---|---|---:|---:|---|
| `market_price_hpg` | PASS | `market_technical` | `full` | `1` | `1` | — |
| `market_price_vnm` | PASS | `market_technical` | `full` | `1` | `1` | — |
| `market_ohlcv_fpt` | PASS | `market_technical` | `full` | `1` | `1` | — |
| `market_technical_tcb` | PASS | `market_technical` | `full` | `1` | `1` | — |
| `market_candles_ssi` | PASS | `market_technical` | `full` | `1` | `1` | — |
| `market_screen_value` | PASS | `screener` | `full` | `10` | `1` | — |
| `market_screen_quality` | PASS | `screener` | `full` | `10` | `1` | — |
| `market_screen_missing_filter` | PASS | `screener` | `out_of_scope` | `0` | `0` | — |
| `market_factor_ic` | PASS | `factor_ic` | `full` | `5` | `1` | — |
| `market_vnindex` | PASS | `market_snapshot` | `full` | `1` | `1` | — |
| `stock_lnst_ssi` | PASS | `financial_fact` | `full` | `1` | `1` | — |
| `stock_revenue_fpt` | PASS | `financial_fact` | `full` | `1` | `1` | — |
| `stock_roe_acb` | PASS | `financial_ratio` | `full` | `1` | `1` | — |
| `stock_nim_tcb_q1` | PASS | `financial_ratio` | `full` | `1` | `1` | — |
| `stock_cashflow_ssi` | PASS | `cash_flow` | `full` | `1` | `1` | — |
| `stock_compare_roe` | PASS | `comparison` | `full` | `3` | `3` | — |
| `stock_compare_margin` | PASS | `comparison` | `full` | `3` | `3` | — |
| `stock_kqkd_ssi` | PASS | `financial_fact` | `out_of_scope` | `0` | `0` | — |
| `stock_unknown_ticker` | PASS | `financial_ratio` | `insufficient` | `0` | `0` | — |
| `stock_education_pe` | PASS | `stable_education` | `full` | `0` | `0` | — |
| `macro_gdp` | PASS | `macro_series` | `insufficient` | `0` | `0` | — |
| `macro_inflation` | PASS | `macro_series` | `insufficient` | `0` | `0` | — |
| `macro_growth` | PASS | `macro_series` | `insufficient` | `0` | `0` | — |
| `macro_interest_rate` | PASS | `macro_series` | `insufficient` | `0` | `0` | — |
| `macro_exchange_rate` | PASS | `macro_series` | `full` | `1` | `1` | — |
| `macro_credit_growth` | PASS | `macro_series` | `insufficient` | `0` | `0` | — |
| `macro_fdi` | PASS | `macro_series` | `insufficient` | `0` | `0` | — |
| `macro_trade_balance` | PASS | `macro_series` | `insufficient` | `0` | `0` | — |
| `macro_policy` | PASS | `macro_series` | `insufficient` | `0` | `0` | — |
| `macro_sector_outlook` | PASS | `macro_series` | `insufficient` | `0` | `0` | — |

## Scope note

This evaluator validates target v2 AnswerState/claims/evidence semantics for one internal Vietnamese route stratum. It does not replace the required multi-persona/locale holdout evaluator, Nginx failure tests, load/2× burst tests, frontend accessibility checks, or release-owner approvals.

## Safety

- Only turn/conversation IDs created by this run are deleted.
- Legacy Chat/Agents tables are not touched.
- `AI_CHAT_V2_ENABLED` is required only in the local test process.
