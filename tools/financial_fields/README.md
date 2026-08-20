# Financial Field Translation Tooling

This directory contains TRADINGWEB-owned semantic metadata for financial
statement fields.

Runtime values still come from:

- `equity_core.stock_statements`
- `equity_core.fiintrade_field_catalog`
- `equity_ratios.stock_ratios`

The files here only define labels, translations, aliases, and import seeds.

## Files

- `financial_field_registry.seed.json`: current approved runtime labels keyed by lower-case field code.
- `manual_translation_overrides.json`: reviewed overrides for multilingual labels.
- `compile_multilingual_registry.py`: helper for rebuilding flat JSON from bridge-style data.
- `missing_financial_field_translations.csv`: next enrichment batch exported from the live catalog.
- `build_enrichment_candidates.py`: builds a non-mutating review CSV from missing rows and CLAW evidence files.
- `enrichment_candidates.csv`: generated candidate review queue with evidence, confidence, and recommendation columns.
- `ENRICHMENT_BATCH_GUIDE.md`: review and dry-run checklist before any DB sync.

## Policy

Every public label must have Vietnamese, English, Simplified Chinese, and
Traditional Chinese before `verification_status=verified`.

Untranslated fields should be exported with:

```powershell
.\.venv\Scripts\python.exe backend\manage.py audit_financial_field_registry --output tools\financial_fields\missing_financial_field_translations.csv
```

Do not edit `equity_core.fiintrade_field_catalog` directly for TRADINGWEB labels.
Use `tradingweb_ref.financial_field_translations`.

## Dry run gate

Before a production sync, run:

```powershell
.\.venv\Scripts\python.exe backend\manage.py sync_financial_field_registry --dry-run
.\.venv\Scripts\python.exe backend\manage.py audit_financial_field_registry --output tools\financial_fields\missing_financial_field_translations.csv
```

The dry run must validate the seed without writing to the database. The missing
CSV should be reviewed as an enrichment queue, not as direct SQL input.

## Candidate review queue

Build the candidate queue with:

```powershell
.\.venv\Scripts\python.exe tools\financial_fields\build_enrichment_candidates.py
```

The output is intentionally conservative:

- `verified_vi`: Vietnamese label found in verified CLAW mapping.
- `inferred_high`: strong accounting-order inference, still requires review.
- `translation_override_only`: translation exists but Vietnamese source is missing.
- `none`: keep in the missing queue.

Do not promote `inferred_high` rows directly to `verified`; review them first and
use a lower verification status if the source remains inference-only.
