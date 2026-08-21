select column_name,data_type
from information_schema.columns
where table_schema='equity_core'
  and table_name='stock_profile'
order by ordinal_position;

select coalesce(com_group_code,'(null)') as com_group_code, count(*) as symbols
from equity_core.stock_profile
where symbol is not null
  and btrim(symbol) <> ''
group by coalesce(com_group_code,'(null)')
order by symbols desc, com_group_code;
