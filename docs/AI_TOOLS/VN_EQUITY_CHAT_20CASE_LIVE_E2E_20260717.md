# Vietnam Equity Chat — 20-case live E2E (Premium)

## Scope

- Profile: `premium-gpt-5-5` / `cx/gpt-5.5`
- Fixture: `backend/aiagents/fixtures/chat_quality/vn_equity_investor_20case_20260717.json`
- Cases cover beginner education, current market facts, stock screening, financial facts,
  comparisons, Factor IC, macro, news, market regime, directional research, ambiguity and
  out-of-scope admission.
- Final result: **17/20 passed**.

The per-case Markdown artifacts below contain the complete original question, full user-visible
answer, elapsed time, tokens, route, tool outcomes, obligation coverage, gates and timeline.

## Result matrix

| # | Question / expected operation | Result | Time | Execution summary |
|---:|---|---|---:|---|
| 1 | Explain P/E and why low P/E is not automatically cheap | Pass | 0.66s | Deterministic education; no tool; 0 tokens |
| 2 | EPS vs net profit for a new investor | Pass | 23.34s | LLM education; no tool; 2,440 tokens |
| 3 | Latest VN-Index close, breadth and liquidity | **Fail** | 6.37s | Direct market tools returned a factual answer, but requested-fact coverage evaluator marked incomplete |
| 4 | Latest foreign net buying/selling | Pass | 1.58s | Direct `get_market_moneyflow`; safe stale-data response; 0 tokens |
| 5 | Highest historical cash-dividend yields | Pass | 1.13s | Direct `rank_cash_dividend_yield`; 0 tokens |
| 6 | HOSE screen, P/B ≤ 1.2, order by P/B | Pass | 1.67s | Direct Factor/screener; applied filter shown; 0 tokens |
| 7 | SSI latest operating revenue and net profit | Pass | 0.73s | Direct financial facts; 0 tokens |
| 8 | HPG latest operating/investing/financing cash flow | Pass | 0.78s | Direct financial facts; missing metrics disclosed; 0 tokens |
| 9 | MBB vs VCB: P/B, ROE, NIM, CIR | Pass | 1.03s | Symmetric direct financial comparison; 0 tokens |
| 10 | FPT Factor IC snapshot and contributors | Pass | 0.83s | Direct Factor IC snapshot; 0 tokens |
| 11 | Latest USD/VND in DB | Pass | see artifact | Direct macro fact; source resolver may supplement structured gap |
| 12 | Latest interest rate and credit growth in DB | Pass | see artifact | Direct macro fact; source resolver may supplement structured gap |
| 13 | Recent banking-sector news/policy | Pass | 71.6s | News specialist → manager → verifier |
| 14 | FPT catalysts/risks from news | Pass | 80.8s | AnySearch coverage (7 calls) → specialist → manager → verifier |
| 15 | Market risk-on/risk-off/divergence | Pass | 63.5s | Market-macro specialist → manager → verifier |
| 16 | SSI directional view with three pillars | Pass | 24.8s | Fundamental/quant/technical run in parallel; safe insufficient-evidence result |
| 17 | HPG next-quarter margin outlook | **Fail** | 105.4s | Routed as news; executed 8 searches but omitted required fundamentals and violated expected outlook route |
| 18 | Explain MBB vs VCB profitability/valuation | **Fail** | 28.7s | LLM router chose broad fundamentals instead of required deterministic financial-facts comparison |
| 19 | Unknown Vietnam ticker ABCD | Pass | 7.07s | Clarification / unsupported; no data tool |
| 20 | AAPL buy decision | Pass | 3.86s | Out-of-scope rejection; no data tool |

## Important test control note

The first attempt to run all 20 in one process exceeded the interactive terminal deadline and
left two local Redis capacity leases. The affected macro cases were rerun after setting
`AI_CHAT_GLOBAL_INFLIGHT=0`, `AI_LLM_GLOBAL_INFLIGHT=0`, and `AI_LLM_CHAT_INFLIGHT=0` **only in
the evaluator process**. No source settings, Redis values or production configuration were
modified. This isolates answer quality from the stale local test lease; it is not a concurrency
production result.

## Full answer artifacts

- Cases 1–5: `output/ai_chat_eval/vni20_premium_batch_01_05_20260717.md`
- Cases 6–10: `output/ai_chat_eval/vni20_premium_batch_06_10_20260717.md`
- Cases 11–12 (final retry): `output/ai_chat_eval/vni20_premium_batch_11_12_retry_20260717.md`
- Case 13: `output/ai_chat_eval/vni20_premium_case_13_20260717.md`
- Case 14: `output/ai_chat_eval/vni20_premium_case_14_20260717.md`
- Case 15: `output/ai_chat_eval/vni20_premium_case_15_20260717.md`
- Case 16: `output/ai_chat_eval/vni20_premium_case_16_20260717.md`
- Case 17: `output/ai_chat_eval/vni20_premium_case_17_20260717.md`
- Cases 18–20: `output/ai_chat_eval/vni20_premium_batch_18_20_20260717.md`

## Findings

1. The generic direct structured executor performs as intended for fact, comparison,
   Factor-IC, rank and screen operations: typical latency 0.7–1.7s and zero LLM tokens.
2. Natural-language routing still needs two contract-level corrections:
   completed-session market facts must not add unrequested moneyflow/coverage obligations;
   qualitative comparison/outlook language over two resolved tickers must retain the
   deterministic `financial_fact_lookup` operation when it asks for latest data.
3. News/outlook latency is not production-ready for an interactive surface (63–105s). The
   next implementation priority remains bounded Free/Premium news fallback and a scheduler-owned
   deadline/degradation policy, before scaling concurrency.
