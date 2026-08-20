# Financial Field Reference Audit

Date: 2026-06-04

## Scope

This audit covers the TRADINGWEB financial field reference layer for
`/api/v1/financials/reports/`.

The reference layer stores labels and layout metadata only. Canonical financial
values continue to come from:

```text
equity_core.stock_statements
equity_core.fiintrade_field_catalog
equity_ratios.stock_ratios
```

## Implemented State

- Added `tradingweb_ref` SQL schema for translation batches, financial field
  translations, statement layouts, aliases, and an enriched catalog view.
- Added backend registry loader with source order:

```text
1. tradingweb_ref.financial_field_translations
2. backend/clawdata/verified_field_registry.json
3. raw CLAW catalog labels or field_code fallback
```

- Added management commands:

```text
sync_financial_field_registry
audit_financial_field_registry
```

- Added tracked seed/tooling under `tools/financial_fields/`.
- Added optional direct VPS deploy flags, disabled by default.

## Current Coverage

Latest local audit:

```text
sync dry-run: 398 translation records, 4 layout records
missing-field audit: 266 missing fields exported
```

Missing labels are exported to:

```text
tools/financial_fields/missing_financial_field_translations.csv
```

These missing fields are not a runtime failure. They identify the next data
enrichment batch for `fiintrade_field_catalog` coverage.

## Translation Registry Audit

The 398 approved translation records were audited for:

```text
JSON parseability as UTF-8
required language fields: vi, en, zh_cn, zh_tw
lower-case normalized field codes
duplicate keys after lower-case normalization
overlap with missing enrichment queue
parent-company / non-controlling-interest semantic consistency
key financial statement anchors against verified FiinTrade mapping notes
```

Current structural result:

```text
approved seed count: 398
missing language fields: 0
duplicate normalized field codes: 0
missing CSV count: 266
missing CSV overlap with approved seed: 0
UTF-8 replacement character U+FFFD: 0
```

Semantic correction applied during audit:

```text
isa22: vi changed from generic "Lợi nhuận sau thuế" to
       "Lợi nhuận sau thuế của cổ đông công ty mẹ"
net_income: same correction, because it aliases isa22 semantics
```

Reason: verified FiinTrade mapping identifies `isa20` as total net profit after
tax and `isa22` as net profit attributable to shareholders/owners of the parent
company. The English and Chinese labels already carried the parent-company
meaning, so the Vietnamese labels needed to be made equally specific.

The next enrichment batch process is documented in:

```text
tools/financial_fields/ENRICHMENT_BATCH_GUIDE.md
```

## Active Legacy Scan

Active app, docs, deploy, infra, and script paths were scanned for legacy
brand/domain tokens. No active references were found outside excluded
legacy/audit plan paths.

## VPS Deployment Notes

Runtime should use a read-only database role. Bootstrap and refresh of
`tradingweb_ref` should use a separate migrator role with create/write
privileges for that schema.

The deploy flags below stay disabled unless the schema or seed has intentionally
changed:

```text
TRADINGWEB_REF_SCHEMA_ENABLED=False
TRADINGWEB_REF_SYNC_ENABLED=False
```

## VPS Bootstrap Log

Date: 2026-06-04

Host:

```text
nick-claw1
```

Execution path:

```text
ubuntu SSH user -> sudo -u postgres -> openclaw
```

Preflight:

```text
ubuntu SSH access: ok
sudo without password prompt: ok
psql available: /usr/bin/psql
target database: openclaw
claw_readonly CREATE privilege: false
tradingweb_ref existing before bootstrap: no
local sync dry-run: 398 translation records, 4 layout records
```

Dry-run before production:

```text
temporary schema: tradingweb_ref_dryrun
objects created: 4 tables, 1 view
translations imported: 398
layouts imported: 4
sample isa22 label: Lợi nhuận sau thuế của cổ đông công ty mẹ
temporary schema dropped: yes
```

Production bootstrap result:

```text
schema: tradingweb_ref
translation_batches: 1
financial_field_translations: 398
financial_statement_layouts: 4
financial_field_aliases: 0
enriched view rows: 559
enriched view rows with translations: 291
missing vi/en/zh_cn/zh_tw labels: 0
inactive translations: 0
```

Statement distribution:

```text
balance_sheet: 109
cash_flow: 65
income_statement: 117
ratios: 107
```

Runtime permission check:

```text
claw_readonly schema USAGE on tradingweb_ref: true
claw_readonly SELECT on all tradingweb_ref tables/views: true
claw_readonly INSERT on tradingweb_ref objects: false
claw_readonly CREATE on openclaw: false
```

Django runtime smoke through local SSH tunnel:

```text
registry_count: 398
isa22 vi: Lợi nhuận sau thuế của cổ đông công ty mẹ
isa22 en: Net profit attributable to shareholders of the parent company
bsa54 zh_cn: 负债合计
GET /api/v1/financials/reports/?ticker=VNM&type=KQKD&term_type=2&limit=2: 200
isa20 label: Lợi nhuận sau thuế
isa22 label: Lợi nhuận sau thuế của cổ đông công ty mẹ
```

Temporary files:

```text
C:\tmp\tradingweb_ref_bootstrap.sql: removed
/tmp/tradingweb_ref_bootstrap.sql: removed
```
