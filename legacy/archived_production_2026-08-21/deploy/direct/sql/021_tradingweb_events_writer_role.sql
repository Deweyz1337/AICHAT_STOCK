BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'tradingweb_writer'
    ) THEN
        CREATE ROLE tradingweb_writer NOLOGIN;
    END IF;
END
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'ubuntu'
    ) THEN
        CREATE ROLE ubuntu LOGIN IN ROLE tradingweb_writer;
    ELSE
        GRANT tradingweb_writer TO ubuntu;
    END IF;
END
$$;

GRANT CONNECT ON DATABASE openclaw TO tradingweb_writer;
GRANT USAGE ON SCHEMA tradingweb_events TO tradingweb_writer;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA tradingweb_events TO tradingweb_writer;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA tradingweb_events TO tradingweb_writer;

ALTER DEFAULT PRIVILEGES IN SCHEMA tradingweb_events
    GRANT SELECT, INSERT, UPDATE ON TABLES TO tradingweb_writer;

ALTER DEFAULT PRIVILEGES IN SCHEMA tradingweb_events
    GRANT USAGE, SELECT ON SEQUENCES TO tradingweb_writer;

COMMIT;
