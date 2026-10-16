# Chat R1–R4: reproducible offline candidate

16/10/2026. This profile verifies source wiring and local behavior without
enabling real providers, live sources or the historical G2 runtime.

Use the guarded repository runner
[`scripts/run_chat_integration_offline.py`](../../../scripts/run_chat_integration_offline.py)
with `config.settings_chat_integration_offline`. It must select that module
before importing Django or the `config` package: the historical package
initializer defaults Celery to the main settings when no module is selected.
The standalone profile itself consists only of literal settings; it imports no
other profile, reads no environment or credentials, and creates no files.

From the repository root, run these bounded checks with the local Python environment:

```powershell
.venv/Scripts/python.exe -B scripts/run_chat_integration_offline.py --verify-guards
.venv/Scripts/python.exe -B scripts/run_chat_integration_offline.py test ai_chat.tests_integration_offline_profile --noinput
.venv/Scripts/python.exe -B scripts/run_chat_integration_offline.py --profile complex test ai_chat.tests_turn_validation_scope ai_chat.tests_complex_chat_integration --noinput
```

The `complex` test profile is fixture-only and explicitly enables R4 for its
tests. The default `integration` profile keeps R4 disabled. The Python-process
guard is not an operating-system sandbox; it allows only the newly owned
stdlib socket pair needed by Windows asyncio, while denying service connections.

| Data boundary | Profile setting |
|---|---|
| Chat/auth state and local R1 financial projection | SQLite `default`, `:memory:` |
| R2 document/chunk and R3 graph records | Separate SQLite `knowledge`, `:memory:` |
| Knowledge router | `ai_knowledge.db_router.AIKnowledgeDatabaseRouter` |
| R1 and R4 financial reads | `default` |
| R2, R3 and R4 document/graph reads | `knowledge` |
| Shared source corpus | `chat-integration-offline-fixture-v1` |

Issuer discovery reads knowledge documents through the knowledge alias while
financial facts remain on the financial alias. Tests seed a document-only
issuer in `knowledge` to prove discovery works without a projected fact, and
exclude documents from another tenant or corpus.

R4 remains OFF, including its worker and manual-worker flags. An individual
test can enable R4 with explicitly injected fixture source authority and
composition. Chat owner `user:N` remains the owner of admission, history and
grants. Reading public fixture sources requires an explicit current policy
mapping to source tenant `public`, the fixture corpus, source-read permission
and an independently current authorization epoch. Missing mapping or a
different owner denies source access. Source-read permission alone grants no
publication, persistence, display or external-processing rights.

The whole-turn budget for this profile is zero semantic-planner calls on R1–R3
and at most one composition dispatch on an explicitly enabled fixture R4 turn.
R4 API admission selects its executor before the ordinary Chat service and
uses direct source ports. The legacy optional semantic planner remains a
separate live-configuration blocker: enabling it is not certified by these
offline checks and does not establish compliance with R1's zero-call catalog.

The profile disables G2 snapshots and auxiliary ports, live CLAW fallback,
automatic projection synchronization, hybrid retrieval, runtime raw-table
fallback and the semantic model planner. Its R4 model configuration is empty;
legacy research/workspace features are disabled. Normal operation with those
gates OFF must not load historical helpers or evidence from `output/r3_*`.
The guarded runner independently blocks external network access, provider
transports, unintended subprocesses, main settings/dotenv and secret reads.
Settings flags by themselves are not a network sandbox.

Run `ai_chat.tests_integration_offline_profile` for the declarative profile,
actual factory/database aliases, issuer discovery and explicit R4 mapping
checks. Its separately injected R4 core test verifies one composition dispatch
and zero semantic-planner calls; it does not claim to exercise API admission.
Fixture composition intentionally returns `review_required` without published
claims while preserving the source evidence and fixture label. Existing
complex Chat integration tests cover admission, owner isolation, idempotency,
history, cancellation and late-result fences.
The four database fixture tests apply only to this dedicated profile; other
settings explicitly skip them and do not request its database aliases. The
profile's literal-definition check remains runnable under other settings.

Frontend compatibility tests live in
`frontend/tests/chatIntegrationCompatibility.test.ts`: execution metadata must
be valid before deriving fallback route labels, and document/version/raw
locator fields must preserve distinct citation identities. The create-retry
test explicitly handles session-health bootstrap before counting turn POST
attempts, allowing an independent standalone run.

The historical G2 adapters remain optional, default-off code. Their exact
helper/manifest/receipt bundles under `output/r3_*` are not part of the
reproducible offline candidate. Enabling those adapters requires the separately
reviewed, hash-pinned bundle; a clean clone or passing fixture test does not
prove that it exists. Preserve fail-closed hash, identity, clock, authority,
scope and citation checks. Do not replace Expected values or source pins merely
to pass a test.
The selected commit also defers the unverified CN04, TS04 and G2 financial
source-bundle test files and the related snapshot-import command delta. Their
local files and baseline evidence remain available. These tests are NOT_RUN,
and the broad PostgreSQL/Redis CI suite is not covered by the bounded runner.

The scoped integration fixes also prevent registered metric names such as
“hao mòn lũy kế” from being mistaken for a year-to-date request. A separate
explicit YTD phrase still retains its period semantics. Historical selectors
for TC05, QT07, FTEL20 and other G2 sources run only within their enabled scope;
positive source and citation checks remain in place.

The optional LQ01 successor is preparation-only. Its request-scoped validation
reuse keeps live content hashes, request boundaries and the original full
validator on cache misses; it is not a process-wide path/mtime cache. The
main profile does not activate that historical runtime. Historical LQ01 still
failed after 326.674718 seconds (45-second worker timeout; inner worker cause
unknown). PT03 completed after 186.127623 seconds and still failed the
180-second UI budget. Available PT03 evidence has no usable phase timings,
so no specific PT03 performance fix or new UI acceptance is claimed.

These checks are offline implementation evidence. SQLite fixture tables omit
PostgreSQL-specific migration/constraint behavior, and in-memory aliases do
not prove native concurrency or native search. Fixture/UI mocks do not prove
actual LQ01/PT03 completion within the unchanged 180-second UI budget, live
source acceptance, real model quality, usage or cost. FULL 4h30 and release
remain separate gates. The [R4 implementation contract](R4_COMPLEX_CHAT_CONTRACT.md)
continues to require one ChatTurn, bounded direct source access and at most one
whole-turn composition dispatch, with current source/owner rights checks.

The timeout follow-up adds an independent request-validation scope in the
prepared LQ01 child worker. A service ContextVar does not cross a subprocess;
without this child scope, its repeated profile lookups still run the complete
validator. The pinned original worker body is retained in a code-only test
fixture and compiled with synthetic dependencies. Tests compare the original
and wrapped outputs, require a cold cache for each new request, and verify
source mutation/removal and revoked authorization still refuse before a
synthetic Native dispatch. This demonstrates removal of redundant validation
in the synthetic worker, not the cause or duration of the historical timeout.

Use a fresh output directory to prepare the optional timed LQ01 successor:

```powershell
.venv/Scripts/python.exe -B scripts/prepare_lq01_validation_successor.py --phase-timing --target output/chat_integration_p1_p2_20261016/lq_pt_runtime/timing_successor_new
.venv/Scripts/python.exe -B scripts/run_chat_integration_offline.py test ai_chat.tests_lq_worker_scope ai_chat.tests_g2_phase_timing ai_chat.tests_g2_latency_regression --noinput
```

Preparation only copies and patches exact pinned code; it does not load the
application, sources or Native entrypoint. Existing Native authorization and
candidate pins are not updated to authorize the derivative. No service is
activated by these commands. Existing output directories are never overwritten.

Timing uses monotonic durations and immediately flushed `G2_PHASE_V1` stderr
events. It records fixed phase names, generated random trace IDs and bounded
numeric/status fields. It does not record request text, source content, paths,
request hashes or exception messages. A parent session and each child get
separate traces; concurrent sessions do not share their event state. The
subprocess wrapper preserves the original result, exception and timeout and
parses only the bounded protocol from partial stderr on timeout. It accepts
both bytes and text, which differ across Python/platform subprocess paths.

Spans distinguish imports, request selection/read, profile hashing and full
validation, snapshot/storage authorization, Native gate and input preparation,
Native process wait, output validation/archive and final projection. Parent
service/repository spans locate work outside the worker deadline. Phase times
are inclusive and can overlap; do not sum nested spans into total latency.
`complete` means a balanced telemetry lifecycle, including error exits, not
Native, source or UI acceptance. A 128-event/64-KiB trace limit, malformed or
oversized stderr, or a failed telemetry sink is explicitly incomplete/invalid;
it cannot establish that an unobserved phase did not run.

The historical LQ01 Native subprocess has a separately authorized inner
timeout inside the outer 45-second worker. The permitted inner range is
15–300 seconds; its exact historical value was not recovered from the allowed
evidence. An outer timeout does not prove the inner Native process timed out,
terminated, or persisted a final receipt. The follow-up preserves all timeout
values and does not certify descendant-process cleanup.

The PT03 follow-up prepares a separate successor from the exact historical
p216 repository, p219 service and combined worker. Run the static builder with
`.venv/Scripts/python.exe -B scripts/prepare_pt03_timing_successor.py`.
It writes a fresh numbered directory beneath
`output/lq_pt_timeout_offline_20261016`; it never imports or runs the application.
The preparation requires the recorded historical code files and refuses a
missing or changed pin. Its generated provenance lists every derivative hash.

The prepared PT03 runtime selects its derivative worker only with the explicit
`AI_CHAT_G2_PT03_PHASE_TIMING=1` environment flag. Default dispatch retains the
original worker. Timing dispatch verifies both the original worker and the
separately pinned derivative, and retains the stage/core/source checks and
45-second worker timeout. Preparing this bundle does not authorize activation
or establish completion within the unchanged 180-second UI budget.

Timing dispatch also uses a separate bootstrap derived from the pinned
original. After the original worker/stage byte checks and a pinned helper
load, `source_bundle_validation` covers settings, core and stage preparation
before `runpy` starts the worker. The original bootstrap and its default
dispatch remain unchanged. The bootstrap and worker share one canonical
timing module so their span IDs remain continuous. Interpreter startup and
the small prelude before the first timing event remain outside this span.

Static inspection also found that PT03's Python trace callback resolved the
filename before filtering the two verifier functions. The prepared successor
filters function names first and avoids filesystem work for irrelevant trace
events. It still checks the resolved origin for relevant call, return and
exception events and preserves the bounded diagnostic fields, previous-tracer
bypass and restoration. The generated synthetic probe extracts only the exact
pinned callback and compares it with the derivative on owned fixture modules.
Reduced path-resolution calls demonstrate removed instrumentation overhead;
they do not establish how much this contributed to the historical 186.127623
seconds. Actual LQ01/PT03 latency and final acceptance remain unproven.
