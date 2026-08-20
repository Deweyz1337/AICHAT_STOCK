# R1 final architecture audit — freeze candidate

Date: 2026-07-19  
Scope: deterministic Chat v2 serving only. Trading Agents remains a separate
`aiagents` workload. RAG/GraphRAG, LLM orchestration, current news and deep
research are intentionally outside R1.

## Decision

The implementation is a clean, extensible **freeze candidate** for internal
review. It is not a public-release approval: the five P0 manifests, human
usefulness, accessibility, compliance and deployment cutover gates remain
pending. `AI_CHAT_V2_ENABLED` stays disabled by default and no deployment was
performed.

## Architecture findings

| Area | Result | Notes |
|---|---|---|
| Domain/application boundary | PASS | Domain has no Django/CLAW imports. Application now depends on `TurnRepository` and data ports, not concrete infrastructure. |
| Infrastructure boundary | PASS | PostgreSQL, Django models and CLAW are isolated under adapters/repository. |
| HTTP/ASGI boundary | PASS | `views.py` is the transport adapter and composition root; `request.auser()` prevents sync DB access inside ASGI. |
| Deterministic execution | PASS | One bounded executor, typed intent/temporal resolution, capability gates, evidence requirement and no LLM calls. |
| Provenance | PASS | Every factual answer carries structured evidence; authority is dataset-level `period_only` where document metadata is absent. |
| Locale boundary | PASS | Locale changes vocabulary/presentation only; source-owned i18n names are selected from `tradingweb_ref`. |
| Trading Agents separation | PASS | No Chat v2 imports or runtime coupling to `aiagents`/Trading Agents. |
| Legacy Chat v1 | PASS | Removed from serving code/config; Trading Agents was preserved. |
| Contract drift | CONDITIONAL | JSON contracts and the TypeScript client are validated by the existing contract checker/build, but generated OpenAPI/TS parity should be added before public release. |
| Executor growth | WATCH | `executor.py` is 371 lines. It is still bounded, but R2 should split routing, obligations and execution policy before adding RAG/skills. |

## Browser defects found during this audit

1. Async anonymous requests failed because lazy `request.user` performed a
   synchronous session query. Fixed by making `_auth_context` async and using
   `request.auser()`.
2. `market_daily.valuation_snapshot.ps` was exposed as P/S although the source
   stores sales per share; fraction-valued ownership fields were also rendered
   without conversion. Fixed in the CLAW adapter with regression coverage and a
   real-data browser retest.

## Quality gates

- Contracts: 13 schemas, 5 P0 manifests and 1 skill catalog — PASS.
- Django check and migration drift — PASS.
- `ai_chat` tests — 53/53 PASS.
- Broad local evaluator — 56/56 PASS; deterministic p95 44 ms; cleanup empty.
- Frontend lint and production build — PASS.
- Real-data browser matrix — 12/12 PASS across all four locales.
- Existing real-data HTTP/SSE matrices — PASS (R1.11 34/34, multilingual 80/80,
  source-owned i18n 6/6, authority 30/30); see implementation plan.

## Explicitly not claimed

- No LLM, RAG or GraphRAG behavior is present in R1.
- No native-speaker, Finance, Data/Compliance or Product signature is implied.
- No load, Redis failure, worker-kill, Nginx buffering/drain or rollback claim is
  made by this local run.
- No production deployment or database write was performed by this task.

## Required before R2 / public release

1. Complete and sign the human review worksheet for all four locales.
2. Add generated contract parity (OpenAPI/TypeScript) and accessibility checks.
3. Record route economics/SLO owner approvals and create a reproducible release
   tag/manifest only after those approvals.
4. Keep R2 work behind a separate boundary: document ingestion/RAG, LLM gateway,
   skill workflow executor and Trading Agents integration must not enter R1.
