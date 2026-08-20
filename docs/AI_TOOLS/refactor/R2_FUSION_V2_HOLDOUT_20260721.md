# R2.4 Fusion candidate v2 and untouched holdout

> Date: 2026-07-21  
> Status: one-shot holdout gate passed; R2.5 pending  
> Serving: disabled; no Chat integration or production deployment

## Decision boundary

This experiment evaluates one deterministic retrieval candidate only. It does
not activate an index, authorize document answers, add a reranker or change the
R2 architecture. The candidate was selected on development data, reproduced,
then frozen before the new document-level holdout was indexed or queried.

## Frozen candidate

The candidate is vector-primary retrieval with a bounded lexical-agreement
promotion:

```text
vector score = -vector rank + 1.5 / sqrt(lexical rank)
lexical-only candidates follow the vector candidate ceiling
```

Metadata, tenant, ticker, period, report type and consolidation filters are
applied before scoring. Both channels and the final result are capped at 30.
Ties are stable by chunk ID. BGE-M3 remains pinned to revision
`5617a9f61b028005a4858fdac845db406aefb181`, 1024 normalized dimensions and
exact cosine search.

On the 20-query development set, the selected bonus of 1.5 produced:

| Metric | Candidate | Vector-only |
|---|---:|---:|
| Hit@10 | 0.8500 | 0.8500 |
| Recall@20 | 0.9000 | — |
| Recall@30 | 1.0000 | — |
| MRR@10 | 0.641250 | 0.616250 |
| nDCG@10 | 0.674801 | 0.656348 |

An independent reproduction generated identical candidate payloads. Selection
and reproduction reports are immutable inputs to
`contracts/ai_knowledge/v1/hybrid_retrieval_candidate.v2.json`.

## Holdout reservation and source audit

The sealed holdout contains 12 questions across three documents that are
disjoint from both development tickers and the consumed v1 holdout:

| Ticker | Period | Sector | Chunks |
|---|---|---|---:|
| KDH | 2025 | Real estate | 55 |
| TCB | 2025 | Banking | 104 |
| VNM | 2024 | Consumer staples | 63 |

The original VNM 2025 reservation was replaced with VNM 2024 after candidate
freeze because the local primary PDF for 2025 was unavailable. This was a
source-eligibility correction only: the candidate was not retuned, retrieval
was not run and no holdout result was viewed. Sampled PDF pages for all three
documents were visually checked against the prepared Markdown at cover,
primary-statement and material-note locations. This is a sampled source audit,
not a full character-by-character transcription certification.

The isolated holdout corpus is `vn100-r2-holdout-v2` with 222 chunks. Its index
is `vn100-bge-m3-holdout-v2-20260721-staging-v1`; it is not an active serving
index. Building it locally also confirms that document embedding belongs in a
separate offline worker, not the Chat ASGI process.

## Pre-frozen one-shot gate

The evaluator may create only one result file. A pre-existing output refuses a
second run. Before retrieval it verifies the frozen judgment hash, candidate
state, staged index count and exact embedding contract.

The candidate passes only if all of the following hold:

- entity, period and version scope violations equal zero;
- Hit@10 is at least 0.85;
- Recall@30 is at least 0.90;
- MRR@10 delta versus vector-only is at least -0.02;
- nDCG@10 delta versus vector-only is at least -0.02;
- runtime errors equal zero.

## Holdout result

The isolated BGE-M3 worker completed 222/222 vectors in 1,170.985 seconds
(0.19 chunks/second). The exact frozen candidate then consumed the holdout once
and passed every pre-declared check:

| Metric | Candidate | Vector-only | Gate |
|---|---:|---:|---:|
| Hit@10 | 0.916667 | 0.916667 | >= 0.85 |
| Recall@30 | 1.000000 | 1.000000 | >= 0.90 |
| MRR@10 | 0.716667 | 0.716667 | delta >= -0.02 |
| nDCG@10 | 0.745615 | 0.749157 | delta >= -0.02 |
| Scope violations | 0 | 0 | 0 |

The MRR delta is 0.0 and the nDCG delta is -0.003542. Therefore the defensible
conclusion is that bounded lexical agreement **passes non-regression** on this
holdout, not that it materially outperforms vector-only. Retrieval latency on
the local PostgreSQL index was 103.627 ms p50 and 158.281 ms p95; batch query
embedding took 7.209 seconds and is reported separately.

The immutable result is
`output/ai_knowledge_eval/fusion_v2_holdout_v2_20260721.json`, SHA-256
`d6b74e756356eb9b4dcc1765ad1aaa2815009c850249b562be8e312b90ec956f`.
The same holdout must not be rerun or used to retune this candidate.

## Next gate

Begin R2.5 with an extractive claim-to-citation verifier.
That verifier must produce auditable `verified` or `not_found` decisions and
must measure citation precision/completeness before any bounded LLM synthesis.
Rights, ACL and answer eligibility remain separate production blockers.

The fusion candidate remains non-serving. Passing retrieval is necessary but
does not make chunks answer-eligible and does not authorize public synthesis.
