SELECT symbol,
       trading_date::text,
       close_price::text,
       unadjusted_close_price::text,
       adjustment_factor::text,
       adjustment_policy,
       adjustment_version
FROM market_daily.price_history
WHERE symbol = 'SSI'
  AND instrument_type = 'equity'
  AND trading_date BETWEEN DATE '2024-09-19' AND DATE '2024-09-25'
ORDER BY trading_date;
