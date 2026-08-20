"""
Generate SQL INSERT statements from backfill JSON files.

Produces a SQL file that can be run directly on VPS via:
    sudo -u postgres psql -d openclaw -f /tmp/import_index.sql

Usage:
    python scripts/gen_import_sql.py
"""
import json
import sys
from pathlib import Path
from datetime import datetime, timezone


def escape_sql(v):
    if v is None:
        return "NULL"
    if isinstance(v, str):
        return "'" + v.replace("'", "''") + "'"
    return str(v)


def main():
    input_dir = Path("output/index_backfill")
    output_file = Path("output/index_backfill/import_index.sql")
    
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S+00")
    
    with open(output_file, "w", encoding="utf-8") as out:
        out.write("-- Auto-generated index backfill import\n")
        out.write(f"-- Generated: {now_str}\n")
        out.write("BEGIN;\n\n")
        
        total = 0
        for f in sorted(input_dir.glob("*.json")):
            if f.name.startswith("_"):
                continue
            
            rows = json.load(open(f, encoding="utf-8"))
            if not rows:
                continue
            
            symbol = rows[0]["symbol"]
            out.write(f"-- {symbol}: {len(rows)} rows\n")
            
            for r in rows:
                out.write(
                    "INSERT INTO market_daily.price_history "
                    "(symbol, instrument_type, organ_code, trading_date, "
                    "open_price, high_price, low_price, close_price, volume, "
                    "com_group_code, source, observed_at, data_status, updated_at) "
                    "VALUES ("
                    f"{escape_sql(r['symbol'])}, 'index', NULL, "
                    f"{escape_sql(r['trading_date'])}, "
                    f"{escape_sql(r.get('open_price'))}, "
                    f"{escape_sql(r.get('high_price'))}, "
                    f"{escape_sql(r.get('low_price'))}, "
                    f"{escape_sql(r['close_price'])}, "
                    f"{escape_sql(r.get('volume'))}, "
                    f"NULL, 'vietcap_gap_chart_backfill', "
                    f"'{now_str}', 'success', '{now_str}'"
                    ") ON CONFLICT (symbol, trading_date, instrument_type) DO UPDATE SET "
                    "open_price = EXCLUDED.open_price, "
                    "high_price = EXCLUDED.high_price, "
                    "low_price = EXCLUDED.low_price, "
                    "close_price = EXCLUDED.close_price, "
                    "volume = EXCLUDED.volume, "
                    "source = EXCLUDED.source, "
                    "updated_at = EXCLUDED.updated_at "
                    "WHERE market_daily.price_history.source = 'vietcap_gap_chart_backfill' "
                    "OR market_daily.price_history.close_price IS NULL;\n"
                )
                total += 1
            
            out.write("\n")
        
        out.write("COMMIT;\n")
        out.write(f"-- Total: {total} rows\n")
    
    print(f"Generated {output_file} ({total} rows, {output_file.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
