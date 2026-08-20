select 'parsed_rights_missing_issue_price' as check_name, count(*) as rows
from tradingweb_events.corporate_action_normalized
where parse_status = 'parsed'
  and action_type = 'rights_issue'
  and rights_ratio is not null
  and rights_ratio > 0
  and rights_issue_price_vnd is null;

select symbol, exright_date, event_title, rights_ratio, rights_issue_price_vnd
from tradingweb_events.corporate_action_normalized
where parse_status = 'parsed'
  and action_type = 'rights_issue'
  and rights_ratio is not null
  and rights_ratio > 0
  and rights_issue_price_vnd is null
order by symbol, exright_date
limit 20;

select 'needs_review_total' as check_name, count(*) as rows
from tradingweb_events.corporate_action_normalized
where parse_status <> 'parsed';

select action_type, count(*) as rows
from tradingweb_events.corporate_action_normalized
where parse_status <> 'parsed'
group by action_type
order by rows desc, action_type;

select 'existing_factor_outliers' as check_name, count(*) as rows
from tradingweb_events.price_adjustment_factor
where formula_version = 'ssi_inferred_v1'
  and (single_event_factor <= 0 or single_event_factor > 2 or single_event_factor < 0.05);
