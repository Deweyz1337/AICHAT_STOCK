# Data-Backed Capability Audit

> Status: R1 structured-capability inventory, updated 2026-07-18.

## Decision

The database inventory is the input to the Chat capability backlog, not an
automatic publication allowlist. A table becomes an enabled capability only
after it has a typed resolver, a read-only adapter, freshness/provenance
policy, evidence renderer, feature gate and evaluator cases.

## Implemented from the audit

| Capability | Canonical source | Current R1 boundary |
| --- | --- | --- |
| `macro_series` | `core_macro.macro_observation_fact` via `clawdata.chat_macro_facts` | Curated released series only; period, unit, release/vintage metadata retained; policy/outlook questions remain insufficient. |
| `market_snapshot` | `market_daily.price_history`, `market_daily.equity_trading_stats` via `clawdata.chat_market_facts` | Completed session on/before `known_as_of`; VN-Index, breadth, liquidity and foreign net flow. |
| `financial_performance_summary` | `equity_core.stock_statements`, `equity_ratios.stock_ratios` via `clawdata.chat_extended_facts` | Five bounded performance metrics; same period-only financial authority and document-metadata refusal policy as financial facts. |
| `valuation_snapshot` | `market_daily.valuation_snapshot` | Latest trading row on/before `known_as_of`; Decimal-safe valuation and ownership fields with actual trading date. |
| `company_profile_comparison` | `equity_core.stock_profile`, `equity_core.icb_industry`, `tradingweb_ref.company_i18n`, `tradingweb_ref.icb_i18n` | One to four current issuer/industry profiles; verified source-owned names are selected for `vi/en/zh-CN/zh-TW`; explicitly not historical point-in-time data. |
| `corporate_action_history` | `tradingweb_events.corporate_action_normalized`, `tradingweb_ref.company_event_title_i18n` | Parsed historical rows only, bounded to 20; future events excluded. Active verified event-title translations are selected by locale and translation ID/status/confidence are retained in evidence. |
| `factor_ranking` | `tradingweb_ref.factor_stock_rank` | Latest published date on/before `known_as_of`; horizon 20 and universe 100 disclosed; no return forecast or recommendation claim. |

For `financial_fact`, `financial_ratio`, `comparison` and `cash_flow`, the
current CLAW adapter is intentionally declared `period_only`: numeric value,
unit and fiscal period are authoritative, while consolidation scope, audit
status, publication date and revision history are unavailable. Scope-sensitive
questions fail closed until the audited Markdown/document corpus can provide
the missing document metadata. This is a policy boundary, not a reason to add
synthetic nullable columns to the source tables.

Implementation invariants:

- the requested observation period and `known_as_of` knowledge horizon are separate inputs;
- release/vintage filtering uses the knowledge horizon, while observation selection uses the requested period;
- database numerics are serialized as Decimal-safe strings rather than binary floats.

## Next vertical slices

| Priority | Candidate | Data authority | Gate before enable |
| ---: | --- | --- | --- |
| 1 | Intraday flow | `public.intraday_feature_*` | market-session/freshness/coverage rules and non-advisory copy |
| 2 | Derivatives facts | `market_derivatives.*` | contract roll/calendar, settlement/source freshness and separate risk policy |

## Explicit exclusions

- Raw crawl/audit tables do not become Chat sources.
- Document tables and reports remain R2/R3 retrieval work; they do not replace
  canonical numeric facts.
- Generic macro outlook, monetary-policy interpretation and investment advice
  are not promoted from a macro observation alone.
- Future corporate-action lookahead is disabled until the ingestion audit has
  verified future rows and source cadence.

## Evaluation requirement

Every added row must be represented in the five Phase-0 manifests and pass
golden, missing-data, stale/period, provenance, tenant-isolation and real-data
HTTP/SSE tests before changing exposure beyond `internal_only`.
