# VPS Database Structure - 2026-06-30

> Source: read-only introspection of production PostgreSQL database `openclaw` on VPS `ubuntu@23.142.84.61`.
>
> Purpose: canonical database inventory for TRADINGWEB/CLAW work. This is not tied to one implementation phase; later plans should inherit from this document.

## Executive Summary

The VPS database is a shared PostgreSQL database used by TRADINGWEB and CLAW. It contains:

- Market daily data in `market_daily`
- Intraday data in `public`
- Derivatives data in `market_derivatives`
- Equity master/fundamental statement data in `equity_core`
- Derived equity ratio data in `equity_ratios`
- Macro data in `core_macro`
- Corporate-action event and adjustment audit data in `tradingweb_events`
- TRADINGWEB reference/materialized output tables in `tradingweb_ref`
- Django application tables in `tradingweb_app`

Important current state as of the audit:

- Latest daily market data date: `2026-06-29`
- `market_daily.price_history`: `3,165,392` exact rows, `1,573` symbols, date range `2000-07-28 -> 2026-06-29`
- `tradingweb_events.corporate_action_normalized`: `29,625` rows, date range `2008-02-05 -> 2026-06-29`
- Future corporate-action rows at audit time: `0`
- `tradingweb_ref.factor_ic_daily`: `103,024` rows, date range `2025-05-26 -> 2026-06-29`
- Factor IC horizons currently present: `1, 2, 3, 5, 10, 20, 60, 120`
- `tradingweb_ref.factor_stock_rank`: only `eval_horizon = 20`, primary key `(trading_date, symbol)`

## Schemas

| Schema | Role |
| --- | --- |
| `core_macro` | Macro raw, normalized, summary, provenance, and hotfix audit tables |
| `equity_core` | Equity master data, ICB industry hierarchy, field catalog, long-form statements |
| `equity_ratios` | Per-stock and per-industry ratio snapshots |
| `market_daily` | Daily OHLCV, trading statistics, valuation snapshots, proprietary trading |
| `market_derivatives` | Derivative contracts, trade history, daily summary, volume profile |
| `public` | Intraday CLAW tables and market gate/state tables |
| `tradingweb_app` | Django application/auth/content/user tables |
| `tradingweb_events` | Corporate-action raw/normalized data, adjustment factors, crawl audit |
| `tradingweb_ref` | TRADINGWEB reference tables, translations, materialized Factor IC outputs |

## Table Inventory

Row estimates are from PostgreSQL planner statistics unless marked exact in later sections.

| Schema | Table | Type | Approx Rows | Notes |
| --- | --- | --- | ---: | --- |
| `core_macro` | `audit_hotfix_gso_source_location_5y_20260521` | table | 153 | Hotfix audit |
| `core_macro` | `audit_hotfix_nsnn_ratio_20260521` | table | unknown | Hotfix audit |
| `core_macro` | `audit_hotfix_retail_yoy_20260521` | table | unknown | Hotfix audit |
| `core_macro` | `audit_hotfix_social_inv_ytd_20260521` | table | unknown | Hotfix audit |
| `core_macro` | `audit_hotfix_summary_provenance_location_5y_20260521` | table | 100 | Hotfix audit |
| `core_macro` | `audit_hotfix_tourism_jan_20260521` | table | unknown | Hotfix audit |
| `core_macro` | `fiinprox_raw` | table | 51,505 | Macro raw extracted cells |
| `core_macro` | `macro_observation_fact` | table | 50,876 | Normalized macro facts |
| `core_macro` | `macro_series_catalog` | table | 407 | Macro metric catalog |
| `core_macro` | `macro_source_files` | table | 119 | Source file registry |
| `core_macro` | `macro_summary_monthly` | table | 317 | Monthly summary wide table |
| `core_macro` | `macro_summary_provenance` | table | 2,927 | Summary provenance |
| `equity_core` | `fiintrade_field_catalog` | table | 559 | Statement field catalog |
| `equity_core` | `icb_industry` | table | 176 | ICB hierarchy |
| `equity_core` | `stock_profile` | table | 1,564 | Equity master/profile |
| `equity_core` | `stock_statements` | table | 27,602,746 est; 27,829,048 exact | Long-form statements |
| `equity_ratios` | `icb_ratios` | table | 2,887 exact | Industry ratios |
| `equity_ratios` | `incremental_ratio_fetch_log` | table | 2,595 | Ratio fetch log |
| `equity_ratios` | `stock_ratios` | table | 108,493 exact | Stock ratios |
| `market_daily` | `eod_crawl_log` | table | 108 | EOD crawl log |
| `market_daily` | `equity_trading_stats` | table | 260,462 exact | Daily trading value/volume/foreign flow |
| `market_daily` | `equity_trading_stats_intraday_snapshot` | table | 43,628 | Intraday snapshots of trading stats |
| `market_daily` | `price_history` | table | 3,165,392 exact | Adjusted daily OHLCV |
| `market_daily` | `proprietary_trading_daily` | table | 107 | Proprietary market totals |
| `market_daily` | `proprietary_trading_top_daily` | table | 1,147 exact | Proprietary top symbols |
| `market_daily` | `valuation_snapshot` | table | 278,763 exact | Daily valuation snapshot |
| `market_derivatives` | `derivative_contract_universe` | table | 350 | Derivative contract universe |
| `market_derivatives` | `derivative_crawl_log` | table | 107 | Derivatives crawl log |
| `market_derivatives` | `derivative_daily_summary` | table | 199 exact | Derivatives daily summary |
| `market_derivatives` | `derivative_trade_history` | table | 878,876 | Derivatives trades |
| `market_derivatives` | `derivative_volume_profile` | table | 10,024 | Derivatives volume profile |
| `public` | `intraday_agent_summary_daily` | table | 10,028 | Intraday agent summary |
| `public` | `intraday_feature_bar` | table | 112,898 | Intraday bar features |
| `public` | `intraday_feature_daily` | table | 10,403 exact | Intraday daily features |
| `public` | `intraday_raw_bigorder` | table | 3,890,023 | Raw big-order feed |
| `public` | `intraday_raw_ledata` | table | 9,912,350 | Raw LE data feed |
| `public` | `intraday_universe_snapshot` | table | 13,291 | Intraday universe |
| `tradingweb_app` | Django/auth/content/user tables | tables | small/unknown | See Django App Schema |
| `tradingweb_events` | `cash_dividend_yield` | table | 9,475 | Dividend yield audit |
| `tradingweb_events` | `company_event_timeline` | table | 29,610 | Timeline events |
| `tradingweb_events` | `corporate_action_group` | table | 27,728 | Grouped CA formula events |
| `tradingweb_events` | `corporate_action_normalized` | table | 29,625 exact | Parsed corporate actions |
| `tradingweb_events` | `corporate_action_raw` | table | 29,625 exact | Raw corporate actions |
| `tradingweb_events` | `crawl_batch` | table | 37 | CA/OHLCV crawl batches |
| `tradingweb_events` | `crawl_task` | table | 67,330 | Crawl task audit |
| `tradingweb_events` | `event_source` | table | small | Event source registry |
| `tradingweb_events` | `parse_issue` | table | 33 | Parse/audit issues |
| `tradingweb_events` | `price_adjustment_factor` | table | 11,015 exact | CA adjustment factors |
| `tradingweb_events` | `ssi_ohlcv_raw_audit` | table | 41,176 | SSI OHLCV raw audit |
| `tradingweb_ref` | `company_event_title_i18n` | table | 29,249 | Event title translations |
| `tradingweb_ref` | `company_i18n` | table | 1,566 | Company translations |
| `tradingweb_ref` | `exchange_rates` | table | small/unknown | Exchange rates |
| `tradingweb_ref` | `factor_ic_daily` | table | 103,024 exact | Daily Factor IC |
| `tradingweb_ref` | `factor_ic_decay_curve` | table | 376 | Factor IC decay |
| `tradingweb_ref` | `factor_ic_summary` | table | 376 exact | Factor IC summary |
| `tradingweb_ref` | `factor_stock_rank` | table | 800 exact | Factor stock ranking |
| `tradingweb_ref` | `financial_field_aliases` | table | small/unknown | Field aliases |
| `tradingweb_ref` | `financial_field_catalog_enriched` | view | n/a | Enriched financial field view |
| `tradingweb_ref` | `financial_field_translations` | table | 398 | Field translations |
| `tradingweb_ref` | `financial_statement_layouts` | table | small/unknown | Statement layouts |
| `tradingweb_ref` | `icb_i18n` | table | 176 | ICB translations |
| `tradingweb_ref` | `translation_batches` | table | small/unknown | Translation batch audit |

## Core Market Daily Schema

### `market_daily.price_history`

Purpose: canonical daily OHLCV used by charts, market analytics, and Factor IC.

Primary key:

```sql
PRIMARY KEY (symbol, trading_date, instrument_type)
```

Indexes:

```sql
CREATE INDEX idx_price_history_date ON market_daily.price_history (trading_date);
CREATE INDEX idx_price_history_date_symbol ON market_daily.price_history (trading_date, symbol);
```

Important columns:

| Column | Type | Meaning |
| --- | --- | --- |
| `symbol` | varchar | Ticker / index symbol |
| `instrument_type` | varchar | Equity/index/etc. |
| `trading_date` | date | Session date |
| `open_price`, `high_price`, `low_price`, `close_price` | double precision | Adjusted OHLC prices |
| `volume` | double precision | Matched volume |
| `com_group_code` | varchar | Exchange/index group code |
| `source` | varchar | Data source |
| `unadjusted_open_price`, `unadjusted_high_price`, `unadjusted_low_price`, `unadjusted_close_price` | double precision | Raw market prices preserved by CA adjustment pipeline |
| `adjustment_factor` | double precision | Cumulative adjustment factor applied to adjusted OHLC |
| `adjustment_factor_source` | varchar | Usually `identity_adjustment` or `tradingweb_events.price_adjustment_factor` |
| `adjustment_policy` | varchar | Adjustment policy label |
| `adjustment_quality` | varchar | Adjustment quality/audit status |
| `adjustment_computed_at` | timestamptz | Last adjustment computation timestamp |
| `adjustment_version` | varchar | Adjustment formula version |

Exact stats:

| Metric | Value |
| --- | --- |
| Rows | 3,165,392 |
| Distinct symbols | 1,573 |
| Date range | 2000-07-28 -> 2026-06-29 |
| Rows with adjustment metadata | 3,092,934 |
| Rows with `identity_adjustment` | 752,484 |
| Rows with factor-source adjustment | 2,340,450 |
| Rows with `unadjusted_close_price` | 3,092,934 |
| Rows with `close_price` | 3,165,392 |

Current important absence:

- No `ic_open_price`
- No `ic_close_price`
- No `prereference_open`
- No `prereference_close`

### `market_daily.equity_trading_stats`

Purpose: daily trading value/volume, deal/match split, price reference bands, and foreign flow.

Primary key:

```sql
PRIMARY KEY (symbol, trading_date)
```

Index:

```sql
CREATE INDEX idx_equity_trading_stats_date ON market_daily.equity_trading_stats (trading_date);
```

Important columns:

| Column | Type |
| --- | --- |
| `symbol` | varchar |
| `trading_date` | date |
| `average_price` | double precision |
| `total_match_volume`, `total_match_value` | double precision |
| `total_deal_volume`, `total_deal_value` | double precision |
| `total_volume`, `total_value` | double precision |
| `reference_price`, `ceiling_price`, `floor_price` | double precision |
| `foreign_buy_volume`, `foreign_buy_value` | double precision |
| `foreign_sell_volume`, `foreign_sell_value` | double precision |

Exact stats: `260,462` rows, `1,553` symbols, date range `2016-01-04 -> 2026-06-29`.

### `market_daily.valuation_snapshot`

Purpose: daily market cap, valuation, shares, free float, and foreign room.

Primary key:

```sql
PRIMARY KEY (symbol, trading_date)
```

Important columns:

| Column | Type |
| --- | --- |
| `symbol`, `trading_date` | varchar/date |
| `market_cap` | double precision |
| `pe_ttm`, `pb`, `ps` | double precision |
| `book_value_per_share` | double precision |
| `outstanding_shares` | double precision |
| `free_float`, `free_float_rate` | double precision |
| `foreign_room`, `total_foreign_room`, `foreign_pct`, `max_foreign_pct` | double precision |

Exact stats: `278,763` rows, `1,554` symbols, date range `2016-01-04 -> 2026-06-29`.

### Proprietary Trading Tables

`market_daily.proprietary_trading_daily`

| Column Group | Columns |
| --- | --- |
| Key/date | `market`, `trading_date` |
| Values | `total_buy_value`, `total_sell_value`, `net_value`, `total_buy_volume`, `total_sell_volume`, `net_volume` |
| Deal values | `total_deal_buy_volume`, `total_deal_sell_volume`, `total_deal_buy_value`, `total_deal_sell_value` |
| Audit | `source`, `time_frame`, `observed_at`, `crawl_run_id`, `data_status`, `updated_at` |

`market_daily.proprietary_trading_top_daily`

| Column Group | Columns |
| --- | --- |
| Key/date | `exchange`, `trading_date`, `side`, `rank`, `symbol` |
| Values | `total_value`, `total_volume`, `ref_price`, `ceiling_price`, `floor_price`, `match_price` |
| Audit | `source`, `time_frame`, `observed_at`, `crawl_run_id`, `data_status`, `updated_at` |

Exact stats for top table: `1,147` rows, `99` symbols, date range `2026-05-22 -> 2026-06-29`.

## Corporate Action And Adjustment Schema

All production CA event/adjustment tables live under `tradingweb_events`.

### CA Flow

```text
corporate_action_raw
  -> corporate_action_normalized
  -> corporate_action_group
  -> price_adjustment_factor
  -> market_daily.price_history adjusted OHLC + unadjusted_* preservation
```

### `tradingweb_events.corporate_action_raw`

Purpose: raw provider events from SSI/manual sources.

Primary key:

```sql
PRIMARY KEY (raw_id)
```

Unique constraints:

```sql
UNIQUE (source, symbol, payload_hash)
UNIQUE (source, symbol, provider_event_id)
```

Important columns:

| Column | Type | Meaning |
| --- | --- | --- |
| `raw_id` | bigint | Raw row ID |
| `batch_id` | text | FK to `crawl_batch` |
| `source` | text | FK to `event_source` |
| `provider_event_id` | text | Provider event ID |
| `symbol`, `provider_symbol`, `exchange` | text | Security identifiers |
| `provider_event_code`, `event_list_code`, `event_name`, `event_title` | text | Provider event metadata |
| `public_date`, `issue_date`, `exright_date`, `record_date` | date | Event dates |
| `value_text`, `ratio_text`, `raw_event_description` | text | Raw terms |
| `raw_payload` | jsonb | Full provider payload |
| `payload_hash` | text | Dedup hash |
| `adapter_version` | text | Parser/adapter version |
| `fetched_at` | timestamptz | Fetch timestamp |

Exact stats: `29,625` rows, `1,560` symbols, ex-date range `2008-02-05 -> 2026-06-29`.

### `tradingweb_events.corporate_action_normalized`

Purpose: parsed, normalized corporate actions.

Primary key:

```sql
PRIMARY KEY (action_id)
```

Unique constraint:

```sql
UNIQUE (source, raw_id, parser_version)
```

Important columns:

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | bigint | Normalized action ID |
| `raw_id` | bigint | FK to raw |
| `canonical_event_key` | text | Canonical dedup/grouping key |
| `symbol` | text | Ticker |
| `action_type` | text | Event type |
| `event_code`, `event_name`, `event_title` | text | Event labels |
| `exright_date`, `record_date`, `payment_or_issue_date`, `public_date` | date | Event dates |
| `cash_amount_vnd` | numeric | Cash dividend amount |
| `stock_ratio` | numeric | Stock dividend/bonus ratio |
| `rights_ratio` | numeric | Rights issue ratio |
| `rights_issue_price_vnd` | numeric | Rights issue price |
| `share_quantity` | numeric | Share quantity term |
| `is_price_adjusting` | boolean | Whether event affects price adjustment |
| `is_timeline_event` | boolean | Whether event appears on timeline |
| `source`, `source_priority`, `parser_version` | text/int | Source/parser metadata |
| `parse_confidence`, `parse_status` | numeric/text | Parse quality |
| `created_at`, `updated_at` | timestamptz | Audit timestamps |

Checks:

- `parse_status` in `parsed`, `needs_review`, `failed`, `ignored`, `superseded`
- `action_type` in supported action enum including `cash_dividend`, `stock_dividend`, `bonus_issue`, `rights_issue`, `agm`, `egm`, etc.

Indexes:

```sql
CREATE INDEX idx_action_normalized_symbol_exright ON tradingweb_events.corporate_action_normalized (symbol, exright_date);
CREATE INDEX idx_action_normalized_canonical_key ON tradingweb_events.corporate_action_normalized (canonical_event_key);
```

Exact status:

| Metric | Value |
| --- | --- |
| Rows | 29,625 |
| Parsed rows | 29,610 |
| Price-adjusting parsed rows | 12,445 |
| Future rows | 0 |
| Future price-adjusting rows | 0 |
| Date range | 2008-02-05 -> 2026-06-29 |

### `tradingweb_events.corporate_action_group`

Purpose: group normalized actions by symbol/ex-date/formula event terms.

Primary key:

```sql
PRIMARY KEY (group_id)
```

Unique constraint:

```sql
UNIQUE (symbol, exright_date, formula_event_key)
```

Important columns:

| Column | Type |
| --- | --- |
| `group_id` | bigint |
| `symbol` | text |
| `exright_date` | date |
| `formula_event_key` | text |
| `cash_amount_vnd_total` | numeric |
| `stock_ratio_total` | numeric |
| `rights_ratio_total` | numeric |
| `rights_issue_price_vnd_weighted` | numeric |
| `event_count` | integer |
| `action_ids` | bigint array |
| `source_summary` | jsonb |
| `group_parse_status`, `parser_version` | text |

Approx rows: `27,728`.

### `tradingweb_events.price_adjustment_factor`

Purpose: auditable adjustment factors computed from grouped corporate actions.

Primary key:

```sql
PRIMARY KEY (factor_id)
```

Unique constraint:

```sql
UNIQUE (group_id, formula_version)
```

Index:

```sql
CREATE INDEX idx_factor_symbol_exright ON tradingweb_events.price_adjustment_factor (symbol, exright_date);
```

Important columns:

| Column | Type | Meaning |
| --- | --- | --- |
| `factor_id` | bigint | Factor row ID |
| `group_id` | bigint | FK to CA group |
| `symbol` | text | Ticker |
| `exright_date` | date | Ex-right date |
| `prev_trading_date` | date | Previous trading date used for reference close |
| `prev_adjusted_close_vnd` | numeric | Adjusted close before ex-date |
| `future_cumulative_factor` | double precision | Future cumulative factor |
| `prev_adjusted_reference_vnd` | numeric | Reference price used in formula |
| `prev_unadjusted_close_vnd` | numeric | Raw close before ex-date |
| `cash_amount_vnd`, `stock_ratio`, `rights_ratio`, `rights_issue_price_vnd` | numeric | Event terms |
| `single_event_factor` | double precision | Single event adjustment factor |
| `cumulative_factor_after_event` | double precision | Cumulative factor after event |
| `formula_version` | text | Formula version |
| `computed_at` | timestamptz | Compute timestamp |
| `audit_status`, `audit_notes` | text | Audit status/notes |

Checks:

- `single_event_factor > 0`
- `cumulative_factor_after_event > 0`
- `audit_status` in `inferred`, `sample_verified`, `verified`, `needs_review`, `failed`

Exact stats: `11,015` rows, `1,298` symbols, ex-date range `2008-12-09 -> 2026-06-29`.

### Other CA/Audit Tables

| Table | Purpose | Key/Index Notes |
| --- | --- | --- |
| `tradingweb_events.cash_dividend_yield` | Cash dividend yield audit | PK `dividend_yield_id`; unique `(symbol, exright_date, action_id)` |
| `tradingweb_events.company_event_timeline` | Timeline events for company pages | PK `timeline_id`; index `(symbol, event_date)`; unique `(action_id, event_date, event_type, source)` |
| `tradingweb_events.crawl_batch` | Crawl batch registry | PK `batch_id` |
| `tradingweb_events.crawl_task` | Per-symbol/page crawl tasks | unique `(batch_id, symbol, endpoint, window_start, window_end, page)`; index `(batch_id, status)` |
| `tradingweb_events.event_source` | Source registry | PK `source` |
| `tradingweb_events.parse_issue` | Parse/audit issues | PK `issue_id`; partial unique `(action_id, issue_type)` where `action_id IS NOT NULL` |
| `tradingweb_events.ssi_ohlcv_raw_audit` | Raw SSI OHLCV audit payloads | unique `(symbol, window_start, window_end, payload_hash)` |

## Factor IC And Ranking Schema

All current Factor IC materialized output tables live in `tradingweb_ref`.

### `tradingweb_ref.factor_ic_daily`

Purpose: daily cross-sectional IC per factor/horizon/date.

Primary key:

```sql
PRIMARY KEY (factor, horizon, trading_date)
```

Columns:

| Column | Type |
| --- | --- |
| `factor` | varchar |
| `horizon` | integer |
| `trading_date` | date |
| `ic` | double precision |
| `rank_ic` | double precision |
| `n_symbols` | integer |

Exact stats:

| Metric | Value |
| --- | --- |
| Rows | 103,024 |
| Factors | 47 |
| Date range | 2025-05-26 -> 2026-06-29 |

Current freshness by horizon:

| Horizon | Max Any Date | Max Non-Null Date | Rows | Non-Null Rows |
| ---: | --- | --- | ---: | ---: |
| 1 | 2026-06-29 | 2026-06-24 | 12,878 | 10,694 |
| 2 | 2026-06-29 | 2026-06-23 | 12,878 | 10,649 |
| 3 | 2026-06-29 | 2026-06-22 | 12,878 | 10,604 |
| 5 | 2026-06-29 | 2026-06-18 | 12,878 | 10,514 |
| 10 | 2026-06-29 | 2026-06-11 | 12,878 | 10,289 |
| 20 | 2026-06-29 | 2026-05-28 | 12,878 | 9,839 |
| 60 | 2026-06-29 | 2026-03-30 | 12,878 | 8,078 |
| 120 | 2026-06-29 | 2025-12-25 | 12,878 | 5,482 |

### `tradingweb_ref.factor_ic_summary`

Purpose: per-factor/per-horizon summary metrics for UI/API.

Primary key:

```sql
PRIMARY KEY (factor, horizon)
```

Columns:

| Column | Type |
| --- | --- |
| `factor`, `horizon` | varchar/int |
| `ic_mean`, `rank_ic_mean`, `ic_std_adj`, `ic_ir` | double precision |
| `t_stat`, `p_ic_gt_002`, `p_ic_lt_002` | double precision |
| `monotonicity`, `quintile_spread` | double precision |
| `rolling_ic_60d` | double precision |
| `baseline_ic`, `baseline_ic_ir`, `drop_pct` | double precision |
| `status`, `family` | varchar |
| `computed_at` | timestamptz |

Current horizons:

| Horizon | Factors | Last Computed |
| ---: | ---: | --- |
| 1 | 47 | 2026-06-29 11:23:17+00 |
| 2 | 47 | 2026-06-29 11:23:17+00 |
| 3 | 47 | 2026-06-29 11:23:17+00 |
| 5 | 47 | 2026-06-29 11:23:17+00 |
| 10 | 47 | 2026-06-29 11:23:17+00 |
| 20 | 47 | 2026-06-29 11:23:17+00 |
| 60 | 47 | 2026-06-29 11:23:17+00 |
| 120 | 47 | 2026-06-29 11:23:17+00 |

### `tradingweb_ref.factor_ic_decay_curve`

Purpose: per-factor decay curve.

Primary key:

```sql
PRIMARY KEY (factor, lag)
```

Columns: `factor`, `lag`, `rank_ic_mean`.

Rows: `376`.

### `tradingweb_ref.factor_stock_rank`

Purpose: IC-weighted stock ranking output.

Primary key:

```sql
PRIMARY KEY (trading_date, symbol)
```

Columns:

| Column | Type |
| --- | --- |
| `trading_date` | date |
| `symbol` | varchar |
| `ic_score` | double precision |
| `rank` | integer |
| `quintile` | integer |
| `top_factors` | text |
| `eval_horizon` | integer default 20 |
| `computed_at` | timestamptz |

Exact stats:

| Metric | Value |
| --- | --- |
| Rows | 800 |
| Dates | 8 |
| Symbols | 100 |
| Date range | 2026-06-18 -> 2026-06-29 |
| Horizons | `[20]` |

Important limitation:

- Because the primary key is `(trading_date, symbol)`, the table cannot store multiple horizons for the same date/symbol without a schema change.

## Equity Core And Ratio Schema

### `equity_core.stock_profile`

Purpose: equity universe/master profile.

Primary key:

```sql
PRIMARY KEY (symbol)
```

Important columns:

| Column | Type |
| --- | --- |
| `symbol` | varchar |
| `organ_code` | varchar |
| `com_type` | varchar |
| `icb_code`, `icb_code_l3` | varchar |
| `com_group_code` | varchar |
| `organ_type_code` | varchar |
| `organ_name`, `organ_short_name` | varchar |
| `icb_rank`, `icb_total_ranked` | integer |
| `growth_grade`, `value_grade`, `momentum_grade`, `vgm_grade` | varchar |
| `control_status` | varchar |
| `updated_at` | timestamp |

Exact stats: `1,564` rows/symbols.

### `equity_core.icb_industry`

Purpose: ICB hierarchy.

Important columns: `icb_code`, `icb_name`, `icb_short_name`, `parent_icb_code`, `icb_level`, `icb_code_path`, `icb_name_path`.

Rows: `176`.

### `equity_core.stock_statements`

Purpose: long-form financial statement facts.

Important columns:

| Column | Type |
| --- | --- |
| `symbol` | varchar |
| `year`, `period` | integer |
| `frequency` | varchar |
| `stmt_type` | varchar |
| `field_code` | varchar |
| `value` | double precision |
| `updated_at` | timestamp |

Exact stats: `27,829,048` rows, `1,540` symbols, year range `2000 -> 2026`.

### `equity_core.fiintrade_field_catalog`

Purpose: statement field metadata and coverage.

Important columns: `stmt_type`, `field_code`, `label`, `label_status`, `scope`, `prefix`, `inferred_stmt_type`, `is_key_field`, `row_count`, `symbol_count`, `period_count`, `year_min`, `year_max`, `latest_year`, `latest_period`, `latest_frequency`, `frequency_scope`, `sample_symbol`, `unit_note`, `source`, `updated_at`.

Rows: `559`.

### `equity_ratios.stock_ratios`

Purpose: stock-level derived financial and valuation ratios.

Important columns:

| Column Group | Columns |
| --- | --- |
| Key | `symbol`, `year`, `period`, `frequency` |
| Basic financials | `revenue`, `net_income`, `total_assets`, `total_liab`, `equity` |
| Profitability | `roe`, `roa`, `gross_margin`, `ebit_margin`, `net_margin`, `roic` |
| Valuation | `pe`, `pb`, `ps`, `ev_ebitda`, `peg`, `market_cap`, `shares_out`, `bvps`, `eps` |
| Growth | `profit_growth`, `revenue_growth` |
| Banking ratios | `nim`, `casa`, `npl_ratio`, `coverage_ratio`, `cost_to_income`, `loan_deposit`, `credit_growth`, `deposit_growth`, `nii_growth`, `car` |
| Balance/liquidity | `current_ratio`, `cash_ratio`, `quick_ratio`, `debt_equity`, `borrowing_equity`, `financial_leverage`, `interest_coverage` |
| Efficiency | `asset_turnover`, `fa_turnover`, `receivables_days`, `inventory_days`, `payables_days`, `cash_cycle` |
| Cash flow | `cf_lending_out`, `cf_lending_in` |

Exact stats: `108,493` rows, `1,538` symbols, year range `2010 -> 2026`.

### `equity_ratios.icb_ratios`

Purpose: ICB industry-level derived ratios.

Important columns:

| Column Group | Columns |
| --- | --- |
| Key | `icb_code`, `icb_name`, `year`, `period`, `frequency` |
| Ratios | `roe`, `roa`, `pe`, `pb`, `profit_growth`, `nim`, `casa`, `npl_ratio`, `coverage_ratio`, `cost_to_income`, `loan_deposit`, `credit_growth`, `deposit_growth`, `nii_growth`, `gross_margin`, `net_margin`, `ebit_margin`, `roic`, `current_ratio`, `debt_equity`, `revenue_growth`, `ev_ebitda`, `asset_turnover`, `receivables_days`, `inventory_days`, `payables_days` |

Exact stats: `2,887` rows, `36` ICB codes, year range `2010 -> 2026`.

## Macro Schema

### `core_macro.macro_observation_fact`

Purpose: normalized macro time series facts.

Important columns: `country_code`, `metric_code`, `period_start`, `period_end`, `frequency`, `value`, `unit_standard`, `source_id`, `source_file_id`, `source_location`, `release_date`, `vintage_date`, `revision_status`, `confidence`, `ingested_at`.

Approx rows: `50,876`.

### `core_macro.macro_series_catalog`

Purpose: macro metric catalog.

Important columns: `metric_code`, `display_name`, `concept_group`, `source_preference`, `frequency_native`, `unit_standard`, `definition`, `transform_policy`.

Approx rows: `407`.

### `core_macro.macro_summary_monthly`

Purpose: wide monthly macro summary for UI/API.

Important columns include: `period_start`, `yoy_real_gdp_total`, `yoy_rt_total`, `yoy_exp_total`, `yoy_imp_total`, `yoy_iip_all`, `pmi`, `cpi_all`, `cpi_mom`, `cpi_yoy`, `cpi_core_yoy`, `yoy_int_visitors`, `yoy_fdi_disbursement`, `public_invest_cap_yoy`, `social_investment_yoy`, `term_on`, `term_1y`, `credit_outstanding`, `m2`, `updated_at`.

Approx rows: `317`.

### Macro Raw/Provenance Tables

| Table | Purpose |
| --- | --- |
| `core_macro.fiinprox_raw` | Extracted raw macro cells |
| `core_macro.macro_source_files` | Source file registry and hashes |
| `core_macro.macro_summary_provenance` | Provenance for selected summary values |
| `core_macro.audit_hotfix_*` | Hotfix backup/audit tables |

## Intraday Schema (`public`)

The `public` schema contains CLAW intraday data.

### `public.intraday_raw_ledata`

Important columns: `source`, `symbol`, `session_date`, `source_id`, `source_hash`, `page_cursor`, `ingest_sequence`, `trunc_time`, `match_price`, `match_vol`, `match_type`, `trade_type`, `accumulated_volume`, `accumulated_value`, `run_id`, `ingested_at`.

Approx rows: `9,912,350`.

### `public.intraday_raw_bigorder`

Important columns: `source`, `symbol`, `session_date`, `source_id`, `source_hash`, `page_cursor`, `ingest_sequence`, `trunc_time`, `match_price`, `match_vol`, `match_type`, `trade_type`, `total_value`, `run_id`, `ingested_at`.

Approx rows: `3,890,023`.

### `public.intraday_feature_bar`

Important columns: `symbol`, `session_date`, `bar_start`, `bar_size`, `feature_version`, `buy_vol`, `sell_vol`, `ofi`, `buy_sell_ratio`, `vwap`, `trade_count`, `whale_score`, `vpin`, `kyle_lambda`, `realized_vol`, `flow_bias`, `coverage_ratio`, `updated_at`.

Approx rows: `112,898`.

### `public.intraday_feature_daily`

Important columns: `symbol`, `session_date`, `as_of`, `feature_version`, daily feature aggregates.

Exact stats: `10,403` rows, `399` symbols, date range `2026-05-13 -> 2026-06-30`.

### Other Intraday Tables

| Table | Purpose |
| --- | --- |
| `public.intraday_agent_summary_daily` | Daily agent summary with JSON risk/highlight/warning fields |
| `public.intraday_universe_snapshot` | Per-session universe snapshot |

Note: production services also reference `public.intraday_market_gate`, but the Django DB user used for introspection did not have table visibility/permission during one audit query. The systemd prechecks still read it through service environment/permissions.

## Derivatives Schema

| Table | Purpose | Approx/Exact Rows |
| --- | --- | ---: |
| `market_derivatives.derivative_contract_universe` | Contract universe | 350 approx |
| `market_derivatives.derivative_crawl_log` | Crawl log | 107 approx |
| `market_derivatives.derivative_daily_summary` | Daily summary | 199 exact |
| `market_derivatives.derivative_trade_history` | Trade history | 878,876 approx |
| `market_derivatives.derivative_volume_profile` | Volume profile | 10,024 approx |

`derivative_daily_summary` exact stats: `199` rows, `10` contracts, date range `2026-05-22 -> 2026-06-29`.

## Reference And Translation Schema

### `tradingweb_ref`

| Table/View | Purpose | Key Notes |
| --- | --- | --- |
| `company_i18n` | Company translation/reference | PK `ticker`; active index on `ticker` where `is_active` |
| `company_event_title_i18n` | Company event title translations | PK `translation_id`; unique `timeline_id`; indexes on active/symbol/date |
| `icb_i18n` | ICB translations | PK `icb_code`; active indexes by level/parent |
| `exchange_rates` | Exchange rates | PK `(base_currency, currency)` |
| `financial_field_aliases` | Financial field aliases | PK `alias_code` |
| `financial_field_translations` | Field translations | PK `(stmt_type, normalized_field_code)` |
| `financial_statement_layouts` | Statement layout config | PK `(stmt_type, financial_schema, normalized_field_code)` |
| `financial_field_catalog_enriched` | View | Enriched financial field metadata |
| `translation_batches` | Translation batch audit | PK `id`; unique `(source_name, source_hash)` |

## Django Application Schema (`tradingweb_app`)

This schema contains standard Django auth/content/session tables plus TRADINGWEB app tables.

Table groups:

| Group | Tables |
| --- | --- |
| Auth/users | `accounts_user`, `accounts_otp`, `accounts_social_account`, `accounts_user_groups`, `accounts_user_user_permissions`, `auth_group`, `auth_group_permissions`, `auth_permission`, `token_blacklist_blacklistedtoken`, `token_blacklist_outstandingtoken` |
| Django internals | `django_admin_log`, `django_content_type`, `django_migrations`, `django_session` |
| Content | `articles`, `articles_companies`, `articles_tags`, `tags` |
| Companies | `companies`, `company_ownership`, `company_shareholder`, `company_subsidiary`, `ownership_type` |
| ICB app hierarchy | `icb_level1`, `icb_level2`, `icb_level3`, `icb_level4`, `icb_level5` |
| Policies | `policies`, `policy_categories` |
| User data | `userdata_savedfilter`, `userdata_viewhistory`, `userdata_watchlist` |
| Core | `core_exchangerate` |

Most app tables have Django-generated primary keys and foreign-key indexes. Notable unique indexes include:

- `tags.name`, `tags.slug`
- `ownership_type.code`
- ICB child uniqueness by parent/name
- watchlist/view-history uniqueness by `(user_id, company_id)`
- outstanding token uniqueness by `jti`

## Operational Data Flow

### Daily Market/CA/IC Pipeline

Current systemd order observed on VPS:

```text
10:25 UTC  corporate-actions-adjustment.service
10:30 UTC  market-daily-eod.service
11:00 UTC  factor-ic-daily.service
```

Current CA service:

```text
/opt/claw/.venv/bin/python -m claw_crawl.pipelines.corporate_actions.jobs.update_daily_adjustments --require-market-gate
```

The CA orchestrator lives in CLAW:

```text
Local source: C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL
VPS runtime:  /opt/claw
```

The CA orchestrator calls TradingWeb backfill scripts on VPS to write events/factors/apply adjustments:

```text
/home/ubuntu/tradingweb_backfill/backend/scripts/run_ssi_backfill.py
```

### Adjustment Storage Pattern

Canonical price reads use `market_daily.price_history.open_price` and `close_price`, which are adjusted prices. Raw prices are preserved in `unadjusted_*` columns.

Adjustment factor auditability is split between:

- `tradingweb_events.price_adjustment_factor`: event-level adjustment factors
- `market_daily.price_history.adjustment_*`: applied cumulative factor metadata per price row

## Design Notes And Constraints

### Current Gaps Relevant To Future Work

- There are no future CA rows at audit time, so any process needing ex-date lookahead requires CA lookahead ingestion first.
- There are no IC-specific price columns in `price_history`.
- Factor stock ranking cannot store multiple horizons until the primary key includes `eval_horizon`.
- Factor IC daily history currently reflects the daily rolling command state, not necessarily a full 10-year backfill.

### Recommended Naming If IC-Specific Price Layer Is Added Later

If a future plan adds an IC-specific price layer, prefer names that state purpose:

- `ic_open_price`
- `ic_close_price`
- `ic_price_source`
- `ic_price_computed_at`

This avoids confusing canonical adjusted prices with prereference/IC-only prices.

### Read/Write Ownership

| Area | Runtime Owner | Source Code Location |
| --- | --- | --- |
| Daily market/CA crawl orchestration | CLAW | `C:\Users\WE\PyCharmMiscProject\CLAW\VPS_CRAW_TOTAL` locally, `/opt/claw` on VPS |
| CA backfill writers/factor logic | TradingWeb backfill copy called by CLAW | TRADINGWEB repo plus deployed `/home/ubuntu/tradingweb_backfill` |
| Factor IC computation/API/UI | TRADINGWEB | `C:\Users\WE\Projects\TRADINGWEB` |
| Web app/Django tables | TRADINGWEB | `C:\Users\WE\Projects\TRADINGWEB` |

## Audit Queries Used

Representative read-only introspection queries:

```sql
SELECT schema_name
FROM information_schema.schemata
WHERE schema_name NOT LIKE 'pg_%'
  AND schema_name <> 'information_schema'
ORDER BY schema_name;
```

```sql
SELECT table_schema, table_name, table_type
FROM information_schema.tables
WHERE table_schema IN (
  'core_macro', 'equity_core', 'equity_ratios', 'market_daily',
  'market_derivatives', 'public', 'tradingweb_app',
  'tradingweb_events', 'tradingweb_ref'
)
ORDER BY table_schema, table_name;
```

```sql
SELECT column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = '<schema>'
  AND table_name = '<table>'
ORDER BY ordinal_position;
```

```sql
SELECT c.conname, c.contype, pg_get_constraintdef(c.oid)
FROM pg_constraint c
JOIN pg_class t ON c.conrelid = t.oid
JOIN pg_namespace n ON t.relnamespace = n.oid
WHERE n.nspname = '<schema>'
  AND t.relname = '<table>'
ORDER BY c.conname;
```

```sql
SELECT indexname, indexdef
FROM pg_indexes
WHERE schemaname = '<schema>'
  AND tablename = '<table>'
ORDER BY indexname;
```
