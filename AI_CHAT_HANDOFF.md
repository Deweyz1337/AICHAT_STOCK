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

- `backend/ai_chat`: clean Chat v2 application and deterministic R1 execution.
- `backend/ai_knowledge`: R2 ingestion, retrieval, typed financial tables,
  evidence, citation and release gates.
- `backend/clawdata`: structured market/financial authority adapter used by
  Chat. New Chat logic should access it through `ai_chat` ports/adapters.
- `backend/config`, migrations and local settings required to run Chat/R2.
- `frontend/src/lib/api/aiChatV2.ts`,
  `frontend/src/lib/hooks/useAiChatV2.ts`,
  `frontend/src/pages/company/AiChatPanel.tsx` and `AiToolsPage.tsx`.
- `contracts/ai_knowledge`, tests, evaluation scripts and release evidence.

Trading Agents remain a separate product/runtime. Do not make `ai_chat` import
`aiagents`.

## R2, R3 and R4 specifications

The handoff includes the normative specifications for all three release trains:

- R2 Document RAG and R4 async research:
  `docs/AI_TOOLS/BIG_REFACTOR.md`;
- detailed R2/R3 implementation plan:
  `docs/AI_TOOLS/refactor/R2_R3_IMPLEMENTATION_PLAN.md`;
- R2 ingestion/vector plus R3 graph decisions:
  `docs/GRAPH_RAG/AI_CHAT_GRAPH_RAG_ARCHITECTURE_DECISIONS.md`;
- current R2 release decision:
  `docs/AI_TOOLS/refactor/R2_SEALED60Y_RELEASE_REVIEW_20260726.md`.

Implementation status:

| Train | Status at handoff |
|---|---|
| R1 deterministic Chat | Implemented and regression-tested |
| R2 Document RAG / typed financial tables | Implemented locally; production finalization blocked pending a new Sealed60Z exactly-once holdout |
| R3 Graph relations | Specified, not production-enabled |
| R4 async deep research | Specified, not implemented or production-enabled |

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

For a local R2 backend after restore:

```powershell
$env:DJANGO_SETTINGS_MODULE = "config.settings_chat_r2_e2e"
$env:KNOWLEDGE_POSTGRES_DB = "tradingweb_knowledge_r2_handoff"
python -m uvicorn config.asgi:application `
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
