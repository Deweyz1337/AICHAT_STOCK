# AI Chat v2 Runtime Architecture and Runbook

> Scope: current clean Chat boundary plus the gated R2/R3/R4 evolution path.
> Detailed trust and release decisions remain in
> [`BIG_REFACTOR.md`](../BIG_REFACTOR.md); this document explains how a request
> is routed and how the deployed runtime is operated.

## R1, R2, R3 and R4 mean release trains

`R1`–`R4` are **not four agents**, model quality levels, or a chain that every
question traverses. They identify capability families with different data,
evidence, latency, cost and release gates.

| Train | Purpose | Typical execution | Current posture |
|---|---|---|---|
| **R1 — Clean Core Chat** | Curated education and canonical structured facts: financial facts/ratios/cash flow, comparison, macro/market snapshots, technicals, screener, Factor IC and other bounded investor facts | Deterministic, 0 LLM, typed evidence, bounded synchronous capability semantics | Implemented capability family; exposure still controlled by `AI_CHAT_V2_ENABLED` and cohort gates |
| **R2 — Document/Table Evidence** | Questions requiring filed-report text, financial tables, notes, document scope or page/cell citations | Hybrid document retrieval and evidence-bound synthesis; gated by corpus quality, ACL, entitlement and citation verification | `document_explanation` is catalogued as `gated`; it is not a general PDF fallback |
| **R3 — Entity Relationships** | Cited company–owner–subsidiary–event relationships and bounded one-hop/shallow graph queries | Graph retrieval over canonical entities/edges with temporal validity and source receipts | Deferred pilot; absence of R3 must produce clarification/unsupported behavior, never invented edges |
| **R4 — Bounded Async Research** | Multi-step research, multi-document memo, current evidence and directional scenarios | Durable research job, explicit budget/credit, progress/cancel/checkpoint, evidence-bound synthesis and optional verifier | Separate gated release train; `directional_outlook` is gated and `current_news` remains disabled in the current catalog |

The public capability descriptor carries `release_train`; callers select a
published `capability_id`, not a raw `R` number. A capability can exist in code
and remain `gated` or `disabled` until its own quality/economic/operational gate
passes.

## How routing selects a train

```mermaid
flowchart TD
    Q["User query"] --> A["Auth, entitlement, admission and idempotency"]
    A --> E{"Explicit capability_id?"}
    E -->|"Yes"| V["Validate catalog status, plan and required inputs"]
    V --> X["Dispatch exactly that capability"]
    E -->|"No"| I["Deterministic intent, entity, time and obligation compiler"]
    I --> D{"Required evidence"}
    D -->|"Canonical structured facts"| R1["R1 executor"]
    D -->|"Filed document/table/page"| R2["R2 gated retrieval"]
    D -->|"Entity relationships"| R3["R3 gated graph path"]
    D -->|"Multi-step/current research"| R4["R4 gated async run"]
    D -->|"Ambiguous or missing input"| C["Clarify or fail closed"]
    X --> P["Claims + evidence verification + renderer"]
    R1 --> P
    R2 --> P
    R3 --> P
    R4 --> P
```

### When the client supplies `capability_id`

An explicit capability bypasses intent reclassification, but it does not bypass
policy:

1. The API rejects an unknown descriptor and rejects a disabled capability.
2. A gated R2 document request must have an available document repository and
   an allowed `service_plan` (`AI_CHAT_R2_ALLOWED_PLANS`).
3. The executor validates the capability's own ticker, period, metric/filter and
   other obligations. Missing or conflicting input yields a scoped clarification
   or insufficient answer.
4. The service verifies that the answer's capability equals the explicit
   request. It must not silently answer through a different route.
5. Claims are published only after they bind unambiguously to accepted evidence.

Example: explicit `market_technical` goes directly to that deterministic handler;
it is not reclassified as `market_snapshot`. Explicit `document_explanation`
still cannot cross the R2 plan/corpus gate.

### Authorization boundary

- Anonymous callers are always `public` / `free`; authenticated callers are
  isolated under `user:<id>`.
- Only a superuser is mapped to `internal`. Ordinary staff does not bypass an
  R2 gate. Premium is proven through the read-only `platform_ai` entitlement
  adapter; a missing table, expired/revoked grant, unverified-email constraint
  or unknown tier fails closed to `free`.
- The admitted plan stored with a turn is an audit snapshot, not an execution
  credential. The worker reloads the user and resolves the current plan before
  claiming gated work, so a queued R2 turn cannot survive a later downgrade.
- The Chat process does not install or import the Trading Agents application.
  The transitional `platform_ai` adapter hides its legacy entitlement tables;
  their physical migration ownership should move to the platform boundary in
  a future additive database migration.

### When `capability_id` is absent

The compiler first resolves the obligations in the question, then chooses the
smallest capability that can satisfy them. Structured data stays in R1. A
question that explicitly depends on audit status, consolidation scope, note
tables or filed wording can enter R2 only when R2 is available. Relationship or
deep-research needs do not cause R1 to fabricate an answer; they remain gated or
ask for clarification.

## Production execution topology

```mermaid
flowchart LR
    B["Browser"] --> N["Nginx"]
    N -->|"/api/v1/*"| W["Main WSGI :8000"]
    N -->|"/api/v2/ai/chat/*"| U["Chat ASGI/Uvicorn :8001"]
    U --> PG["PostgreSQL: turn + event/evidence/usage ledgers"]
    U --> REDIS["Redis broker"]
    REDIS --> CW["Celery worker: ai_chat queue"]
    CW --> PG
    U -->|"SSE replay"| B
```

With `AI_CHAT_V2_ASYNC_EXECUTION=True`, the normal turn lifecycle is:

```text
POST turn -> admitted -> queued -> Celery claim -> running
          -> completed | failed
          -> cancel_requested -> cancelled
```

The POST persists the turn before publishing the Celery message and normally
returns `202`. The worker claims `admitted`/`queued` using an atomic transition;
duplicate deliveries become no-ops. SSE reads the append-only event ledger and
does not execute the turn. Clients reconcile with `GET /turns/<id>` and resume
SSE using `Last-Event-ID` or `?after=<sequence>`.

Conversation and history endpoints are bounded offset pages. They return the
existing `conversations`/`turns` arrays plus `pagination.limit`, `offset`,
`next_offset` and `has_more`; default limits are 50 conversations and 100
turns, with hard caps of 100 and 200. Existing clients can continue reading
the arrays, while page-aware clients use the `*Page` frontend API helpers.

This queue-based transport is distinct from **R4 semantics**. An R1 structured
lookup may run on the worker while remaining a deterministic R1 capability. R4
adds a separately governed multi-step research artifact, budget and completion
SLO; turning on the Celery transport does not enable R4.

## Operations checklist

Required production settings:

```env
AI_CHAT_V2_ENABLED=false
AI_CHAT_V2_ASYNC_EXECUTION=true
AI_CHAT_CELERY_QUEUE=ai_chat
AI_CHAT_CELERY_CONCURRENCY=2
AI_CHAT_WORKER_ENABLED=True
AI_CHAT_REDIS_URL=redis://127.0.0.1:6379/2
AI_CHAT_V2_INFLIGHT_TTL_SEC=300
AI_CHAT_V2_INFLIGHT_MARGIN_SEC=30
AI_CHAT_QUEUE_MAX_RETRIES=12
AI_CHAT_QUEUE_RETRY_BASE_SEC=2
AI_CHAT_QUEUE_RETRY_MAX_SEC=30
AI_CHAT_CELERY_VISIBILITY_TIMEOUT_SEC=3600
AI_CHAT_TASK_SOFT_TIME_LIMIT=120
AI_CHAT_TASK_TIME_LIMIT=180
AI_CHAT_RETENTION_BATCH_SIZE=500
AI_CHAT_HISTORY_RETENTION_DAYS=
AI_CHAT_USAGE_RETENTION_DAYS=
AI_CHAT_RETENTION_APPROVAL_REFERENCE=
AI_CHAT_PAGE_OFFSET_MAX=10000
AI_CHAT_V2_SSE_MAX_SEC=60
AI_CHAT_R2_ALLOWED_PLANS=premium,enterprise,internal
```

- Keep the `ai_chat` queue separate from the TradingAgents `aiagents` queue.
- Run `tradingweb-chat` (Uvicorn) and `tradingweb-celery-chat` independently;
  check both journals during incidents.
- Keep `DJANGO_SETTINGS_MODULE=config.settings_chat` pinned in the Chat worker
  unit so Celery auto-discovery cannot pull Trading Agents into that process.
- Redis must be healthy before enabling asynchronous execution.
- `AI_CHAT_REDIS_URL` is a dedicated admission-cache DB/namespace; it must be
  reachable separately from the Celery broker Redis URL. The readiness endpoint
  probes a write/read/delete round trip and the broker connection before
  returning `200` when async Chat is enabled.
- Run `python manage.py check_chat_runtime --require-worker` after starting the
  worker. It reports only safe dependency status and fails non-zero when the
  configured queue has no responsive worker.
- The platform entitlement tables must be present before admitting premium R2
  traffic; lookup failures deliberately downgrade access to `free`.
- PostgreSQL must have `CREATE EXTENSION IF NOT EXISTS vector` applied by a DB
  owner before R2/pgvector migrations.
- After a broker/publication outage, recover only old durable pending turns:

  ```bash
  cd /opt/tradingweb/backend
  /opt/tradingweb/.venv/bin/python manage.py requeue_chat_turns \
    --age-seconds 30 --limit 100
  ```

### Retention purge (fail-closed)

Application log retention is owned by the host journald/logrotate policy and
must be verified separately; it is never a default for database history. The
Chat purge command is dry-run by default and
reports terminal turns plus the event/evidence/usage rows that would be
cascaded, and conversations that would become empty. Database execution is
blocked unless history and usage periods are both configured, equal (the
current `ChatTurn` cascade contract), an explicit approval reference is
provided, and `governance_matrix.v1.yaml` is approved:

```bash
python manage.py purge_chat_history --tenant-key public --history-days 90 --usage-days 90
python manage.py purge_chat_history --history-days 90 --usage-days 90 \
  --tenant-key public --approval-reference TICKET-123 --execute
```

Use `--all-tenants --confirm-all-tenants` only for an explicitly approved
global operation. An empty/null period or a non-approved governance matrix always fails closed;
there is no executable 90-day default.

- Repeat recovery in bounded batches and inspect worker logs. Do not mutate
  statuses or delete event/evidence/usage ledgers by hand.
- Chat request/worker logs use structured fields (`chat_event`, `turn_id`,
  redacted scope digest, capability and status). Lifecycle events include
  `queue_published`, `worker_deferred` (bounded attempt/countdown),
  `worker_cancelled`, and terminal `worker_failed` error codes. They deliberately omit input,
  answer text, tokens and provider payloads. Retention is explicit: inspect
  with `python manage.py purge_chat_history --tenant-key <tenant>` (dry-run by default), then use
  `--execute` only after reviewing the counts. Only completed/failed/cancelled
  turns older than the configured window are removed; pending/running turns are
  never selected.
- The deploy script treats `AI_CHAT_WORKER_ENABLED=false` as a kill switch and
  stops/disables a previously installed Chat worker unit. A queued message that
  races the switch is persisted as `CHAT_RUNTIME_DISABLED` and is not executed.
- For full bootstrap, smoke-test and rollback commands, see
  [`DIRECT_VPS_DEPLOY.md`](../../DIRECT_VPS_DEPLOY.md).

## Financial-report structure used to shape R2

The referenced
[financial-report folder](https://drive.google.com/drive/folders/1RsPMffL6xGcU5dXDb4G_b2jlRBkEnkKA)
was reviewed as a **format reference**, not copied into this repository and not
treated as automatically publishable corpus data.

The observed artifacts commonly appear as a metadata/full-text pair:

- `*_metadata.json` uses `bctc-document-meta/v1` and records fields such as
  company name, ticker, tax code, report type, consolidation scope, period,
  language and evidence page numbers.
- `*_FULL.md` uses YAML frontmatter with `schema: bctc-full-md/v1`, source/job
  identity, page count, language/transcription, company identity, report title,
  raw report type, consolidation scope and period end.
- The Markdown body preserves markers such as
  `<!-- page: 2; source: page_002.png; printed_page: 1 -->` before headings,
  narrative and tables.
- General corporate reports commonly contain B01 (financial position/balance
  sheet), B02 (income statement), B03 (cash-flow statement) and B09 (notes).
  Industry forms are variants, not exceptions to discard—for example securities
  reports can use `B01-CTCK`/`B02-CTCK`, off-balance-sheet sections and
  FVTPL/HTM/AFS terminology.

R2 ingestion/retrieval should therefore obey these normalization rules:

1. Preserve both the raw frontmatter and a versioned canonical metadata view.
   Normalize values such as `Q1` or `audited`, but never erase the raw value.
2. Treat a missing frontmatter ticker as unresolved. A source filename may
   propose a ticker candidate, but it must be validated against metadata and the
   canonical issuer registry before publication.
3. Classify tables by form family, statement semantics and columns—not by one
   fixed Vietnamese heading. Preserve industry-specific form codes.
4. Retain document hash/version, consolidated flag, report/period end, unit,
   source page, printed page, section/note path, row code, column period and cell
   coordinates in the evidence contract.
5. Parse locale-aware numerics carefully: parenthesized values can be negative;
   commas/dots depend on the table's notation; a dash must not become zero
   without an explicit source policy.
6. Cite the exact page/table/cell for numeric claims. Narrative chunks alone
   are insufficient evidence for a financial cell.
7. Quarantine conflicts among filename, frontmatter, companion metadata and
   parsed content. Retrieval must fail closed rather than guess document scope.

These rules let R2 support both common B01/B02/B03/B09 reports and sector forms
without coupling the Chat router to a single issuer's Markdown layout.

## Release boundary

Turning on a process or environment flag does not promote a release train.
Before exposure, each capability still needs an approved corpus/source policy,
ACL isolation, evidence/citation tests, route holdout, latency/cost budget,
cancel/recovery test, owner and kill switch. R3 and R4 must remain unavailable
until their separate storage/workflow and evaluation contracts exist.

The present queue transport uses a durable PostgreSQL turn plus idempotent
republication/recovery; it is not yet a transactional outbox. Before long-lived
R4 work, add an execution lease/heartbeat and stuck-run sweeper, a bounded
per-principal pending quota/DLQ policy, and reserve/settle/refund reconciliation.
R2 also remains behind its feature/plan gates until the new document-disjoint
release holdout and production corpus/ACL approval pass.
