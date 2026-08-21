SELECT count(*)::text
FROM equity_core.stock_profile
WHERE symbol IS NOT NULL
  AND btrim(symbol) <> '';

SELECT symbol
FROM equity_core.stock_profile
WHERE symbol IS NOT NULL
  AND btrim(symbol) <> ''
ORDER BY symbol
LIMIT 10;
