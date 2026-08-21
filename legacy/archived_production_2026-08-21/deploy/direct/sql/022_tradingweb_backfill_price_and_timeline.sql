BEGIN;

CREATE UNIQUE INDEX IF NOT EXISTS uq_company_event_timeline_action_date_type_source
    ON tradingweb_events.company_event_timeline (action_id, event_date, event_type, source);

GRANT USAGE ON SCHEMA market_daily TO tradingweb_writer;
GRANT SELECT, INSERT, UPDATE ON market_daily.price_history TO tradingweb_writer;
GRANT SELECT ON ALL TABLES IN SCHEMA tradingweb_events TO tradingweb_writer;
GRANT INSERT, UPDATE ON ALL TABLES IN SCHEMA tradingweb_events TO tradingweb_writer;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA tradingweb_events TO tradingweb_writer;

COMMIT;
