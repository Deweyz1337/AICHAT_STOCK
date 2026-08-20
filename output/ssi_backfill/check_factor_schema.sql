select column_name, data_type, is_nullable
from information_schema.columns
where table_schema='tradingweb_events'
  and table_name='price_adjustment_factor'
order by ordinal_position;

select conname, pg_get_constraintdef(oid) as constraint_def
from pg_constraint
where conrelid = 'tradingweb_events.price_adjustment_factor'::regclass
order by conname;
