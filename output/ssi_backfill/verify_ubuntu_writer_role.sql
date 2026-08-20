BEGIN;

SELECT current_user;
SELECT has_table_privilege(current_user, 'tradingweb_events.crawl_batch', 'INSERT');
SELECT has_table_privilege(current_user, 'tradingweb_events.corporate_action_raw', 'INSERT');
SELECT has_table_privilege(current_user, 'tradingweb_events.corporate_action_normalized', 'INSERT');

INSERT INTO tradingweb_events.crawl_batch (
    batch_id,
    source,
    purpose,
    symbol_scope,
    status
)
VALUES (
    'verify-ubuntu-writer-rollback',
    'ssi',
    'privilege_check',
    'SSI',
    'running'
)
ON CONFLICT (batch_id)
DO UPDATE SET status = EXCLUDED.status;

ROLLBACK;
