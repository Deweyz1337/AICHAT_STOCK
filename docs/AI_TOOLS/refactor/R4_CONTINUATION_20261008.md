# R4 continuation — 08/10/2026

This is the current continuation of the 05/10 foundation. The work remains an internal synthetic vertical slice, with opt-in modules and a separate database. It does not enable the serving capability catalog, graph, current-news, directional output, real provider calls or paid research.

## R3 isolation decision

The execution baseline is `output/r4_continuation_20261008/existing_source_baseline.json`, covering 656 existing source/contract/frontend files. Existing R3 files, settings, routes, `.env`, migrations, knowledge databases and running services are outside this batch. No existing source is overwritten, reset or reverted. The accepted foundation inventory remains the 13 files from 05/10.

Storage is registered as the opt-in nested Django app `ai_chat.research_store`, label `ai_chat_research`. This keeps ownership inside `ai_chat` while avoiding a shared `models.py` registration or a dependency on R3 migrations. Only `config.settings_research_test` and `config.settings_research_local` register it. The existing settings/URL configurations never import it. Storage/API test modules skip explicitly when that app is absent, preserving discovery by the existing R3 test runner.

The standalone API uses the proposed `/api/v2/ai/research-jobs` paths on its own loopback server. No existing chat endpoint or frontend is changed. The internal fixture page is `/research` on that server. Session authentication, CSRF and server-derived owner scope apply. Cookie names are `r4_fixture_session` and `r4_fixture_csrf`, preserving the main chat's cookies even on the same loopback host. Provisioning and worker commands are available only through the new app.

## Implemented continuation

| Area | Implemented | Boundary |
|---|---|---|
| P0/P1 evidence | Frozen requirements, references, observations, grants, accepted evidence, findings, artifact manifest; strict shape schema and typed errors | Internal factual subset; no unrestricted inference or directional acceptance |
| Admission | Match entity, obligation, start/end/kind of period, scope, unit, point-in-time and exact coverage; recheck publication, revocation, rights, expiry and epochs | Producer labels never establish acceptance; fixture grants cannot enter real artifacts |
| Finalization | Structured synthesis port, fixture synthesizer, exact statement/value support, explicit missing roots, full/partial/insufficient, deterministic rendering | One simulated synthesizer call; no evidence tool in finalization; no arbitrary factual paraphrase acceptance |
| P2 storage | Owner, run, reservation, attempt, usage receipt, checkpoint, outbox, public event, artifact, settlement; additive migrations in the new app | PostgreSQL is transactional owner; SQLite is a local sequential demo only |
| P2 repository | Atomic admission/reserve/outbox, semantic hash conflict, owner lock/quota, lease acquisition/renewal/fencing, cancellation, immutable receipts, checkpoint and publication | Every mutation uses current owner scope; scheduler recovery owns reopening/termination |
| Recovery | Reuse confirmed durable receipts before checkpoint ack; preserve unknown outcome/hold; bounded recovery, safe terminal reasons, outbox redelivery | No exactly-once provider promise; unresolved cost/usage never becomes zero |
| Delivery | Dedicated Redis Stream adapter, consumer-group reclaim and ack | Tested on a separate disposable Redis; local fixture worker also supports bounded DB polling |
| P4 local slice | 202 admission, owner-scoped status/cursor, cancellation, artifact reads, separate authenticated page, reload recovery | Explicit `RESEARCH_ENABLED` and `RESEARCH_FIXTURE_MODE`; default off; no R3 UI integration |

Source restrictions propagate into artifacts. This conservative first validator requires access/process/persist/raw-display/derived-display together; it does not infer a permissive derived-data exception. Every artifact read repeats current source checks and verifies its stored content hash, expiry and revocation. Public events contain only state/stage/gaps and safe error codes, never model drafts, prompts or evidence text.

For HTTP-created user jobs, the background fixture worker also reloads the active user before I/O. A disabled/deleted user advances the research authorization epoch, ends the run safely and reconciles its reservation; the request-time owner snapshot is not enough.

## Internal simulation policy

Amounts use the existing exact Decimal/millionth `internal_credit` domain policy. This repository adds a conservative ceiling of one internal credit per counted attempt. Admission reserves at least `min(128, max_tool_calls + max_search_calls + max_llm_calls)` credits. Attempt allowances are bounded before I/O, and their aggregate never exceeds the reservation. The demo reserves 10 credits with a two-attempt plan and confirms zero simulated cost; these are no real prices or debits.

Prepared intent begins with unknown cost. It cannot establish non-dispatch. A separate explicit non-dispatch certification is required for `not_sent`; dispatched calls keep their call counters. Unresolved tokens retain their full reserved upper bound. Cancellation/expiry/recovery keeps unresolved allowance held. Settlement is inserted once only after the attempt set is closed and fully resolved. Confirmed late receipts may reconcile economics after cancellation, but cannot publish or checkpoint through an old lease.

## Verification

Final acceptance: **94/94 tests pass on real isolated PostgreSQL/Redis**, including eight PostgreSQL concurrency/process-loss cases and four Redis delivery/worker cases. Browser acceptance passes authentication, 202 admission/polling, completion, reload, cancellation and no browser errors. Migration drift check and standalone Django checks pass. The existing-runtime suite is **113/114**, with the retained collateral-assets failure described below; no R4 runtime module is loaded by that suite.

The PostgreSQL harness creates a fresh data directory/port, role `r4_test`, database `r4_isolated` and test database `test_r4_isolated` on loopback. Redis uses the locally cached image ID reported in `postgres_environment.json`, a unique container, namespace and loopback port. No R3 service or database participates. The harness stops only its own services in `finally`.

Covered boundaries include rollback before admission commit, broker success before DB acknowledgement, duplicate delivery/acquisition, pending-quota races, simultaneous publication/settlement, source revocation, stale cancellation/lease epochs, unknown-cost hold after actual subprocess loss, and receipt reuse after subprocess loss before checkpoint. Schema/domain distinction is preserved; tests do not relax unsupported evidence or economics expectations.

Browser acceptance runs against a fresh R4-only SQLite database and temporary loopback server. It exercises authentication, admission, worker completion, report reload and cancellation, captures `r4-ui-completed.png`, and shuts down its own browser/server. The initial browser run exposed terminal cancellation being displayed as pending; the UI now gives terminal state priority and discards responses for an older job generation.

Evidence is retained under `output/r4_continuation_20261008/`: PostgreSQL acceptance/environment, browser acceptance/screenshot, coexistence regression and baseline comparison. Runtime databases, session material and disposable clusters are excluded by a scoped `.gitignore`; the root R3 `.gitignore` is unchanged.

The first final comparison was 656/656 unchanged. The later handoff comparison is 647/656: nine R3 files advanced concurrently, all outside R4 ownership (listed in `protected_check_final.json`). They were not overwritten or reverted. The accepted 13-file foundation remains unchanged. The current chat implemented/reviewed this continuation without spawning agents or changing model/service-tier settings. No commit or push was performed. Local migrations were applied only to the new isolated research SQLite database and disposable test databases.

The expanded existing-runtime regression currently has one failing collateral-assets subcase in `tests_request_routing_status.py` (`operation_incomplete` is present when the test expects it absent). That harness has no R4 runtime modules loaded, no database and no Trading Agents import. Existing source hashes are compared separately. The failure is retained rather than weakening its expected result or changing R3 code.

## Reproduce

From the repository root:

```powershell
.\.venv\Scripts\python.exe scripts\check_r4_persistence.py
node scripts\test_r4_ui.cjs
.\.venv\Scripts\python.exe output\r4_continuation_20261008\check_coexistence.py
```

The first harness requires local PostgreSQL 17 binaries and Docker with the cached `redis:7-alpine` image. The browser harness uses the repository Playwright package and installed Chrome; it needs no downloaded browser or existing browser profile.

To use the isolated synthetic page, run these commands from `backend`. This profile creates only `output/r4_continuation_20261008/local/research.sqlite3`, never the project knowledge database:

```powershell
..\.venv\Scripts\python.exe manage.py migrate --settings=config.settings_research_local --noinput
..\.venv\Scripts\python.exe manage.py createsuperuser --settings=config.settings_research_local
..\.venv\Scripts\python.exe manage.py provision_research_owner YOUR_USERNAME --settings=config.settings_research_local
$env:R4_LOCAL_ENABLED = 'true'
$env:R4_LOCAL_FIXTURES = 'true'
..\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8002 --settings=config.settings_research_local
```

In a separate terminal with the same two fixture flags, run:

```powershell
..\.venv\Scripts\python.exe manage.py research_fixture_worker --watch --settings=config.settings_research_local
```

For dedicated Redis delivery, add `--redis-port YOUR_ISOLATED_PORT --queue-namespace r4:local` to that worker command. It drains the transactional outbox, consumes/reclaims the separate stream and acknowledges delivery after handling; PostgreSQL remains the owner in its test/runtime profile. No main Redis/Celery configuration is reused automatically.

Open `http://127.0.0.1:8002/research` and log in with the user from this isolated database. The fixture accepts only the explicitly declared DEMO/2025 revenue request; arbitrary questions or stock symbols are rejected rather than silently answered with the demo.

## Remaining release work

This batch does not certify all P0–P6 or production readiness. Remaining work includes governed R1/R2 source adapters and full evidence-policy coverage, a separately configured real model adapter with measured usage/cost, production scheduler/capacity/DLQ/retention, holdout/corpus/ACL acceptance, integration into the main chat frontend, current-evidence and directional gates. The first live graph adapter requires the relevant R3 release/data/coverage gate. None of those gates is replaced by synthetic success, and the main R4 catalog remains unavailable.

## Live continuation and rollback checkpoint — 2026-10-08

The user authorized continuing implementation and requested a checkpoint before changes. A source-only checkpoint of 655 files (9,386,256 bytes), hashes and the pre-existing working-tree diff is saved in `output/r4_live_20261008/checkpoint_before/`. It excludes runtime databases and provider credentials. Rollback must restore only continuation-owned changes and refuse concurrent modifications; the R3 shared validator needs a scoped reverse edit, not a whole-file restore.

The collateral regression is repaired in the shared validator by applying the six-row SH01 source-table rule only to relevant matched table claims. Removing a table marker while retaining its scope still enters the strict rule, and source bindings remain required. Unrelated table claims do not hijack a collateral obligation. The shared regression passes 119/119, including five new scope/forgery controls.

The new real-source adapter reads the existing warehouse with `default_transaction_read_only=on`, a five-second statement limit and bounded results. An R1 projection is used only as a candidate index: the consumer independently binds the value to the typed R2 cell, original table row/column, unit, period, scope, source page and immutable original Markdown hash. Previous-period, different-measure, relabelled and coordinated projection/metadata mutations are rejected. Note-table and statement-page formats have separate coordinate readers. Every grant/publication/read reloads source eligibility; a changed policy, revocation, source file, cell or metadata invalidates the previous evidence epoch.

The inventory contains 1,103 active, published, accepted versions, but only one has a recorded official publication date. The initial server source policy pins that SSI annual 2025 version and permits the single internal principal. `internal-restricted` material is rejected for external processing. Missing official dates are not replaced with internal ingestion timestamps. Real source acceptance proves two admitted pieces of evidence: a structured current-year dividends-paid cell and its document excerpt. This is a bounded internal source scope, not acceptance of the entire corpus or graph.

Provider/model selection follows the user's choice: copy the existing Chat provider into a private R4 configuration under `output/r4_live_20261008/local/provider.json`; do not alter `.env` or Trading Agents settings. The selected configuration is B.AI / `qwen3.8-flash`. The adapter makes one request with bounded input/output/deadline, no automatic retries and no provider tools. It supports Chat Completions JSON mode and Responses strict structured output. The model selects evidence IDs; the server produces factual text and exact values from admitted observations. Causal/directional interpretation remains gated. Safe provider receipts persist separately from drafts. Measured provider tokens, when available, are separate from the declared one-internal-credit call debit; provider billing remains unreconciled and is never represented as a zero-price invoice.

The factual pipeline now supports multiple durable retrieval steps followed by one closed-evidence finalization. The opt-in real profile and worker have separate state/auth storage, source policy, cookies and provider configuration. Existing synthetic mode remains separate. A main-Chat research job card is implemented with polling, owner-scoped reload, cancellation and plain-text artifact display, but is not mounted in serving while positive real-model acceptance is unavailable.

**External blocker:** two bounded trial jobs reached the selected provider. It returned HTTP 400 with `insufficient_user_quota`, `balance=0`, and no usage receipt. These jobs are failed; no real research artifact was published. Their unknown attempts each retain one internal credit of pending hold, with no fabricated zero usage or full refund. The first response was retained before adding safe diagnostic extraction for the second. R4 now persists a credential-wide quota circuit breaker; changing only the model cannot bypass it. Further admissions are refused before creating a run or calling the provider. Existing source-authorized artifact reads remain available independently of that provider hold. No additional model request is made until quota is restored or a new user-selected configuration is supplied.

Verification: 117/117 tests pass against isolated real PostgreSQL/Redis (including source/provider doubles and durable live-mode controls); 24 frontend test files pass; frontend type checks and production bundling pass using output-owned build caches. Synthetic browser admission/completion/reload/cancellation passes. The authenticated real-source browser verifies quota notice, disabled admission, direct POST 503, reload and zero new runs/provider calls. These blocked browser checks are not counted as positive research acceptance. The ordinary frontend build first hit an `EPERM` cache-write error; explicit cache/output paths completed without changing shared dependencies. Migrations add only R4 provider receipts and a provider gate; no migration drift remains.

Evidence lives in `output/r4_live_20261008/`: `real_source_acceptance.json`, retained `job-*.json`, `real_job_acceptance.json`, `postgres_acceptance.log`, browser acceptance, frontend checks and source checkpoint. Temporary PostgreSQL, Redis and browser servers are stopped. Main R3 settings/services/source publication are unchanged; only the reviewed shared-validator scope edit is applied.

After quota is restored, reset the R4 gate explicitly and run the bounded positive acceptance again:

```powershell
# From backend; these commands affect only the R4-owned state database.
$env:R4_LIVE_ENABLED = 'true'
..\.venv\Scripts\python.exe manage.py reset_research_provider_gate --settings=config.settings_research_live
```

```powershell
# From the workspace root; at most one provider request in this job.
.\.venv\Scripts\python.exe output\r4_live_20261008\run_live_acceptance.py
```

Then complete positive real-provider cases and independent holdout/cost/latency acceptance before mounting the main-Chat card. Broader sources require source-specific clock and processing-rights review. Graph use requires the relevant R3 release/coverage gate; current evidence and directional output still follow P6.

API implementation references: [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [B.AI API reference](https://docs.b.ai/llmservice/api/). Neither a valid JSON shape nor provider availability establishes factual acceptance.

## Provider-independent continuation — 2026-10-08

The user explicitly deferred provider work and asked to build surrounding workflows with detailed maintenance documentation. The current entry point is `config.settings_research_sources` with `R4_SOURCES_ENABLED=true`. It shares only the R4-owned internal state/source settings, never loads the provider file, and refuses direct model-job admission with `provider_deferred`. Prior failed model jobs and quota holds remain intact. The earlier provider reset/retry instructions above are deferred, not part of this batch.

The new immutable `ResearchPreparation` store (migration 0005, R4 app only) persists source packages separately from research runs/artifacts. Retrieval uses the governed real-source adapter and admission guards; save/read recheck current owner, source/policy epochs, hashes, rights and expiry. Exact source coverage is labelled ready/partial/empty, with all missing roots retained and no findings/model completion implied. Packages expire within 24 hours, have owner/key idempotency and a rolling owner quota. The source-only workflow creates no model run, reservation, step attempt or settlement.

The standalone UI now prepares source packages from explicit question/date selections, displays exact observations with expandable excerpts/provenance, restores packages after reload and offers owner-scoped history for sources and jobs. History has bounded keyset pagination. Job reconnect now returns the last delivered event cursor plus head/has_more, so a backlog over 128 events cannot be skipped, including terminal jobs. JSON schemas cover the added wire shapes.

A fresh source checkpoint is recorded in `output/r4_surrounding_20261008/`. The rollback helper checks all postimages before restoring only this batch's owned source; databases, credentials, earlier checkpoints and R3 work are preserved. This batch makes no R3 shared-validator/source/settings changes. Full maintenance instructions, architecture, API/extension points, isolation, tests and rollback are documented in [R4_MAINTAINER_GUIDE.md](R4_MAINTAINER_GUIDE.md). Final evidence/counts are recorded in this batch's `acceptance_summary.json`.

Final verification: **138/138** isolated PostgreSQL/Redis tests, including owner/key and daily-quota preparation races; **119/119** pure shared Chat/R3 regression tests with six unregistered R4 storage modules safely skipped and zero R4 runtime imports. Fixture browser completion/reload/cancel and real-source browser preparation/replay/reload/history/denied-read clearing pass. Real source acceptance prepares and rereads all five templates: dividends paid, repayments and margin lending are ready; net revenue and total assets remain explicit empty packages. Existing model runs, attempts, reservations, settlements and quota gates are unchanged; provider calls are zero. Worker mode validation now refuses the source profile before recovery/dispatch, so choosing the wrong profile cannot fail old model jobs. Migration 0005 was applied only to R4-owned state and disposable test databases. All test PostgreSQL/Redis/browser services are stopped.
