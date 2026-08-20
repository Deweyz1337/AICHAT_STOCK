DELETE FROM tradingweb_events.crawl_task
WHERE batch_id = '20260606-ssi-ca-alllimit2-smoke'
  AND endpoint = 'ssi_corporate_actions'
  AND status = 'failed'
  AND page = 0;
