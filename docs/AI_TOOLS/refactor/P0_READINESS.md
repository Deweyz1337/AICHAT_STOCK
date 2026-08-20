# Phase 0 / P0 Readiness

> As of: `2026-07-18`
> Status: `ARTIFACTS CREATED — APPROVAL PENDING — PUBLIC LAUNCH BLOCKED`
> Source of truth: [BIG_REFACTOR.md](../BIG_REFACTOR.md)

This document records whether the Phase 0 decision artifacts exist and whether the
corresponding owner gate has been approved. A schema-valid artifact is not a signed
business, compliance, capacity, or release decision.

## Five mandatory artifacts

| Artifact | Current state | Meaning |
|---|---|---|
| `capability_catalog.v1.json` | Created and schema/semantic validated | R1 capability surface and gated future routes are explicit; approval still pending |
| `route_economics.v1.json` | Created and schema/semantic validated | R1 is manual-entitlement/internal-only; COGS benchmark is still required |
| `slo_capacity.v1.json` | Created and schema/semantic validated | Candidate deterministic p95/TTFP targets are recorded; production-like measurement is still required |
| `eval_manifest.v1.json` | Created and schema/semantic validated; harness `runnable` | Local v2 evaluator is ported; human usefulness review and release approval are still required |
| `governance_matrix.v1.yaml` | Created and schema/semantic validated | Authority/ACL/provider/retention defaults are fail-closed; owner sign-off is still required |

All five artifacts currently set:

```text
approval_status: pending
public_launch_allowed: false
```

The catalog intentionally keeps R1 capabilities `internal_only` and curated skills
`gated`. No skill execution, RAG, current news, thesis review, or directional
research is enabled by these artifacts.

## Baseline and reproducibility

- Historical baseline commit: `631477ae9035e609e4f55df280004a8f8b92b14c`
  (`update chat ai pre refactor`, 2026-07-16).
- A release tag and a release manifest containing hashes for code, fixtures, docs,
  manifests, and evaluator artifacts are still required before rollback can be
  called reproducible.
- The current R1 implementation worktree is intentionally not treated as the
  immutable rollback baseline until it is reviewed, tested, committed, and tagged.

## Verification record

Commands run from the repository root or `backend/` as indicated:

```text
python scripts/validate_ai_chat_contracts.py       PASS
python manage.py check                             PASS
DJANGO_SETTINGS_MODULE=config.test_sqlite_settings
  python manage.py test ai_chat --verbosity 1      PASS (26 tests)
POSTGRES_DB=tradingweb_r1_test_20260718
  python manage.py test ai_chat --keepdb            PASS (16 tests, PostgreSQL 14.23)
python scripts/run_r1_e2e.py --base-url
  http://127.0.0.1:18001                            PASS (11/11, local ASGI + VPS DB tunnel)
python scripts/run_r1_evaluator_v2.py --base-url
  http://127.0.0.1:18001                            PASS (8/8 route matrix, local ASGI + VPS DB tunnel)
python scripts/run_r1_local_evaluator.py             PASS (51/51, fixture-backed local HTTP/SSE; p95 42 ms)
VITE_CHAT_PROXY=1 npm run dev -- --host 127.0.0.1
  + local Chat ASGI on :8001                          PASS (browser UI: bootstrap → turn → SSE → render)
```

The application role intentionally cannot create a database in the production
`openclaw` database. Using the existing SSH tunnel and the VPS `sudo -u postgres`
admin path, an isolated pair of test databases was created, migrated, tested, and
then dropped after verification. No production schema or production database was
modified. The temporary databases were confirmed absent after cleanup.

A read-only CLAW smoke against `openclaw` also returned one ACB ROE fact. Its
point-in-time resolver disclosed a Q1/2026 fallback for the requested 2026-07-17
as-of date; this is useful evidence for the temporal-correctness test work, not a
release approval.

The additive production schema migration was then applied through the same tunnel
using `ai_chat.0001_initial`. It created the five `_v2` tables in `tradingweb_app`,
left them empty, preserved all legacy row counts, and kept `AI_CHAT_V2_ENABLED`
disabled. Details and the repeatable procedure are in
[DATA_MIGRATION_RUNBOOK.md](DATA_MIGRATION_RUNBOOK.md).

The local ASGI HTTP/SSE E2E runner then exercised the v2 endpoint against real
CLAW reads through the VPS PostgreSQL tunnel. All 11 cases passed, including
idempotency, cancellation, disabled-capability handling, guest binding and tenant
isolation. Cleanup deleted only the five turns/conversations created by the run;
all five `_v2` tables returned to zero rows and legacy tables were not touched.
The machine-readable evidence is
[r1_v2_e2e_tunnel_20260718_180446.json](../../../output/ai_chat_eval/r1_v2_e2e_tunnel_20260718_180446.json),
with a concise companion
[Markdown report](../../../output/ai_chat_eval/r1_v2_e2e_tunnel_20260718_180446.md).
This is not evidence for the frontend or Nginx production path, load/burst behavior,
worker failure, reconnect/drain, or Redis-failure recovery.

The original v2 evaluator covers eight R1 route strata for one internal Vietnamese
sample per route. The expanded real-data evaluator now covers all ten enabled
R1 capabilities across 30 market, company and macro questions and asserts route
accuracy, valid `AnswerState`, claims/evidence contracts, SSE completion and
forbidden-payload hard-zero. It is still not a substitute for signed human
usefulness review.

The broad local evaluator is the repeatable core development/CI gate. It uses an
in-memory SQLite database and fixture repositories, so it requires no VPS, Nginx,
Redis or provider network. It covers 51 semantic/protocol cases across the
original eight deterministic routes, four personas and all four answerability labels. It checks
full/conditional/insufficient/out-of-scope/failed behavior, multi-metric financial
coverage, `known_as_of`, numeric/unit/provenance invariants, idempotency, cancel,
SSE reconnect, capability gating, cross-guest isolation and unknown failure cost.
The 51/51 run has a 93%–100% Wilson 95% interval and 42 ms local deterministic
p95. Separate requested-period/`known_as_of` semantics and Decimal-safe
macro/market numerics are covered by adapter regressions plus the expanded
ten-capability real-data evaluator. Human usefulness review remains pending.
Nginx/proxy/drain and deployment
rollback are intentionally deferred to the separate cutover gate.

## Remaining P0 exit work

1. Product, Finance, QA, Data/Compliance, Tech Lead, and Ops review the five manifests.
2. Set route economics from measured provider/infrastructure costs; do not assume
   unknown usage is `$0`.
3. Complete human-reviewed usefulness scoring and reviewed holdouts using
   [R1_HUMAN_USEFULNESS_REVIEW.md](R1_HUMAN_USEFULNESS_REVIEW.md); the runnable
   evaluator now reports route/persona/answerability/locale strata and confidence
   intervals, while locale remains Vietnamese-only for R1.
4. Run the expanded test slice on fresh and existing PostgreSQL database paths.
   `known_as_of`, exact Decimal/unit handling, tenant ownership and the
   dataset-level period-only authority now have deterministic contracts.
   Restatement, consolidation, audit-status and publication-date claims are
   intentionally blocked until canonical/document metadata is available.
   The base `ai_chat` migration/test slice and additive production schema
   migration already pass.
5. Keep the completed local ASGI SSE tests green for reconnect, cancel, duplicate
   admission and terminal-state reconciliation; run worker kill, Redis failure,
   Nginx/proxy, stream drain and deployment rollback only when the cutover
   environment is ready.
6. Complete frontend accessibility/locale checks and the remaining documented local-browser acceptance cases. Structured evidence/degradation is now verified with isolated fixture adapters; the v2 serving panel has no legacy model/profile/quota/session controls. See [LOCAL_BROWSER_E2E.md](LOCAL_BROWSER_E2E.md).
7. Rehearse versioned deployment, migration, backup/restore and rollback. Legacy
   Chat v1 has already been removed because it was never deployed; Trading Agents
   remains outside the Chat v2 serving boundary.

## Release decision

Until every P0 owner has approved the artifacts and the R1 scorecard passes, the
correct release state is:

```text
R1 = internal preparation / closed-beta preparation
R2/R3/R4 = backlog and separate release trains
public Chat v2 = disabled by default
```
