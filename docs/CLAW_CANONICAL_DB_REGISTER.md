# CLAW Canonical DB Register

## Principle

TRADINGWEB reads directly from CLAW canonical PostgreSQL tables. Active product APIs must use `backend/clawdata/` contracts, not archived scaffold models, as the source of truth for market, company, financial, intraday, macro, or policy data.

## Current Tables

| Product area | Canonical tables | Phase 1 status |
|---|---|---|
| Market overview | `equity_core.stock_profile`, `equity_core.icb_industry`, `equity_ratios.stock_ratios`, `market_daily.equity_trading_stats`, `market_daily.valuation_snapshot`, `market_daily.price_history` | active |
| Company profile | `equity_core.stock_profile`, `equity_core.icb_industry` | active basic profile |
| Financial reports | `equity_core.stock_statements`, `equity_core.fiintrade_field_catalog`, `equity_ratios.stock_ratios` | active, schema-aware |
| Intraday statistics | `public.intraday_feature_daily` and related `public.intraday_*` tables | audit before public display |
| Macro | `core_macro.macro_summary_monthly`, `core_macro.macro_observation_fact`, `core_macro.macro_series_catalog`, provenance/source tables | audit before public display |
| Policy | no selected canonical article source | placeholder only |

## Schema Inventory

### equity_core

- `fiintrade_field_catalog`
- `icb_industry`
- `stock_profile`
- `stock_statements`

### equity_ratios

- `icb_ratios`
- `incremental_ratio_fetch_log`
- `stock_ratios`

### market_daily

- `eod_crawl_log`
- `equity_trading_stats`
- `equity_trading_stats_intraday_snapshot`
- `price_history`
- `proprietary_trading_daily`
- `proprietary_trading_top_daily`
- `valuation_snapshot`

### public intraday

- `intraday_agent_summary_daily`
- `intraday_feature_bar`
- `intraday_feature_daily`
- `intraday_raw_bigorder`
- `intraday_raw_ledata`
- `intraday_universe_snapshot`

Other local intraday support tables may exist on the DB, including crawl run, watermark, market gate, and raw snapshot tables. They are ingestion/ops tables unless explicitly audited for product display.

### core_macro

- `audit_hotfix_*`
- `fiinprox_raw`
- `macro_observation_fact`
- `macro_series_catalog`
- `macro_source_files`
- `macro_summary_monthly`
- `macro_summary_provenance`

## Non-Goals

- Do not map TRADINGWEB financial reports back to legacy `norm_*` fields.
- Do not use archived financial tables as canonical read source.
- Do not activate health scoring until a CLAW-native scoring contract exists.
- Do not publish policy claims without a selected source and verification workflow.
