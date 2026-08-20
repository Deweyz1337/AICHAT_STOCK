-- Check proprietary_trading_top_daily for recent crawl runs
SELECT trading_date, exchange, side, count(*) as cnt, max(crawl_run_id) as run_id
FROM market_daily.proprietary_trading_top_daily
WHERE crawl_run_id >= 68
GROUP BY trading_date, exchange, side
ORDER BY trading_date DESC, exchange, side;

-- Check if there's a crawl_run log table
SELECT trading_date, run_id, status, started_at, completed_at
FROM market_daily.crawl_run
WHERE run_id >= 68
ORDER BY run_id DESC
LIMIT 10;

-- Check equity_trading_stats max date for comparison
SELECT max(trading_date) as equity_max_date FROM market_daily.equity_trading_stats;
