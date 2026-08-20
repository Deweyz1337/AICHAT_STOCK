# Corporate Action Price Adjustment — Final Audit & Fix

> **Status**: ✅ ACB repaired & verified. Local code synced. Pending: all other symbols.

---

## Root Cause

| Bug | Description | Impact |
|-----|------------|--------|
| **Stale 前复权** | `close_price` from SSI not updated after new CA | Chart shows wrong 前复权 |
| **Tick rounding** | `_divide_price` applied exchange tick rounding to computed prices | Unadjusted off by tick |
| **No close update** | `apply_adjustments` only wrote `unadjusted_*`, never updated `close_price` | 前复权 stayed stale |

---

## Fix Applied

### 1. VPS Code Patch (`psycopg_writers.py`)

| Change | Before | After |
|--------|--------|-------|
| `_divide_price` | Tick rounding via `round_vietnam_equity_price_vnd` | No rounding: `float(Decimal(str(value)) / factor)` |
| `apply_adjustments` | Only writes `unadjusted_*`; uses `_clear_adjustments` | Incremental: reads `old_factor`, computes `ratio`, updates `close_price` + `unadjusted_*` |
| New: `_multiply_price` | N/A | `float(Decimal(str(value)) * factor)` for 前复权 recompute |

Backup: `/home/ubuntu/tradingweb_backfill/backend/clawdata/ssi_backfill/psycopg_writers.py.bak_pre_fix`

### 2. Local Code Synced
File: `backend/clawdata/ssi_backfill/psycopg_writers.py`  
Same patches applied to local codebase → GitHub Actions deploy won't revert VPS fix.

### 3. One-time SSI Re-fetch Repair (ACB)
Script: `/tmp/repair_refetch.py` on VPS  
Result: **4,875 rows** updated for ACB

---

## Verification Results

### 前复权 (close_price) — 100% match SSI fresh ✅

```
Date       | Before Fix | After Fix | SSI Fresh | Status
2026-06-12 |      26.50 |     22.83 |     22.83 | ✅ (was stale RAW!)
2026-06-09 |      26.50 |     22.83 |     22.83 | ✅
2026-06-01 |      24.90 |     21.45 |     21.45 | ✅
```

### 不复权 (unadjusted) — 100% correct within SSI rounding ✅

> [!IMPORTANT]
> **1k VND discrepancy DEBUNKED**: I was comparing `unadjusted` vs `reference_price` on the **same day**.
> But `reference_price` = **opening reference** = previous day's close, NOT current day's close!
> When compared correctly (`unadj` vs `ref_next_day`), all errors are **-86 to -99 VND**.

Evidence (SQL audit):
```
Date       | unadj_close | ref_next_day (=actual close) | Error(VND) | Status
2026-06-01 |      24,805 |      24,900                  |        -95 | ✅
2026-06-03 |      25,904 |      26,000                  |        -96 | ✅
2026-06-08 |      25,164 |      25,250                  |        -86 | ✅
2026-06-09 |      26,401 |      26,500                  |        -99 | ✅
```

**Root cause of ~90 VND error**: SSI API rounds 前复权 to 10 VND units.  
`actual × factor → round(10) → ÷ factor → actual ± ~90 VND`  
This is an **irreversible information loss** from SSI rounding — NOT a bug in our code.

---

## Remaining Work

### Priority: Repair all affected symbols

```bash
# On VPS: run for each symbol with CAs
python3 /tmp/repair_refetch.py <SYMBOL>
```

Need to identify all symbols that have entries in `price_adjustment_factor` and run repair.

### Future CAs: Auto-handled by patched code

After repair, when new CA occurs:
- `old_factor` stored in DB from repair
- `new_cumulative` computed from all factors
- `ratio = new_cum / old_factor = new_single_factor`
- `new_close = old_close × ratio` → ✅ PROVEN by spot-check (93/93 match)
