import psycopg2

conn = psycopg2.connect(
    host='127.0.0.1', port=15432, dbname='openclaw',
    user='claw_readonly', password='openclaw'
)
conn.set_session(readonly=True)
cur = conn.cursor()
cur.execute("SET statement_timeout TO '15s'")

# Focus tables - skip audit hotfix tables
focus_tables = [
    # equity
    ('equity_core', 'stock_profile'),
    ('equity_core', 'stock_statements'),
    ('equity_core', 'icb_industry'),
    ('equity_core', 'fiintrade_field_catalog'),
    ('equity_ratios', 'stock_ratios'),
    ('equity_ratios', 'icb_ratios'),
    # market daily
    ('market_daily', 'equity_trading_stats'),
    ('market_daily', 'equity_trading_stats_intraday_snapshot'),
    ('market_daily', 'price_history'),
    ('market_daily', 'proprietary_trading_daily'),
    ('market_daily', 'proprietary_trading_top_daily'),
    ('market_daily', 'valuation_snapshot'),
    # derivatives
    ('market_derivatives', 'derivative_contract_universe'),
    ('market_derivatives', 'derivative_daily_summary'),
    ('market_derivatives', 'derivative_volume_profile'),
    # intraday
    ('public', 'intraday_feature_daily'),
    ('public', 'intraday_feature_bar'),
    ('public', 'intraday_agent_summary_daily'),
    ('public', 'intraday_raw_bigorder'),
    ('public', 'intraday_universe_snapshot'),
    # tradingweb ref
    ('tradingweb_ref', 'company_i18n'),
    ('tradingweb_ref', 'icb_i18n'),
]

for schema, table in focus_tables:
    print(f"\n{'='*80}")
    print(f"TABLE: {schema}.{table}")
    print('='*80)
    
    try:
        cur.execute(f"SELECT COUNT(*) FROM {schema}.{table}")
        count = cur.fetchone()[0]
        print(f"Row count: {count:,}")
    except Exception as e:
        print(f"COUNT ERROR: {e}")
        conn.rollback()
        continue

    # Columns
    cur.execute("""
        SELECT column_name, data_type, is_nullable
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
        ORDER BY ordinal_position
    """, (schema, table))
    cols = cur.fetchall()
    print(f"Columns ({len(cols)}):")
    for c in cols:
        print(f"  {c[0]:45s} {c[1]:25s} {'NULL' if c[2]=='YES' else 'NOT NULL'}")

    # Sample 2 rows
    try:
        cur.execute(f"SELECT * FROM {schema}.{table} LIMIT 2")
        col_names = [d[0] for d in cur.description]
        rows = cur.fetchall()
        print(f"\nSample ({len(rows)} rows):")
        for row in rows:
            print("  ---")
            for cn, cv in zip(col_names, row):
                val_str = str(cv)
                if len(val_str) > 120:
                    val_str = val_str[:120] + "..."
                print(f"    {cn}: {val_str}")
    except Exception as e:
        print(f"SAMPLE ERROR: {e}")
        conn.rollback()

# Date ranges for key tables
print(f"\n{'='*80}")
print("DATE RANGES FOR KEY TABLES")
print('='*80)

date_queries = [
    ("intraday_feature_daily", "SELECT MIN(session_date), MAX(session_date), COUNT(DISTINCT session_date), COUNT(DISTINCT symbol) FROM public.intraday_feature_daily"),
    ("intraday_feature_bar", "SELECT MIN(session_date), MAX(session_date), COUNT(DISTINCT session_date), COUNT(DISTINCT symbol) FROM public.intraday_feature_bar"),
    ("price_history", "SELECT MIN(trading_date), MAX(trading_date), COUNT(DISTINCT trading_date), COUNT(DISTINCT symbol) FROM market_daily.price_history"),
    ("equity_trading_stats", "SELECT MIN(trading_date), MAX(trading_date), COUNT(DISTINCT trading_date), COUNT(DISTINCT symbol) FROM market_daily.equity_trading_stats"),
    ("proprietary_trading_daily", "SELECT MIN(trading_date), MAX(trading_date), COUNT(DISTINCT trading_date), COUNT(DISTINCT symbol) FROM market_daily.proprietary_trading_daily"),
    ("valuation_snapshot", "SELECT MIN(snapshot_date), MAX(snapshot_date), COUNT(DISTINCT snapshot_date), COUNT(DISTINCT symbol) FROM market_daily.valuation_snapshot"),
]

for name, sql in date_queries:
    try:
        cur.execute(sql)
        r = cur.fetchone()
        print(f"  {name:45s} from={r[0]}  to={r[1]}  dates={r[2]}  symbols={r[3]}")
    except Exception as e:
        print(f"  {name:45s} ERROR: {e}")
        conn.rollback()

conn.close()
print("\nDone!")
