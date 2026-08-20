SELECT symbol, issue_type, severity, count(1) AS rows
FROM tradingweb_events.parse_issue
WHERE symbol IN ('TDM', 'VNX', 'KDH', 'SSI')
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;

SELECT symbol, action_id, issue_type, severity, message
FROM tradingweb_events.parse_issue
WHERE symbol IN ('TDM', 'VNX', 'KDH', 'SSI')
ORDER BY symbol, issue_type, action_id
LIMIT 50;
