# VNEngine Database Schema (overview)

This document is a high-level overview. For exact fields and constraints, see
`backend/*/models.py`.

## Apps
- `companies`
- `market`
- `financials`
- `core` (no database models)

## companies app (main tables)
- `companies` - master company data (ticker, name, i18n names, ICB links, is_active)
- `icb_level1` .. `icb_level5` - ICB classification hierarchy
- `ownership_type` - ownership category dictionary
- `company_ownership` - ownership ratios by date
- `company_subsidiary` - subsidiaries by date
- `company_shareholder` - major shareholders by date
- `tags`, `articles` - optional content models

Notes:
- `Sector` and `Industry` in code are deprecated aliases to ICB Level 1/5.

## market app
- `daily_candles` - OHLCV history (one row per ticker/date)
- `company_stock_info` - latest snapshot metrics per company

## financials app
- `financial_reports` - report headers (year, period, term_type, business_type)
- `report_norm_definitions` - line-item definitions
- `financial_report_values` - line-item values per report

## Source of truth
- Model definitions: `backend/companies/models.py`, `backend/market/models.py`,
  `backend/financials/models.py`.
- Migrations in each app define the schema evolution.

