# CLAW Macro Field Audit

## Phase 1 Decision

Macro remains a placeholder page until field semantics, display units, freshness, provenance, and heatmap direction rules are audited. The backend may expose a compact internal heatmap contract, but frontend display must not imply good/bad market impact or severity scoring in Phase 1.

## Production-Use Tables

### `core_macro.macro_summary_monthly`

Curated monthly summary table. Columns observed:

```text
period_start
yoy_real_gdp_total
yoy_rt_total
yoy_exp_total
yoy_imp_total
yoy_iip_all
pmi
cpi_all
cpi_mom
cpi_yoy
cpi_core_yoy
yoy_int_visitors
yoy_fdi_disbursement
public_invest_cap_yoy
social_investment_yoy
term_on
term_1y
credit_outstanding
m2
updated_at
```

Use this table first for the initial macro heatmap contract.

### `core_macro.macro_summary_provenance`

Provenance for summary values:

```text
period_start
metric_code
selected_value
source_system
source_file_id
source_location
transform
confidence
note
```

### `core_macro.macro_series_catalog`

Metric metadata:

```text
metric_code
display_name
concept_group
source_preference
frequency_native
unit_standard
definition
transform_policy
```

### `core_macro.macro_observation_fact`

Raw/normalized fact table:

```text
country_code
metric_code
period_start
period_end
frequency
value
unit_standard
source_id
source_file_id
source_location
release_date
vintage_date
revision_status
confidence
ingested_at
```

Use only after explicit mapping into the curated summary contract.

## Tables Not Public Phase 1 Sources

```text
core_macro.fiinprox_raw
core_macro.macro_source_files
core_macro.audit_hotfix_gso_source_location_5y_20260521
core_macro.audit_hotfix_nsnn_ratio_20260521
core_macro.audit_hotfix_retail_yoy_20260521
core_macro.audit_hotfix_social_inv_ytd_20260521
core_macro.audit_hotfix_summary_provenance_location_5y_20260521
core_macro.audit_hotfix_tourism_jan_20260521
```

## Initial Endpoint Contract

```text
GET /api/v1/macro/heatmap/?period=latest_complete
```

Response shape:

```json
{
  "period": "2026-04",
  "audit_status": "unaudited",
  "groups": [
    {
      "name": "Inflation",
      "items": [
        {
          "code": "cpi_yoy",
          "label": "CPI YoY",
          "value": 0.0546,
          "unit": "%",
          "period": "2026-04",
          "source": "macro_summary_monthly"
        }
      ]
    }
  ]
}
```

Default period should select the latest sufficiently populated period, not simply `max(period_start)`. Local audit found `2026-05-01` sparsely populated and `2026-04-01` more complete.

## Fields Held Back Until Audited

Keep these placeholder/status-panel only:

```text
heatmap colors
thresholds
good/bad direction
severity scoring
multilingual labels beyond mechanical display names
user-facing provenance confidence
transform semantics for YoY/MoM/YTD/level/rate values
percent display semantics such as 5.46% vs 0.0546
stale or incomplete fields
any macro_observation_fact field not mapped into summary contract
```

Known freshness concerns:

```text
term_1y latest observation may be old
m2 latest observed around 2026-01
social_investment_yoy latest observed around 2026-03
yoy_real_gdp_total is quarterly/month-aligned
```

## Index Notes

Existing indexes are adequate for Phase 1:

```text
macro_summary_monthly primary key:
(period_start)

macro_summary_provenance primary key:
(period_start, metric_code)

macro_observation_fact query index:
(metric_code, period_start)
```

No new index is required for the initial heatmap. If later using raw fact latest-per-metric queries heavily, consider a reviewed ops index on `(metric_code, period_start desc, vintage_date desc)`.

## Implementation Files

```text
backend/clawdata/macro_queries.py
backend/clawdata/views.py
backend/companies/urls.py
backend/clawdata/tests.py
frontend/src/pages/MacroPage.tsx
frontend/src/lib/api/macro.ts
frontend/src/lib/hooks/useMacroHeatmap.ts
docs/CLAWDATA_API.md
docs/CLAW_PERFORMANCE_CONTRACT.md
```
