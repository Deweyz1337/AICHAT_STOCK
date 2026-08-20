SELECT column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'equity_core'
  AND table_name = 'stock_profile'
ORDER BY ordinal_position;

SELECT *
FROM equity_core.stock_profile
WHERE symbol IN ('A32', 'AAA', 'SSI', 'FPT')
ORDER BY symbol
LIMIT 10;
