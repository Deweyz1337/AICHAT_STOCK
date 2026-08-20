MAINTENANCE

# Daily
python backend/crawlers/stock_info.py             # daily (after close): ratios, market cap, foreign, profile (~3 min)
python backend/crawlers/daily_candles.py --days 2 # daily: OHLCV candles (~20 sec)
python backend/manage.py calculate_metrics        # daily after candles: change %, avg volume (~2 min)
python backend/manage.py fetch_rates              # daily: FX rates (VND→RMB/TWD/USD)

# Periodic (as needed)
python backend/crawlers/financial_reports.py      # quarterly/annual: financial reports
python backend/crawlers/ownership.py              # monthly/quarterly: ownership/shareholders/subsidiaries
python backend/crawlers/stock_list.py             # when new listings: refresh tickers
