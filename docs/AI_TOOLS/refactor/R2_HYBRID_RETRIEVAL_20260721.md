# R2.3/R2.4 pgvector staging and hybrid retrieval review

> Date: 2026-07-21  
> Status: BGE-M3 index staged; hybrid promotion blocked  
> Scope: eight accepted VN100 financial-statement versions, 577 page chunks

## Outcome

The immutable BGE-M3 index was built successfully in the isolated PostgreSQL
16 knowledge database with pgvector 0.8.2. All 577 eligible chunks have one
1,024-dimensional normalized vector. The index remains `staged`; it is not
active and Chat serving is disabled.

The first weighted-RRF hybrid candidate did **not** pass promotion. Equal FTS
and vector weights improved development Hit@10 from 0.85 to 0.90, but on the
locked holdout it preserved Hit@10 while degrading early ranking relative to
the BGE vector-only baseline. A score-only insufficient-evidence gate also
failed to separate answerable and out-of-corpus development queries safely.

## Frozen artifacts

- Embedding index: `vn100-bge-m3-20260721-staging-v1`
- Index manifest SHA-256:
  `9595bc47098f3237fa962a4685bb6ee00f3859714e5a0c04af2de6bf5ce434cb`
- Model: `BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181`
- Candidate contract:
  `contracts/ai_knowledge/v1/hybrid_retrieval_candidate.v1.json`
- Positive judgments:
  `contracts/ai_knowledge/v1/vn100_retrieval_judgments.v1.json`
- Out-of-corpus judgments:
  `contracts/ai_knowledge/v1/vn100_insufficient_evidence_judgments.v1.json`

The implementation uses exact cosine search because 577 chunks do not justify
ANN operational complexity. Metadata, tenant, corpus, publication and
supersede/delete eligibility filters are applied before similarity ordering.

## Index build and durability

| measure | result |
|---|---:|
| expected/embedded chunks | 577 / 577 |
| encode time | 3,277.744 s |
| throughput | 0.176 chunks/s |
| model load time | 2.275 s |
| PostgreSQL pgvector version | 0.8.2 |
| migration rollback/re-apply | 0 tables / 6 tables, pass |
| backup/restore counts | `8|8|577|577|1|577`, pass |
| exact vector retrieval, local warm p95 | 89.388 ms |
| FTS + exact vector retrieval, local warm p95 | 89.449 ms |

Backup/restore now verifies documents, versions, all/searchable chunks,
embedding generations and vector rows. The local dump is operational evidence,
not a source-controlled product artifact.

Retrieval timing used 50 sequential corpus-wide calls on the local workstation
and excludes query embedding, HTTP and answer synthesis. It demonstrates that
exact search is adequate for this pilot size; it is not a production SLO or a
concurrency result.

## Development selection

Vector weight was fixed at 1.0. Four bounded lexical weights were tested only
on the 20-query development split.

| FTS weight | Hit@5 | Hit@10 | MRR@10 | nDCG@10 |
|---:|---:|---:|---:|---:|
| 0.00 | 0.75 | 0.85 | 0.6163 | 0.6563 |
| 0.25 | 0.75 | 0.90 | 0.6234 | 0.6730 |
| 0.50 | 0.75 | 0.90 | 0.6234 | 0.6730 |
| 1.00 | 0.75 | 0.90 | **0.6246** | **0.6742** |

Equal weights, RRF `k=60`, channel limit 20 and result limit 10 were locked
before the hybrid holdout run.

## Locked holdout result

| retriever | Hit@5 | Hit@10 | Recall@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| BGE vector-only baseline | 0.75 | 0.9167 | 0.8542 | **0.6065** | **0.6154** |
| Equal-weight FTS/vector RRF | 0.75 | 0.9167 | 0.8542 | 0.5093 | 0.5666 |

The hybrid candidate therefore fails the ranking non-regression gate. No
additional hybrid weight was tried on this holdout. A new fusion iteration
needs expanded development evidence and a new untouched holdout or an approved
cross-validation protocol.

## Insufficient-evidence finding

Five out-of-corpus development queries covered live prices, live external
facts, outlook and recommendation requests. Their maximum vector similarities
ranged from about 0.445 to 0.553. Answerable development queries ranged down to
about 0.422. These distributions overlap: a threshold high enough to reject
several negatives would also reject valid evidence.

Do not compensate with an arbitrary similarity threshold. The next design must
combine:

1. structured corpus coverage and as-of-time constraints;
2. a route/answerability policy for live, forecast, recommendation and external
   data obligations;
3. retrieval confidence calibrated on a larger reviewed negative set;
4. claim-to-citation validation at R2.5.

## Decision and next gate

- Keep the BGE index staged and reproducible.
- Keep vector-only as the measured retrieval baseline; do not expose it as a
  complete answer pipeline yet.
- Do not activate the current hybrid candidate.
- Next implement corpus-coverage/answerability contracts and expand development
  judgments, then create a new fusion candidate and untouched holdout.
- R2.5 document answering remains gated on retrieval, insufficient-evidence,
  rights/ACL and citation review.
