"""
Convert JSONL -> CSV for COPY, then generate SQL load script for VPS.

Usage:
  python scripts/prepare_vps_load.py
  
Output:
  backend/data/fiinprox_trading_stats.csv
  backend/data/fiinprox_valuation.csv
  backend/data/load_vps.sql
"""
import csv, io, json, os, sys

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "data")

# --- ETS columns ---
ETS_COLS = [
    "symbol", "trading_date",
    "total_match_value", "total_match_volume",
    "total_deal_value", "total_deal_volume",
    "total_volume", "total_value", "average_price",
    "foreign_buy_value", "foreign_sell_value",
    "source", "data_status",
]

# --- Valuation columns ---
VAL_COLS = [
    "symbol", "trading_date",
    "pe_ttm", "pb", "market_cap",
    "outstanding_shares", "free_float", "book_value_per_share",
    "source", "data_status",
]


def jsonl_to_csv(jsonl_path: str, csv_path: str, cols: list[str]) -> int:
    """Convert JSONL -> CSV with header. Returns row count."""
    count = 0
    with io.open(jsonl_path, "r", encoding="utf-8") as fin, \
         io.open(csv_path, "w", encoding="utf-8", newline="") as fout:
        writer = csv.writer(fout)
        writer.writerow(cols)
        for line in fin:
            rec = json.loads(line)
            row = []
            for c in cols:
                v = rec.get(c)
                row.append("" if v is None else str(v))
            writer.writerow(row)
            count += 1
    return count


def generate_sql() -> str:
    ets_cols_str = ", ".join(ETS_COLS)
    val_cols_str = ", ".join(VAL_COLS)
    
    return f"""-- Load backfill data into openclaw DB
-- Run on VPS: psql -U openclaw -d openclaw -f /tmp/load_vps.sql

BEGIN;

-- ==================== equity_trading_stats ====================
CREATE TEMP TABLE _stg_ets (
    symbol VARCHAR NOT NULL,
    trading_date DATE NOT NULL,
    total_match_value DOUBLE PRECISION,
    total_match_volume DOUBLE PRECISION,
    total_deal_value DOUBLE PRECISION,
    total_deal_volume DOUBLE PRECISION,
    total_volume DOUBLE PRECISION,
    total_value DOUBLE PRECISION,
    average_price DOUBLE PRECISION,
    foreign_buy_value DOUBLE PRECISION,
    foreign_sell_value DOUBLE PRECISION,
    source VARCHAR NOT NULL DEFAULT 'fiinprox_trading_backfill',
    data_status VARCHAR NOT NULL DEFAULT 'final'
);

\\copy _stg_ets ({ets_cols_str}) FROM '/tmp/fiinprox_trading_stats.csv' WITH (FORMAT csv, HEADER true, NULL '');

SELECT 'ETS staging loaded' AS step, COUNT(*) AS rows FROM _stg_ets;

INSERT INTO market_daily.equity_trading_stats (
    {ets_cols_str}, observed_at
)
SELECT {ets_cols_str}, NOW()
FROM _stg_ets
ON CONFLICT (symbol, trading_date) DO NOTHING;

SELECT 'ETS inserted' AS step, COUNT(*) AS rows 
FROM market_daily.equity_trading_stats 
WHERE source = 'fiinprox_trading_backfill';

DROP TABLE _stg_ets;

-- ==================== valuation_snapshot ====================
CREATE TEMP TABLE _stg_val (
    symbol VARCHAR NOT NULL,
    trading_date DATE NOT NULL,
    pe_ttm DOUBLE PRECISION,
    pb DOUBLE PRECISION,
    market_cap DOUBLE PRECISION,
    outstanding_shares DOUBLE PRECISION,
    free_float DOUBLE PRECISION,
    book_value_per_share DOUBLE PRECISION,
    source VARCHAR NOT NULL DEFAULT 'fiinprox_xlsx_backfill',
    data_status VARCHAR NOT NULL DEFAULT 'success'
);

\\copy _stg_val ({val_cols_str}) FROM '/tmp/fiinprox_valuation.csv' WITH (FORMAT csv, HEADER true, NULL '');

SELECT 'VAL staging loaded' AS step, COUNT(*) AS rows FROM _stg_val;

INSERT INTO market_daily.valuation_snapshot (
    {val_cols_str}, observed_at
)
SELECT {val_cols_str}, NOW()
FROM _stg_val
ON CONFLICT (symbol, trading_date) DO NOTHING;

SELECT 'VAL inserted' AS step, COUNT(*) AS rows 
FROM market_daily.valuation_snapshot 
WHERE source = 'fiinprox_xlsx_backfill';

DROP TABLE _stg_val;

-- ==================== Verification ====================
SELECT 'ETS total' AS check, COUNT(*) AS rows, MIN(trading_date) AS min_date, MAX(trading_date) AS max_date
FROM market_daily.equity_trading_stats;

SELECT 'VAL total' AS check, COUNT(*) AS rows, MIN(trading_date) AS min_date, MAX(trading_date) AS max_date
FROM market_daily.valuation_snapshot;

COMMIT;

SELECT 'BACKFILL COMPLETE' AS status;
"""


def main():
    print("Converting JSONL -> CSV...")
    
    ets_jsonl = os.path.join(DATA_DIR, "fiinprox_trading_stats.jsonl")
    ets_csv = os.path.join(DATA_DIR, "fiinprox_trading_stats.csv")
    n1 = jsonl_to_csv(ets_jsonl, ets_csv, ETS_COLS)
    print(f"  ETS: {n1} rows -> {ets_csv} ({os.path.getsize(ets_csv)//1024//1024}MB)")

    val_jsonl = os.path.join(DATA_DIR, "fiinprox_valuation.jsonl")
    val_csv = os.path.join(DATA_DIR, "fiinprox_valuation.csv")
    n2 = jsonl_to_csv(val_jsonl, val_csv, VAL_COLS)
    print(f"  VAL: {n2} rows -> {val_csv} ({os.path.getsize(val_csv)//1024//1024}MB)")

    sql_path = os.path.join(DATA_DIR, "load_vps.sql")
    with io.open(sql_path, "w", encoding="utf-8") as f:
        f.write(generate_sql())
    print(f"  SQL: {sql_path}")

    print(f"\nNext steps:")
    print(f"  1) scp backend/data/fiinprox_trading_stats.csv nick-claw1:/tmp/")
    print(f"  2) scp backend/data/fiinprox_valuation.csv nick-claw1:/tmp/")
    print(f"  3) scp backend/data/load_vps.sql nick-claw1:/tmp/")
    print(f"  4) ssh nick-claw1 'sudo -u postgres psql -d openclaw -f /tmp/load_vps.sql'")


if __name__ == "__main__":
    main()
