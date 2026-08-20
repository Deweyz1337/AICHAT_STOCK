# TradingAgents datapack and production DB audit

**Date:** 2026-07-10  
**Scope:** Read-only audit of the live PostgreSQL database on `23.142.84.61`, production `AnalysisRun` history, financial-statement coverage, peer selection, and the datapack changes implemented in the local worktree.

## Executive findings

1. The production run history is not yet a quality baseline: 12 runs exist, only 1 completed (FPT/free). There is no completed premium product run.
2. Cash flow is not generally absent quarterly. For the latest comparable periods, coverage was 83.4% for Q1/2026 versus 96.5% for FY2025. The correct policy is quarterly recency plus a compact annual fallback and explicit quality flags.
3. Peer selection is feasible from existing CLAW data. Use same ICB L3 as the universe, prefer same ICB L4, then rank by logarithmic market-cap distance. A size-comparability flag is required because some companies have no similar-size local peer.
4. The quarter fundamentals query joined company and industry rows on year only. That created a within-year Cartesian expansion; the live SSI fundamentals markdown was about 234.8k characters. The local change joins on `(year, period)`, aligns quarterly FCF by period, excludes annual dividend metrics from quarterly rows, disables invalid quarterly CAGR, and trims series to the tier budget; the live SSI pack fell to about 30.8k characters.
5. AnySearch remains a deployment choice, but the local client is now validated against the official API. Free uses one company query; premium defaults to 12 symbol-aware coverage queries and retains up to 48 round-robin results.
6. Production deployment is drifted from the current repository: `/opt/tradingweb/backend` does not contain the `aiagents` app, while the PostgreSQL `tradingweb_app` schema contains its tables. No Celery or Redis process was active at audit time. Do not run a production A/B until deployment and worker health are reconciled.

## Production run evidence

| Status | Tier | Count |
|---|---:|---:|
| completed | low | 1 |
| failed | low | 11 |
| completed | premium | 0 |

The completed FPT run used `brief_debate`, produced a 3,840-character brief, 34,841-character report, 8 news items, and 14 usage rows. Existing usage rows have empty `agent_name`, so they cannot attribute latency to market/news/fundamentals, Bull/Bear, or the risk trio. Some provider token counters also appear cumulative; summing rows is not a reliable cost/context measure without normalization.

Observed failure patterns include queued worker timeout, manual cancellation, and runs that spent roughly 10 minutes in the analyst phase before failing. This supports observability-first work before changing graph topology.

## Live structured-data coverage

### Universe

| Dataset | Rows/symbols |
|---|---:|
| `stock_profile` | 1,564 symbols; all have `icb_code_l3` |
| `stock_ratios` annual | 24,396 rows; 1,537 symbols; 2010–2025 |
| `stock_ratios` quarter | 84,097 rows; 1,342 symbols; 2010–2026 |

### Statements

| Frequency | Statement | Symbols | Symbol-periods |
|---|---|---:|---:|
| annual | balance sheet | 1,535 | 24,845 |
| annual | income statement | 1,536 | 24,826 |
| annual | cash flow | 1,539 | 24,217 |
| quarter | balance sheet | 1,389 | 63,918 |
| quarter | income statement | 1,342 | 66,495 |
| quarter | cash flow | 1,314 | 57,178 |

### Recent cash-flow coverage

The denominator is the symbols with a `stock_ratios` row for the same frequency/year/period. Coverage requires non-null cash-flow data; `cfa18`, `cfa26`, `cfa34`, and `cfa38` were present whenever a cash-flow report was present in these samples.

| Period | Universe | Cash flow present | Coverage | Average populated CF fields |
|---|---:|---:|---:|---:|
| Q1/2026 | 1,342 | 1,119 | 83.4% | 44.7 |
| Q4/2025 | 1,340 | 1,092 | 81.5% | 44.7 |
| Q3/2025 | 1,333 | 1,110 | 83.3% | 44.6 |
| FY2025 | 1,536 | 1,483 | 96.5% | 45.1 |

Validated live for SSI, FPT, BID, TCB, VIC, and HPG: Q1/2026 and Q4/2025 contain CFO/CFI/CFF/ending cash. SSI's verified statement response contains 38 selected cash-flow fields for both quarterly and annual reports.

## Standard datapack policy

### Financial statements

- Balance sheet is point-in-time; do not sum periods.
- Income statement and cash flow are period flows; `cfa38` is point-in-time ending cash.
- Prefer the latest quarter for recency.
- Carry annual cash-flow totals as a completeness fallback: `cfa18` CFO, `cfa26` CFI, `cfa34` CFF, `cfa35` net change, and `cfa38` ending cash.
- Free: 4 quarterly periods and 3 annual cash-flow periods. Premium: up to 8 quarterly periods and 5 annual cash-flow periods.
- Preserve raw VND units and let the presentation layer explicitly scale to tỷ VND.
- Do not calculate CAGR from a quarterly observation index. Quarterly growth requires YoY or TTM formulas; the generic CAGR field is annual-only.

### Peer selection

Peer universe and ranking:

1. Same `icb_code_l3`.
2. Prefer the same exact `icb_code` (L4 business).
3. Rank by `abs(ln(peer_market_cap / target_market_cap))` using the latest quarterly ratio row.
4. Require non-null positive market cap.
5. Mark `size_comparable=true` only when the peer is within 0.25x–4.0x target market cap.
6. Free receives at most 2 peers; premium at most 5.

Example live SSI result: VCK at 1.20x SSI market cap and VPX at 0.73x, both same ICB L4 and size-comparable. FPT demonstrates the required warning: its same-industry listed peers are much smaller, so their ratios are context rather than direct valuation comparables.

### AnySearch discovery

- Free: one company/ticker query; fail open.
- Premium: default 12 queries covering company news/results/strategy, industry outlook and regulation, peers/market share, products/value chain, capital, governance/legal, valuation, and negative evidence. Sector-specific themes extend this for major industries.
- Merge results round-robin across query buckets; do not let the first company-news query consume the full result budget.
- Store date, title, source, URL, relevance, and AnySearch quality (`ok`, `partial`, `missing`, `disabled`, `error`).
- AnySearch supplies public context; it must never overwrite CLAW prices or financial statement numbers.
- Search evidence should cover company, industry cycle, competitors, products/channels, customers/suppliers, regulation, governance/legal/labor, and capital-market context. Primary sources remain authoritative for material facts.

## Local implementation completed

- News bullets, AnySearch quality, business/industry, peers, and cash-flow summary are compiled into the debate brief.
- Tier budgets are enforced: free brief 4,800 chars / 6 news / 2 peers; premium 7,600 chars / 12 news / 5 peers.
- Bull and Bear prompts explicitly test business model, sector cycle, and peer evidence.
- Added same-ICB peer query with market-cap and size-gap metadata.
- Added quarterly cash-flow quality plus annual fallback.
- Fixed quarterly fundamental industry join and invalid quarterly CAGR.
- Added tool-call counters, inferred agent labels, phase-first timings, graph elapsed time, and brief length to `observability.summary` events.

## Verification and remaining gates

- Local tests: 246 Django tests and 17 vendored TradingAgents tests passed after the evidence-first news change.
- Live read-only smoke: SSI profile, peers, quarterly/annual cash flow, and full low-tier datapack succeeded against VPS PostgreSQL through the SSH tunnel.
- Before deployment: reconcile the production release path and restore a named Celery AI worker plus Redis/broker health.
- Do not enable AnySearch in production until the secret is configured outside tracked example files and the disabled/error/partial metadata is monitored.

## Local product-path validation (SSI, 2026-07-10)

Both runs used the real Django → Redis → Celery `aiagents` queue against live
PostgreSQL through the SSH tunnel. Redis returned `PONG`, Django health returned
HTTP 200, and the named solo worker consumed both jobs.

| Metric | Free | Premium |
|---|---:|---:|
| Run id | `b8df7886-b0f1-47bd-9cfa-d28f1a852ef6` | `2e9ad3c7-ebb0-408a-80fb-6c1d43a992a7` |
| Models | DeepSeek V4 Flash only | UI-selectable Grok 4.5 or GPT-5.5; selected model is used for both quick/deep |
| Debate / risk rounds | 1 / 1 | 2 / 2 |
| Duration | 615.4 s | 534.9 s |
| Final label | BUY (confidence 0.66) | SELL / Underweight |
| Report / brief chars | 35,010 / 4,800 | 37,813 / 7,599 |
| News rows | 21 | 61 (48 AnySearch) |
| LLM calls | 13 | 17 |
| AnySearch queries | 1 | 12 |

The different recommendations are explainable rather than a transport error:
the free run emphasized improving Q2/2026 brokerage share, capital expansion,
and relative valuation; premium gave more weight to weak price trend, funding
and dilution risk, and competitive pressure. The premium debate had enough
evidence for two rounds: all 12 search buckets contributed results, alongside
same-industry peers, quarterly/annual cash flow, market data, and fundamentals.

Quality defects found and fixed during the A/B:

- AnySearch's documented response is nested under `data.results`; the client
  now supports it and uses the official `.com/v1/search` endpoint.
- Undated AnySearch rows were previously discarded, causing the news analyst to
  claim there was no company catalyst. They are now retained with an explicit
  `date_status=unknown` / “Không rõ ngày” label.
- Industry discovery now prefers ICB L4 over broad L3 when available.
- Cash-flow instructions distinguish period flows (`cfa18`, `cfa26`, `cfa34`,
  `cfa35`) from ending cash (`cfa38`) and warn against treating securities-company
  negative CFO as standalone distress.
- DeepSeek requested irrelevant FRED and prediction-market tools despite a
  complete VN datapack. Prefetched attributed news is now injected directly and
  optional external tools are removed whenever that evidence exists.
- Observability now records LLM-requested tool names as well as executed tool
  callbacks. The free trace exposed 9 requests before the evidence-first fix.

Provider token counters on some gateway responses appear cumulative or
otherwise non-additive. Do not sum those rows for cost/context reporting until
normalization is implemented.
