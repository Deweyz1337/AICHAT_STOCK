SELECT 'batch', batch_id, status, source, purpose, symbol_scope
FROM tradingweb_events.crawl_batch
WHERE batch_id IN ('20260606-ssi-ca-pilot', '20260606-ssi-ohlcv-pilot');

SELECT 'tasks', batch_id, endpoint, status, count(*)::text, sum(rows_written)::text
FROM tradingweb_events.crawl_task
WHERE batch_id IN ('20260606-ssi-ca-pilot', '20260606-ssi-ohlcv-pilot')
GROUP BY batch_id, endpoint, status
ORDER BY batch_id, endpoint, status;

SELECT 'raw_total', count(*)::text, '', '', '', ''
FROM tradingweb_events.corporate_action_raw
WHERE source = 'ssi'
  AND symbol = 'SSI'
  AND exright_date = DATE '2024-09-23';

SELECT 'normalized_total', count(*)::text, '', '', '', ''
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'ssi'
  AND symbol = 'SSI'
  AND exright_date = DATE '2024-09-23';

SELECT 'normalized_rows', action_type, cash_amount_vnd::text, stock_ratio::text, rights_ratio::text, rights_issue_price_vnd::text
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'ssi'
  AND symbol = 'SSI'
  AND exright_date = DATE '2024-09-23'
ORDER BY action_type;

SELECT 'price_rows', count(*)::text, '', '', '', ''
FROM market_daily.price_history
WHERE symbol = 'SSI'
  AND instrument_type = 'equity'
  AND trading_date BETWEEN DATE '2024-09-19' AND DATE '2024-09-25';

SELECT 'factor_rows', count(*)::text, '', '', '', ''
FROM tradingweb_events.price_adjustment_factor
WHERE symbol = 'SSI'
  AND exright_date = DATE '2024-09-23';

SELECT 'factor_values',
       prev_trading_date::text,
       prev_adjusted_close_vnd::text,
       prev_unadjusted_close_vnd::text,
       single_event_factor::text,
       cumulative_factor_after_event::text
FROM tradingweb_events.price_adjustment_factor
WHERE symbol = 'SSI'
  AND exright_date = DATE '2024-09-23';

SELECT 'yield_rows', count(*)::text, '', '', '', ''
FROM tradingweb_events.cash_dividend_yield
WHERE symbol = 'SSI'
  AND exright_date = DATE '2024-09-23';

SELECT 'timeline_rows', count(*)::text, '', '', '', ''
FROM tradingweb_events.company_event_timeline
WHERE symbol = 'SSI'
  AND event_date = DATE '2024-09-23';
