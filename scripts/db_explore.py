import psycopg2

conn = psycopg2.connect(
    host='127.0.0.1',
    port=15432,
    dbname='openclaw',
    user='claw_readonly',
    password='openclaw'
)
cur = conn.cursor()

print("=" * 80)
print("ALL TABLES")
print("=" * 80)
cur.execute("""
    SELECT table_schema, table_name 
    FROM information_schema.tables 
    WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
    ORDER BY table_schema, table_name
""")
for r in cur.fetchall():
    print(f"  {r[0]}.{r[1]}")

print("\n" + "=" * 80)
print("TABLE DETAILS (columns, types, row counts)")
print("=" * 80)

cur.execute("""
    SELECT table_schema, table_name 
    FROM information_schema.tables 
    WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
    AND table_type = 'BASE TABLE'
    ORDER BY table_schema, table_name
""")
tables = cur.fetchall()

for schema, table in tables:
    # Get row count
    try:
        cur.execute(f"SELECT COUNT(*) FROM {schema}.{table}")
        count = cur.fetchone()[0]
    except Exception as e:
        count = f"ERROR: {e}"
        conn.rollback()
    
    print(f"\n--- {schema}.{table} ({count} rows) ---")
    
    # Get columns
    cur.execute("""
        SELECT column_name, data_type, is_nullable
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
        ORDER BY ordinal_position
    """, (schema, table))
    
    for col in cur.fetchall():
        print(f"  {col[0]:40s} {col[1]:20s} {'NULL' if col[2] == 'YES' else 'NOT NULL'}")

print("\n" + "=" * 80)
print("SAMPLE DATA FROM KEY TABLES")
print("=" * 80)

# Sample from tables that look statistics-related
sample_tables = []
for schema, table in tables:
    if any(keyword in table.lower() for keyword in ['statistic', 'intraday', 'ofi', 'trade', 'market', 'stock', 'daily', 'candle', 'financial', 'macro', 'sector', 'industry']):
        sample_tables.append((schema, table))

for schema, table in sample_tables:
    print(f"\n--- SAMPLE: {schema}.{table} (first 3 rows) ---")
    try:
        cur.execute(f"SELECT * FROM {schema}.{table} LIMIT 3")
        cols = [desc[0] for desc in cur.description]
        print(f"  Columns: {cols}")
        for row in cur.fetchall():
            print(f"  {row}")
    except Exception as e:
        print(f"  ERROR: {e}")
        conn.rollback()

conn.close()
