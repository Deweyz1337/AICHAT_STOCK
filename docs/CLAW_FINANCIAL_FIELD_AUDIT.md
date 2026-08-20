# CLAW Financial Field Audit

Audit date: 2026-06-03  
Database: `openclaw` via local tunnel `127.0.0.1:15432`  
Source mapping: `C:\Users\WE\PyCharmMiscProject\CLAW\fiintrade\FIELD_MAPPING_VERIFIED.md`

## Decision

TRADINGWEB financial reports must use CLAW canonical fields directly. Do not use
legacy `report_norm_id`, `norm_*`, `ReportNormDefinition`, or derived financial
report models for this path.

After the 2026-06-03 manual pass against
`FIELD_MAPPING_VERIFIED.md`, statement APIs are configured to **fail closed**:
`KQKD`, `CDKT`, and `LCTT` only return fields that exist in that verified file
for the correct report family. Catalog fields not present in the verified file
are omitted from the public API until they are manually verified and added.

Canonical row contract:

```json
{
  "field_code": "isa22",
  "label": "LNST CĐ công ty mẹ",
  "unit": "VND",
  "source_table": "stock_statements",
  "section": "universal",
  "display_order": 22,
  "verified_status": "catalog",
  "value": 120000000.0
}
```

## Canonical Tables

| Area | Table | Shape | Use |
|---|---|---|---|
| Statements | `equity_core.stock_statements` | EAV | `CDKT`, `KQKD`, `LCTT` line items |
| Statement field metadata | `equity_core.fiintrade_field_catalog` | Field catalog | label, prefix, key-field hints, latest coverage |
| Ratios | `equity_ratios.stock_ratios` | Wide | `CSTC` financial ratios and selected embedded summary values |

## Statement Coverage

Measured earlier against the same DB:

| Statement | Frequency | Rows | Symbols | Distinct fields | Year range |
|---|---:|---:|---:|---:|---|
| `balance_sheet` | annual | 3,961,649 | 1,535 | 233 | 2001-2025 |
| `balance_sheet` | quarter | 10,275,082 | 1,389 | 232 | 2001-2026 |
| `cash_flow` | annual | 1,904,577 | 1,539 | 148 | 2002-2025 |
| `cash_flow` | quarter | 4,561,113 | 1,314 | 147 | 2000-2026 |
| `income_statement` | annual | 1,938,595 | 1,536 | 178 | 2002-2025 |
| `income_statement` | quarter | 5,188,032 | 1,342 | 177 | 2002-2026 |

Full aggregation over `stock_statements` can exceed a 60s statement timeout
because the table has roughly 27.8M rows. Production queries must constrain by
`symbol`, `frequency`, `stmt_type`, and selected periods before fetching field
rows.

## Catalog Coverage

`fiintrade_field_catalog` contains field-level metadata. Label coverage is
limited; missing labels must fall back to `field_code` until a verified label
registry is added.

| Statement | Catalog fields | Labeled fields | Key fields | Catalog year range | Latest catalog period |
|---|---:|---:|---:|---|---|
| `balance_sheet` | 233 | 12 | 12 | 2001-2026 | 2026 Q1 |
| `cash_flow` | 148 | 9 | 9 | 2000-2026 | 2026 Q1 |
| `income_statement` | 178 | 13 | 13 | 2002-2026 | 2026 Q1 |

Prefix coverage from catalog:

| Statement | Prefix | Fields | Labeled |
|---|---|---:|---:|
| `balance_sheet` | `bsa` | 120 | 7 |
| `balance_sheet` | `bsb` | 25 | 3 |
| `balance_sheet` | `bsi` | 37 | 0 |
| `balance_sheet` | `bss` | 47 | 2 |
| `balance_sheet` | `oth` | 3 | 0 |
| `balance_sheet` | `qua` | 1 | 0 |
| `cash_flow` | `cfa` | 42 | 5 |
| `cash_flow` | `cfb` | 35 | 4 |
| `cash_flow` | `cfi` | 10 | 0 |
| `cash_flow` | `cfs` | 59 | 0 |
| `cash_flow` | `ope` | 1 | 0 |
| `cash_flow` | `qua` | 1 | 0 |
| `income_statement` | `cfa` | 1 | 0 |
| `income_statement` | `ebi` | 2 | 0 |
| `income_statement` | `isa` | 25 | 7 |
| `income_statement` | `isb` | 17 | 4 |
| `income_statement` | `isi` | 69 | 1 |
| `income_statement` | `iss` | 62 | 1 |
| `income_statement` | `qua` | 1 | 0 |
| `income_statement` | `rtq` | 1 | 0 |

## Verified-File Gate

Manual pass source:

```text
C:\Users\WE\PyCharmMiscProject\CLAW\fiintrade\FIELD_MAPPING_VERIFIED.md
```

Extraction rule:

- Statement field codes are accepted only if the exact normalized code appears
  in backticks in `FIELD_MAPPING_VERIFIED.md`.
- Codes must also belong to the correct report family:
  - `CDKT`: `bsa`, `bsb`, `bsi`, `bss`
  - `KQKD`: `isa`, `isb`, `isi`, `iss`, `ebi`, `rtq`
  - `LCTT`: `cfa`, `cfb`, `cfi`, `cfs`, `ope`
- A code appearing in another report family does not qualify. Example: `cfa2`
  exists in the file, but it does not qualify for `KQKD`.

Verified-file gate result:

| Report | Catalog fields in family | Present in verified file | Excluded because missing from verified file |
|---|---:|---:|---:|
| `CDKT` | 229 | 106 | 123 |
| `KQKD` | 176 | 118 | 58 |
| `LCTT` | 147 | 65 | 82 |
| `CSTC` | 58 | 58 | 0 |

`CSTC` is fully covered because all 58 `stock_ratios` columns match the
authoritative section 6 column mapping in `FIELD_MAPPING_VERIFIED.md`.

Excluded `CDKT` fields:

```text
bsa159, bsa160, bsa161, bsa162, bsa163, bsa164, bsa166, bsa167, bsa168,
bsa169, bsa170, bsa171, bsa172, bsa173, bsa174, bsa175, bsa176, bsa177,
bsa188, bsa19, bsa20, bsa21, bsa211, bsa22, bsa25, bsa26, bsa28, bsa33,
bsa34, bsa35, bsa39, bsa41, bsa42, bsa44, bsa48, bsa62, bsa63, bsa65,
bsa68, bsa69, bsa71, bsa73, bsa74, bsa75, bsa77, bsa83, bsa84, bsa87,
bsa91, bsa92, bsa93, bsa94, bsa95, bsb114, bsb119, bsb120, bsi139,
bsi140, bsi141, bsi142, bsi143, bsi144, bsi145, bsi146, bsi147, bsi148,
bsi149, bsi150, bsi151, bsi152, bsi153, bsi154, bsi155, bsi156, bsi190,
bsi191, bsi192, bsi193, bsi194, bsi195, bsi196, bsi197, bsi198, bsi199,
bsi200, bsi201, bsi202, bsi203, bsi204, bsi205, bsi206, bsi207, bsi208,
bss133, bss134, bss136, bss137, bss138, bss223, bss225, bss228, bss229,
bss230, bss232, bss233, bss234, bss235, bss237, bss239, bss240, bss241,
bss242, bss243, bss244, bss245, bss246, bss247, bss248, bss249, bss250,
bss251, bss256, bss257
```

Excluded `KQKD` fields:

```text
isi101, isi104, isi110, isi112, isi113, isi175, isi178, isi179, isi180,
isi56, isi57, isi58, isi60, isi61, isi62, isi63, isi68, isi69, isi70,
isi72, isi73, isi74, isi78, isi79, isi80, isi81, isi82, isi83, isi84,
isi85, isi88, isi89, isi90, isi95, isi96, isi98, iss128, iss129, iss130,
iss131, iss136, iss144, iss149, iss150, iss152, iss156, iss158, iss159,
iss160, iss161, iss162, iss163, iss166, iss167, iss43, iss45, iss48, iss49
```

Excluded `LCTT` fields:

```text
cfa103, cfa104, cfa28, cfa33, cfa5, cfb53, cfb65, cfb66, cfb68, cfb69,
cfb70, cfb73, cfb74, cfi89, cfi90, cfi91, cfi92, cfi93, cfi94, cfi95,
cfi96, cfi97, cfi98, cfs113, cfs114, cfs115, cfs116, cfs117, cfs118,
cfs120, cfs165, cfs166, cfs167, cfs168, cfs169, cfs170, cfs171, cfs172,
cfs173, cfs174, cfs175, cfs176, cfs177, cfs178, cfs179, cfs180, cfs181,
cfs182, cfs183, cfs184, cfs185, cfs186, cfs187, cfs188, cfs189, cfs190,
cfs191, cfs192, cfs193, cfs194, cfs195, cfs196, cfs197, cfs198, cfs199,
cfs200, cfs201, cfs202, cfs203, cfs204, cfs205, cfs206, cfs207, cfs208,
cfs209, cfs210, cfs211, cfs212, cfs213, cfs214, cfs215, cfs223
```

API behavior after the gate:

- Every returned statement field has `verified_status = "verified"`.
- Unverified statement fields are not shown with guessed labels.
- Verified labels are loaded from
  `backend/clawdata/verified_field_registry.json`, generated from
  `FIELD_MAPPING_VERIFIED.md`. This registry overrides the sparse
  `fiintrade_field_catalog` labels.
- If a missing field should be shown, it must first be added to
  `FIELD_MAPPING_VERIFIED.md` with UI-verified meaning and unit, then added to
  the backend verified allowlist.

## Prefix Semantics

| Prefix | Section |
|---|---|
| `bsa`, `isa`, `cfa` | Universal |
| `bsb`, `isb`, `cfb` | Banking |
| `bsi`, `isi`, `cfi` | Insurance |
| `bss`, `iss`, `cfs` | Securities |
| Other prefixes | Other or synthetic source fields |

## Four Financial Statement Schemas

CLAW financial reports are not one universal layout. The public API detects the
schema from `equity_core.stock_profile.icb_code` and `icb_code_l3`, then returns
only fields applicable to that schema.

| Schema | ICB rule | Statement prefixes |
|---|---|---|
| `banking` | `835x` / `8350` | universal + `bsb`, `isb`, `cfb` |
| `securities` | `877x` / `8770` | universal + `bss`, `iss`, `cfs` |
| `insurance` | `853x`, `857x` / `8530`, `8570` | universal + `bsi`, `isi`, `cfi` |
| `corporate` | all other tickers | universal `bsa`, `isa`, `cfa` plus accepted synthetic fields |

Frontend receives `financial_schema` in every report and renders the schema
badge next to the table title. This prevents a bank report, securities report,
insurance report, and general corporate report from being treated as the same
form.

## Ratio Coverage

`equity_ratios.stock_ratios` periods:

| Frequency | Rows | Symbols | Year range | Distinct periods | Latest periods |
|---|---:|---:|---|---:|---|
| annual | 24,396 | 1,537 | 2010-2025 | 16 | 2025, 2024, 2023, 2022, 2021 |
| quarter | 84,097 | 1,342 | 2010-2026 | 65 | 2026 Q1, 2025 Q4, 2025 Q3, 2025 Q2, 2025 Q1 |

`stock_ratios` has 58 data columns. The current API exposes all non-null
columns, preserving the verified order from `FIELD_MAPPING_VERIFIED.md`.

| Group | Columns |
|---|---|
| Universal | `revenue`, `net_income`, `roe`, `roa`, `profit_growth`, `pe`, `pb`, `bvps`, `eps`, `market_cap`, `shares_out` |
| Banking | `nim`, `cost_to_income`, `non_interest_ratio`, `casa`, `credit_growth`, `deposit_growth`, `nii_growth`, `npl_ratio`, `coverage_ratio`, `loan_deposit`, `provision_loan_ratio`, `provision_expense_ratio`, `car`, `yield_earn_asset`, `cost_of_fund`, `net_fee_margin`, `total_loans`, `total_deposits` |
| Non-bank liquidity/leverage | `current_ratio`, `cash_ratio`, `quick_ratio`, `debt_equity`, `borrowing_equity`, `financial_leverage`, `interest_coverage` |
| Non-bank profitability/growth | `gross_margin`, `ebit_margin`, `net_margin`, `roic`, `ebit`, `revenue_growth` |
| Non-bank efficiency/valuation | `asset_turnover`, `fa_turnover`, `receivables_days`, `inventory_days`, `payables_days`, `ps`, `ev_ebitda`, `peg`, `cash_cycle` |
| Reserved | `ryq54_reserved`, `ryq55_reserved` |
| Embedded summaries | `total_assets`, `total_liab`, `equity`, `cf_lending_out`, `cf_lending_in` |

Latest quarter `2026 Q1` non-null profile:

| Field group | Observed coverage |
|---|---|
| Universal money/value fields | roughly 1,075-1,121 populated rows |
| Universal market fields | roughly 1,075-1,115 populated rows |
| Banking-only ratio fields | 28-29 populated rows |
| Non-bank ratio fields | roughly 694-1,088 populated rows depending on metric |
| Reserved fields | 29 populated rows, keep but treat as low-confidence/reserved |

## Unit Rules

| Source | Field type | Stored unit | API display unit |
|---|---|---|---|
| `stock_statements` | statement line items | CLAW README documents tỷ VND; observed API currently passes raw numeric value as stored | `VND` for fields with `raw_vnd` catalog note, otherwise `null` until label registry improves |
| `stock_ratios` | money columns | raw VND | `VND` |
| `stock_ratios` | decimal ratios | decimal, e.g. `0.1957` | API converts to percent value `19.57`, `unit="%"` |
| `stock_ratios` | valuation ratios | ratio | `x` |
| `stock_ratios` | day metrics | days | `days` |
| `stock_ratios` | share count | shares | `shares` |

Known caveat: `claw_db/README.md` says `stock_statements` values are tỷ VND,
while `FIELD_MAPPING_VERIFIED.md` notes several statement/embedded values as raw
VND. The current API does not rescale `stock_statements`; frontend unit scaling
handles monetary display. A follow-up audit should verify statement value scale
against FiinTrade UI for the four anchor tickers `BID`, `SSI`, `BVH`, and `FPT`.

## API Mapping

| Request `type` | Canonical source |
|---|---|
| `KQKD` | `stock_statements.stmt_type = 'income_statement'` |
| `CDKT` | `stock_statements.stmt_type = 'balance_sheet'` |
| `LCTT` | `stock_statements.stmt_type = 'cash_flow'` |
| `CSTC` | `stock_ratios` wide columns |
| `BCTT` | grouped `KQKD` + `CDKT` + `CSTC` by `year` and `period` |
| `CTKH` | no CLAW canonical source yet, returns empty list |

## Performance Rules

1. Never expose unbounded financial dumps; `limit <= 12`.
2. Fetch periods first, then fetch statement rows only for those periods.
3. Always filter statement reads by `symbol`, `frequency`, and `stmt_type`.
4. Use whitelisted report types only.
5. Keep canonical DB read-only from TRADINGWEB; no Django migrations should touch
   CLAW tables.
