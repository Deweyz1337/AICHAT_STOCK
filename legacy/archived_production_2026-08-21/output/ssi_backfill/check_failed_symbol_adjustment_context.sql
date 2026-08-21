with flagged_symbols as (
  select distinct symbol
  from tradingweb_events.price_adjustment_factor
  where formula_version='ssi_inferred_v1'
    and audit_status in ('failed','needs_review')
)
select f.symbol, f.audit_status, count(*) as factors
from tradingweb_events.price_adjustment_factor f
join flagged_symbols s on s.symbol = f.symbol
where f.formula_version='ssi_inferred_v1'
group by f.symbol, f.audit_status
order by f.symbol, f.audit_status;

select p.symbol, count(*) as adjusted_rows, min(p.trading_date) as first_adjusted, max(p.trading_date) as last_adjusted
from market_daily.price_history p
join (
  select distinct symbol
  from tradingweb_events.price_adjustment_factor
  where formula_version='ssi_inferred_v1'
    and audit_status in ('failed','needs_review')
) s on s.symbol = p.symbol
where p.adjustment_policy='ssi_adjusted_to_unadjusted_v1'
  and p.adjustment_version='ssi_inferred_v1'
group by p.symbol
order by p.symbol;

select f.symbol, f.exright_date, f.audit_status, f.audit_notes
from tradingweb_events.price_adjustment_factor f
where f.formula_version='ssi_inferred_v1'
  and f.audit_status in ('failed','needs_review')
order by f.symbol, f.exright_date desc;
