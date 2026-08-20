select 'factor_rows' as section, count(*) as rows
from tradingweb_events.price_adjustment_factor
where formula_version = 'ssi_inferred_v1';

select 'latest_factors' as section, symbol, exright_date, prev_trading_date,
       prev_adjusted_close_vnd, cash_amount_vnd, stock_ratio, rights_ratio,
       rights_issue_price_vnd, single_event_factor, computed_at
from tradingweb_events.price_adjustment_factor
where formula_version = 'ssi_inferred_v1'
order by computed_at desc
limit 20;

select 'group_rows' as section, count(*) as rows
from tradingweb_events.corporate_action_group;

select 'latest_groups' as section, symbol, exright_date, cash_amount_vnd_total,
       stock_ratio_total, rights_ratio_total, rights_issue_price_vnd_weighted,
       event_count, created_at, updated_at
from tradingweb_events.corporate_action_group
order by greatest(created_at, updated_at) desc
limit 20;
