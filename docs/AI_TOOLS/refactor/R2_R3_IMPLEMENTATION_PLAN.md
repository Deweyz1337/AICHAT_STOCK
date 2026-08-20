# R2–R3 Implementation Plan — Markdown-first Hybrid RAG and Graph-ready Knowledge

> Status: `PLANNING / IMPLEMENTATION NOT STARTED / CAPABILITIES GATED`
>
> Normative parent: [`BIG_REFACTOR.md`](../BIG_REFACTOR.md)
>
> Scope decision: the initial corpus is supplied as preprocessed Markdown. OCR,
> PDF layout recovery and image extraction are **out of scope for the initial
> R2–R3 train**. A later PDF/OCR adapter may be added through an ADR without
> changing the canonical document, chunk, evidence or graph contracts.

## 1. Outcome and release boundary

R2 and R3 share one versioned ingestion foundation but are promoted separately:

```text
prepared Markdown
  -> validate/clean/normalize/metadata/chunk/provenance
       |-> FTS + embedding + vector index       -> R2 Document RAG
       `-> entity/relation candidates + resolve -> R3 graph staging/pilot
```

- **R2 serves first:** hybrid FTS/vector retrieval with document citations.
- **R3 is graph-ready from ingestion day one:** entity mentions and relation
  candidates may be created in staging, but no graph claim or traversal is
  exposed until the R3 promotion gate passes.
- R1 remains independent and must not import ingestion, embedding or graph
  runtime code.
- Trading Agents remains a separate workload and is not the owner or execution
  path of the knowledge system.

## 2. Explicit non-goals

- No OCR or raw-PDF parsing in the first implementation.
- No user-supplied arbitrary upload/import capability.
- No ingest-everything objective.
- No Neo4j/AGE in R2/R3 Phase 1; PostgreSQL is the baseline.
- No unbounded graph traversal or autonomous multi-agent research.
- No graph edge built from a Chat/RAG answer. Graph candidates come from the
  normalized source document/chunk or an approved structured authority.
- No replacement of CLAW structured financial authority with document or graph
  inference.
- No public capability enablement before corpus rights, ACL, retrieval,
  citation, economics and human-review gates pass.

## 3. Decisions already fixed by the parent spec

| Decision | R2–R3 target |
|---|---|
| Input for initial train | Prepared UTF-8 Markdown with auditable source metadata |
| Production knowledge storage | Separate PostgreSQL 16 knowledge database with pinned `pgvector` |
| Development storage | Local database/filesystem permitted only for isolated development |
| Object storage | Versioned `ObjectStore` port; S3-compatible production target |
| Retrieval | Hybrid metadata + PostgreSQL FTS + vector; graph is another bounded retrieval channel |
| Citation | Claim → chunk → document version → page/section/table/source |
| Point in time | `known_as_of`, publication time and version precedence are mandatory for temporal claims |
| ACL | Server-side tenant predicates; RLS defense-in-depth for tenant-private knowledge |
| Runtime | Ingestion/embedding/extraction workers are separate from Chat ASGI |
| Graph store | PostgreSQL canonical node/edge/evidence tables first |
| Enablement | R2 and R3 descriptors stay `gated` until their independent DoD passes |
| Schema tooling | DRF/JSON Schema/standard Python types; no new Core Pydantic dependency without ADR |

## 4. Decisions that must be closed before implementation

| ID | Decision | Required evidence / owner |
|---|---|---|
| R23-D01 | Pilot corpus scope: tickers, periods, document types, languages | Product + Data corpus registry |
| R23-D02 | Source rights, retention, takedown and public/private classification | Compliance/Data approval |
| R23-D03 | Canonical Markdown conventions for headings, tables, notes and page markers | Parser fixture review |
| R23-D04 | Production object store and knowledge DB deployment topology | Ops ADR + backup/restore rehearsal plan |
| R23-D05 | Chunking candidates and table-preservation strategy | Retrieval bake-off |
| R23-D06 | Embedding candidates, revision, dimensions and distance metric | Vietnamese-finance benchmark; do not freeze by preference |
| R23-D07 | Optional reranker and its latency/cost ceiling | Incremental retrieval evaluation |
| R23-D08 | Entity ID/alias authority and manual-review workflow | Data/Compliance decision |
| R23-D09 | Relation types allowed in the R3 pilot | Product/Data query-demand evidence |
| R23-D10 | R2 synthesis provider/data policy or extractive-only initial release | Tech/Compliance/Finance |

Any changed decision requires an ADR containing rationale, blast radius,
effective index version and rollback plan.

## 5. Canonical contracts

### 5.1 Document version

Minimum fields:

```text
document_id, document_version_id, corpus_id, tenant_id, visibility
source_type, source_name, source_uri/object_key, source_rights
ticker/entity_scope, document_type, reporting_period, publication_date
known_as_of, language, content_hash, parser_version, normalizer_version
status, supersedes_version_id, created_at, published_at, deleted_at
```

Allowed lifecycle:

```text
received -> quarantined -> validated_source -> normalized -> indexed_staging
         -> automated_validated -> review_required | published | failed
published -> superseded | deleted
```

The Markdown-first source skips OCR but does not skip quarantine, format/hash
validation, metadata validation, normalization, staging, publication or delete
propagation.

### 5.2 Chunk and citation

```text
chunk_id, document_version_id, ordinal, heading_path
page_hint, section_anchor, table_anchor, character_start/end
chunk_text, chunk_hash, token_count, language
acl_classification, embedding_index_version, published_status
```

`page_hint` may be absent when a prepared Markdown file has no reliable page
mapping. In that case, section/table anchors are mandatory and the UI must not
invent a page number. The later PDF adapter may enrich the same document version
with verified page anchors.

### 5.3 Graph-ready records

```text
entity_id, entity_type, canonical_name, aliases, authority_ref
mention_id, entity_id/candidate_id, chunk_id, offsets, confidence
edge_candidate_id, subject, predicate, object, chunk_id
valid_from, valid_to, known_as_of, extraction_method/version
confidence, review_status, acl_classification
```

Every published node/edge used for a material answer must resolve to at least
one published evidence chunk. `candidate` and `unreviewed` edges are never
eligible for public answer claims.

## 6. Shared ingestion architecture

```mermaid
flowchart TD
    MD["Prepared Markdown"] --> Q["Quarantine + MIME/size/hash validation"]
    Q --> V["Markdown structure and metadata validation"]
    V --> N["Clean + canonical normalization"]
    N --> C["Section/table-aware chunking"]
    C --> P["Chunk → document → source provenance"]

    P --> FTS["PostgreSQL FTS staging"]
    P --> E["Embedding worker"]
    E --> VS["pgvector staging"]

    P --> XM["Entity mention extraction"]
    XM --> ER["Entity resolution"]
    ER --> RC["Relation candidates"]
    RC --> GS["Graph staging"]

    FTS --> RV["R2 retrieval validation"]
    VS --> RV
    GS --> GV["R3 graph validation"]
    RV --> IP["Atomic index publish"]
    GV -. "independent R3 gate" .-> GP["Graph publish"]
```

Pipeline invariants:

- Idempotency key: `content_hash + parser_version + normalizer_version`.
- A failed or partial run cannot mutate the active index.
- Index publication is atomic and keeps a rollback version.
- Document supersede/delete propagates to FTS, vector, cache, mentions and graph
  evidence eligibility.
- Retrieved text is untrusted content and cannot override system/tool policy.

## 7. Work breakdown structure

### R2.0 — Decision and fixture readiness

1. Approve R23-D01 through R23-D10 or mark an explicit deferred default.
2. Create corpus registry and rights/ACL matrix.
3. Define Markdown conventions and rejection rules.
4. Audit the first supplied financial-report files without indexing them.
5. Produce accepted/rejected/needs-repair results with reproducible hashes.

Exit evidence: signed scope, corpus registry, document contract and pilot audit.

**Implementation status (2026-07-20): local fixture gate passed.** The tracked
validator `scripts/validate_r2_corpus.py` and its four unit tests validate the
external VN100 package without importing the Chat/R1 runtime. The package now
contains 293 Markdown documents, root-relative manifest paths, 300 checksums,
7 explicit missing targets, 10 exclusions and zero quarantine rows. The pilot
registry covers 19 sector groups; 8 fixtures are explicitly accepted and
source-verified on sampled cover/core-statement pages. The generated
`validation_report.json` has zero errors. Twenty-five warnings remain
intentional: 24 documents lack tax-code metadata (ticker-only R2 is allowed;
Graph entity resolution remains gated) and the FPT 2025 source PDF is absent.

This closes the **local data/fixture portion** of R2.0. It does not close
rights/ACL/publication metadata, full numerical transcription audit, or the
production release gate. Those remain prerequisites for serving the corpus.

### R2.1 — Knowledge persistence and process boundary

1. Create an isolated `ai_knowledge` app/profile and forbidden-import rules.
2. Define knowledge DB migrations and repository ports.
3. Provision a development PostgreSQL 16 + pinned `pgvector` environment.
4. Implement versioned object-store and local-development adapters.
5. Add backup/restore, connection-budget and migration rollback tests.

The existing VPS currently runs PostgreSQL 14; it is not the production R2
knowledge target. Do not modify the CLAW/business database into an implicit
knowledge store.

#### R2.1 mandatory implementation rules

- Lifecycle is an explicit state machine, not an unconstrained status column:
  `received -> validating -> normalized -> chunked -> staged -> published`,
  with typed terminal/side states `rejected`, `failed`, `quarantined`,
  `superseded` and `deleted`. Invalid transitions fail closed.
- Document versions are immutable. Corrections create a new version; they never
  overwrite content, provenance or transformation metadata of a published
  version.
- Publish is atomic: active-version switching, old-version supersession and
  chunk search eligibility change in one database transaction.
- Parser, normalizer and chunker versions are persisted on every document
  version. A transformation change creates a new generation; it is never mixed
  silently into an existing index.
- R2 persistence must not import `ai_chat` or CLAW query implementations. R1
  consumes future R2 evidence only through an application port.

Acceptance is intentionally split into three independent gates:

| Gate | Meaning | May be used for |
|---|---|---|
| `mechanically_valid` | Encoding, metadata, filename, page markers and hashes pass | Staging and repair workflows |
| `retrieval_accepted` | Source-backed sample and retrieval-fixture review pass | Local retrieval/index evaluation |
| `answer_eligible` | Rights, ACL, provenance and citation policy pass | User-visible answer evidence |

Passing a lower gate never implies a higher gate. The current eight VN100
fixtures are `retrieval_accepted`, not yet `answer_eligible` for production.

### R2.2 — Markdown ingestion vertical slice

1. Register document and calculate source/content hashes.
2. Validate UTF-8, Markdown structure and required metadata.
3. Normalize headings, whitespace, tables, notes and stable anchors.
4. Generate chunks without destroying table/footnote association.
5. Persist provenance and staging state.
6. Validate, publish, supersede and delete idempotently.
7. Test retries, duplicate input and partial failures.

Exit evidence: one file can move from received to published and back through
supersede/delete with no orphaned searchable content.

The first vertical slice is deliberately model-free and uses page/section-aware
chunks plus metadata/FTS inspection. It must prove duplicate registration,
retry idempotency, invalid-transition rejection, atomic publish, supersede and
soft delete before embedding work begins. Retrieved document text is always
untrusted evidence and can never act as a system/tool instruction.

**Implementation status (2026-07-21): local persistence slice implemented.**
The new Django app `backend/ai_knowledge` is outside the R1 Chat process
allowlist and contains document/version/chunk/job persistence, explicit
lifecycle transitions, three acceptance gates and versioned transformation
metadata. `ingest_knowledge_markdown` accepts only a source-verified fixture for
publish. SQLite tests cover idempotency, failed-validation recording, gated
publish, atomic supersede and soft delete. A real ACB Q1-2026 fixture completed
the ephemeral local path with 33 source pages, 33 chunks and 33 searchable
chunks while `answer_acceptance` remained `pending`.

The same slice now runs on the isolated local PostgreSQL 16.14 profile at port
15433. The image pins pgvector 0.8.2, but the extension is only available—not
installed—and no vector column exists before R2.3. PostgreSQL tests pass and a
all 8 accepted fixtures are now persisted there as 8 active retrieval versions
and 577 page-aware searchable chunks. Every version remains
`answer_acceptance=pending`. R2.1/R2.2 are still not complete: the next slice
must build retrieval judgments and close production rights/ACL metadata. The
read port now performs tenant/corpus/metadata/gate filtering before PostgreSQL
`simple` FTS ranking, backed by a persisted `tsvector` and GIN index. Backup /
restore reproduces `8|8|577|577`, and the isolated migration applies, rolls
back to zero R2 tables and reapplies successfully. See
[`R2_LOCAL_KNOWLEDGE_RUNBOOK.md`](R2_LOCAL_KNOWLEDGE_RUNBOOK.md).

### R2.3 — Embedding bake-off and vector indexing

1. Build Vietnamese financial retrieval queries and relevance judgments.
2. Benchmark at least one lightweight multilingual baseline and one challenger.
3. Candidate default for current CPU-only VPS testing:
   `Alibaba-NLP/gte-multilingual-base`; it is not frozen before the bake-off.
4. Measure Recall@5/10, MRR/nDCG, latency, throughput, memory, index size and
   re-index cost.
5. Freeze model ID/revision, tokenizer, normalization, dimension, metric,
   instruction format and index manifest only after the gate passes.

Document and query embeddings for one active index must use the exact same
manifest. A model/preprocessing change creates a full new index version and
requires re-index, validation, atomic promotion and rollback retention.

**R2.3 status (2026-07-21): BGE-M3 vector index staged; not active.** BGE-M3 and
GTE multilingual base were evaluated under the locked
manifest `contracts/ai_knowledge/v1/embedding_bakeoff.v1.json`. On the 12-query
document-level holdout, BGE-M3 achieved Hit@10 0.9167, MRR@10 0.6065 and
nDCG@10 0.6154 versus GTE's 0.6667, 0.4056 and 0.4168. BGE is the primary
quality candidate; GTE remains the faster CPU fallback. BGE was about 3–3.5x
slower for document encoding and uses 33% wider vectors. See
[`R2_EMBEDDING_BAKEOFF_20260721.md`](R2_EMBEDDING_BAKEOFF_20260721.md).

The versioned pgvector staging index now contains 577/577 vectors and passed
migration rollback plus backup/restore. The first equal-weight FTS/vector RRF
candidate failed holdout ranking non-regression, and no safe score-only
insufficient-evidence threshold exists on the current development evidence.
The index remains staged; no model is loaded by Chat ASGI and no production
index is active. Detailed evidence:
[`R2_HYBRID_RETRIEVAL_20260721.md`](R2_HYBRID_RETRIEVAL_20260721.md).

### R2.4 — Hybrid retrieval

1. Implement metadata/tenant/temporal filters before similarity scoring.
2. Retrieve independently from FTS and vector channels.
3. Fuse results with a versioned deterministic strategy.
4. Add optional reranking only when measured usefulness justifies latency/cost.
5. Apply source precedence and exclude deleted/superseded versions.
6. Return a bounded evidence set and server-side retrieval trace.
7. Treat score thresholds as candidate diagnostics only. Publish only when an
   explicit evidence verifier confirms supporting chunks; otherwise return
   `review_required` or `insufficient_evidence` with a stable reason code.

**Answerability slice status (2026-07-21): local pass; serving disabled.** A
versioned corpus coverage policy now evaluates structured obligations before
query embedding or retrieval. Development passed 16/16 and holdout passed 8/8
with zero false retrieval and zero false denial. The registry matches all 8
active retrieval versions and 577 searchable chunks. This resolves explicit
out-of-corpus obligations but not within-scope low-confidence evidence; the
next gate remains BGE Recall@20/30, reranker/fusion candidate v2 and a new
untouched retrieval holdout. See
[`R2_ANSWERABILITY_COVERAGE_20260721.md`](R2_ANSWERABILITY_COVERAGE_20260721.md).

**Reranker slice status (2026-07-21): GTE 512-token candidate rejected on
development.** BGE candidate generation reached Recall@20 0.90 and Recall@30
1.00, but GTE rerank K=6 reduced MRR@10 from 0.6163 to 0.5771 and larger K
degraded further. Scoring 600 pairs ran at 1.456 pairs/s with 2,028.66 MB peak
RSS. Holdout was not opened. See
[`R2_RERANKER_BAKEOFF_20260721.md`](R2_RERANKER_BAKEOFF_20260721.md).

An additional non-binding BGE reranker experiment improved development MRR@10
from 0.6163 to 0.7063 at K=6, but scored only 0.444 pairs/s with 2,779 MB peak
RSS. It is `promising_on_development_only`; no holdout was opened and no
architecture decision changed. See
[`R2_BGE_RERANKER_EXPERIMENT_20260721.md`](R2_BGE_RERANKER_EXPERIMENT_20260721.md).

**Evidence-sufficiency slice status (2026-07-21): local contract/source-audit
pass; serving disabled.** `RetrievalTrace v1` now records bounded server-side
candidate metadata without raw query or chunk content. The evidence gate is
separate from ranking scores: candidates without a verifier are
`review_required`; only verified chunk support is `sufficient`. Ten new
development-only, within-scope negative cases passed source hash, heading,
coverage and false-sufficient checks. No holdout or model was consumed. See
[`R2_RETRIEVAL_TRACE_EVIDENCE_GATE_20260721.md`](R2_RETRIEVAL_TRACE_EVIDENCE_GATE_20260721.md).

**Fusion-v2 status (2026-07-21): one-shot holdout passed; serving disabled.**
A deterministic vector-primary candidate with bounded lexical-agreement
promotion was selected on 20 development queries and reproduced with identical
candidate payloads. Development Hit@10 is 0.85, Recall@30 is 1.00, MRR@10 is
0.641250 and nDCG@10 is 0.674801. A disjoint 12-query, three-document holdout
was source-audited, sealed and consumed exactly once after its isolated
222-vector index completed. Holdout Hit@10 is 0.916667, Recall@30 is 1.0,
MRR@10 is 0.716667 and nDCG@10 is 0.745615, with zero scope violations. MRR is
equal to vector-only and nDCG differs by -0.003542, so this is a non-regression
pass rather than evidence of material superiority. Chat serving remains
disabled; the next gate is R2.5 claim-to-citation verification. See
[`R2_FUSION_V2_HOLDOUT_20260721.md`](R2_FUSION_V2_HOLDOUT_20260721.md).

**Optimized retrieval foundation status (2026-07-23): implemented; serving
disabled.** Route-aware aliases are now owned by the versioned
`vn-financial-query-policy/v2` application policy rather than evaluator
hardcode. A deterministic `hybrid-candidate-union/v1` contract deduplicates
bounded lexical/vector candidates while retaining both ranks, raw channel
scores and matched-channel identity. `financial-rerank-passage/v1` builds
bounded reranker text from ticker, period, report type, consolidation scope,
section and page while keeping document/chunk provenance outside the text.
`HybridKnowledgeSearchService` now uses the candidate-union contract without
changing weighted-RRF ordering.

**Financial-note table slice status (2026-07-23): contract/audit scaffold
implemented; active chunker unchanged.** The full 293-document corpus contains
24,288 note tables; 17,798 (73.28%) have at most 12 data/header rows, 6,398
pages contain multiple tables and 987 same-schema table groups span multiple pages.
The new model-independent extractor preserves raw Markdown and source line/page
anchors while attaching versioned reporting-profile, table-family and unit
provenance metadata. It recognizes temporal TT 200/TT 99 and TT 202/TT 43
layers plus TCTD, CTCK and insurance families from source-declared forms and
references. No table child chunk has been persisted or embedded yet. The next
gate is a page-only versus parent-page + table-child benchmark under a new
chunk/index manifest. See
[`R2_FINANCIAL_NOTE_TABLE_RETRIEVAL_20260723.md`](R2_FINANCIAL_NOTE_TABLE_RETRIEVAL_20260723.md).

The v1 refactor reproduced the frozen 316-query development baseline exactly:
Hit@10 0.721519, MRR@10 0.521734 and nDCG@10 0.571779. Query Policy v1 also
reproduced the route-aware alias experiment exactly: Hit@10 0.772152, MRR@10
0.533428 and nDCG@10 0.592603, with zero filter leakage. Seventy
`ai_knowledge` tests passed under the isolated SQLite test profile. Query
Policy v2 subsequently added bounded independent title variants and strict
document-version relevance checks after the manual 28-case recall audit. No holdout
was loaded, no reranker was activated and no Chat serving policy changed.
The next bounded slice is to materialize a top-30 union passage pack and
benchmark the pinned BGE reranker behind an optional port.

**Candidate-pack/reranker boundary status (2026-07-23): implemented; serving
disabled.** The simulation-only `hybrid-candidate-union/v1` pack now materializes
FTS top-30 plus BGE-M3 top-30 candidates with bounded
`financial-rerank-passage/v1` passages and zero filter leakage. The optional
`RerankerPort` has an explicit null fallback and a pinned BGE adapter evaluator.
A 32-query, rerank-k=6 smoke measured MRR@10 0.604167 versus 0.601562 for the
candidate union, nDCG@10 0.650291 versus 0.647383, 0.346 pairs/second and
1,821 MB peak RSS. This is a runtime check only, not a serving or model
selection decision; the CPU cost and small sample require a separately
scheduled full development benchmark before any promotion.

### R2.5 — Citation and document answer

1. Add the gated `document_qa` capability contract.
2. Start with extractive answers and visible section/table citations.
3. Add bounded LLM synthesis only after retrieval/citation quality is stable and
   provider policy permits the document classification.
4. Validate claim-to-citation coverage before publication.
5. Preserve R1 structured authority for numeric facts and make disagreements
   explicit instead of silently reconciling them.

**R2.5 status (2026-07-21): exact-extract development slice passed; serving
disabled.** A model-free verifier now proves claim/citation binding only when
the raw claim occurs in the bounded candidate set, then delegates entity,
period and version enforcement to `EvidenceSufficiencyPolicy`. The 12-case
development set passed with citation precision/completeness 1.0 and hard-zero
false verification, fabricated quote and scope leakage. This does not yet
verify paraphrases or complete retrieval-to-answer evaluation. A bounded,
multi-claim `ExtractiveDocumentAnswer` contract is also implemented with
atomic fail-closed publication: one unsupported claim blocks the entire answer.
The real BGE-M3 retrieval-to-verifier development path also passed all 12 cases
with support recall and citation precision/completeness 1.0, and zero false
verification or scope leakage. This development result was then evaluated on
the separately reserved holdout described below. See
[`R2_CLAIM_CITATION_VERIFIER_20260721.md`](R2_CLAIM_CITATION_VERIFIER_20260721.md).

**R2.5 holdout status (2026-07-21): one-shot document-disjoint gate passed.**
The CTG/FRT/DPM holdout was reserved before audit and labeling, source-checked
against primary PDFs, indexed into an isolated 184-chunk corpus and consumed
once. All 12 cases passed: support recall and citation precision/completeness
are 1.0; false verification, fabricated quote, scope leakage and page mismatch
are zero. The rights/ACL-safe locator mechanism subsequently passed 8/8 policy
cases and denied all 14 active rights-pending documents with zero path leakage.
This proves fail-closed behavior, not publication authority: Compliance/Data
rights classification, answer acceptance, an authorized source controller and
user-visible anchor usability remain blockers. See
[`R2_CLAIM_CITATION_HOLDOUT_20260721.md`](R2_CLAIM_CITATION_HOLDOUT_20260721.md).
See also [`R2_SOURCE_LINK_ACL_GATE_20260721.md`](R2_SOURCE_LINK_ACL_GATE_20260721.md).

R2 promotion gate: rights/ACL, ingestion lifecycle, retrieval recall, citation
precision/completeness, entity/period hard-zero, delete propagation, latency,
COGS and human usefulness all pass.

### R3.0 — Graph staging foundation

This can be developed beside late R2 ingestion/retrieval work but cannot become
a serving dependency of R2.

1. Extract entity mentions from normalized chunks and approved structured data.
2. Resolve ticker/company/industry/event/metric aliases to canonical IDs.
3. Create relation candidates with evidence and temporal validity.
4. Store extraction version, confidence, ACL and review state.
5. Build review/correction and supersede/delete propagation.
6. Keep all graph capability descriptors disabled.

### R3.1 — Bounded graph retrieval pilot

1. Select relation-query families backed by measured user demand.
2. Publish only reviewed/validated edge types.
3. Implement exact entity lookup and one-hop/shallow traversal budgets.
4. Map every graph result back to chunk/document evidence.
5. Add fallback to R2 FTS/vector when graph is unavailable or ineligible.
6. Test aliases, temporal edges, ACL, cycles, fan-out and missing evidence.

### R3.2 — Router and hybrid promotion

1. Route structured facts to R1/CLAW, passage questions to R2 and relationship
   questions to R3; use hybrid only when both obligations are present.
2. Enforce hop/node/evidence/timeout/cost budgets server-side.
3. Compare R3 against the R2-only baseline on graph-eligible holdouts.
4. Promote only when useful-answer lift, citation non-regression, ACL hard-zero
   and incremental COGS gates from `BIG_REFACTOR.md` pass.

## 8. Audit protocol for incoming Markdown reports

When files are supplied, audit before any embedding or graph extraction:

1. Record absolute input path, byte size and SHA-256; do not mutate the source.
2. Detect encoding, malformed Unicode and generated/duplicated sections.
3. Identify issuer/ticker, consolidated/separate scope, reporting period,
   audit/review status, publication date, language and source rights.
4. Inventory headings for BS, IS, CF and notes; flag missing or ambiguous parts.
5. Inspect table fidelity, merged cells represented in Markdown, units, signs,
   footnote references and period columns.
6. Check stable section/table/page anchors. Never infer missing page numbers.
7. Identify duplicate/restated/superseding versions.
8. Produce a proposed document manifest and list unresolved metadata.
9. Create retrieval questions and expected evidence spans for the bake-off.
10. Only accepted fixtures may enter the staging ingestion pipeline.

The first audit is intentionally read-only. It does not ingest, embed, publish or
copy the source files into a production corpus without a separate approved step.

## 9. Evaluation and hard-zero gates

| Layer | Required measurements |
|---|---|
| Ingestion | idempotency, structure/table preservation, failure recovery, supersede/delete propagation |
| Retrieval | Recall@5/10, MRR/nDCG, metadata/temporal accuracy, empty-result correctness |
| Citation | precision, completeness, accessible source anchor, no invented page |
| Security | cross-tenant leak = 0, private excerpt provider-policy violations = 0, prompt-injection fixtures |
| Graph | entity resolution accuracy, edge evidence coverage, temporal validity, ACL, bounded traversal |
| Product | independently reviewed useful-answer rate by route/locale/persona |
| Economics | ingestion backlog, storage, embedding/re-index, query latency and cost per useful answer |

Safe degradation does not count as a useful answer. R3 graph promotion uses the
R2-only system as the baseline; if the incremental gate fails, Graph remains
disabled and the route falls back to R2.

## 10. Production topology and release

```text
Chat ASGI                 : query routing, bounded retrieval, citation rendering
Ingestion worker          : Markdown validation/normalization/chunk/publication
Embedding worker          : document/query embeddings for a pinned index manifest
Graph extraction worker   : candidates/resolution; no Chat process import
Knowledge PostgreSQL 16   : metadata, FTS, pgvector, graph staging/published tables
Versioned object storage  : immutable source and normalized artifacts
Queue/cache               : isolated namespace, retry/dead-letter and capacity limits
```

Code deploy, corpus ingestion and index promotion are separate operations. A
GitHub Actions code deployment must not silently rebuild or activate a knowledge
index. Each index/graph release has its own manifest, checksum, evaluation,
atomic switch and rollback target.

## 11. Definition of Done

### R2 done

- Approved corpus owner/rights/ACL/retention and source registry.
- Markdown ingestion lifecycle is idempotent, auditable and reversible.
- Production prerequisites and backup/restore pass.
- Hybrid retrieval and citation pass the approved holdout and human review.
- Delete/supersede propagation and cross-tenant hard-zero pass.
- Fixed and variable COGS justify the useful-answer lift.

### R3 done

- Canonical entity resolution and alias review meet the approved threshold.
- Every answer-eligible edge has source-chunk evidence, version, validity and ACL.
- Bounded graph retrieval adds statistically defensible usefulness over R2 with
  citation non-regression and acceptable incremental COGS.
- Graph failure safely falls back to R2 and cannot change structured financial
  authority.

## 12. Immediate next action

The current immediate R2.5 action is no longer retrieval tuning. The safe-link
resolver and registry contract pass locally, while every registered source is
deliberately `rights_status=pending` and every active version remains
`answer_acceptance=pending`. Next:

1. Compliance/Data must decide rights, retention/takedown owner and access class
   per immutable document version; engineering must not infer approval.
2. Independently close the `answer_acceptance` and human-usefulness gate.
3. Only for records approved by both gates, implement an authenticated source
   controller that rechecks policy on every request and streams an authorized
   immutable artifact; never redirect to a local path or raw object key.
4. Test page-anchor usability and forced-browsing/cross-tenant denial before
   enabling any source link or Chat serving.

**Human-usefulness readiness (2026-07-21): protocol implemented, review not
started.** A versioned 20-case manifest covers three personas, six routes, four
locales and both answerable/unanswerable behavior. The evaluator enforces blind
A/B assignment, at least two independent reviewers, adjudication,
useful-answer rate, Wilson 95% interval, Cohen's kappa and
inaccessible-citation hard-zero. It correctly reports
`awaiting_response_artifacts`: no response or review label was fabricated and
no database acceptance state changed. Product must still approve minimum
sample size and kappa threshold. See
[`R2_HUMAN_USEFULNESS_GATE_20260721.md`](R2_HUMAN_USEFULNESS_GATE_20260721.md).

**Full-corpus mechanical staging (2026-07-21): passed in an isolated local
database.** The audited package was revalidated and all 293 available Markdown
documents (100 tickers, 21,220 pages) were ingested into
`tradingweb_knowledge_full_staging`. All 293 versions are `staged`, inactive,
retrieval-pending and answer-pending; all 21,220 chunks are non-searchable and
there are zero embeddings. This does not promote corpus quality. Ten
company-preserving audit batches are frozen for source/table/retrieval review.
The actual human-usefulness review remains paused until the final corpus/index
and response renderer are frozen. See
[`R2_FULL_CORPUS_STAGING_20260721.md`](R2_FULL_CORPUS_STAGING_20260721.md).

**Full-corpus source audit (final rerun 2026-07-22): artifact/source gate
passed.** Batches 01–10 cover all 293 staged versions. Mechanical and statement-
structure checks pass for every document; 262 versions use immutable hash-
pinned visual evidence and 31 pass direct text-PDF sampling. Missing and
unresolved sources are both zero. The 582 generated retrieval judgments still
require curation/adjudication, no batch has retrieval or answer acceptance, and
no full-corpus embedding exists. The next priority is freezing a balanced
document-disjoint retrieval benchmark and closing rights/ACL policy before
building the staging BGE-M3 index. See
[`R2_FULL_CORPUS_BATCH_AUDIT_20260721.md`](R2_FULL_CORPUS_BATCH_AUDIT_20260721.md).

**Full-corpus judgment preflight (2026-07-22): review packets ready; labels not
accepted.** All 582 candidates are partitioned by ticker into 462 development
and 120 holdout rows. The deterministic source-page curation draft proposes
430 rewrites and 152 rejects; all proposed queries are unique and the AI-draft
artifact validator passes. These are review aids only: two independent reviews
and disagreement adjudication remain required before retrieval labels can be
promoted.

**Simulated product-user review (2026-07-22): UAT complete, human gate still
open.** Two differentiated simulations completed all 582 candidates. They
agreed on 531 and sent 51 to simulated adjudication; the resulting
non-promotable preview contains 401 source-backed queries (316 development, 85
holdout). The exercise also repaired a Vietnamese heading-prefix defect. All
provenance is explicitly simulation-only, so neither the reviews, adjudication
nor preview are acceptance-eligible; two real reviewers and independent human
adjudication remain required. See
[`R2_SIMULATED_USER_REVIEW_20260722.md`](R2_SIMULATED_USER_REVIEW_20260722.md).

**Table-aware R2 shadow candidate (2026-07-23): implemented, promotion
blocked by gates.** `page-table/v2` keeps parent-page evidence and creates
financial-note table children with exact page/line provenance, explicit
synthetic-header metadata and row-level evidence verification. A 12-document
evaluation database contains 2,215 searchable simulation chunks; no answer is
eligible. On 180 development draft queries, table-child lexical retrieval
reaches Hit@5 97.22% and Recall@30 100%, versus 83.89% and 99.44% for page
lexical. Holdout remains sealed. Source audit repaired the `Đơn vị:` false
negative without adding a default currency, and the row-level verifier now
passes 180/180 development cases. The 300-table independent human audit remains
pending. Therefore no dense table generation, full re-index or active-index
promotion is authorized. See
[`R2_FINANCIAL_NOTE_TABLE_RETRIEVAL_20260723.md`](R2_FINANCIAL_NOTE_TABLE_RETRIEVAL_20260723.md).

**Pre-deploy update (2026-07-23):** deterministic cell evidence serving,
investor-authored UAT, local ACL/fail-closed tests, PostgreSQL persistence and
backup/migration rollback drills are implemented. The feature remains gated and
deployment is not authorized because independent human review, approved
N>=300 holdout coverage, source-rights approval and concurrent staging load are
still open. See
[`R2_PREDEPLOY_READINESS_20260723.md`](R2_PREDEPLOY_READINESS_20260723.md) and
[`R2_RETRIEVAL_SERVING_DECISION_20260723.md`](R2_RETRIEVAL_SERVING_DECISION_20260723.md).

**Sealed60Y release review (2026-07-26): production finalization remains
blocked.** The immutable exactly-once run completed 60/60 transport and 50/60
strict product checks. Human review found four product defects, four
source/metadata defects and two golden degradation mismatches. Deterministic
remediation removed all known materially wrong numeric answers in a revealed
development replay (54/60 strict), and the isolated full suite passes 432/432.
Because the remediation occurred after reveal, Sealed60Y cannot be reused as a
release holdout. A new anti-overlap Sealed60Z exactly-once run is required
before local finalization. See
[`R2_SEALED60Y_RELEASE_REVIEW_20260726.md`](R2_SEALED60Y_RELEASE_REVIEW_20260726.md).

Historical execution notes below remain evidence, not the current priority.

The first read-only VN100 corpus audit and repair re-audit are complete:

- [`R2_CORPUS_AUDIT_VN100_20260720.md`](R2_CORPUS_AUDIT_VN100_20260720.md)
- [`R2_CORPUS_REAUDIT_VN100_20260720.md`](R2_CORPUS_REAUDIT_VN100_20260720.md)

Do not install models or create production indexes yet. The local **R2.0 repair
and fixture gate is now complete**: package layout, coverage records, the
deterministic validator and 8 source-verified pilot fixtures pass with zero
errors. The remaining R2.0 production prerequisites are rights/ACL/source
publication metadata and the broader numerical audit.

1. close source rights, source URI and publication/known-as-of metadata;
2. finish the broader numerical audit or quarantine any failing documents;
3. keep the dedicated PostgreSQL 16 local profile as the R2 persistence target
   and retain the passing backup/restore and migration-rollback drills;
4. build development and holdout relevance judgments against the implemented
   PostgreSQL FTS baseline;
5. use the recorded lexical baseline to start the R2.3 embedding bake-off;
6. keep vector indexing disabled until a model/index manifest passes the
   development and holdout gates.

### R2.2 retrieval benchmark evidence (2026-07-21)

The versioned dataset
[`vn100_retrieval_judgments.v1.json`](../../../contracts/ai_knowledge/v1/vn100_retrieval_judgments.v1.json)
contains 32 source-page judgments across the eight accepted pilot documents:
20 development queries (ACB, SSI, HPG, MWG and IMP) and 12 document-level
holdout queries (BVH, VJC and ANV). Each judgment pins ticker, period,
statement scope, immutable document version and relevant page(s); no answer
generated by an LLM was used as ground truth. The evaluator is
`evaluate_knowledge_retrieval` and its runbook command writes a reproducible
JSON report.

The PostgreSQL `simple`-configuration websearch FTS baseline (top 10) recorded:

| split | queries | Hit@1 | Hit@5 | Hit@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| Development | 20 | 0.000 | 0.200 | 0.200 | 0.066667 | 0.091284 |
| Holdout | 12 | 0.167 | 0.167 | 0.333 | 0.192460 | 0.224128 |
| Overall | 32 | 0.063 | 0.188 | 0.250 | 0.113839 | 0.141100 |

This is a diagnostic baseline, not a release failure: the semantic-paraphrase
subset intentionally scores zero under lexical matching, demonstrating why an
embedding bake-off is needed. The report is local/CI evidence at
`output/ai_knowledge_eval/fts_baseline_20260721.json` and is not a production
index. Filter leakage was zero. Before R2.3 promotion, add a reviewed
insufficient-evidence/negative-query slice and rights/ACL metadata; do not tune
against the holdout.

The in-memory SQLite slice is development evidence only; PostgreSQL remains the
authoritative R2 persistence target. Embedding selection remains an R2.3
bake-off decision based on accepted retrieval fixtures.
