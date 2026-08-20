BEGIN;

CREATE UNIQUE INDEX IF NOT EXISTS uq_parse_issue_action_issue_type
    ON tradingweb_events.parse_issue (action_id, issue_type)
    WHERE action_id IS NOT NULL;

COMMIT;
