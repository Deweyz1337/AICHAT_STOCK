\pset pager off

select '01_duplicate_price_history_pk' as check_name, count(*) as failing_rows
from (
  select symbol, trading_date, instrument_type, count(*) as rows
  from market_daily.price_history
  group by symbol, trading_date, instrument_type
  having count(*) > 1
) d;

select '02_ohlcv_batch_tasks' as check_name,
       count(*) filter (where status = 'completed') as completed_tasks,
       count(*) filter (where status <> 'completed') as non_completed_tasks,
       coalesce(sum(rows_written), 0) as rows_written
from tradingweb_events.crawl_task
where batch_id = '20260606_204955-full-market-ohlcv';

select '03_ohlcv_symbol_coverage' as check_name,
       count(*) as symbols,
       min(first_date) as earliest_first_date,
       max(last_date) as latest_last_date,
       min(rows) as min_rows_per_symbol,
       percentile_disc(0.5) within group (order by rows) as median_rows_per_symbol,
       max(rows) as max_rows_per_symbol
from (
  select symbol, min(trading_date) as first_date, max(trading_date) as last_date, count(*) as rows
  from market_daily.price_history
  where instrument_type = 'equity'
  group by symbol
) s;

select '04_symbols_without_price_rows' as check_name, count(*) as failing_rows
from equity_core.stock_profile sp
left join (
  select distinct symbol
  from market_daily.price_history
  where instrument_type = 'equity'
) p on p.symbol = sp.symbol
where sp.symbol is not null
  and btrim(sp.symbol) <> ''
  and p.symbol is null;

select '05_corporate_raw_vs_normalized' as check_name,
       (select count(*) from tradingweb_events.corporate_action_raw) as raw_rows,
       (select count(*) from tradingweb_events.corporate_action_normalized) as normalized_rows;

select '06_normalized_parse_status' as check_name, parse_status, count(*) as rows
from tradingweb_events.corporate_action_normalized
group by parse_status
order by parse_status;

select '07_factor_audit_status' as check_name, audit_status, count(*) as rows
from tradingweb_events.price_adjustment_factor
where formula_version = 'ssi_inferred_v1'
group by audit_status
order by audit_status;

select '08_bad_apply_eligible_factor' as check_name, count(*) as failing_rows
from tradingweb_events.price_adjustment_factor
where formula_version = 'ssi_inferred_v1'
  and audit_status in ('inferred', 'sample_verified', 'verified')
  and (single_event_factor <= 0 or cumulative_factor_after_event <= 0);

select '09_materialized_adjustments' as check_name,
       count(*) as adjusted_rows,
       min(trading_date) as first_adjusted_date,
       max(trading_date) as last_adjusted_date,
       min(adjustment_factor) as min_adjustment_factor,
       max(adjustment_factor) as max_adjustment_factor
from market_daily.price_history
where adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
  and adjustment_version = 'ssi_inferred_v1';

select '10_bad_adjusted_rows' as check_name, count(*) as failing_rows
from market_daily.price_history
where adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
  and adjustment_version = 'ssi_inferred_v1'
  and (
    adjustment_factor <= 0
    or close_price is null
    or unadjusted_close_price is null
    or unadjusted_open_price is null
    or unadjusted_high_price is null
    or unadjusted_low_price is null
  );

select '10b_apply_eligible_factor_outliers' as check_name, count(*) as failing_rows
from tradingweb_events.price_adjustment_factor
where formula_version = 'ssi_inferred_v1'
  and audit_status in ('inferred', 'sample_verified', 'verified')
  and (
    single_event_factor < 0.05
    or single_event_factor > 2
  );

select '11_ssi_20240923_group' as check_name,
       g.symbol,
       g.exright_date,
       g.cash_amount_vnd_total,
       g.stock_ratio_total,
       g.rights_ratio_total,
       g.rights_issue_price_vnd_weighted,
       g.event_count,
       g.group_parse_status
from tradingweb_events.corporate_action_group g
where g.symbol = 'SSI'
  and g.exright_date = date '2024-09-23'
order by g.group_id;

select '12_ssi_20240923_factor' as check_name,
       f.symbol,
       f.exright_date,
       f.prev_trading_date,
       f.prev_adjusted_close_vnd,
       f.prev_unadjusted_close_vnd,
       f.single_event_factor,
       f.audit_status
from tradingweb_events.price_adjustment_factor f
where f.symbol = 'SSI'
  and f.exright_date = date '2024-09-23'
  and f.formula_version = 'ssi_inferred_v1';

select '13_ssi_materialized_sample' as check_name,
       symbol,
       trading_date,
       close_price,
       unadjusted_close_price,
       adjustment_factor,
       adjustment_quality
from market_daily.price_history
where symbol = 'SSI'
  and trading_date in (date '2024-09-20', date '2024-09-23')
order by trading_date;

select '14_cash_dividend_yield' as check_name,
       count(*) as yield_rows,
       count(*) filter (where yield_pct <= 0 or prev_unadjusted_close_vnd <= 0) as bad_yield_rows
from tradingweb_events.cash_dividend_yield;

select '15_timeline_only_factors' as check_name, count(*) as failing_rows
from tradingweb_events.price_adjustment_factor f
join tradingweb_events.corporate_action_group g on g.group_id = f.group_id
where f.formula_version = 'ssi_inferred_v1'
  and f.audit_status in ('inferred', 'sample_verified', 'verified')
  and not exists (
    select 1
    from tradingweb_events.corporate_action_normalized n
    where n.action_id = any(g.action_ids)
      and n.is_price_adjusting = true
  );

select '16_parse_issue_export_candidates' as check_name,
       count(*) filter (where parse_status <> 'parsed') as parse_review_rows
from tradingweb_events.corporate_action_normalized;
