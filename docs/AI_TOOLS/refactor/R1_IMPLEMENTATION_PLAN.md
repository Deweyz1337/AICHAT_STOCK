# R1 Implementation Plan

> Status: `FREEZE CANDIDATE — FEATURE DISABLED`
>
> Target: `BIG_REFACTOR.md` R1 Core Chat. RAG/GraphRAG, current news, async deep research and Trading Agents are out
> of the R1 serving path.

## Implementation order

| Slice | Scope | Status |
|---|---|---|
| R1.0 | v2 JSON contracts, capability catalog and clean package boundary | Implemented; five P0 manifests created; owner approval pending |
| R1.1 | persisted conversation/`ChatTurn`, idempotency, event/evidence/usage ledgers, cancel/reconcile API | Implemented; PostgreSQL integration and local ASGI/tunnel E2E pass; load/failure tests pending |
| R1.2 | deterministic stable education | Versioned multilingual registry/resolver implemented; v1.0.0 content is pending product review and public exposure remains disabled |
| R1.3 | deterministic financial facts, ratios and cash-flow facts | Implemented through CLAW adapter with dataset-level `period_only` authority; scope/audit/publication/revision-sensitive questions fail closed; document-level metadata deferred to R2/RAG |
| R1.4 | comparison and screener | Local full/partial/empty-result evaluator passes; wider real-data/holdout evaluator pending |
| R1.5 | OHLCV/market technical and Factor IC | Local market/Factor IC full/insufficient evaluator passes; technical/Factor IC holdout and SLO evaluator pending |
| R1.6 | curated skill catalog v1 | Descriptor/API implemented; execution remains gated pending per-skill eval/cost/SLO evidence |
| R1.7 | frontend cutover, Nginx/ASGI deployment, drain/reconnect and rollback | v2 serving UI implemented and local browser E2E passes; production deployment/drain/rollback still pending |
| R1.8 | delete legacy Chat runtime/config/dependencies | Completed: v1 routes, runtime, models, migration, fixtures, frontend client and settings removed; Trading Agents preserved |
| R1.9 | deterministic intent/obligation hardening and data-backed capability audit | Implemented: typed temporal resolver, obligation narrowing, capability-scoped presentation/refusals, `macro_series` and `market_snapshot` vertical slices; 30-case real-data evaluator passes. Remaining data domains are tracked in `DATA_BACKED_CAPABILITY_AUDIT.md`. |
| R1.10 | dataset authority and provenance hardening | Implemented: CLAW financial routes declare period-only authority, evidence discloses unavailable document metadata, scope-sensitive requests fail closed, and catalog no longer claims financial PIT support. |
| R1.11 | expanded deterministic investor facts | Implemented: financial performance summary, point-in-time valuation snapshot, current company/ICB profile comparison, historical-only corporate actions and published factor ranking. Each route has an isolated handler/port/adapter, evidence policy and safe degradation; no LLM is used. Local evaluator passes 56/56 and real-tunnel investor evaluator passes 34/34 with cleanup restored to the pre-run baseline. |
| R1.12 | deterministic multilingual serving | Implemented for `vi`, `en`, `zh-CN` and `zh-TW`: canonical locale normalization, localized intent vocabulary/temporal parsing/output renderer, API/conversation locale persistence, frontend language-store transport, locale-scoped browser transcripts and four-locale contracts. Facts, metric IDs and evidence remain language-neutral; company names, ICB industry names and verified corporate-event titles come from the canonical `tradingweb_ref` i18n tables rather than renderer-authored translations. |

## Active code boundary

```text
backend/ai_chat/domain          pure contracts
backend/ai_chat/domain/intent.py bounded temporal/metric/scope intent compiler
backend/ai_chat/application     capability catalog, ports, executor, presenter, service
backend/ai_chat/application/structured_handlers.py isolated macro/market capability handlers
backend/ai_chat/application/extended_handlers.py isolated R1.11 structured capability handlers
backend/ai_chat/application/localization.py canonical locale boundary and deterministic renderers
backend/ai_chat/infrastructure  CLAW and persistence adapters
backend/ai_chat/views.py        v2 HTTP/SSE adapter only
backend/config/asgi_chat.py     dedicated ASGI composition root
backend/requirements/chat.in    isolated Chat dependency profile (hashed lock pending)
contracts/ai_chat/v2            wire schemas
frontend/src/lib/api/aiChatV2.ts v2 REST/SSE client (including replay cursor)
frontend/src/lib/hooks/useAiChatV2.ts turn/conversation/SSE/cancel state only
frontend/src/pages/company/AiChatPanel.tsx v2 serving panel; no v1 model/profile/quota/session dependency
```

The v2 endpoint is guarded by `AI_CHAT_V2_ENABLED=false` in every process by default. The dedicated Chat service must
set it explicitly only for an approved cohort. Do not proxy production traffic to that process until the P0 gates and
release scorecard pass.

## Immediate next gates

1. review/approve the five P0 manifests recorded in `P0_READINESS.md`;
2. freeze/tag the reviewed baseline and record artifact hashes in a release manifest;
3. validate v2 schemas against generated OpenAPI/TypeScript fixtures;
4. run PostgreSQL integration tests for known-as-of, restatement, Decimal/unit and tenant ownership;
5. complete native-speaker usefulness review for `en`, `zh-CN` and `zh-TW`; automated locale routing/numeric parity is necessary but does not replace linguistic/compliance sign-off;
6. keep local ASGI protocol/failure tests as the core gate; defer Nginx/proxy drain and production-topology tests to the deployment gate;
7. complete frontend accessibility/locale review and rehearse migration, versioned release switch and rollback;
8. retain the v1 removal audit trail; Chat v1 is already removed and Trading Agents
   remains a separate `aiagents` workload.

The 2026-07-19 final architecture audit is recorded in
[`R1_FINAL_ARCHITECTURE_AUDIT.md`](R1_FINAL_ARCHITECTURE_AUDIT.md). It found and
fixed an ASGI lazy-auth defect and a valuation storage-unit labeling defect during
real browser acceptance. The candidate is ready for owner review and freeze/tag;
it is not a public-release approval.

## Current verification record

- `ai_chat` tests: pass on SQLite test profile (53 tests), including cash-flow, market-technical, natural-language screener, Factor IC null-data degradation, education paraphrases, tenant/principal conversation isolation, reserved acronym/ticker parsing, async ASGI guest authentication and valuation storage-unit normalization.
- `ai_chat` tests: pass on isolated PostgreSQL 14.23 test database through the VPS SSH tunnel (16 tests); temporary test databases were dropped after verification.
- CLAW read-only smoke: ACB ROE fact returned; the resolver disclosed its Q1/2026 fallback for `known_as_of=2026-07-17`, so temporal-correctness coverage still needs dedicated tests.
- Additive production migration: `ai_chat.0001_initial` applied through the VPS tunnel; five `_v2` tables created empty in `tradingweb_app`, legacy row counts unchanged, endpoint still disabled.
- Local ASGI HTTP/SSE E2E through the VPS PostgreSQL tunnel: pass (11/11). It covers capability bootstrap, curated education, real CLAW financial fact/comparison/market reads, idempotency replay/conflict, cancel, disabled capability, missing guest binding, and cross-guest isolation. The runner removed only its five test turns/conversations and all five `_v2` table counts returned to zero. Evidence: [JSON](../../../output/ai_chat_eval/r1_v2_e2e_tunnel_20260718_180446.json) and [Markdown](../../../output/ai_chat_eval/r1_v2_e2e_tunnel_20260718_180446.md).
- v2 route evaluator: pass (8/8, route accuracy 100%) across stable education, financial fact, financial ratio, cash flow, comparison, market technical, screener and Factor IC. It validates `AnswerState`, route capability, claims/evidence presence, SSE `done`, turn completion and forbidden-payload hard-zero for one internal Vietnamese stratum. Evidence: [JSON](../../../output/ai_chat_eval/r1_v2_evaluator_tunnel_20260718_184406.json) and [Markdown](../../../output/ai_chat_eval/r1_v2_evaluator_tunnel_20260718_184406.md).
- Broad local v2 evaluator: pass (56/56, Wilson 95% interval 93%–100%, deterministic p95 44 ms) on in-memory SQLite with fixture repositories and no network/VPS/Redis dependency. Evidence: [JSON](../../../output/ai_chat_eval/r1_local_evaluator_20260719_100149.json) and [Markdown](../../../output/ai_chat_eval/r1_local_evaluator_20260719_100149.md). The review worksheet is [R1_HUMAN_USEFULNESS_REVIEW.md](R1_HUMAN_USEFULNESS_REVIEW.md) and remains unsigned.
- R1.11 local evaluator: pass (56/56, deterministic p95 35 ms), adding all five R1.11 routes to the prior protocol/policy matrix. Evidence: [JSON](../../../output/ai_chat_eval/r1_local_evaluator_20260718_230557.json) and [Markdown](../../../output/ai_chat_eval/r1_local_evaluator_20260718_230557.md).
- R1.11 real-data HTTP/SSE evaluator through the VPS PostgreSQL tunnel: pass (34/34, route accuracy 100%); all evaluator-created turns/conversations were deleted and table counts returned to their pre-run baseline. Evidence: [JSON](../../../output/ai_chat_eval/r111_real_tunnel_20260718_230743.json) and [Markdown](../../../output/ai_chat_eval/r111_real_tunnel_20260718_230743.md).
- Fresh investor-language regression: pass (20/20, route accuracy 100%) across new wording for performance, valuation, profiles, corporate actions, factor ranking, macro PMI and existing R1 routes; cleanup returned to baseline. Evidence: [JSON](../../../output/ai_chat_eval/r111_fresh20_real_tunnel_20260718_231337.json) and [Markdown](../../../output/ai_chat_eval/r111_fresh20_real_tunnel_20260718_231337.md).
- Multilingual real-data HTTP/SSE matrix: pass 80/80 total, with 20/20 and route accuracy 100% independently for `vi`, `en`, `zh-CN` and `zh-TW`; hard-zero and cleanup gates pass for every run. Reports: [Vietnamese](../../../output/ai_chat_eval/r1_multilingual_vi_real_20260718_235024.json), [English](../../../output/ai_chat_eval/r1_multilingual_en_real_20260718_234942.json), [Simplified Chinese](../../../output/ai_chat_eval/r1_multilingual_zh_cn_real_20260718_235003.json), [Traditional Chinese](../../../output/ai_chat_eval/r1_multilingual_zh_tw_real_20260718_234907.json). Automated pass does not constitute native-speaker or legal/compliance approval for public launch.
- Canonical i18n source-name HTTP/SSE assertions: pass 6/6 against the VPS database, requiring exact English/Simplified/Traditional company names and verified event-title translations from `tradingweb_ref`; route, hard-zero and cleanup gates pass. Evidence: [JSON](../../../output/ai_chat_eval/r1_i18n_source_names_real_20260719_090409.json) and [Markdown](../../../output/ai_chat_eval/r1_i18n_source_names_real_20260719_090409.md).
- Real-data browser acceptance: pass 12/12 across `vi`, `en`, `zh-CN` and `zh-TW`, including locale-scoped transcripts, refresh recovery, evidence disclosure, ASGI anonymous auth and valuation-unit correctness. Evidence: [JSON](../../../output/ai_chat_eval/r1_browser_multilingual_real_20260719_095900.json) and [Markdown](../../../output/ai_chat_eval/r1_browser_multilingual_real_20260719_095900.md).
- Expanded real-data route evaluator after authority-policy cleanup: pass (30/30) through the local ASGI process and VPS database tunnel across market, company and macro questions, including `macro_series` and `market_snapshot`. Evidence: [JSON](../../../output/ai_chat_eval/r1_authority_tunnel_20260718_225238.json) and [Markdown](../../../output/ai_chat_eval/r1_authority_tunnel_20260718_225238.md).
- GitHub Actions backend workflow now runs the broad local evaluator and uploads JSON/Markdown reports as a 14-day artifact. The workflow change is configured locally; the first hosted Actions run is still required as evidence.
- Route hardening completed during evaluator port: Unicode-safe ticker boundaries plus Vietnamese stopword protection prevent cash-flow questions from becoming false comparisons; screener ROE/ROA ranges now use the displayed percentage scale; Factor IC rows with null IC/IC-IR degrade to `insufficient` instead of publishing `full`.
- Financial fact adapter precision/temporal contract: a database-backed test now verifies `known_as_of` fallback disclosure, exact high-value VND Decimal preservation, ratio percentage conversion and units; conversation ownership is tested at the repository boundary. The remaining real PostgreSQL coverage is restatement history and consolidation-scope provenance because the current canonical fact response has no explicit consolidation metadata.
- The local evaluator is the core development/CI gate; it does not cover frontend UI, worker kill, Redis failure, burst/load or deployment. Nginx/proxy behavior, stream drain and rollback remain separate cutover gates. `AI_CHAT_V2_ENABLED` remains disabled outside the local test process.
- P0 contract validation: pass (`scripts/validate_ai_chat_contracts.py`; 13 schemas, 5 manifests, 1 skill catalog).
- model/migration drift check: pass (`makemigrations ai_chat --check --dry-run`).
- Chat ASGI composition smoke: pass; no legacy analysis modules loaded in `sys.modules`.
- frontend TypeScript/build and lint: pass with the v2 serving panel. The panel bootstraps the signed guest binding, creates a turn, consumes SSE, reconciles terminal state, supports cancel and renders evidence/degradation metadata. It intentionally does not expose legacy model/profile/quota controls.
- local browser E2E: pass against Vite (`127.0.0.1:5173`) plus the isolated Chat ASGI process (`127.0.0.1:8001`) and disposable SQLite; capability bootstrap, anonymous binding, turn creation, SSE, the original eight-route UI matrix, evidence disclosure, safe degradation, New chat and completed-turn refresh recovery were verified. Macro and market-snapshot behavior is covered by the expanded HTTP/SSE evaluators; a refreshed ten-route browser matrix remains part of the UI acceptance gate. The procedure and remaining manual accessibility/locale work are in [LOCAL_BROWSER_E2E.md](LOCAL_BROWSER_E2E.md).
- broader `core + ai_chat` SQLite run currently has four pre-existing `core.tests.ExchangeRateAPITest` errors because
  those tests execute PostgreSQL `CREATE SCHEMA` SQL against SQLite. This is a baseline test-profile issue and must be
  fixed or run against PostgreSQL before the R1 release scorecard can pass.
