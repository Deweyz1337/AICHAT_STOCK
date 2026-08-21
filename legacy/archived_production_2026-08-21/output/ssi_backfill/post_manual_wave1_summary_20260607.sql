SELECT 'manual_normalized_rows=' || count(*)
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'manual'
  AND parser_version = 'manual_ca_v1';

SELECT 'manual_wave1_rows=' || count(*)
FROM tradingweb_events.corporate_action_raw
WHERE source = 'manual'
  AND batch_id = '20260607-manual-overrides-wave1';

SELECT 'factor_review_total=' || count(*)
FROM tradingweb_events.price_adjustment_factor
WHERE formula_version = 'ssi_inferred_v1'
  AND audit_status IN ('failed', 'needs_review');

SELECT 'materialized_price_rows=' || count(*)
FROM market_daily.price_history
WHERE adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
  AND adjustment_version = 'ssi_inferred_v1';

SELECT symbol || ',' || exright_date || ',' || action_type || ',' ||
       COALESCE(cash_amount_vnd::text, '') || ',' ||
       COALESCE(stock_ratio::text, '') || ',' ||
       COALESCE(rights_ratio::text, '') || ',' ||
       COALESCE(rights_issue_price_vnd::text, '')
FROM tradingweb_events.corporate_action_normalized
WHERE source = 'manual'
ORDER BY symbol, exright_date, action_id;
