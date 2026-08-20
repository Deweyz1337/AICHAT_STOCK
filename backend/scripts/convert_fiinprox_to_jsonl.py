"""
Convert 7 FiinProX 'DE' xlsx snapshots -> JSONL for market_daily.valuation_snapshot enrich.

Source dir : C:\\Users\\WE\\Downloads\\FIIN_SNAPSHOT  (7 files, sheet 'Sheet1', header row 8, data row 9)
Output     : one JSON object per line; keys = valuation_snapshot columns we populate.

NOTE: after this base run, the seam to the live DB was stitched separately from
FiinProX_DE_..._20260611.xlsx (added trading sessions 2026-05-18/19/20/21 + the DB
hole 2026-05-25), giving a contiguous JSONL 2016-01-04 -> 2026-05-25 (2593 sessions,
249,898 rows) that hands off cleanly to DB (>= 2026-05-22, no PK overlap). The 7 base
files alone end at 2026-05-15 (2588 sessions, 249,398 rows).

Column mapping (header row 8, 0-based index):
  1  Mã                              -> symbol
  3  Ngày                            -> trading_date (ISO YYYY-MM-DD)
  8  Số CP lưu hành bình quân         -> outstanding_shares
  10 Số CP Free Float                -> free_float
  11 P/E cơ bản                      -> pe_ttm
  13 P/B                             -> pb
  14 Vốn hóa thị trường              -> market_cap
  derived book_value_per_share = market_cap / pb / outstanding_shares  (None if any missing/zero)

Not in valuation_snapshot scope (skipped per decision): adjusted/raw close (4,5), foreign buy/sell value (6,7),
diluted shares (9), diluted P/E (12). ps not present in file.

Usage:
  python convert_fiinprox_to_jsonl.py            # dry-run: validate + summary only
  python convert_fiinprox_to_jsonl.py --write     # write data/fiinprox_valuation.jsonl
"""
import argparse, glob, io, json, os, sys
import openpyxl

SRC_DIR = r"C:\Users\WE\Downloads\FIIN_SNAPSHOT"
OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data",
                        "fiinprox_valuation.jsonl")
HEADER_ROW = 8
DATA_START_ROW = 9
SOURCE_TAG = "fiinprox_xlsx_backfill"

# 0-based column indices in the sheet
C_SYMBOL, C_DATE = 1, 3
C_SHARES, C_FREEFLOAT = 8, 10
C_PE, C_PB, C_MCAP = 11, 13, 14


def _num(v):
    """Coerce to float or None."""
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f


def _date_iso(v):
    """Excel cell -> 'YYYY-MM-DD' or None."""
    if v is None:
        return None
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()
    return s.split(" ")[0] if s else None


def convert(write=False):
    files = sorted(glob.glob(os.path.join(SRC_DIR, "*.xlsx")))
    if not files:
        print(f"NO xlsx found in {SRC_DIR}", file=sys.stderr)
        return 1

    seen = {}            # (symbol, date) -> record  (dedupe, keep last)
    stats = {"files": len(files), "rows_read": 0, "rows_kept": 0,
             "dup_collisions": 0, "null_pe": 0, "null_pb": 0, "null_mcap": 0,
             "bad_symbol": 0, "bad_date": 0}
    symbols, dates = set(), set()

    for f in files:
        wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
        ws = wb["Sheet1"]
        # sanity: confirm header row looks right
        header = next(ws.iter_rows(min_row=HEADER_ROW, max_row=HEADER_ROW, values_only=True))
        if not header or str(header[C_SYMBOL]).strip() != "Mã":
            print(f"WARN header mismatch in {os.path.basename(f)}: col{C_SYMBOL}={header[C_SYMBOL]!r}",
                  file=sys.stderr)
        for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=True):
            if row is None or len(row) <= C_MCAP:
                continue
            sym = row[C_SYMBOL]
            if sym is None or str(sym).strip() == "":
                continue  # trailing blank
            stats["rows_read"] += 1
            sym = str(sym).strip()
            tdate = _date_iso(row[C_DATE])
            if not tdate:
                stats["bad_date"] += 1
                continue
            pe, pb, mcap = _num(row[C_PE]), _num(row[C_PB]), _num(row[C_MCAP])
            shares, ff = _num(row[C_SHARES]), _num(row[C_FREEFLOAT])
            bvps = None
            if mcap is not None and pb not in (None, 0) and shares not in (None, 0):
                bvps = mcap / pb / shares
            if pe is None:
                stats["null_pe"] += 1
            if pb is None:
                stats["null_pb"] += 1
            if mcap is None:
                stats["null_mcap"] += 1
            rec = {
                "symbol": sym,
                "trading_date": tdate,
                "pe_ttm": pe,
                "pb": pb,
                "market_cap": mcap,
                "outstanding_shares": shares,
                "free_float": ff,
                "book_value_per_share": bvps,
                "source": SOURCE_TAG,
            }
            key = (sym, tdate)
            if key in seen:
                stats["dup_collisions"] += 1
            seen[key] = rec
            symbols.add(sym)
            dates.add(tdate)
        wb.close()

    stats["rows_kept"] = len(seen)
    stats["distinct_symbols"] = len(symbols)
    stats["distinct_dates"] = len(dates)
    stats["date_min"] = min(dates) if dates else None
    stats["date_max"] = max(dates) if dates else None

    print(json.dumps(stats, ensure_ascii=False, indent=2))

    if write:
        out = os.path.normpath(OUT_PATH)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        # sort by (symbol, date) for deterministic output
        with io.open(out, "w", encoding="utf-8") as fh:
            for key in sorted(seen):
                fh.write(json.dumps(seen[key], ensure_ascii=False) + "\n")
        print(f"WROTE {len(seen)} records -> {out}")
    else:
        print("DRY-RUN (no file written). Re-run with --write to emit JSONL.")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    sys.exit(convert(write=ap.parse_args().write))
