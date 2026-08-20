\pset pager off

select 'symbols_without_price_rows' as section, sp.symbol, sp.com_group_code, sp.organ_name
from equity_core.stock_profile sp
left join (
  select distinct symbol
  from market_daily.price_history
  where instrument_type = 'equity'
) p on p.symbol = sp.symbol
where sp.symbol is not null
  and btrim(sp.symbol) <> ''
  and p.symbol is null
order by sp.symbol;

select 'adjusted_rows_invalid_null_or_nonpositive' as check_name, count(*) as failing_rows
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

select 'adjusted_rows_factor_gt_1' as check_name, count(*) as rows
from market_daily.price_history
where adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
  and adjustment_version = 'ssi_inferred_v1'
  and adjustment_factor > 1;

select 'apply_eligible_factor_outliers' as check_name, count(*) as rows
from tradingweb_events.price_adjustment_factor
where formula_version='ssi_inferred_v1'
  and audit_status in ('inferred','sample_verified','verified')
  and (single_event_factor < 0.05 or single_event_factor > 2);

select symbol, exright_date, prev_trading_date, prev_adjusted_close_vnd,
       cash_amount_vnd, stock_ratio, rights_ratio, rights_issue_price_vnd,
       single_event_factor, cumulative_factor_after_event, audit_status
from tradingweb_events.price_adjustment_factor
where formula_version='ssi_inferred_v1'
  and audit_status in ('inferred','sample_verified','verified')
  and (single_event_factor < 0.05 or single_event_factor > 2)
order by single_event_factor desc
limit 30;

select 'pure_timeline_only_groups_with_factors' as check_name, count(*) as failing_rows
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

select 'groups_with_timeline_and_price_adjusting_mix' as check_name, count(*) as rows
from tradingweb_events.price_adjustment_factor f
join tradingweb_events.corporate_action_group g on g.group_id = f.group_id
where f.formula_version = 'ssi_inferred_v1'
  and f.audit_status in ('inferred', 'sample_verified', 'verified')
  and exists (
    select 1
    from tradingweb_events.corporate_action_normalized n
    where n.action_id = any(g.action_ids)
      and n.is_price_adjusting = false
  )
  and exists (
    select 1
    from tradingweb_events.corporate_action_normalized n
    where n.action_id = any(g.action_ids)
      and n.is_price_adjusting = true
  );
