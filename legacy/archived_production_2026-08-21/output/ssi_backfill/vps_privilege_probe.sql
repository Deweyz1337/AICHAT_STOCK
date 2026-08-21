SELECT current_user;
SELECT has_table_privilege(current_user, 'market_daily.price_history', 'SELECT');
SELECT has_table_privilege(current_user, 'market_daily.price_history', 'INSERT');
SELECT has_table_privilege(current_user, 'market_daily.price_history', 'UPDATE');
SELECT has_table_privilege(current_user, 'tradingweb_events.price_adjustment_factor', 'INSERT');
SELECT has_table_privilege(current_user, 'tradingweb_events.company_event_timeline', 'INSERT');
