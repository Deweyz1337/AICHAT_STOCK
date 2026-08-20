# Exploratory BGE reranker experiment

> Date: 2026-07-21  
> Status: promising on development only  
> Architecture impact: none  
> Holdout opened: no

## Purpose

This local experiment answers one narrow question: does a same-family
`bge-reranker-v2-m3` reorder BGE-M3 candidates better than vector similarity on
the existing development set? It does not activate a model, change the BGE
index, add a production dependency or authorize a serving design.

## Frozen setup

- Retriever: staged BGE-M3 exact pgvector index, top 30.
- Reranker:
  `BAAI/bge-reranker-v2-m3@953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`.
- CPU float32, batch 2, maximum query/passage length 512.
- Twenty development queries and 600 query/passage pairs.
- Manifest:
  `contracts/ai_knowledge/v1/bge_reranker_experiment.v1.json`.
- Report:
  `output/ai_knowledge_eval/bge_reranker_exploratory_development_20260721.json`.

## Quality

| Configuration | Hit@1 | Hit@5 | Hit@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| BGE vector-only | 0.50 | 0.75 | 0.85 | 0.6163 | 0.6563 |
| BGE rerank first 6 | **0.60** | 0.80 | 0.85 | **0.7063** | 0.7186 |
| BGE rerank first 10 | 0.55 | 0.85 | 0.85 | 0.6792 | 0.6994 |
| BGE rerank first 20 | 0.50 | **0.90** | 0.90 | 0.6575 | 0.7078 |
| BGE rerank first 30 | 0.55 | **0.90** | **0.95** | 0.6892 | **0.7418** |

K=6 is the best practical development profile: MRR improves by 0.09 absolute
and Hit@1 rises by 10 percentage points without changing Hit@10. Five queries
move relevant evidence earlier, three move it later and twelve are unchanged.

K=30 produces the strongest coverage/nDCG but is not an interactive CPU
profile. These results are descriptive on 20 development queries and have no
confidence interval sufficient for promotion.

## Economics

| Measure | Result |
|---|---:|
| Reranker cold load | 112.238 s |
| Scoring time for 600 pairs | 1,351.152 s |
| Throughput | 0.444 pairs/s |
| Peak process RSS | 2,779.246 MB |
| Inferred K=6 scoring/query | about 13.5 s |
| Inferred K=10 scoring/query | about 22.5 s |
| Inferred K=30 scoring/query | about 67.6 s |

Compared with the GTE reranker experiment, BGE is approximately 3.3 times
slower per pair and uses about 750 MB more peak process memory. A persistent
service removes cold load but not pair-scoring cost. The 4-vCPU VPS is expected
to be slower than this local i5-12400 result.

## Interpretation

The experiment supports further investigation, not adoption. Before any
architecture decision:

1. optimize and benchmark K=6 independently using ONNX/OpenVINO or an approved
   equivalent runtime;
2. expand reviewed development judgments and analyze the three regressions;
3. define an explicit latency/CPU admission ceiling;
4. create a new untouched holdout and open it only after configuration freeze;
5. keep vector-only fallback and concurrency one in any later serving pilot.

No current R2 status, active index or Chat capability changes because of this
result.
