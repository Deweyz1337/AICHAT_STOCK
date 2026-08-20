# R2.3 Embedding Bake-off — VN100 Financial Statements

> Date: 2026-07-21  
> Status: local bake-off complete; BGE pgvector index staged, not active  
> Dataset: `vn100-financial-statements-retrieval-20260721`

## 1. Decision

`BAAI/bge-m3` is the **primary R2.3 dense-retrieval candidate** because it
generalized materially better on the document-level holdout and does not
require custom remote code. `Alibaba-NLP/gte-multilingual-base` remains the
**CPU-cost fallback/challenger** because it is substantially faster and smaller.

This is not yet a production serving freeze. The BGE candidate has now been
materialized as a versioned local pgvector staging index, but publication still
requires:

1. FTS + dense fusion evaluation on the same immutable judgments;
2. insufficient-evidence/negative-query and hard-filter tests;
3. latency/concurrency measurement in the isolated embedding worker;
4. citation and useful-answer review after retrieval;
5. a full index manifest, rollback and delete/supersede propagation test.

## 2. Locked experiment

The tracked manifest is
[`embedding_bakeoff.v1.json`](../../../contracts/ai_knowledge/v1/embedding_bakeoff.v1.json).
Both candidates used:

- the same 32 page-level source judgments;
- document-level split: 20 development queries and 12 holdout queries;
- metadata-filtered candidate pools for the same ticker, period, report type
  and consolidated/separate scope;
- dense cosine similarity through normalized dot product;
- no query/document prefix;
- maximum sequence length 2,048;
- top 10 retrieval;
- CPU-only execution on Intel Core i5-12400 with 15.75 GB RAM.

Model revisions:

| key | model/revision | dimension | custom code |
|---|---|---:|---|
| `bge_m3` | `BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181` | 1,024 | No |
| `gte_multilingual_base` | `Alibaba-NLP/gte-multilingual-base@9bbca17d9273fd0d03d5725c7a4b0f6b45142062` | 768 | Yes |

Runtime was pinned to Sentence Transformers 5.2.2 and Transformers 4.44.2.
Transformers 5.14.1 failed GTE encoding in its custom RoPE implementation;
therefore the dependency version is part of the reproducibility contract.

GTE also resolves code from `Alibaba-NLP/new-impl` at observed revision
`40ced75c3017eb27626c9d4ea981bde21a2662f4`. It must be vendored or locked and
reviewed independently before any production use of `trust_remote_code=True`.

## 3. Retrieval quality

### Development

| retriever | Hit@1 | Hit@5 | Hit@10 | Recall@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| PostgreSQL FTS | 0.000 | 0.200 | 0.200 | 0.175 | 0.0667 | 0.0913 |
| GTE multilingual base | 0.300 | **0.900** | **0.900** | **0.875** | 0.5325 | 0.6083 |
| BGE-M3 | **0.500** | 0.750 | 0.850 | 0.825 | **0.6163** | **0.6563** |

GTE provided better top-5/top-10 coverage on development. BGE placed relevant
evidence earlier when it succeeded.

### Document-level holdout

| retriever | Hit@1 | Hit@5 | Hit@10 | Recall@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| PostgreSQL FTS | 0.167 | 0.167 | 0.333 | 0.333 | 0.1925 | 0.2241 |
| GTE multilingual base | 0.250 | 0.667 | 0.667 | 0.588 | 0.4056 | 0.4168 |
| BGE-M3 | **0.500** | **0.750** | **0.917** | **0.854** | **0.6065** | **0.6154** |

BGE-M3 wins every reported holdout quality metric. The sample is still small
(12 queries across BVH, VJC and ANV), so it supports a primary candidate—not a
permanent production claim.

## 4. Local CPU economics

| split/model | pages | pages/sec | query/sec | peak RSS | vector bytes |
|---|---:|---:|---:|---:|---:|
| Development — GTE | 338 | 0.847 | 25.204 | 2,104 MB | 1,038,336 |
| Development — BGE | 338 | 0.279 | 11.071 | 2,466 MB | 1,384,448 |
| Holdout — GTE | 239 | 0.783 | 34.336 | 2,058 MB | 734,208 |
| Holdout — BGE | 239 | 0.222 | 7.401 | 2,101 MB | 978,944 |

Implications:

- BGE document indexing is roughly 3–3.5 times slower on this CPU.
- BGE query encoding is roughly 2.3–4.6 times slower in these small batch runs.
- Both fit in available RAM when executed sequentially.
- BGE vectors use 33% more raw vector storage because of 1,024 versus 768
  dimensions.
- Document embedding belongs in an offline worker; Chat ASGI must not load both
  models or perform corpus re-indexing.

## 5. Evidence and limitations

- Ground truth is page-level and version-pinned to accepted source fixtures;
  it is not generated from LLM answers.
- Candidate pools were metadata-filtered before similarity scoring.
- The benchmark measures dense retrieval only, not answer correctness.
- The current page-sized chunks can be long; the 2,048-token limit may truncate
  some pages. Any change to chunking or max length requires a new manifest and
  full re-run.
- No negative/unanswerable queries exist in v1.
- No concurrent-query, cold-start service or pgvector ANN latency was measured.
- Reports under `output/ai_knowledge_eval/` are local artifacts; this document
  records the reviewed aggregate evidence.

## 6. Staging follow-up result

On 2026-07-21, all 577 accepted page chunks were embedded into staging index
`vn100-bge-m3-20260721-staging-v1` in 3,277.744 seconds. Backup/restore and
migration rollback passed. The first equal-weight FTS/vector RRF candidate did
not pass holdout ranking non-regression, and the negative-query score
distributions did not support a safe score-only abstention threshold.

The index therefore remains staged and Chat serving remains disabled. See
[`R2_HYBRID_RETRIEVAL_20260721.md`](R2_HYBRID_RETRIEVAL_20260721.md) for the
frozen artifacts, hybrid results, insufficient-evidence finding and next gate.
