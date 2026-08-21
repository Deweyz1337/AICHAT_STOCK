select 'adjusted_rows' as metric, count(*)::text as value
from market_daily.price_history
where adjustment_policy='ssi_adjusted_to_unadjusted_v1'
  and adjustment_version='ssi_inferred_v1'
union all
select 'factor_failed', count(*)::text
from tradingweb_events.price_adjustment_factor
where formula_version='ssi_inferred_v1' and audit_status='failed'
union all
select 'factor_needs_review', count(*)::text
from tradingweb_events.price_adjustment_factor
where formula_version='ssi_inferred_v1' and audit_status='needs_review'
union all
select 'factor_sample_verified', count(*)::text
from tradingweb_events.price_adjustment_factor
where formula_version='ssi_inferred_v1' and audit_status='sample_verified';

select 'apply_eligible_factor_outliers' as check_name, count(*) as rows
from tradingweb_events.price_adjustment_factor
where formula_version='ssi_inferred_v1'
  and audit_status in ('inferred','sample_verified','verified')
  and (single_event_factor < 0.05 or single_event_factor > 2);

select symbol, exright_date, audit_status, audit_notes
from tradingweb_events.price_adjustment_factor
where formula_version='ssi_inferred_v1'
  and audit_status='failed'
order by symbol, exright_date desc;
