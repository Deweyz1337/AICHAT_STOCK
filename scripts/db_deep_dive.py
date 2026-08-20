import psycopg2

conn = psycopg2.connect(
    host='127.0.0.1', port=15432, dbname='openclaw',
    user='claw_readonly', password='openclaw'
)
cur = conn.cursor()
cur.execute("SET statement_timeout TO '15s'")

# 1. Check if VN30 index data exists in price_history
print("=" * 60)
print("1. Index-level data in price_history?")
cur.execute("""
    SELECT DISTINCT com_group_code, COUNT(*) 
    FROM market_daily.price_history 
    GROUP BY com_group_code
""")
for r in cur.fetchall(): print(f"  {r}")

# 2. Distinct values for agent summary fields
print("\n2. Distinct market_state values:")
cur.execute("SELECT market_state, COUNT(*) FROM public.intraday_agent_summary_daily GROUP BY market_state ORDER BY count DESC")
for r in cur.fetchall(): print(f"  {r[0]:20s} {r[1]}")

print("\n3. Distinct flow_bias values:")
cur.execute("SELECT flow_bias, COUNT(*) FROM public.intraday_agent_summary_daily GROUP BY flow_bias ORDER BY count DESC")
for r in cur.fetchall(): print(f"  {r[0]:20s} {r[1]}")

print("\n4. Distinct whale_bias values:")
cur.execute("SELECT whale_bias, COUNT(*) FROM public.intraday_agent_summary_daily GROUP BY whale_bias ORDER BY count DESC")
for r in cur.fetchall(): print(f"  {r[0]:20s} {r[1]}")

print("\n5. Distinct liquidity_regime values:")
cur.execute("SELECT liquidity_regime, COUNT(*) FROM public.intraday_agent_summary_daily GROUP BY liquidity_regime ORDER BY count DESC")
for r in cur.fetchall(): print(f"  {r[0]:20s} {r[1]}")

# 3. Big order trade_type distribution
print("\n6. Big order trade_type distribution:")
cur.execute("SELECT trade_type, match_type, COUNT(*), SUM(total_value) FROM public.intraday_raw_bigorder GROUP BY trade_type, match_type ORDER BY trade_type, match_type")
for r in cur.fetchall(): print(f"  type={r[0]:10s} side={r[1]:3s} count={r[2]:>10,} value={r[3]:>20,.0f}")

# 4. How many bars per session per stock?
print("\n7. Bars per session per stock (sample):")
cur.execute("""
    SELECT symbol, session_date, bar_size, COUNT(*) 
    FROM public.intraday_feature_bar 
    WHERE symbol = 'FPT' AND session_date = '2026-06-04'
    GROUP BY symbol, session_date, bar_size
""")
for r in cur.fetchall(): print(f"  {r}")

# 5. Derivatives: do we have VN30 spot in any table?
print("\n8. Looking for VN30 index in price_history:")
cur.execute("SELECT DISTINCT symbol FROM market_daily.price_history WHERE symbol LIKE '%VN30%' OR symbol LIKE '%VN-INDEX%' OR symbol LIKE '%VNINDEX%'")
results = cur.fetchall()
print(f"  Found: {results}" if results else "  No VN30 index found")

# 6. Proprietary trading markets
print("\n9. Proprietary trading markets:")
cur.execute("SELECT DISTINCT market, trading_date FROM market_daily.proprietary_trading_daily ORDER BY trading_date DESC, market")
for r in cur.fetchall(): print(f"  {r[0]:10s} {r[1]}")

# 7. Foreign flow stats - sample aggregation
print("\n10. Foreign flow by date (top 5 dates):")
cur.execute("""
    SELECT trading_date, 
           COUNT(*) as stocks,
           SUM(foreign_buy_value) as total_fb,
           SUM(foreign_sell_value) as total_fs,
           SUM(foreign_buy_value) - SUM(foreign_sell_value) as net
    FROM market_daily.equity_trading_stats 
    GROUP BY trading_date 
    ORDER BY trading_date DESC 
    LIMIT 5
""")
for r in cur.fetchall(): 
    print(f"  {r[0]} stocks={r[1]} buy={r[2]/1e9:,.1f}B sell={r[3]/1e9:,.1f}B net={r[4]/1e9:,.1f}B")

# 8. Derivative contracts available
print("\n11. Derivative contracts & dates:")
cur.execute("""
    SELECT ds.contract_code, ds.trading_date, ds.close_price, ds.volume, ds.open_interest,
           ds.foreign_buy_volume, ds.foreign_sell_volume
    FROM market_derivatives.derivative_daily_summary ds
    ORDER BY ds.trading_date DESC, ds.volume DESC
    LIMIT 10
""")
for r in cur.fetchall():
    print(f"  {r[0]:15s} date={r[1]} close={r[2]:>8.1f} vol={r[3]:>10,.0f} OI={r[4]:>8,.0f} F.buy={r[5]:>6,.0f} F.sell={r[6]:>6,.0f}")

# 9. Volume profile sample
print("\n12. Volume profile sample (top contract, 1 day):")
cur.execute("""
    SELECT price, buy_volume, sell_volume, total_volume
    FROM market_derivatives.derivative_volume_profile
    WHERE contract_code = '41I1G6000' AND trading_date = '2026-05-22'
    ORDER BY total_volume DESC
    LIMIT 10
""")
for r in cur.fetchall():
    print(f"  price={r[0]:>8.1f} buy={r[1]:>6,.0f} sell={r[2]:>6,.0f} total={r[3]:>6,.0f}")

# 10. Check if we have reference price to calculate basis
print("\n13. Can we get VN30 from equity_trading_stats for basis calc?")
cur.execute("SELECT COUNT(*) FROM market_daily.equity_trading_stats WHERE symbol LIKE '%VN30%'")
r = cur.fetchone()
print(f"  VN30 in equity_trading_stats: {r[0]}")

conn.close()
print("\nDone!")
