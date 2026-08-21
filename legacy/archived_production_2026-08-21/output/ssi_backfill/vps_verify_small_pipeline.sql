SELECT 'batch', batch_id, status, source, purpose, symbol_scope, metadata::text
FROM tradingweb_events.crawl_batch
WHERE batch_id IN (
    '20260606-small-ca',
    '20260606-small-ohlcv'
)
ORDER BY batch_id;

SELECT 'tasks', batch_id, endpoint, status, count(*)::text, sum(rows_written)::text
FROM tradingweb_events.crawl_task
WHERE batch_id IN (
    '20260606-small-ca',
    '20260606-small-ohlcv'
)
GROUP BY batch_id, endpoint, status
ORDER BY batch_id, endpoint, status;

SELECT 'task_errors', batch_id, symbol, endpoint, error_kind, left(coalesce(error_message, ''), 160)
FROM tradingweb_events.crawl_task
WHERE batch_id IN (
    '20260606-small-ca',
    '20260606-small-ohlcv'
)
  AND status <> 'completed'
ORDER BY batch_id, symbol
LIMIT 50;

SELECT 'ca_by_symbol', symbol, count(*)::text, '', '', ''
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'ssi'
  AND symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND exright_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
GROUP BY symbol
ORDER BY symbol;

SELECT 'ca_parse_status', parse_status, count(*)::text, '', '', ''
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'ssi'
  AND symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND exright_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
GROUP BY parse_status
ORDER BY parse_status;

SELECT 'ohlcv_by_symbol', symbol, min(trading_date)::text, max(trading_date)::text, count(*)::text, ''
FROM market_daily.price_history
WHERE source = 'ssi_charts_history'
  AND symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND instrument_type = 'equity'
  AND trading_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
GROUP BY symbol
ORDER BY symbol;

SELECT 'factors_by_symbol', symbol, count(*)::text, min(exright_date)::text, max(exright_date)::text, ''
FROM tradingweb_events.price_adjustment_factor
WHERE symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND exright_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
GROUP BY symbol
ORDER BY symbol;

SELECT 'adjusted_columns', symbol, count(*)::text, min(trading_date)::text, max(trading_date)::text, ''
FROM market_daily.price_history
WHERE symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND instrument_type = 'equity'
  AND trading_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
  AND adjustment_factor IS NOT NULL
GROUP BY symbol
ORDER BY symbol;

SELECT 'parse_issue', p.symbol, n.action_type, n.exright_date::text, p.issue_type, left(n.event_title, 120)
FROM tradingweb_events.parse_issue p
JOIN tradingweb_events.corporate_action_normalized n
  ON n.action_id = p.action_id
WHERE n.source = 'ssi'
  AND n.symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND n.exright_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
ORDER BY p.symbol, n.exright_date
LIMIT 50;
