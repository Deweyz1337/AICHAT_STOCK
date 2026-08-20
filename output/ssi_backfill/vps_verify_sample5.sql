SELECT 'batch', batch_id, status, source, purpose, symbol_scope
FROM tradingweb_events.crawl_batch
WHERE batch_id = '20260606-ssi-ca-sample5';

SELECT 'tasks', endpoint, status, count(*)::text, sum(rows_written)::text
FROM tradingweb_events.crawl_task
WHERE batch_id = '20260606-ssi-ca-sample5'
GROUP BY endpoint, status;

SELECT 'by_symbol', symbol, count(*)::text, '', ''
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'ssi'
  AND symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND exright_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
GROUP BY symbol
ORDER BY symbol;

SELECT 'by_status', parse_status, count(*)::text, '', ''
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'ssi'
  AND symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND exright_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
GROUP BY parse_status
ORDER BY parse_status;

SELECT 'by_action', action_type, parse_status, count(*)::text, ''
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'ssi'
  AND symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND exright_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
GROUP BY action_type, parse_status
ORDER BY action_type, parse_status;

SELECT 'needs_review', symbol, action_type, exright_date::text, event_title
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'ssi'
  AND symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND exright_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
  AND parse_status <> 'parsed'
ORDER BY symbol, exright_date
LIMIT 20;

SELECT 'parse_issue', p.symbol, n.action_type, n.exright_date::text, p.issue_type
FROM tradingweb_events.parse_issue p
JOIN tradingweb_events.corporate_action_normalized n
  ON n.action_id = p.action_id
WHERE n.source = 'ssi'
  AND n.symbol IN ('SSI', 'TCB', 'MWG', 'FPT', 'HPG')
  AND n.exright_date BETWEEN DATE '2018-01-01' AND DATE '2026-06-06'
ORDER BY p.symbol, n.exright_date
LIMIT 20;
