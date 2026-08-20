# CLAWDATA API

`clawdata` is the clean read layer for TRADINGWEB. It treats the CLAW
PostgreSQL database as canonical and avoids migrating or duplicating large data
tables.

## Current Endpoint

```text
GET /api/v1/stocks/overview/
GET /api/v1/companies/{ticker}/
GET /api/v1/companies/{ticker}/daily-candles/
GET /api/v1/financials/reports/
GET /api/v1/core/exchange-rates/
GET /api/v1/statistics/intraday/
GET /api/v1/macro/heatmap/
```

Source tables:

```text
equity_core.stock_profile
equity_core.icb_industry
equity_ratios.stock_ratios
market_daily.equity_trading_stats
market_daily.valuation_snapshot
market_daily.price_history
```

`/companies/{ticker}/` reads the same canonical profile, latest ratio,
valuation, trading stats, and last price data for one symbol.

`/companies/{ticker}/daily-candles/` reads `market_daily.price_history` and
returns the newest rows first, matching the existing frontend hook.

`/financials/reports/` reads canonical CLAW financial data directly:

```text
equity_core.stock_statements
equity_core.fiintrade_field_catalog
equity_ratios.stock_ratios
```

Financial field labels use this source order:

```text
1. tradingweb_ref.financial_field_translations
2. backend/clawdata/verified_field_registry.json
3. equity_core.fiintrade_field_catalog or raw field_code fallback
```

`tradingweb_ref` is a small TRADINGWEB-owned reference schema. It stores labels,
multilingual variants, field aliases, and layout metadata only. Canonical
financial values remain in CLAW tables.

Report mapping:

```text
KQKD -> stock_statements.stmt_type = income_statement
CDKT -> stock_statements.stmt_type = balance_sheet
LCTT -> stock_statements.stmt_type = cash_flow
CSTC -> stock_ratios wide columns from FIELD_MAPPING_VERIFIED.md
BCTT -> grouped KQKD + CDKT + CSTC by year/period
```

Financial line item response uses CLAW canonical fields, not legacy `norm_*`
fields:

```json
{
  "field_code": "isa22",
  "label": "LNST CĐ công ty mẹ",
  "label_en": "Profit after tax attributable to parent company",
  "label_cn": "归属于母公司股东的净利润",
  "label_tw": "歸屬於母公司股東的淨利潤",
  "unit": "VND",
  "source_table": "stock_statements",
  "section": "universal",
  "display_order": 22,
  "verified_status": "catalog",
  "value": 120000000.0
}
```

Statement reports are verified-file gated: `KQKD`, `CDKT`, and `LCTT` only
return field codes present in
`C:\Users\WE\PyCharmMiscProject\CLAW\fiintrade\FIELD_MAPPING_VERIFIED.md` for
the correct report family. Fields that exist in the DB catalog but are missing
from that file are intentionally omitted instead of being guessed.

Financial reports are also schema-aware by ticker:

```text
banking     -> ICB 835x, universal + bank-specific prefixes
securities  -> ICB 877x, universal + securities-specific prefixes
insurance   -> ICB 853x/857x, universal + insurance-specific prefixes
corporate   -> all other tickers, universal corporate statement prefixes
```

Each report includes `financial_schema` so the frontend can render the correct
report form.

## Currency Contract

CLAW API responses keep monetary values in canonical source units. The backend
must not silently convert market cap, price, EPS, BVPS, dividends, or financial
statement values.

Frontend display conversion uses the active currency framework:

```text
backend/core/models.py::ExchangeRate
backend/core/management/commands/fetch_rates.py
GET /api/v1/core/exchange-rates/
frontend/src/lib/store/currencyStore.ts
frontend/src/lib/hooks/useCurrencyFormatter.ts
```

Supported display currencies:

```text
VND
USD
RMB, displayed as CNY/RMB in UI
TWD
```

Stored exchange-rate code `RMB` maps to external API currency `CNY` in
`fetch_rates.py`. The frontend must store `RMB`, not `CNY`, so conversion works
with existing backend rows and user preferences.

`/api/v1/core/exchange-rates/` response:

```json
[
  {
    "currency": "USD",
    "rate": "0.0000393701",
    "updated_at": "2026-06-03T09:00:00Z"
  },
  {
    "currency": "RMB",
    "rate": "0.0002857143",
    "updated_at": "2026-06-03T09:00:00Z"
  }
]
```

`rate` means `1 VND = rate target currency`.

Supported query params:

```text
limit              1..100, default 100
offset             >= 0, default 0
exchange           HOSE, HNX, UPCOM
exchange__in       comma-separated HOSE,HNX,UPCOM for multi-exchange screener/market filters
sector__code       canonical ICB code
industry__code     canonical ICB code
industry__code__in comma-separated canonical ICB codes for multi-industry screener filters
pe_ratio_min/max
pb_ratio_min/max
market_cap_min/max
roe_min/max
roa_min/max
ordering           ticker, name, market_cap, pe_ratio, pb_ratio, roe, roa, volume, change_1d
```

Daily candle query params:

```text
limit              1..500, default 300
from_date          YYYY-MM-DD
to_date            YYYY-MM-DD
```

Financial report query params:

```text
ticker             required, canonical symbol
type               BCTT, KQKD, CDKT, LCTT, CSTC, CTKH; default BCTT
term_type          1 annual, 2 quarterly; default 2
limit              1..12, default 12
year               optional exact year
period             optional exact period, accepts 1..4 or Q1..Q4
```

Intraday statistics query params:

```text
date               optional YYYY-MM-DD; defaults to latest session_date
limit              1..100, default 100
offset             >= 0, default 0
```

`/statistics/intraday/` reads `public.intraday_feature_daily` and returns only
the fields allowed by `docs/CLAW_INTRADAY_FIELD_AUDIT.md`. It includes
`audit_status: "audit_required"`; the frontend must not publish rankings,
colors, investment labels, or trading conclusions from this endpoint in Phase 1.

Macro heatmap query params:

```text
period             latest_complete or exact period_start date
```

`/macro/heatmap/` reads `core_macro.macro_summary_monthly` and returns compact
groups with `audit_status: "audit_required"`. It must remain a status/preview
contract until macro display units, freshness, provenance, and heatmap
direction rules are audited.

The response shape follows the existing frontend stock table contract:

```json
{
  "count": 1564,
  "next": null,
  "previous": null,
  "results": [
    {
      "ticker": "AAA",
      "name": "An Phat Bioplastics",
      "exchange": "HOSE",
      "sector_name": "Food Producers",
      "sector_code": "3570",
      "market_cap": "2768011391900.0",
      "pe_ratio": "5.6817933",
      "pb_ratio": "0.742",
      "roe": "8.86",
      "roa": "3.12",
      "change_1d": -0.0071,
      "avg_volume_30d": 123456
    }
  ]
}
```

## Anti-Crawl Baseline

- Hard maximum page size: `limit <= 100`.
- Daily candles have a hard maximum page size: `limit <= 500`.
- Financial reports have a hard maximum period count: `limit <= 12`.
- No raw canonical table names or field codes are exposed in the API path.
- Ordering is whitelist-only.
- API response correctness is enforced by explicit query contracts, not
  middleware rewriting.
- Per-IP/session rate limiting may be applied through Nginx or deploy settings.
- Optional middleware may handle narrow transport controls only; it must not
  perform data correction, currency conversion, language conversion, field
  filtering, or query optimization.

This is not absolute scrape prevention. It makes bulk extraction harder, gives
the server useful control points, and preserves normal browser usage.
