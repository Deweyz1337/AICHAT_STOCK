"""
Backfill equity_trading_stats + valuation_snapshot from 11 FiinProX xlsx files.

Sources:
  A) 3 Downloads files  (trading vol/val)    → equity_trading_stats trading cols
  B) 7 FIIN files       (foreign + valuation) → equity_trading_stats foreign cols + valuation_snapshot
  C) 1 Stitch file      (foreign + valuation) → same as B, fills gap 2026-05-15 → 2026-06-10

Output:
  data/fiinprox_trading_stats.jsonl  (~300K records)  → equity_trading_stats
  data/fiinprox_valuation.jsonl      (~251K records)  → valuation_snapshot

Usage:
  python scripts/backfill_all.py              # dry-run: validate + summary
  python scripts/backfill_all.py --write      # write 2 JSONL files
"""

import argparse
import glob
import io
import json
import os
import sys
from datetime import datetime

# Fix Windows cp1252 stdout encoding
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")

# ─── File paths ───────────────────────────────────────────────────────────────

SOURCE_A_FILES = [
    r"C:\Users\WE\Downloads\FiinProX_DE_Du_lieu_giao_dich_Doanh_nghiep_Theo_ngay_20260617.xlsx",
    r"C:\Users\WE\Downloads\FiinProX_DE_Du_lieu_giao_dich_Doanh_nghiep_Theo_ngay_20260617 (1).xlsx",
    r"C:\Users\WE\Downloads\FiinProX_DE_Du_lieu_giao_dich_Doanh_nghiep_Theo_ngay_20260617 (2).xlsx",
]

SOURCE_B_DIR = r"C:\Users\WE\Downloads\FIIN"

STITCH_FILE = r"C:\Users\WE\Downloads\FiinProX_DE_Du_lieu_giao_dich_Doanh_nghiep_Theo_ngay_20260611.xlsx"

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "data")
OUT_ETS = os.path.join(OUT_DIR, "fiinprox_trading_stats.jsonl")
OUT_VAL = os.path.join(OUT_DIR, "fiinprox_valuation.jsonl")

HEADER_ROW = 8
DATA_START_ROW = 9

# ─── Source A column indices (0-based) ────────────────────────────────────────
# Header: STT | Mã | Tên | Ngày | GiáTrịKhớpLệnh | GiáTrịThỏaThuận |
#         KLKhớpLệnh | KLThỏaThuận | TổngKL | TổngGT | SốLệnhMua | KLMua | SốLệnhBán | KLBán
A_SYMBOL, A_DATE = 1, 3
A_MATCH_VALUE, A_DEAL_VALUE = 4, 5
A_MATCH_VOLUME, A_DEAL_VOLUME = 6, 7
A_TOTAL_VOLUME, A_TOTAL_VALUE = 8, 9

# ─── Source B column indices (0-based) ────────────────────────────────────────
# Header: STT | Mã | Tên | Ngày | GiáĐiềuChỉnh | GiáĐóngCửa |
#         NĐTNN_Mua | NĐTNN_Bán | CP_LưuHành | CP_PhaLoãng | FreeFloat |
#         PE_CơBản | PE_PhaLoãng | PB | VốnHóa
B_SYMBOL, B_DATE = 1, 3
B_FOREIGN_BUY, B_FOREIGN_SELL = 6, 7
B_SHARES, B_FREEFLOAT = 8, 10
B_PE, B_PB, B_MCAP = 11, 13, 14


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _num(v):
    """Coerce to float or None."""
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _date_iso(v):
    """Excel cell → 'YYYY-MM-DD' or None."""
    if v is None:
        return None
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()
    return s.split(" ")[0] if s else None


def _safe_div(a, b):
    """a/b → float or None if b is 0 or None."""
    if a is None or b is None or b == 0:
        return None
    return a / b


# ─── Readers ──────────────────────────────────────────────────────────────────

def read_source_a(files: list[str]) -> dict[tuple[str, str], dict]:
    """Read Source A (trading vol/val) → dict keyed by (symbol, date)."""
    import openpyxl

    data = {}
    stats = {"files": 0, "rows_read": 0, "bad_date": 0, "bad_symbol": 0}

    for f in files:
        if not os.path.exists(f):
            print(f"  WARN: Source A file not found: {f}", file=sys.stderr)
            continue
        stats["files"] += 1
        wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
        ws = wb.active

        # Validate header
        header = next(ws.iter_rows(min_row=HEADER_ROW, max_row=HEADER_ROW, values_only=True))
        if not header or "Mã" not in str(header[A_SYMBOL]):
            print(f"  WARN: header mismatch in {os.path.basename(f)}", file=sys.stderr)

        for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=True):
            if row is None or len(row) <= A_TOTAL_VALUE:
                continue
            sym = row[A_SYMBOL]
            if sym is None or str(sym).strip() == "":
                continue
            stats["rows_read"] += 1
            sym = str(sym).strip().upper()
            tdate = _date_iso(row[A_DATE])
            if not tdate:
                stats["bad_date"] += 1
                continue

            match_val = _num(row[A_MATCH_VALUE])
            match_vol = _num(row[A_MATCH_VOLUME])
            deal_val = _num(row[A_DEAL_VALUE])
            deal_vol = _num(row[A_DEAL_VOLUME])
            total_vol = _num(row[A_TOTAL_VOLUME])
            total_val = _num(row[A_TOTAL_VALUE])
            avg_price = _safe_div(match_val, match_vol)

            key = (sym, tdate)
            data[key] = {
                "total_match_value": match_val,
                "total_match_volume": match_vol,
                "total_deal_value": deal_val,
                "total_deal_volume": deal_vol,
                "total_volume": total_vol,
                "total_value": total_val,
                "average_price": avg_price,
            }
        wb.close()

    print(f"  Source A: {stats['files']} files, {stats['rows_read']} rows -> {len(data)} unique (sym,date)")
    return data


def read_source_b(fiin_dir: str, stitch_file: str) -> dict[tuple[str, str], dict]:
    """Read Source B (foreign + valuation) → dict keyed by (symbol, date).

    Each value has both 'foreign' and 'valuation' sub-dicts.
    """
    import openpyxl

    files = sorted(glob.glob(os.path.join(fiin_dir, "*.xlsx")))
    if stitch_file and os.path.exists(stitch_file):
        files.append(stitch_file)

    data = {}
    stats = {"files": 0, "rows_read": 0, "dup_collisions": 0,
             "bad_date": 0, "null_pe": 0, "null_pb": 0, "null_mcap": 0,
             "null_foreign_buy": 0}

    for f in files:
        stats["files"] += 1
        wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
        ws = wb.active

        # Validate header
        header = next(ws.iter_rows(min_row=HEADER_ROW, max_row=HEADER_ROW, values_only=True))
        if not header or "Mã" not in str(header[B_SYMBOL]):
            print(f"  WARN: header mismatch in {os.path.basename(f)}", file=sys.stderr)

        for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=True):
            if row is None or len(row) <= B_MCAP:
                continue
            sym = row[B_SYMBOL]
            if sym is None or str(sym).strip() == "":
                continue
            stats["rows_read"] += 1
            sym = str(sym).strip().upper()
            tdate = _date_iso(row[B_DATE])
            if not tdate:
                stats["bad_date"] += 1
                continue

            foreign_buy = _num(row[B_FOREIGN_BUY])
            foreign_sell = _num(row[B_FOREIGN_SELL])
            pe = _num(row[B_PE])
            pb = _num(row[B_PB])
            mcap = _num(row[B_MCAP])
            shares = _num(row[B_SHARES])
            ff = _num(row[B_FREEFLOAT])
            bvps = _safe_div(_safe_div(mcap, pb), shares)

            if pe is None:
                stats["null_pe"] += 1
            if pb is None:
                stats["null_pb"] += 1
            if mcap is None:
                stats["null_mcap"] += 1
            if foreign_buy is None:
                stats["null_foreign_buy"] += 1

            key = (sym, tdate)
            if key in data:
                stats["dup_collisions"] += 1
            # Keep last (stitch file overwrites FIIN for overlap dates)
            data[key] = {
                "foreign_buy_value": foreign_buy,
                "foreign_sell_value": foreign_sell,
                "pe_ttm": pe,
                "pb": pb,
                "market_cap": mcap,
                "outstanding_shares": shares,
                "free_float": ff,
                "book_value_per_share": bvps,
            }
        wb.close()

    print(f"  Source B: {stats['files']} files, {stats['rows_read']} rows -> {len(data)} unique (sym,date)")
    print(f"    dup_collisions={stats['dup_collisions']}, null_pe={stats['null_pe']}, "
          f"null_pb={stats['null_pb']}, null_mcap={stats['null_mcap']}, "
          f"null_foreign_buy={stats['null_foreign_buy']}")
    return data


# ─── Merge + emit ─────────────────────────────────────────────────────────────

def build_ets_records(source_a: dict, source_b: dict) -> list[dict]:
    """Merge Source A + B foreign → equity_trading_stats records."""
    all_keys = set(source_a.keys()) | set(source_b.keys())
    records = []
    for key in sorted(all_keys):
        sym, tdate = key
        a = source_a.get(key, {})
        b = source_b.get(key, {})

        # Must have at least trading data (Source A) to create a row
        if not a:
            continue  # Foreign-only rows without trading data — skip for ETS

        rec = {
            "symbol": sym,
            "trading_date": tdate,
            "total_match_value": a.get("total_match_value"),
            "total_match_volume": a.get("total_match_volume"),
            "total_deal_value": a.get("total_deal_value"),
            "total_deal_volume": a.get("total_deal_volume"),
            "total_volume": a.get("total_volume"),
            "total_value": a.get("total_value"),
            "average_price": a.get("average_price"),
            "foreign_buy_value": b.get("foreign_buy_value"),
            "foreign_sell_value": b.get("foreign_sell_value"),
            "source": "fiinprox_trading_backfill",
            "data_status": "final",
        }
        records.append(rec)
    return records


def build_val_records(source_b: dict) -> list[dict]:
    """Source B valuation → valuation_snapshot records."""
    records = []
    for key in sorted(source_b.keys()):
        sym, tdate = key
        b = source_b[key]
        rec = {
            "symbol": sym,
            "trading_date": tdate,
            "pe_ttm": b["pe_ttm"],
            "pb": b["pb"],
            "market_cap": b["market_cap"],
            "outstanding_shares": b["outstanding_shares"],
            "free_float": b["free_float"],
            "book_value_per_share": b["book_value_per_share"],
            "source": "fiinprox_xlsx_backfill",
            "data_status": "success",
        }
        records.append(rec)
    return records


def write_jsonl(records: list[dict], path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"  WROTE {len(records)} records -> {path}")


def print_stats(label: str, records: list[dict]) -> None:
    if not records:
        print(f"  {label}: 0 records")
        return
    dates = [r["trading_date"] for r in records]
    symbols = {r["symbol"] for r in records}
    # Count non-null for each data column
    data_cols = [k for k in records[0] if k not in ("symbol", "trading_date", "source", "data_status")]
    nulls = {col: sum(1 for r in records if r.get(col) is None) for col in data_cols}
    print(f"  {label}: {len(records)} records, {len(symbols)} symbols, "
          f"{min(dates)} -> {max(dates)}")
    print(f"    Null rates: " + ", ".join(f"{col}={nulls[col]}" for col in data_cols if nulls[col] > 0))

    # Spot-check ACB
    acb = [r for r in records if r["symbol"] == "ACB" and r["trading_date"] == "2019-12-31"]
    if acb:
        print(f"    Spot-check ACB 2019-12-31: {json.dumps(acb[0], ensure_ascii=False)}")


# ─── Main ─────────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true", help="Write JSONL files (default: dry-run)")
    args = ap.parse_args()

    print("=" * 70)
    print("Backfill: equity_trading_stats + valuation_snapshot")
    print("=" * 70)

    # 1) Read sources
    print("\n[1/4] Reading Source A (3 Downloads files - trading vol/val)...")
    source_a = read_source_a(SOURCE_A_FILES)

    print("\n[2/4] Reading Source B (7 FIIN + 1 stitch - foreign + valuation)...")
    source_b = read_source_b(SOURCE_B_DIR, STITCH_FILE)

    # 2) Build records
    print("\n[3/4] Building records...")
    ets_records = build_ets_records(source_a, source_b)
    val_records = build_val_records(source_b)

    # 3) Stats
    print("\n[4/4] Summary:")
    print_stats("equity_trading_stats", ets_records)
    print_stats("valuation_snapshot", val_records)

    # Overlap analysis
    a_keys = set(source_a.keys())
    b_keys = set(source_b.keys())
    overlap = a_keys & b_keys
    a_only = a_keys - b_keys
    b_only = b_keys - a_keys
    print(f"\n  Overlap A&B: {len(overlap)} (full 9 cols)")
    print(f"  A only (trading, no foreign): {len(a_only)}")
    if a_only:
        a_only_dates = sorted({d for _, d in a_only})
        print(f"    Date range: {a_only_dates[0]} -> {a_only_dates[-1]}")
    print(f"  B only (foreign+val, no trading): {len(b_only)}")
    if b_only:
        b_only_dates = sorted({d for _, d in b_only})
        print(f"    Date range: {b_only_dates[0]} -> {b_only_dates[-1]}")

    # 4) Write or dry-run
    if args.write:
        print("\n  Writing JSONL files...")
        write_jsonl(ets_records, OUT_ETS)
        write_jsonl(val_records, OUT_VAL)
    else:
        print(f"\n  DRY-RUN. Re-run with --write to emit JSONL to:")
        print(f"    {OUT_ETS}")
        print(f"    {OUT_VAL}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
