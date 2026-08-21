SELECT batch_id, status, metadata::text
FROM tradingweb_events.crawl_batch
WHERE batch_id = '20260606-ssi-ca-alllimit2-smoke';

SELECT symbol, endpoint, status, error_kind, error_message
FROM tradingweb_events.crawl_task
WHERE batch_id = '20260606-ssi-ca-alllimit2-smoke'
ORDER BY symbol;
