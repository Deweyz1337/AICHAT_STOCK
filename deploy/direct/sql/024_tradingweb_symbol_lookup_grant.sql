BEGIN;

GRANT USAGE ON SCHEMA equity_core TO tradingweb_writer;
GRANT SELECT ON equity_core.stock_profile TO tradingweb_writer;

COMMIT;
