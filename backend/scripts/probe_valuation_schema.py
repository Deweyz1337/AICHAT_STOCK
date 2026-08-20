"""Probe market_daily.valuation_snapshot schema + related, write UTF-8 JSON report."""
import os, io, json, sys, django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from django.db import connection

OUT = {}
with connection.cursor() as c:
    # 1) columns + types of valuation_snapshot
    c.execute("""
        SELECT column_name, data_type, numeric_precision, numeric_scale,
               is_nullable, column_default
        FROM information_schema.columns
        WHERE table_schema='market_daily' AND table_name='valuation_snapshot'
        ORDER BY ordinal_position
    """)
    OUT["valuation_snapshot_columns"] = [
        dict(zip(["name","type","prec","scale","nullable","default"], r))
        for r in c.fetchall()
    ]

    # 2) primary key / unique constraints
    c.execute("""
        SELECT tc.constraint_type, tc.constraint_name,
               string_agg(kcu.column_name, ',' ORDER BY kcu.ordinal_position)
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name=kcu.constraint_name AND tc.table_schema=kcu.table_schema
        WHERE tc.table_schema='market_daily' AND tc.table_name='valuation_snapshot'
          AND tc.constraint_type IN ('PRIMARY KEY','UNIQUE')
        GROUP BY tc.constraint_type, tc.constraint_name
    """)
    OUT["valuation_snapshot_constraints"] = [
        {"type": r[0], "name": r[1], "cols": r[2]} for r in c.fetchall()
    ]

    # 3) row count + date range + distinct symbols
    try:
        c.execute("""
            SELECT count(*), min(trading_date), max(trading_date),
                   count(distinct symbol)
            FROM market_daily.valuation_snapshot
        """)
        r = c.fetchone()
        OUT["valuation_snapshot_stats"] = {
            "rows": r[0], "min_date": str(r[1]), "max_date": str(r[2]),
            "distinct_symbols": r[3],
        }
    except Exception as e:
        OUT["valuation_snapshot_stats_error"] = str(e)

    # 4) sample 2 rows
    try:
        c.execute("SELECT * FROM market_daily.valuation_snapshot ORDER BY trading_date DESC LIMIT 2")
        cols = [d[0] for d in c.description]
        OUT["valuation_snapshot_sample"] = [dict(zip(cols, map(str, r))) for r in c.fetchall()]
    except Exception as e:
        OUT["valuation_snapshot_sample_error"] = str(e)

    # 5) current role + write capability probe
    c.execute("SELECT current_user, current_database()")
    OUT["session"] = dict(zip(["user","db"], c.fetchone()))
    c.execute("""
        SELECT privilege_type FROM information_schema.role_table_grants
        WHERE table_schema='market_daily' AND table_name='valuation_snapshot'
          AND grantee=current_user
    """)
    OUT["valuation_snapshot_my_grants"] = sorted({r[0] for r in c.fetchall()})

io.open("scripts/valuation_schema_report.json", "w", encoding="utf-8").write(
    json.dumps(OUT, ensure_ascii=False, indent=2)
)
print("wrote scripts/valuation_schema_report.json")
