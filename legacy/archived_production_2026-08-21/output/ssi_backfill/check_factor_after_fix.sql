select audit_status, count(*) as factors
from tradingweb_events.price_adjustment_factor
where formula_version='ssi_inferred_v1'
group by audit_status
order by audit_status;

select symbol, exright_date, prev_trading_date, cash_amount_vnd, stock_ratio,
       rights_ratio, rights_issue_price_vnd, single_event_factor,
       cumulative_factor_after_event, audit_status, audit_notes
from tradingweb_events.price_adjustment_factor
where formula_version='ssi_inferred_v1'
  and audit_status in ('failed','needs_review')
order by symbol, exright_date desc
limit 50;

select issue_type, severity, count(*) as issues
from tradingweb_events.parse_issue
where issue_type in ('factor_computation_failed','factor_blocked_by_later_failed_event')
group by issue_type, severity
order by issue_type, severity;

select count(*) as bad_apply_eligible_factors
from tradingweb_events.price_adjustment_factor
where formula_version='ssi_inferred_v1'
  and audit_status in ('inferred','sample_verified','verified')
  and (single_event_factor <= 0 or cumulative_factor_after_event <= 0);
