select adjustment_version, adjustment_quality, count(*) as rows
from market_daily.price_history
where adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
group by adjustment_version, adjustment_quality
order by adjustment_version, adjustment_quality;

select f.audit_status, count(*) as factors
from tradingweb_events.price_adjustment_factor f
where f.formula_version='ssi_inferred_v1'
group by f.audit_status
order by f.audit_status;

select p.symbol, count(*) as adjusted_rows, min(p.trading_date) as first_date, max(p.trading_date) as last_date
from market_daily.price_history p
where p.adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
  and p.adjustment_version = 'ssi_inferred_v1'
group by p.symbol
order by adjusted_rows desc
limit 20;

select f.symbol, f.audit_status, count(*) as factors,
       coalesce(sum(case when p.adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
                          and p.adjustment_version = 'ssi_inferred_v1'
                         then 1 else 0 end), 0) as adjusted_rows_for_failed_symbol
from tradingweb_events.price_adjustment_factor f
left join market_daily.price_history p
  on p.symbol = f.symbol
 and p.trading_date < f.exright_date
 and p.instrument_type = 'equity'
where f.formula_version='ssi_inferred_v1'
  and f.audit_status in ('failed','needs_review')
group by f.symbol, f.audit_status
order by f.symbol, f.audit_status;

select count(*) as bad_adjusted_rows
from market_daily.price_history
where adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
  and adjustment_version = 'ssi_inferred_v1'
  and (adjustment_factor <= 0
       or unadjusted_close_price is null
       or close_price is null);
