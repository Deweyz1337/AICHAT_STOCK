# R3 Graph Relations — Readiness Audit and Execution Plan

> Audit started: 2026-09-02; last updated: 2026-09-03  
> Repository baseline: `main` at `e5a85aa`  
> Decision: **R3.0 offline staging is implemented locally; Chat R3 remains disabled.**

## 1. Executive decision

The repository now contains the **R3.0 graph staging foundation**, but it is
not ready to advertise, route to, or serve an R3 answer.

The distinction is important:

- R1 and R2 now provide the shared request, evidence, publication and
  validation boundaries that R3 needs.
- The R3 architecture is specified, and the financial-report corpus contains
  useful relationship evidence.
- Graph contracts, persistence, deterministic candidate extraction, review
  ledgers, completeness records, revocation reconciliation and a fail-closed
  active-release repository now exist offline.
- There is still no active graph release, online traversal adapter, R3
  capability descriptor or relationship obligation compiler in Chat.
- The recovered PostgreSQL 18 local snapshot has been re-audited read-only;
  core integrity has zero hard failures, but identity, temporal and source-
  rights gates keep every staged candidate ineligible.

The safe next move is therefore:

```text
start R3.0 offline/staging work
  -> resolve identity and corpus blockers
  -> build reviewed graph pilot
  -> prove lift over R2
  -> integrate a gated R3 route
  -> enable only after the independent R3 release gate
```

Do not implement R3 by adding relationship keywords to the current router and
calling an LLM. That would reproduce the earlier hardcoded-routing problem and
would create uncited graph claims.

### 1.1 R3.0 implementation checkpoint (2026-09-03)

- Restored corpus: 1,103 active/published/answer-accepted versions, 140,306
  searchable chunks and 140,306 embeddings. Embedding index v4 is staged, not
  active; v3 is failed, so the audit does not claim an active vector index.
- Identity audit: 332 graph-blocked documents across 136 tickers; 283
  inconsistent-tax-code warnings, 53 missing tax codes and 10 placeholders.
- Contracts: eight JSON Schemas for entities, mentions, relation candidates,
  published relations, evidence, traversal requests/traces and releases.
- Storage/lifecycle: additive migrations `0005` through `0008`; pending rows
  cannot be selected by the published repository, and source supersede/delete
  reconciliation appends corrections and tombstones derived relations.
- FPT pilot staging: 25 pending entities, 33 pending candidates, 33 mentions
  and six partial completeness records; zero eligible candidates, published
  relations or graph releases.
- Verification: 674 isolated R1/R2/R3 tests pass with three intentional skips;
  22 PostgreSQL-specific graph tests pass; contract validation, Django checks,
  migration drift and strict snapshot audit pass.

The remaining P0 data gates are not coding defects: official issuer identity,
official source publication/`known_as_of`, full-corpus source-rights mapping and
human candidate/completeness decisions are still required. Until those gates
are satisfied, R3 publication and Chat exposure remain impossible by design.

### 1.2 Diversified data-gate pilot (2026-09-03)

The follow-on pilot manifest covers 15 companies. Deterministic staging created
426 candidates and 51 relation-set coverage records across 11 companies; HPG,
DGC, PNJ and VHC are explicit extraction gaps. The audit generated actionable
queues for 275 identity entities, 27 temporal source versions, 27 rights source
versions, 426 relation candidates and 51 completeness records. No decision was
auto-accepted and zero candidate is eligible.

Migration `0009` adds append-only temporal/rights and completeness review
ledgers. Review commands require a hashed, command-matching evidence artifact;
eligibility is recomputed from the latest decisions and remains fail-closed.
See `R3_DATA_GATE_PILOT_20260903.md` for the queue and gate rules.

## 2. What exists today

### 2.1 Reusable foundation

| Foundation | Current state | R3 consequence |
|---|---|---|
| R1 deterministic structured facts | Implemented with provenance-preserving local projection | R3 must never replace R1 as numeric authority |
| R2 document evidence | Implemented for published chunks, qualitative passages and typed financial tables | R2 is the baseline and evidence source for graph edges |
| Coverage-first router | Implemented for R1/R2 candidates | Can be extended with graph coverage instead of keyword-only routing |
| P0 answer-obligation validator | Implemented and fail-closed | Must gain relationship/entity/validity checks for R3 |
| Evidence receipts | Implemented in the Chat response boundary | Needs a typed/versioned GraphEvidence extension |
| Review and atomic document publication | Implemented | Graph candidates now have separate append-only reviews; immutable graph-release publication remains P1 |
| R1 projection sync after R2 publication | Implemented | Graph publication must not mutate R1 or structured authority |
| R3 architecture | Specified in the GraphRAG ADR and R2/R3 plan | Specifications need a current decision addendum before code defaults are chosen |

The merged baseline passed the local main backend slice (`846` tests, `2`
intentional skips), the broad Chat evaluator (`56/56`) and GitHub frontend and
backend/PostgreSQL checks. These results establish a stable code baseline; they
are not R3 quality evidence.

### 2.2 Runtime placeholders; offline foundation implemented

The code already reserves `R3` in the route and API types, but deliberately
fails closed:

- `ObligationKind` includes `relationship` and `RouteId` includes `R3`;
- `CoverageResolver` returns `runtime_unavailable` for a relationship;
- the executor returns `out_of_scope` for every R3/R4 execution step;
- the frontend accepts an `R3` route label in routing metadata.

The offline R3.0 layer now has graph contracts, models, migrations, staging and
review commands, reconciliation and an active-release-only repository.
However, the active Chat runtime still has these gaps:

- `ObligationCompiler` never emits a relationship obligation;
- the capability catalog has no R3 descriptor;
- the versioned capability descriptor schema does not yet allow `graph` as a
  `source_class`, and the checked-in catalog contains 15 R1, one R2, zero R3
  and two R4 descriptors;
- the graph repository is not exposed through a Chat lookup/traversal port;
- there is deliberately no graph-publish command until identity, time, rights,
  relation review and completeness gates can be proven together;
- there is no R3 evaluator or graph-eligible holdout;
- a regression test explicitly proves that R3/R4 are never selected
  automatically; this guard must stay until a gated R3 integration replaces it
  with positive and negative eligibility tests.

Therefore an `R3` badge in types or UI must not be interpreted as an available
capability.

## 3. Re-audit of earlier problems

| Earlier problem | Status now | Remaining implication |
|---|---|---|
| Concept questions such as “P/E là gì?” were rejected | Resolved by the versioned deterministic education registry | Do not use R3 or an LLM as a glossary fallback |
| Financial questions were classified through narrow cases | Substantially resolved by business concepts, obligation compilation and coverage candidates | R3 must extend the typed compiler, not add a second keyword router |
| Missing R1 facts did not reliably consider R2 | Resolved for document-supported concepts by coverage-first R1/R2 planning | R3 must join the same candidate plan and cannot become a blind “higher R” escalation |
| R1 and R2 could disagree on accepted financial evidence | Resolved locally by materializing R1 only from accepted/published R2 typed cells and shared P0 validation | R3 edges may be derived from R2 evidence but cannot become numeric authority |
| Qualitative questions such as board composition returned no evidence | R2 qualitative routing and retrieval were added; the source corpus contains the evidence | A fresh DB-backed browser test is still required; R3 should add structured relationship retrieval only after its graph is reviewed |
| Document publication was unclear or performed through direct state changes | Review artifacts and `publish_knowledge_version` now enforce separate retrieval and answer acceptance | Graph requires equivalent candidate-review and graph-release commands; direct SQL promotion is forbidden |
| Source links did not work | Still blocked | A safe locator resolver exists, but all 14 registered versions remain `rights_status=pending`, the policy is `compliance_pending`, zero real source links are available, no serving controller is wired and the UI only renders `source_ref` text |
| Local database versus VPS/production was confused | Active handoff settings are local-only | Public/production approval remains separate; no R3 task may silently target archived production/VPS state |
| PostgreSQL versions proliferated | The recovered 1,103-document local restore is verified on PostgreSQL 18/pgvector 0.8.2, while the CI/normative baseline remains PostgreSQL 16/pgvector 0.8.2 | The R3 ADR records PG18 as a restore/local profile only; production/CI stays on the declared baseline until separately migrated |
| Docker/Desktop failures interrupted DB work | Recovered for the current local audit | PostgreSQL on `127.0.0.1:15434` was re-audited; Docker Desktop stability remains an operational concern, not a reason to relax graph gates |
| Validator rejected structured valuation/screener bundle fields | Resolved in `e5a85aa`; regression and evaluator pass | Add equivalent semantic validation for graph predicates, entity scope and temporal validity |

### 3.1 The FPT board question

The source itself is not the blocker. The audited Markdown contains a table in
`FPT__2025-12-31__HN__ANNUAL_AUDITED.md` with seven board members and their
roles. Across the 293-report audited corpus:

- 287 reports contain “Hội đồng quản trị”;
- 231 contain “Ban Tổng Giám đốc”;
- 282 contain “công ty con”;
- 290 contain “bên liên quan”;
- 104 contain “tài sản bảo đảm”.

Today, “Hội đồng quản trị của FPT gồm những ai?” is still an **R2 baseline
question** because R2 can cite the source table. After R3 promotion it may use
R3 when a published graph release has complete, time-valid, cited membership
edges. If graph coverage is missing, the same obligation falls back to R2.

R3 is valuable here for structured and temporal questions, for example:

- who joined or left the board between two reporting periods;
- which people hold roles across several listed companies;
- which subsidiaries are owned directly versus indirectly;
- how an ownership relationship changed over time.

It is not necessary merely to make the existing R2 passage retrievable.

## 4. Blocking issues before an answer-eligible graph

### P0 blockers and current disposition

1. **Current R2 snapshot is freshly verified; temporal eligibility remains blocked.**
   The recovered local PostgreSQL snapshot records 1,103 active/published/
   answer-accepted versions, 140,306 searchable chunks and 140,306 embeddings;
   the strict integrity audit reports zero hard failures.

   This audit must also measure publication timestamp and `known_as_of`
   coverage. The tracked corpus-coverage contract does not currently support
   historical known-as-of claims, and the ORM has no typed publication or
   known-as-of fields. Temporal R3 edges are not answer-eligible until source
   precedence and missing-date behavior are explicit.

2. **Entity identity is still not graph-safe.**
   The full 1,103-document audit now marks 332 documents across 136 tickers as
   graph-blocked: 283 inconsistent-tax-code warnings, 53 missing-tax-code
   warnings and 10 placeholder-tax-code warnings.

   An identity-only defect blocks Graph extraction/publication for the affected
   entity or relation; it must not quarantine an otherwise valid published R2
   document unless a separate source-integrity rule also fails.

3. **The pilot ontology is decided for R3.0.**
   Relation types, entity types, temporal semantics, completeness policy and
   authoritative identity sources must be fixed before extraction. Do not let
   an extraction model invent predicates.

4. **Graph persistence and staging lifecycle exist; publication remains gated.**
   Candidate/published states, source evidence, ACL keys, correction history,
   release records and supersede/delete reconciliation now have additive
   schemas and migrations. Immutable release packaging, atomic activation and
   rollback remain P1 work.

   A reviewed relation-set coverage record is also required for exhaustive
   questions. It must identify subject, predicate, period, expected/extracted
   cardinality, evidence and completeness state. Absence of an edge is not
   proof that a board roster or subsidiary list is complete.

5. **GraphEvidence is now versioned; Chat transport is deferred to P2.**
   `graph_evidence.schema.json` now types relation/release IDs, supporting
   document/chunk evidence, locator, hash and authorization decision. Transport
   through Chat response/SSE/history is intentionally deferred until P2.

6. **R2 source rights and source-link delivery remain incomplete.**
   The checked-in policy covers only 14 versions, all rights-pending, and the
   existing gate recorded zero available real links. Rights, access class,
   retention and takedown ownership must be mapped for the full selected corpus
   before graph publication. R3 also cannot claim citation completeness while
   the safe source route and authorized document/page controller are absent.

7. **R2 public release is not finalized.**
   Existing release documents still require a fresh anti-overlap holdout
   (`Sealed60Z`), owner approvals and operational/security gates. R3 staging may
   proceed locally, but R3 serving cannot use a locally published evaluation
   corpus as public-release authority.

8. **The shared R1/Chat public release is not finalized.**
   The clean runtime remains a freeze/internal candidate with owner, load,
   failure, product-review and production rollback evidence pending. This does
   not block offline R3.0, but it blocks any public R3 serving claim.

9. **The R2 comparison baseline is not frozen for relationship questions.**
   The broad 204-question post-P0 report retained only six `full|conditional`
   answers, and those values were not independently rechecked against the
   primary PDFs in that run. Before measuring R3 lift, create a relationship-
   only R2 baseline with direct-source adjudication; otherwise apparent graph
   gain may merely measure a weak or broken R2 baseline.

### P1 blockers

- no entity/alias gold set or measured resolution threshold;
- no relation extraction gold set or negative examples;
- reviewer commands and append-only correction history exist; a review UI and
  pilot-scale operating workflow do not;
- no immutable graph release manifest and active pointer;
- no one-hop traversal port with ACL/time/fan-out budgets;
- delete/supersede reconciliation exists and is tested; automated lifecycle
  wiring from every source-state transition remains;
- the R3.0 operational runbook exists; graph-specific metrics and online traces
  do not;
- no benchmark deciding whether an LLM extractor adds enough value over
  deterministic table/heading parsers.

### P2 blockers

- no R3 capability descriptor or feature/entitlement gate;
- no relationship intent/obligation compiler;
- no graph coverage probe in the multi-candidate router;
- no R3 execution adapter and R2 fallback behavior;
- no relationship-aware answer-obligation validation;
- no frontend typed graph citation rendering;
- no 300-case graph-eligible holdout, R2 baseline comparison, load/ACL/prompt
  injection matrix or cohort rollback exercise.

## 5. Target R3 architecture

```text
Offline / staging
  published R2 chunks + approved structured identity sources
    -> deterministic section/table extractors
    -> optional bounded LLM candidate extractor
    -> canonical entity resolution
    -> relation candidates
    -> evidence + temporal + ACL validation
    -> human/rule review
    -> immutable graph release
    -> atomic active-graph pointer

Online Chat
  user query
    -> entity resolver + obligation compiler
    -> multi-candidate coverage plan
         R1 structured authority
         R2 document retrieval
         R3 published relationship retrieval
    -> bounded graph expansion (one hop first)
    -> source-chunk evidence admission
    -> relationship-aware P0 validator
    -> cited answer
```

PostgreSQL remains the authoritative document/provenance and initial graph
store. Neo4j is not part of the first implementation.

### 5.1 Required graph records

At minimum:

```text
KnowledgeEntity
  entity_id, entity_type, canonical_name, authority_ref, status

KnowledgeEntityAlias
  entity_id, alias, alias_type, language, source, review_status

KnowledgeEntityMention
  entity/candidate_id, chunk_id, offsets/locator, extraction_version,
  confidence, review_status

KnowledgeRelationCandidate
  subject, predicate, object, valid_from/to, known_as_of,
  reporting_period, role/directness/ownership/voting-right attributes,
  extraction_method/version, confidence, review_status, tenant/corpus scope

KnowledgeRelation
  immutable published relation identity; subject/predicate/object;
  valid_from/to and reporting period; extraction/quality/review state;
  tenant, corpus, access-policy and current-eligibility scope

KnowledgeRelationEvidence
  relation_id, document_version_id, chunk_id, page/section/table locator,
  evidence hash, ACL/policy snapshot and current revocation reference

KnowledgeRelationSetCoverage
  subject, predicate, period/scope, expected and extracted cardinality,
  completeness state, review/evidence references

KnowledgeGraphRelease
  corpus/index/schema/extractor versions, counts, checksums, evaluation,
  state=building|staged|active|retired|failed
```

Chat state must not have cross-database foreign keys to these tables. Chat
stores immutable evidence/release references in its own trace.

The serving repository must recheck current ACL/tombstone eligibility on every
hop; an old policy snapshot is audit evidence, not authorization after
revocation.

## 6. Routing and fallback semantics

The routes are capability/evidence classes, not difficulty levels. There is no
general rule “R1 fails, then call R2, then R3, then R4”.

For each compiled obligation the router should create eligible candidates:

| Obligation | Primary candidates |
|---|---|
| Exact financial number or deterministic calculation | R1 |
| Explanation/table/passage in a filing | R2 |
| Published entity relationship or bounded relationship traversal | R3 plus R2 baseline |
| Mixed number + explanation + relationship | Composed R1 + R2 + R3 plan |
| Multi-step current/deep research | R4 only when explicitly supported and admitted |

R3 selection requires all of the following:

- an active graph release compatible with the active corpus snapshot;
- resolved entities and an allowlisted predicate/query family;
- answer-eligible edges with accessible supporting chunks;
- validity covering the requested `as_of`/reporting period;
- traversal and latency budget available.

If any condition fails, the router may select R2 for the **same relationship
obligation** only when R2 has eligible document evidence. It returns
`insufficient` otherwise. It must not jump to R4 simply because data is
missing, and it must not present an R2 passage as an R3 result.

This is a target behavior, not something the current planner can already do.
Today it selects one maximum-scoring candidate and emits one step per
obligation; the executor also collapses a plan containing R2 into a special R2
branch. R3 integration therefore requires:

- a conditional per-obligation plan that retains both R3 and R2 candidates;
- explicit fallback classes: graph coverage miss, release mismatch or bounded
  availability/timeout may fall back; ACL denial, invalid input, identity
  ambiguity or policy rejection must not be bypassed through R2;
- an attempt trace that records both the rejected/failed R3 candidate and the
  selected R2 evidence without presenting R2 as R3;
- a deterministic multi-step result merger for mixed R1+R2+R3 plans, including
  dependencies, claim/evidence deduplication, ordering, partial-state rules,
  cancellation and budgets;
- one authoritative admission/execution plan, or a signed/versioned admission
  intent that is revalidated against tenant, ACL and active graph release at
  execution. The current global admission planner and repository-aware worker
  planner must not silently make different routing decisions.

## 7. Implementation plan

### P0 / R3.0 — Foundation, no Chat serving

1. Recover the local PostgreSQL/Docker stack and run a read-only snapshot:
   document/version/chunk/embedding counts, active/published/accepted states,
   active index, provenance failures, publication/known-as-of coverage and R1
   projection parity.
2. Re-run the corpus audit against all 1,103 documents with a graph-identity
   report; mark unresolved entities/candidates graph-ineligible without changing
   valid R2 document publication.
3. Add an ADR addendum that closes:
   - PostgreSQL 18 restore-profile versus PostgreSQL 16 baseline policy;
   - canonical entity authorities and alias review;
   - first relation allowlist;
   - temporal/open-ended edge rules;
   - private/public ACL and source-rights policy;
   - extraction provider/data policy;
   - graph depth and resource-budget benchmark procedure.
4. Add JSON Schemas for entity, mention, candidate relation, published
   relation, GraphEvidence, traversal request/trace and graph release manifest.
5. Add graph models/migrations and database constraints. Candidate/unreviewed
   rows must be impossible to select through the published repository.
6. Add the minimum offline R3.0 pipeline: deterministic mention extraction,
   typed entity resolution, relation-candidate creation, reviewer decisions and
   correction history. Keep graph publication and Chat serving disabled.
7. Add relation-set coverage/completeness records for roster/list predicates.
8. Add fresh migration, existing-database migration and rollback tests.
9. Add delete/supersede propagation design and tests before any graph release.

**P0 exit:** schemas and the minimum offline candidate/review pipeline exist;
zero R3 capability is exposed; unresolved identity cannot produce an eligible
candidate or published edge.

### P1 / R3.1 — Reviewed one-hop pilot

Start with two evidence-rich, user-visible families:

1. governance:
   `HAS_BOARD_MEMBER`, `HAS_EXECUTIVE` with role and validity;
2. corporate structure:
   `HAS_SUBSIDIARY`, `HAS_ASSOCIATE` with direct/indirect scope, ownership and
   voting rights where explicitly stated.

Defer `RELATED_PARTY`, collateral/exposure and inferred control until identity
and temporal rules are proven; those relations are more ambiguous and can
easily create misleading edges.

Tasks:

1. Expand and evaluate the P0 deterministic extractors across the diversified
   pilot and relation gold set.
2. If required, evaluate an LLM only as a candidate extractor using a closed
   predicate schema and evidence spans. LLM output never publishes directly.
3. Create a diversified pilot across sectors and issuers rather than repeating
   FPT/ACB fixtures.
4. Build entity/alias and relation gold sets with hard negatives, duplicate
   names, role changes, restatements and missing dates.
5. Exercise reviewer decisions/correction history at pilot scale and implement
   immutable graph release packaging plus atomic activation/rollback.
6. Implement exact entity lookup and one-hop traversal with server-enforced
   node/edge/time limits and ACL checks at every hop.
7. Return every graph candidate with the supporting R2 chunk/page/section.
8. Freeze and direct-source-adjudicate the relationship-only R2 baseline.
9. Evaluate R3 and the frozen R2-only baseline on the same relationship
   questions.

**P1 exit:** a staged graph release answers the pilot set through an internal
retrieval command/API, with no uncited edge, no unresolved entity and no
cross-tenant leak.

### P2 / R3.2 — Gated Chat integration and promotion

1. Add a gated `relationship_lookup` capability descriptor with
   `release_train=R3`; add `graph` to the descriptor contract and keep the
   runtime/checked-in catalogs in parity. Do not mark it enabled by default.
2. Add an `AI_CHAT_R3_GRAPH_ENABLED` kill switch, plan/cohort entitlements,
   fail-closed readiness checks and graph repository wiring in the composition
   root. Admission must explicitly recognize the gated R3 policy rather than
   inheriting the R2-only hardcoding.
3. Replace string/ticker-only relationship operands with typed resolved
   entities containing canonical ID, entity type, aliases/ambiguity state and
   graph-release binding. Extend the obligation compiler with typed
   relationship intents and required operands. Do not use a bare “contains
   HĐQT/công ty con” decision, and keep non-entity phrases such as “mối quan hệ
   giữa ROE và tăng trưởng” outside GraphRAG.
4. Add graph coverage/version compatibility to `CoverageResolver` and include
   both R3 and R2 candidates where appropriate.
5. Generalize execution into conditional per-obligation steps, including
   eligible R3-to-R2 fallback and deterministic merge of mixed R1+R2+R3
   results. Preserve all attempt, degradation and evidence traces.
6. Make admission and execution share one authoritative plan or revalidate a
   signed/versioned admission intent, including graph-release changes between
   admission and worker execution.
7. Implement the graph retrieval port/adapter and deterministic one-hop answer
   renderer; use bounded synthesis only under an independently approved model
   policy.
8. Extend P0 validation with predicate, subject/object entity, requested
   period, edge validity, evidence completeness and result-completeness checks.
9. Replace arbitrary evidence objects with a backward-compatible,
   discriminated/versioned evidence union across response, SSE terminal event,
   persistence, history and replay. Define redaction and size limits and wire
   typed graph citations into the frontend, including safe source links,
   validity/release display and route composition such as `R2+R3`.
10. Update the capability mapping so `relationship_lookup` cannot fall back to
   an R1 badge when routing metadata is absent, and test inaccessible/revoked
   citations.
11. Update the normative route-economics, SLO/capacity, eval-manifest and
   governance artifacts with R3 owner, retention/correction, hard-zero,
   shedding and kill-switch policy; add cross-manifest completeness tests.
12. Add telemetry by predicate, entity-resolution state, graph release, route,
   fallback reason, latency, fan-out and answer state.
13. Run the independent R3 release gate and enable only for a controlled cohort
   with an atomic graph disable/rollback path.

**P2 exit:** Chat can choose R3 automatically only for an eligible relationship
obligation; graph failure safely selects R2 or returns insufficient without
changing structured financial authority.

## 8. Model and indexing decision

R3 does not imply that every R3 request calls Claude, GPT or another LLM.

- **Online graph retrieval** should initially be deterministic PostgreSQL
  lookup/traversal and can run with zero LLM calls.
- **R2 BGE-M3 embeddings** remain the chunk/query seed retrieval index. Graph
  nodes and edges do not need a second vector index for the first pilot.
- **Offline extraction** should prefer deterministic table/section parsers.
  An LLM may produce relation candidates only after an extraction bake-off.
- Any external model must pass source-rights, privacy, region, retention and
  cost policy before document text is sent to it.
- The extractor name, exact model/revision, prompt/schema version and evidence
  span must be stored. Changing any of them creates a new graph release.
- A stronger synthesizer cannot compensate for poor entity resolution or an
  uncited edge.

Do not select an extraction model by preference. Compare deterministic-only,
local-model and approved API candidates on the same relation gold set, measuring
precision/recall, temporal accuracy, evidence-span accuracy, review workload,
latency and cost.

## 9. Required tests and release evidence

### Unit and contract

- graph schemas reject unknown predicates and invalid temporal intervals;
- aliases normalize without merging distinct legal entities;
- unreviewed/candidate edges cannot enter the published repository;
- an edge cannot exist without at least one eligible evidence record;
- exhaustive roster/list answers require an accepted relation-set completeness
  record; a missing edge alone is never a complete negative;
- graph release and active pointer are immutable/atomic;
- GraphEvidence serialization never exposes raw object paths or internal
  authorization context.

### Ingestion and lifecycle

- idempotent extraction/retry;
- duplicate names and entity conflicts;
- effective-date changes and open-ended roles;
- source supersede/delete removes the derived edge from serving;
- parser/extractor version change creates a side-by-side release;
- backup, restore and migration rollback.

### Retrieval and Chat

- exact one-hop, supported two-hop only if separately approved;
- cycles, high fan-out and timeout budgets;
- graph unavailable/incompatible/empty -> eligible R2 fallback;
- ACL denial, invalid request, ambiguous entity or policy rejection -> no
  fallback that bypasses the original denial;
- R2 empty too -> `insufficient`, not R4 and not fabricated output;
- mixed R1+R2+R3 obligations preserve all operands and citations;
- admission versus execution graph-release changes are revalidated and traced;
- response/SSE/history/replay round-trip the same versioned GraphEvidence;
- follow-up entity/period binding and ticker switch;
- locale/no-diacritic aliases.

### Security and adversarial

- cross-tenant and denied-source leakage = 0;
- ACL is checked before seed selection and at every hop;
- inaccessible neighbor counts do not leak graph existence;
- prompt-like instructions in source documents remain untrusted data;
- source link forced browsing and revoked/tombstoned citations fail closed.

### Promotion gate

Use the normative target already recorded in `BIG_REFACTOR.md`:

- at least 300 graph-eligible holdout cases;
- absolute accepted-useful lift over R2-only of at least 5 percentage points,
  with the 95% confidence-interval lower bound above zero;
- citation precision non-regression within 1 percentage point;
- zero entity/period and ACL hard failures;
- incremental cost per useful answer no more than 125% of R2 baseline, unless
  an explicit ROI exception is approved.

If this gate fails, the graph stays disabled and R2 remains the serving route.

## 10. Suggested commit sequence

Keep implementation reviewable and rollback-safe:

1. `docs(r3): close graph pilot architecture decisions`
2. `feat(ai-knowledge): add graph contracts and staging models`
3. `feat(ai-knowledge): add entity resolution and relation candidates`
4. `feat(ai-knowledge): add graph review and release lifecycle`
5. `feat(ai-knowledge): add bounded graph retrieval pilot`
6. `feat(ai-chat): add conditional relationship planning and validation`
7. `feat(ai-chat): version graph evidence across API SSE and history`
8. `feat(frontend): render R3 routing and graph citations`
9. `test(r3): add holdout evaluator manifests and release gate`

Do not combine schema, extraction, routing and enablement in one commit.

## 11. Immediate next action

Proceed with **P0/R3.0 only**:

1. recover and audit the current local 1,103-document R2 snapshot;
2. generate the full graph-identity conflict report;
3. write the ADR addendum and graph JSON Schemas;
4. add staging models/migrations with feature exposure still disabled.

The first coding milestone is complete when graph candidates can be built and
reviewed offline while every Chat request still behaves exactly as the current
R1/R2 system.

## 12. Normative references

- [`AI_CHAT_HANDOFF.md`](../../../AI_CHAT_HANDOFF.md)
- [`BIG_REFACTOR.md`](../BIG_REFACTOR.md)
- [`R2_R3_IMPLEMENTATION_PLAN.md`](R2_R3_IMPLEMENTATION_PLAN.md)
- [`AI_CHAT_GRAPH_RAG_ARCHITECTURE_DECISIONS.md`](../../GRAPH_RAG/AI_CHAT_GRAPH_RAG_ARCHITECTURE_DECISIONS.md)
- [`R2_SEALED60Y_RELEASE_REVIEW_20260726.md`](R2_SEALED60Y_RELEASE_REVIEW_20260726.md)
- [`R1_IMPLEMENTATION_PLAN.md`](R1_IMPLEMENTATION_PLAN.md)
- [`R2_SOURCE_LINK_ACL_GATE_20260721.md`](R2_SOURCE_LINK_ACL_GATE_20260721.md)
- [`R2_FINANCIAL_CELL_EVIDENCE_EXECUTION_20260723.md`](R2_FINANCIAL_CELL_EVIDENCE_EXECUTION_20260723.md)
- [`R2_FINANCIAL_NOTE_TABLE_RETRIEVAL_20260723.md`](R2_FINANCIAL_NOTE_TABLE_RETRIEVAL_20260723.md)
- [`local_r1_r2_finance_catalog_20260831.md`](../../../evaluation/reports/local_r1_r2_finance_catalog_20260831.md)
