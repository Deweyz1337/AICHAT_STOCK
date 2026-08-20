# R2.4 GTE reranker bake-off

> Date: 2026-07-21  
> Status: rejected on development; holdout not opened  
> Retriever: staged BGE-M3 exact pgvector index

## Decision

Do not add `Alibaba-NLP/gte-multilingual-reranker-base` with the evaluated
512-token CPU profile. It improved one secondary cutoff but degraded early
ranking, MRR and nDCG relative to BGE vector-only. The candidate also adds
material CPU latency.

This is a measured rejection of one pinned reranker configuration, not a claim
that all rerankers or a domain-fine-tuned reranker must fail.

## Frozen setup

- BGE candidate generation: exact cosine, top 30, metadata filtered first.
- BGE index: `vn100-bge-m3-20260721-staging-v1`.
- Reranker:
  `Alibaba-NLP/gte-multilingual-reranker-base@8215cf04918ba6f7b6a62bb44238ce2953d8831c`.
- Pinned custom code:
  `Alibaba-NLP/new-impl@40ced75c3017eb27626c9d4ea981bde21a2662f4`.
- CPU float32, batch 2, maximum pair length 512.
- Development only: 20 reviewed queries, 600 query/passage pairs.
- Manifest: `contracts/ai_knowledge/v1/reranker_bakeoff.v1.json`.

## Candidate ceiling

Before reranking, BGE development candidate generation reached:

| Cutoff | Hit rate | Recall |
|---:|---:|---:|
| 10 | 0.85 | 0.825 |
| 20 | 0.90 | 0.90 |
| 30 | 1.00 | 1.00 |

The reranker therefore received the relevant page within top 30 for every
development query. Candidate absence does not explain the reranker result.

## Quality result

| Configuration | Hit@1 | Hit@5 | Hit@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| BGE vector-only | **0.50** | 0.75 | **0.85** | **0.6163** | **0.6563** |
| GTE rerank first 6 | 0.40 | **0.80** | **0.85** | 0.5771 | 0.6257 |
| GTE rerank first 10 | 0.40 | **0.80** | **0.85** | 0.5563 | 0.6087 |
| GTE rerank first 20 | 0.35 | 0.70 | **0.85** | 0.5204 | 0.5796 |
| GTE rerank first 30 | 0.40 | 0.75 | 0.75 | 0.5542 | 0.5849 |

The small Hit@5 gain at K=6 does not compensate for lower Hit@1, MRR and nDCG.
No holdout run was performed after this development failure.

## Local CPU economics

| Measure | Result |
|---|---:|
| Reranker cold load | 53.838 s |
| Pairs scored | 600 |
| Scoring time | 412.134 s |
| Throughput | 1.456 pairs/s |
| Peak process RSS | 2,028.66 MB |

At measured linear throughput, scoring 30 candidates costs about 20.6 seconds
per query before LLM synthesis; 10 candidates cost about 6.9 seconds and 6
candidates about 4.1 seconds. A persistent service removes most cold-load cost
but not scoring CPU. The 4-vCPU VPS is expected to be slower and requires a
separate benchmark before any future reranker is admitted.

## Next action

1. Keep BGE vector-only as the ranking baseline.
2. Do not open a new reranker holdout for this rejected configuration.
3. Improve chunk representation/table context and build a larger development
   set before considering a 1,024-token or BGE reranker challenger.
4. Create retrieval candidate v2 only when it beats BGE vector-only on
   development and has an acceptable CPU ceiling.
