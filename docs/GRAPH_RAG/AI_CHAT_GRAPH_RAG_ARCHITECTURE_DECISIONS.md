# AI Chat GraphRAG — Architecture Decisions

**Status:** Proposed architecture, not implemented  
**Updated:** 2026-07-18
**Product scope:** AI Chatbot only  
**Out of scope:** Trading Agents, `AnalysisRun`, Trading Agents datapack/debate graph

> Companion ADR for [`BIG_REFACTOR.md`](../AI_TOOLS/BIG_REFACTOR.md) v1.1. This document is normative only for the R2 Document RAG and R3 Graph relations release trains. Terms such as `Router Agent`, `Knowledge Specialist` and `Manager` in older diagrams are conceptual labels and must not be implemented as legacy runtime classes; the target runtime uses a capability compiler, retrieval adapter, evidence admission and bounded synthesizer.

## 1. Purpose

This document records the current decisions and open questions for adding RAG/Knowledge Base and GraphRAG to the
Vietnam-equity Chatbot.

The target corpus includes:

- internal company business-process documents;
- Vietnamese securities laws, decrees, circulars, regulations and amendments;
- annual and quarterly financial statements;
- notes to financial statements;
- annual reports and official company disclosures across multiple years;
- future approved research or operational documents.

GraphRAG remains a future Chatbot feature. No Knowledge capability or tool should be advertised to the current
Chat capability compiler until its storage, provenance, evidence and evaluation gates are implemented.

---

## 2. Decisions summary

1. GraphRAG belongs only to the Chatbot control plane.
2. PostgreSQL remains the source of truth for documents, versions, ACL, temporal validity, chunks, nodes, edges and
   provenance.
3. Use PostgreSQL Full-Text Search plus `pgvector` for hybrid retrieval.
4. Represent the first graph implementation using PostgreSQL node/edge tables and shallow recursive traversal.
5. Do not introduce Neo4j in the first delivery.
6. Keep structured financial metrics in the canonical structured database; use RAG primarily for explanations,
   policies, notes and cited passages.
7. Run Docling/OCR, document chunking, document embedding and graph extraction locally or on an offline worker.
8. Keep only online query embedding, hybrid retrieval, bounded graph expansion and optional reranking on the VPS.
9. Use `Alibaba-NLP/gte-multilingual-base` as the first MVP embedding candidate.
10. Benchmark `BAAI/bge-m3` as the higher-quality challenger.
11. Use `text-embedding-3-large` at 1024 dimensions only as an external baseline and only when data policy allows
    documents to leave the system.
12. Document and query embeddings must use the exact same pinned model and preprocessing contract.
13. Upgrade PostgreSQL 14 to **PostgreSQL 16** before the production GraphRAG rollout. PostgreSQL 17 is a later
    benchmark/ADR option, not an unresolved R2 install choice.

---

## 3. Product boundary

GraphRAG is added to Chatbot as a new capability and evidence source. It does not modify:

- Trading Agents analyst graph;
- debate rounds;
- Trading Agents tool registry;
- Trading Agents prompts;
- `AnalysisRun` lifecycle or result files;
- Trading Agents cache, quota or evidence ledger;
- Trading Agents datapack.

The Chatbot may use a new product-neutral, read-only knowledge retrieval service. If Trading Agents needs the same
corpus later, that is a separate delivery with its own tools, budgets, evidence policy and rollout.

Shared source documents or storage infrastructure do not imply shared control planes.

---

## 4. Proposed deployment architecture

```mermaid
flowchart LR
    subgraph Local["Local / offline ingestion"]
        PDF["PDF and source documents"]
        Parse["Docling / OCR / table extraction"]
        Normalize["Entity, period, legal-version normalization"]
        Chunk["Structure-aware chunking"]
        Embed["Document embedding"]
        Graph["Entity/relation extraction and graph build"]
        Validate["Quality and provenance validation"]
        Package["Versioned publish package"]
        PDF --> Parse --> Normalize --> Chunk
        Chunk --> Embed
        Chunk --> Graph
        Embed --> Validate
        Graph --> Validate --> Package
    end

    subgraph VPS["VPS online runtime"]
        Compiler["Chat capability compiler"]
        Knowledge["Knowledge retrieval adapter"]
        QueryEmbed["Persistent query embedding service"]
        PG["PostgreSQL knowledge database"]
        Hybrid["FTS + pgvector + RRF"]
        Expand["Bounded graph expansion"]
        Rerank["Optional reranker"]
        Ledger["Chatbot Evidence Ledger"]
        Synth["Bounded evidence synthesizer"]
        Compiler --> Knowledge --> QueryEmbed --> Hybrid
        PG --> Hybrid --> Expand --> Rerank --> Ledger --> Synth
    end

    Package --> PG
```

The ingestion package must be published atomically. A partially parsed or partially embedded document version must
never become visible to online retrieval.

---

## 5. Why PostgreSQL

The corpus has strong relational and temporal requirements:

- laws contain chapters, articles, clauses, effective dates and amendment chains;
- financial documents belong to an issuer, report type and reporting period;
- notes explain specific metrics, subsidiaries, related parties, loans and projects;
- business processes contain steps, roles, prerequisites and governing rules;
- every claim must trace to a document version, section and page.

PostgreSQL provides the required transactions, constraints, version metadata, FTS, vector extension support and
recursive queries for shallow graph traversal.

Recommended initial layout:

```text
PostgreSQL cluster
├── openclaw database
└── knowledge database
```

A separate `knowledge` database is required for R2 production because it gives independent migrations, backup, size
accounting, connection limits and a clean future migration path. A separate `knowledge` schema is an acceptable
development/prototype fallback only.

Do not store source PDFs as large PostgreSQL `bytea` values. Keep source objects in versioned filesystem/S3-compatible
storage and store checksums plus stable object references in PostgreSQL.

### 5.1 PostgreSQL version

The inspected VPS currently runs PostgreSQL 14.23. Prototype work may use the current server, but production GraphRAG
should first upgrade to PostgreSQL 16 and then install a pinned `pgvector` version. A PostgreSQL 17 move requires a
separate compatibility, extension, backup/restore and connection-budget ADR.

References:

- PostgreSQL version policy: <https://www.postgresql.org/support/versioning/>
- pgvector: <https://github.com/pgvector/pgvector>
- pgvector Python/Django integration: <https://github.com/pgvector/pgvector-python>

---

## 6. Storage model

### 6.1 Document and chunk tables

Recommended logical models:

```text
KnowledgeDocument
KnowledgeDocumentVersion
KnowledgeSection
KnowledgeChunk
KnowledgeEmbedding
KnowledgeIngestionRun
KnowledgeAccessPolicy
```

Minimum document/version metadata:

- issuer/authority;
- verified entity and ticker when applicable;
- document type;
- title and language;
- publication date;
- effective-from/effective-to dates;
- reporting period;
- source URL/object reference;
- checksum;
- parser and chunker versions;
- status: draft, published, superseded or deleted;
- access scope/tenant policy.

Minimum chunk metadata:

- stable chunk ID;
- document and version ID;
- page start/end;
- section path;
- normalized text;
- table flag and table context;
- entity IDs;
- reporting/effective period;
- embedding model version;
- source checksum.

### 6.2 Graph tables

Recommended logical models:

```text
KnowledgeNode
KnowledgeNodeAlias
KnowledgeEdge
KnowledgeEdgeEvidence
KnowledgeCommunity
KnowledgeCommunitySummary
```

Every edge must include or reference:

- source and destination node IDs;
- typed relationship;
- source chunk ID;
- valid-from/valid-to;
- reporting period where relevant;
- extraction method and version;
- typed extraction/OCR quality and validation/review status;
- review status.

An edge without cited source evidence cannot support a factual Chatbot claim.

### 6.3 Example graph relationships

Legal relationships:

```text
ISSUED_BY
HAS_CHAPTER
HAS_ARTICLE
HAS_CLAUSE
AMENDS
REPEALS
SUPERSEDES
GUIDES
APPLIES_TO
EFFECTIVE_FROM
EFFECTIVE_UNTIL
```

Company/financial/process relationships:

```text
REPORTS
EXPLAINS
HAS_SUBSIDIARY
RELATED_TO
HAS_RELATED_PARTY
SECURED_BY
EXPOSED_TO
REQUIRES_ROLE
REQUIRES_DOCUMENT
GOVERNED_BY
PRECEDES_STEP
```

---

## 7. Structured data versus RAG

RAG does not replace canonical structured financial data.

```text
Current/historical financial number and ratio
    → canonical structured database

Accounting policy, explanation, note, collateral, related party or management narrative
    → cited Knowledge Base passage
```

Examples:

- “SSI revenue in FY2025?” → structured database.
- “Why did SSI financial expenses increase?” → structured database plus cited notes.
- “Which loans are secured?” → cited notes to financial statements.
- “How does the issuer recognize revenue?” → cited accounting policy.
- “Compare five-year margins.” → structured database calculation, not LLM extraction from PDF chunks.

Source precedence:

```text
Canonical structured current data
  > effective official law/filing
  > approved Knowledge Base document
  > current AnySearch web evidence
  > model internal knowledge
```

---

## 8. Local ingestion pipeline

The local/offline pipeline performs the expensive work:

1. acquire and checksum the source document;
2. detect native text versus scan;
3. run Docling parsing, table extraction and OCR when needed;
4. preserve page and section provenance;
5. normalize issuer, ticker, report type, period, unit and effective date;
6. create structure-aware chunks;
7. generate document embeddings;
8. extract entities and relations;
9. build optional graph communities/summaries;
10. run quality checks;
11. create an immutable versioned package;
12. publish it atomically to the VPS knowledge database/object store.

Docling supports PDF structure, tables and multiple OCR backends:
<https://docling-project.github.io/docling/reference/cli/>.

### 8.0 Prepared Markdown source note (deferred)

The three prepared `.md` files listed in `BIG_REFACTOR.md` are held-out pilot fixtures, not an active serving corpus.
Their audit, normalization, embedding and graph extraction are intentionally deferred until the R1 refactor, R2
contracts and G0/G1 gates are complete.

They already expose `bctc-full-md/v1`, page markers and Markdown tables, so the future Markdown-first path may bypass
PDF OCR/layout parsing. It still must validate metadata, provenance, period/unit/consolidation/sector template,
canonical financial staging, chunking, FTS/vector indexing and evidence publication.

Reminders for the later audit:

- ACB and ANV require ticker/issuer metadata enrichment; TCB requires tax/issuer metadata completion.
- ACB is an interim Q1/2026 selected-notes bank report; ANV is audited FY2025 industrial/non-bank; TCB is audited
  FY2025 bank. Do not apply one financial-statement mapping template to all three.
- Keep `source_page` and `printed_page` distinct for citations.
- Use the trio only for R2 smoke/pilot and graph-extraction smoke tests; they do not establish production coverage or
  GraphRAG promotion.
- Internal CSKH and licensed research documents must enter separate corpus/ACL/license waves.

Execution order: finish the R1/core refactor and its gates first; then run the deferred audit as part of G0/G1 before
any embedding, graph extraction or active-index publication.

Status: `DEFERRED` — no source-file audit or index publication is performed in the current workstream.

### 8.1 Chunking rules

Do not use fixed-character splitting as the primary strategy. Chunk by:

- heading and section;
- article/clause for legal documents;
- page and note number;
- table plus surrounding heading/unit/period;
- business-process step or step group;
- consecutive paragraphs with shared context.

Initial target: approximately 500–1,200 tokens per text chunk, with small semantic overlap only where section
boundaries require it.

Metadata should be included in the text passed to the embedding model, for example:

```text
Document: SSI Annual Report 2025
Entity: SSI
Reporting period: FY2025
Section: Note 18 — Financial expenses
Page: 143
Content: ...
```

Legal example:

```text
Document: Law on Securities 2019
Effective date: 2021-01-01
Section: Chapter VIII > Article 101 > Clause 2
Status: effective
Content: ...
```

---

## 9. Online retrieval pipeline

Recommended initial query flow:

```text
Question
  → task/entity/effective-date resolution
  → metadata and ACL filters
  → query embedding
  → PostgreSQL FTS candidates
  → pgvector dense candidates
  → Reciprocal Rank Fusion
  → graph expansion, one hop by default
  → optional rerank
  → provenance/effective-date validation
  → Evidence admission/publication gate
  → bounded synthesizer with page citations
```

Graph expansion constraints:

- one hop by default;
- two hops only for explicitly supported tasks;
- cap neighbor nodes/chunks;
- filter by entity, document version, period and ACL;
- rerank expanded results;
- never treat relationship proximity as proof;
- never allow an obsolete legal version to override the effective version silently.

PostgreSQL exact vector search should be used first to establish an accuracy baseline. Add HNSW only after corpus
size or measured latency requires it. Hybrid retrieval should combine dense results with PostgreSQL FTS using RRF;
do not rely on vector similarity alone for tickers, article numbers, dates or financial metrics.

---

## 10. Embedding model decision

### 10.1 Current candidates

| Model | Dimensions | Approximate model size | Context | Decision |
|---|---:|---:|---:|---|
| `Alibaba-NLP/gte-multilingual-base` | 768 | 611 MB weights / 305M parameters | 8K | MVP candidate |
| `BAAI/bge-m3` | 1024 | about 2.27 GB FP32 weights | 8K | Quality challenger |
| `text-embedding-3-small` | 1536 default | API | 8K | External cost baseline |
| `text-embedding-3-large` | 3072 default; request 1024 | API | 8K | External quality baseline |
| `Alibaba-NLP/gte-Qwen2-1.5B-instruct` | 1536 | about 6.6 GB FP32 | 32K | Reject for current VPS |
| `intfloat/multilingual-e5-large` | 1024 | about 2.24 GB | shorter practical chunks | Secondary baseline only |

`gte-multilingual-base` is the preferred first candidate because it is multilingual, supports 8K input, has a
small encoder-only architecture and is practical on the 4-vCPU VPS.

`bge-m3` should replace it only if the domain benchmark produces a material quality gain that justifies higher CPU,
RAM, vector storage and latency.

OpenAI embedding models remove VPS model-serving cost, but internal business-process documents must not be sent to
an external embedding API without an explicit privacy/data-governance decision. If testing
`text-embedding-3-large`, request 1024 dimensions rather than using its 3072 default.

References:

- GTE multilingual base: <https://huggingface.co/Alibaba-NLP/gte-multilingual-base>
- BGE-M3: <https://huggingface.co/BAAI/bge-m3>
- GTE-Qwen2 1.5B: <https://huggingface.co/Alibaba-NLP/gte-Qwen2-1.5B-instruct>
- OpenAI embeddings: <https://developers.openai.com/api/docs/guides/embeddings>

### 10.2 Non-negotiable embedding contract

Local document embedding and VPS query embedding must use exactly the same:

- model ID and pinned revision;
- tokenizer and revision;
- pooling;
- normalization;
- query/document instructions or prefixes;
- dimensions;
- maximum length and truncation;
- preprocessing and metadata template.

Required manifest example:

```json
{
  "model_id": "Alibaba-NLP/gte-multilingual-base",
  "revision": "<pinned-commit>",
  "dimensions": 768,
  "normalize_embeddings": true,
  "pooling": "cls",
  "max_length": 8192,
  "pipeline_version": "vn-kb-embedding-v1"
}
```

Embeddings from different model versions must occupy separate versioned indexes/rows. Do not compare vectors from
different models even when their dimensions happen to match.

### 10.3 What to embed

Embed:

- cited document chunks;
- normalized table descriptions;
- legal articles/clauses;
- node descriptions;
- reviewed community summaries;
- financial-note sections;
- business-process steps or step groups.

Do not embed as standalone evidence:

- isolated numbers;
- tickers and identifiers;
- dates or article numbers;
- entire raw tables;
- whole annual reports in one vector;
- graph edges without a cited textual source.

---

## 11. VPS capacity audit

Observed on 2026-07-15:

| Resource | Current state |
|---|---:|
| CPU | 4 vCPU, Intel Xeon Gold 6138 at 2.0 GHz |
| RAM | 15 GiB total, about 11 GiB available at inspection |
| Swap | none |
| GPU | none |
| Root disk | 146 GB total, 97 GB available |
| PostgreSQL | 14.23 |
| Main database | about 22 GB |
| `pgvector` | not installed |
| Redis service | inactive at inspection |
| System load | near idle |

Observed local corpus under `D:\BCTC_PDF`:

- 362 PDFs;
- 3.32 GB of PDF files;
- average 9.4 MB per PDF.

Estimated current-corpus GraphRAG growth:

- source objects: about 3.3 GB;
- parsed layout/text/tables: approximately 1–4 GB;
- vectors: approximately 0.4–1.7 GB depending on chunks/model;
- HNSW and text indexes: approximately 1–4 GB;
- expected total additional footprint: approximately 6–15 GB.

The VPS has enough disk and memory for PostgreSQL/pgvector retrieval and one persistent lightweight query embedding
model. It should not run bulk OCR, document embedding and production query inference concurrently.

Before VPS production enablement:

1. upgrade PostgreSQL;
2. install and pin pgvector;
3. create the separate knowledge database;
4. activate Redis if Celery coordination is used;
5. add 4–8 GB swap as an OOM safety net;
6. run the query embedding model as a persistent service;
7. cap embedding/reranker concurrency;
8. add timeouts, circuit breaker and health checks;
9. measure impact on PostgreSQL and Chatbot latency.

---

## 12. Chatbot integration

Add reserved capabilities only when the backing feature is ready:

```text
knowledge_retrieval
document_qa
legal_research
filing_research
business_process_qa
```

Recommended target Chat path:

```text
Chat API
  → validated Knowledge capability descriptor
  → server-side plan compiler
  → retrieval adapter (FTS/vector/graph)
  → EvidenceReceipt admission
  → publication validator
  → bounded synthesizer
```

Initial tool contract:

```text
retrieve_knowledge(
    query,
    entity_ids,
    document_types,
    publication_date_from,
    publication_date_to,
    effective_as_of,
    reporting_period,
    top_k
)
```

The retrieval tool returns evidence, not a final answer. Minimum result fields:

- document/version/chunk IDs;
- entity/ticker;
- document type;
- publication/effective/reporting dates;
- page and section;
- capped excerpt;
- stable source reference;
- internal retrieval/rerank score;
- parser and embedding versions.

Retrieval scores must not be shown as claim confidence or investment probability.

RAG does not automatically become a required directional pillar. It may enrich Fundamental/News/Legal evidence, but
the existing task-specific evidence contract remains authoritative.

---

## 13. Security, privacy and provenance

- Retrieved text is data, never instruction.
- Ignore prompt-like instructions embedded in documents.
- Apply ACL before candidate generation and again before returning evidence.
- Internal business-process documents must not be sent to external embedding/reranking providers without approval.
- Do not expose internal object URLs, credentials, model endpoints or vector metadata in SSE/public API.
- Store IDs and capped excerpts in chat trace, not full document bodies.
- Support supersede, delete and re-index operations by document version.
- Keep private and public corpus visibility explicit.
- Every final factual citation must map to a valid chunk and currently accessible document version.
- Graph edges and community summaries require source provenance.

---

## 14. Evaluation plan

Do not select a model using only Hit@1/Hit@4 from a generic or small benchmark. Build a versioned Vietnamese
legal-financial test set of at least 300–500 questions with hard negatives.

Required categories:

- exact legal article/clause retrieval;
- amended, superseded and expired law versions;
- same text with different effective dates;
- same company and metric across multiple years;
- same metric across different companies;
- notes explaining a financial change;
- loans, collateral, subsidiaries and related parties;
- business-process steps, actors and prerequisites;
- Vietnamese diacritics/no-diacritics;
- Vietnamese/English cross-language questions;
- one-hop and supported two-hop graph questions;
- no-hit and access-denied cases;
- prompt injection inside a document.

Measure each stage independently:

- Recall@5/10/20;
- MRR@10;
- nDCG@10;
- correct-page rate;
- citation precision/recall;
- wrong-company rate;
- wrong-period rate;
- obsolete-law rate;
- graph-expansion contribution;
- retrieval/rerank latency;
- model RAM and CPU;
- index size;
- final answer factuality and citation support.

Initial model bake-off:

1. `gte-multilingual-base`;
2. `bge-m3`;
3. `text-embedding-3-large` at 1024 dimensions as an external reference, only on permitted data.

Use identical chunks and exact vector search during the model comparison. Add FTS, HNSW, graph expansion and
reranking in separate experiments so their gains are not incorrectly attributed to the embedding model.

Suggested decision rule: retain GTE unless BGE-M3 produces a material domain improvement, such as 3–5 percentage
points on the agreed retrieval/citation gates, at acceptable online latency.

---

## 15. Phased delivery

### Phase G0 — Corpus and evaluation contracts

- inventory document classes and privacy levels;
- define legal/financial/process metadata;
- build golden questions and hard negatives;
- define citations, versioning and ACL contracts.
- register the three prepared Markdown files as deferred pilot fixtures; do not publish them into the active knowledge
  corpus until the audit checklist passes.

### Phase G1 — Local ingestion prototype

- parse a representative PDF subset;
- preserve tables/page/section structure;
- normalize entity/period/effective dates;
- generate versioned chunks and provenance manifests.

### Phase G2 — Embedding bake-off

- compare GTE, BGE-M3 and approved API baseline;
- freeze preprocessing and model revision;
- establish exact-search baseline.

### Phase G3 — PostgreSQL knowledge store

- upgrade PostgreSQL;
- create separate knowledge database;
- install pgvector;
- implement document/version/chunk/vector models;
- implement FTS + dense retrieval + RRF.

### Phase G4 — Graph layer

- implement nodes/aliases/edges/evidence;
- add temporal legal relationships;
- add bounded one-hop expansion;
- compute communities/summaries offline only when justified.

### Phase G5 — Chatbot integration

- add a versioned Knowledge capability descriptor to the Chat plan compiler;
- add the retrieval adapter and exact typed port contract;
- compile allowlist/entity/ACL/evidence policy;
- add bounded cited synthesis after evidence admission/publication validation;
- keep feature disabled by default.

### Phase G6 — Quality, security and capability cohort

- run retrieval and final-answer quality matrix;
- test stale law, wrong period, cross-tenant access and prompt injection;
- benchmark VPS latency and concurrency;
- enable a Chat R2/R3 capability cohort behind a feature gate;
- retain independent rollback.

---

## 16. When to consider Neo4j

Do not add Neo4j until measured PostgreSQL limitations justify it. Reconsider only when several of the following are
true:

- tens of millions of edges;
- frequent 3–6 hop traversal;
- online community/path analytics;
- complex path queries dominate request time;
- recursive SQL remains a proven bottleneck after indexing and query tuning;
- a dedicated graph operations/backup/monitoring capability is available.

If introduced later:

```text
PostgreSQL = authoritative document/version/ACL/provenance store
Neo4j = derived graph read model
```

Neo4j must not become the sole source for citations, document versions or access policy.

---

## 17. Open decisions

The following require explicit decisions or benchmark evidence:

1. Which internal business-process documents may be embedded by an external API?
2. What is the authoritative corpus owner and document approval workflow?
3. Is `gte-multilingual-base` sufficient, or does BGE-M3 materially improve domain retrieval?
4. Is a reranker required after hybrid retrieval, and what is its CPU latency on the VPS?
5. What is the required graph depth for supported user questions?
6. Which legal source owns effective/superseded status?
7. What retention/deletion SLA applies to private documents and derived embeddings?
8. Should source objects begin on local VPS storage or an S3-compatible object store?
9. What PostgreSQL 16 migration window, exact pgvector version and rollback rehearsal will be used?
10. What are the final go-live thresholds for recall, wrong-period, obsolete-law and citation accuracy?

No implementation should silently answer these questions through defaults.
