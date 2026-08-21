SELECT 'price_constraints' AS section, conname, pg_get_constraintdef(oid)
FROM pg_constraint
WHERE conrelid = 'market_daily.price_history'::regclass
ORDER BY conname;

SELECT 'price_columns' AS section, column_name, is_nullable, data_type
FROM information_schema.columns
WHERE table_schema = 'market_daily'
  AND table_name = 'price_history'
ORDER BY ordinal_position;

SELECT 'events_tables' AS section, tablename, '', ''
FROM pg_tables
WHERE schemaname = 'tradingweb_events'
ORDER BY tablename;

SELECT 'ssi_price_sample' AS section,
       symbol,
       trading_date::text,
       close_price::text
FROM market_daily.price_history
WHERE symbol = 'SSI'
  AND trading_date BETWEEN DATE '2024-09-18' AND DATE '2024-09-25'
ORDER BY trading_date;

SELECT 'ssi_normalized_sample' AS section,
       symbol,
       action_type,
       exright_date::text,
       cash_amount_vnd::text,
       stock_ratio::text,
       rights_ratio::text,
       rights_issue_price_vnd::text
FROM tradingweb_events.corporate_action_normalized
WHERE symbol = 'SSI'
ORDER BY exright_date, action_type;
