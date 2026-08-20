SELECT 'normalized_total=' || count(*)
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'ssi'
  AND parser_version = 'ssi_ca_v1';

SELECT 'normalized_needs_review=' || count(*)
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'ssi'
  AND parser_version = 'ssi_ca_v1'
  AND parse_status <> 'parsed';

SELECT 'parse_issue_total=' || count(*)
FROM tradingweb_events.parse_issue;

SELECT 'parse_issue_parse_total=' || count(*)
FROM tradingweb_events.parse_issue
WHERE issue_type LIKE 'parse_%';

SELECT 'factor_total=' || count(*)
FROM tradingweb_events.price_adjustment_factor
WHERE formula_version = 'ssi_inferred_v1';

SELECT 'factor_review_total=' || count(*)
FROM tradingweb_events.price_adjustment_factor
WHERE formula_version = 'ssi_inferred_v1'
  AND audit_status IN ('failed', 'needs_review');

SELECT 'yield_rows=' || count(*)
FROM tradingweb_events.cash_dividend_yield;

SELECT 'timeline_rows=' || count(*)
FROM tradingweb_events.company_event_timeline;

SELECT 'materialized_price_rows=' || count(*)
FROM market_daily.price_history
WHERE adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
  AND adjustment_version = 'ssi_inferred_v1';

SELECT 'latest_batch=' || batch_id || ',status=' || status || ',completed_at=' || completed_at
FROM tradingweb_events.crawl_batch
WHERE batch_id = '20260607-ssi-repair-full-v1';
