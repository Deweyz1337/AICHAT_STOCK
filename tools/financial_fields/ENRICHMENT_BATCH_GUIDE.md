# Financial Field Enrichment Batch Guide

Date: 2026-06-04

## Purpose

`missing_financial_field_translations.csv` is the next enrichment queue for
financial field labels that exist in CLAW statement data but are not yet covered
by TRADINGWEB's approved multilingual registry.

Do not write these rows directly into `equity_core.fiintrade_field_catalog`.
TRADINGWEB-owned labels belong in `tradingweb_ref.financial_field_translations`
and are loaded from `tools/financial_fields/financial_field_registry.seed.json`.

## Source Priority

Use this priority when assigning semantics:

```text
1. Verified FiinTrade mapping notes and UI-verified field-code evidence
2. Existing CLAW catalog label and unit_note
3. Statement prefix and sector scope
4. Accounting meaning from the row's parent/neighbor line items
5. Conservative provisional label with verification_status below verified
```

Do not infer a public label from field code shape alone when the neighboring
statement structure conflicts with the guess.

## Required Columns For Approved Labels

Every approved seed entry must contain:

```text
field_code
vi
en
zh_cn
zh_tw
verification_status
```

Current seed JSON stores the labels keyed by normalized lower-case
`field_code`. The sync command infers `stmt_type`; SQL uniqueness is enforced
on `(stmt_type, normalized_field_code)`.

## Semantic Review Rules

- Keep `isa20` distinct from `isa22`:
  - `isa20`: total net profit after tax.
  - `isa22`: net profit attributable to shareholders/owners of the parent
    company.
- Keep non-controlling interests distinct:
  - Vietnamese may use `lợi ích cổ đông không kiểm soát` or the source-specific
    `lợi ích cổ đông thiểu số`.
  - English should use `Non-controlling interests` unless the source label is
    explicitly minority interest.
- Keep balance-sheet totals point-in-time:
  - `bsa53`: total assets.
  - `bsa54`: total liabilities.
  - `bsa78`: shareholders' equity.
- Keep cash-flow ending cash point-in-time:
  - `cfa38`: cash and cash equivalents at end of period.
- Preserve sector-specific meaning:
  - `bsb*`, `isb*`, `cfb*`: banking.
  - `bss*`, `iss*`: securities.
  - `bsi*`, `isi*`, `cfi*`: insurance.
  - `bsa*`, `isa*`, `cfa*`: universal/non-bank baseline unless verified
    otherwise.
- Do not translate abbreviations blindly. Expand them only when the accounting
  meaning is verified.

## Chinese Label Rules

- `zh_cn` uses Simplified Chinese terminology.
- `zh_tw` uses Traditional Chinese terminology.
- Proper accounting terms should be localized, not mechanically converted only
  by script form.
- Keep standard abbreviations such as `P/E`, `ROE`, `CASA`, `NIM`, and `EPS`
  where finance users expect them.

## UTF-8 Integrity

Before approving a batch, confirm:

```text
replacement character U+FFFD: zero
mojibake marker patterns: zero material occurrences
all JSON/CSV files read as UTF-8
```

Windows terminal output may render Vietnamese or Chinese incorrectly. Trust the
UTF-8 file read, not mojibake shown by a non-UTF-8 console.

## Dry Run Procedure

Run these commands before any production write:

```powershell
.\.venv\Scripts\python.exe backend\manage.py sync_financial_field_registry --dry-run
.\.venv\Scripts\python.exe backend\manage.py audit_financial_field_registry --output tools\financial_fields\missing_financial_field_translations.csv
```

Expected current baseline after the `isa22`/`net_income` semantic correction:

```text
sync dry-run: 398 translation records and 4 layout records
missing-field audit: 266 rows exported
missing overlap with approved seed: 0
```

The production sync should not run if:

- Any approved seed entry is missing one of `vi`, `en`, `zh_cn`, or `zh_tw`.
- A parent-company label mismatch exists between Vietnamese and English/Chinese.
- Missing CSV rows overlap with already-approved seed keys.
- JSON fails to parse as UTF-8.
- Dry run fails.

## Promotion Workflow

1. Review rows in `missing_financial_field_translations.csv` by highest
   `row_count` first.
2. Add reviewed labels to `financial_field_registry.seed.json`.
3. Mirror the same approved labels to
   `backend/clawdata/verified_field_registry.json` so file fallback remains
   consistent.
4. Re-run the dry-run gate.
5. Commit the seed/fallback/docs changes.
6. Only then run the production sync with the VPS migrator role.
