-- Load backfill data into openclaw DB
-- Run on VPS: psql -U openclaw -d openclaw -f /tmp/load_vps.sql

BEGIN;

-- ==================== equity_trading_stats ====================
CREATE TEMP TABLE _stg_ets (
    symbol VARCHAR NOT NULL,
    trading_date DATE NOT NULL,
    total_match_value DOUBLE PRECISION,
    total_match_volume DOUBLE PRECISION,
    total_deal_value DOUBLE PRECISION,
    total_deal_volume DOUBLE PRECISION,
    total_volume DOUBLE PRECISION,
    total_value DOUBLE PRECISION,
    average_price DOUBLE PRECISION,
    foreign_buy_value DOUBLE PRECISION,
    foreign_sell_value DOUBLE PRECISION,
    source VARCHAR NOT NULL DEFAULT 'fiinprox_trading_backfill',
    data_status VARCHAR NOT NULL DEFAULT 'final'
);

\copy _stg_ets (symbol, trading_date, total_match_value, total_match_volume, total_deal_value, total_deal_volume, total_volume, total_value, average_price, foreign_buy_value, foreign_sell_value, source, data_status) FROM '/tmp/fiinprox_trading_stats.csv' WITH (FORMAT csv, HEADER true, NULL '');

SELECT 'ETS staging loaded' AS step, COUNT(*) AS rows FROM _stg_ets;

INSERT INTO market_daily.equity_trading_stats (
    symbol, trading_date, total_match_value, total_match_volume, total_deal_value, total_deal_volume, total_volume, total_value, average_price, foreign_buy_value, foreign_sell_value, source, data_status, observed_at
)
SELECT symbol, trading_date, total_match_value, total_match_volume, total_deal_value, total_deal_volume, total_volume, total_value, average_price, foreign_buy_value, foreign_sell_value, source, data_status, NOW()
FROM _stg_ets
ON CONFLICT (symbol, trading_date) DO NOTHING;

SELECT 'ETS inserted' AS step, COUNT(*) AS rows 
FROM market_daily.equity_trading_stats 
WHERE source = 'fiinprox_trading_backfill';

DROP TABLE _stg_ets;

-- ==================== valuation_snapshot ====================
CREATE TEMP TABLE _stg_val (
    symbol VARCHAR NOT NULL,
    trading_date DATE NOT NULL,
    pe_ttm DOUBLE PRECISION,
    pb DOUBLE PRECISION,
    market_cap DOUBLE PRECISION,
    outstanding_shares DOUBLE PRECISION,
    free_float DOUBLE PRECISION,
    book_value_per_share DOUBLE PRECISION,
    source VARCHAR NOT NULL DEFAULT 'fiinprox_xlsx_backfill',
    data_status VARCHAR NOT NULL DEFAULT 'success'
);

\copy _stg_val (symbol, trading_date, pe_ttm, pb, market_cap, outstanding_shares, free_float, book_value_per_share, source, data_status) FROM '/tmp/fiinprox_valuation.csv' WITH (FORMAT csv, HEADER true, NULL '');

SELECT 'VAL staging loaded' AS step, COUNT(*) AS rows FROM _stg_val;

INSERT INTO market_daily.valuation_snapshot (
    symbol, trading_date, pe_ttm, pb, market_cap, outstanding_shares, free_float, book_value_per_share, source, data_status, observed_at
)
SELECT symbol, trading_date, pe_ttm, pb, market_cap, outstanding_shares, free_float, book_value_per_share, source, data_status, NOW()
FROM _stg_val
ON CONFLICT (symbol, trading_date) DO NOTHING;

SELECT 'VAL inserted' AS step, COUNT(*) AS rows 
FROM market_daily.valuation_snapshot 
WHERE source = 'fiinprox_xlsx_backfill';

DROP TABLE _stg_val;

-- ==================== Verification ====================
SELECT 'ETS total' AS check, COUNT(*) AS rows, MIN(trading_date) AS min_date, MAX(trading_date) AS max_date
FROM market_daily.equity_trading_stats;

SELECT 'VAL total' AS check, COUNT(*) AS rows, MIN(trading_date) AS min_date, MAX(trading_date) AS max_date
FROM market_daily.valuation_snapshot;

COMMIT;

SELECT 'BACKFILL COMPLETE' AS status;
