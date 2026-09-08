# AI Chat development handoff

## Purpose

This repository is a full Git clone of `TRADINGWEB` at commit
`30a2b38e81ed83935bc3d4cb9c48eef9b1051831`, prepared on branch
`codex/ai-chat-handoff`.

The full repository layout and history are intentionally retained so AI Chat
changes can later be merged or cherry-picked back into `TRADINGWEB` without
path translation. Development scope is limited to AI Chat and its declared
dependencies; unrelated Trading Web modules are context, not an invitation to
refactor them.

## Included implementation scope

- `backend/ai_chat`: Chat v2, automatic router and deterministic local R1
  projection/execution.
- `backend/ai_knowledge`: R2 ingestion, retrieval, typed financial tables,
  evidence, citation and release gates.
- `backend/clawdata`: legacy-compatible structured adapters and the governed
  metric registry. The local R1+R2 profile does not connect this adapter to a
  VPS or production database.
- `backend/config`, migrations and local settings required to run Chat/R2.
- `frontend/src/lib/api/aiChatV2.ts`,
  `frontend/src/lib/hooks/useAiChatV2.ts`,
  `frontend/src/pages/company/AiChatPanel.tsx` and `AiToolsPage.tsx`.
- `contracts/ai_knowledge`, tests, evaluation scripts and release evidence.

Trading Agents remain a separate product/runtime. Do not make `ai_chat` import
`aiagents`.

## Option B semantic planner (chatbot only)

Option B adds one optional OpenAI-compatible call before the coverage router:

```text
natural-language query
  -> deterministic entity resolver
  -> chatbot semantic planner (LLM): typed obligations only
  -> local schema/allowlist/confidence validator
  -> deterministic coverage router selects R1/R2/R3/R4
  -> existing evidence engines, operation kernel and answer validator
```

The model does not answer the finance question, select an `R`, query Trading
Agents, or bypass publication/evidence gates. Invalid JSON, unknown tickers,
unsupported operations, low confidence and provider failures fall back to the
existing deterministic compiler. Explicit capabilities bypass the planner.

Configuration uses only `AI_CHAT_SEMANTIC_PLANNER_*`; it never falls back to
`AI_LLM_*` or `OPENAI_COMPATIBLE_API_KEY`, which belong to Trading Agents.
Start in `shadow` mode to record the candidate plan without changing routing,
then use `primary` after the routing evaluation passes:

```dotenv
AI_CHAT_SEMANTIC_PLANNER_ENABLED=true
AI_CHAT_SEMANTIC_PLANNER_MODE=shadow
AI_CHAT_SEMANTIC_PLANNER_BASE_URL=https://example.invalid/v1
AI_CHAT_SEMANTIC_PLANNER_API_KEY=replace-locally
AI_CHAT_SEMANTIC_PLANNER_MODEL=oc/deepseek-v4-flash-free
AI_CHAT_SEMANTIC_PLANNER_TIMEOUT_SEC=30
AI_CHAT_SEMANTIC_PLANNER_MAX_OUTPUT_TOKENS=2048
AI_CHAT_SEMANTIC_PLANNER_MIN_CONFIDENCE=0.75
```

Do not commit the real API key. Usage tokens are stored with the chat turn;
cost remains unknown/NULL because a private gateway has no governed public
price table.

## R2, R3 and R4 specifications

The handoff includes the normative specifications for all three release trains:

- R2 Document RAG and R4 async research:
  `docs/AI_TOOLS/BIG_REFACTOR.md`;
- detailed R2/R3 implementation plan:
  `docs/AI_TOOLS/refactor/R2_R3_IMPLEMENTATION_PLAN.md`;
- current R3 readiness audit and staged execution plan:
  `docs/AI_TOOLS/refactor/R3_READINESS_AND_EXECUTION_PLAN_20260902.md`;
- R2 ingestion/vector plus R3 graph decisions:
  `docs/GRAPH_RAG/AI_CHAT_GRAPH_RAG_ARCHITECTURE_DECISIONS.md`;
- current R2 release decision:
  `docs/AI_TOOLS/refactor/R2_SEALED60Y_RELEASE_REVIEW_20260726.md`.

Implementation status:

| Train | Status at handoff |
|---|---|
| R1 deterministic Chat | Implemented locally as a provenance-preserving projection of accepted R2 typed cells |
| R2 Document RAG / typed financial tables | Implemented against the restored local 1,103-document corpus |
| R3 Graph relations | Online runtime enabled locally; one immutable FPT pilot release is active, while the diversified multi-issuer wave is still awaiting gate review |
| R4 async deep research | Specified, not implemented or production-enabled |

## Current local R1 + R2 + R3 architecture

The active development profile is strictly local-only:

```text
User query
  -> obligation compiler + entity resolver
  -> multi-candidate coverage router
       -> R1: ai_chat_local_structured_financial_facts
              (exact numeric facts; no LLM)
       -> R2: published ai_knowledge chunks / typed tables
              (document and qualitative evidence)
       -> R3: reviewed relations from one immutable active graph release
              (identity, temporal, rights, evidence and completeness gates)
  -> typed operand normalization
       (numeric cells/rows or complete qualitative sets + evidence IDs)
  -> deterministic operation kernel
       (sum/difference, percentage change, ratio, min/max,
        reconciliation, set intersection and temporal diff)
  -> P0 answer-obligation validator
       (metric + operation + period + scope + unit + required operands)
  -> verified claims + evidence receipts
  -> Chat response
```

R1 is not a hardcoded answer catalog and does not query R2 at request time
while pretending the result is structured data. The command
`rebuild_local_r1_projection` materializes only numeric cells that satisfy all
of these conditions:

- source version is active and published;
- mechanical, retrieval and answer acceptance are all accepted;
- source chunk and typed-table contract are searchable;
- the cell is numeric, confidence is at least 0.90 and its row maps
  unambiguously to the governed financial metric registry;
- comparison/delta columns, opening balances, validation failures and unit
  type mismatches are rejected.

Each projected value stores ticker, period, scope, document version, source
hash/URI, chunk, table, cell, page and locator. Conflicting values within the
selected period/scope fail closed. When R1 lacks coverage, the router may use
R2 only for concepts whose business policy permits a document answer.
In this local profile, `publish_knowledge_version` automatically refreshes the
R1 projection for the newly published logical document; a full rebuild is only
needed after restoring/remapping an existing corpus.

The P0 validator is a shared service-boundary gate for both R1 and R2. Source
verification only establishes that a claim exists in an admitted document;
P0 separately checks that it satisfies the user's business obligation. A
claim cannot remain `full` when the requested metric, operand, period, scope or
unit is missing or incompatible. Fully unrelated candidates are removed and
returned as `insufficient`; relevant but incomplete results are downgraded to
`partial`. The validator is fail-closed and never upgrades an answer state.

### P1 deterministic operation and coverage layer

P1 executes calculations only after evidence has been resolved into typed
operands. Every operand carries a stable ID, normalized value or member set,
period, unit/scope and the evidence IDs from which it was obtained. The
operation result records its operator, formula, source operand IDs and evidence
IDs; the renderer never asks an LLM to perform arithmetic or infer a set
intersection.

- R2 numeric tables use the persistent `typed-financial-table/v2` contract.
- Qualitative Markdown blocks are first parsed into `NumericOperand` or
  `SetOperand`; raw formatted text is not the computational result.
- Supported numeric operations include sum/difference, percentage change,
  ratio, minimum/maximum, reconciliation and temporal difference. Complete
  qualitative rosters additionally support deterministic set intersection.
- Failure is typed as `missing_operand`, `ambiguous_period`,
  `incompatible_unit`, `incomplete_set`, `division_by_zero`,
  `non_numeric_operand` or `unsupported_operation`, then rendered as an
  explicit abstention rather than a generic clarification.
- Named canonical ratios such as ROE remain ordinary metric lookups. The ratio
  executor is selected only for an explicit computed relationship such as
  `CFO trên LNST`.

The governed registry currently contains 95 canonical metrics: 68 statement
line items across balance sheet, income statement and cash flow, 21 stored
ratios, and 6 derived metrics with declared operands/formulas. Governed
statement components additionally declare `parent_key`; traversal is tested
for valid parents and cycles, and P0 rejects a descendant row when the user
asked for its parent total. This is distinct from the 51 metrics present in the
current R1 projection: projection coverage depends on what the accepted local
corpus actually contains.

P1 verification and before/after evidence are recorded in
`evaluation/reports/r3_readiness_p1_operations_20260904.md`.

Current local snapshot (2026-08-31): 35,892 R1 facts across 368 tickers and 51
metrics, derived from corpus
`vn-financial-reports-r2-combined-wave2-20260813-v3`. The local R2 database is
`tradingweb_knowledge_r2_evaluation_1103_20260829` on `127.0.0.1:15434`.

### R3 graph foundation and gated Chat runtime

R3 starts with an offline, review-first graph staging layer derived from
accepted R2 evidence. It adds versioned graph contracts, additive PostgreSQL
models, deterministic relation-candidate extraction, append-only entity and
relation review decisions, relation-set completeness records, source-revocation
reconciliation and a serving repository that admits only an active graph
release.

The Chat runtime now includes a gated `relationship_graph` capability and a
coverage-aware R3 adapter. The obligation compiler recognizes board,
management, subsidiary and associate/joint-venture predicates plus complete
lists, counts, intersections and differences. Exact R3 coverage outranks an R2
document fallback. If graph coverage is absent, R2 may answer from eligible
documents; classification and voting-rights questions may deliberately execute
an R3+R2 fusion plan. An exhaustive answer is never labelled complete unless
the accepted relation-set gate confirms its cardinality. The runtime is enabled
only when `AI_CHAT_R3_RELATIONSHIP_ENABLED` is true and still fails closed when
there is no active graph release.

The first reviewed FPT release, `r3-fpt-initial-20260905-v1`, is active in the
local development database. It contains 21 evidence-bound relations across
four complete sets: seven board members, three executives, seven subsidiaries
and four associates. This is a pilot, not corpus-wide coverage. A relationship
query for another issuer can therefore be correctly classified as R3 while R3
still has no eligible edge for that issuer; the runtime then tries an eligible
R2 document fallback and otherwise abstains.

Operational commands and the mandatory `--database=knowledge` migration rule
for this two-alias local profile are documented in
`docs/AI_TOOLS/refactor/R3_FOUNDATION_RUNBOOK_20260903.md`.

The diversified data-gate pilot is tracked in
`docs/AI_TOOLS/refactor/R3_DATA_GATE_PILOT_20260903.md`. Its first run staged
426 candidates across 11 of 15 companies, with four explicit extraction gaps.
Outside the reviewed FPT subset, identity, official-time, rights, relation and
completeness decisions remain pending. Batch staging is therefore not equivalent
to publication.

Release publication is corpus-oriented rather than ticker-oriented. The
publisher accepts a versioned company-wave manifest or `--all-eligible`, records
only issuers that actually contribute fully reviewed relations, reports requested
issuers that were excluded, and can atomically retire the prior active pointer
while activating a new immutable release. Per-ticker arguments remain only as a
diagnostic/backward-compatible selection mechanism.

Routing telemetry now separates `attempted_routes`,
`coverage_qualified_routes` and `answering_routes`. The legacy
`selected_routes` field remains an alias of attempted routes. This prevents an
R3 attempt with zero evidence from being counted as an R3 answer.

The current deterministic extractor is `financial-relations-table/v2`. It
handles aligned HTML `<br>` roster columns and title-case bold Markdown section
boundaries, both observed in the FRT corpus. Batch staging now records per-ticker
errors instead of aborting the entire wave, and restaging cannot overwrite a
reviewed complete coverage row. Cardinality drift aborts fail-closed.

Runtime verification is recorded in
`evaluation/reports/r3_runtime_implementation_20260905.md`. The simulated
coverage evaluation routes all 224/224 graph-expected questions in the
240-question catalog to an R3 candidate. This is router coverage, not proof that
the pending real candidates passed review or can be published.

### Stable education registry

`stable_education` is a deterministic curated renderer, not an LLM fallback.
Its versioned source is
`backend/ai_chat/content/education/v1/topics.json`, validated by
`contracts/ai_chat/v2/education_registry.schema.json` and the fail-closed
runtime validator in `backend/ai_chat/application/education.py`.

- A supported concept is resolved by multilingual aliases and rendered from
  version-controlled definition, formula, interpretation and caveat fields.
- A mixed concept + structured-data request composes the curated explanation
  with the deterministic structured answer; it does not spend an LLM call.
- Document/BCTC obligations keep the R2 route and are never consumed by the
  glossary.
- An unknown concept returns `out_of_scope/unsupported_concept`; it is never
  published as a generic `full` answer.
- Future education synthesis must be a separate gated capability/provider
  port. It must not be silently added to `stable_education`, whose contract is
  `max_llm_calls: 0`.

The initial `v1.0.0` copy is an internal candidate with
`review_status: pending_product_review`. The capability catalog remains
`approval_status: pending` and `public_launch_allowed: false`; product/compliance
review must change that status before public exposure.

Sealed60X and Sealed60Y are revealed development regression suites. They must
not be reused as fresh release holdouts.

## Included data and expensive artifacts

These directories are deliberately outside Git and are bound by
`handoff/HANDOFF_ARTIFACT_MANIFEST.json`:

| Path | Content |
|---|---|
| `data/ai_knowledge/vn100_markdown` | 293 audited VN100 Markdown financial reports plus corpus support files |
| `output/ai_knowledge_release` | PostgreSQL dumps, typed tables, embedding/index manifests and release bundles |
| `output/ai_knowledge_eval` | embedding, retrieval, reranker and corpus evaluation evidence |
| `output/ai_chat_eval` | selected sealed-release and remediation evidence |

The latest RC2 bundle is
`output/ai_knowledge_release/r2_typed_table_v2_20260726_rc2`.
Its PostgreSQL dump already contains BGE-M3 embeddings and pgvector indexes:

- model: `BAAI/bge-m3`;
- revision: `5617a9f61b028005a4858fdac845db406aefb181`;
- dimension: `1024`;
- normalized cosine retrieval;
- document count: `293`;
- typed tables: `24,288` (`23,938` searchable).

Model weights are not duplicated in the handoff. Download the pinned revision
only when new content must be encoded; restoring the supplied database does not
re-embed the corpus.

## First-time verification

From PowerShell at repository root:

```powershell
python scripts\verify_ai_chat_handoff.py
python backend\manage.py test ai_chat ai_knowledge `
  --settings=config.test_sqlite_settings --noinput
```

Expected test baseline at handoff: `432/432`.

To restore the packaged knowledge database into the local pgvector container:

```powershell
docker compose -f infra\ai-knowledge\compose.yaml up -d postgres
.\scripts\restore_ai_chat_handoff.ps1
```

The restore script creates a new database and refuses to overwrite an existing
one.

For the current local R1 + R2 backend after restore:

```powershell
$env:DJANGO_SETTINGS_MODULE = "config.settings_chat_r2_e2e"
$env:KNOWLEDGE_POSTGRES_PORT = "15434"
$env:KNOWLEDGE_POSTGRES_DB = "tradingweb_knowledge_r2_evaluation_1103_20260829"
$env:AI_KNOWLEDGE_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
\.venv\Scripts\python.exe backend\manage.py migrate ai_chat --noinput
\.venv\Scripts\python.exe backend\manage.py rebuild_local_r1_projection `
  --execute --replace
\.venv\Scripts\python.exe -m uvicorn config.asgi:application `
  --app-dir backend --host 127.0.0.1 --port 8001
```

## Review and publish an R2 document

Ingestion is intentionally staging-only. A document becomes searchable only
after separate retrieval and answer decisions have been recorded against a
UTF-8 JSON review artifact. The artifact must use
`ai-knowledge-review-decision/v1` and exactly match the command arguments:

```json
{
  "schema": "ai-knowledge-review-decision/v1",
  "version_id": "sha256:<64 hex characters>",
  "gate": "retrieval",
  "decision": "accepted",
  "passed": true,
  "reviewer_id": "reviewer-1",
  "reason": "verified against the source and evaluation report",
  "evidence_artifacts": ["output/ai_knowledge_eval/retrieval.json"]
}
```

Record the retrieval decision first:

```powershell
python backend\manage.py review_knowledge_version `
  --settings=config.settings_knowledge_local `
  --version-id "sha256:<version>" `
  --gate retrieval `
  --decision accepted `
  --artifact output\ai_knowledge_eval\FPT-retrieval-review.json `
  --reviewer reviewer-1 `
  --reason "verified against the source and evaluation report"
```

Create a second artifact with `gate: answer`, then record the answer decision.
Only after both decisions are accepted may the version be published:

```powershell
python backend\manage.py review_knowledge_version `
  --settings=config.settings_knowledge_local `
  --version-id "sha256:<version>" `
  --gate answer `
  --decision accepted `
  --artifact output\ai_knowledge_eval\FPT-answer-review.json `
  --reviewer reviewer-2 `
  --reason "answer and citations verified against the source"

python backend\manage.py publish_knowledge_version `
  --settings=config.settings_knowledge_local `
  --version-id "sha256:<version>"
```

Each review creates a hashed audit row. Publish is atomic and fails closed
unless mechanical, retrieval and answer acceptance are all `accepted`.
`ingest_knowledge_markdown --publish` is disabled; direct database updates are
not an authorized publication workflow.

## Merge-back workflow

1. Work only on a feature branch created from `codex/ai-chat-handoff`.
2. Keep source changes under the original repository-relative paths.
3. Do not commit corpus, dumps, indexes, model weights, `.env` or evaluation
   bulk output.
4. Run the full isolated suite before every handoff commit.
5. Merge or cherry-pick the feature commits into a current TRADINGWEB branch.
6. Resolve upstream changes normally; never copy changed files manually over
   newer source.

Before production release, build and freeze a new anti-overlap Sealed60Z,
execute it exactly once, complete the remaining operational/security gates and
obtain explicit deployment authorization.
