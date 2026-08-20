"""Probe indexes on valuation_snapshot + schemas of sibling tables the file also touches."""
import os, io, json, sys, django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from django.db import connection

OUT = {}
with connection.cursor() as c:
    # indexes (catches unique indexes that aren't declared constraints)
    c.execute("""
        SELECT indexname, indexdef
        FROM pg_indexes
        WHERE schemaname='market_daily' AND tablename='valuation_snapshot'
    """)
    OUT["valuation_snapshot_indexes"] = [{"name": r[0], "def": r[1]} for r in c.fetchall()]

    # which tables exist in market_daily
    c.execute("""
        SELECT table_name FROM information_schema.tables
        WHERE table_schema='market_daily' ORDER BY table_name
    """)
    OUT["market_daily_tables"] = [r[0] for r in c.fetchall()]

    # columns of equity_trading_stats (foreign flow / amount) and price_history (close)
    for tbl in ("equity_trading_stats", "price_history"):
        c.execute("""
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema='market_daily' AND table_name=%s
            ORDER BY ordinal_position
        """, [tbl])
        OUT[f"{tbl}_columns"] = [
            {"name": r[0], "type": r[1], "nullable": r[2]} for r in c.fetchall()
        ]
        # unique indexes for these too (for ON CONFLICT design)
        c.execute("""
            SELECT indexdef FROM pg_indexes
            WHERE schemaname='market_daily' AND tablename=%s AND indexdef ILIKE '%%UNIQUE%%'
        """, [tbl])
        OUT[f"{tbl}_unique_indexes"] = [r[0] for r in c.fetchall()]

io.open("scripts/valuation_indexes_report.json", "w", encoding="utf-8").write(
    json.dumps(OUT, ensure_ascii=False, indent=2)
)
print("wrote scripts/valuation_indexes_report.json")
